from __future__ import annotations

from typing import Any

from ..models import EventKind, Hackathon, SourceName, SourceQuery
from ..utils import clean_text, parse_datetime, to_bool, to_int, unique_strings
from .base import SourceAdapter

API_URL = "https://api.lu.ma"


class LumaSource(SourceAdapter):
    description = "Luma events (public discover/calendar JSON API)"
    name = SourceName.luma

    def fetch(self, query: SourceQuery) -> list[Hackathon]:
        path, params = self._target(query)
        items: list[Hackathon] = []
        cursor: str | None = None
        for _ in range(query.pages):
            page_params = dict(params)
            page_params["pagination_limit"] = min(query.limit, 50)
            if cursor:
                page_params["pagination_cursor"] = cursor
            payload = self.http.get_json(f"{API_URL}/{path}", params=page_params)
            entries = payload.get("entries") or []
            for entry in entries:
                items.append(self._to_model(entry))
                if len(items) >= query.limit:
                    return items
            if not payload.get("has_more"):
                break
            cursor = payload.get("next_cursor")
            if not cursor:
                break
        return items

    def _target(self, query: SourceQuery) -> tuple[str, dict[str, Any]]:
        if query.calendar_id:
            return "calendar/get-items", {
                "calendar_api_id": query.calendar_id,
                "period": _period(query.status),
            }

        if query.location:
            resolved = self.http.get_json(
                f"{API_URL}/url", params={"url": query.location}
            )
            kind = resolved.get("kind")
            data = resolved.get("data") or {}
            if kind == "calendar":
                calendar = data.get("calendar") or {}
                return "calendar/get-items", {
                    "calendar_api_id": calendar.get("api_id"),
                    "period": _period(query.status),
                }
            if kind == "discover-place":
                place = data.get("place") or {}
                return "discover/get-paginated-events", {
                    "discover_place_api_id": place.get("api_id")
                }
            if kind == "category":
                category = data.get("category") or {}
                params: dict[str, Any] = {
                    "discover_category_api_id": category.get("api_id")
                }
                if query.latitude is not None and query.longitude is not None:
                    params["latitude"] = query.latitude
                    params["longitude"] = query.longitude
                return "discover/get-paginated-events", params

        params = {}
        if query.latitude is not None and query.longitude is not None:
            params["latitude"] = query.latitude
            params["longitude"] = query.longitude
        return "discover/get-paginated-events", params

    def _to_model(self, entry: dict[str, Any]) -> Hackathon:
        event = entry.get("event") or {}
        calendar = entry.get("calendar") or {}
        geo = event.get("geo_address_info") or {}
        location_type = clean_text(event.get("location_type")) or ""
        is_online = location_type in {"online", "virtual"} or bool(
            event.get("virtual_info")
        )
        source_id = str(event.get("api_id") or entry.get("api_id") or "")
        url_slug = clean_text(event.get("url"))
        is_free, is_sold_out, requires_approval, is_registration_open = _ticket_flags(
            entry.get("ticket_info")
        )
        is_waitlist_enabled = _bool(event.get("waitlist_enabled"))
        if is_waitlist_enabled is None:
            is_waitlist_enabled = _bool(entry.get("waitlist_active"))
        return Hackathon.build(
            source=self.name,
            source_id=source_id,
            kind=EventKind.event,
            title=clean_text(event.get("name")) or source_id,
            description=clean_text(calendar.get("description_short")),
            url=f"https://lu.ma/{url_slug}" if url_slug else None,
            image_url=_image_url(event.get("cover_url") or entry.get("cover_image")),
            starts_at=parse_datetime(event.get("start_at") or entry.get("start_at")),
            ends_at=parse_datetime(event.get("end_at")),
            timezone=clean_text(event.get("timezone")),
            location=_location_text(geo, is_online),
            city=clean_text(geo.get("city")),
            country=clean_text(geo.get("country")),
            is_online=is_online,
            is_free=is_free,
            is_registration_open=is_registration_open,
            is_sold_out=is_sold_out,
            requires_approval=requires_approval,
            is_official=_bool(calendar.get("is_verified")),
            is_waitlist_enabled=is_waitlist_enabled,
            participants_count=to_int(entry.get("guest_count")),
            status=_ticket_status(entry.get("ticket_info")),
            organizer=clean_text(calendar.get("name"))
            or _host_names(entry.get("hosts")),
            raw=entry,
        )


def _bool(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _ticket_flags(
    ticket: Any,
) -> tuple[bool | None, bool | None, bool | None, bool | None]:
    if not isinstance(ticket, dict):
        return None, None, None, None
    is_free = _bool(ticket.get("is_free"))
    is_sold_out = _bool(ticket.get("is_sold_out"))
    requires_approval = _bool(ticket.get("require_approval"))
    is_registration_open = None if is_sold_out is None else not is_sold_out
    return is_free, is_sold_out, requires_approval, is_registration_open


def _period(status: str | None) -> str:
    normalized = (status or "").strip().lower()
    return "past" if normalized in {"past", "ended", "closed"} else "future"


def _location_text(geo: dict[str, Any], is_online: bool) -> str | None:
    if is_online:
        return "Online"
    return (
        clean_text(geo.get("full_address"))
        or clean_text(geo.get("city_state"))
        or clean_text(geo.get("city"))
    )


def _image_url(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("url", "url_medium", "url_large", "url_small"):
            if clean_text(value.get(key)):
                return clean_text(value.get(key))
        return None
    return clean_text(value)


def _ticket_status(ticket: Any) -> str | None:
    if not isinstance(ticket, dict):
        return None
    if to_bool(ticket.get("is_sold_out")):
        return "sold_out"
    if to_bool(ticket.get("require_approval")):
        return "approval_required"
    return "open"


def _host_names(hosts: Any) -> str | None:
    if not isinstance(hosts, list):
        return None
    names = [host.get("name") for host in hosts if isinstance(host, dict)]
    cleaned = unique_strings(names)
    return ", ".join(cleaned) if cleaned else None
