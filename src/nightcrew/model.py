"""Model interface. Default: deterministic mock (zero cost, offline).

Optional: Ollama local model via NIGHTCREW_OLLAMA_URL / _MODEL env vars.
No paid API path exists in this codebase by design.
"""
from __future__ import annotations

import json
import os
import urllib.request


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockModel:
    name = "mock-deterministic"

    def summarize(self, text: str) -> tuple[str, int]:
        first = text.strip().splitlines()[0][:120] if text.strip() else "(empty)"
        return f"mock-summary: {first}", estimate_tokens(text)


class OllamaModel:
    """Local Ollama only. Enabled explicitly; never called in tests."""

    def __init__(self, url: str, model: str):
        self.url = url.rstrip("/")
        self.model = model
        self.name = f"ollama:{model}"

    def summarize(self, text: str) -> tuple[str, int]:
        payload = json.dumps({
            "model": self.model,
            "prompt": f"Summarize in one line:\n{text[:2000]}",
            "stream": False,
        }).encode()
        req = urllib.request.Request(
            f"{self.url}/api/generate", data=payload,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            out = json.loads(resp.read().decode())
        answer = out.get("response", "").strip()
        tokens = int(out.get("prompt_eval_count", estimate_tokens(text))) \
            + int(out.get("eval_count", estimate_tokens(answer)))
        return answer, tokens


def default_model():
    url = os.environ.get("NIGHTCREW_OLLAMA_URL")
    if url:
        return OllamaModel(url, os.environ.get("NIGHTCREW_OLLAMA_MODEL", "llama3.1"))
    return MockModel()
