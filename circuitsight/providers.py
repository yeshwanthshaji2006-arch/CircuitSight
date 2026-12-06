"""Minimal REST clients for the evaluated models (plain `requests`, no SDK lock-in).

Every call: temperature 0 (dropped automatically if a model rejects it), fixed prompt,
image sent inline as base64 PNG. Returns the raw text; parsing happens in checker.py.

Free-tier etiquette (see `call`):
  * a per-model RateLimiter spaces requests to at most `rpm` per minute
  * rate-limit response headers are read; when the remaining quota hits 0 we wait for the reset
  * HTTP 429 -> wait for retry-after / the provider's retryDelay / exponential backoff (15 s .. 5 min),
    never a tight loop
  * a DAILY quota error raises QuotaExhausted: the run stops cleanly and the next run resumes from cache
"""
from __future__ import annotations

import base64
import json
import re
import threading
import time

import requests

# prompt v3 (models.json "prompt_version"): one system line for every provider and mode. Brief working is
# requested so that verbose models fit free-tier token quotas; the final answer goes alone on the last line.
SYSTEM = ("You are an expert electronics engineer. You will be shown a circuit - as a schematic image, or in a "
          "control condition as a text netlist - and asked one question about it. Keep your working brief "
          "(at most about 150 words), then follow the answer-format instruction exactly: put the final answer "
          "alone on the last line.")
TEXT_ONLY_NOTE = ("(No image is available for this question. Give your single best guess in the required "
                  "format anyway.)")
TIMEOUT = 300
GROQ_BASE = "https://api.groq.com/openai/v1"
MISTRAL_BASE = "https://api.mistral.ai/v1"
GITHUB_BASE = "https://models.github.ai/inference"
GITHUB_CATALOG = "https://models.github.ai/catalog/models"
NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"

_last = threading.local()  # headers of the most recent response on this thread


class ProviderError(Exception):
    def __init__(self, status, body, headers=None):
        super().__init__(f"HTTP {status}: {str(body)[:500]}")
        self.status = status
        self.body = str(body)
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}


class QuotaExhausted(Exception):
    """Daily (or otherwise long-term) quota used up: stop this model, resume tomorrow from cache."""


def _b64(png: bytes) -> str:
    return base64.b64encode(png).decode("ascii")


def _post(url, headers, body):
    r = requests.post(url, headers=headers, json=body, timeout=TIMEOUT)
    _last.headers = {k.lower(): v for k, v in r.headers.items()}
    if r.status_code >= 400:
        raise ProviderError(r.status_code, r.text, r.headers)
    return r.json()


def _with_temperature_fallback(fn, body, temp_path):
    """Try with temperature 0; some reasoning models reject the parameter, so retry without it."""
    try:
        return fn(body)
    except ProviderError as exc:
        msg = str(exc).lower()
        if exc.status == 400 and "temperature" in msg and ("unsupported" in msg or "not support" in msg
                                                            or "invalid" in msg):
            obj = body
            for k in temp_path[:-1]:
                obj = obj[k]
            obj.pop(temp_path[-1], None)
            return fn(body)
        raise


def _user_text(question, png):
    if png or question.startswith("NETLIST ("):  # image, or the netlist-as-text control
        return question
    return f"{question}\n{TEXT_ONLY_NOTE}"


