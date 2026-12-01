"""Сериализация для передачи в AI-модуль и загрузки в БД.

- `result_to_dict` / `result_to_json` — весь `FetchResult` (включая ошибки).
  Удобно для ответа AI-инструменту или сохранения результата целиком.
- `items_to_jsonl` — по одной записи на строку, удобно для потоковой
  загрузки в БД.
- `items_to_csv` — плоская таблица для Excel/аналитики; поля `themes`
  и `tags` склеиваются через `;`.

`None`-поля при сериализации опускаются, `raw` не выгружается.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from .models import FetchResult, Hackathon

CSV_FIELDS = (
    "id",
    "source",
    "source_id",
    "kind",
    "title",
    "tagline",
    "url",
    "starts_at",
    "ends_at",
    "timezone",
    "location",
    "city",
    "country",
    "is_online",
    "is_free",
    "is_registration_open",
    "is_sold_out",
    "requires_approval",
    "is_invite_only",
    "is_beginner_friendly",
    "is_team_event",
    "is_official",
    "is_waitlist_enabled",
    "themes",
    "tags",
    "prize",
    "participants_count",
    "registrations_count",
    "team_min",
    "team_max",
    "status",
    "organizer",
    "fetched_at",
)


def result_to_dict(result: FetchResult) -> dict[str, Any]:
    """Превратить результат в dict, готовый для JSON/БД."""

    return result.model_dump(mode="json", exclude_none=True)


def result_to_json(result: FetchResult, *, indent: int = 2) -> str:
    """Сериализовать результат в JSON-строку."""

    return json.dumps(result_to_dict(result), ensure_ascii=False, indent=indent)


def items_to_jsonl(items: list[Hackathon]) -> str:
    """Одна JSON-запись на строку — формат для потоковой загрузки."""

    lines = [
        json.dumps(
            item.model_dump(mode="json", exclude_none=True),
            ensure_ascii=False,
        )
        for item in items
    ]
    return "\n".join(lines)


def items_to_csv(items: list[Hackathon]) -> str:
    """Выгрузить записи в CSV с заголовком и фиксированным набором колонок."""

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for item in items:
        row = item.model_dump(mode="json", exclude_none=True)
        for key in ("themes", "tags"):
            if isinstance(row.get(key), list):
                row[key] = ";".join(row[key])
        writer.writerow({key: row.get(key, "") for key in CSV_FIELDS})
    return buffer.getvalue()
