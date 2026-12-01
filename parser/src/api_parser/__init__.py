"""Публичный API парсера для AI-модуля и загрузчика в БД.

Основные объекты: `Parser`, `SourceQuery`, `Hackathon`, `FetchResult`.
Функции сериализации: `result_to_json`, `result_to_dict`, `items_to_jsonl`,
`items_to_csv`. Импортировать нужно именно из `api_parser`, а не из
внутренних подмодулей.
"""

from .engine import Parser
from .models import (
    EventKind,
    FetchResult,
    Hackathon,
    SourceName,
    SourceQuery,
)
from .serialization import (
    items_to_csv,
    items_to_jsonl,
    result_to_dict,
    result_to_json,
)

__version__ = "0.2.0"

__all__ = [
    "EventKind",
    "FetchResult",
    "Hackathon",
    "Parser",
    "SourceName",
    "SourceQuery",
    "items_to_csv",
    "items_to_jsonl",
    "result_to_dict",
    "result_to_json",
]
