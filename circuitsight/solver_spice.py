"""Solver C: ngspice in batch mode (an industry-standard simulator, run as an external program).

Used as a third, fully external cross-check whenever the `ngspice` binary is installed (it is in
the Docker image). Task acceptance itself is gated on Solver A vs Solver B so that the generated
benchmark is byte-identical on machines with and without ngspice.

LED/diode model: a near-ideal SPICE diode (very small emission coefficient N, so it switches
on with only ~1-2 mV of extra drop) in series with a Vf DC source. This approximates the ideal
fixed-drop model; agreement is therefore checked with a looser tolerance (2 % / 2 uA).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile

from . import config as C

TOL_REL = 0.02
TOL_ABS = 2e-6


def ngspice_path() -> str | None:
    return os.environ.get("NGSPICE") or shutil.which("ngspice") or shutil.which("ngspice_con")


def available() -> bool:
    return ngspice_path() is not None


def to_deck(netlist, title="circuitsight") -> str:
    lines = [f"* {title}"]
    for e in netlist:
        n, a, b = e["name"], e["n1"], e["n2"]
        k = e["kind"]
        if k == "V":
            lines.append(f"V{n} {a} {b} DC {e['value']}")
        elif k == "R":
            lines.append(f"R{n} {a} {b} {e['value']}")
        elif k == "SW":
            if e["closed"]:
                lines.append(f"VSW{n} {a} {b} DC 0")
            else:
                lines.append(f"RSW{n} {a} {b} {C.R_LEAK}")
        elif k in ("LED", "DIODE"):
            mid = f"x{n}"
            lines.append(f"D{n} {a} {mid} DIDEAL")
            lines.append(f"VD{n} {mid} {b} DC {e['value']}")
        elif k == "NPN":
            # base: sense source + near-ideal diode + V_BE; collector: (V_CE(sat) + diode) path that is
            # switched on by the base current (current-controlled switch), plus beta * Ib limit is not
            # needed because generated transistors are either cut off or saturated with margin
            c_, e_, b_ = e["n1"], e["n2"], e["n3"]
            lines.append(f"VQB{n} {b_} qb1{n} DC 0")
            lines.append(f"DQB{n} qb1{n} qb2{n} DIDEAL")
            lines.append(f"VQBE{n} qb2{n} {e_} DC {C.NPN_VBE}")
            lines.append(f"WQ{n} {c_} qc1{n} VQB{n} WSAT")
            lines.append(f"DQC{n} qc1{n} qc2{n} DIDEAL")
            lines.append(f"VQCE{n} qc2{n} {e_} DC {C.NPN_VCE_SAT}")
            lines.append(f"RQOFF{n} {c_} {e_} {C.R_LEAK}")
        elif k == "OPAMP":
            o, g, p_, m_ = e["n1"], e["n2"], e["n3"], e["n4"]
            r = e["value"]
            lines.append(f"BU{n} {o} {g} V = max(min(1e6*(V({p_})-V({m_})), {r}), -{r})")
        elif k == "REG":
            i_, o, g = e["n1"], e["n2"], e["n3"]
            lines.append(f"BREG{n} rg1{n} {g} V = V({i_},{g}) >= {C.REG_MIN_IN} ? {C.REG_VOUT} : V({i_},{g})-{C.REG_DROPOUT}")
            lines.append(f"VRS{n} rg1{n} {o} DC 0")
            lines.append(f"FREG{n} {i_} {g} VRS{n} 1")
    if any(e["kind"] == "NPN" for e in netlist):
        lines.append(".model WSAT csw it=1e-7 ih=0 ron=1e-4 roff=1e12")
    lines.append(".model DIDEAL D(IS=1e-14 N=0.002)")
    lines.append(".options gmin=1e-15 reltol=1e-6 abstol=1e-15 vntol=1e-9 itl1=500")
    lines.append(".control")
    lines.append("op")
    lines.append("print all")
    lines.append(".endc")
    lines.append(".end")
    return "\n".join(lines) + "\n"


_LINE = re.compile(r"^\s*([A-Za-z0-9_#().\-]+)\s*=\s*([-+]?[0-9.]+(?:[eE][-+]?\d+)?)")


def solve(netlist, timeout=30) -> dict:
    exe = ngspice_path()
    if not exe:
        raise RuntimeError("ngspice not installed")
    with tempfile.TemporaryDirectory() as td:
        deck = os.path.join(td, "deck.cir")
        with open(deck, "w", encoding="ascii") as f:
            f.write(to_deck(netlist))
        out = subprocess.run([exe, "-b", deck], capture_output=True, text=True, timeout=timeout)
    vals = {}
    for line in (out.stdout + "\n" + out.stderr).splitlines():
        m = _LINE.match(line)
        if m:
            vals[m.group(1).lower()] = float(m.group(2))
    if not vals:
        raise RuntimeError("could not parse ngspice output:\n" + out.stdout[-2000:] + out.stderr[-2000:])

    def V(node):
        if node == 0:
            return 0.0
        for key in (f"v({node})", str(node)):
            if key in vals:
                return vals[key]
        raise KeyError(node)

    cur = {}
    supply = None
    for e in netlist:
        n, k = e["name"], e["kind"]
        if k == "R":
            cur[n] = (V(e["n1"]) - V(e["n2"])) / e["value"]
        elif k in ("LED", "DIODE"):
            cur[n] = vals.get(f"vd{n.lower()}#branch", vals.get(f"i(vd{n.lower()})"))
        elif k == "V":
            br = vals.get(f"v{n.lower()}#branch", vals.get(f"i(v{n.lower()})"))
            supply = -br if br is not None else None
    return {"solver": "C-ngspice", "current": cur, "supply_current": supply}
