"""Parse free-text model answers and grade them against reference answers.

The parser is deliberately tolerant (it accepts '4.7k', '4k7', '4,700', '4.5 mA', 'Answer: D1, D3')
because we want to measure circuit understanding, not formatting. Every unit conversion or
fallback is recorded in `note`, and anything that cannot be parsed is a *format failure*.
"""
from __future__ import annotations

import math
import re

NUM = r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?"
RKM = re.compile(r"\b(\d+)([kKMR])(\d+)\b")
ENUMS = ("series", "parallel", "neither")


def _focus(text: str) -> tuple[str, str]:
    """Narrow a verbose answer down to the part most likely to hold the final answer."""
    t = (text or "").strip()
    t = t.replace("**", "").replace("`", "").replace(" ", " ").replace(" ", " ")
    m = list(re.finditer(r"(?:final\s+answer|answer)\s*(?:is)?\s*[:=]?\s*(.+)", t, re.I))
    if m:
        return m[-1].group(1).strip(), "answer-tag"
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if len(lines) > 1:
        return lines[-1], "last-line"
    return t, ""


def parse_number(text: str, unit: str | None):
    t, note = _focus(text)
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)  # thousands separators
    m = RKM.search(t)  # RKM notation such as 4k7, 2M2, 4R7
    if m and unit == "ohm":
        mult = {"k": 1e3, "K": 1e3, "M": 1e6, "R": 1.0}[m.group(2)]
        return float(f"{m.group(1)}.{m.group(3)}") * mult, (note + " rkm").strip(), False
    tokens = list(re.finditer(rf"({NUM})\s*(k|K|M|m|µ|u|n)?\s*(Ω|ohms?|Ohms?|A|V|mA|mV|µA|uA)?", t))
    tokens = [x for x in tokens if x.group(1) not in ("-", "+")]
    if not tokens:
        return None, (note + " no-number").strip(), False
    distinct = {x.group(1) for x in tokens}
    tok = tokens[-1]
    val = float(tok.group(1))
    prefix, unit_txt = tok.group(2) or "", tok.group(3) or ""
    if unit_txt in ("mA", "mV", "µA", "uA"):
        prefix, unit_txt = unit_txt[0], unit_txt[1:]
    scale = {"": 1.0, "k": 1e3, "K": 1e3, "M": 1e6, "m": 1e-3, "µ": 1e-6, "u": 1e-6, "n": 1e-9}[prefix]
    conv = ""
    if unit == "ohm":
        if prefix in ("k", "K", "M"):
            val *= scale
            conv = f" scaled-{prefix}"
    elif unit == "mA":
        if unit_txt == "A":
            val = val * scale * 1e3
            conv = " converted-to-mA" if prefix != "m" else ""
    elif unit == "V":
        if unit_txt == "V" and prefix:
            val *= scale
            conv = f" converted-{prefix}V"
    return val, (note + conv + (" multi-number" if len(distinct) > 1 else "")).strip(), len(distinct) > 1


def parse_enum(text: str, choices=ENUMS):
    """Exact-word match against the allowed choices (case-insensitive); returns the choice as spelled
    in `choices`."""
    t, note = _focus(text)
    canon = {c.lower(): c for c in choices}
    pat = r"\b(" + "|".join(re.escape(c) for c in canon) + r")\b"
    found = re.findall(pat, t.lower())
    if not found:
        found = re.findall(pat, (text or "").lower())
        note = (note + " full-text").strip()
    if not found:
        return None, (note + " no-enum").strip()
    return canon[found[-1]], (note + (" multi-enum" if len(set(found)) > 1 else "")).strip()


def parse_labelset(text: str, valid: list[str] | None = None):
    t, note = _focus(text)
    labels = [f"{a.upper()}{b}" for a, b in re.findall(r"\b([A-Za-z]{1,2})\s?(\d{1,2})\b", t)]
    if valid:
        # Ignore other part types (R1, V1, 5V ...) but keep every label of the asked type, including ones the
        # circuit does not have: "D1, D2" for a one-LED circuit names a part that does not exist and is wrong.
        # (Filtering those out made "list every LED" a no-image guess that is right whenever all LEDs are lit.)
        prefixes = {v.rstrip("0123456789") for v in valid}
        labels = [x for x in labels if x.rstrip("0123456789") in prefixes]
    if labels:
        return sorted(set(labels), key=lambda s: (s[0], int(s[1:]))), note
    if re.search(r"\b(none|no leds?|nothing|empty)\b", t, re.I) or t.strip() in ("[]", "{}", "-"):
        return [], note
    return None, (note + " no-labels").strip()


def parse(task: dict, raw: str):
    at = task["answer_type"]
    if at in ("int", "float"):
        val, note, _multi = parse_number(raw, task.get("unit"))
        if val is not None and at == "int":
            if not math.isclose(val, round(val)):
                return None, note + " non-integer"
            val = int(round(val))
        return val, note
    if at == "enum":
        return parse_enum(raw, task.get("choices") or ENUMS)
    if at == "labelset":
        return parse_labelset(raw, task.get("valid_labels"))
    raise ValueError(at)


def is_correct(task: dict, value) -> bool:
    at, ref = task["answer_type"], task["answer"]
    if value is None:
        return False
    if at == "int":
        return int(value) == int(ref)
    if at == "float":
        tol = task["tolerance"]
        return abs(float(value) - float(ref)) <= max(tol["abs"], tol["rel"] * abs(float(ref)))
    if at == "enum":
        return str(value).lower() == str(ref).lower()
    if at == "labelset":
        return set(value) == set(ref)
    raise ValueError(at)


def grade(task: dict, raw: str) -> dict:
    value, note = parse(task, raw)
    return {"parsed": value, "parse_ok": value is not None, "correct": is_correct(task, value), "note": note}
