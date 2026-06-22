"""
Live market search fallback.

Why this exists as a separate module from jd_dataset.py: the resilience
requirement in the brief says the system must degrade gracefully, not
fail or fabricate, when its primary data source doesn't cover a query.
jd_dataset.py is necessarily a fixed snapshot; this module is the
explicit "I don't have this cached, let me check live" path.

IMPORTANT ARCHITECTURAL NOTE: this module is written to call a search
tool through a injected callable (`search_fn`), not a hardcoded API.
That's because in this chat environment, web search happens through
Claude's own tool-calling, not a Python HTTP client. When Krishna runs
this standalone (outside the chat), he'll need to wire `search_fn` to
a real search API (Serper, Brave Search API, SerpAPI, etc.) or replicate
the pattern with an Anthropic API call that has the web_search tool
enabled (per the anthropic_api_in_artifacts pattern). This file documents
both paths in its __main__ block rather than picking one and locking
the rest of the system to it.
"""

from dataclasses import dataclass, field
from typing import Callable, Optional
import re


@dataclass
class LiveSearchResult:
    role: str
    location: str
    found: bool
    confidence: str  # "high" | "low" | "none" - "low" means thin/sparse results
    requirement_snippets: list[str] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)
    note: str = ""


# A minimal skill-vocabulary scan over search result text, reused from the
# resume parser's vocabulary so requirement extraction stays consistent
# with how we tag skills elsewhere in the system.
from sys import path as _path
_path.insert(0, "../evidence")
try:
    from resume_parser import KNOWN_SKILLS
except ImportError:
    KNOWN_SKILLS = [
        "Python", "Java", "JavaScript", "SQL", "React", "Node.js", "Django",
        "AWS", "Docker", "Git", "REST API", "System Design", "DSA",
    ]


def extract_requirements_from_text(text: str) -> list[str]:
    """
    Pulls skill mentions out of raw search-result text. Deliberately
    conservative - same principle as the resume parser: we only claim a
    requirement exists if the literal term appears in fetched text, never
    inferred from "roles like this usually need X."
    """
    found = []
    for skill in KNOWN_SKILLS:
        if re.search(rf"(?<![\w]){re.escape(skill)}(?![\w])", text, re.IGNORECASE):
            found.append(skill)
    return found


def search_market_data(
    role: str,
    location: str,
    search_fn: Callable[[str], list[dict]],
) -> LiveSearchResult:
    """
    search_fn(query: str) -> list of {"title":..., "snippet":..., "url":...}
    This signature matches what most search APIs return, and matches the
    shape of Claude's own web_search tool results closely enough that the
    orchestration layer (when running inside this chat) can adapt results
    from the actual web_search tool call into this shape directly.
    """
    query = f"{role} fresher jobs {location} skills required"
    try:
        results = search_fn(query)
    except Exception as e:
        return LiveSearchResult(
            role=role, location=location, found=False, confidence="none",
            note=f"Live search failed: {e}",
        )

    if not results:
        return LiveSearchResult(
            role=role, location=location, found=False, confidence="none",
            note="No search results returned for this role/location combination.",
        )

    all_text = " ".join(r.get("snippet", "") for r in results)
    requirements = extract_requirements_from_text(all_text)
    urls = [r.get("url", "") for r in results if r.get("url")]

    confidence = "high" if len(results) >= 4 and len(requirements) >= 3 else "low"

    return LiveSearchResult(
        role=role, location=location, found=True,
        confidence=confidence,
        requirement_snippets=requirements,
        source_urls=urls,
        note=(
            f"Found {len(results)} results, extracted {len(requirements)} requirement terms."
            if confidence == "high" else
            f"Only {len(results)} results / {len(requirements)} terms found - treat this "
            f"market read with caution, data may be thin for this specific combination."
        ),
    )


def default_search_fn(query: str) -> list[dict]:
    """
    Default search_fn implementation for standalone use outside the chat
    environment. Uses Serper.dev (a thin wrapper over Google search
    results) since it has a simple REST API and a free tier suitable for
    a capstone/demo project - swap this out for Brave Search API, SerpAPI,
    or any provider with minimal changes, since callers only depend on
    the search_fn(query) -> list[{"title","snippet","url"}] contract,
    never on this specific implementation.

    Requires MARKET_SEARCH_API_KEY to be set. If it isn't, raises a clear
    RuntimeError rather than silently returning an empty/fake result -
    callers (search_market_data) already catch exceptions from search_fn
    and convert them into a proper LiveSearchResult(found=False, ...),
    so this fails safely up the chain rather than needing its own
    try/except here.
    """
    import os
    import urllib.request
    import json as _json

    api_key = os.environ.get("MARKET_SEARCH_API_KEY")
    if not api_key or not api_key.strip():
        raise RuntimeError(
            "MARKET_SEARCH_API_KEY is not set. Live market search requires a search "
            "API key (e.g. from serper.dev's free tier). Without it, only the static "
            "jd_dataset.py roles are available."
        )

    req = urllib.request.Request(
        "https://google.serper.dev/search",
        data=_json.dumps({"q": query, "num": 8}).encode(),
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        data = _json.loads(response.read().decode())

    organic = data.get("organic", [])
    return [
        {"title": r.get("title", ""), "snippet": r.get("snippet", ""), "url": r.get("link", "")}
        for r in organic
    ]


if __name__ == "__main__":
    import sys as _sys

    if len(_sys.argv) < 3:
        print("Usage: python market_search.py <role> <location>")
        print("Requires MARKET_SEARCH_API_KEY env var to be set (see default_search_fn docstring).")
        _sys.exit(1)

    role, location = _sys.argv[1], _sys.argv[2]
    result = search_market_data(role, location, default_search_fn)
    print(f"found: {result.found} | confidence: {result.confidence}")
    print(f"note: {result.note}")
    print(f"requirements: {result.requirement_snippets}")
    print(f"sources: {result.source_urls}")
