"""The free OpenAI-compatible provider and provider selection. httpx is mocked: no network."""
import json

import httpx
import pytest
from pydantic import BaseModel

from app.core import llm
from app.models import LlmUsage

ENV = ("AGENCY_LLM_MODE", "AGENCY_LLM_PROVIDER", "ANTHROPIC_API_KEY", "FREE_LLM_API_KEY", "FREE_LLM_BASE_URL", "FREE_LLM_MODEL")


class Reply(BaseModel):
    label: str


@pytest.fixture
def env(monkeypatch):
    for k in ENV:
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


@pytest.fixture
def free(env):
    env.setenv("FREE_LLM_API_KEY", "test-key")
    env.setenv("FREE_LLM_MODEL", "some/unknown-free-model")
    return env


@pytest.fixture
def server(monkeypatch):
    """Queue responses; each request pops one. Records what was sent."""
    sent, queue = [], []

    def handler(request):
        sent.append(json.loads(request.content))
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    return sent, queue


def ok(content, usage=None):
    body = {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}
    if usage is not False:
        body["usage"] = usage or {"prompt_tokens": 321, "completion_tokens": 12}
    return httpx.Response(200, json=body)


def go(db, accept=None):
    return llm.run(db, module="M1", prompt="reply_class", schema=Reply, inputs={"reply": "Yes please, call me"},
                   offline=lambda: Reply(label="offline"), accept=accept)


def test_valid_json_gives_a_live_result(free, server, db):
    sent, queue = server
    queue.append(ok('{"label": "interested"}'))
    obj, meta = go(db)
    assert obj.label == "interested" and meta["mode"] == "live" and meta["model"] == "some/unknown-free-model" and meta["note"] == ""
    body = sent[0]
    assert body["model"] == "some/unknown-free-model" and body["response_format"] == {"type": "json_object"}
    assert '"label"' in body["messages"][0]["content"] and json.loads(body["messages"][1]["content"]) == {"reply": "Yes please, call me"}
    db.flush()
    u = db.query(LlmUsage).filter_by(mode="live").one()
    assert (u.tokens_in, u.tokens_out, u.model) == (321, 12, "some/unknown-free-model")


def test_unknown_model_costs_nothing(free, server, db):
    server[1].append(ok('{"label": "interested"}', usage={"prompt_tokens": 50_000, "completion_tokens": 50_000}))
    _, meta = go(db)
    db.flush()
    assert db.query(LlmUsage).filter_by(mode="live").one().cost_usd == 0 and not meta["over_budget"]


def test_fenced_json_is_parsed(free, server, db):
    server[1].append(ok('```json\n{"label": "not_now"}\n```', usage=False))
    obj, meta = go(db)
    assert obj.label == "not_now" and meta["mode"] == "live"


@pytest.mark.parametrize("content", ["Sure! Here you go: label = interested", '{"wrong_key": 1}', ""])
def test_invalid_json_falls_back_with_a_note(free, server, db, content):
    server[1].append(ok(content))
    obj, meta = go(db)
    assert obj.label == "offline" and meta["mode"] == "fallback" and "AI call failed" in meta["note"]
    assert meta["model"] == "offline drafting engine"


def test_rate_limit_falls_back(free, server, db):
    server[1].append(httpx.Response(429, headers={"retry-after": "30"}, json={"error": "slow down"}))
    obj, meta = go(db)
    assert obj.label == "offline" and meta["mode"] == "fallback" and "rate limited" in meta["note"]
    assert len(server[0]) == 1   # a long wait is not retried


def test_short_rate_limit_is_retried_once(free, server, db):
    sent, queue = server
    queue += [httpx.Response(429, headers={"retry-after": "1"}), ok('{"label": "interested"}')]
    obj, meta = go(db)
    assert obj.label == "interested" and meta["mode"] == "live" and len(sent) == 2


@pytest.mark.parametrize("failure", [httpx.Response(503), httpx.Response(401), httpx.ReadTimeout("slow")])
def test_server_errors_and_timeouts_fall_back(free, server, db, failure):
    server[1].append(failure)
    obj, meta = go(db)
    assert obj.label == "offline" and meta["mode"] == "fallback"


def test_accept_rejection_falls_back(free, server, db):
    server[1].append(ok('{"label": "made_up_label"}'))

    def accept(o):
        if o.label not in ("interested", "not_now"):
            raise ValueError("unknown label")

    obj, meta = go(db, accept)
    assert obj.label == "offline" and meta["mode"] == "fallback" and "unknown label" in meta["note"]


@pytest.mark.parametrize("vars, expected", [
    ({}, "offline"),
    ({"FREE_LLM_API_KEY": "f"}, "free"),
    ({"ANTHROPIC_API_KEY": "a"}, "claude"),
    ({"ANTHROPIC_API_KEY": "a", "FREE_LLM_API_KEY": "f"}, "claude"),
    ({"ANTHROPIC_API_KEY": "a", "FREE_LLM_API_KEY": "f", "AGENCY_LLM_PROVIDER": "free"}, "free"),
    ({"ANTHROPIC_API_KEY": "a", "AGENCY_LLM_PROVIDER": "free"}, "offline"),
    ({"FREE_LLM_API_KEY": "f", "AGENCY_LLM_PROVIDER": "claude"}, "offline"),
    ({"FREE_LLM_API_KEY": "f", "AGENCY_LLM_PROVIDER": "offline"}, "offline"),
    ({"ANTHROPIC_API_KEY": "a", "FREE_LLM_API_KEY": "f", "AGENCY_LLM_MODE": "offline"}, "offline"),
])
def test_provider_selection(env, vars, expected):
    for k, v in vars.items():
        env.setenv(k, v)
    assert llm.provider() == expected
    assert llm.mode() == ("offline" if expected == "offline" else "live")


def test_free_defaults_and_claude_routing(env, server, db, monkeypatch):
    env.setenv("FREE_LLM_API_KEY", "f")
    assert llm._model("draft") == llm.FREE_MODEL
    env.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setattr(llm, "_call", lambda *a: (Reply(label="interested"), 10, 2))
    _, meta = go(db)
    assert meta["model"] == llm.CFG["models"]["classify"] and server[0] == []   # Claude path, no free call
