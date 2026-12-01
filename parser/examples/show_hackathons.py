"""Необязательный пример: вывести первые записи из всех источников.

Запуск: `uv run python examples/show_hackathons.py`.
Нужны установленные зависимости (`uv sync`) и доступ в сеть.
"""

from __future__ import annotations

import sys

from api_parser import Parser, SourceQuery


def main() -> int:
    with Parser() as parser:
        result = parser.fetch(SourceQuery(limit=5), sort=True)

    for item in result.items:
        print(f"[{item.source.value}] {item.title}")
        print(f"  kind:   {item.kind.value}")
        print(f"  when:   {item.starts_at} -> {item.ends_at}")
        print(f"  place:  {item.location or 'unknown'} (online={item.is_online})")
        print(f"  url:    {item.url}")
        print()

    print(f"total: {result.count}")
    for source, error in result.errors.items():
        print(f"[{source}] {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
