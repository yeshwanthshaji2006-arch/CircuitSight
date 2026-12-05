"""Netlist spec -> schematic PNG (schemdraw), plus pixel bounding boxes of every label.

Layout algorithm: every sub-network is a box with a width and an extent above / below its
wire axis. Series boxes are placed side by side, parallel boxes are stacked between two
vertical rails, a bridge is a diamond, a distractor stub hangs a resistor up from a junction.
Then the battery and the return wire close the loop. All coordinates are computed here and
handed to schemdraw with explicit .at()/.to(), so the drawing is fully deterministic.
"""
from __future__ import annotations

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import schemdraw  # noqa: E402
import schemdraw.elements as elm  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402

from .layouts import apply_layout  # noqa: E402

DPI = 80               # 0.5 in per unit  ->  40 px per drawing unit
MIN_WIDTH = 1024
PAD_PX = 24

# extents (units) above / below the wire axis for each leaf kind: room for symbol + label
EXT = {"R": (1.55, 0.45), "LED": (1.05, 1.0), "DIODE": (0.5, 1.0), "SW": (1.15, 0.35)}


class Geo:
    def __init__(self, comps, spacing, elem_len):
        self.comps = comps
        self.s = spacing
        self.el = elem_len
        self.gap = 0.5 * spacing
        self.rail = 0.6 * spacing
        self.vgap = 0.45 * spacing
        self.prims = []

    # ------------------------------------------------------------- measure
    def measure(self, node):
        t = node["t"]
        if t == "L":
            up, dn = EXT[self.comps[node["n"]]["kind"]]
            return self.el, up, dn
        if t == "X":
            return 4.0, 3.4, 0.3
        if t == "S":
            ms = [self.measure(c) for c in node["c"]]
            return (sum(m[0] for m in ms) + self.gap * (len(ms) - 1),
                    max(m[1] for m in ms), max(m[2] for m in ms))
        if t == "P":
            ms = [self.measure(c) for c in node["c"]]
            w = max(m[0] for m in ms) + 2 * self.rail
            y = 0.0
            for i in range(1, len(ms)):
                y -= ms[i - 1][2] + self.vgap + ms[i][1]
            return w, ms[0][1], -y + ms[-1][2]
        if t == "B":
            h = 2.6
            return 8.0 * max(1.0, self.s), h + 1.4, h + 1.4
        raise ValueError(t)

    # ------------------------------------------------------------- place
    def add(self, kind, p1, p2, **kw):
        self.prims.append({"kind": kind, "p1": p1, "p2": p2, **kw})

    def leaf(self, name, p1, p2, label_side="top"):
        c = self.comps[name]
        k = c["kind"]
        if k in ("LED", "DIODE") and c.get("rev"):
            p1, p2 = p2, p1  # anode always at the drawing start; reversed parts are drawn backwards
        self.add(k, p1, p2, name=name, label_side=label_side)

    def place(self, node, x, y):
        t = node["t"]
        w, up, dn = self.measure(node)
        if t == "L":
            self.leaf(node["n"], (x, y), (x + w, y))
        elif t == "X":
            self.add("wire", (x, y), (x + w, y))
            xm = x + 2.6
            self.add("R", (xm, y), (xm, y + 3.0), name=node["n"], label_side="left")
            self.add("odot", (xm, y + 3.0), (xm, y + 3.0))
            self.add("dot", (xm, y), (xm, y))
        elif t == "S":
            cx = x
            kids = node["c"]
            for i, ch in enumerate(kids):
                cw = self.measure(ch)[0]
                self.place(ch, cx, y)
                cx += cw
                if i < len(kids) - 1:
                    self.add("wire", (cx, y), (cx + self.gap, y))
                    cx += self.gap
        elif t == "P":
            kids = node["c"]
            ms = [self.measure(c) for c in kids]
            inner = w - 2 * self.rail
            ys = [y]
            for i in range(1, len(kids)):
                ys.append(ys[-1] - (ms[i - 1][2] + self.vgap + ms[i][1]))
            self.add("wire", (x, y), (x, ys[-1]))
            self.add("wire", (x + w, y), (x + w, ys[-1]))
            for i, (ch, m, yi) in enumerate(zip(kids, ms, ys)):
                cx = x + self.rail + (inner - m[0]) / 2
                self.add("wire", (x, yi), (cx, yi))
                self.place(ch, cx, yi)
                self.add("wire", (cx + m[0], yi), (x + w, yi))
                if i < len(kids) - 1:
                    self.add("dot", (x, yi), (x, yi))
                    self.add("dot", (x + w, yi), (x + w, yi))
        elif t == "B":
            h = 2.6
            L, R, T, Bt = (x, y), (x + w, y), (x + w / 2, y + h), (x + w / 2, y - h)
            a, b, c, d, e = node["c"]
            self.leaf_any(a, L, T, "top")
            self.leaf_any(c, T, R, "top")
            self.leaf_any(b, L, Bt, "bottom")
            self.leaf_any(d, Bt, R, "bottom")
            self.leaf_any(e, T, Bt, "right")
            for p in (L, R, T, Bt):
                self.add("dot", p, p)
        else:
            raise ValueError(t)

    def leaf_any(self, node, p1, p2, side):
        assert node["t"] == "L", "bridge arms are single components"
        self.leaf(node["n"], p1, p2, label_side=side)


