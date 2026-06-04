"""LiteLLM custom callback: persist token usage to PostgreSQL / SQLite via monitoring.store."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from litellm.integrations.custom_logger import CustomLogger

from monitoring.metrics import observe_api_key_request
from monitoring.store import ensure_db, record_usage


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
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=2)
            except Exception:
                pass


db_usage = DbUsageLogger()
