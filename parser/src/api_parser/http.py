from __future__ import annotations

import time
from typing import Any, Self

import httpx

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 HackathonMatchMaker/0.2"
)
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class HttpError(RuntimeError):
    pass


class HttpClient:
    def __init__(
        self,
        *,
        timeout: float = 25.0,
        retries: int = 3,
        backoff_factor: float = 0.6,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.retries = max(0, retries)
        self.backoff_factor = max(0.0, backoff_factor)
        self._client = httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={
                "User-Agent": user_agent,
                "Accept": "application/json, text/html;q=0.9, */*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )

    def request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                response = self._client.request(method, url, **kwargs)
            except httpx.HTTPError as exc:
                last_error = exc
                if attempt < self.retries:
                    self._sleep(attempt)
                    continue
                raise HttpError(f"{method} {url} failed: {exc}") from exc

            if response.status_code in RETRY_STATUS_CODES and attempt < self.retries:
                self._sleep(attempt)
                continue
            if response.is_error:
                raise HttpError(
                    f"{method} {url} returned {response.status_code}: "
                    f"{response.text[:300]}"
                )
            return response

        raise HttpError(f"{method} {url} failed: {last_error}")

    def get_text(self, url: str, **kwargs: Any) -> str:
        return self.request("GET", url, **kwargs).text

    def get_json(self, url: str, **kwargs: Any) -> Any:
        return self.request("GET", url, **kwargs).json()

    def post_json(self, url: str, **kwargs: Any) -> Any:
        return self.request("POST", url, **kwargs).json()

    def close(self) -> None:
        self._client.close()

    def _sleep(self, attempt: int) -> None:
        time.sleep(self.backoff_factor * (2**attempt))

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
