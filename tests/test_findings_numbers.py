"""Every number quoted in docs/FINDINGS.md must exist in results/summary.json (no hand-typed numbers).

Percentages (`42.1%`), signed gaps (`+12.3 pts`) and sample sizes (`n=150`) are extracted from FINDINGS.md and
compared with every number in summary.json, formatted the same way the report formats them."""
import json
import os
import re

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINDINGS = os.path.join(ROOT, "docs", "FINDINGS.md")
SUMMARY = os.path.join(ROOT, "results", "summary.json")


def _numbers(obj, out):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.add(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _numbers(v, out)


def allowed_strings(summary):
    nums = set()
    _numbers(summary, nums)
    pcts, gaps, ints = set(), set(), set()
    for x in nums:
        if isinstance(x, float) or (isinstance(x, int) and x in (0, 1)):
            pcts.add(f"{x * 100:.1f}%")
            pcts.add(f"{x * 100:.0f}%")
            gaps.add(f"{x * 100:+.1f} pts")
        if isinstance(x, int):
            ints.add(str(x))
    return pcts, gaps, ints


def quoted(text):
    body = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    pcts = set(re.findall(r"(?<![\w.])(-?\d{1,3}(?:\.\d)?%)", body))  # keeps the sign of a negative CI bound
    gaps = set(re.findall(r"([+-]\d{1,3}\.\d pts)", body))
    ns = set(re.findall(r"\bn\s?=\s?(\d+)", body))
    return pcts, gaps, ns


# design constants quoted in prose, not measurements
CONSTANT_PCTS = {"2%", "1%", "20%", "30%", "25%", "50%", "95%", "100%", "40%", "60%", "10%", "7%", "80%"}


@pytest.mark.skipif(not (os.path.isfile(FINDINGS) and os.path.isfile(SUMMARY)), reason="no findings/summary yet")
def test_every_findings_number_is_in_summary():
    with open(SUMMARY, encoding="utf-8") as f:
        summary = json.load(f)
    with open(FINDINGS, encoding="utf-8") as f:
        text = f.read()
    ok_p, ok_g, ok_i = allowed_strings(summary)
    p, g, n = quoted(text)
    assert not (p - ok_p - CONSTANT_PCTS), f"percentages not in summary.json: {sorted(p - ok_p - CONSTANT_PCTS)}"
    assert not (g - ok_g), f"gaps not in summary.json: {sorted(g - ok_g)}"
    assert not (n - ok_i), f"sample sizes not in summary.json: {sorted(n - ok_i)}"


def test_checker_catches_a_made_up_number():
    summary = {"m": {"accuracy": 0.4213, "n": 150, "gap": 0.123, "lo": -0.155}}
    ok_p, ok_g, ok_i = allowed_strings(summary)
    p, g, n = quoted("Accuracy 42.1% (n=150), gap +12.3 pts; invented 57.3% and n=999.")
    assert p - ok_p == {"57.3%"} and not (g - ok_g) and n - ok_i == {"999"}
    # a negative bound must match with its sign: -15.5% is in the summary, 15.5% (made up) is not
    p, _, _ = quoted("CI [-15.5%, 42.1%] and a made-up 15.5%")
    assert p - ok_p == {"15.5%"}
