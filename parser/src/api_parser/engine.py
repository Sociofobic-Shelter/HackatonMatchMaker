"""Единая точка входа для AI-модуля и загрузчика в БД.

Пример:
    from api_parser import Parser, SourceQuery

    with Parser(["devfolio", "devpost"]) as parser:
        result = parser.fetch(SourceQuery(limit=10, status="upcoming"), sort=True)

    for item in result.items:
        print(item.id, item.title, item.starts_at)

`Parser` сам создаёт HTTP-клиент и закрывает его в `close()` или при выходе
из `with`. Если источник падает, ошибка попадает в `FetchResult.errors`,
а остальные источники продолжают работать.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Self

from .http import HttpClient
from .models import FetchResult, Hackathon, SourceName, SourceQuery
from .sources import ADAPTERS, SourceAdapter


class Parser:
    """Опрашивает выбранные источники и возвращает нормализованные записи.

    - `sources=None` — использовать все доступные источники.
    - `dedupe=True` — убрать дубликаты по URL или по паре «название + дата».
    - `sort=True` — отсортировать по `starts_at`, записи без даты идут в конце.
    """

    def __init__(
        self,
        sources: Iterable[str | SourceName] | None = None,
        *,
        http: HttpClient | None = None,
    ) -> None:
        names = (
            list(ADAPTERS)
            if sources is None
            else [SourceName(source) for source in sources]
        )
        self._http = http or HttpClient()
        self._owns_http = http is None
        self._adapters: dict[SourceName, SourceAdapter] = {
            name: ADAPTERS[name](self._http) for name in names
        }

    @property
    def sources(self) -> list[str]:
        """Список имён источников, которые опрашивает этот экземпляр."""

        return [name.value for name in self._adapters]

    def fetch(
        self,
        query: SourceQuery | None = None,
        *,
        dedupe: bool = True,
        sort: bool = False,
    ) -> FetchResult:
        """Выполнить запрос.

        `query=None` означает параметры по умолчанию (`SourceQuery()`).
        При поиске или фильтре по статусу источники опрашиваются с запасом,
        поэтому `count` может быть меньше лимита при активной фильтрации.
        """

        query = query or SourceQuery()
        items: list[Hackathon] = []
        errors: dict[str, str] = {}
        needs_extra = bool(query.search) or (
            (query.status or "").strip().lower() in _TEMPORAL_STATUSES
        )
        fetch_query = (
            query.model_copy(update={"limit": max(query.limit * 5, 50)})
            if needs_extra
            else query
        )

        temporal_status = (query.status or "").strip().lower()
        status_filter = (
            temporal_status if temporal_status in _TEMPORAL_STATUSES else None
        )

        for name, adapter in self._adapters.items():
            try:
                source_items = adapter.fetch(fetch_query)
            except Exception as exc:  # noqa: BLE001
                errors[name.value] = f"{type(exc).__name__}: {exc}"
                continue
            if query.search:
                source_items = [
                    item for item in source_items if _matches(item, query.search)
                ]
            if status_filter:
                source_items = [
                    item
                    for item in source_items
                    if _temporal_matches(item, status_filter)
                ]
            items.extend(source_items[: query.limit])

        if dedupe:
            items = _dedupe(items)
        if sort:
            items.sort(key=_start_key)

        return FetchResult(
            query=query,
            count=len(items),
            items=items,
            errors=errors,
        )

    def close(self) -> None:
        for adapter in self._adapters.values():
            adapter.close()
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


_TEMPORAL_STATUSES = {
    "upcoming",
    "past",
    "ended",
    "closed",
    "live",
    "active",
    "ongoing",
}


def _temporal_matches(item: Hackathon, status: str) -> bool:
    now = datetime.now(UTC)
    starts, ends = item.starts_at, item.ends_at
    if status in {"upcoming", "open"}:
        return starts is None or starts >= now
    if status in {"past", "ended", "closed"}:
        return ends is not None and ends < now
    return bool(starts and starts <= now and (ends is None or ends >= now))


def _matches(item: Hackathon, needle: str) -> bool:
    haystack = " ".join(
        part
        for part in (
            item.title,
            item.tagline,
            item.description,
            item.location,
            item.city,
            item.country,
            item.organizer,
            " ".join(item.themes),
            " ".join(item.tags),
        )
        if part
    ).casefold()
    return needle.casefold() in haystack


def _dedupe(items: list[Hackathon]) -> list[Hackathon]:
    seen: set[tuple] = set()
    result: list[Hackathon] = []
    for item in items:
        keys = [_title_key(item)]
        if item.url:
            keys.append(("url", item.url.rstrip("/").casefold()))
        if any(key in seen for key in keys):
            continue
        seen.update(keys)
        result.append(item)
    return result


def _title_key(item: Hackathon) -> tuple:
    day = item.starts_at.date().isoformat() if item.starts_at else ""
    return ("title", item.title.casefold().strip(), day)


def _start_key(item: Hackathon) -> tuple[bool, datetime]:
    return (item.starts_at is None, item.starts_at or datetime.max)
