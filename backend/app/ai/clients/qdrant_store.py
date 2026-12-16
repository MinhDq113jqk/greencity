from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Any
from uuid import UUID

from app.ai.clients.embedder import (
    BgeM3EmbeddingClient,
    _SHARED_SYNC_HTTP_CLIENT,
    is_endpoint_reachable_sync,
    mark_endpoint_offline_sync,
)
from app.ai.clients.gemini_client import has_configured_api_key
from app.ai.clients.reranker import BgeRerankerClient
from app.ai.retrieval.query_transform import CONCEPTS, TOKEN, terms_in

if TYPE_CHECKING:
    from app.core.config import Settings

def deterministic_sparse_bm25_vector(folded_text: str) -> tuple[list[int], list[float]]:
    toks = terms_in(folded_text)
    if not toks:
        toks = TOKEN.findall(folded_text)
    if not toks:
        return [], []
    counts: dict[int, float] = {}
    for tok in toks:
        bucket = int.from_bytes(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).digest(), "big") % 262144
        counts[bucket] = counts.get(bucket, 0.0) + (2.0 if tok in CONCEPTS else 1.0)
    for a, b in zip(toks, toks[1:]):
        phr = f"{a}_{b}"
        bucket = int.from_bytes(hashlib.blake2b(phr.encode("utf-8"), digest_size=4).digest(), "big") % 262144
        counts[bucket] = counts.get(bucket, 0.0) + 1.25
    ordered = sorted(counts.items())
    return [idx for idx, _ in ordered], [round(val, 4) for _, val in ordered]


class QdrantVectorStoreClient:
    def __init__(self, base_url: str | None, collection_name: str = "greencity_guides", *, timeout_seconds: float = 12.0) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.collection_name = collection_name
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def health_check_sync(self) -> bool:
        if not self.configured:
            return False
        if not is_endpoint_reachable_sync(self.base_url, bypass_cache=True):
            return False
        try:
            for path in ("/healthz", "/readyz"):
                res = _SHARED_SYNC_HTTP_CLIENT.get(f"{self.base_url}{path}", timeout=1.5)
                if res.status_code == 200:
                    return True
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return False
        return False

    def ensure_collection_sync(self, dense_dim: int = 1024) -> bool:
        if not self.configured:
            return False
        if not is_endpoint_reachable_sync(self.base_url, bypass_cache=True):
            return False
        try:
            check = _SHARED_SYNC_HTTP_CLIENT.get(
                f"{self.base_url}/collections/{self.collection_name}",
                timeout=self.timeout_seconds,
            )
            if check.status_code == 200:
                return True
            create_body = {
                "vectors": {"dense": {"size": dense_dim, "distance": "Cosine"}},
                "sparse_vectors": {"sparse_bm25": {}},
            }
            created = _SHARED_SYNC_HTTP_CLIENT.put(
                f"{self.base_url}/collections/{self.collection_name}",
                json=create_body,
                timeout=self.timeout_seconds,
            )
            return created.status_code in (200, 201)
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return False

    def upsert_points_sync(self, points: list[dict[str, Any]], *, dense_dim: int = 1024) -> bool:
        if not self.configured or not points:
            return False
        if not self.ensure_collection_sync(dense_dim=dense_dim):
            return False
        try:
            res = _SHARED_SYNC_HTTP_CLIENT.put(
                f"{self.base_url}/collections/{self.collection_name}/points?wait=true",
                json={"points": points},
                timeout=self.timeout_seconds,
            )
            return res.status_code in (200, 201)
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return False

    def delete_by_content_id_sync(self, content_id: UUID | str) -> bool:
        if not self.configured:
            return False
        if not is_endpoint_reachable_sync(self.base_url):
            return False
        try:
            res = _SHARED_SYNC_HTTP_CLIENT.post(
                f"{self.base_url}/collections/{self.collection_name}/points/delete?wait=true",
                json={
                    "filter": {
                        "must": [{"key": "content_id", "match": {"value": str(content_id)}}]
                    }
                },
                timeout=self.timeout_seconds,
            )
            return res.status_code in (200, 201)
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return False

    def query_hybrid_sync(self, query_payload: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.configured:
            return []
        if not is_endpoint_reachable_sync(self.base_url):
            return []
        try:
            res = _SHARED_SYNC_HTTP_CLIENT.post(
                f"{self.base_url}/collections/{self.collection_name}/points/query",
                json=query_payload,
                timeout=self.timeout_seconds,
            )
            if res.status_code != 200:
                return []
            body = res.json()
            result = body.get("result", {})
            points = result.get("points", result) if isinstance(result, dict) else result
            return points if isinstance(points, list) else []
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return []


def _probe_gpu_vram_status() -> dict[str, Any]:
    import subprocess

    try:
        proc = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            first = proc.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in first.split(",")]
            if len(parts) >= 4:
                used = int(parts[1])
                total = int(parts[2])
                util = int(parts[3])
                return {
                    "available": True,
                    "device_name": parts[0],
                    "vram_used_mib": used,
                    "vram_total_mib": total,
                    "vram_free_mib": max(total - used, 0),
                    "gpu_utilization_pct": util,
                }
    except Exception:
        pass
    return {"available": False}


