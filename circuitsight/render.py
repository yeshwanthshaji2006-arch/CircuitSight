"""Netlist spec -> schematic PNG (schemdraw), plus pixel bounding boxes of every label.

Layout algorithm: every sub-network is a box with a width and an extent above / below its
wire axis. Series boxes are placed side by side, parallel boxes are stacked between two
vertical rails, a bridge is a diamond, a distractor stub hangs a resistor up from a junction.
Then the battery and the return wire close the loop. All coordinates are computed here and
handed to schemdraw with explicit .at()/.to(), so the drawing is fully deterministic.
"""
from __future__ import annotations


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

# Bumped whenever the switch symbol changes, so cached model answers for switch drawings are not reused
# for a different picture (see evaluate.render_key). v2: ClearSwitch (switch legibility audit).
SWITCH_SYMBOL_VERSION = 2

from schemdraw.elements.switches import gap as _GAP, sw_dot_r as _SW_R  # noqa: E402
from schemdraw.elements.twoterm import Element2Term  # noqa: E402
from schemdraw.segments import Segment, SegmentCircle  # noqa: E402


class ClearSwitch(Element2Term):
    """SPST switch whose two states cannot be confused (tools/switch_audit.py checks every style):
    closed = the blade lies flat on the wire axis, from the pivot contact onto the far contact;
    open = the blade is lifted about 40 degrees and ends well clear of the far contact.

    (schemdraw's Switch(nc=True) is the normally-closed *contact* symbol: a slightly tilted blade that
    only grazes the top of the far contact, which reads as open at benchmark resolution.)"""

    def __init__(self, closed: bool, **kwargs):
        super().__init__(**kwargs)
        r = _SW_R
        if closed:
            self.segments.append(Segment([(0, 0), _GAP, (r, 0), (1 - r, 0), _GAP, (1, 0)]))
        else:
            self.segments.append(Segment([(0, 0), _GAP, (r, 0), (0.72, 0.56), _GAP, (1, 0)]))
        self.segments.append(SegmentCircle((r, 0), r, fill="bg", zorder=3))
        self.segments.append(SegmentCircle((1 - r, 0), r, fill="bg", zorder=3))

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


