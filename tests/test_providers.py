"""Provider clients tested against a fake HTTP layer (no network, no keys)."""
import json

import pytest

from circuitsight import evaluate, factory, providers


class FakeResp:
    def __init__(self, status, data, headers=None):
        self.status_code = status
        self._data = data
        self.text = json.dumps(data)
        self.headers = headers or {}

    def json(self):
        return self._data


REPLIES = {
    "api.openai.com": {"output": [{"type": "message", "content": [{"type": "output_text", "text": "42"}]}]},
    "api.anthropic.com": {"content": [{"type": "text", "text": "42"}]},
    "generativelanguage.googleapis.com": {"candidates": [{"content": {"parts": [{"text": "42"}]}}]},
    "openrouter.ai": {"choices": [{"message": {"content": "42"}}]},
    "api.groq.com": {"choices": [{"message": {"content": "42"}}]},
    "api.mistral.ai": {"choices": [{"message": {"content": "42"}}]},
    "models.github.ai": {"choices": [{"message": {"content": "42"}}]},
    "integrate.api.nvidia.com": {"choices": [{"message": {"content": "42"}}]},
}
ALL = ["openai", "anthropic", "gemini", "openrouter", "groq", "mistral", "github", "nvidia"]


@pytest.fixture
def fake_post(monkeypatch):
    calls = []

    def post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "body": json})
        host = url.split("/")[2]
        return FakeResp(200, REPLIES[host])

    monkeypatch.setattr(providers.requests, "post", post)
    return calls


@pytest.mark.parametrize("prov", ALL)
def test_provider_sends_image_and_parses(fake_post, prov):
    out = providers.call(prov, "some-model", "KEY", "How many resistors?", b"\x89PNG fake")
    assert out["raw"] == "42" and out["error"] is None
    body = json.dumps(fake_post[-1]["body"])
    assert "iVBORyBmYWtl" in body  # base64 of the fake PNG bytes
    assert "How many resistors?" in body


@pytest.mark.parametrize("prov", ALL)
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