def _probe_tcp_loopback(port: int, timeout: float = 0.15) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def probe_rag_infrastructure_status(settings: "Settings", local_client: Any = None) -> dict[str, Any]:
    embed_client = BgeM3EmbeddingClient(settings.ai_embedding_url, settings.ai_embedding_model)
    rerank_client = BgeRerankerClient(settings.ai_reranker_url, settings.ai_reranker_model)
    qdrant_client = QdrantVectorStoreClient(settings.ai_qdrant_url, settings.ai_qdrant_collection)
    provider_mode = getattr(settings, "ai_provider_mode", "hybrid_local_first")
    gemini_model = getattr(settings, "ai_gemini_model", "gemini-3.1-flash-lite")
    gemini_fallback = getattr(settings, "ai_gemini_fallback_model", "gemini-3.5-flash-lite")
    raw_secret = getattr(settings, "gemini_api_key", None)
    explicit_key = raw_secret.get_secret_value() if raw_secret is not None and hasattr(raw_secret, "get_secret_value") else None
    cloud_configured = provider_mode != "local_only" and (
        (getattr(settings, "app_env", "development") != "test" and has_configured_api_key(explicit_key))
        or (
            getattr(settings, "app_env", "development") == "test"
            and provider_mode in ("hybrid_cloud_first", "gemini_only")
            and has_configured_api_key(explicit_key)
        )
    )

    local_text_tcp = _probe_tcp_loopback(getattr(settings, "ai_local_text_port", 9931))
    local_vision_tcp = _probe_tcp_loopback(getattr(settings, "assistant_vision_port", 9932))

    if local_client is not None and hasattr(local_client, "runtime_status"):
        llm_status = dict(local_client.runtime_status())
        local_text_up = bool(llm_status.get("local_text_online", llm_status.get("text_online"))) or local_text_tcp
        local_vision_up = bool(llm_status.get("local_vision_online", llm_status.get("vision_online"))) or local_vision_tcp
        cloud_info = dict(llm_status.get("cloud_gemini") or {})
        cloud_up = bool(cloud_info.get("online", cloud_configured))
        llm_status["local_text_online"] = local_text_up
        llm_status["local_vision_online"] = local_vision_up
        llm_status["provider_mode"] = llm_status.get("provider_mode") or provider_mode
        if llm_status["provider_mode"] == "local_only":
            llm_status["text_online"] = local_text_up
            llm_status["vision_online"] = local_vision_up
        elif llm_status["provider_mode"] == "gemini_only":
            llm_status["text_online"] = cloud_up
            llm_status["vision_online"] = cloud_up
        else:
            llm_status["text_online"] = local_text_up or cloud_up
            llm_status["vision_online"] = local_vision_up or cloud_up
        if not llm_status.get("cloud_gemini"):
            llm_status["cloud_gemini"] = {
                "configured": cloud_configured,
                "online": cloud_up,
                "primary_model": gemini_model,
                "fallback_model": gemini_fallback,
            }
        if not llm_status.get("active_engine") or llm_status.get("active_engine") == "DETERMINISTIC_RULES":
            if llm_status["provider_mode"] in ("gemini_only", "hybrid_cloud_first") and cloud_up:
                llm_status["active_engine"] = "CLOUD_GEMINI"
            elif local_text_up and llm_status["provider_mode"] != "gemini_only":
                llm_status["active_engine"] = "LOCAL_QWEN"
            elif cloud_up:
                llm_status["active_engine"] = "CLOUD_GEMINI"
            else:
                llm_status["active_engine"] = "DETERMINISTIC_RULES"
    else:
        if provider_mode == "local_only":
            eff_text = local_text_tcp
            eff_vision = local_vision_tcp
        elif provider_mode == "gemini_only":
            eff_text = cloud_configured
            eff_vision = cloud_configured
        else:
            eff_text = local_text_tcp or cloud_configured
            eff_vision = local_vision_tcp or cloud_configured
        if provider_mode in ("gemini_only", "hybrid_cloud_first") and cloud_configured:
            active_engine = "CLOUD_GEMINI"
        elif local_text_tcp and provider_mode != "gemini_only":
            active_engine = "LOCAL_QWEN"
        elif cloud_configured:
            active_engine = "CLOUD_GEMINI"
        else:
            active_engine = "DETERMINISTIC_RULES"
        llm_status = {
            "provider_mode": provider_mode,
            "active_engine": active_engine,
            "text_model": settings.ai_local_text_model,
            "local_text_online": local_text_tcp,
            "text_online": eff_text,
            "vision_model": settings.assistant_vision_model,
            "local_vision_online": local_vision_tcp,
            "vision_online": eff_vision,
            "cloud_gemini": {
                "configured": cloud_configured,
                "online": cloud_configured,
                "primary_model": gemini_model,
                "fallback_model": gemini_fallback,
            },
        }
    return {
        "embedding": {
            "model": settings.ai_embedding_model,
            "configured": embed_client.configured,
            "online": embed_client.health_check_sync() if embed_client.configured else False,
            "fallback": "HYBRID_CHAR_CONCEPT_DENSE",
        },
        "vector_db": {
            "engine": "qdrant",
            "collection": settings.ai_qdrant_collection,
            "configured": qdrant_client.configured,
            "online": qdrant_client.health_check_sync() if qdrant_client.configured else False,
            "fallback": "POSTGRESQL_BM25_HYBRID_INDEX",
        },
        "reranker": {
            "model": settings.ai_reranker_model,
            "configured": rerank_client.configured,
            "online": rerank_client.health_check_sync() if rerank_client.configured else False,
            "fallback": "CROSS_FEATURE_V2",
        },
        "llm": llm_status,
        "gpu": _probe_gpu_vram_status(),
    }
