from __future__ import annotations

from ..models import SourceName
from .base import SourceAdapter
from .devfolio import DevfolioSource
from .devpost import DevpostSource
from .eventbrite import EventbriteSource
from .kaggle import KaggleSource
from .lablab import LablabSource
from .luma import LumaSource

ADAPTERS: dict[SourceName, type[SourceAdapter]] = {
    SourceName.devpost: DevpostSource,
    SourceName.devfolio: DevfolioSource,
    SourceName.lablab: LablabSource,
    SourceName.kaggle: KaggleSource,
    SourceName.luma: LumaSource,
    SourceName.eventbrite: EventbriteSource,
}

SOURCE_NAMES: tuple[str, ...] = tuple(name.value for name in ADAPTERS)

__all__ = ["ADAPTERS", "SOURCE_NAMES", "SourceAdapter"]
