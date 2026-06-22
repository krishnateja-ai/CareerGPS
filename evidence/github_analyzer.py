"""
GitHub evidence analyzer.

Why this exists (not optional, not decoration): the brief's Scenario 1 is
explicit - self-rating and actual code can disagree, and evidence must win.
A module that only reads repo metadata (stars, language %, commit count)
is not evidence of skill, it's evidence of GitHub usage. This module reads
actual file contents and looks for concrete signals: error handling,
function length/structure, presence of tests, presence of docs.

Design constraint: this must degrade gracefully. If the repo URL is bad,
private, or empty, the rest of the pipeline must still run (per the
resilience requirement in the brief) - so every failure path returns a
GitHubEvidence with fetched=False and a clear error, never raises.
"""

import re
import subprocess
import tempfile
import shutil
import os
from pathlib import Path

from models import GitHubEvidence, SkillSignal, SkillLevel, EvidenceSource

# Extensions we actually inspect for code-quality signals.
CODE_EXTENSIONS = {
    ".py": "Python", ".js": "JavaScript", ".ts": "TypeScript", ".jsx": "JavaScript",
    ".tsx": "TypeScript", ".java": "Java", ".go": "Go", ".rb": "Ruby",
    ".c": "C", ".cpp": "C++", ".cs": "C#", ".php": "PHP",
}

TEST_FILE_PATTERNS = re.compile(r"(test_|_test\.|tests?/|spec\.|\.test\.)", re.IGNORECASE)

ERROR_HANDLING_PATTERNS = {
    "Python": re.compile(r"\btry\s*:|\bexcept\b"),
    "JavaScript": re.compile(r"\btry\s*\{|\bcatch\s*\("),
    "TypeScript": re.compile(r"\btry\s*\{|\bcatch\s*\("),
    "Java": re.compile(r"\btry\s*\{|\bcatch\s*\("),
}

FUNCTION_PATTERNS = {
    "Python": re.compile(r"^\s*def\s+\w+\s*\(", re.MULTILINE),
    "JavaScript": re.compile(r"function\s+\w+\s*\(|\w+\s*=\s*\([^)]*\)\s*=>"),
    "TypeScript": re.compile(r"function\s+\w+\s*\(|\w+\s*=\s*\([^)]*\)\s*=>"),
}

MAX_FILES_TO_ANALYZE = 60  # cap so we don't choke on huge repos
MAX_FILE_SIZE_BYTES = 200_000  # skip generated/vendored giant files


def _parse_repo_url(url: str) -> tuple[str, str] | None:
    """
    Extract (owner, repo) from a GitHub URL. Returns None if not parseable
    OR if owner/repo contain anything outside GitHub's actual allowed
    character set.

    SECURITY NOTE: GitHub usernames/orgs allow alphanumerics and hyphens
    only (no leading/trailing hyphen); repo names allow alphanumerics,
    hyphens, underscores, and dots. An earlier version of this regex used
    a permissive `[^/.]+` character class for the repo name, which let
    strings like "repo$(whoami)" and "repo)(){ :; }; rm -rf /" parse
    successfully into a (owner, repo) tuple. subprocess.run() is called
    with list-form args (no shell=True) elsewhere in this file, so these
    were never actually exploitable as command injection - but a
    malformed/garbage repo name reaching the constructed clone URL is
    still the wrong behavior and was tightened here defensively, since
    relying on a downstream mitigation to save an upstream validation gap
    is fragile if that code ever changes.
    """
    url = url.strip().rstrip("/")
    match = re.search(
        r"^https?://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)"
        r"/([A-Za-z0-9_.-]+?)(?:\.git)?$",
        url,
    )
    if not match:
        return None
    owner, repo = match.group(1), match.group(2)
    # Defense in depth: explicitly reject anything that isn't the exact
    # allowed character set, even though the regex above should already
    # guarantee this - belt and suspenders for a function whose output
    # feeds directly into a constructed URL passed to a subprocess call.
    # Owner validation also matches GitHub's real constraints: 1-39 chars,
    # no consecutive hyphens (sourced via web search against GitHub's
    # documented username rules, not assumed).
    if not (1 <= len(owner) <= 39) or "--" in owner:
        return None
    if not re.fullmatch(r"[A-Za-z0-9-]+", owner):
        return None
    if not (1 <= len(repo) <= 100):
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", repo):
        return None
    return owner, repo


def _clone_repo(owner: str, repo: str, dest: str) -> tuple[bool, str | None]:
    """Shallow clone via codeload (allowlisted) or git clone fallback."""
    clone_url = f"https://github.com/{owner}/{repo}.git"
    try:
        result = subprocess.run(
            ["git", "clone", "--depth", "1", clone_url, dest],
            capture_output=True, text=True, timeout=60,
        )
        if result.returncode != 0:
            return False, result.stderr.strip()[:500]
        return True, None
    except subprocess.TimeoutExpired:
        return False, "Clone timed out after 60s"
    except FileNotFoundError:
        return False, "git not available in this environment"
    except Exception as e:
        return False, str(e)


def _collect_code_files(root: Path) -> list[Path]:
    files = []
    skip_dirs = {".git", "node_modules", "venv", "__pycache__", "dist", "build", ".next"}
    for path in root.rglob("*"):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.is_file() and path.suffix in CODE_EXTENSIONS:
            try:
                if path.stat().st_size <= MAX_FILE_SIZE_BYTES:
                    files.append(path)
            except OSError:
                continue
        if len(files) >= MAX_FILES_TO_ANALYZE:
            break
    return files


