from __future__ import annotations

from abc import ABC, abstractmethod
from typing import ClassVar

from ..http import HttpClient
from ..models import Hackathon, SourceName, SourceQuery


class SourceAdapter(ABC):
    name: ClassVar[SourceName]
    description: ClassVar[str] = ""

    def __init__(self, http: HttpClient | None = None) -> None:
        self.http = http or HttpClient()
        self._owns_http = http is None

    @abstractmethod
    def fetch(self, query: SourceQuery) -> list[Hackathon]: ...

    def close(self) -> None:
        if self._owns_http:
            self.http.close()
