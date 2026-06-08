"""LiteLLM custom callback: persist token usage + prompt logs to PostgreSQL / SQLite."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from litellm.integrations.custom_logger import CustomLogger

import hashlib
import re
from monitoring.metrics import observe_api_key_request
from monitoring.store import ensure_db, record_request_log, record_usage

LOG_PROMPT_TEXT = os.getenv("LOG_PROMPT_TEXT", "true").lower() in {"1", "true", "yes", "on"}
PROMPT_PREVIEW_CHARS = int(os.getenv("PROMPT_PREVIEW_CHARS", "120"))


def _prompt_preview(prompt: str) -> str:
    clean = " ".join((prompt or "").split())
    if len(clean) <= PROMPT_PREVIEW_CHARS:
        return clean
    return clean[: PROMPT_PREVIEW_CHARS - 3] + "..."


def _prompt_hash(prompt: str) -> str:
    return hashlib.sha256((prompt or "").encode("utf-8")).hexdigest()[:16]


def _extract_prompt_text(kwargs: dict) -> str:
    """
    Best-effort prompt extraction from LiteLLM callback kwargs.
    We try common shapes: `prompt`, `input`, or OpenAI-style `messages`.
    """
    if not isinstance(kwargs, dict):
        return ""

    for key in ("prompt", "input", "prompt_text", "text"):
        val = kwargs.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()

    messages = kwargs.get("messages")
    if isinstance(messages, list) and messages:
        parts: list[str] = []
        for m in messages:
            if not isinstance(m, dict):
                continue
            content = m.get("content")
            if isinstance(content, str) and content.strip():
                # Keep only user-like content to reduce noise.
                role = str(m.get("role") or "").lower()
                if role and role != "user":
                    continue
                parts.append(content.strip())
        if parts:
            return "\n".join(parts)
        # Fallback: last message content.
        last = messages[-1]
        if isinstance(last, dict) and isinstance(last.get("content"), str):
            return last["content"].strip()

    # Ultimate fallback: nothing.
    return ""


class DbUsageLogger(CustomLogger):
    def log_success_event(self, kwargs, response_obj, start_time, end_time):  # noqa: N802
        self._record(kwargs, response_obj, start_time, end_time, "success")

    def log_failure_event(self, kwargs, response_obj, start_time, end_time):  # noqa: N802
        self._record(kwargs, response_obj, start_time, end_time, "failure")

    def _record(self, kwargs, response_obj, start_time, end_time, status: str) -> None:
        ensure_db()
        api_key = (kwargs.get("metadata") or {}).get("user_api_key") or kwargs.get("api_key") or ""
        model = kwargs.get("model") or ""
        usage = getattr(response_obj, "usage", None) or {}
        if hasattr(usage, "model_dump"):
            usage = usage.model_dump()
        prompt_tokens = int((usage or {}).get("prompt_tokens") or 0)
        completion_tokens = int((usage or {}).get("completion_tokens") or 0)
        latency_ms = (end_time - start_time).total_seconds() * 1000 if end_time and start_time else 0
        result = record_usage(
            api_key=str(api_key),
            model=str(model),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            request_id=kwargs.get("litellm_call_id"),
        )

        # Store full prompt (optional) + searchable preview/hash.
        prompt_raw = _extract_prompt_text(kwargs)
        prompt_text = prompt_raw if LOG_PROMPT_TEXT else ""
        prompt_preview = _prompt_preview(prompt_raw)
        prompt_hash = _prompt_hash(prompt_raw) if prompt_raw else ""

        record_request_log(
            request_id=kwargs.get("litellm_call_id") or "",
            api_key=str(api_key) if api_key else None,
            model=str(model),
            status=status,
            prompt=prompt_text,
            prompt_hash=prompt_hash,
            prompt_preview=prompt_preview,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tokens_per_second=None,
            reason="",
            error=str(getattr(response_obj, "error", "") or getattr(response_obj, "message", "") or ""),
        )

        if result:
            observe_api_key_request(
                api_key=result["key_id"],
                team=result["team"],
                project=result["project"],
                model=result["model"],
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                status=status,
            )
            # Push to NSE portal metrics endpoint when exporter is not colocated.
            portal = os.getenv("NSE_PORTAL_URL", "http://127.0.0.1:3080")
            try:
                import json
                import urllib.request

                req = urllib.request.Request(
                    f"{portal.rstrip('/')}/api/usage/record",
                    data=json.dumps(
                        {
                            "api_key": api_key,
                            "model": model,
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "latency_ms": latency_ms,
                            "status": status,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=2)
            except Exception:
                pass


db_usage = DbUsageLogger()
