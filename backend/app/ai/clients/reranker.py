from __future__ import annotations

import re
from typing import Any

from app.ai.clients.embedder import (
    _SHARED_SYNC_HTTP_CLIENT,
    is_endpoint_reachable_sync,
    mark_endpoint_offline_sync,
)
from app.ai.retrieval.query_transform import (
    SECTION_NUMBER,
    STOP_TERMS,
    _has_vietnamese_diacritics,
    expand_query_for_vietnamese_search,
    fold,
    has_clock_value,
    terms_in,
)

class BgeRerankerClient:
    def __init__(self, base_url: str | None, model_name: str = "bge-reranker-v2-m3", *, timeout_seconds: float = 12.0) -> None:
        self.base_url = (base_url or "").strip().rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def rerank_sync(self, query: str, passages: list[str]) -> list[tuple[int, float]] | None:
        if not self.configured or not passages:
            return None
        if not is_endpoint_reachable_sync(self.base_url):
            return None
        endpoint = self.base_url if self.base_url.endswith("/rerank") else f"{self.base_url}/v1/rerank"
        try:
            if endpoint.endswith("/v1/rerank"):
                body = {"model": self.model_name, "query": query, "documents": passages}
            else:
                body = {"query": query, "texts": passages, "truncate": True}
            resp = _SHARED_SYNC_HTTP_CLIENT.post(endpoint, json=body, timeout=self.timeout_seconds)
            resp.raise_for_status()
            data = resp.json()
            results = data.get("results", data) if isinstance(data, dict) else data
            if not isinstance(results, list):
                return None
            ranked: list[tuple[int, float]] = []
            for item in results:
                idx = item.get("index")
                score = item.get("relevance_score", item.get("score"))
                if isinstance(idx, int) and 0 <= idx < len(passages) and isinstance(score, (int, float)):
                    ranked.append((idx, float(score)))
            ranked.sort(key=lambda pair: (-pair[1], pair[0]))
            return ranked if ranked else None
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return None

    def health_check_sync(self) -> bool:
        if not self.configured:
            return False
        if not is_endpoint_reachable_sync(self.base_url, bypass_cache=True):
            return False
        root = re.sub(r"/v1(?:/rerank)?$|/rerank$", "", self.base_url)
        try:
            res = _SHARED_SYNC_HTTP_CLIENT.get(f"{root}/health", timeout=1.5)
            return res.status_code == 200
        except Exception:
            mark_endpoint_offline_sync(self.base_url)
            return False


