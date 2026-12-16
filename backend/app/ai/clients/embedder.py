from __future__ import annotations

import re
import socket
import time
from urllib.parse import urlparse

import httpx

_SHARED_SYNC_HTTP_CLIENT = httpx.Client(
    timeout=25.0,
    trust_env=False,
    limits=httpx.Limits(max_connections=32, max_keepalive_connections=16),
)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_ENDPOINT_OFFLINE_UNTIL: dict[tuple[str, int], float] = {}
_ENDPOINT_VERIFIED_UNTIL: dict[tuple[str, int], float] = {}


def is_endpoint_reachable_sync(
    url: str,
    *,
    bypass_cache: bool = False,
    probe_timeout: float = 0.12,
    offline_cooldown: float = 10.0,
) -> bool:
    transport = getattr(_SHARED_SYNC_HTTP_CLIENT, "_transport", None)
    if not isinstance(_SHARED_SYNC_HTTP_CLIENT, httpx.Client) or not isinstance(transport, httpx.HTTPTransport):
        return True
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        return True
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    key = (host, port)
    now = time.monotonic()
    if not bypass_cache:
        if now < _ENDPOINT_VERIFIED_UNTIL.get(key, 0.0):
            return True
        if now < _ENDPOINT_OFFLINE_UNTIL.get(key, 0.0):
            return False
    try:
        with socket.create_connection((host, port), timeout=probe_timeout):
            _ENDPOINT_VERIFIED_UNTIL[key] = time.monotonic() + 15.0
            _ENDPOINT_OFFLINE_UNTIL.pop(key, None)
            return True
    except OSError:
        _ENDPOINT_OFFLINE_UNTIL[key] = time.monotonic() + offline_cooldown
        _ENDPOINT_VERIFIED_UNTIL.pop(key, None)
        return False


def mark_endpoint_offline_sync(url: str, *, offline_cooldown: float = 10.0) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in _LOOPBACK_HOSTS:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        key = (host, port)
        _ENDPOINT_OFFLINE_UNTIL[key] = time.monotonic() + offline_cooldown
        _ENDPOINT_VERIFIED_UNTIL.pop(key, None)


class BgeM3EmbeddingClient:
    def __init__(self, base_url: str | None, model_name: str = "bge-m3", *, timeout_seconds: float = 25.0) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def embed_texts_sync(self, texts: list[str]) -> list[list[float]] | None:
        if not self.configured or not texts:
            return None
        if not is_endpoint_reachable_sync(self.base_url):
            return None
        endpoint = self.base_url if self.base_url.endswith(("/embeddings", "/embed")) else f"{self.base_url}/v1/embeddings"
        try:
            if endpoint.endswith("/embed"):
                resp = _SHARED_SYNC_HTTP_CLIENT.post(
                    endpoint,
                    json={"inputs": texts, "truncate": True},
                    timeout=self.timeout_seconds,
                )
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, list) and all(isinstance(v, list) for v in data):
                    return data
                return None
            resp = _SHARED_SYNC_HTTP_CLIENT.post(
                endpoint,
                json={"model": self.model_name, "input": texts},
                timeout=self.timeout_seconds,
            )
            resp.raise_for_status()
            payload = resp.json()
            items = sorted(payload.get("data", []), key=lambda item: item.get("index", 0))
            vectors = [item["embedding"] for item in items if isinstance(item.get("embedding"), list)]
            return vectors if len(vectors) == len(texts) else None
        except (httpx.TransportError, httpx.TimeoutException):
            mark_endpoint_offline_sync(self.base_url)
            return None
        except Exception:
            return None

    def health_check_sync(self) -> bool:
        if not self.configured:
            return False
        if not is_endpoint_reachable_sync(self.base_url, bypass_cache=True):
            return False
        root = re.sub(r"/v1(?:/embeddings)?$|/embed$", "", self.base_url)
        try:
            for path in ("/health", "/v1/models"):
                res = _SHARED_SYNC_HTTP_CLIENT.get(f"{root}{path}", timeout=1.5)
                if res.status_code == 200:
                    return True
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return False
        return False
