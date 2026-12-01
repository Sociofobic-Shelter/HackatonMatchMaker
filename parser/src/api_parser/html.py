from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from typing import Any

_LD_JSON = re.compile(
    r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)


def iter_json_ld(html: str) -> Iterator[Any]:
    for match in _LD_JSON.finditer(html):
        payload = match.group(1).strip()
        if not payload:
            continue
        try:
            yield json.loads(payload)
        except json.JSONDecodeError:
            continue


def is_event(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    value = node.get("@type")
    types = (
        [value] if isinstance(value, str) else value if isinstance(value, list) else []
    )
    return any(
        isinstance(item, str)
        and (item in {"Event", "SocialEvent"} or item.endswith("Event"))
        for item in types
    )


def find_json_ld(html: str, predicate: Callable[[Any], bool]) -> Any | None:
    for document in iter_json_ld(html):
        for candidate in _walk(document):
            if isinstance(candidate, dict) and predicate(candidate):
                return candidate
    return None


def _walk(value: Any) -> Iterator[Any]:
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)
