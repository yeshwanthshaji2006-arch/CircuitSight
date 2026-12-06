"""CircuitSight command line.

    python -m circuitsight generate  --n 150 --seed 42      # build tasks/
    python -m circuitsight validate                         # schema, determinism, consistency, solver study
    python -m circuitsight mutate                           # mutation tests -> validation/mutation_report.md
    python -m circuitsight evaluate  --models all           # query models (cached) -> results/raw/
    python -m circuitsight models    [--write]              # verify model ids + image input, pick Gemini Flash
    python -m circuitsight report                           # metrics, CIs, figures, FINDINGS numbers
    python -m circuitsight samples                          # write 20 sample images to validation/samples/
    python -m circuitsight solver-study --n 500             # Solver A vs B (vs ngspice) agreement study
    python -m circuitsight site                             # static web app -> site/index.html
    python -m circuitsight human-set                        # seeded 40-task human-baseline set
    python -m circuitsight viewer                           # tools/viewer.html: quick offline task browser
"""
import os
import sys

os.environ.setdefault("MPLBACKEND", "Agg")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = sys.argv[1], sys.argv[2:]
    if cmd == "generate":
        from .factory import main as m
    elif cmd == "validate":
        from .validate import main as m
    elif cmd == "mutate":
        from .mutate import main as m
    elif cmd == "evaluate":
        from .evaluate import main as m
    elif cmd == "models":
        from .models_probe import main as m
    elif cmd == "report":
        from .report import main as m
    elif cmd == "samples":
        from .validate import samples_main as m
    elif cmd == "solver-study":
        from .validate_solvers import main as m
    elif cmd == "site":
        from .site import main as m
    elif cmd == "human-set":
        from .human import main as m
    elif cmd == "viewer":
        from .viewer import main as m
    else:
        print(f"unknown command {cmd!r}\n{__doc__}")
        return 2
    return m(rest) or 0


if __name__ == "__main__":
    sys.exit(main())
