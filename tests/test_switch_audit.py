"""The switch symbol must stay unmistakable: closed = one unbroken stroke, open = a clear gap (tools/switch_audit.py)."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("switch_audit", os.path.join(ROOT, "tools", "switch_audit.py"))
SA = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SA)


@pytest.mark.parametrize("kind", ["clean", "kicad", "sketch", "scan"])
@pytest.mark.parametrize("vertical", [False, True])
def test_closed_touches_open_has_gap(kind, vertical):
    lw = SA.LW_RANGE[kind][0]
    closed, gap_c = SA.measure(SA.draw_switch(kind, True, vertical, lw), vertical)
    opened, gap_o = SA.measure(SA.draw_switch(kind, False, vertical, lw), vertical)
    assert closed and gap_c == 0
    assert not opened and gap_o >= 8


def test_cache_key_changes_with_switch_symbol(monkeypatch):
    from circuitsight import evaluate as E
    from circuitsight import render as R
    t = {"question": "q", "spec": {"components": {"S1": {"kind": "SW", "closed": True}}}, "layout": {}, "style": {}}
    t2 = {"question": "q", "spec": {"components": {"R1": {"kind": "R", "value": 1000}}}, "layout": {}, "style": {}}
    k1, k1b = E.cache_key("m", "v", t, False), E.cache_key("m", "v", t2, False)
    monkeypatch.setattr(R, "SWITCH_SYMBOL_VERSION", R.SWITCH_SYMBOL_VERSION + 1)
    assert E.cache_key("m", "v", t, False) != k1      # a new switch drawing is a new picture
    assert E.cache_key("m", "v", t2, False) == k1b    # drawings without a switch keep their cached answers
