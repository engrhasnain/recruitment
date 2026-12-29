"""The only place that calls a model.

Modules pass a prompt key, the minimum input the task needs, an output schema and an offline
function. Three providers:
  claude  - ANTHROPIC_API_KEY set: Claude, for a hot lead (paid).
  free    - FREE_LLM_API_KEY set: a free model behind an OpenAI-compatible endpoint (Groq by default).
  offline - no key: the offline function produces the draft from the same inputs, so the demo runs anywhere.
AGENCY_LLM_PROVIDER picks one explicitly; AGENCY_LLM_MODE=offline forces offline. If a live call fails,
or its answer fails a module's accept() check, the offline draft is used and flagged on screen, so
nothing disappears silently.
"""
import json
import logging
import os
import re
import time

from ..models import LlmUsage
from ..settings import AGENCY
from .prompts import PROMPTS

log = logging.getLogger("agency.llm")
CFG = AGENCY["llm"]

FREE_BASE_URL = "https://api.groq.com/openai/v1"
FREE_MODEL = "openai/gpt-oss-120b"
TIMEOUT_S = 25.0
MAX_RETRY_WAIT_S = 5.0


def _env(name):
    return os.environ.get(name, "").strip()


def provider():
    """claude | free | offline, from the environment."""
    if _env("AGENCY_LLM_MODE").lower() == "offline":
        return "offline"
    has = {"claude": bool(_env("ANTHROPIC_API_KEY")), "free": bool(_env("FREE_LLM_API_KEY"))}
    wanted = _env("AGENCY_LLM_PROVIDER").lower()
    if wanted == "offline":
        return "offline"
    if wanted in has:
        if not has[wanted]:
            log.warning("AGENCY_LLM_PROVIDER=%s but its API key is not set, so drafts are offline", wanted)
        return wanted if has[wanted] else "offline"
    return "claude" if has["claude"] else "free" if has["free"] else "offline"


def mode():
    return "offline" if provider() == "offline" else "live"


def _model(kind):
    if provider() == "free":
        return _env("FREE_LLM_MODEL") or FREE_MODEL
    return CFG["models"][kind]


def _call(model, system, user, schema):
    import anthropic

    client = anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=1)
    try:
        r = client.messages.parse(model=model, max_tokens=8000, system=system,
                                  messages=[{"role": "user", "content": user}],
                                  output_config={"effort": "low"}, output_format=schema)
    except anthropic.RateLimitError as e:
        raise RuntimeError("rate limited") from e
    except anthropic.APIStatusError as e:
        raise RuntimeError(f"API status {e.status_code}") from e
    except anthropic.APIConnectionError as e:
        raise RuntimeError("no connection") from e
    if r.stop_reason in ("refusal", "max_tokens") or r.parsed_output is None:
        raise RuntimeError(f"no usable output ({r.stop_reason})")
    return r.parsed_output, r.usage.input_tokens, r.usage.output_tokens


_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.S | re.I)


def _parse(text, schema):
    text = (text or "").strip()
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
    elif not text.startswith("{") and "{" in text:   # a sentence before or after the object
        text = text[text.find("{"):text.rfind("}") + 1]
    try:
        return schema.model_validate_json(text)
    except ValueError as e:   # pydantic ValidationError, including malformed JSON
        raise RuntimeError("the model did not return valid JSON for this task") from e


def _retry_after(r):
    try:
        return float(r.headers.get("retry-after", ""))
    except ValueError:
        return None


def _call_free(model, system, user, schema):
    """OpenAI-compatible chat completions (Groq, Gemini, OpenRouter, Mistral...). No SDK, plain httpx."""
    import httpx

    url = (_env("FREE_LLM_BASE_URL") or FREE_BASE_URL).rstrip("/") + "/chat/completions"
    instructions = (system + "\n\nReply with one JSON object only: no prose, no markdown, no code fences. "
                    "It must match this JSON schema:\n" + json.dumps(schema.model_json_schema(), ensure_ascii=False))
    body = {"model": model, "temperature": 0.3, "max_tokens": 4000, "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": user}]}
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"   # keeps a reasoning model quick and inside free token limits
    headers = {"Authorization": f"Bearer {_env('FREE_LLM_API_KEY')}", "Content-Type": "application/json"}
    try:
        with httpx.Client(timeout=TIMEOUT_S) as client:
            r = client.post(url, json=body, headers=headers)
            if r.status_code == 429:
                wait = _retry_after(r)
                if wait is not None and wait < MAX_RETRY_WAIT_S:
                    time.sleep(max(wait, 0))
                    r = client.post(url, json=body, headers=headers)
    except httpx.TimeoutException as e:
        raise RuntimeError("timed out") from e
    except httpx.HTTPError as e:
        raise RuntimeError("no connection") from e
    if r.status_code == 429:
        raise RuntimeError("rate limited")
    if r.status_code >= 400:
        raise RuntimeError(f"API status {r.status_code}")
    try:
        data = r.json()
        choice = data["choices"][0]
        content = choice["message"].get("content")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as e:
        raise RuntimeError("unexpected response from the model API") from e
    if choice.get("finish_reason") == "length":
        raise RuntimeError("no usable output (max_tokens)")
    obj = _parse(content, schema)
    usage = data.get("usage") or {}
    tin = usage.get("prompt_tokens") or (len(instructions) + len(user)) // 4
    tout = usage.get("completion_tokens") or len(content or "") // 4
    return obj, int(tin), int(tout)


def run(db, *, module, prompt, inputs, schema, offline, accept=None):
    """accept(obj) may raise ValueError to reject a live answer, for example for an invalid citation."""
    version, kind, system = PROMPTS[prompt]
    model = _model(kind)
    user = json.dumps(inputs, ensure_ascii=False, default=str)
    started = time.perf_counter()
    used, note = mode(), ""
    if used == "live":
        call = _call_free if provider() == "free" else _call
        try:
            obj, tin, tout = call(model, system, user, schema)
            if accept:
                accept(obj)
        except (RuntimeError, ValueError) as e:
            log.warning("live call failed module=%s prompt=%s model=%s reason=%s", module, prompt, model, type(e).__name__)
            used, note = "fallback", f"AI call failed ({e}). This is a template draft: please check it by hand."
    if used != "live":
        obj = offline()
        tin, tout = (len(system) + len(user)) // 4, len(obj.model_dump_json()) // 4
    ms = int((time.perf_counter() - started) * 1000)
    p_in, p_out = CFG["price_per_million"].get(model, (0.0, 0.0))   # free models are not in the price table
    cost = (tin * p_in + tout * p_out) / 1_000_000
    db.add(LlmUsage(module=module, task=prompt, mode=used, model=model, prompt_version=f"{prompt}@{version}",
                    tokens_in=tin, tokens_out=tout, cost_usd=cost, ms=ms))
    label = model if used == "live" else "offline drafting engine"
    return obj, {"mode": used, "model": label, "prompt_version": f"{prompt}@{version}", "note": note, "ms": ms,
                 "over_budget": cost > CFG["budget_usd_per_call"]}
