from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from ..html import find_json_ld, is_event
from ..models import EventKind, Hackathon, SourceName, SourceQuery
from ..utils import clean_text, parse_datetime, strip_html, to_int, unique_strings
from .base import SourceAdapter

API_URL = "https://devpost.com/api/hackathons"
_MAX_WORKERS = 6
_PERIOD = re.compile(
    r"([A-Za-z]{3,9})\s+(\d{1,2})\s*[-–]\s*([A-Za-z]{3,9})\s+(\d{1,2}),\s*(\d{4})"
)


class DevpostSource(SourceAdapter):
    description = "Devpost hackathons (public API + schema.org JSON-LD)"
    name = SourceName.devpost

    def fetch(self, query: SourceQuery) -> list[Hackathon]:
        entries = self._list_entries(query)
        if not entries:
            return []

        detail_limit = min(len(entries), max(query.limit, 10), 80)
        with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
            items = list(pool.map(self._to_model, entries[:detail_limit]))
        return [item for item in items if item is not None][: query.limit]

    def _list_entries(self, query: SourceQuery) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for page in range(1, query.pages + 1):
            params: dict[str, Any] = {"page": page}
            if query.status:
                params["status[]"] = query.status
            payload = self.http.get_json(API_URL, params=params)
            results = payload.get("hackathons") or []
            if not results:
                break
            for entry in results:
                source_id = str(entry.get("id") or "")
                if not source_id or source_id in seen:
                    continue
                seen.add(source_id)
                entries.append(entry)
                if len(entries) >= max(query.limit * 2, 20):
                    return entries
        return entries

    def _to_model(self, entry: dict[str, Any]) -> Hackathon:
        url = clean_text(entry.get("url"))
        event = self._fetch_detail(url)
        themes = _theme_names(entry.get("themes")) or unique_strings(
            event.get("keywords")
        )
        location = clean_text((entry.get("displayed_location") or {}).get("location"))
        starts_at = parse_datetime(event.get("startDate"))
        ends_at = parse_datetime(event.get("endDate"))
        if starts_at is None and ends_at is None:
            starts_at, ends_at = _parse_period(
                clean_text(entry.get("submission_period_dates"))
            )
        participants = to_int(entry.get("registrations_count"))

        return Hackathon.build(
            source=self.name,
            source_id=str(entry.get("id")),
            kind=EventKind.hackathon,
            title=clean_text(entry.get("title")) or "",
            description=clean_text(event.get("description")),
            url=url,
            image_url=clean_text(entry.get("thumbnail_url")),
            starts_at=starts_at,
            ends_at=ends_at,
            dates_text=clean_text(entry.get("submission_period_dates")),
            location=location,
            is_online=_looks_online(location) or _online_from_event(event),
            is_free=_bool(event.get("isAccessibleForFree")),
            is_registration_open=_registration_open(entry.get("open_state")),
            is_invite_only=_bool(entry.get("invite_only")),
            is_beginner_friendly=_beginner_friendly(themes),
            is_official=_bool(entry.get("managed_by_devpost_badge")),
            themes=themes,
            tags=_extra_keywords(event, themes),
            prize=strip_html(entry.get("prize_amount")) or _prize(event),
            participants_count=participants,
            registrations_count=participants,
            status=clean_text(entry.get("open_state")),
            organizer=clean_text((event.get("organizer") or {}).get("name"))
            or clean_text(entry.get("organization_name")),
            raw=entry,
        )

    def _fetch_detail(self, url: str | None) -> dict[str, Any]:
        if not url:
            return {}
        try:
            html = self.http.get_text(url)
        except Exception:  # noqa: BLE001
            return {}
        return find_json_ld(html, is_event) or {}


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _theme_names(themes: Any) -> list[str]:
    if not isinstance(themes, list):
        return []
    names = [
        theme.get("name") if isinstance(theme, dict) else theme for theme in themes
    ]
    return unique_strings(names)


def _extra_keywords(event: dict[str, Any], themes: list[str]) -> list[str]:
    seen = {theme.casefold() for theme in themes}
    keywords = unique_strings(event.get("keywords"))
    return [keyword for keyword in keywords if keyword.casefold() not in seen]


def _beginner_friendly(themes: list[str]) -> bool | None:
    if any("beginner" in theme.casefold() for theme in themes):
        return True
    return None


def _registration_open(state: Any) -> bool | None:
    normalized = (clean_text(state) or "").lower()
    if normalized == "open":
        return True
    if normalized in {"closed", "ended", "past"}:
        return False
    return None


def _looks_online(location: str | None) -> bool | None:
    if not location:
        return None
    lowered = location.casefold()
    if "online" in lowered or "virtual" in lowered:
        return True
    return None


def _online_from_event(event: dict[str, Any]) -> bool | None:
    mode = str(event.get("eventAttendanceMode") or "")
    if "Online" in mode:
        return True
    location = event.get("location")
    if isinstance(location, dict) and location.get("@type") == "VirtualLocation":
        return True
    return None


def _prize(event: dict[str, Any]) -> str | None:
    properties = event.get("additionalProperty")
    if not isinstance(properties, list):
        return None
    for prop in properties:
        if not isinstance(prop, dict):
            continue
        if str(prop.get("name") or "").casefold() != "total prize pool":
            continue
        value = clean_text(prop.get("value"))
        unit = clean_text(prop.get("unitText"))
        if value:
            return f"{value} {unit}".strip() if unit else value
    return None


def _parse_period(text: str | None) -> tuple[datetime | None, datetime | None]:
    if not text:
        return None, None
    match = _PERIOD.search(text)
    if not match:
        return None, None
    first_month, first_day, last_month, last_day, year = match.groups()
    start = _parse_date(first_month, first_day, year)
    end = _parse_date(last_month, last_day, year)
    return start, end


def _parse_date(month: str, day: str, year: str) -> datetime | None:
    for fmt in ("%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(f"{month} {day} {year}", fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None
