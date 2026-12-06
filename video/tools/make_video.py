"""Build video/CircuitSight_Demo.mp4 end to end (narration timing -> real screen capture -> edit -> encode).

Run from the repo root after `python -m circuitsight site` and with the site served on :8000:
    python video/tools/make_video.py <work_dir>
<work_dir> holds the TTS output (tts/chunks.json + mp3s), the timed generate capture (gen_capture.json)
and the intermediate frames. Nothing here invents output: terminal scenes replay real captured logs.
"""
import json, math, os, subprocess, sys, textwrap, time
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.abspath(".")
WORK = os.path.abspath(sys.argv[1])
VID = os.path.join(ROOT, "video")
FF = __import__("imageio_ffmpeg").get_ffmpeg_exe()
W, H, FPS = 1920, 1080, 30
SR = 48000
BLUE, ORANGE = (22, 102, 197), (226, 118, 27)
FONTS = "C:/Windows/Fonts/"
F_REG, F_SEMI, F_BOLD, F_MONO = FONTS + "segoeui.ttf", FONTS + "seguisb.ttf", FONTS + "segoeuib.ttf", FONTS + "CascadiaMono.ttf"
BASE = "http://localhost:8000/index.html"
LOG = {"zoom_targets": [], "notes": []}
_fc = {}


def font(path, size):
    k = (path, size)
    if k not in _fc:
        _fc[k] = ImageFont.truetype(path, size)
    return _fc[k]