def _split_rows(tree):
    """Split a top-level series string into two rows (second row starts at a real part)."""
    if tree["t"] != "S":
        return None
    kids = tree["c"]
    real = [i for i, c in enumerate(kids) if c["t"] != "X"]
    if len(real) < 2:
        return None
    k = real[(len(real) + 1) // 2]
    mk = lambda cs: cs[0] if len(cs) == 1 else {"t": "S", "c": cs}  # noqa: E731
    return mk(kids[:k]), mk(kids[k:])


def _netlabel_layout(g, spec, tree, style):
    """Net-label drawing: the battery stands alone with VCC / GND flags; the load starts at a VCC flag
    and ends at a GND symbol. Optionally the load is broken into two rows joined by a matching N1 pair.
    Only the drawing changes: the netlist (built from the spec) is identical."""
    x0 = 4.4
    rows = _split_rows(tree) if style.get("net_split") else None
    a = rows[0] if rows else tree
    Wa, Ua, Da = g.measure(a)
    g.place(a, x0, 0.0)
    g.add("netflag", (x0, 0.0), (x0, 0.0), text="VCC", dir="left")
    if rows:
        b = rows[1]
        Wb, Ub, Db = g.measure(b)
        yb = -(Da + Ub + 1.8)
        g.add("netflag", (x0 + Wa, 0.0), (x0 + Wa, 0.0), text="N1", dir="right")
        g.place(b, x0, yb)
        g.add("netflag", (x0, yb), (x0, yb), text="N1", dir="left")
        g.add("gnd", (x0 + Wb, yb), (x0 + Wb, yb), text="GND", dir="right")
    else:
        g.add("gnd", (x0 + Wa, 0.0), (x0 + Wa, 0.0), text="GND", dir="right")
    yv = -3.0
    g.add("battery", (0, yv), (0, 0), name=spec["battery"]["name"],
          text=f"{spec['battery']['volts']:g} V", label_side="left")
    g.add("netflag", (0, 0), (0, 0), text="VCC", dir="up")
    g.add("gnd", (0, yv), (0, yv), text="GND", dir="down")


def build_primitives(spec, layout, style):
    if spec.get("module"):
        from .modules import module_prims
        prims, _info = module_prims(spec, layout, style)
        return None, prims
    tree = apply_layout(spec["tree"], layout)
    g = Geo(spec["components"], layout.get("spacing", 1.0), style.get("elem_len", 3.0))
    if style.get("netlabels"):
        _netlabel_layout(g, spec, tree, style)
        return tree, _mirror(g.prims, layout)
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
    return tree, _mirror(g.prims, layout)


def _mirror(prims, layout):
    if layout.get("mirror"):
        flip = {"left": "right", "right": "left"}
        for p in prims:
            p["p1"] = (-p["p1"][0], p["p1"][1])
            p["p2"] = (-p["p2"][0], p["p2"][1])
            if p.get("label_side") in flip:
                p["label_side"] = flip[p["label_side"]]
            if p.get("dir") in flip:
                p["dir"] = flip[p["dir"]]
    return prims


# KiCad-like palette (default schematic theme): green wires, maroon symbols, teal text
KICAD = {"wire": "#009600", "body": "#840000", "text": "#006464"}


def _label_text(spec, p, style=None):
    kicad = bool(style and style.get("kicad"))
    if p["kind"] == "battery":
        return f"BT1\n{spec['battery']['volts']:g}V" if kicad else p["text"]
    c = spec["components"][p["name"]]
    if c["kind"] == "NPN":
        return f"{p['name']}\nNPN" if kicad else p["name"]
    if c["kind"] == "OPAMP":
        return p["name"]
    if c["kind"] == "REG":
        return f"{p['name']}\n7805"
    if c["kind"] == "R":
        return f"{p['name']}\n{c['label']}"
    if kicad:
        # reference designator on the first line, value on the second (EDA convention)
        if c["kind"] == "SW":
            return f"SW{p['name'][1:]}"
        return f"{p['name']}\n{'LED' if c['kind'] == 'LED' else '1N4148'}"
    return p["name"]


_DIRS = {"left": (-1, 0), "right": (1, 0), "up": (0, 1), "down": (0, -1)}


def _draw_net(d, p, kicad):
    """Net label flag or ground symbol with its name. Returns the text drawn."""
    wire = KICAD["wire"] if kicad else "black"
    txt = KICAD["text"] if kicad else "black"
    dx, dy = _DIRS[p["dir"]]
    x, y = p["p1"]
    q = (x + 0.6 * dx, y + 0.6 * dy)
    d.add(elm.Line().at(p["p1"]).to(q).color(wire))
    if p["kind"] == "gnd":  # the ground symbol hangs down from the end of the stub
        d.add(elm.Ground().at(q).color(wire).label(p["text"], loc="bottom", color=txt))
        return p["text"]
    if p["dir"] in ("up", "down"):  # power-rail symbol (bar) with the net name, as EDA tools draw VCC
        d.add(elm.Vdd().at(q).color(wire).label(p["text"], color=txt))
        return p["text"]
    tag = elm.Tag(width=1.5, height=0.62).at(q).color(wire)
    tag = getattr(tag, p["dir"])()
    d.add(tag.label(p["text"], loc="center", color=txt))
    return p["text"]


def _draw_element(d, spec, p, style=None):
    kicad = bool(style and style.get("kicad"))
    k = p["kind"]
    (x1, y1), (x2, y2) = p["p1"], p["p2"]
    wire = KICAD["wire"] if kicad else "black"
    if k in ("netflag", "gnd"):
        return _draw_net(d, p, kicad)
    if k in ("npn", "opamp", "ic", "tp", "tag", "rail"):
        return _draw_active(d, spec, p, style, kicad)
    if k == "wire":
        d.add(elm.Line().at(p["p1"]).to(p["p2"]).color(wire))
        return None
    if k == "dot":
        d.add(elm.Dot().at(p["p1"]).color(wire))
        return None
    if k == "odot":
        d.add(elm.Dot(open=True).at(p["p1"]).color(wire))
        return None
    if k == "ground":
        d.add(elm.Ground().at(p["p1"]).color(wire))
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
        e = ClearSwitch(closed=bool(spec["components"][p["name"]]["closed"]))
    elif k == "battery":
        e = elm.Battery()
        if flip:
            e = e.reverse()
    else:
        raise ValueError(k)
    text = _label_text(spec, p, style)
    if kicad:
        e = e.color(KICAD["body"])
        d.add(e.at(a).to(b).label(text, loc=loc, color=KICAD["text"]))
    else:
        d.add(e.at(a).to(b).label(text, loc=loc))
    return text


def _owner(p):
    """Who a drawn text belongs to (used by the label-visibility gate)."""
    k = p["kind"]
    if k in ("netflag", "gnd"):
        return "net:" + p["text"]
    if k == "tag":
        return "node:" + p["text"]
    if k == "tp":
        return "tp:" + p["text"]
    if k == "rail":
        return "rail:" + p["text"]
    if k == "ic" and p.get("ic") == "mcu":
        return "block:ESP32"
    return p.get("name") or "V1"


def _draw_active(d, spec, p, style, kicad):
    """Three-terminal parts and annotation symbols of block-built circuits."""
    k = p["kind"]
    body = KICAD["body"] if kicad else "black"
    wire = KICAD["wire"] if kicad else "black"
    txt = KICAD["text"] if kicad else "black"
    mir = bool(p.get("mirrored"))
    x, y = p["p1"]
    sgn = -1 if mir else 1
    if k == "npn":
        e = (elm.BjtNpn().left().flip() if mir else elm.BjtNpn().right()).anchor("base").at(p["p1"]).color(body)
        d.add(e)
        text = _label_text(spec, p, style)
        d.add(elm.Label().at((x + sgn * 1.75, y)).label(text, color=txt, halign="center"))
        return text
    if k == "opamp":
        e = (elm.Opamp().left().flip() if mir else elm.Opamp().right()).anchor("out").at(p["p1"]).color(body)
        d.add(e)
        text = _label_text(spec, p, style)
        d.add(elm.Label().at((x - sgn * 0.75, y)).label(text, color=txt, halign="center"))
        return text
    if k == "ic":
        side_in, side_out = ("R", "L") if mir else ("L", "R")
        if p["ic"] == "reg":
            pins = [elm.IcPin(name="IN", side=side_in, lblsize=11), elm.IcPin(name="OUT", side=side_out, lblsize=11),
                    elm.IcPin(name="GND", side="B", lblsize=11)]
            text = _label_text(spec, p, style)
            e = elm.Ic(pins=pins, size=(2.5, 2.2)).right().anchor("IN").at(p["p1"]).color(body)
            d.add(e)
            d.add(elm.Label().at((x + sgn * 1.75, y + 1.75)).label(text, color=txt, halign="center"))
            return text
        pins = [elm.IcPin(name="GPIO", side=side_in, lblsize=11)]
        e = elm.Ic(pins=pins, size=(3.6, 2.4)).right().anchor("GPIO").at(p["p1"]).color(body)
        d.add(e)
        text = "ESP32\n3.3 V max"
        d.add(elm.Label().at((x + sgn * 2.55, y - 0.35)).label(text, color=txt, halign="center"))
        return text
    if k == "tp":
        d.add(elm.Dot(open=True, radius=0.16).at(p["p1"]).color(wire))
        dx, dy = {"up": (0, 0.55), "down": (0, -0.55), "left": (-0.85, 0), "right": (0.85, 0)}[p.get("dir", "right")]
        d.add(elm.Label().at((x + dx, y + dy)).label(p["text"], color=txt, halign="center"))
        return p["text"]
    if k == "tag":
        q = (x + 0.0, y)
        tag = elm.Tag(width=1.6, height=0.62).at(q).color(wire)
        tag = getattr(tag, p["dir"])()
        d.add(tag.label(p["text"], loc="center", color=txt))
        return p["text"]
    if k == "rail":
        dy = 0.5 if p["dir"] == "up" else -0.5
        d.add(elm.Line().at(p["p1"]).to((x, y + dy)).color(wire))
        sym = elm.Vdd() if p["dir"] == "up" else elm.Vss()
        d.add(sym.at((x, y + dy)).color(wire).label(p["text"], color=txt))
        return p["text"]
    raise ValueError(k)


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
            text = _draw_element(d, spec, p, style)
            if text is not None:
                owners[text] = _owner(p)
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
    meta = {"width": w, "height": h, "labels": labels, "tree": tree}
    return encode_png(out), meta


def encode_png(img: Image.Image) -> bytes:
    """Byte-reproducible PNG writer (stdlib zlib, fixed Sub filter, level 9).

    Pillow's own PNG writer is not byte-identical across platforms: the Windows wheel bundles
    zlib-ng, the Linux wheel classic zlib, so the same pixels compress to different bytes and
    every image hash would differ between Windows and Docker. Python's `zlib` module is classic
    zlib on both, and deflate output is deterministic for a given zlib version and settings."""
    import struct
    import zlib

    a = np.asarray(img.convert("RGB"), dtype=np.uint8)
    h, w, _ = a.shape
    rows = a.reshape(h, w * 3)
    sub = rows.copy()
    sub[:, 3:] = rows[:, 3:] - rows[:, :-3]  # PNG filter type 1 (Sub), uint8 wrap-around
    raw = np.concatenate([np.ones((h, 1), np.uint8), sub], axis=1).tobytes()

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # 8-bit RGB, no interlace
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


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
