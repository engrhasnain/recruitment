"""The only place that calls a model.

Modules pass a prompt key, the minimum input the task needs, an output schema and an offline
function. With an API key the call goes to Claude. Without one the offline function produces
the draft from the same inputs, so the demo runs anywhere. If a live call fails, the offline draft is
used and flagged on screen, so nothing disappears silently.
"""
import json
import logging
import os
import time

from ..models import LlmUsage
from ..settings import AGENCY
from .prompts import PROMPTS

log = logging.getLogger("agency.llm")
CFG = AGENCY["llm"]


def mode():
    wanted = os.environ.get("AGENCY_LLM_MODE", "auto")
    if wanted == "offline":
        return "offline"
    return "live" if os.environ.get("ANTHROPIC_API_KEY") else "offline"


def _call(model, system, user, schema):
    import anthropic

    client = anthropic.Anthropic(timeout=25.0, max_retries=1)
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


def run(db, *, module, prompt, inputs, schema, offline, accept=None):
    """accept(obj) may raise ValueError to reject a live answer, for example for an invalid citation."""
    version, kind, system = PROMPTS[prompt]
    model = CFG["models"][kind]
    user = json.dumps(inputs, ensure_ascii=False, default=str)
    started = time.perf_counter()
    used, note = mode(), ""
    if used == "live":
        try:
            obj, tin, tout = _call(model, system, user, schema)
            if accept:
                accept(obj)
        except (RuntimeError, ValueError) as e:
            log.warning("live call failed module=%s prompt=%s reason=%s", module, prompt, type(e).__name__)
            used, note = "fallback", f"AI call failed ({e}). This is a template draft: please check it by hand."
    if used != "live":
        obj = offline()
        tin, tout = (len(system) + len(user)) // 4, len(obj.model_dump_json()) // 4
    ms = int((time.perf_counter() - started) * 1000)
    p_in, p_out = CFG["price_per_million"][model]
    cost = (tin * p_in + tout * p_out) / 1_000_000
    db.add(LlmUsage(module=module, task=prompt, mode=used, model=model, prompt_version=f"{prompt}@{version}",
                    tokens_in=tin, tokens_out=tout, cost_usd=cost, ms=ms))
    label = model if used == "live" else "offline drafting engine"
    return obj, {"mode": used, "model": label, "prompt_version": f"{prompt}@{version}", "note": note, "ms": ms,
                 "over_budget": cost > CFG["budget_usd_per_call"]}