# ---------------------------------------------------------------- free-tier throttling
class FakeClock:
    def __init__(self):
        self.t = 0.0
        self.slept = []

    def clock(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def test_rate_limiter_spaces_requests():
    fc = FakeClock()
    lim = providers.RateLimiter(25, sleep=fc.sleep, clock=fc.clock)
    for _ in range(5):
        lim.acquire()
    assert fc.t == pytest.approx(4 * 60 / 25)  # 5 starts -> 4 gaps of 2.4 s


def test_rate_limiter_honours_exhausted_window_headers():
    fc = FakeClock()
    lim = providers.RateLimiter(25, sleep=fc.sleep, clock=fc.clock)
    lim.acquire()
    lim.observe({"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "7.5s"})
    lim.acquire()
    assert fc.t >= 8.5


@pytest.mark.parametrize("txt,sec", [("2m59.56s", 179.56), ("7.66s", 7.66), ("120ms", 0.12), ("30", 30.0),
                                     ("1h", 3600.0)])
def test_parse_duration(txt, sec):
    assert providers.parse_duration(txt) == pytest.approx(sec)


def test_429_is_waited_out_then_succeeds(monkeypatch):
    fc = FakeClock()
    calls = []

    def post(url, headers=None, json=None, timeout=None):
        calls.append(1)
        if len(calls) == 1:
            return FakeResp(429, {"error": {"message": "Rate limit reached ... requests per minute (RPM)"}},
                            {"retry-after": "12"})
        return FakeResp(200, REPLIES["api.groq.com"])

    monkeypatch.setattr(providers.requests, "post", post)
    lim = providers.RateLimiter(25, sleep=fc.sleep, clock=fc.clock)
    out = providers.call("groq", "m", "KEY", "Q", b"x", limiter=lim)
    assert out["raw"] == "42" and len(calls) == 2
    assert fc.t >= 13  # waited retry-after (+1 s), no tight loop


def test_gemini_retry_delay_from_body(monkeypatch):
    fc = FakeClock()
    calls = []
    body = {"error": {"code": 429, "message": "Quota exceeded ... GenerateRequestsPerMinutePerProjectPerModel-FreeTier",
                      "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"}]}}

    def post(url, headers=None, json=None, timeout=None):
        calls.append(1)
        return FakeResp(429, body) if len(calls) == 1 else FakeResp(200, REPLIES["generativelanguage.googleapis.com"])

    monkeypatch.setattr(providers.requests, "post", post)
    lim = providers.RateLimiter(5, sleep=fc.sleep, clock=fc.clock)
    assert providers.call("gemini", "m", "KEY", "Q", b"x", limiter=lim)["raw"] == "42"
    assert fc.t >= 38


@pytest.mark.parametrize("msg", [
    "Quota exceeded for metric generate_content_free_tier_requests, quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier",
    "Rate limit reached for model on requests per day (RPD): Limit 1000, Used 1000",
    "Rate limit reached on tokens per day (TPD): Limit 500000",
])
def test_daily_quota_stops_cleanly(monkeypatch, msg):
    monkeypatch.setattr(providers.requests, "post",
                        lambda url, headers=None, json=None, timeout=None: FakeResp(429, {"error": {"message": msg}}))
    with pytest.raises(providers.QuotaExhausted):
        providers.call("groq", "m", "KEY", "Q", b"x", sleep=lambda s: None)


def test_persistent_429_gives_up_without_tight_loop(monkeypatch):
    fc = FakeClock()
    monkeypatch.setattr(providers.requests, "post", lambda url, headers=None, json=None, timeout=None:
                        FakeResp(429, {"error": {"message": "requests per minute (RPM)"}}))
    with pytest.raises(providers.QuotaExhausted):
        providers.call("groq", "m", "KEY", "Q", b"x", limiter=providers.RateLimiter(25, fc.sleep, fc.clock),
                       max_rate_waits=3)
    assert fc.t >= 15 + 30 + 60  # exponential backoff 15, 30, 60 s


def test_text_only_sample_is_seeded_base_drawings(tmp_path):
    factory.generate(40, 5, str(tmp_path / "tasks"), report_dir=str(tmp_path / "rep"), verbose=False)
    from circuitsight.validate import load_tasks
    tasks = load_tasks(str(tmp_path / "tasks"))
    a = evaluate.text_only_sample(tasks, 20)
    b = evaluate.text_only_sample(tasks, 20)
    assert [t["task_id"] for t in a] == [t["task_id"] for t in b]
    assert len(a) == 20 and all(t["variant"] == "L0" for t in a)


def test_dotenv_ignores_inline_comments(tmp_path, monkeypatch):
    for k in ("CS_T1", "CS_T2", "CS_T3"):
        monkeypatch.delenv(k, raising=False)
    env = tmp_path / ".env"
    env.write_text('CS_T1=        # https://example.com/keys\nCS_T2=abc123   # note\nCS_T3="q#x"\n')
    evaluate.load_dotenv(str(env))
    import os
    assert "CS_T1" not in os.environ
    assert os.environ["CS_T2"] == "abc123"
    assert os.environ["CS_T3"] == "q#x"
    for k in ("CS_T2", "CS_T3"):
        monkeypatch.delenv(k, raising=False)


def test_rate_limiter_waits_when_token_window_is_nearly_used():
    fc = FakeClock()
    lim = providers.RateLimiter(25, sleep=fc.sleep, clock=fc.clock)
    lim.acquire()
    lim.observe({"x-ratelimit-remaining-tokens": "900", "x-ratelimit-reset-tokens": "20s"})
    lim.acquire()
    assert fc.t >= 21


def test_mistral_image_is_a_plain_data_url_and_github_uses_url_object(fake_post):
    providers.call("mistral", "m", "KEY", "Q?", b"png")
    img = fake_post[-1]["body"]["messages"][1]["content"][1]["image_url"]
    assert isinstance(img, str) and img.startswith("data:image/png;base64,")
    providers.call("github", "openai/gpt-4.1", "KEY", "Q?", b"png")
    img = fake_post[-1]["body"]["messages"][1]["content"][1]["image_url"]
    assert img["url"].startswith("data:image/png;base64,")
    assert fake_post[-1]["body"]["temperature"] == 0


def test_missing_key_skips_model_and_logs(tmp_path, monkeypatch):
    factory.generate(4, 3, str(tmp_path / "tasks"), report_dir=str(tmp_path / "rep"), verbose=False)
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    log = evaluate.run(str(tmp_path / "tasks"), str(tmp_path / "res"), models="mistral-small", log=lambda *a: None)
    assert log["models"][0]["status"] == "no key (MISTRAL_API_KEY)"
    assert not (tmp_path / "res" / "raw" / "mistral-small.jsonl").exists()
