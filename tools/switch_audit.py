"""Switch legibility audit.

Renders every switch state (open / closed) in all four drawing styles, at the benchmark's own resolution
(80 dpi, 40 px per drawing unit), horizontally and vertically, at the thinnest and thickest line width
each style uses. For every rendering it measures, on the actual pixels:

* contact: whether the blade and the right-hand contact form one connected ink stroke (closed must,
  open must not), and
* gap_px: the smallest pixel gap between the blade and the contact (0 when they touch).

It also re-draws real benchmark circuits (one per style) with every switch flipped, so the two states
can be compared in context. Output: validation/switch_audit/ (PNG sheets + audit.json + README.md).

    python tools/switch_audit.py
"""
from __future__ import annotations

import copy
import glob
import json
import os
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import schemdraw  # noqa: E402
import schemdraw.elements as elm  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402

from circuitsight import layouts as LY  # noqa: E402
from circuitsight.render import DPI, KICAD, ClearSwitch, render, scan_effect  # noqa: E402

OUT = "validation/switch_audit"
LW_RANGE = {"clean": (1.5, 2.5), "kicad": (1.0, 1.0), "sketch": (1.5, 2.5), "scan": (1.5, 2.5)}


def style_flags(kind):
    return {"kicad": kind == "kicad", "sketch": kind == "sketch", "scan": kind == "scan"}


def draw_switch(kind, closed, vertical, lw, old=False):
    """One switch between two wire stubs, drawn exactly as render.py draws it. Returns an RGB image."""
    f = style_flags(kind)
    rc = {"path.sketch": (0.6, 90.0, 3.0) if f["sketch"] else None, "svg.hashsalt": "circuitsight"}
    with plt.rc_context(rc):
        d = schemdraw.Drawing(show=False)
        d.config(unit=3, fontsize=12, font="DejaVu Sans", lw=lw, margin=0.6)
        col = {"color": KICAD["wire"]} if f["kicad"] else {}
        direction = "up" if vertical else "right"
        d.add(getattr(elm.Line(**col), direction)(1.0))
        e = elm.Switch(nc=closed) if old else ClearSwitch(closed=closed)
        if f["kicad"]:
            e = e.color(KICAD["body"])
        d.add(getattr(e, direction)(3.0))
        d.add(getattr(elm.Line(**col), direction)(1.0))
        sfig = d.draw(show=False)
        fig = sfig.getfig()
        fig.set_dpi(DPI)
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        rgba = np.asarray(canvas.buffer_rgba()).copy()
        plt.close(fig)
    img = Image.fromarray(rgba, "RGBA")
    bg = Image.new("RGB", img.size, "white")
    bg.paste(img, mask=img.split()[3])
    if f["scan"]:
        bg = scan_effect(bg, seed=12345)
    return bg


def ink_mask(img):
    a = np.asarray(img.convert("L")).astype(np.int16)
    return a < 150


def components(mask):
    """8-connected labelling of ink pixels (plain flood fill; the images are small)."""
    lab = np.zeros(mask.shape, int)
    n = 0
    H, W = mask.shape
    for y, x in zip(*np.nonzero(mask)):
        if lab[y, x]:
            continue
        n += 1
        stack = [(y, x)]
        lab[y, x] = n
        while stack:
            cy, cx = stack.pop()
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = cy + dy, cx + dx
                    if 0 <= ny < H and 0 <= nx < W and mask[ny, nx] and not lab[ny, nx]:
                        lab[ny, nx] = n
                        stack.append((ny, nx))
    return lab, n


