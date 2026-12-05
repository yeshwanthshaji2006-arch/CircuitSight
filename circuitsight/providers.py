"""Minimal REST clients for the evaluated models (plain `requests`, no SDK lock-in).

Every call: temperature 0 (dropped automatically if a model rejects it), fixed prompt,
image sent inline as base64 PNG. Returns the raw text; parsing happens in checker.py.
"""
from __future__ import annotations

import base64
import time

import requests

SYSTEM = ("You are an expert electronics engineer. You will be shown a circuit schematic image and asked "
          "one question about it. Follow the answer-format instruction exactly.")
TEXT_ONLY_NOTE = ("(No image is available for this question. Give your single best guess in the required "
                  "format anyway.)")
TIMEOUT = 180


class ProviderError(Exception):
    pass


def _b64(png: bytes) -> str:
    return base64.b64encode(png).decode("ascii")


def _post(url, headers, body):
    r = requests.post(url, headers=headers, json=body, timeout=TIMEOUT)
    if r.status_code >= 400:
        raise ProviderError(f"HTTP {r.status_code}: {r.text[:500]}")
    return r.json()


def _with_temperature_fallback(fn, body, temp_path):
    """Try with temperature 0; some reasoning models reject the parameter, so retry without it."""
    try:
        return fn(body)
    except ProviderError as exc:
        msg = str(exc).lower()
        if "temperature" in msg and ("unsupported" in msg or "not support" in msg or "invalid" in msg):
            obj = body
            for k in temp_path[:-1]:
                obj = obj[k]
            obj.pop(temp_path[-1], None)
            return fn(body)
        raise


# ------------------------------------------------------------------ OpenAI (Responses API)
def call_openai(model_id, key, question, png):
    content = [{"type": "input_text", "text": question if png else f"{question}\n{TEXT_ONLY_NOTE}"}]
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
    content.append({"type": "text", "text": question if png else f"{question}\n{TEXT_ONLY_NOTE}"})
    body = {"model": model_id, "max_tokens": 4096, "temperature": 0, "system": SYSTEM,
            "messages": [{"role": "user", "content": content}]}
    data = _with_temperature_fallback(
        lambda b: _post("https://api.anthropic.com/v1/messages",
                        {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}, b),
        body, ["temperature"])
    return "\n".join(c.get("text", "") for c in data.get("content", []) if c.get("type") == "text")


# ------------------------------------------------------------------ Google Gemini
def call_gemini(model_id, key, question, png):
    parts = [{"text": question if png else f"{question}\n{TEXT_ONLY_NOTE}"}]
    if png:
        parts.append({"inline_data": {"mime_type": "image/png", "data": _b64(png)}})
    body = {"system_instruction": {"parts": [{"text": SYSTEM}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 4096}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent"
    data = _with_temperature_fallback(
        lambda b: _post(url, {"x-goog-api-key": key, "Content-Type": "application/json"}, b),
        body, ["generationConfig", "temperature"])
    cands = data.get("candidates") or []
    if not cands:
        raise ProviderError(f"no candidates: {str(data)[:300]}")
    return "\n".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if "text" in p)


# ------------------------------------------------------------------ OpenRouter (OpenAI-compatible chat)
def call_openrouter(model_id, key, question, png):
    content = [{"type": "text", "text": question if png else f"{question}\n{TEXT_ONLY_NOTE}"}]
    if png:
        content.append({"type": "image_url", "image_url": {"url": f"data:image/png;base64,{_b64(png)}"}})
    body = {"model": model_id, "temperature": 0, "max_tokens": 4096,
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": content}]}
    data = _with_temperature_fallback(
        lambda b: _post("https://openrouter.ai/api/v1/chat/completions",
                        {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                         "X-Title": "CircuitSight benchmark"}, b),
        body, ["temperature"])
    return data["choices"][0]["message"]["content"] or ""


CALLERS = {"openai": call_openai, "anthropic": call_anthropic, "gemini": call_gemini, "openrouter": call_openrouter}


def call(provider, model_id, key, question, png, retries=1):
    """Call a provider with one retry on error (rate limits / transient failures)."""
    last = None
    for attempt in range(retries + 1):
        try:
            t0 = time.time()
            text = CALLERS[provider](model_id, key, question, png)
            return {"raw": text, "error": None, "latency_s": round(time.time() - t0, 2), "attempts": attempt + 1}
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < retries:
                time.sleep(5 * (attempt + 1))
    return {"raw": None, "error": str(last)[:500], "latency_s": None, "attempts": retries + 1}
