"""Evaluation design on fake model outputs: netlist-as-text control, pair accuracy, human baseline,
and the report running on the offline baselines alone."""
import json
import os

import pytest

from circuitsight import evaluate as E
from circuitsight import factory, human, report
from circuitsight import questions as Q
from circuitsight.validate import load_tasks


@pytest.fixture(scope="module")
def ds(tmp_path_factory):
    d = tmp_path_factory.mktemp("evald")
    factory.generate(32, 5, str(d / "tasks"), twin_rate=0.3, mp_rate=0.5, report_dir=str(d / "rep"), verbose=False)
    return d, load_tasks(str(d / "tasks"))


def _row(t, raw, model="fake"):
    from circuitsight.checker import grade
    g = grade(t, raw)
    return {"task_id": t["task_id"], "model": model, "model_id": model, "provider": "fake", "raw": raw,
            "error": None, "parsed": g["parsed"], "parse_ok": g["parse_ok"], "correct": g["correct"],
            "note": g["note"], "latency_s": 0, "cached": False}


def _right(t):
    a = t["answer"]
    return ", ".join(a) or "NONE" if isinstance(a, list) else str(a)


def _wrong(t):
    if t["answer_type"] == "enum":
        return next(c for c in t["choices"] if c != t["answer"])
    if t["answer_type"] == "labelset":
        return "NONE" if t["answer"] else t["valid_labels"][0]
    return str((t["answer"] or 0) * 3 + 7)


def test_netlist_text_names_every_part_and_label(ds):
    _d, tasks = ds
    for t in tasks:
        txt = E.netlist_text(t)
        assert txt.startswith("NETLIST (")
        for e in t["netlist"]:
            assert f"{e['name']}:" in txt
        spec = t["spec"]
        if spec.get("module"):
            from circuitsight import modules as M
            for name in list(M.named_nodes(spec)) + list(M.tp_nodes(spec)):
                assert name in txt
        assert E.netlist_prompt(t).endswith(t["question"])


def test_cache_key_separates_modes(ds):
    t = ds[1][0]
    keys = {E.cache_key("m", "v2", t, False, mode) for mode in ("image", "text-only", "netlist")}
    assert len(keys) == 3
    assert E.cache_key("m", "v2", t, False) == E.cache_key("m", "v2", t, False, "image")


def test_netlist_mode_sends_no_image_and_no_guess_note():
    from circuitsight import providers
    assert providers._user_text("NETLIST (x)\nQ?", None) == "NETLIST (x)\nQ?"
    assert providers.TEXT_ONLY_NOTE in providers._user_text("Q?", None)


def test_netlist_control_gap_is_paired(ds):
    _d, tasks = ds
    tmap = {t["task_id"]: t for t in tasks}
    sample = E.stratified_sample(tasks, 30)
    # image: perception wrong, everything else right; netlist: everything right
    img = [_row(t, _wrong(t) if t["category"] == "perception" else _right(t)) for t in sample]
    txt = [_row(t, _right(t), "fake__netlist") for t in sample]
    assert all(r["correct"] for r in txt)
    out = report.netlist_control({"fake": img, "fake__netlist": txt}, tmap)["fake"]
    assert out["paired_tasks"] == len(sample)
    p = out["by_category"]["perception"]
    assert p["image"] == 0 and p["netlist"] == 1 and p["gap_netlist_minus_image"] == 1
    assert out["by_category"]["reasoning"]["gap_netlist_minus_image"] == 0
    lo, hi = out["overall"]["gap_ci95"]
    assert lo <= out["overall"]["gap_netlist_minus_image"] <= hi


def test_pair_accuracy_and_twin_consistency(ds):
    _d, tasks = ds
    tmap = {t["task_id"]: t for t in tasks}
    perfect = report.model_metrics([_row(t, _right(t)) for t in tasks], tmap)
    assert perfect["minimal_pair"]["pairs"] > 0 and perfect["minimal_pair"]["both_correct"] == 1
    assert perfect["minimal_pair"]["answer_changed"] == 1  # a minimal pair always flips the answer
    assert perfect["layout_consistency"]["consistent"] == 1 and perfect["layout_consistency"]["all_correct"] == 1
    # a model that ignores the change answers both members the same: pair accuracy 0, never "changed"
    rows = []
    for t in tasks:
        if t["minimal_pair_group"]:
            first = sorted(x["task_id"] for x in tasks if x["minimal_pair_group"] == t["minimal_pair_group"])[0]
            rows.append(_row(t, _right(tmap[first])))
        else:
            rows.append(_row(t, _right(t)))
    blind = report.model_metrics(rows, tmap)["minimal_pair"]
    assert blind["both_correct"] == 0 and blind["answer_changed"] == 0


def test_missed_fault_and_false_alarm_rates(ds):
    _d, tasks = ds
    tmap = {t["task_id"]: t for t in tasks}
    d = [t for t in tasks if t["skill"] in Q.D_SKILLS]
    # always "no fault": misses every fault, never a false alarm
    rows = [_row(t, "NO" if t["skill"] in ("D4", "D5") else "NONE") for t in d]
    dr = report.design_review(rows, tmap)["all"]
    assert dr["missed_fault_rate"] == 1 and dr["false_alarm_rate"] == 0


def test_human_set_and_grading(ds, tmp_path):
    _d, tasks = ds
    tmap = {t["task_id"]: t for t in tasks}
    s = human.human_set(tasks, 20)
    assert len(s) == 20 and len({t["skill"] for t in s}) >= 10 and all(t["variant"] == "L0" for t in s)
    assert [t["task_id"] for t in s] == [t["task_id"] for t in human.human_set(tasks, 20)]
    assert human.human_rows(tmap, str(tmp_path)) == []
    os.makedirs(tmp_path / "human")
    ans = [{"task_id": t["task_id"], "raw": _right(t) if i % 2 == 0 else _wrong(t)} for i, t in enumerate(s)]
    (tmp_path / "human" / "anon1.json").write_text(json.dumps({"annotator": "anon1", "answers": ans}))
    rows = human.human_rows(tmap, str(tmp_path))
    assert len(rows) == 20 and sum(r["correct"] for r in rows) == 10


def test_report_runs_on_baselines_alone_and_marks_human_pending(ds, tmp_path):
    d, _tasks = ds
    res, docs = tmp_path / "res", tmp_path / "docs"
    E.run(str(d / "tasks"), str(res), "baseline-random,baseline-prior", log=lambda *_: None)
    summary = report.run(str(d / "tasks"), str(res), str(docs), log=lambda *_: None)
    assert set(summary["models"]) == {"baseline-random", "baseline-prior"}
    assert summary["human"]["status"] == "pending"
    assert summary["netlist_control"] == {}
    assert os.path.isfile(res / "per_task.csv") and os.path.isfile(docs / "FINDINGS_NUMBERS.md")
