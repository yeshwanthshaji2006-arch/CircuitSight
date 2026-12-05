"""Evidence checks: is everything a question depends on actually visible in the image?

1. Visibility (gating): every label a question depends on is rendered, fully inside the canvas,
   not overlapping another label, and at least MIN_FONT_PX tall. Uses real pixel bounding boxes
   reported by matplotlib for the rendered text.
2. OCR (non-gating, reported): if tesseract is installed, re-read the image and count how many
   component names are recovered. OCR is noisy (Ω, sketch style), so it is evidence, not a gate;
   gating on it would also make the benchmark depend on the machine.
3. Image consistency (used by validation and mutation tests): the stored PNG must equal a fresh
   render of the stored netlist + layout. Any edit to the image (erased label, flipped switch)
   is caught, and the differing region is localised to the label boxes it touches.
"""
from __future__ import annotations

import io
import re
import shutil

import numpy as np
from PIL import Image

MIN_FONT_PX = 12.0


def _overlap(a, b, shrink=1.0):
    ax0, ay0, ax1, ay1 = a[0] + shrink, a[1] + shrink, a[2] - shrink, a[3] - shrink
    bx0, by0, bx1, by1 = b[0] + shrink, b[1] + shrink, b[2] - shrink, b[3] - shrink
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


def check_visibility(meta: dict, required: list[str]) -> dict:
    labels = meta["labels"]
    W, H = meta["width"], meta["height"]
    problems = []
    for owner in required:
        mine = [lab for lab in labels if lab["owner"] == owner]
        if not mine:
            problems.append(f"{owner}: label not rendered")
            continue
        for lab in mine:
            x0, y0, x1, y1 = lab["bbox"]
            if x0 < 0 or y0 < 0 or x1 > W or y1 > H:
                problems.append(f"{owner}: label outside canvas")
            if lab["font_px"] < MIN_FONT_PX:
                problems.append(f"{owner}: font {lab['font_px']:.1f}px < {MIN_FONT_PX}px")
            for other in labels:
                if other is lab:
                    continue
                if _overlap(lab["bbox"], other["bbox"]):
                    problems.append(f"{owner}: label overlaps {other['owner']}")
    return {"visible": not problems, "problems": sorted(set(problems)),
            "checked": len(required), "min_font_px": min((lab["font_px"] for lab in labels), default=0)}


def netlabels_ok(meta: dict) -> dict:
    """Every net name must appear on at least two labels (a net label only means something if its
    partner is drawn too), and every one of them must pass the visibility check."""
    from collections import Counter
    cnt = Counter(lab["owner"] for lab in meta["labels"] if lab["owner"].startswith("net:"))
    problems = [f"{o}: drawn {n}x, needs a matching partner" for o, n in sorted(cnt.items()) if n < 2]
    vis = check_visibility(meta, sorted(cnt))
    return {"ok": not problems and vis["visible"], "nets": dict(sorted(cnt.items())),
            "problems": problems + vis["problems"]}


def all_labels_ok(meta: dict) -> dict:
    out = check_visibility(meta, sorted({lab["owner"] for lab in meta["labels"]}))
    nl = netlabels_ok(meta)
    if not nl["ok"]:
        out = {**out, "visible": False, "problems": sorted(set(out["problems"] + nl["problems"]))}
    return out


# ------------------------------------------------------------------ OCR
def ocr_available() -> bool:
    if not shutil.which("tesseract"):
        return False
    try:
        import pytesseract  # noqa: F401
        return True
    except ImportError:
        return False


def ocr_names(png: bytes) -> set[str]:
    import pytesseract
    img = Image.open(io.BytesIO(png)).convert("L")
    img = img.resize((img.width * 2, img.height * 2))
    txt = pytesseract.image_to_string(img, config="--psm 11")
    found = re.findall(r"\b(SW|sw|[RDSrds])\s?(\d{1,2})\b", txt)
    return {f"{a.upper()[0]}{b}" for a, b in found}  # KiCad style writes switches as SW1


def ocr_check(png: bytes, names: list[str]) -> dict:
    if not ocr_available():
        return {"ocr": "unavailable"}
    found = ocr_names(png)
    hit = [n for n in names if n in found]
    return {"ocr": "ok", "recovered": len(hit), "total": len(names),
            "rate": round(len(hit) / max(1, len(names)), 3)}


# ------------------------------------------------------------------ image consistency
def image_diff(png_a: bytes, png_b: bytes, labels: list[dict] | None = None) -> dict:
    a = np.asarray(Image.open(io.BytesIO(png_a)).convert("L"), dtype=np.int16)
    b = np.asarray(Image.open(io.BytesIO(png_b)).convert("L"), dtype=np.int16)
    if a.shape != b.shape:
        return {"consistent": False, "reason": f"size {a.shape} vs {b.shape}", "changed_px": None, "regions": []}
    mask = np.abs(a - b) > 40
    n = int(mask.sum())
    regions = []
    if n and labels:
        for lab in labels:
            x0, y0, x1, y1 = (int(round(v)) for v in lab["bbox"])
            if mask[max(0, y0):y1, max(0, x0):x1].any():
                regions.append(lab["owner"])
    return {"consistent": n == 0, "changed_px": n, "regions": sorted(set(regions))}
