"""
LLM client abstraction.

Why this is its own tiny file: gap_analysis, path_engine, and
honesty_calibrator all need to call an LLM for the judgment parts of
their work (the parts that genuinely require reasoning, not lookup).
Krishna hasn't decided on his API key situation yet, so every call in
this system goes through `complete()` below - when the decision is made,
this is the only file that changes.

Until a real key is wired in, `complete()` runs in STUB_MODE: it returns
a clearly-labeled placeholder and logs what it WOULD have asked, so the
rest of the pipeline (gap_analysis, path_engine) can be built, tested for
structure/flow, and only the final "real reasoning" quality is blocked on
the key - not the architecture.

IMPORTANT: nothing in this file or its callers should silently treat a
stub response as if it were real model output in the final submission.
EvidenceProfile-style confidence/flagging applies here too - reasoning
modules tag their output with `llm_backed: bool` so the orchestrator
(and a reviewer) can always tell stub from real.
"""

import os
import json
from dataclasses import dataclass
from typing import Optional


_raw_key = os.environ.get("CAREERGPS_API_KEY")
# BUG FIX (found during pre-submission edge-case testing): a bare
# `os.environ.get(...) is None` check treats CAREERGPS_API_KEY="" (empty
# string) as "set", which is a very common real-world misconfiguration
# (an .env file with a blank value, or a shell export with nothing after
# the =). That previously caused the code to attempt a real API call
# with an empty key and fail with a confusing, unrelated-looking error
# instead of cleanly staying in stub mode. Now empty/whitespace-only
# values are treated identically to unset.
STUB_MODE = _raw_key is None or not _raw_key.strip()


@dataclass
class LLMResponse:
    text: str
    llm_backed: bool
    model: Optional[str] = None
    raw_prompt: Optional[str] = None  # kept for audit/debugging, not shown to end user


def complete(system: str, user: str, max_tokens: int = 1000) -> LLMResponse:
    """
    Single entry point for every LLM call in the reasoning layer.

    Real mode (once CAREERGPS_API_KEY is set): calls Anthropic's API
    directly. Stub mode: returns a structured placeholder so callers can
    be developed/tested without a key, and so the gap between "pipeline
    works" and "reasoning quality is real" stays visible rather than
    hidden behind a working-looking demo.
    """
    if STUB_MODE:
        return LLMResponse(
            text=json.dumps({
                "_stub": True,
                "_note": "CAREERGPS_API_KEY not set - this is a placeholder, not real model output.",
                "_would_have_asked": {"system": system[:200], "user": user[:300]},
            }),
            llm_backed=False,
        )

    try:
        import anthropic
        client = anthropic.Anthropic(api_key=os.environ["CAREERGPS_API_KEY"])
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(
            block.text for block in response.content if hasattr(block, "text")
        )
        return LLMResponse(text=text, llm_backed=True, model="claude-sonnet-4-6")
    except Exception as e:
        # Fail loud-but-safe: downstream code must handle llm_backed=False
        # the same way it handles the stub, never crash the whole pipeline
        # over one LLM call failing (per the resilience requirement).
        return LLMResponse(
            text=json.dumps({"_error": str(e)}),
            llm_backed=False,
        )


def safe_json_parse(llm_text: str) -> Optional[dict]:
    """
    LLM JSON responses sometimes come wrapped in markdown fences. Strip
    and parse defensively - callers should treat None as "could not get
    structured output," not crash.
    """
    cleaned = llm_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        return json.loads(cleaned.strip())
    except (json.JSONDecodeError, IndexError):
        return None
