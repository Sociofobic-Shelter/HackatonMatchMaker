from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from ..models import EventKind, Hackathon, SourceName, SourceQuery
from ..utils import clean_text, parse_datetime, to_int, unique_strings
from .base import SourceAdapter

API_URL = "https://api.devfolio.co/api/hackathons"


class DevfolioSource(SourceAdapter):
    description = "Devfolio hackathons (public JSON API)"
    name = SourceName.devfolio

    def fetch(self, query: SourceQuery) -> list[Hackathon]:
        items: list[Hackathon] = []
        seen: set[str] = set()
        for page in range(1, query.pages + 1):
            payload = self.http.get_json(
                API_URL,
                params={"filter": _filter_for(query.status), "page": page},
            )
            results = payload.get("result") or []
            for entry in results:
                source_id = str(entry.get("uuid") or entry.get("slug") or "")
                if not source_id or source_id in seen:
                    continue
                seen.add(source_id)
                items.append(self._to_model(entry))
                if len(items) >= query.limit:
                    return items
            if page >= int(payload.get("pages") or 1):
                break
        return items

    def _to_model(self, entry: dict[str, Any]) -> Hackathon:
        slug = clean_text(entry.get("slug")) or ""
        setting = entry.get("hackathon_setting") or {}
        subdomain = clean_text(setting.get("subdomain")) or slug
        starts_at = parse_datetime(entry.get("starts_at"))
        ends_at = parse_datetime(entry.get("ends_at"))
        themes = _theme_names(entry.get("themes"))
        return Hackathon.build(
            source=self.name,
            source_id=str(entry.get("uuid") or slug),
            kind=EventKind.hackathon,
            title=clean_text(entry.get("name")) or slug,
            tagline=clean_text(entry.get("tagline")),
            description=clean_text(entry.get("desc")),
            url=f"https://{subdomain}.devfolio.co" if subdomain else None,
            image_url=clean_text(entry.get("cover_img")),
            starts_at=starts_at,
            ends_at=ends_at,
            timezone=clean_text(entry.get("timezone")),
            location=clean_text(entry.get("location")),
            city=clean_text(entry.get("city")),
            country=clean_text(entry.get("country")),
            is_online=entry.get("is_online"),
            is_registration_open=_registration_open(setting),
            is_beginner_friendly=_beginner_friendly(themes),
            is_official=_bool(entry.get("devfolio_official")),
            themes=themes,
            participants_count=to_int(
                entry.get("participants_count") or entry.get("approx_participant")
            ),
            team_min=to_int(entry.get("team_min")),
            team_max=to_int(entry.get("team_size")),
            status=_derive_status(starts_at, ends_at),
            raw=entry,
        )


def _filter_for(status: str | None) -> str:
    normalized = (status or "").strip().lower()
    if normalized in {"upcoming", "open", "registration_open"}:
        return "upcoming"
    if normalized in {"live", "active", "ongoing"}:
        return "live"
    if normalized in {"past", "ended", "closed"}:
        return "past"
    return "all"


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _beginner_friendly(themes: list[str]) -> bool | None:
    if any("beginner" in theme.casefold() for theme in themes):
        return True
    return None


def _registration_open(setting: Any) -> bool | None:
    if not isinstance(setting, dict):
        return None
    starts_at = parse_datetime(setting.get("reg_starts_at"))
    ends_at = parse_datetime(setting.get("reg_ends_at"))
    if starts_at is None and ends_at is None:
        return None
    now = datetime.now(UTC)
    if starts_at and now < starts_at:
        return False
    return not (ends_at and now > ends_at)


def _theme_names(themes: Any) -> list[str]:
    if not isinstance(themes, list):
        return []
    names = [
        theme.get("name") if isinstance(theme, dict) else theme for theme in themes
    ]
    return unique_strings(names)


def _derive_status(starts_at: datetime | None, ends_at: datetime | None) -> str | None:
    if starts_at is None and ends_at is None:
        return None
    now = datetime.now(UTC)
    if starts_at and now < starts_at:
        return "upcoming"
    if ends_at and now > ends_at:
        return "past"
    return "live"