def rerank_candidates_cross_feature(
    query: str,
    candidates: list[dict[str, Any]],
    *,
    reranker_client: BgeRerankerClient | None = None,
) -> tuple[list[dict[str, Any]], str]:
    if not candidates:
        return [], "NONE"
    if len(candidates) == 1:
        only = dict(candidates[0])
        only.setdefault("rerank_score", float(only.get("rrf_score", 1.0)))
        return [only], "BGE_RERANKER_V2_M3" if (reranker_client and reranker_client.configured) else "CROSS_FEATURE_V2"

    if reranker_client is not None and reranker_client.configured:
        texts = [
            f"{getattr(item['guide'], 'title', '')[:120]} | {(item.get('section') or '')[:90]} | {item['text'][:320]}"
            for item in candidates
        ]
        remote_scores = reranker_client.rerank_sync(query, texts)
        if remote_scores:
            q_fold_chk = fold(query)
            asks_non_ev_vehicle = bool(
                re.search(r"\b(?:xe\s+may|xe\s+tay\s+ga|xe\s+gan\s+may|mo\s+to|o\s+to|xe\s+hoi)\b", q_fold_chk)
                and not re.search(r"\b(?:dien|ev|sac)\b", q_fold_chk)
            )
            adjusted_remote: list[tuple[int, float]] = []
            for idx, score in remote_scores:
                adj_s = score
                if asks_non_ev_vehicle:
                    c_fold = fold(candidates[idx].get("text") or "")
                    if "xe may dien" in c_fold or "goi dich vu sac dien" in c_fold or "o to dien" in c_fold:
                        adj_s -= 6.0
                    elif "xe may xang" in c_fold or "mo to 2 banh" in c_fold:
                        adj_s += 2.0
                adjusted_remote.append((idx, adj_s))
            adjusted_remote.sort(key=lambda pair: (-pair[1], pair[0]))
            reranked: list[dict[str, Any]] = []
            for idx, score in adjusted_remote:
                enriched = dict(candidates[idx])
                enriched["rerank_score"] = round(score, 6)
                reranked.append(enriched)
            return reranked, "BGE_RERANKER_V2_M3"

    folded_q, _ = expand_query_for_vietnamese_search(query)
    q_tokens = [tok for tok in terms_in(folded_q) if tok not in STOP_TERMS]
    q_token_set = set(q_tokens)
    q_bigrams = set(zip(q_tokens, q_tokens[1:]))
    q_numbers = {tok for tok in q_token_set if tok.isdigit()}
    has_diacritics = _has_vietnamese_diacritics(query)
    raw_q_words = [w for w in re.findall(r"[0-9a-zA-ZÀ-ỹđĐ]{2,}", query.lower()) if fold(w) not in STOP_TERMS]
    raw_q_bigrams = set(zip(raw_q_words, raw_q_words[1:]))
    asks_clock = bool(re.search(r"\b(?:may\s+gio|gio\s+mo\s+cua|gio\s+dong\s+cua|khung\s+gio)\b", folded_q))
    q_fold_raw = fold(query)
    asks_non_ev_vehicle = bool(
        re.search(r"\b(?:xe\s+may|xe\s+tay\s+ga|xe\s+gan\s+may|mo\s+to|o\s+to|xe\s+hoi)\b", q_fold_raw)
        and not re.search(r"\b(?:dien|ev|sac)\b", q_fold_raw)
    )
    asks_third_vehicle = bool(re.search(r"\b(?:xe\s+thu\s+0?3|xe\s+thu\s+ba|3\s+xe)\b", q_fold_raw))

    scored_items: list[tuple[float, int, dict[str, Any]]] = []
    for idx, cand in enumerate(candidates):
        guide_title = getattr(cand["guide"], "title", "") or ""
        sec = cand.get("section") or ""
        child_text = cand.get("text") or ""
        parent_text = cand.get("parent_text") or child_text
        base_rrf = float(cand.get("rrf_score", 0.02))

        f_child = fold(child_text)
        f_sec = fold(sec)
        f_title = fold(SECTION_NUMBER.sub("", fold(guide_title)))
        f_parent = fold(parent_text)

        c_toks = terms_in(f_child)
        s_toks = terms_in(f_sec)
        p_toks = terms_in(f_parent)
        c_set = set(c_toks)
        s_set = set(s_toks)
        p_set = set(p_toks)
        t_set = set(terms_in(f_title))

        child_cov = len(q_token_set & c_set) / max(len(q_token_set), 1)
        sec_cov = len(q_token_set & s_set) / max(len(q_token_set), 1)
        parent_cov = len(q_token_set & p_set) / max(len(q_token_set), 1)
        title_cov = len(q_token_set & t_set) / max(len(q_token_set), 1)

        c_bigrams = set(zip(c_toks, c_toks[1:])) | set(zip(s_toks, s_toks[1:]))
        bigram_bonus = 0.18 * len(q_bigrams & c_bigrams)

        accent_bonus = 0.0
        if has_diacritics and raw_q_words:
            raw_full = f"{guide_title} {sec} {child_text}".lower()
            raw_doc_words = re.findall(r"[0-9a-zA-ZÀ-ỹđĐ]{2,}", raw_full)
            raw_doc_set = set(raw_doc_words)
            accent_cov = sum(1 for w in raw_q_words if w in raw_doc_set) / len(raw_q_words)
            raw_doc_bigrams = set(zip(raw_doc_words, raw_doc_words[1:]))
            accent_bonus = 0.22 * accent_cov + 0.14 * len(raw_q_bigrams & raw_doc_bigrams)

        proximity_bonus = 0.0
        matched_positions = [pos for pos, tok in enumerate(c_toks) if tok in q_token_set]
        if len(matched_positions) >= 2:
            span = matched_positions[-1] - matched_positions[0] + 1
            density = len(matched_positions) / max(span, 1)
            proximity_bonus = 0.15 * min(density, 1.0)

        num_bonus = 0.20 if (q_numbers and q_numbers <= (c_set | s_set)) else 0.0
        clock_bonus = 0.22 if (asks_clock and has_clock_value(child_text)) else 0.0
        vehicle_adj = 0.0
        if asks_non_ev_vehicle:
            if "xe may dien" in f_child or "goi dich vu sac dien" in f_child or "o to dien" in f_child:
                vehicle_adj -= 0.45
            elif "xe may xang" in f_child or "mo to 2 banh" in f_child:
                vehicle_adj += 0.25
            if not asks_third_vehicle and "tu xe thu 03" in f_child:
                vehicle_adj -= 0.18

        cross_score = (
            base_rrf * 18.0
            + 0.42 * child_cov
            + 0.26 * sec_cov
            + 0.16 * parent_cov
            + 0.10 * title_cov
            + bigram_bonus
            + accent_bonus
            + proximity_bonus
            + num_bonus
            + clock_bonus
            + vehicle_adj
        )
        enriched = dict(cand)
        enriched["rerank_score"] = round(cross_score, 6)
        scored_items.append((cross_score, idx, enriched))

    scored_items.sort(key=lambda row: (-row[0], row[1]))
    return [row[2] for row in scored_items], "CROSS_FEATURE_V2"
