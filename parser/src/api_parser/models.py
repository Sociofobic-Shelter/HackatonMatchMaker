"""Модели данных, общие для парсера, AI-модуля и загрузчика в БД.

Что использовать:
- `SourceQuery` — входные параметры запроса к `Parser.fetch()`.
- `Hackathon` — одна нормализованная запись (хакатон, соревнование или событие).
- `FetchResult` — ответ парсера: `items`, `count`, `errors` и исходный `query`.
- `SourceName` / `EventKind` — допустимые значения источника и типа записи.

Все даты — timezone-aware `datetime` в UTC. Поля, которых нет у источника,
равны `None` (списки — пустые). `raw` хранит исходный ответ источника,
исключён из сериализации и нужен только для отладки.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field


def utcnow() -> datetime:
    return datetime.now(UTC)


class SourceName(str, Enum):
    """Источники, которые умеет опрашивать парсер."""

    devpost = "devpost"
    devfolio = "devfolio"
    lablab = "lablab"
    kaggle = "kaggle"
    luma = "luma"
    eventbrite = "eventbrite"


class EventKind(str, Enum):
    """Тип записи: хакатон, соревнование или обычное событие."""

    hackathon = "hackathon"
    competition = "competition"
    event = "event"


class SourceQuery(BaseModel):
    """Параметры запроса. Все поля необязательны, кроме `limit` и `pages`.

    - `limit` — максимум записей от одного источника.
    - `pages` — сколько страниц листать в источнике.
    - `status` — фильтр по датам: `upcoming`, `live`, `past` (регистр не важен).
    - `search` — подстрока для поиска по title/description/tags/location.
    - `location` — город или slug площадки (Luma, Eventbrite).
    - `latitude`/`longitude` — координаты для гео-зависимых источников (Luma).
    - `calendar_id` — id календаря Luma вместо города.
    """

    limit: int = Field(default=20, ge=1)
    pages: int = Field(default=1, ge=1)
    status: str | None = None
    search: str | None = None
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    calendar_id: str | None = None


class Hackathon(BaseModel):
    """Одна нормализованная запись из любого источника.

    `id` уникален в рамках парсера (`source:source_id`) и подходит как ключ
    для БД. `kind` показывает, что это: хакатон, соревнование или событие.
    `status` — строковый статус источника (для Devfolio/Kaggle он вычисляется
    по датам). `starts_at`/`ends_at` могут быть `None`, если источник не отдаёт
    даты. `raw` исключён из JSON/CSV и предназначен только для отладки.

    Булевы флаги заполняются по возможности источника; `None` означает
    «источник не сообщил», а не «нет». Это важно для фильтрации:
    - `is_online` — событие онлайн.
    - `is_free` — участие бесплатное.
    - `is_registration_open` — регистрация/приём заявок открыты.
    - `is_sold_out` — билеты/места закончились.
    - `requires_approval` — регистрация требует одобрения организатора.
    - `is_invite_only` — только по приглашению.
    - `is_beginner_friendly` — явно заявлено для новичков.
    - `is_team_event` — предполагает команды (есть team-поля или флаг).
    - `is_official` — официальный/верифицированный статус площадки.
    - `is_waitlist_enabled` — доступен лист ожидания.
    """

    model_config = ConfigDict(extra="ignore")

    id: str
    source: SourceName
    source_id: str
    kind: EventKind = EventKind.hackathon
    title: str
    tagline: str | None = None
    description: str | None = None
    url: str | None = None
    image_url: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    dates_text: str | None = None
    timezone: str | None = None
    location: str | None = None
    city: str | None = None
    country: str | None = None
    is_online: bool | None = None
    is_free: bool | None = None
    is_registration_open: bool | None = None
    is_sold_out: bool | None = None
    requires_approval: bool | None = None
    is_invite_only: bool | None = None
    is_beginner_friendly: bool | None = None
    is_team_event: bool | None = None
    is_official: bool | None = None
    is_waitlist_enabled: bool | None = None
    themes: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    prize: str | None = None
    participants_count: int | None = None
    registrations_count: int | None = None
    team_min: int | None = None
    team_max: int | None = None
    status: str | None = None
    organizer: str | None = None
    fetched_at: datetime = Field(default_factory=utcnow)
    raw: dict[str, Any] | None = Field(default=None, exclude=True, repr=False)

    @classmethod
    def build(cls, *, source: SourceName, source_id: str, **values: Any) -> Self:
        """Создать запись и автоматически заполнить `id` из `source` и `source_id`."""

        return cls(
            id=f"{source.value}:{source_id}",
            source=source,
            source_id=source_id,
            **values,
        )


class FetchResult(BaseModel):
    """Результат `Parser.fetch()`.

    `items` уже нормализованы и (по умолчанию) дедуплицированы. `errors` —
    ошибки отдельных источников; они не прерывают общий запрос. `query` —
    фактические параметры запроса, `generated_at` — время формирования ответа.
    """

    generated_at: datetime = Field(default_factory=utcnow)
    query: SourceQuery
    count: int
    items: list[Hackathon] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)