def ease(x):
    x = min(1.0, max(0.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


# ------------------------------------------------------------------ audio + timeline
def decode(path):
    raw = subprocess.run([FF, "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def build_timeline():
    scenes = json.load(open(os.path.join(WORK, "tts", "chunks.json")))
    t = 0.6
    GAP, SGAP = 0.42, 0.55
    for si, sc in enumerate(scenes):
        sc["start"] = t
        for c in sc["chunks"]:
            c["pcm"] = decode(c["file"])
            c["dur"] = len(c["pcm"]) / SR
            c["t0"] = t
            c["t1"] = t + c["dur"]
            t = c["t1"] + GAP
        t += SGAP
        if sc["scene"] == "close":
            t = max(t, sc["start"] + 6.6)
        sc["end"] = t
    return scenes, t


def build_audio(scenes, total):
    n = int(math.ceil(total * SR))
    voice = np.zeros(n, np.float32)
    for sc in scenes:
        for c in sc["chunks"]:
            i = int(round(c["t0"] * SR))
            voice[i:i + len(c["pcm"])] += c["pcm"][: n - i]
    # soft ambient pad generated here (no samples from anywhere): A2/E3/A3 sines, slow swell, very low level
    tt = np.arange(n) / SR
    pad = np.zeros(n, np.float32)
    for f, a in ((110.0, 1.0), (164.81, 0.6), (220.0, 0.45), (329.63, 0.18)):
        pad += a * np.sin(2 * np.pi * f * tt + a) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.05 * tt + f))
    pad /= np.max(np.abs(pad)) + 1e-9
    pad *= 10 ** (-40 / 20)                              # ~ -40 dBFS before normalisation
    fade = np.clip(np.minimum(tt / 2.0, (total - tt) / 2.5), 0, 1)
    mix = voice + pad * fade
    wav = os.path.join(WORK, "mix.wav")
    p = subprocess.run([FF, "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", wav],
                       input=mix.astype(np.float32).tobytes(), check=True)
    # two-pass loudnorm to -14 LUFS
    r = subprocess.run([FF, "-hide_banner", "-i", wav, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    js = r.stderr[r.stderr.rindex("{"): r.stderr.rindex("}") + 1]
    m = json.loads(js)
    out = os.path.join(WORK, "mix_norm.wav")
    af = ("loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={input_i}:measured_TP={input_tp}:measured_LRA={input_lra}:"
          "measured_thresh={input_thresh}:offset={target_offset}:linear=true").format(**m)
    subprocess.run([FF, "-y", "-v", "error", "-i", wav, "-af", af, "-ar", str(SR), "-ac", "2", out], check=True)
    LOG["loudnorm_pass1"] = m
    pad_db = 20 * math.log10(10 ** (-40 / 20) / (np.sqrt(np.mean(voice[np.abs(voice) > 0.01] ** 2)) + 1e-9))
    LOG["pad_level_db_relative_to_voice_rms"] = round(pad_db, 1)
    return out


# ------------------------------------------------------------------ subtitles
def cues_for(scenes):
    cues = []
    for sc in scenes:
        for c in sc["chunks"]:
            words = c["words"]
            text = c["text"]
            # piecewise-linear map: fraction of TTS characters spoken -> time
            tts_chars = [len(w["w"]) + 1 for w in words]
            cum = np.cumsum([0] + tts_chars) / max(1, sum(tts_chars))
            times = [words[0]["t0"]] + [w["t1"] for w in words]

            def at(frac):
                return c["t0"] + float(np.interp(frac, cum, times))
            parts = textwrap.wrap(text, 84) if len(text) > 84 else [text]
            if len(parts) > 1:                            # split long sentences at a comma or colon if possible
                parts, cur = [], ""
                for tok in text.replace(", ", ",| ").replace(": ", ":| ").split("|"):
                    if cur and len(cur) + len(tok) > 84:
                        parts.append(cur.strip()); cur = tok
                    else:
                        cur += tok
                parts.append(cur.strip())
                fixed = []
                for p in parts:
                    fixed += textwrap.wrap(p, 84)
                parts = fixed
            pos = 0
            for p in parts:
                a, b = pos / len(text), min(1.0, (pos + len(p)) / len(text))
                cues.append({"t0": at(a), "t1": at(b) + 0.15, "text": p})
                pos += len(p) + 1
    for i in range(len(cues) - 1):
        cues[i]["t1"] = min(cues[i]["t1"], cues[i + 1]["t0"] - 0.02)
    return cues


def srt_time(t):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def write_srt(cues, path):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for i, c in enumerate(cues, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (i, srt_time(c["t0"]), srt_time(c["t1"]), c["text"]))


# ------------------------------------------------------------------ overlays
def rounded(draw, box, r, **kw):
    draw.rounded_rectangle(box, r, **kw)


_sub_cache = {}


def subtitle_img(text):
    if text in _sub_cache:
        return _sub_cache[text]
    f = font(F_SEMI, 34)
    lines = textwrap.wrap(text, 62)
    im = Image.new("RGBA", (W, 140), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, 140), (0, 0, 0, 0))
    txt = Image.new("RGBA", (W, 140), (0, 0, 0, 0))
    d, ds, dt = ImageDraw.Draw(im), ImageDraw.Draw(sh), ImageDraw.Draw(txt)
    y = 140 - 46 * len(lines) - 14
    bw = max(d.textlength(ln, font=f) for ln in lines)
    rounded(d, ((W - bw) / 2 - 22, y - 6, (W + bw) / 2 + 22, y + 46 * len(lines) + 8), 12, fill=(10, 14, 22, 175))
    for ln in lines:
        w = d.textlength(ln, font=f)
        x = (W - w) / 2
        ds.text((x + 2, y + 2), ln, font=f, fill=(0, 0, 0, 230))
        dt.text((x, y), ln, font=f, fill=(255, 255, 255, 255))
        y += 46
    sh = sh.filter(ImageFilter.GaussianBlur(3))
    out = Image.alpha_composite(im, sh)
    out = Image.alpha_composite(out, txt)
    _sub_cache[text] = out
    return out


_lt_cache = {}


def lower_third(text):
    if text in _lt_cache:
        return _lt_cache[text]
    f = font(F_SEMI, 36)
    tw = int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(text, font=f))
    im = Image.new("RGBA", (tw + 80, 76), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rounded(d, (0, 0, tw + 79, 75), 12, fill=(14, 20, 32, 190))
    d.rectangle((0, 12, 7, 63), fill=BLUE + (255,))
    d.text((34, 13), text, font=f, fill=(255, 255, 255, 255))
    _lt_cache[text] = im
    return im


def badge(text):
    f = font(F_SEMI, 26)
    tw = int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(text, font=f))
    im = Image.new("RGBA", (tw + 40, 52), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    rounded(d, (0, 0, tw + 39, 51), 26, fill=ORANGE + (235,))
    d.text((20, 8), text, font=f, fill=(255, 255, 255, 255))
    return im


def draw_callout(img, rect, alpha, color=ORANGE):
    if alpha <= 0.01:
        return
    x, y, w, h = rect
    pad = 10
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    rounded(d, (x - pad, y - pad, x + w + pad, y + h + pad), 14, outline=color + (int(255 * alpha),), width=5)
    img.alpha_composite(ov)


def draw_cursor(img, pos, pressed=0.0):
    if pos is None:
        return
    x, y = pos
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    r = 13 + 5 * pressed
    d.ellipse((x - r - 4, y - r - 4, x + r + 4, y + r + 4), fill=(22, 102, 197, 60))
    d.ellipse((x - r, y - r, x + r, y + r), fill=(22, 102, 197, 150), outline=(255, 255, 255, 230), width=3)
    img.alpha_composite(ov)


# ------------------------------------------------------------------ cards
def card_frame(kind, data, t, dur):
    a = ease(t / 0.45)
    sc = 0.94 + 0.06 * ease(t / 0.6)
    im = Image.new("RGB", (W, H), (255, 255, 255))
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    if kind == "intro":
        d.rectangle((0, 0, W, 14), fill=BLUE + (255,))
        f1, f2, f3 = font(F_BOLD, 150), font(F_SEMI, 52), font(F_REG, 36)
        for txt, f, y, col in (("CircuitSight", f1, 330, BLUE), ("Can a vision model read a circuit schematic?", f2, 540, (28, 33, 40)),
                               ("Team Vertex Vision  ·  Innodata AI Hackathon 2026  ·  Track 2: Visual Task Factory", f3, 650, (90, 98, 110))):
            w = d.textlength(txt, font=f)
            d.text(((W - w) / 2, y), txt, font=f, fill=col + (255,))
    elif kind == "outro":
        d.rectangle((0, 0, W, 14), fill=BLUE + (255,))
        f1, f2, f3, f4 = font(F_BOLD, 120), font(F_SEMI, 44), font(F_SEMI, 40), font(F_REG, 34)
        rows = (("CircuitSight", f1, 230, BLUE), ("Before you trust an AI with your circuit, check if it can read it.", f2, 410, (28, 33, 40)),
                ("Code", f4, 540, (90, 98, 110)), ("github.com/yeshwanthshaji2006-arch/CircuitSight", f3, 585, (28, 33, 40)),
                ("Live web app", f4, 680, (90, 98, 110)), ("claude.ai/artifact/3Ke2g8qEsJ4rWktjeiBxqg", f3, 725, (28, 33, 40)),
                ("Team Vertex Vision  ·  Innodata AI Hackathon 2026  ·  Track 2", f4, 880, (90, 98, 110)))
        for txt, f, y, col in rows:
            w = d.textlength(txt, font=f)
            d.text(((W - w) / 2, y), txt, font=f, fill=col + (255,))
    else:  # stat
        big, line, src = data
        f1, f2, f3 = font(F_BOLD, 230), font(F_SEMI, 50), font(F_REG, 30)
        w = d.textlength(big, font=f1)
        d.text(((W - w) / 2, 250), big, font=f1, fill=BLUE + (255,))
        for i, ln in enumerate(textwrap.wrap(line, 60)):
            w = d.textlength(ln, font=f2)
            d.text(((W - w) / 2, 590 + 66 * i), ln, font=f2, fill=(28, 33, 40, 255))
        w = d.textlength(src, font=f3)
        d.text(((W - w) / 2, 800), src, font=f3, fill=(110, 118, 130, 255))
    if sc < 0.999:
        lay = lay.resize((int(W * sc), int(H * sc)), Image.BICUBIC)
        full = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        full.paste(lay, ((W - lay.width) // 2, (H - lay.height) // 2))
        lay = full
    if a < 1:
        lay.putalpha(lay.getchannel("A").point(lambda v: int(v * a)))
    im = im.convert("RGBA")
    im.alpha_composite(lay)
    return im


# ------------------------------------------------------------------ terminal (replays real captured output)
class Term:
    S2 = 2  # render at 2x so zooms stay sharp

    def __init__(self, cmd, rows, real_total, mode_badge, zooms):
        self.cmd, self.rows, self.real_total, self.mode_badge, self.zooms = cmd, rows, real_total, mode_badge, zooms
        self.f = font(F_MONO, 30 * self.S2)
        self.lh = 44 * self.S2
        self.top = 120 * self.S2
        self.maxl = int((H * self.S2 - self.top - 150 * self.S2) / self.lh)

    def frame(self, t, dur):
        k = self.S2
        im = Image.new("RGB", (W * k, H * k), (13, 17, 23))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, W * k, 64 * k), fill=(30, 36, 46))
        for i, c in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            d.ellipse(((28 + 34 * i) * k, 22 * k, (48 + 34 * i) * k, 42 * k), fill=c)
        d.text((150 * k, 16 * k), "terminal  -  circuitsight", font=font(F_SEMI, 26 * k), fill=(170, 180, 195))
        vis = [r for r in self.rows if r[0] <= t]
        lines = [("$ " + self.cmd, (126, 231, 135))] + [(r[1], (225, 230, 236)) for r in vis]
        start = max(0, len(lines) - self.maxl)
        self.layout = {}
        for i, (ln, col) in enumerate(lines[start:]):
            y = self.top + i * self.lh
            hl = ("ALL CHECKS PASSED" in ln or "ngspice" in ln or "passed in" in ln or "ALL MUTATIONS" in ln
                  or ln.startswith("site:") or "IDENTICAL" in ln)
            d.text((60 * k, y), ln[:104], font=self.f, fill=(255, 214, 102) if hl and col[0] == 225 else col)
            self.layout[start + i] = y
        # elapsed clock in real time terms + badge
        img = im.reduce(k) if not self._zoom(t) else self._zoomed(im, t)
        return img.convert("RGBA")

    def _zoom(self, t):
        for z in self.zooms:
            if z["t"] <= t <= z["t"] + 1.2 + z["hold"]:
                return True
        return False

    def _zoomed(self, im, t):
        k = self.S2
        for z in self.zooms:
            if z["t"] <= t <= z["t"] + 1.2 + z["hold"]:
                e = ease((t - z["t"]) / 0.6) if t < z["t"] + 0.6 + z["hold"] else 1 - ease((t - z["t"] - 0.6 - z["hold"]) / 0.6)
                ys = [y for i, y in self.layout.items()]
                # focus on the requested line text
                fy = None
                for i, y in self.layout.items():
                    pass
                fy = z.get("fy", 0.5) * H
                fx = z.get("fx", 0.5) * W
                s = 1 + (z["s"] - 1) * e
                cx = 960 + (fx - 960) * e
                cy = 540 + (fy - 540) * e
                cx = min(max(cx, 960 / s), W - 960 / s)
                cy = min(max(cy, 540 / s), H - 540 / s)
                bw, bh = W / s, H / s
                box = (int((cx - bw / 2) * k), int((cy - bh / 2) * k), int((cx + bw / 2) * k), int((cy + bh / 2) * k))
                return im.crop(box).resize((W, H), Image.LANCZOS)
        return im.reduce(k)

    def line_y(self, needle, t_at):
        """viewport y (fraction) of the last visible line containing needle at time t_at"""
        vis = [r for r in self.rows if r[0] <= t_at]
        lines = ["$ " + self.cmd] + [r[1] for r in vis]
        start = max(0, len(lines) - self.maxl)
        idx = max(i for i, ln in enumerate(lines) if needle in ln)
        y = (self.top + (idx - start) * self.lh) / self.S2 + 22
        return y / H


# ------------------------------------------------------------------ web capture (real site, Playwright, frame by frame)
def capture_web(page, shot, frames_dir, n_frames, t_offset):
    """Drive the page deterministically: per output frame set scroll/zoom state, then screenshot.
    Returns per-frame metadata (callouts and cursor in final viewport coordinates)."""
    meta = []
    try:
        page.keyboard.press("Escape")
        page.evaluate("document.querySelectorAll('.lightbox.on').forEach(e => e.classList.remove('on')); document.body.style.transform='none'")
    except Exception:
        pass
    page.goto(BASE + shot["url"])
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception:
        pass
    page.evaluate("document.documentElement.style.scrollBehavior='auto'; window.scrollTo(0,0)")
    for js in shot.get("setup", []):
        page.evaluate(js)
    page.wait_for_timeout(500)
    st = {"scroll": 0.0, "scroll_from": 0.0, "scroll_to": 0.0, "scroll_t": (0, 0), "zoom": None, "callouts": [],
          "cursor": (1500.0, 700.0), "cur_from": (1500.0, 700.0), "cur_to": (1500.0, 700.0), "cur_t": (0, 0.01), "press": -9}
    events = sorted(shot.get("events", []), key=lambda e: e["t"])
    done = set()
    last_key, last_file = None, None

    def bbox(sel):
        loc = page.locator(sel).first
        try:
            b = loc.bounding_box(timeout=1500)
        except Exception:
            b = None
        return b

    def target_rect(ev):
        if "frac" in ev:
            b = bbox(ev["sel"])
            if not b:
                return None, None
            fx, fy, fw, fh = ev["frac"]
            return (b["x"] + fx * b["width"] - fw * b["width"] / 2, b["y"] + fy * b["height"] - fh * b["height"] / 2,
                    fw * b["width"], fh * b["height"]), "fixed" if ev.get("fixed") else "doc"
        b = bbox(ev["sel"])
        if not b:
            return None, None
        return (b["x"], b["y"], b["width"], b["height"]), "fixed" if ev.get("fixed") else "doc"

    def to_ref(rect, mode):  # convert viewport rect at resolve time into doc (or fixed) coordinates
        if mode == "doc":
            return (rect[0], rect[1] + st["scroll"], rect[2], rect[3])
        return rect

    def view_xform(t):
        z = st["zoom"]
        if not z:
            return 1.0, 0.0, 0.0, None
        tt = t - z["t"]
        if tt < 0:
            return 1.0, 0.0, 0.0, None
        if tt < 0.6:
            e = ease(tt / 0.6)
        elif tt < 0.6 + z["hold"]:
            e = 1.0
        elif tt < 1.2 + z["hold"]:
            e = 1 - ease((tt - 0.6 - z["hold"]) / 0.6)
        else:
            return 1.0, 0.0, 0.0, None
        S = z["s"]
        s = 1 + (S - 1) * e
        F = z["F"]
        fx = 960 + (F[0] - 960) * e
        fy = 540 + (F[1] - 540) * e
        if z["mode"] == "doc":
            sc = st["scroll"]
            Tx = 960 - s * fx
            Ty = 540 + sc - s * (fy + sc)
        else:
            Tx, Ty = 960 - s * fx, 540 - s * fy
        return s, Tx, Ty, z["mode"]

    def map_pt(x, y, mode, s, Tx, Ty, zmode):
        # x, y in ref coords (doc or fixed) -> final viewport
        if mode == "doc":
            if zmode == "doc":
                return Tx + s * x, Ty + s * y - st["scroll"]
            return x, y - st["scroll"]
        if zmode == "fixed":
            return Tx + s * x, Ty + s * y
        return x, y

    for fi in range(n_frames):
        t = fi / FPS
        for ei, ev in enumerate(events):
            if ei in done:
                continue
            lead = 0.7 if ev["type"] in ("click", "zoom", "callout") else 0
            prior = [e2["t"] for e2 in events if e2["type"] in ("click", "goto", "key", "select") and e2["t"] < ev["t"]]
            if prior:
                lead = max(0.0, min(lead, ev["t"] - max(prior) - 0.05))
            if t + 1e-6 < ev["t"] - lead:
                continue
            if ev["type"] in ("click", "zoom", "callout") and ("rect" not in ev):
                r, mode = target_rect(ev)
                if r is None:
                    LOG["notes"].append("missing element %s in %s" % (ev.get("sel"), shot["url"]))
                    print("WARN missing", ev.get("sel"), shot["name"], round(t, 2), flush=True)
                    done.add(ei); continue
                ev["rect"], ev["mode"] = to_ref(r, mode), mode
                cx, cy = map_pt(ev["rect"][0] + ev["rect"][2] / 2, ev["rect"][1] + ev["rect"][3] / 2, mode, *view_xform(t))
                st["cur_from"], st["cur_to"], st["cur_t"] = st["cursor"], (cx, cy), (t, t + 0.6)
                st["cur_ref"] = None
            if t + 1e-6 < ev["t"]:
                continue
            done.add(ei)
            if ev["type"] == "scroll":
                b = bbox(ev["sel"])
                if b:
                    tgt = max(0.0, st["scroll"] + b["y"] - ev.get("off", 110))
                    mx = page.evaluate("document.documentElement.scrollHeight - innerHeight")
                    st["scroll_from"], st["scroll_to"], st["scroll_t"] = st["scroll"], min(tgt, mx), (t, t + ev.get("dur", 1.2))
            elif ev["type"] == "zoom":
                x, y, w, h = ev["rect"]
                vx, vy = (x + w / 2, y + h / 2 - st["scroll"]) if ev["mode"] == "doc" else (x + w / 2, y + h / 2)
                S = ev["s"]
                F = (min(max(vx, 960 / S), W - 960 / S), min(max(vy, 540 / S), H - 540 / S))
                st["zoom"] = {"t": t, "hold": ev["hold"], "s": S, "F": F, "mode": ev["mode"]}
                LOG["zoom_targets"].append({"shot": shot["name"], "sel": ev.get("sel"), "frac": ev.get("frac"),
                                            "rect_ref": [round(v, 1) for v in ev["rect"]], "mode": ev["mode"], "scale": S,
                                            "at": round(t + t_offset, 2)})
            elif ev["type"] == "callout":
                st["callouts"].append({"rect": ev["rect"], "mode": ev["mode"], "t0": t, "t1": t + ev["dur"]})
            elif ev["type"] == "click":
                try:
                    page.locator(ev["sel"]).first.click(timeout=5000)
                except Exception as ex:
                    print("WARN click failed", ev["sel"], shot["name"], flush=True)
                st["press"] = t
                page.wait_for_timeout(450)
                if ev.get("reset_scroll"):
                    st["scroll"] = st["scroll_from"] = st["scroll_to"] = 0.0
            elif ev["type"] == "select":
                page.locator(ev["sel"]).first.select_option(ev["value"])
                page.wait_for_timeout(400)
            elif ev["type"] == "key":
                page.keyboard.press(ev["key"])
                page.wait_for_timeout(250)
            elif ev["type"] == "goto":
                page.goto(BASE + ev["url"])
                page.wait_for_load_state("networkidle")
                page.evaluate("document.documentElement.style.scrollBehavior='auto'; window.scrollTo(0,0)")
                page.wait_for_timeout(350)
                st["scroll"] = st["scroll_from"] = st["scroll_to"] = 0.0
                st["callouts"] = []
            elif ev["type"] == "js":
                page.evaluate(ev["js"])
                page.wait_for_timeout(250)
        # animate scroll and cursor
        a, b = st["scroll_t"]
        if b > a:
            st["scroll"] = st["scroll_from"] + (st["scroll_to"] - st["scroll_from"]) * ease((t - a) / (b - a))
        ca, cb = st["cur_t"]
        e = ease((t - ca) / max(1e-3, cb - ca))
        st["cursor"] = (st["cur_from"][0] + (st["cur_to"][0] - st["cur_from"][0]) * e,
                        st["cur_from"][1] + (st["cur_to"][1] - st["cur_from"][1]) * e)
        s, Tx, Ty, zmode = view_xform(t)
        tf = "none" if zmode is None else "translate(%.2fpx,%.2fpx) scale(%.4f)" % (Tx, Ty, s)
        page.evaluate("""([y, tf, zm]) => {
            window.scrollTo(0, y);
            const b = document.body, lb = document.querySelector('.lightbox.on');
            b.style.transformOrigin = '0 0'; b.style.transform = (zm === 'doc') ? tf : 'none';
            if (lb) { lb.style.transformOrigin = '0 0'; lb.style.transform = (zm === 'fixed') ? tf : 'none'; }
        }""", [round(st["scroll"], 1), tf, zmode])
        key = (round(st["scroll"], 1), tf, len(done), fi // 10)
        if key != last_key:
            fn = os.path.join(frames_dir, "%s_%05d.jpg" % (shot["name"], fi))
            page.screenshot(path=fn, type="jpeg", quality=92)
            last_key, last_file = key, fn
        cos = []
        for c in st["callouts"]:
            if c["t0"] <= t <= c["t1"]:
                al = min(1, (t - c["t0"]) / 0.3, (c["t1"] - t) / 0.3)
                x, y, w, h = c["rect"]
                x0, y0 = map_pt(x, y, c["mode"], s, Tx, Ty, zmode)
                x1, y1 = map_pt(x + w, y + h, c["mode"], s, Tx, Ty, zmode)
                cos.append([x0, y0, x1 - x0, y1 - y0, al])
        press = max(0.0, 1 - abs(t - st["press"]) / 0.25)
        meta.append({"file": last_file, "callouts": cos, "cursor": list(st["cursor"]), "press": press})
    return meta


# ------------------------------------------------------------------ scene plan
def plan(scenes):
    P = {}
    by = {sc["scene"]: sc for sc in scenes}

    def rel(name):
        sc = by[name]
        return [c["t0"] - sc["start"] for c in sc["chunks"]], [c["t1"] - sc["start"] for c in sc["chunks"]], sc["end"] - sc["start"]

    gen = json.load(open(os.path.join(WORK, "gen_capture.json")))
    gen_rows = [r for r in gen["rows"] if r[1] is not None]
    gen_total = gen["rows"][-1][0]
    run_log = open("validation/docker_run.log", encoding="utf-8").read().splitlines()
    demo_log = open("validation/docker_demo.log", encoding="utf-8").read().splitlines()

    c, d, E = rel("intro")
    P["intro"] = [{"kind": "card", "card": "intro", "t0": 0, "t1": E}]

    c, d, E = rel("problem")
    P["problem"] = [{"kind": "web", "name": "home", "url": "#/", "t0": 0, "t1": E, "events": [
        {"type": "callout", "t": c[0] + 0.2, "sel": "h1", "dur": 4.2},
        {"type": "zoom", "t": c[0] + 0.6, "sel": "h1", "s": 1.7, "hold": 3.0},
        {"type": "scroll", "t": c[1] + 0.2, "sel": "h2 >> nth=1", "off": 100, "dur": 1.4},
        {"type": "callout", "t": c[2] - 0.2, "sel": ".tiles .tile >> nth=0", "dur": 4.6},
        {"type": "zoom", "t": c[2] + 0.3, "sel": ".tiles .tile >> nth=0", "s": 1.8, "hold": 3.6},
        {"type": "callout", "t": c[3] + 0.2, "sel": ".tiles .tile >> nth=1", "dur": 3.6},
        {"type": "scroll", "t": c[4] - 0.3, "sel": ".stats", "off": 220, "dur": 1.2},
        {"type": "callout", "t": c[4] + 0.6, "sel": ".stats", "dur": 3.4},
    ]}]

    c, d, E = rel("generate")
    tl0 = c[3] - 0.15
    tdur = E - tl0
    lapse = gen_total / max(1.0, tdur - 3.4)
    rows = [[r[0] / lapse, r[1]] for r in gen_rows]
    P["generate"] = [
        {"kind": "web", "name": "gen", "url": "#/generate", "t0": 0, "t1": tl0, "events": [
            {"type": "callout", "t": c[0] + 0.3, "sel": "pre", "dur": 3.0},
            {"type": "scroll", "t": c[1] - 0.2, "sel": "table", "off": 90, "dur": 1.3},
            {"type": "zoom", "t": c[1] + 1.4, "sel": "table tbody tr >> nth=-1", "s": 1.6, "hold": 3.6},
            {"type": "callout", "t": c[2] + 0.2, "sel": "table tr >> nth=0", "dur": 3.4},
            {"type": "zoom", "t": c[2] + 0.5, "sel": "table tbody tr >> nth=1", "s": 1.6, "hold": 3.2},
        ]},
        {"kind": "term", "name": "genterm", "t0": tl0, "t1": E,
         "term": Term("python -m circuitsight generate --n 160 --seed 42", rows, gen_total,
                      "time-lapse x%d  ·  real run %d min %02d s" % (round(lapse), gen_total // 60, gen_total % 60),
                      []), "zoom_needle": ("solver_agreement_rate", 1.7)},
    ]

    c, d, E = rel("proof")
    vrows = [l for l in run_log[1:] if l.strip() and not l.startswith(".")]
    vrows = [l for l in vrows if "passed in" not in l]
    rv = [[0.25 + 0.42 * i, l] for i, l in enumerate(vrows)]
    P["proof"] = [
        {"kind": "web", "name": "task50", "url": "#/task/c0050-L0-D4", "t0": 0, "t1": c[3] - 0.1, "events": [
            {"type": "callout", "t": c[0] + 0.3, "sel": ".card:has-text('Verified answer')", "dur": 4.4},
            {"type": "zoom", "t": c[0] + 0.7, "sel": ".card:has-text('Verified answer')", "s": 1.9, "hold": 3.2},
            {"type": "callout", "t": c[1] + 0.6, "sel": ".schem", "dur": 3.0},
            {"type": "zoom", "t": c[2] - 0.3, "sel": ".card:has-text('Verified answer')", "s": 1.6, "hold": max(0.5, c[3] - c[2] - 1.6)},
        ]},
        {"kind": "term", "name": "valterm", "t0": c[3] - 0.1, "t1": c[4] - 0.1,
         "term": Term("python -m circuitsight validate --solver-study 500   # in Docker, --network none", rv, 753.2,
                      "replay of validation/docker_run.log  ·  real run 753 s", []), "zoom_needle": ("ngspice", 1.7)},
        {"kind": "card", "card": "stat", "t0": c[4] - 0.1, "t1": c[6] - 0.1,
         "data": ("100%", "of injected bugs caught: wrong answers, edited images, buggy solvers and rules",
                  "mutation tests  ·  validation/mutation_report.md")},
        {"kind": "card", "card": "stat", "t0": c[6] - 0.1, "t1": E,
         "data": ("636 / 636", "tasks with an answer re-derived and verified", "validation/validation_report.md")},
    ]

    c, d, E = rel("explore")
    P["explore"] = [{"kind": "web", "name": "explore", "url": "#/explore", "t0": 0, "t1": E, "events": [
        {"type": "callout", "t": c[0] + 0.1, "sel": ".filters", "dur": 2.2},
        {"type": "click", "t": c[1] - 0.2, "sel": "select[data-k=cat]"},
        {"type": "select", "t": c[1] + 0.3, "sel": "select[data-k=cat]", "value": "design"},
        {"type": "callout", "t": c[1] + 0.6, "sel": "select[data-k=sort]", "dur": 2.4},
        {"type": "callout", "t": c[2] - 0.4, "sel": ".tiles .tile >> nth=0", "dur": 1.2},
        {"type": "goto", "t": c[2] + 0.9, "url": "#/task/c0054-L0-D5"},
        {"type": "callout", "t": c[2] + 1.3, "sel": ".card:has-text('Question')", "dur": 1.6},
        {"type": "click", "t": c[3] - 0.9, "sel": ".schem img"},
        {"type": "zoom", "t": c[3] + 0.4, "sel": ".lb-scroll img", "frac": (0.955, 0.52, 0.09, 0.2), "fixed": True, "s": 2.1,
         "hold": max(0.8, d[3] - c[3] - 1.4)},
        {"type": "callout", "t": c[3] + 0.9, "sel": ".lb-scroll img", "frac": (0.955, 0.52, 0.09, 0.2), "fixed": True,
         "dur": max(1.0, d[3] - c[3] - 1.0)},
        {"type": "key", "t": c[4] - 0.1, "key": "Escape"},
        {"type": "callout", "t": c[4] + 0.2, "sel": ".card:has-text('Question')", "dur": 3.0},
        {"type": "click", "t": c[4] + 1.4, "sel": "details summary"},
        {"type": "zoom", "t": c[4] + 2.0, "sel": ".card:has-text('Question')", "s": 1.6, "hold": max(0.5, E - c[4] - 3.6)},
    ]}]

    c, d, E = rel("findings")
    P["findings"] = [
        {"kind": "card", "card": "stat", "t0": 0, "t1": 3.0,
         "data": ("18.8%", "of reversed LEDs spotted, worse than a blind guess (42.9%)", "Gemini Flash-Lite  ·  R4, n = 16  ·  docs/FINDINGS.md")},
        {"kind": "web", "name": "led", "url": "#/task/c0040-L0-R4", "t0": 3.0, "t1": c[2] - 0.1, "events": [
            {"type": "click", "t": 0.4, "sel": ".schem img"},
            {"type": "zoom", "t": 1.1, "sel": ".lb-scroll img", "frac": (0.37, 0.33, 0.2, 0.36), "fixed": True, "s": 2.0,
             "hold": max(0.8, c[2] - 3.0 - 3.0)},
            {"type": "callout", "t": 1.8, "sel": ".lb-scroll img", "frac": (0.394, 0.28, 0.07, 0.16), "fixed": True,
             "dur": max(1.0, c[2] - 3.0 - 3.2)},
        ]},
        {"kind": "card", "card": "stat", "t0": c[2] - 0.1, "t1": c[2] + 2.9,
         "data": ("91% → 60%", "accuracy, small circuits (L1) to full boards (L5)", "Gemini Flash-Lite  ·  n = 70 and n = 30  ·  docs/FINDINGS.md")},
        {"kind": "web", "name": "tierfig", "url": "#/results", "t0": c[2] + 2.9, "t1": c[3] - 0.1, "events": [
            {"type": "scroll", "t": 0.0, "sel": "img[src*='accuracy_by_tier']", "off": 140, "dur": 0.9},
            {"type": "callout", "t": 0.6, "sel": "img[src*='accuracy_by_tier']", "dur": 3.0},
        ]},
        {"kind": "web", "name": "cross", "url": "#/task/c0038-L0-P4", "t0": c[3] - 0.1, "t1": c[5] - 0.1, "events": [
            {"type": "click", "t": 0.3, "sel": ".schem img"},
            {"type": "zoom", "t": 0.9, "sel": ".lb-scroll img", "frac": (0.257, 0.2, 0.12, 0.3), "fixed": True, "s": 2.2,
             "hold": max(0.8, d[3] - c[3] - 1.9)},
            {"type": "callout", "t": 1.5, "sel": ".lb-scroll img", "frac": (0.257, 0.196, 0.03, 0.09), "fixed": True,
             "dur": max(1.0, d[3] - c[3] - 1.8)},
            {"type": "key", "t": c[4] - c[3] - 0.1, "key": "Escape"},
            {"type": "callout", "t": c[4] - c[3] + 0.2, "sel": ".card:has-text('Model answers')", "dur": d[4] - c[4] + 0.2},
            {"type": "zoom", "t": c[4] - c[3] + 0.3, "sel": ".card:has-text('Model answers')", "s": 1.6, "hold": max(0.5, d[4] - c[4] - 1.0)},
        ]},
        {"kind": "web", "name": "miss", "url": "#/results", "t0": c[5] - 0.1, "t1": c[6] - 0.1, "events": [
            {"type": "callout", "t": 0.3, "sel": ".hcard >> nth=1", "dur": d[5] - c[5]},
            {"type": "zoom", "t": 0.5, "sel": ".hcard >> nth=1", "s": 1.7, "hold": max(0.5, d[5] - c[5] - 1.4)},
        ]},
        {"kind": "card", "card": "stat", "t0": c[6] - 0.1, "t1": c[6] + 3.0,
         "data": ("−0.9 pts", "accuracy change after every switch was redrawn", "Gemini Flash-Lite  ·  paired, n = 111  ·  CI −7.2 to +5.4")},
        {"kind": "web", "name": "audit", "url": "#/method", "t0": c[6] + 3.0, "t1": E, "events": [
            {"type": "scroll", "t": 0.0, "sel": "img[src*='before_old_symbol']", "off": 200, "dur": 1.0},
            {"type": "callout", "t": 0.8, "sel": "img[src*='before_old_symbol']", "dur": 2.4},
            {"type": "callout", "t": 2.0, "sel": "img[src*='symbols_clean']", "dur": max(1.0, E - c[6] - 5.4)},
        ]},
    ]

    c, d, E = rel("repro")
    step = (c[2] - 0.1 - 3.4) / len(demo_log)
    drows = [[0.15 + step * i, l] for i, l in enumerate(demo_log)]
    trows = [[0.2 + 0.3 * i, l] for i, l in enumerate([l for l in run_log[1:] if l.strip()][-6:])]
    P["repro"] = [
        {"kind": "term", "name": "demoterm", "t0": 0, "t1": c[2] - 0.1,
         "term": Term("docker run --rm --network none circuitsight make demo", drows, None,
                      "replay of validation/docker_demo.log  ·  fast-forward", []), "zoom_needle": ("site:", 1.7)},
        {"kind": "term", "name": "testterm", "t0": c[2] - 0.1, "t1": c[3] - 0.1,
         "term": Term("docker run --rm --network none circuitsight ... validate + pytest", trows, None,
                      "replay of validation/docker_run.log", []), "zoom_needle": ("passed in", 1.8)},
        {"kind": "web", "name": "github", "abs": "https://github.com/yeshwanthshaji2006-arch/CircuitSight", "url": "",
         "t0": c[3] - 0.1, "t1": E, "events": [
             {"type": "scroll", "t": 0.3, "sel": "article h1, article h2", "off": 120, "dur": 1.6},
             {"type": "callout", "t": 2.0, "sel": "article h2", "dur": 2.0},
         ]},
    ]
    c, d, E = rel("close")
    P["close"] = [{"kind": "card", "card": "outro", "t0": 0, "t1": E}]
    return P


# ------------------------------------------------------------------ main
def main():
    os.makedirs(VID, exist_ok=True)
    frames_dir = os.path.join(WORK, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    scenes, total = build_timeline()
    LOG["total_s"] = round(total, 2)
    audio = build_audio(scenes, total)
    cues = cues_for(scenes)
    write_srt(cues, os.path.join(VID, "CircuitSight_Demo.srt"))
    P = plan(scenes)

    # script.md with timings
    with open(os.path.join(VID, "script.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# CircuitSight demo - narration and scene timings\n\nVoice: edge-tts `%s`, rate -5%%. Times are mm:ss.s in the final video.\n\n"
                % scenes[0]["chunks"][0]["voice"])
        for sc in scenes:
            f.write("## %s (%s - %s) - lower third: \"%s\"\n\n" % (sc["scene"], mmss(sc["start"]), mmss(sc["end"]), sc["headline"]))
            for ch in sc["chunks"]:
                f.write("- `%s` %s\n" % (mmss(ch["t0"]), ch["text"]))
            f.write("\n")

    # capture all web shots
    from playwright.sync_api import sync_playwright
    metas = {}
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        ctx = br.new_context(viewport={"width": W, "height": H}, device_scale_factor=1)
        page = ctx.new_page()
        for sc in scenes:
            for shot in P[sc["scene"]]:
                if shot["kind"] != "web":
                    continue
                n = int(round((shot["t1"] - shot["t0"]) * FPS))
                t_start = time.time()
                if shot.get("abs"):
                    global BASE
                    keep = BASE
                    BASE = shot["abs"]
                    metas[shot["name"]] = capture_web(page, shot, frames_dir, n, sc["start"] + shot["t0"])
                    BASE = keep
                else:
                    metas[shot["name"]] = capture_web(page, shot, frames_dir, n, sc["start"] + shot["t0"])
                print("captured", shot["name"], n, "frames in %.0f s" % (time.time() - t_start), flush=True)
        br.close()

    # composite + encode
    nfr = int(math.ceil(total * FPS))
    enc = subprocess.Popen([FF, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H), "-r", str(FPS),
                            "-i", "-", "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "slow", "-crf", "18",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-shortest",
                            os.path.join(VID, "CircuitSight_Demo.mp4")], stdin=subprocess.PIPE)
    shots = []
    for sc in scenes:
        for sh in P[sc["scene"]]:
            shots.append((sc, sh, sc["start"] + sh["t0"], sc["start"] + sh["t1"]))
    shots[-1] = (shots[-1][0], shots[-1][1], shots[-1][2], total + 1)
    shots[0] = (shots[0][0], shots[0][1], 0.0, shots[0][3])
    img_cache = {}

    def load(fn):
        if fn not in img_cache:
            if len(img_cache) > 6:
                img_cache.clear()
            img_cache[fn] = Image.open(fn).convert("RGBA")
        return img_cache[fn]

    def render_shot(sc, sh, gs, t):
        lt = t - gs
        if sh["kind"] == "card":
            return card_frame(sh["card"], sh.get("data"), lt, sh["t1"] - sh["t0"])
        if sh["kind"] == "term":
            tm = sh["term"]
            if not tm.zooms:
                dur = sh["t1"] - sh["t0"]
                zt = max(0.4, dur - 2.9)
                needle, s = sh.get("zoom_needle") or (sh.get("zoom_last") or ("", 1.8))
                last_t = max([r[0] for r in tm.rows if r[0] <= zt] or [0])
                fy = tm.line_y(needle, zt) if any(needle in r[1] for r in tm.rows if r[0] <= zt) else 0.5
                tm.zooms.append({"t": zt, "hold": max(0.4, dur - zt - 1.3), "s": s, "fx": 0.0, "fy": fy})
                LOG["zoom_targets"].append({"shot": sh["name"], "needle": needle, "fy": round(fy, 3), "scale": s,
                                            "at": round(gs + zt, 2)})
            im = tm.frame(lt, sh["t1"] - sh["t0"])
            b = badge(tm.mode_badge)
            im.alpha_composite(b, (W - b.width - 40, 84))
            return im
        m = metas[sh["name"]]
        k = min(len(m) - 1, max(0, int(round(lt * FPS))))
        fm = m[k]
        im = load(fm["file"]).copy()
        for x, y, w, h, al in fm["callouts"]:
            draw_callout(im, (x, y, w, h), al)
        draw_cursor(im, fm["cursor"], fm["press"])
        return im

    t_enc = time.time()
    for fi in range(nfr):
        t = fi / FPS
        cur = [s for s in shots if s[2] <= t < s[3]] or [shots[-1]]
        sc, sh, gs, ge = cur[0]
        im = render_shot(sc, sh, gs, t)
        # 250 ms cross-fade from the previous shot
        idx = shots.index(cur[0])
        if idx > 0 and t - gs < 0.25:
            psc, psh, pgs, pge = shots[idx - 1]
            prev = render_shot(psc, psh, pgs, min(t, pge - 1.0 / FPS))
            im = Image.blend(prev, im, (t - gs) / 0.25)
        # lower third (not on the title and outro cards)
        if sc["scene"] not in ("intro", "close"):
            lt_t = t - sc["start"]
            if 0.35 <= lt_t <= 5.6:
                al = min(1.0, (lt_t - 0.35) / 0.3, (5.6 - lt_t) / 0.3)
                l3 = lower_third(sc["headline"])
                if al < 1:
                    l3 = l3.copy(); l3.putalpha(l3.getchannel("A").point(lambda v: int(v * al)))
                im.alpha_composite(l3, (56, 846))
        for cu in cues:
            if cu["t0"] <= t <= cu["t1"]:
                im.alpha_composite(subtitle_img(cu["text"]), (0, H - 150))
                break
        enc.stdin.write(im.convert("RGB").tobytes())
        if fi % 300 == 0:
            print("frame", fi, "/", nfr, "%.0f s" % (time.time() - t_enc), flush=True)
    enc.stdin.close()
    enc.wait()
    LOG["cues"] = len(cues)
    LOG["scenes"] = [{"scene": s["scene"], "start": round(s["start"], 2), "end": round(s["end"], 2)} for s in scenes]
    json.dump(LOG, open(os.path.join(VID, "render_log.json"), "w"), indent=1)
    print("done", total)


def mmss(t):
    return "%d:%04.1f" % (int(t // 60), t % 60)


if __name__ == "__main__":
    main()