# ------------------------------------------------------------------ OpenAI (Responses API)
def call_openai(model_id, key, question, png):
    content = [{"type": "input_text", "text": _user_text(question, png)}]
    if png:
        content.append({"type": "input_image", "image_url": f"data:image/png;base64,{_b64(png)}"})
    body = {"model": model_id, "instructions": SYSTEM, "temperature": 0,
            "input": [{"role": "user", "content": content}], "max_output_tokens": 4096}
    data = _with_temperature_fallback(
        lambda b: _post("https://api.openai.com/v1/responses",
                        {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, b),
        body, ["temperature"])
    if data.get("output_text"):
        return data["output_text"]
    texts = []
    for item in data.get("output", []):
        for c in item.get("content", []) or []:
            if c.get("type") in ("output_text", "text"):
                texts.append(c.get("text", ""))
    return "\n".join(texts)


# ------------------------------------------------------------------ Anthropic (Messages API)
def call_anthropic(model_id, key, question, png):
    content = []
    if png:
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": _b64(png)}})
    content.append({"type": "text", "text": _user_text(question, png)})
    body = {"model": model_id, "max_tokens": 4096, "temperature": 0, "system": SYSTEM,
            "messages": [{"role": "user", "content": content}]}
    data = _with_temperature_fallback(
        lambda b: _post("https://api.anthropic.com/v1/messages",
                        {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, b),
        body, ["temperature"])
    return "\n".join(c.get("text", "") for c in data.get("content", []) if c.get("type") == "text")


# ------------------------------------------------------------------ Google Gemini
def call_gemini(model_id, key, question, png):
    parts = [{"text": _user_text(question, png)}]
    if png:
        parts.append({"inline_data": {"mime_type": "image/png", "data": _b64(png)}})
    body = {"system_instruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 8192}}
    url = f"{GEMINI_BASE}/models/{model_id}:generateContent"
    data = _with_temperature_fallback(
        lambda b: _post(url, {"x-goog-api-key": key, "Content-Type": "application/json"}, b),
        body, ["generationConfig", "temperature"])
    cands = data.get("candidates") or []
    if not cands:
        raise ProviderError(200, f"no candidates: {str(data)[:300]}")
    return "\n".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if "text" in p)


# ------------------------------------------------------------------ OpenAI-compatible chat (OpenRouter, Groq)
def _chat_compatible(url, extra_headers, model_id, key, question, png, image_as_string=False):
    content = [{"type": "text", "text": _user_text(question, png)}]
    if png:
        data_url = f"data:image/png;base64,{_b64(png)}"
        content.append({"type": "image_url", "image_url": data_url if image_as_string else {"url": data_url}})
    body = {"model": model_id, "temperature": 0, "max_tokens": 4096,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]}
    data = _with_temperature_fallback(
        lambda b: _post(url, {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                              **extra_headers}, b),
        body, ["temperature"])
    return data["choices"][0]["message"]["content"] or ""


def call_openrouter(model_id, key, question, png):
    return _chat_compatible("https://openrouter.ai/api/v1/chat/completions", {"X-Title": "CircuitSight benchmark"},
                            model_id, key, question, png)


def call_groq(model_id, key, question, png):
    return _chat_compatible(f"{GROQ_BASE}/chat/completions", {}, model_id, key, question, png)


def call_mistral(model_id, key, question, png):
    # Mistral's chat API takes image_url as a plain data-URL string
    return _chat_compatible(f"{MISTRAL_BASE}/chat/completions", {}, model_id, key, question, png,
                            image_as_string=True)


def call_github(model_id, key, question, png):
    """GitHub Models (free with a GitHub account; token needs the 'Models: read' permission)."""
    return _chat_compatible(f"{GITHUB_BASE}/chat/completions", {}, model_id, key, question, png)


def call_nvidia(model_id, key, question, png):
    return _chat_compatible(f"{NVIDIA_BASE}/chat/completions", {}, model_id, key, question, png)


CALLERS = {"openai": call_openai, "anthropic": call_anthropic, "gemini": call_gemini,
           "openrouter": call_openrouter, "groq": call_groq, "mistral": call_mistral, "github": call_github,
           "nvidia": call_nvidia}


# ------------------------------------------------------------------ model listing (for `circuitsight models`)
def list_models(provider, key):
    if provider == "groq":
        r = requests.get(f"{GROQ_BASE}/models", headers={"Authorization": f"Bearer {key}"}, timeout=60)
        r.raise_for_status()
        return r.json().get("data", [])
    if provider == "gemini":
        r = requests.get(f"{GEMINI_BASE}/models", params={"pageSize": 1000}, headers={"x-goog-api-key": key},
                         timeout=60)
        r.raise_for_status()
        return r.json().get("models", [])
    if provider in ("mistral", "nvidia"):
        base = MISTRAL_BASE if provider == "mistral" else NVIDIA_BASE
        r = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=60)
        r.raise_for_status()
        return r.json().get("data", [])
    if provider == "github":
        r = requests.get(GITHUB_CATALOG, headers={"Authorization": f"Bearer {key}",
                                                  "Accept": "application/vnd.github+json"}, timeout=60)
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else data.get("data", [])
    raise ValueError(provider)


# ------------------------------------------------------------------ rate limiting
def parse_duration(s) -> float | None:
    """'2m59.56s' / '7.66s' / '120ms' / '37s' / '30' -> seconds."""
    if s is None:
        return None
    s = str(s).strip()
    try:
        return float(s)
    except ValueError:
        pass
    total, found = 0.0, False
    for num, unit in re.findall(r"([\d.]+)\s*(ms|h|m|s)", s):
        found = True
        total += float(num) * {"ms": 0.001, "s": 1, "m": 60, "h": 3600}[unit]
    return total if found else None