def _analyze_function_lengths(text: str, lang: str) -> list[int]:
    """
    Rough function-length estimate: find function start lines, measure
    distance to next function start or dedent. This is intentionally
    simple (no AST) since it needs to work across languages without a
    parser per language - good enough to catch "everything is a 200-line
    function with no structure" vs "functions are reasonably sized."
    """
    pattern = FUNCTION_PATTERNS.get(lang)
    if not pattern:
        return []
    lines = text.split("\n")
    starts = []
    for i, line in enumerate(lines):
        if pattern.match(line) or pattern.search(line):
            starts.append(i)
    lengths = []
    for idx in range(len(starts)):
        start = starts[idx]
        end = starts[idx + 1] if idx + 1 < len(starts) else len(lines)
        lengths.append(end - start)
    return lengths


def analyze_github_repo(repo_url: str, work_dir: str | None = None) -> GitHubEvidence:
    """
    Main entry point. Clones the repo (shallow), walks code files, and
    derives concrete signals. Always returns a GitHubEvidence - never raises.
    """
    parsed = _parse_repo_url(repo_url)
    if not parsed:
        return GitHubEvidence(
            repo_url=repo_url, fetched=False,
            error="Could not parse a GitHub owner/repo from this URL.",
        )
    owner, repo = parsed

    tmp_created = work_dir is None
    work_dir = work_dir or tempfile.mkdtemp(prefix="careergps_repo_")

    try:
        ok, err = _clone_repo(owner, repo, work_dir)
        if not ok:
            return GitHubEvidence(repo_url=repo_url, fetched=False, error=err)

        root = Path(work_dir)
        code_files = _collect_code_files(root)

        if not code_files:
            return GitHubEvidence(
                repo_url=repo_url, fetched=True,
                files_analyzed=0,
                raw_notes=["Repo cloned but no recognized code files found."],
            )

        lang_counts: dict[str, int] = {}
        has_tests = False
        has_error_handling = False
        all_function_lengths: list[int] = []
        notes: list[str] = []

        readme_exists = any(p.name.lower().startswith("readme") for p in root.iterdir() if p.is_file())

        for f in code_files:
            lang = CODE_EXTENSIONS.get(f.suffix, "Other")
            lang_counts[lang] = lang_counts.get(lang, 0) + 1

            rel_path = str(f.relative_to(root))
            if TEST_FILE_PATTERNS.search(rel_path):
                has_tests = True

            try:
                text = f.read_text(errors="ignore")
            except Exception:
                continue

            err_pattern = ERROR_HANDLING_PATTERNS.get(lang)
            if err_pattern and err_pattern.search(text):
                has_error_handling = True
                notes.append(f"{rel_path}: error handling found")

            lengths = _analyze_function_lengths(text, lang)
            all_function_lengths.extend(lengths)

        total_files = sum(lang_counts.values())
        languages_pct = {
            lang: round(100 * count / total_files, 1)
            for lang, count in sorted(lang_counts.items(), key=lambda x: -x[1])
        }

        avg_len = round(sum(all_function_lengths) / len(all_function_lengths), 1) if all_function_lengths else None
        max_len = max(all_function_lengths) if all_function_lengths else None

        signals = _derive_signals(
            languages_pct, has_tests, has_error_handling, avg_len, max_len, readme_exists
        )

        return GitHubEvidence(
            repo_url=repo_url, fetched=True,
            languages=languages_pct,
            files_analyzed=len(code_files),
            has_tests=has_tests,
            has_error_handling=has_error_handling,
            has_readme=readme_exists,
            avg_function_length=avg_len,
            longest_function_lines=max_len,
            signals=signals,
            raw_notes=notes[:10],  # cap, this is meant to be inspectable not exhaustive
        )

    finally:
        if tmp_created:
            shutil.rmtree(work_dir, ignore_errors=True)


def _derive_signals(languages_pct, has_tests, has_error_handling, avg_len, max_len, has_readme) -> list[SkillSignal]:
    """
    Turns raw measurements into SkillLevel judgments with explicit rationale.
    This is the part that has to stay honest - no skill gets bumped to
    SOLID/STRONG without a concrete reason attached.
    """
    signals = []
    primary_lang = next(iter(languages_pct), None)
    if not primary_lang:
        return signals

    # Start conservative. Evidence has to earn a higher level.
    level = SkillLevel.BASIC
    reasons = []

    if has_error_handling:
        reasons.append("error handling present in at least one file")
    else:
        reasons.append("no error handling (try/except or equivalent) found")

    if has_tests:
        reasons.append("test files present")
    else:
        reasons.append("no test files found")

    if avg_len is not None:
        if avg_len > 60:
            reasons.append(f"average function length is {avg_len} lines (long, suggests limited decomposition)")
        else:
            reasons.append(f"average function length is {avg_len} lines (reasonable)")

    if has_readme:
        reasons.append("README present")
    else:
        reasons.append("no README found")

    # Simple, defensible scoring - this is intentionally not a black box.
    score = 0
    if has_error_handling:
        score += 1
    if has_tests:
        score += 1
    if avg_len is not None and avg_len <= 40:
        score += 1
    if has_readme:
        score += 1

    level = {
        0: SkillLevel.AWARENESS,
        1: SkillLevel.BASIC,
        2: SkillLevel.WORKING,
        3: SkillLevel.SOLID,
        4: SkillLevel.SOLID,
    }.get(score, SkillLevel.BASIC)

    signals.append(SkillSignal(
        skill=primary_lang,
        level=level,
        source=EvidenceSource.GITHUB_CODE,
        rationale="; ".join(reasons),
    ))
    return signals


if __name__ == "__main__":
    import sys
    import json
    from dataclasses import asdict

    url = sys.argv[1] if len(sys.argv) > 1 else "https://github.com/octocat/Hello-World"
    evidence = analyze_github_repo(url)
    print(json.dumps(asdict(evidence), indent=2, default=str))
