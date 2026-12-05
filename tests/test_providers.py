"""Provider clients tested against a fake HTTP layer (no network, no keys)."""
import json

import pytest

from circuitsight import evaluate, factory, providers


class FakeResp:
    def __init__(self, status, data):
        self.status_code = status
        self._data = data
        self.text = json.dumps(data)

    def json(self):
        return self._data


REPLIES = {
    "api.openai.com": {"output": [{"type": "message", "content": [{"type": "output_text", "text": "42"}]}]},
    "api.anthropic.com": {"content": [{"type": "text", "text": "42"}]},
    "generativelanguage.googleapis.com": {"candidates": [{"content": {"parts": [{"text": "42"}]}}]},
    "openrouter.ai": {"choices": [{"message": {"content": "42"}}]},
}


@pytest.fixture
def fake_post(monkeypatch):
    calls = []

    def post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "body": json})
        host = url.split("/")[2]
        return FakeResp(200, REPLIES[host])

    monkeypatch.setattr(providers.requests, "post", post)
    return calls


@pytest.mark.parametrize("prov", ["openai", "anthropic", "gemini", "openrouter"])
def test_provider_sends_image_and_parses(fake_post, prov):
    out = providers.call(prov, "some-model", "KEY", "How many resistors?", b"\x89PNG fake")
    assert out["raw"] == "42" and out["error"] is None
    body = json.dumps(fake_post[-1]["body"])
    assert "iVBORyBmYWtl" in body  # base64 of the fake PNG bytes
    assert "How many resistors?" in body


@pytest.mark.parametrize("prov", ["openai", "anthropic", "gemini", "openrouter"])
def test_text_only_sends_no_image(fake_post, prov):
    providers.call(prov, "m", "KEY", "Q?", None)
    body = json.dumps(fake_post[-1]["body"])
    assert "base64" not in body and "No image is available" in body


def test_temperature_fallback(monkeypatch):
    bodies = []

    def post(url, headers=None, json=None, timeout=None):
        bodies.append(dict(json))
        if "temperature" in json:
            return FakeResp(400, {"error": {"message": "Unsupported parameter: 'temperature'"}})
        return FakeResp(200, REPLIES["api.openai.com"])

    monkeypatch.setattr(providers.requests, "post", post)
    out = providers.call("openai", "m", "KEY", "Q", b"x", retries=0)
    assert out["raw"] == "42" and "temperature" not in bodies[-1]


def test_evaluate_end_to_end_with_cache(tmp_path, monkeypatch, fake_post):
    factory.generate(4, 3, str(tmp_path / "tasks"), report_dir=str(tmp_path / "rep"), verbose=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    log = evaluate.run(str(tmp_path / "tasks"), str(tmp_path / "res"), models="claude-opus-5-5,baseline-random",
                       log=lambda *a: None)
    n_calls = len(fake_post)
    assert n_calls == log["tasks"]
    rows = [json.loads(x) for x in open(tmp_path / "res" / "raw" / "claude-opus-5-5.jsonl")]
    assert len(rows) == log["tasks"] and all(r["raw"] == "42" for r in rows)
    # second run: everything from cache, offline, no new calls
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    evaluate.run(str(tmp_path / "tasks"), str(tmp_path / "res"), models="claude-opus-5-5", offline=True,
                 log=lambda *a: None)
    assert len(fake_post) == n_calls
