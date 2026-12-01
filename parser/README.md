# Hackathon Parser

Нормализующий парсер источников хакатонов и tech-событий для HackathonMatchMaker.
Собирает данные с разных площадок, приводит их к одной Pydantic-модели и отдаёт
dict/JSON, который можно передать в AI tool или загрузить в базу.

## Источники

| Источник | Что берём | Как |
| --- | --- | --- |
| `devpost` | хакатоны | публичный API + schema.org JSON-LD |
| `devfolio` | хакатоны | публичный JSON `api.devfolio.co` |
| `lablab` | AI-хакатоны | schema.org JSON-LD с `starfieldlabs.ai` |
| `kaggle` | соревнования | официальный API при наличии ключей, иначе web endpoint |
| `luma` | события | публичный JSON `api.lu.ma` (discover/calendar) |
| `eventbrite` | события | публичные страницы поиска + JSON-LD |

## Установка

```bash
cd parser
uv sync --extra dev
```

Быстрый вывод информации о хакатонах:

```bash
uv run python examples/show_hackathons.py
```

## Python API

```python
from api_parser import Parser, SourceQuery, result_to_json

with Parser(["devpost", "devfolio", "lablab"]) as parser:
    result = parser.fetch(SourceQuery(limit=10, status="upcoming"), sort=True)

print(result_to_json(result))
for item in result.items:
    print(item.id, item.source, item.title, item.starts_at)
```

`Parser.fetch()` возвращает `FetchResult` с полями `items`, `count`, `errors`
и `query`. Ошибка одного источника не ломает остальные — она попадает в
`errors`.

## Формат данных

Каждый элемент нормализуется в `Hackathon`:

```json
{
  "id": "devfolio:4d73b335...",
  "source": "devfolio",
  "source_id": "4d73b335...",
  "kind": "hackathon",
  "title": "UDAYA 2.O",
  "tagline": null,
  "description": "...",
  "url": "https://udaya-2-o.devfolio.co",
  "image_url": "https://...",
  "starts_at": "2026-12-04T02:15:00Z",
  "ends_at": "2026-12-04T14:15:00Z",
  "timezone": null,
  "location": "Bengaluru, India",
  "city": "Bengaluru",
  "country": "India",
  "is_online": false,
  "is_free": null,
  "is_registration_open": true,
  "is_sold_out": null,
  "requires_approval": null,
  "is_invite_only": null,
  "is_beginner_friendly": null,
  "is_team_event": null,
  "is_official": null,
  "is_waitlist_enabled": null,
  "themes": ["Design", "AI"],
  "tags": [],
  "prize": null,
  "participants_count": null,
  "registrations_count": null,
  "team_min": null,
  "team_max": null,
  "status": "upcoming",
  "organizer": null,
  "fetched_at": "2026-12-01T20:12:55Z"
}
```

Булевы флаги означают только то, что сообщил источник: `null` — «неизвестно»,
а не «нет». Например, `is_free = false` ставится, когда источник явно указал
платное участие, а не когда цена просто не пришла.

Сериализация: `result_to_json`, `items_to_jsonl`, `items_to_csv`.

## Параметры запроса

- `limit` — максимум элементов на источник.
- `pages` — сколько страниц запрашивать.
- `status` — `open`, `upcoming`, `live`, `past` и т.п.
- `search` — фильтр по title/description/themes/location.
- `location` — город/place slug для Luma и Eventbrite (`sf`, `new-york`).
- `latitude` / `longitude` — geo-scope для Luma.
- `calendar_id` — id календаря Luma вместо discovery.

## Kaggle

Публичный web endpoint отдаёт ограниченный набор соревнований. Для полного и
актуального списка задайте ключи:

```bash
export KAGGLE_USERNAME=...
export KAGGLE_KEY=...
```

## Разработка

```bash
uv run pytest
uvx ruff check src tests examples
uvx ruff format src tests examples
```
