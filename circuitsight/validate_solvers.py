"""Solver agreement study: generate N random circuits, solve with A and B (and C = ngspice if
installed), and write validation/solver_agreement.md + a JSON log of every disagreement."""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from collections import Counter

from . import design as D
from . import factory
from . import modules as M
from . import netlist as NL
from . import solver_spice
from .solve import solve_checked


def run(n: int, seed: int, out_dir: str = "validation") -> dict:
    os.makedirs(out_dir, exist_ok=True)
    tiers = list(NL.FAMILIES_BY_TIER)
    stats = Counter()
    by_family = Counter()
    agree_family = Counter()
    disagreements = []
    spice_stats = Counter()
    t0 = time.time()
    use_spice = solver_spice.available()
    for i in range(n):
        rng = random.Random(f"agree-{seed}-{i}")
        if i % 3 == 2:
            # block-built circuit with active parts (NPN / op-amp / 7805 / ESP32 GPIO), tiers L2-L5
            tier = ("L2", "L3", "L4", "L5")[(i // 3) % 4]
            spec = None
            for _ in range(40):
                spec = M.generate_module_spec(rng, tier, f"a{i:04d}")
                if spec:
                    break
            if spec is None:
                continue
            net = NL.to_netlist(spec)
            ok_guard, why = factory.circuit_ok(spec, factory.analyse(spec, net))
            if not ok_guard and why != "solver_disagree":
                # ambiguous operating point (transistor near the active region, op-amp near a rail, ...):
                # the generator never uses such a circuit, so it is not part of the agreement claim
                stats["module_rejected_by_guard"] += 1
                continue
            stats["module_circuits"] += 1
        else:
            tier = tiers[i % len(tiers)]
            spec = NL.generate_spec(rng, tier, f"a{i:04d}")
            net = NL.to_netlist(spec)
        if D.source_shorted_graph(net):
            # closed switches short the battery: no finite DC solution exists, so A/B are not comparable.
            # The short itself is proven three ways instead (graph, tree, 1 mOhm solve).
            stats["shorted"] += 1
            ok = D.source_shorted_tree(spec) and D.short_check_current(net) > D.SHORT_CURRENT_A
            stats["shorted_confirmed"] += ok
            if not ok:
                disagreements.append({"id": spec["circuit_id"], "family": spec["family"],
                                      "diffs": ["short check failed"], "netlist": net})
            continue
        res = solve_checked(net, use_spice=use_spice)
        by_family[spec["family"]] += 1
        stats["total"] += 1
        if res["ok"]:
            stats["agree"] += 1
            agree_family[spec["family"]] += 1
        else:
            stats["disagree"] += 1
            disagreements.append({"id": spec["circuit_id"], "family": spec["family"], "diffs": res["diffs"],
                                  "netlist": net})
        if res.get("spice") is not None:
            spice_stats["checked"] += 1
            spice_stats["agree" if res["spice"]["ok"] else "disagree"] += 1
            if not res["spice"]["ok"]:
                disagreements.append({"id": spec["circuit_id"], "family": spec["family"],
                                      "spice_diffs": res["spice"]["diffs"], "netlist": net})
    secs = time.time() - t0
    rate = stats["agree"] / max(1, stats["total"])
    summary = {"n": n, "seed": seed, "solvable": stats["total"], "agree": stats["agree"], "disagree": stats["disagree"],
               "shorted": stats["shorted"], "shorted_confirmed": stats["shorted_confirmed"],
               "agreement_rate": rate, "seconds": round(secs, 1),
               "module_circuits": stats["module_circuits"], "module_rejected_by_guard": stats["module_rejected_by_guard"],
               "ngspice": dict(spice_stats) if use_spice else "not installed",
               "by_family": {f: {"n": by_family[f], "agree": agree_family[f]} for f in sorted(by_family)}}
    with open(os.path.join(out_dir, "solver_disagreements.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(disagreements, f, indent=1)
    with open(os.path.join(out_dir, "solver_agreement.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1)
    lines = [
        "# Solver agreement study",
        "",
        f"Random circuits: **{n}** (seed {seed}): passive tree circuits L1-L4 (all families) and, every third "
        f"circuit, block-built circuits L2-L5 with an NPN transistor, op-amp, 7805 regulator or ESP32 GPIO divider "
        f"({stats['module_circuits']} used; {stats['module_rejected_by_guard']} skipped because the generator's "
        f"ambiguity guard would reject them too).",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Solver A (numpy MNA) vs Solver B (sympy exact nodal), solvable circuits | "
        f"**{stats['agree']}/{stats['total']} agree ({rate:.1%})** |",
        f"| Shorted-source circuits (closed switches across the battery: no finite solution) | {stats['shorted']}; "
        f"short confirmed by graph + tree + 1 mOhm solve: {stats['shorted_confirmed']}/{stats['shorted']} |",
        f"| Disagreements (logged in `solver_disagreements.json`) | {stats['disagree']} |",
    ]
    if use_spice:
        lines.append(f"| Solver C (ngspice) vs A, conducting parts, 2 % tol | "
                     f"{spice_stats['agree']}/{spice_stats['checked']} agree |")
    else:
        lines.append("| Solver C (ngspice) | not installed on this machine; runs inside Docker |")
    lines += ["", f"Run time: {secs:.1f} s", "", "## By family", "", "| Family | Circuits | A=B |", "|---|---|---|"]
    for f in sorted(by_family):
        lines.append(f"| {f} | {by_family[f]} | {agree_family[f]} |")
    lines += ["", "Agreement tolerance: relative 1e-6 / absolute 1e-9 A on every resistor and diode current, "
              "the supply current, every node voltage, identical diode ON/OFF states and identical transistor / "
              "op-amp / regulator states."]
    with open(os.path.join(out_dir, "solver_agreement.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="validation")
    a = ap.parse_args(argv)
    s = run(a.n, a.seed, a.out)
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
