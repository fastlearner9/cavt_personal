from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from threading import Lock

from app.ai.ingestion import AIIngestionError


class AzureDocumentIntelligenceOCR:
    """One-page Azure prebuilt-read OCR with a per-file/page memory cache."""

    _shared_cache: dict[tuple[str, str, int], tuple[str, float]] = {}
    _shared_cache_lock = Lock()
    _shared_request_lock = Lock()
    _last_request = 0.0

    def __init__(
        self,
        endpoint: str,
        key: str,
        *,
        client: object | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not endpoint.strip() or not key.strip():
            raise AIIngestionError(
                "Azure OCR requires its endpoint and key configuration."
            )
        if client is None:
            try:
                from azure.ai.documentintelligence import DocumentIntelligenceClient
                from azure.core.credentials import AzureKeyCredential
            except ImportError as exc:
                raise AIIngestionError(
                    "The Azure Document Intelligence SDK is not installed."
                ) from exc
            client = DocumentIntelligenceClient(
                endpoint=endpoint,
                credential=AzureKeyCredential(key),
                retry_total=0,
            )
        self._client = client
        self._cache_namespace = hashlib.sha256(endpoint.encode("utf-8")).hexdigest()[:16]
        self._sleep = sleep

    def read_pdf_page(
        self,
        original_file_hash: str,
        page_number: int,
        page_pdf: bytes,
    ) -> tuple[str, float]:
        if len(page_pdf) > 4 * 1024 * 1024:
            raise AIIngestionError("An Azure OCR page exceeds the 4 MB file limit.")
        cache_key = (self._cache_namespace, original_file_hash, page_number)
        with self._shared_cache_lock:
            cached = self._shared_cache.get(cache_key)
            if cached is not None:
                return cached
        with self._shared_request_lock:
            with self._shared_cache_lock:
                cached = self._shared_cache.get(cache_key)
                if cached is not None:
                    return cached
            for attempt in range(3):
                wait = 1.0 - (time.monotonic() - type(self)._last_request)
                if wait > 0:
                    self._sleep(wait)
                type(self)._last_request = time.monotonic()
                try:
                    poller = self._client.begin_analyze_document(
                        "prebuilt-read",
                        body=page_pdf,
                        content_type="application/pdf",
                    )
                    result = poller.result()
                    words: list[str] = []
                    confidences: list[float] = []
                    for page in result.pages or []:
                        for word in page.words or []:
                            if word.content:
                                words.append(word.content)
                            if word.confidence is not None:
                                confidences.append(float(word.confidence))
                    text = " ".join(words).strip()
                    if not text:
                        text = (result.content or "").strip()
                    confidence = (
                        sum(confidences) / len(confidences)
                        if confidences
                        else 0.0
                    )
                    value = (text, min(1.0, max(0.0, confidence)))
                    with self._shared_cache_lock:
                        self._shared_cache[cache_key] = value
                    return value
                except Exception as exc:
                    status = getattr(exc, "status_code", None)
                    if status != 429 or attempt == 2:
                        raise AIIngestionError(
                            "Azure Document Intelligence OCR failed."
                        ) from exc
                    response = getattr(exc, "response", None)
                    headers = getattr(response, "headers", {}) or {}
                    retry_after = headers.get("Retry-After") or headers.get("retry-after")
                    try:
                        delay = max(1.0, float(retry_after))
                    except (TypeError, ValueError):
                        delay = 2.0 ** attempt
                    self._sleep(min(delay, 30.0))
        raise AIIngestionError("Azure Document Intelligence OCR failed.")
