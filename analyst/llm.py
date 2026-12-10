"""OpenAI-compatible chat client using only the standard library.

Most free LLM options speak the same "chat completions" API, so one client covers them.
Pick one with LLM_PROVIDER (presets below), or point LLM_BASE_URL at anything compatible.

  provider  free option                           key needed      notes
  groq      Groq free tier (no card)              LLM_API_KEY     default; gpt-oss-120b, ~30 req/min, 8K tokens/min
  gemini    Google AI Studio free tier (no card)  LLM_API_KEY     free-tier prompts may be used by Google to improve products
  ollama    a model on your own laptop            none            fully offline; quality depends on the model size you can run

Environment variables:
  LLM_PROVIDER          groq | gemini | ollama | custom   (default groq)
  LLM_API_KEY           API key for groq / gemini (keep it in .env, never commit it)
  LLM_MODEL             override the preset model id
  LLM_BASE_URL          override the preset base URL (required for custom)
  LLM_REASONING_EFFORT  low | medium | high, for reasoning models such as gpt-oss (default low)
  LLM_MAX_TOKENS        cap on the reply, reasoning included (default 2000)

Free tiers limit requests and tokens per minute. On HTTP 429 the client waits for the time
the server asks for (Retry-After) and tries again, so a long eval run just goes slower.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

PRESETS = {
    "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b", "needs_key": True},
    "gemini": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-flash-latest", "needs_key": True},
    "ollama": {"base_url": "http://localhost:11434/v1", "model": "qwen2.5-coder:7b", "needs_key": False},
}


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class ChatLLM:
    base_url: str
    model: str
    api_key: str | None = None
    reasoning_effort: str | None = None
    max_tokens: int = 2000
    timeout: int = 120
    max_retries: int = 6
    usage: Usage = field(default_factory=Usage)

    @classmethod
    def from_env(cls) -> "ChatLLM":
        provider = os.environ.get("LLM_PROVIDER", "groq").lower()
        preset = PRESETS.get(provider, {})
        base_url = os.environ.get("LLM_BASE_URL") or preset.get("base_url")
        model = os.environ.get("LLM_MODEL") or preset.get("model")
        if not base_url or not model:
            raise LLMError(f"LLM_PROVIDER={provider}: set LLM_BASE_URL and LLM_MODEL")
        key = os.environ.get("LLM_API_KEY")
        if preset.get("needs_key") and not key:
            raise LLMError(f"LLM_PROVIDER={provider} needs LLM_API_KEY (put it in .env; see docs/setup-accounts.md)")
        effort = os.environ.get("LLM_REASONING_EFFORT", "low" if "gpt-oss" in model else "") or None
        return cls(base_url=base_url.rstrip("/"), model=model, api_key=key, reasoning_effort=effort,
                   max_tokens=int(os.environ.get("LLM_MAX_TOKENS", 2000)))

    @property
    def label(self) -> str:
        return self.model.split("/")[-1]

    def chat(self, messages: list[dict], temperature: float = 0.0) -> str:
        body = {"model": self.model, "messages": messages, "temperature": temperature, "max_tokens": self.max_tokens}
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        headers = {"Content-Type": "application/json", "User-Agent": "conversational-analytics-prototype"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        data = json.dumps(body).encode()

        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(f"{self.base_url}/chat/completions", data=data, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    out = json.loads(resp.read())
                break
            except urllib.error.HTTPError as e:
                detail = e.read().decode(errors="replace")[:300]
                if e.code in (429, 500, 502, 503) and attempt < self.max_retries:
                    time.sleep(_retry_after(e, attempt))
                    continue
                raise LLMError(f"HTTP {e.code} from {self.base_url}: {detail}") from None
            except urllib.error.URLError as e:
                raise LLMError(f"cannot reach {self.base_url}: {e.reason}") from None

        u = out.get("usage") or {}
        self.usage.calls += 1
        self.usage.prompt_tokens += u.get("prompt_tokens", 0)
        self.usage.completion_tokens += u.get("completion_tokens", 0)
        try:
            return out["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError):
            raise LLMError(f"unexpected response: {json.dumps(out)[:300]}") from None


def _retry_after(e: urllib.error.HTTPError, attempt: int) -> float:
    """Seconds to wait: the server's Retry-After if given, else exponential backoff."""
    value = e.headers.get("retry-after") if e.headers else None
    try:
        return min(float(value) + 0.5, 90.0)
    except (TypeError, ValueError):
        return min(2 ** attempt * 2.0, 60.0)
