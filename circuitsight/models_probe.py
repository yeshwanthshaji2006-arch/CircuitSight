"""Verify model ids before spending quota.

    python -m circuitsight models            # report only
    python -m circuitsight models --write    # also update models.json

For each provider with a key:
  * Groq: list GET /openai/v1/models, check each configured id is listed, then send ONE tiny image
    request to confirm image input really works. If a primary model fails, enable its fallback.
  * Gemini: list GET /v1beta/models, keep 'flash' models that support generateContent (skipping
    lite/tts/live/preview/... variants), newest first, and probe each with one tiny image request until
    one answers. A model that is not on the free tier answers 429/403 with a zero limit and is skipped.
Each probe costs one request of that model's daily quota.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import time

from PIL import Image

from . import providers
from .evaluate import ROOT, load_dotenv

PROBE_Q = "What colour is the square in this image? Answer with one word."


def probe_png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (220, 30, 30)).save(buf, format="PNG")
    return buf.getvalue()


LIMIT_HEADERS = ("x-ratelimit-limit-requests", "x-ratelimit-remaining-requests", "x-ratelimit-reset-requests",
                 "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens")
LIMITS = {}  # (provider, model id) -> rate-limit headers seen on the probe response


def probe(provider, model_id, key):
    providers._last.headers = {}
    try:
        out = providers.call(provider, model_id, key, PROBE_Q, probe_png(), retries=0, max_rate_waits=1)
    except providers.QuotaExhausted as exc:
        return "no_quota", str(exc)[:160]
    finally:
        h = getattr(providers._last, "headers", {}) or {}
        LIMITS[(provider, model_id)] = {k: h[k] for k in LIMIT_HEADERS if k in h}
    if out["raw"] is not None:
        ok = "red" in out["raw"].lower()
        return ("ok_vision" if ok else "answered_wrong"), out["raw"].strip()[:60]
    err = out["error"] or ""
    if re.search(r"image|vision|multimodal|content type|image_url", err, re.I):
        return "no_vision", err[:160]
    if re.search(r"not found|does not exist|decommission|model_not_found|404", err, re.I):
        return "not_available", err[:160]
    return "error", err[:160]


def _version_key(name):
    nums = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)", name)]
    return nums[0] if nums else 0.0


def gemini_candidates(models, avoid):
    out = []
    for m in models:
        name = m.get("name", "").split("/")[-1]
        methods = m.get("supportedGenerationMethods", [])
        if "flash" not in name or "generateContent" not in methods:
            continue
        if any(a in name for a in avoid):
            continue
        out.append(name)
    return sorted(set(out), key=lambda n: (-_version_key(n), len(n), n))


def run(write=False, log=print):
    load_dotenv()
    path = os.path.join(ROOT, "models.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    report = []
    by_name = {m["name"]: m for m in cfg["models"]}

    # ---------------- Groq
    gkey = os.environ.get("GROQ_API_KEY")
    groq_models = [m for m in cfg["models"] if m["provider"] == "groq"]
    if gkey and groq_models:
        listed = {x["id"]: x for x in providers.list_models("groq", gkey)}
        log(f"Groq: {len(listed)} models listed")
        vision_hint = sorted(i for i in listed if re.search(r"llama-4|vision|vl|scout|maverick|qwen", i))
        log(f"  candidates that may take images: {', '.join(vision_hint) or '-'}")
        failed = []
        for m in groq_models:
            status, detail = ("not_listed", "not in /models") if m["id"] not in listed else probe("groq", m["id"], gkey)
            report.append((m["name"], m["id"], status, detail))
            log(f"  {m['name']:24s} {m['id']:48s} {status:15s} {detail}")
            if status != "ok_vision" and not m.get("fallback_for"):
                failed.append(m["name"])
        for m in groq_models:
            fb_for = m.get("fallback_for")
            if fb_for:
                fb_status = next(r[2] for r in report if r[0] == m["name"])
                need = [n for n in failed if n in fb_for]
                m["enabled"] = bool(need) and fb_status == "ok_vision"
                if need:
                    log(f"  -> fallback {m['name']} {'ENABLED' if m['enabled'] else 'also unavailable'} "
                        f"(replaces {', '.join(need)})")
        for n in failed:
            by_name[n]["enabled"] = False
    else:
        log("Groq: GROQ_API_KEY not set - skipped")

    # ---------------- Gemini
    key = os.environ.get("GEMINI_API_KEY")
    gem = [m for m in cfg["models"] if m["provider"] == "gemini"]
    if key and gem:
        models = providers.list_models("gemini", key)
        for m in gem:
            cands = gemini_candidates(models, m.get("avoid", []))
            lite = gemini_candidates([x for x in models if "lite" in x.get("name", "")],
                                     [a for a in m.get("avoid", []) if a != "lite"])
            log(f"Gemini: {len(models)} models listed; flash candidates (newest first): {', '.join(cands) or '-'}")
            chosen = None
            for cid in cands + lite:
                status, detail = probe("gemini", cid, key)
                log(f"  {cid:40s} {status:15s} {detail}")
                report.append((m["name"], cid, status, detail))
                if status == "ok_vision":
                    chosen = cid
                    break
            if chosen:
                m["id"] = chosen
                m["enabled"] = True
                log(f"  -> {m['name']} = {chosen}" + ("  (Flash-Lite: no full Flash answered on this key)"
                                                       if "lite" in chosen else ""))
            else:
                m["enabled"] = False
                log(f"  -> no Gemini Flash model answered; {m['name']} disabled")
    else:
        log("Gemini: GEMINI_API_KEY not set - skipped")

    # ---------------- Mistral / GitHub Models / NVIDIA: probe the configured id, then its candidates
    for prov in ("mistral", "github", "nvidia"):
        ms = [m for m in cfg["models"] if m["provider"] == prov]
        if not ms:
            continue
        key_env = ms[0]["key_env"]
        k = os.environ.get(key_env)
        if not k:
            log(f"{prov}: {key_env} not set - skipped")
            for m in ms:
                report.append((m["name"], m["id"], "skipped_no_key", f"{key_env} not set"))
            continue
        try:
            listed = providers.list_models(prov, k)
            ids = {(x.get("id") or x.get("name") or "") for x in listed}
            log(f"{prov}: {len(ids)} models listed")
        except Exception as exc:  # listing is a convenience; the image probe below is what counts
            ids = set()
            log(f"{prov}: could not list models ({str(exc)[:120]})")
        for m in ms:
            chosen = None
            for cid in [m["id"]] + [c for c in m.get("candidates", []) if c != m["id"]]:
                status, detail = probe(prov, cid, k)
                note = "" if not ids else (" (listed)" if cid in ids else " (not in list)")
                log(f"  {m['name']:24s} {cid:48s} {status:15s} {detail}{note}")
                report.append((m["name"], cid, status, detail))
                if status == "ok_vision":
                    chosen = cid
                    break
            if chosen:
                m["id"] = chosen
                if not m.get("optional"):
                    m["enabled"] = True
            elif not m.get("optional"):
                m["enabled"] = False
                log(f"  -> {m['name']} disabled (no candidate answered the image probe)")

    if write:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
            f.write("\n")
        log(f"models.json updated")
    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    prov_of = {m["name"]: m["provider"] for m in cfg["models"]}
    for m in cfg["models"]:  # models not probed at all: say why
        if m["provider"] != "baseline" and not any(r[0] == m["name"] for r in report):
            why = (f"{m['key_env']} not set" if not os.environ.get(m["key_env"] or "")
                   else "not probed (optional provider)")
            report.append((m["name"], m["id"], "skipped", why))
    check = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "prompt_version": cfg.get("prompt_version"),
             "models": [{"name": a, "provider": prov_of.get(a), "id": b, "status": c, "detail": d,
                         "rate_limit_headers": LIMITS.get((prov_of.get(a), b), {})} for a, b, c, d in report]}
    for fn, obj in (("models_check.json", check), ("model_probe.json", check["models"])):
        with open(os.path.join(ROOT, "results", fn), "w", encoding="utf-8", newline="\n") as f:
            json.dump(obj, f, indent=1)
    for (prov, mid), h in LIMITS.items():
        if h:
            log(f"  limits {prov}:{mid}: " + ", ".join(f"{k.replace('x-ratelimit-', '')}={v}" for k, v in h.items()))
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("action", nargs="?", default="check", choices=["check"],
                    help="`models check` (the default): probe every model with a key -> results/models_check.json")
    ap.add_argument("--write", action="store_true", help="update models.json with the verified choices")
    a = ap.parse_args(argv)
    run(a.write)


if __name__ == "__main__":
    main()
