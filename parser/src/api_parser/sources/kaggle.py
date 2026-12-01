from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

from ..models import EventKind, Hackathon, SourceName, SourceQuery
from ..utils import clean_text, parse_datetime, to_int, unique_strings
from .base import SourceAdapter

V1_URL = "https://www.kaggle.com/api/v1/competitions/list"
WEB_URL = (
    "https://www.kaggle.com/api/i/competitions.CompetitionService/ListCompetitions"
)


class KaggleSource(SourceAdapter):
    description = "Kaggle competitions (official API with KAGGLE_USERNAME/KAGGLE_KEY, else public web endpoint)"
    name = SourceName.kaggle

    def fetch(self, query: SourceQuery) -> list[Hackathon]:
        username = os.getenv("KAGGLE_USERNAME")
        key = os.getenv("KAGGLE_KEY")
        if username and key:
            return self._fetch_v1(query, username, key)
        return self._fetch_web(query)

    def _fetch_v1(self, query: SourceQuery, username: str, key: str) -> list[Hackathon]:
        items: list[Hackathon] = []
        seen: set[str] = set()
        for page in range(1, query.pages + 1):
            payload = self.http.request(
                "GET",
                V1_URL,
                params={
                    "group": "general",
                    "sortBy": "recentlyCreated",
                    "page": page,
                    "search": query.search or "",
                },
                auth=(username, key),
            ).json()
            if not isinstance(payload, list) or not payload:
                break
            for entry in payload:
                model = self._from_v1(entry)
                if model.source_id in seen:
                    continue
                seen.add(model.source_id)
                items.append(model)
                if len(items) >= query.limit:
                    return items
        return items

    def _fetch_web(self, query: SourceQuery) -> list[Hackathon]:
        items: list[Hackathon] = []
        seen: set[str] = set()
        for page in range(1, query.pages + 1):
            payload = self.http.post_json(
                WEB_URL,
                json={
                    "page": page,
                    "pageSize": min(query.limit, 50),
                    "sortBy": "COMPETITION_SORT_BY_RECENTLY_CREATED",
                },
                headers={"User-Agent": "Mozilla/5.0"},
            )
            results = payload.get("competitions") or []
            if not results:
                break
            for entry in results:
                model = self._from_web(entry)
                if model.source_id in seen:
                    continue
                seen.add(model.source_id)
                items.append(model)
                if len(items) >= query.limit:
                    return items
        return items

    def _from_v1(self, entry: dict[str, Any]) -> Hackathon:
        source_id = str(entry.get("id") or _slug(entry.get("ref")))
        starts_at = parse_datetime(entry.get("enabledDate"))
        ends_at = parse_datetime(entry.get("deadline"))
        team_max = to_int(entry.get("maxTeamSize"))
        return Hackathon.build(
            source=self.name,
            source_id=source_id,
            kind=EventKind.competition,
            title=clean_text(entry.get("title")) or source_id,
            tagline=clean_text(entry.get("description")),
            description=clean_text(entry.get("description")),
            url=_url(entry.get("url") or entry.get("ref"), source_id),
            image_url=clean_text(entry.get("thumbnailImageUrl")),
            starts_at=starts_at,
            ends_at=ends_at,
            is_online=True,
            is_free=True,
            is_registration_open=_registration_open(entry, ends_at),
            is_team_event=_team_event(team_max),
            themes=_tag_names(entry.get("tags")),
            tags=_meta_tags(entry),
            prize=_reward_text(entry.get("reward")),
            participants_count=to_int(
                entry.get("teamCount") or entry.get("totalTeams")
            ),
            registrations_count=to_int(entry.get("totalJoinedUsers")),
            team_max=team_max,
            status=clean_text(entry.get("category"))
            or _derive_status(starts_at, ends_at),
            organizer=clean_text(entry.get("organizationName")),
            raw=entry,
        )

    def _from_web(self, entry: dict[str, Any]) -> Hackathon:
        slug = clean_text(entry.get("competitionName")) or str(entry.get("id") or "")
        source_id = str(entry.get("id") or slug)
        starts_at = parse_datetime(entry.get("dateEnabled"))
        ends_at = parse_datetime(entry.get("deadline"))
        team_max = to_int(entry.get("maxTeamSize"))
        return Hackathon.build(
            source=self.name,
            source_id=source_id,
            kind=EventKind.competition,
            title=clean_text(entry.get("title")) or slug,
            tagline=clean_text(entry.get("briefDescription")),
            description=clean_text(entry.get("briefDescription")),
            url=f"https://www.kaggle.com/competitions/{slug}" if slug else None,
            starts_at=starts_at,
            ends_at=ends_at,
            is_online=True,
            is_free=True,
            is_registration_open=_registration_open(entry, ends_at),
            is_team_event=_team_event(team_max),
            themes=_tag_names(entry.get("categories")),
            tags=_meta_tags(entry),
            prize=_reward_text(entry.get("reward")),
            participants_count=to_int(
                entry.get("totalCompetitors") or entry.get("totalTeams")
            ),
            registrations_count=to_int(entry.get("totalJoinedUsers")),
            team_max=team_max,
            status=_derive_status(starts_at, ends_at),
            organizer=clean_text(entry.get("hostName")),
            raw=entry,
        )


def _meta_tags(entry: dict[str, Any]) -> list[str]:
    evaluation = entry.get("evaluationAlgorithm")
    license_info = entry.get("license")
    values = [
        evaluation.get("name") if isinstance(evaluation, dict) else None,
        license_info.get("name") if isinstance(license_info, dict) else None,
    ]
    return unique_strings(values)


def _reward_text(reward: Any) -> str | None:
    if isinstance(reward, dict):
        quantity = reward.get("quantity")
        currency = clean_text(reward.get("id"))
        if quantity is not None:
            return f"{quantity} {currency}".strip() if currency else str(quantity)
        return None
    return clean_text(reward)


def _url(value: Any, source_id: str) -> str | None:
    url = clean_text(value)
    if not url:
        return None
    if url.startswith("/"):
        return f"https://www.kaggle.com{url}"
    if "://" not in url and source_id:
        return f"https://www.kaggle.com/{url.lstrip('/')}"
    return url


def _team_event(team_max: int | None) -> bool | None:
    return None if team_max is None else team_max > 1


def _registration_open(entry: dict[str, Any], ends_at: datetime | None) -> bool | None:
    explicit = parse_datetime(entry.get("prohibitNewEntrantsExplicitDeadline"))
    deadline = explicit or ends_at
    if deadline is None:
        return None
    return datetime.now(UTC) <= deadline


def _tag_names(tags: Any) -> list[str]:
    if not isinstance(tags, list):
        return []
    names = [tag.get("name") if isinstance(tag, dict) else tag for tag in tags]
    return unique_strings(names)


def _slug(ref: Any) -> str:
    text = clean_text(ref)
    return text.rstrip("/").rsplit("/", 1)[-1] if text else ""


def _derive_status(starts_at: datetime | None, ends_at: datetime | None) -> str | None:
    if starts_at is None and ends_at is None:
        return None
    now = datetime.now(UTC)
    if starts_at and now < starts_at:
        return "upcoming"
    if ends_at and now > ends_at:
        return "past"
    return "live"
