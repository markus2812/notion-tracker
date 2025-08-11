from __future__ import annotations

from typing import Any, Callable, Dict, Optional
import json
import requests


class NotionAPI:
    """Thin wrapper around requests for Notion REST API."""

    def __init__(self, base_url: str, headers_provider: Callable[[], Dict[str, str]]) -> None:
        self.base_url = base_url.rstrip("/")
        self._headers_provider = headers_provider

    def _url(self, path: str) -> str:
        if path.startswith("http"):
            return path
        if not path.startswith("/"):
            path = "/" + path
        return f"{self.base_url}{path}"

    def get(self, path: str, timeout: int = 30) -> requests.Response:
        return requests.get(self._url(path), headers=self._headers_provider(), timeout=timeout)

    def post(self, path: str, payload: Optional[Dict[str, Any]] = None, timeout: int = 30) -> requests.Response:
        data = json.dumps(payload or {})
        return requests.post(self._url(path), headers=self._headers_provider(), data=data, timeout=timeout)

    def patch(self, path: str, payload: Optional[Dict[str, Any]] = None, timeout: int = 30) -> requests.Response:
        data = json.dumps(payload or {})
        return requests.patch(self._url(path), headers=self._headers_provider(), data=data, timeout=timeout)