class RateLimiter:
    """At most `rpm` request starts per minute, plus pauses requested by the server."""

    def __init__(self, rpm: float, sleep=time.sleep, clock=time.monotonic):
        self.interval = 60.0 / rpm if rpm else 0.0
        self.sleep, self.clock = sleep, clock
        self.next_at = 0.0
        self.lock = threading.Lock()

    def acquire(self):
        with self.lock:
            now = self.clock()
            wait = self.next_at - now
            if wait > 0:
                self.sleep(wait)
                now = self.clock()
            self.next_at = max(now, self.next_at) + self.interval

    def pause(self, seconds):
        with self.lock:
            self.next_at = max(self.next_at, self.clock() + seconds)

    TOKEN_RESERVE = 1500  # one image request costs ~1.1k tokens; below this, wait for the token window

    def observe(self, headers):
        """Groq/OpenAI-style headers: if no requests (or too few tokens) are left in the window, wait
        for its reset instead of provoking a 429."""
        if not headers:
            return
        rem = headers.get("x-ratelimit-remaining-requests")
        if rem is not None and str(rem).strip() in ("0", "0.0"):
            reset = parse_duration(headers.get("x-ratelimit-reset-requests")) or 60.0
            self.pause(reset + 1.0)
        tok = headers.get("x-ratelimit-remaining-tokens")
        try:
            low = tok is not None and float(tok) < self.TOKEN_RESERVE
        except ValueError:
            low = False
        if low:
            reset = parse_duration(headers.get("x-ratelimit-reset-tokens")) or 60.0
            self.pause(reset + 1.0)


_DAILY = re.compile(r"per[\s_-]?day|perday|requests per day|\bRPD\b|daily", re.I)


def _retry_delay(exc: ProviderError, attempt: int) -> float:
    ra = parse_duration(exc.headers.get("retry-after"))
    if ra:
        return ra + 1.0
    m = re.search(r'"retryDelay"\s*:\s*"([^"]+)"', exc.body)  # Gemini RetryInfo
    if m and parse_duration(m.group(1)):
        return parse_duration(m.group(1)) + 1.0
    return min(300.0, 15.0 * (2 ** attempt))


def call(provider, model_id, key, question, png, retries=1, limiter: RateLimiter | None = None,
         max_rate_waits=6, sleep=time.sleep):
    """One request with polite throttling.

    429 -> wait (server hint or exponential, 15 s..5 min) up to `max_rate_waits` times;
    daily quota -> QuotaExhausted; 5xx / network -> `retries` retries after 10 s, 20 s ...;
    other 4xx -> returned as an error row (not retried)."""
    rate_waits, transient = 0, 0
    while True:
        if limiter:
            limiter.acquire()
        try:
            t0 = time.time()
            text = CALLERS[provider](model_id, key, question, png)
            if limiter:
                limiter.observe(getattr(_last, "headers", None))
            return {"raw": text, "error": None, "latency_s": round(time.time() - t0, 2),
                    "attempts": rate_waits + transient + 1}
        except ProviderError as exc:
            if limiter:
                limiter.observe(exc.headers)
            if exc.status == 429:
                if _DAILY.search(exc.body) and not re.search(r"per[\s_-]?minute|PerMinute", exc.body):
                    raise QuotaExhausted(str(exc)[:300]) from exc
                if rate_waits >= max_rate_waits:
                    raise QuotaExhausted(f"still rate limited after {rate_waits} waits: {str(exc)[:200]}") from exc
                wait = _retry_delay(exc, rate_waits)
                rate_waits += 1
                if limiter:
                    limiter.pause(wait)
                else:
                    sleep(wait)
                continue
            if exc.status >= 500 and transient < retries:
                transient += 1
                sleep(10.0 * transient)
                continue
            return {"raw": None, "error": str(exc)[:500], "latency_s": None, "attempts": rate_waits + transient + 1}
        except (requests.RequestException, KeyError, json.JSONDecodeError) as exc:
            if transient < retries:
                transient += 1
                sleep(10.0 * transient)
                continue
            return {"raw": None, "error": f"{type(exc).__name__}: {str(exc)[:400]}", "latency_s": None,
                    "attempts": rate_waits + transient + 1}