def build_primitives(spec, layout, style):
    tree = apply_layout(spec["tree"], layout)
    g = Geo(spec["components"], layout.get("spacing", 1.0), style.get("elem_len", 3.0))
    W, U, D = g.measure(tree)
    x0 = 1.5
    g.place(tree, x0, 0.0)
    xe = x0 + W + 1.0
    yb = -max(D + 1.0, 3.6)
    g.add("wire", (0, 0), (x0, 0))
    g.add("wire", (x0 + W, 0), (xe, 0))
    g.add("wire", (xe, 0), (xe, yb))
    g.add("wire", (xe, yb), (0, yb))
    g.add("battery", (0, yb), (0, 0), name=spec["battery"]["name"],
          text=f"{spec['battery']['volts']:g} V", label_side="left")
    g.add("ground", (0, yb), (0, yb))
    prims = g.prims
    if layout.get("mirror"):
        for p in prims:
            p["p1"] = (-p["p1"][0], p["p1"][1])
            p["p2"] = (-p["p2"][0], p["p2"][1])
            if p.get("label_side") == "left":
                p["label_side"] = "right"
            elif p.get("label_side") == "right":
                p["label_side"] = "left"
    return tree, prims


def _label_text(spec, p):
    if p["kind"] == "battery":
        return p["text"]
    c = spec["components"][p["name"]]
    if c["kind"] == "R":
        return f"{p['name']}\n{c['label']}"
    return p["name"]


def _draw_element(d, spec, p):
    k = p["kind"]
    (x1, y1), (x2, y2) = p["p1"], p["p2"]
    if k == "wire":
        d.add(elm.Line().at(p["p1"]).to(p["p2"]))
        return None
    if k == "dot":
        d.add(elm.Dot().at(p["p1"]))
        return None
    if k == "odot":
        d.add(elm.Dot(open=True).at(p["p1"]))
        return None
    if k == "ground":
        d.add(elm.Ground().at(p["p1"]))
        return None
    flip = False
    # normalise direction: non-vertical parts left->right, vertical parts bottom->top,
    # so that schemdraw's label sides are predictable
    if abs(x2 - x1) > 1e-9:
        if x2 < x1:
            flip = True
    elif y2 < y1:
        flip = True
    a, b = (p["p2"], p["p1"]) if flip else (p["p1"], p["p2"])
    vertical = abs(x2 - x1) <= 1e-9
    side = p.get("label_side", "top")
    if vertical:
        loc = "top" if side == "left" else "bottom"
    else:
        loc = "bottom" if side == "bottom" else "top"
    if k == "R":
        e = elm.Resistor()
    elif k in ("LED", "DIODE"):
        e = elm.LED() if k == "LED" else elm.Diode()
        if flip:
            e = e.reverse()
        if not vertical and side == "top":
            loc = "bottom"  # keep LED / diode names clear of the light arrows
    elif k == "SW":
        e = elm.Switch(nc=bool(spec["components"][p["name"]]["closed"]))
    elif k == "battery":
        e = elm.Battery()
        if flip:
            e = e.reverse()
    else:
        raise ValueError(k)
    text = _label_text(spec, p)
    d.add(e.at(a).to(b).label(text, loc=loc))
    return text


def render(spec: dict, layout: dict, style: dict) -> tuple[bytes, dict]:
    """Return (png_bytes, meta). meta['labels'] = [{owner, text, bbox[x0,y0,x1,y1], font_px}]."""
    tree, prims = build_primitives(spec, layout, style)
    rc = {"path.sketch": (0.6, 90.0, 3.0) if style.get("sketch") else None,
          "svg.hashsalt": "circuitsight"}
    owners = {}
    with plt.rc_context(rc):
        d = schemdraw.Drawing(show=False)
        d.config(unit=3, fontsize=style["fontsize"], font=style["font"], lw=style["lw"], margin=0.6)
        for p in prims:
            text = _draw_element(d, spec, p)
            if text is not None:
                owners[text] = p.get("name") or "V1"
        sfig = d.draw(show=False)
        fig = sfig.getfig()
        fig.set_dpi(DPI)
        canvas = FigureCanvasAgg(fig)
        canvas.draw()
        renderer = canvas.get_renderer()
        rgba = np.asarray(canvas.buffer_rgba()).copy()
        H = rgba.shape[0]
        labels = []
        for t in sfig.ax.texts:
            s = t.get_text()
            bb = t.get_window_extent(renderer)
            labels.append({"owner": owners.get(s, "?"), "text": s,
                           "bbox": [bb.x0, H - bb.y1, bb.x1, H - bb.y0],
                           "font_px": t.get_fontsize() * DPI / 72.0})
        plt.close(fig)

    img = Image.fromarray(rgba, "RGBA")
    bg = Image.new("RGB", img.size, "white")
    bg.paste(img, mask=img.split()[3])
    w = max(MIN_WIDTH, bg.width + 2 * PAD_PX)
    h = bg.height + 2 * PAD_PX
    ox, oy = (w - bg.width) // 2, PAD_PX
    out = Image.new("RGB", (w, h), "white")
    out.paste(bg, (ox, oy))
    for lab in labels:
        x0, y0, x1, y1 = lab["bbox"]
        lab["bbox"] = [round(x0 + ox, 1), round(y0 + oy, 1), round(x1 + ox, 1), round(y1 + oy, 1)]
    if style.get("scan"):
        out = scan_effect(out, seed=hash_seed(spec["circuit_id"]))
    buf = io.BytesIO()
    out.save(buf, format="PNG", optimize=False)
    meta = {"width": w, "height": h, "labels": labels, "tree": tree}
    return buf.getvalue(), meta


def hash_seed(s: str) -> int:
    import hashlib
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def scan_effect(img: Image.Image, seed: int) -> Image.Image:
    """Mild photocopy look: slight blur, grey paper tone and seeded grain (deterministic)."""
    img = img.filter(ImageFilter.GaussianBlur(radius=0.7))
    arr = np.asarray(img).astype(np.int16)
    rng = np.random.default_rng(seed)
    noise = rng.normal(0, 7, arr.shape[:2]).astype(np.int16)[..., None]
    arr = np.clip(arr * 0.94 + 8 + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")