def measure(img, vertical):
    """Is the stroke from one wire stub to the other unbroken, and how wide is the gap if not?"""
    m = ink_mask(img)
    lab, _ = components(m)
    ys, xs = np.nonzero(m)
    if vertical:   # drawn upward: start stub at the bottom, end stub at the top
        a = lab[ys.max(), xs[ys == ys.max()][0]]
        b = lab[ys.min(), xs[ys == ys.min()][0]]
    else:
        a = lab[ys[xs == xs.min()][0], xs.min()]
        b = lab[ys[xs == xs.max()][0], xs.max()]
    connected = bool(a == b)
    gap = 0.0
    if not connected:
        pa = np.argwhere(lab == a)
        pb = np.argwhere(lab == b)
        # smallest distance between the two ink groups (sub-sampled for speed)
        pa = pa[:: max(1, len(pa) // 1500)]
        pb = pb[:: max(1, len(pb) // 1500)]
        dist = np.sqrt(((pa[:, None, :] - pb[None, :, :]) ** 2).sum(-1))
        gap = float(dist.min())
    return connected, round(gap, 1)


def sheet(kind, cells):
    """cells: list of (caption, image), in (open, closed) pairs: one row per pair, each row as tall as its images."""
    def crop(im):  # trim white margins (keep 10 px) so the symbols fill the sheet
        m = np.asarray(im.convert("L")) < 200
        ys, xs = np.nonzero(m)
        if not len(ys):
            return im
        return im.crop((max(0, xs.min() - 10), max(0, ys.min() - 10), min(im.width, xs.max() + 11), min(im.height, ys.max() + 11)))
    cells = [(c, crop(im)) for c, im in cells]
    w = max(c[1].width for c in cells) + 40
    rows = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    heights = [max(im.height for _, im in r) + 36 for r in rows]
    out = Image.new("RGB", (2 * w, sum(heights) + 40), "white")
    dr = ImageDraw.Draw(out)
    dr.text((12, 10), f"style: {kind}   (left: OPEN, right: CLOSED; benchmark resolution, not scaled)", fill="black")
    y = 40
    for r, h in zip(rows, heights):
        for j, (cap, im) in enumerate(r):
            x = j * w + 20
            dr.text((x, y + 4), cap, fill=(0, 0, 160))
            out.paste(im, (x, y + 22))
        y += h
    return out


def context_examples():
    """One real benchmark circuit per style, drawn as it is and with every switch flipped."""
    picked = {}
    for p in sorted(glob.glob("tasks/*-L0-*/task.json")):
        with open(p, encoding="utf-8") as f:
            t = json.load(f)
        sw = [k for k, v in t["spec"]["components"].items() if v.get("kind") == "SW"]
        if not sw:
            continue
        kind = LY.style_name(t["style"])
        if kind in picked:
            continue
        picked[kind] = t
        if len(picked) == len(LY.STYLE_KINDS):
            break
    out = []
    for kind, t in picked.items():
        spec2 = copy.deepcopy(t["spec"])
        for k, v in spec2["components"].items():
            if v.get("kind") == "SW":
                v["closed"] = not v["closed"]
        a = Image.open(os.path.join("tasks", t["task_id"], "image.png")).convert("RGB")
        b = Image.open(__import__("io").BytesIO(render(spec2, t["layout"], t["style"])[0])).convert("RGB")
        states = {k: v["closed"] for k, v in t["spec"]["components"].items() if v.get("kind") == "SW"}
        a.save(os.path.join(OUT, f"context_{kind}_{t['task_id']}_as_in_benchmark.png"))
        b.save(os.path.join(OUT, f"context_{kind}_{t['task_id']}_switches_flipped.png"))
        out.append({"style": kind, "task_id": t["task_id"],
                    "switches_in_benchmark": {k: ("closed" if c else "open") for k, c in states.items()}})
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    results = []
    for kind in LY.STYLE_KINDS:
        cells = []
        for lw in sorted(set(LW_RANGE[kind])):
            for vertical in (False, True):
                for closed in (False, True):
                    im = draw_switch(kind, closed, vertical, lw)
                    conn, gap = measure(im, vertical)
                    ok = conn if closed else (not conn and gap >= 8)
                    state = "closed" if closed else "open"
                    orient = "vertical" if vertical else "horizontal"
                    results.append({"style": kind, "lw": lw, "orientation": orient, "state": state,
                                    "blade_touches_contact": conn, "gap_px": gap, "pass": bool(ok)})
                    cells.append((f"{state}, {orient}, lw={lw}: touch={conn}, gap={gap}px", im))
        sheet(kind, cells).save(os.path.join(OUT, f"symbols_{kind}.png"))
    # the symbol used before the audit (schemdraw's normally-closed contact), for comparison only
    before = []
    cells = []
    for closed in (False, True):
        im = draw_switch("clean", closed, False, 1.5, old=True)
        conn, gap = measure(im, False)
        state = "closed" if closed else "open"
        before.append({"state": state, "blade_touches_contact": conn, "gap_px": gap})
        cells.append((f"OLD symbol, {state}: touch={conn}, gap={gap}px", im))
    sheet("clean, BEFORE the fix", cells).save(os.path.join(OUT, "before_old_symbol.png"))
    ctx = context_examples()
    passed = all(r["pass"] for r in results)
    opens = [r["gap_px"] for r in results if r["state"] == "open"]
    summary = {"pass": passed, "renderings": len(results), "failed": [r for r in results if not r["pass"]],
               "open_gap_px_min": min(opens), "open_gap_px_max": max(opens),
               "rule": "closed: blade and contact are one unbroken ink stroke; open: they are separate and at "
                       "least 8 px apart (at the benchmark's own 80 dpi)",
               "results": results, "context_examples": ctx,
               "before": {"symbol": "schemdraw Switch(nc=True): tilted blade that only grazes the top of the far "
                                    "contact; passed the pixel test but read as open by eye, so it was replaced",
                          "results": before}}
    with open(os.path.join(OUT, "audit.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1)
    print(f"switch audit: {len(results)} renderings, pass={passed}, open gap {min(opens)}-{max(opens)} px")
    for r in summary["failed"]:
        print("  FAIL", r)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
