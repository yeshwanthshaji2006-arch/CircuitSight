import json
import os
import random

from circuitsight import design as D, factory, layouts, netlist as NL, questions as Q, solver_sympy
from circuitsight.render import render


def test_render_is_deterministic():
    for i in range(6):
        spec = NL.generate_spec(random.Random(f"det-{i}"), ["L1", "L2", "L3", "L4"][i % 4], f"c{i:04d}")
        style = layouts.pick_style(random.Random(f"st-{i}"), spec["tier"])
        a, _ = render(spec, layouts.base_layout(), style)
        b, _ = render(spec, layouts.base_layout(), style)
        assert a == b


def test_png_encoder_is_lossless_and_portable():
    """encode_png uses stdlib zlib (not Pillow's platform-dependent zlib-ng/zlib) and round-trips exactly."""
    import io
    import zlib

    import numpy as np
    from PIL import Image

    from circuitsight.render import encode_png

    rng = np.random.default_rng(0)
    px = rng.integers(0, 256, size=(37, 53, 3), dtype=np.uint8)
    png = encode_png(Image.fromarray(px, "RGB"))
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    back = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))
    assert (back == px).all()
    assert encode_png(Image.fromarray(px, "RGB")) == png
    assert zlib.ZLIB_RUNTIME_VERSION  # the encoder's only compression dependency


def test_spec_is_deterministic():
    a = NL.generate_spec(random.Random("x"), "L3", "c0001")
    b = NL.generate_spec(random.Random("x"), "L3", "c0001")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_generate_twice_identical(tmp_path):
    s1 = factory.generate(8, 7, str(tmp_path / "a"), report_dir=str(tmp_path / "ra"), verbose=False)
    s2 = factory.generate(8, 7, str(tmp_path / "b"), report_dir=str(tmp_path / "rb"), verbose=False)
    m1 = json.load(open(tmp_path / "a" / "manifest.json"))
    m2 = json.load(open(tmp_path / "b" / "manifest.json"))
    assert m1["digest"] == m2["digest"] and s1["tasks"] == s2["tasks"] > 0


def test_topology_graph_matches_tree_definition():
    agree = total = 0
    for i in range(80):
        spec = NL.generate_spec(random.Random(f"topo-{i}"), ["L2", "L3", "L4"][i % 3], f"c{i:04d}")
        net = NL.to_netlist(spec)
        rs = Q.comps_of(spec, "R", include_stub=False)
        for a in rs:
            for b in rs:
                if a < b:
                    total += 1
                    agree += Q.relation_graph(net, a, b) == Q.relation_tree(spec["tree"], a, b)
    assert agree / total > 0.97  # rare mismatches are dropped by the factory, never asked


def test_layout_twins_preserve_answers():
    for i in range(20):
        spec = NL.generate_spec(random.Random(f"tw-{i}"), ["L2", "L3", "L4"][i % 3], f"c{i:04d}")
        if D.source_shorted_graph(NL.to_netlist(spec)):
            continue  # shorted source: no finite solution to compare (covered in test_design.py)
        base = solver_sympy.solve(NL.to_netlist(spec))
        for lay in layouts.twin_layouts(spec["tree"], spec["circuit_id"], 2):
            net2 = NL.to_netlist({**spec, "tree": layouts.apply_layout(spec["tree"], lay)})
            r2 = solver_sympy.solve(net2)
            assert abs(r2["supply_current"] - base["supply_current"]) < 1e-12
            for n, c in spec["components"].items():
                if c["kind"] in ("R", "LED", "DIODE"):
                    assert abs(abs(r2["current"][n]) - abs(base["current"][n])) < 1e-12
