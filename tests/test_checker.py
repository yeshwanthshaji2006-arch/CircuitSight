import pytest

from circuitsight.checker import grade


def T(answer, answer_type, unit=None, tol=None, valid=None):
    return {"answer": answer, "answer_type": answer_type, "unit": unit, "tolerance": tol, "valid_labels": valid}


OHM = {"rel": 0.01, "abs": 0.0}
MA = {"rel": 0.02, "abs": 0.01}


@pytest.mark.parametrize("raw", ["4700", "4.7k", "4k7", "4.7 kΩ", "4,700", "4700 Ω", "Answer: 4700",
                                 "R_total = 2200 + 2500 = 4700", "**4700**"])
def test_ohms_formats_correct(raw):
    assert grade(T(4700.0, "float", "ohm", OHM), raw)["correct"], raw


@pytest.mark.parametrize("raw", ["4230", "5170", "470", "47k", "I cannot tell", ""])
def test_ohms_wrong(raw):
    assert not grade(T(4700.0, "float", "ohm", OHM), raw)["correct"], raw


@pytest.mark.parametrize("raw,ok", [("4.5", True), ("4.5 mA", True), ("0.0045 A", True), ("4.58", True),
                                    ("4.62", False), ("45", False), ("4500 uA", True)])
def test_milliamps(raw, ok):
    assert grade(T(4.5, "float", "mA", MA), raw)["correct"] == ok, raw


def test_near_zero_uses_abs_floor():
    assert grade(T(0.0, "float", "mA", MA), "0")["correct"]
    assert grade(T(0.0, "float", "mA", MA), "0.005")["correct"]
    assert not grade(T(0.0, "float", "mA", MA), "0.5")["correct"]


def test_int():
    assert grade(T(5, "int"), "5")["correct"]
    assert grade(T(5, "int"), "There are 5 resistors.")["correct"]
    assert not grade(T(5, "int"), "6")["correct"]
    assert not grade(T(5, "int"), "5.5")["parse_ok"]


@pytest.mark.parametrize("raw,ok", [("series", True), ("Series.", True), ("They are in series", True),
                                    ("parallel", False), ("neither", False)])
def test_enum(raw, ok):
    assert grade(T("series", "enum"), raw)["correct"] == ok


@pytest.mark.parametrize("raw,ok", [("D1, D3", True), ("D3,D1", True), ("d1 and d3", True), ("D1", False),
                                    ("D1, D2, D3", False), ("NONE", False), ("Answer: D1, D3", True)])
def test_labelset(raw, ok):
    assert grade(T(["D1", "D3"], "labelset", valid=["D1", "D2", "D3"]), raw)["correct"] == ok


def test_labelset_none():
    t = T([], "labelset", valid=["D1", "D2"])
    assert grade(t, "NONE")["correct"]
    assert grade(t, "none of them")["correct"]
    assert not grade(t, "D1")["correct"]


def test_unparseable_is_format_failure():
    g = grade(T(["D1"], "labelset", valid=["D1"]), "I am not sure.")
    assert not g["parse_ok"] and not g["correct"]


def test_labelset_nonexistent_label_is_wrong():
    # a one-LED circuit: naming a D2 that does not exist must not be forgiven (no-image "list every LED" guess)
    t = T(["D1"], "labelset", valid=["D1"])
    assert not grade(t, "D1, D2")["correct"]
    assert grade(t, "D1 (R1 limits the current)")["correct"]   # other part types are still ignored
