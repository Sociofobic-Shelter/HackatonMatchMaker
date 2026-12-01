from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..html import find_json_ld, is_event
from ..http import HttpError
from ..models import EventKind, Hackathon, SourceName, SourceQuery
from ..utils import clean_text, parse_datetime, slugify
from .base import SourceAdapter

BASE_URL = "https://www.eventbrite.com/d/{location}/{term}/"
_ID_IN_URL = re.compile(r"-tickets-(\d+)")
_MAX_WORKERS = 6


class EventbriteSource(SourceAdapter):
    description = "Eventbrite events (public search pages, schema.org JSON-LD)"
    name = SourceName.eventbrite

    def fetch(self, query: SourceQuery) -> list[Hackathon]:
        events = self._collect(query)
        if not events:
            return []
        with ThreadPoolExecutor(max_workers=_MAX_WORKERS) as pool:
            return list(pool.map(self._to_model, events[: query.limit]))

    def _collect(self, query: SourceQuery) -> list[dict[str, Any]]:
        term = slugify(query.search or "hackathon") or "hackathon"
        location = slugify(query.location or "online") or "online"
        events: list[dict[str, Any]] = []
        seen: set[str] = set()
        for page in range(1, query.pages + 1):
            params = {"page": page} if page > 1 else None
            html = self.http.get_text(
                BASE_URL.format(location=location, term=term), params=params
            )
            page_events = _extract_events(html)
            if page_events is None:
                raise HttpError(
                    "Eventbrite returned a page without JSON-LD events "
                    "(bot challenge or markup change)"
                )
            for event in page_events:
                url = clean_text(event.get("url"))
                source_id = _source_id(url) or slugify(
                    clean_text(event.get("name")) or "event"
                )
                if source_id in seen:
                    continue
                seen.add(source_id)
                events.append(event)
                if len(events) >= query.limit:
                    return events
        return events

    def _to_model(self, event: dict[str, Any]) -> Hackathon:
        url = clean_text(event.get("url"))
        detail = self._fetch_detail(url)
        event = {**event, **detail} if detail else event
        source_id = _source_id(url) or slugify(clean_text(event.get("name")) or "event")
        location = event.get("location") or {}
        attendance = str(event.get("eventAttendanceMode") or "")
        is_online = "Online" in attendance or (
            isinstance(location, dict) and location.get("@type") == "VirtualLocation"
        )
        address = location.get("address") if isinstance(location, dict) else None
        address = address if isinstance(address, dict) else {}
        starts_at = parse_datetime(event.get("startDate"))
        ends_at = parse_datetime(event.get("endDate"))
        is_free, is_sold_out, is_registration_open = _offer_flags(event.get("offers"))

        return Hackathon.build(
            source=self.name,
            source_id=source_id,
            kind=EventKind.event,
            title=clean_text(event.get("name")) or source_id,
            description=clean_text(event.get("description")),
            url=url,
            image_url=_image_url(event.get("image")),
            starts_at=starts_at,
            ends_at=ends_at,
            location=_location_text(location, is_online),
            city=clean_text(address.get("addressLocality")),
            country=clean_text(address.get("addressCountry")),
            is_online=is_online,
            is_free=is_free,
            is_registration_open=is_registration_open,
            is_sold_out=is_sold_out,
            status=_schema_status(event.get("eventStatus")),
            organizer=clean_text((event.get("organizer") or {}).get("name")),
            raw=event,
        )

    def _fetch_detail(self, url: str | None) -> dict[str, Any]:
        if not url:
            return {}
        try:
            html = self.http.get_text(url)
        except Exception:  # noqa: BLE001
            return {}
        return find_json_ld(html, is_event) or {}


def _extract_events(html: str) -> list[dict[str, Any]] | None:
    item_list = find_json_ld(html, lambda node: node.get("@type") == "ItemList")
    if item_list is None:
        return None
    events: list[dict[str, Any]] = []
    for element in item_list.get("itemListElement") or []:
        if not isinstance(element, dict):
            continue
        event = element.get("item", element)
        if isinstance(event, dict) and is_event(event):
            events.append(event)
    return events


def _source_id(url: str | None) -> str | None:
    if not url:
        return None
    match = _ID_IN_URL.search(url)
    return match.group(1) if match else None


def _image_url(value: Any) -> str | None:
    if isinstance(value, list) and value:
        return clean_text(value[0])
    return clean_text(value)


def _offer_flags(offers: Any) -> tuple[bool | None, bool | None, bool | None]:
    if isinstance(offers, dict):
        offers = [offers]
    if not isinstance(offers, list) or not offers:
        return None, None, None

    prices: list[float] = []
    states: set[str] = set()
    for offer in offers:
        if not isinstance(offer, dict):
            continue
        for key in ("lowPrice", "price", "highPrice"):
            price = _price(offer.get(key))
            if price is not None:
                prices.append(price)
        state = _schema_status(offer.get("availability"))
        if state:
            states.add(state)

    is_free = all(price == 0 for price in prices) if prices else None
    if states:
        is_sold_out = states <= {"SoldOut"}
        is_registration_open = bool(
            states & {"InStock", "PreSale", "LimitedAvailability"}
        )
    else:
        is_sold_out = None
        is_registration_open = None
    return is_free, is_sold_out, is_registration_open


def _price(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _location_text(location: Any, is_online: bool) -> str | None:
    if is_online:
        return "Online"
    if not isinstance(location, dict):
        return None
    name = clean_text(location.get("name"))
    address = location.get("address")
    if isinstance(address, dict):
        parts = [
            address.get("streetAddress"),
            address.get("addressLocality"),
            address.get("addressRegion"),
        ]
        address_text = clean_text(", ".join(str(p) for p in parts if p))
    else:
        address_text = clean_text(address)
    return ", ".join(part for part in (name, address_text) if part) or None


def _schema_status(value: Any) -> str | None:
    text = clean_text(value)
    return text.rsplit("/", 1)[-1] if text else None


__all__ = ["EventbriteSource"]
