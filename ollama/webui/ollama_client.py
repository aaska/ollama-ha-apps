"""Client for the local Ollama HTTP daemon and background pull progress tracking."""

import json
import re
import threading
from typing import Any
import urllib.error
import urllib.request

from webui.constants import (
    HTTP_TIMEOUT_SECONDS,
    MODEL_NAME_REGEX,
    OLLAMA_API_BASE,
    PULL_TIMEOUT_SECONDS,
)

MODEL_VALIDATOR = re.compile(MODEL_NAME_REGEX)
LOOPBACK_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def validate_model_name(model_name: str) -> str:
    """Validate and normalize an Ollama model identifier before API submission."""
    cleaned = (model_name or "").strip()
    if not cleaned or len(cleaned) > 120 or not MODEL_VALIDATOR.match(cleaned):
        raise ValueError("Invalid model name format. Expected <model> or <model>:<tag>.")
    return cleaned


def fetch_installed_models(api_base: str = OLLAMA_API_BASE) -> tuple[list[dict[str, Any]], bool]:
    """Query local Ollama /api/tags; returns (models_list, daemon_online)."""
    url = f"{api_base}/api/tags"
    request = urllib.request.Request(url, method="GET")
    try:
        with LOOPBACK_OPENER.open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
        return (list(payload.get("models", [])), True)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return ([], False)


def delete_local_model(model_name: str, api_base: str = OLLAMA_API_BASE) -> None:
    """Delete a downloaded model from the local Ollama daemon."""
    validated = validate_model_name(model_name)
    body = json.dumps({"name": validated}).encode("utf-8")
    request = urllib.request.Request(
        f"{api_base}/api/delete",
        data=body,
        headers={"Content-Type": "application/json"},
        method="DELETE",
    )
    with LOOPBACK_OPENER.open(request, timeout=HTTP_TIMEOUT_SECONDS):
        return


class PullJobManager:
    """Track asynchronous Ollama model downloads and stream progress percentages."""

    def __init__(self, api_base: str = OLLAMA_API_BASE) -> None:
        self._api_base = api_base
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def list_jobs(self) -> dict[str, dict[str, Any]]:
        """Return a thread-safe snapshot of active and recent pull jobs."""
        with self._lock:
            return {name: dict(info) for name, info in self._jobs.items()}

    def start_pull(self, model_name: str) -> dict[str, Any]:
        """Start pulling a model in a daemon thread if not already in progress."""
        validated = validate_model_name(model_name)
        with self._lock:
            existing = self._jobs.get(validated)
            if existing and existing.get("state") == "running":
                return dict(existing)
            job = {
                "model": validated,
                "state": "running",
                "status": "Starting download...",
                "completed": 0,
                "total": 0,
                "percent": 0,
            }
            self._jobs[validated] = job
        worker = threading.Thread(target=self._run_pull_stream, args=(validated,), daemon=True)
        worker.start()
        return dict(job)

    def _run_pull_stream(self, model_name: str) -> None:
        body = json.dumps({"name": model_name, "stream": True}).encode("utf-8")
        request = urllib.request.Request(
            f"{self._api_base}/api/pull",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with LOOPBACK_OPENER.open(request, timeout=PULL_TIMEOUT_SECONDS) as response:
                for raw_line in response:
                    self._process_stream_line(model_name, raw_line)
            self._update_job(model_name, state="completed", status="Installed", percent=100)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            self._update_job(model_name, state="error", status=f"Pull failed: {exc}")

    def _process_stream_line(self, model_name: str, raw_line: bytes) -> None:
        decoded = raw_line.decode("utf-8", errors="ignore").strip()
        if not decoded:
            return
        chunk = json.loads(decoded)
        if chunk.get("error"):
            raise ValueError(str(chunk["error"]))
        total = int(chunk.get("total") or 0)
        completed = int(chunk.get("completed") or 0)
        percent = int((completed * 100) / total) if total > 0 else 0
        self._update_job(
            model_name,
            status=str(chunk.get("status") or "Downloading..."),
            completed=completed,
            total=total,
            percent=min(percent, 100),
        )

    def _update_job(self, model_name: str, **updates: Any) -> None:
        with self._lock:
            if model_name in self._jobs:
                self._jobs[model_name].update(updates)
