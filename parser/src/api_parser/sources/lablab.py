from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from ..html import find_json_ld, is_event
from ..models import EventKind, Hackathon, SourceName, SourceQuery
from ..utils import clean_text, parse_datetime
from .base import SourceAdapter

BASE_URL = "https://starfieldlabs.ai"
LIST_URL = f"{BASE_URL}/ai-hackathons"
_MAX_DETAILS = 60
_MAX_WORKERS = 6


class LablabSource(SourceAdapter):
    description = "lablab.ai / Starfield Labs AI hackathons (schema.org JSON-LD)"
    name = SourceName.lablab

    def fetch(self, query: SourceQuery) -> list[Hackathon]:
        entries = self._list_entries(query)
        if not entries:
            return []

        detail_limit = min(len(entries), max(query.limit * 5, 40), _MAX_DETAILS)
        with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
            items = list(pool.map(self._fetch_entry, entries[:detail_limit]))

        result: list[Hackathon] = []
        for item in items:
            if item is None:
                continue
            if not _status_matches(item, query.status):
                continue
            result.append(item)
            if len(result) >= query.limit:
                break
        return result

    def _list_entries(self, query: SourceQuery) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for page in range(1, query.pages + 1):
            url = LIST_URL if page == 1 else f"{LIST_URL}?page={page}"
            try:
                html = self.http.get_text(url)
            except Exception:
                if page == 1:
                    raise
                break
            for entry in _extract_list(html):
                entry_url = clean_text(entry.get("url"))
                key = entry_url or (clean_text(entry.get("name")) or "").casefold()
                if not key or key in seen:
                    continue
                seen.add(key)
                entries.append(entry)
        return entries

    def _fetch_entry(self, entry: dict[str, Any]) -> Hackathon | None:
        url = clean_text(entry.get("url"))
        if not url:
            return None
        event: dict[str, Any] | None = None
        try:
            html = self.http.get_text(url)
            event = find_json_ld(html, is_event)
        except Exception:  # noqa: BLE001
            event = None

        return _to_model(url, entry, event or {})


def _extract_list(html: str) -> list[dict[str, Any]]:
    document = find_json_ld(html, lambda node: node.get("@type") == "CollectionPage")
    if not document:
        document = find_json_ld(html, lambda node: node.get("@type") == "ItemList")
    if not document:
        return []
    item_list = document.get("mainEntity", document)
    elements = item_list.get("itemListElement") or []
    return [element for element in elements if isinstance(element, dict)]


def _to_model(url: str, entry: dict[str, Any], event: dict[str, Any]) -> Hackathon:
    parsed = urlparse(url)
    source_id = parsed.path.rstrip("/").rsplit("/", 1)[-1] or url
    starts_at = parse_datetime(event.get("startDate"))
    ends_at = parse_datetime(event.get("endDate"))
    location = event.get("location") or {}
    attendance = str(event.get("eventAttendanceMode") or "")
    is_online = "Online" in attendance or location.get("@type") == "VirtualLocation"
    description = clean_text(event.get("description"))

    return Hackathon.build(
        source=SourceName.lablab,
        source_id=source_id,
        kind=EventKind.hackathon,
        title=clean_text(event.get("name"))
        or clean_text(entry.get("name"))
        or source_id,
        description=description,
        url=url,
        image_url=clean_text(event.get("image")),
        starts_at=starts_at,
        ends_at=ends_at,
        location=_location_text(location, is_online),
        is_online=is_online,
        is_free=_free_from_text(description),
        status=_schema_status(event.get("eventStatus")),
        organizer=clean_text((event.get("organizer") or {}).get("name")),
        raw=event or entry,
    )


def _free_from_text(description: str | None) -> bool | None:
    if not description:
        return None
    text = description.casefold()
    if any(
        phrase in text
        for phrase in ("free to join", "free to participate", "free to enter")
    ):
        return True
    if any(
        phrase in text for phrase in ("registration fee", "entry fee", "paid entry")
    ):
        return False
    return None


def _location_text(location: Any, is_online: bool) -> str | None:
    if not isinstance(location, dict):
        return "Online" if is_online else None
    if location.get("@type") == "VirtualLocation":
        return "Online"
    name = clean_text(location.get("name"))
    address = location.get("address")
    if isinstance(address, dict):
        parts = [
            address.get("streetAddress"),
            address.get("addressLocality"),
            address.get("addressRegion"),
            address.get("addressCountry"),
        ]
        address_text = clean_text(", ".join(str(p) for p in parts if p))
    else:
        address_text = clean_text(address)
    return ", ".join(part for part in (name, address_text) if part) or None


def _schema_status(value: Any) -> str | None:
    text = clean_text(value)
    return text.rsplit("/", 1)[-1] if text else None


def _status_matches(item: Hackathon, status: str | None) -> bool:
    normalized = (status or "").strip().lower()
    if normalized in {"", "all", "any"}:
        return True
    now = datetime.now(UTC)
    if normalized in {"upcoming", "open", "registration_open"}:
        return item.starts_at is None or item.starts_at >= now
    if normalized in {"past", "ended", "closed"}:
        return item.ends_at is not None and item.ends_at < now
    if normalized in {"live", "active", "ongoing"}:
        starts = item.starts_at
        ends = item.ends_at
        return bool(starts and starts <= now and (ends is None or ends >= now))
    return True
