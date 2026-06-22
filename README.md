# CareerGPS

Evidence-grounded career navigation for graduates. Built for the 100xEngineers
Applied AI Open Capstone Series — Capstone 3.

## What this is, in one paragraph

Priya self-rates her Python at 3/5. Her actual GitHub code, when fetched and
analyzed for error handling, tests, and structure, supports a 2/5. Her resume
claims MySQL; the resume only mentions it, it never demonstrates it. This
system reconciles those three signals — self-report, resume claims, and real
GitHub code — into one evidence profile, compares it against real job
descriptions (not generated ones), and shows where she stands, where she could
realistically go, and what to do next. It never hides her stated goal, even
when an alternate path is a measurably smaller gap.

## Local setup — step by step

These steps assume nothing beyond a computer with internet access. If
you've never run a Python CLI tool before, follow every step in order.

### 1. Install Python (3.10 or newer)

Check if you already have it:

```bash
python3 --version
```

If that prints `Python 3.10.x` or higher, skip to step 2. If it errors or
shows an older version:

- **macOS:** install via [python.org](https://www.python.org/downloads/) or
  `brew install python3` if you have Homebrew.
- **Windows:** install via [python.org](https://www.python.org/downloads/) —
  during installation, check the box that says "Add Python to PATH."
- **Linux:** `sudo apt install python3 python3-pip` (Debian/Ubuntu) or the
  equivalent for your distro.

### 2. Download and unzip this project

Download `careergps.zip`, then unzip it. From a terminal:

```bash
unzip careergps.zip
cd careergps
```

(On Windows, right-click the zip → "Extract All," then open a terminal
inside the extracted `careergps` folder.)

### 3. (Recommended) Create a virtual environment

This keeps this project's Python packages separate from everything else
on your machine — not required, but avoids version conflicts later.

```bash
python3 -m venv venv

# Activate it:
source venv/bin/activate          # macOS/Linux
venv\Scripts\activate              # Windows
```

You'll know it worked if your terminal prompt now starts with `(venv)`.

### 4. Install dependencies

```bash
pip install -r requirements.txt
```

This installs `pypdf` (for resume parsing) and `anthropic` (only needed if
you later add a real API key — the tool runs fine without it, see step 6).

### 5. Run your first report

```bash
python3 run_careergps.py --role "Backend Engineer" --self-rating "Python=2"
```

You should see a three-part text report print to your terminal: where you
stand, where you could go, and what to do this week. If you see that,
setup worked.

### 6. Try it with real inputs

```bash
python3 run_careergps.py \
  --name "Your Name" \
  --resume /path/to/your/resume.pdf \
  --github "https://github.com/your-username/your-repo" \
  --role "Backend Engineer" \
  --location "Pune" \
  --self-rating "Python=3" \
  --self-rating "SQL=2"
```

Replace the resume path and GitHub URL with your own. The tool will
actually parse the PDF and actually clone the GitHub repo (read-only,
shallow clone, deleted automatically after analysis — see the security
section below for what's verified about this).

### 7. (Optional) See Priya's exact worked example

```bash
python3 run_careergps.py \
  --name "Priya Deshmukh" \
  --resume data/priya_resume.pdf \
  --github "https://github.com/krishna17092004/SkillUp" \
  --role "Backend Engineer" \
  --location "Pune" \
  --self-rating "Python=3" \
  --self-rating "MySQL=2" \
  --self-rating "Manual Testing=3" \
  --self-rating "Git=2" \
  --college-tier "NAAC B+, Nagpur"
```

This matches the worked example shown in the interactive artifact and the
README throughout — `data/priya_resume.pdf` is included in this download.

### 8. (Optional) Run the test suite

```bash
python3 evals/eval_cases.py
```

You should see `16/16 eval cases passed`. If anything fails after you've
made changes to the code, this is what tells you what broke.

### Troubleshooting

| Problem | Likely fix |
|---|---|
| `command not found: python3` | Use `python` instead of `python3` (common on Windows), or reinstall Python and ensure "Add to PATH" was checked. |
| `ModuleNotFoundError: No module named 'pypdf'` | You skipped step 4, or your virtual environment isn't activated — re-run `pip install -r requirements.txt`. |
| `git not available in this environment` (when using `--github`) | Install git: `brew install git` (macOS), or download from [git-scm.com](https://git-scm.com/) (Windows), or `sudo apt install git` (Linux). |
| GitHub analysis returns `fetched: false` | Check the repo URL is public and correctly formatted (`https://github.com/owner/repo`), and that you have internet access. |
| `'<role>' not found in the static JD dataset` | Either pick one of the 5 curated roles (printed in the error message), or set `MARKET_SEARCH_API_KEY` for live search — see "Roles outside the curated dataset" below. |
| Output looks identical every time, ignoring my resume | Check the path you passed to `--resume` actually points to your file — a typo silently falls back to "no resume provided," which the report will say explicitly under "Evidence confidence." |

### What you get without any paid API key

Everything above works with **zero cost and zero API keys** — resume
parsing, GitHub analysis, gap scoring, the weekly plan, and check-ins all
run on deterministic logic. The only thing that changes with an
`CAREERGPS_API_KEY` (Anthropic) or `MARKET_SEARCH_API_KEY` (search
provider) is: (1) the narrative text becomes a real LLM-generated
explanation instead of a structured fallback sentence, and (2) roles
outside the 5 curated ones become searchable live instead of erroring.
Neither is required to see the system work end to end.

## Quick start (condensed)

```bash
pip install -r requirements.txt

python3 run_careergps.py \
  --name "Priya Deshmukh" \
  --resume data/priya_resume.pdf \
  --github "https://github.com/<some-user>/<some-repo>" \
  --role "Backend Engineer" \
  --location "Pune" \
  --self-rating "Python=3" \
  --self-rating "MySQL=2"
```

Add `--full-json` to see the complete evidence profile and path comparison
instead of the three-line summary.

**Note on the GitHub URL above:** the GitHub analyzer genuinely clones and
inspects whatever repo you point it at, so the exact evidence level for
"Python" will vary depending on what that repo's code actually looks like —
this is the point of the tool, not a bug. The interactive artifact demo
shown during development used a small, deliberately basic test repo
(a calculator script and a student-records script, no error handling, no
tests) to match the brief's own description of Priya's GitHub work, which is
why its Python evidence score (2/5) differs slightly from a run against an
empty or different repo (which would show 1/5 or vary). Both are correct
outputs for their respective inputs — the system has no fixed "Priya score,"
it computes one from whatever evidence it's given.

To run the eval suite (includes a real regression test for a bug caught
during development — see `evals/eval_cases.py` for the full story):

```bash
python3 evals/eval_cases.py
```

### The weekly plan and longitudinal check-ins

A normal run always includes a "This week" section, capped at 4 concrete,
verifiable tasks (never a dashboard of every unmet requirement at once):

```
=== This week ===
1. Build a small REST API with at least 2 endpoints (e.g. using FastAPI or Flask).
   Why: 'API development' is a severe gap for this role with zero/weak current evidence...
   Verify: Push working code to a public GitHub repo with a README describing what it does.
2. ...
   (5 more gap(s) exist, intentionally left off this week's list)
```

To track progress over time, save a profile and check in later:

```bash
# First run - saves a snapshot to profiles/priya.json
python3 run_careergps.py --role "Backend Engineer" --self-rating "Python=3" \
  --save-profile "priya"

# A week later - log what was actually done
python3 run_careergps.py --checkin "priya" \
  --action "Completed a DSA module|learning|DSA" \
  --action "Watched system design videos|learning|System Design"
# -> Verdict: motion without progress (learning logged, but the top severe
#    gap needs building-type evidence, not more learning)

# After actually building something
python3 run_careergps.py --checkin "priya" \
  --action "Built a small REST API with FastAPI|building|API development" \
  --new-evidence "API development"
# -> Verdict: progress (new evidence for a previously severe gap)
```

Both check-ins above are real, verified output from this codebase, not
illustrative — see `evals/eval_cases.py`'s persistence-related tests for the
automated version of the same flow.

Profile data is stored as plain JSON in `profiles/` (gitignored), one file
per `--save-profile` id, with an accumulating `check_in_history` list. This
is a deliberately simple persistence choice for a single-user local CLI
tool — see the comment block above `save_profile_snapshot()` in
`run_careergps.py` for why a database would be overengineering at this
stage, and what would need to change if this became a real multi-user
product later.

### Using a real LLM instead of stub mode

By default the reasoning layer (`reasoning/llm_client.py`) runs in stub mode —
narratives are generated deterministically from structured data rather than
through a real model call, so the pipeline is fully runnable with zero API
keys. To use a real Claude call for the honesty-calibrated narrative text:

```bash
export CAREERGPS_API_KEY="sk-ant-..."
python3 run_careergps.py ...
```

Every reasoning module calls through `llm_client.complete()`, so this is the
only environment variable that needs to change — no code edits required.

### Roles outside the curated dataset, and college-tier context

```bash
export MARKET_SEARCH_API_KEY="..."   # a serper.dev free-tier key, or swap the backend
python3 run_careergps.py --role "Data Analyst" --location "Bangalore" --self-rating "Excel=2"
```

Without `MARKET_SEARCH_API_KEY` set, only the 5 curated roles in
`market/jd_dataset.py` are available; anything else fails with a clear
error rather than guessing. With the key set, an unmatched role triggers a
real live search, and the resulting requirements (only terms literally
found in fetched search text) flow through the same gap analysis as every
curated role.

To surface the credential-bias context from the brief's Scenario 4 (only
activates for an actual tier-2/tier-3 signal — silent otherwise):

```bash
python3 run_careergps.py --role "Backend Engineer" --self-rating "Python=2" \
  --college-tier "NAAC B+, Nagpur"
```

## Architecture: what exists because of what

Per the capstone brief's own instruction — every component should be
explainable as "this exists because of this constraint, here's what breaks if
removed." This is that explanation, file by file.

```
careergps/
├── evidence/
│   ├── models.py            # shared data contracts (SkillSignal, EvidenceProfile, DivergenceFlag)
│   ├── resume_parser.py     # extracts CLAIMS from a resume - never treated as verified competence
│   ├── github_analyzer.py   # fetches and analyzes REAL code - error handling, tests, structure
│   └── reconciler.py        # evidence > resume > self-report precedence; flags divergence, never hides it
├── market/
│   ├── jd_dataset.py        # 5 real, sourced job requirement records - every claim traceable to a real posting
│   └── market_search.py     # live web-search fallback for roles outside the static dataset
├── reasoning/
│   ├── llm_client.py        # swappable LLM call - stub-safe, one env var to go live
│   ├── gap_analysis.py      # deterministic skill matching against a JD; LLM only for narrative tone
│   ├── path_engine.py       # requested path is NEVER dropped; alternates are evidence-scored, not hardcoded
│   ├── honesty_calibrator.py # the "honest without crushing agency" rule, as testable code, not just prompt text
│   ├── weekly_planner.py    # converts top severe gaps into 2-4 concrete, verifiable this-week
│   │                         # tasks, each paired with a gap-tied (not generic) AI-tool usage tip
│   └── credential_context.py # Scenario 4 - acknowledges real college-tier hiring bias, sourced, never guessed
├── tracking/
│   └── motion_vs_progress.py # distinguishes task completion from gap-closing across check-ins
├── profiles/                 # runtime-created, one JSON file per --save-profile candidate (gitignored)
├── evals/
│   └── eval_cases.py        # known-correct-outcome tests, including real caught-and-fixed bugs
├── data/
│   └── priya_resume.pdf     # test fixture matching the brief's own persona
└── run_careergps.py         # orchestrator - wires everything above into one CLI entry point,
                              # including persistence and the --checkin longitudinal flow
```

### Why evidence beats self-report, and why divergence is never discarded

The brief's Scenario 1 is explicit: self-rating and code can disagree, and
when they do, evidence has to win — but the disagreement itself is
diagnostic, not noise. `reconciler.py` enforces a fixed precedence
(GitHub code > resume claim > self-report) and produces a `DivergenceFlag`
for every skill where they disagree, with the reasoning visible, not just the
final number. Remove the divergence flagging and you've quietly rebuilt the
participation-trophy problem the brief warns against — agreeing with whatever
the candidate already believes about themselves.

### Why market data is a dataset with sources, not a generated list

The brief is explicit that this is the part most likely to be faked. Every
record in `jd_dataset.py` carries a `source_note` and a `raw_snippet` from a
real, dated job posting found via web search — not written from "what these
roles probably need." `market_search.py` exists as the fallback for roles
outside that static set, so a query about a role we haven't pre-curated
degrades to "search live and say so," never to "the model already knows this."

### Why the requested path is structurally protected from being dropped

`path_engine.py`'s `build_path_comparison()` always computes the requested
role's gap analysis first, unconditionally, and only adds alternates
afterward. There is no code path where a low match score causes the
requested role to be omitted from the output. This is a direct answer to the
brief's Scenario 2 and Scenario 5 — the system shows what's true, it doesn't
decide what the candidate should want.

### Why honesty rules are a separate, testable module

Early in development, the "honest but not discouraging" rule existed only as
prose inside two different LLM system prompts (`gap_analysis.py` and
`path_engine.py`), which had already started drifting into two slightly
different versions of the same rule. `honesty_calibrator.py` pulls this into
one shared constant plus a deterministic regex-based safety check
(`check_narrative()`) that runs on every narrative — LLM-backed or stub —
and blocks known failure patterns (false "this is impossible" discouragement,
hollow "you're doing great" positivity over a real gap) before they ship.

### Why motion and progress are tracked separately

The brief's Scenario 3: completing a DSA module is not the same as closing a
database-management gap. `motion_vs_progress.py` tags every gap with the
action type that would actually close it (learning vs. building vs.
applying), and a check-in is only counted as "progress" if either new
evidence shows up for a severe gap, or the logged action directly targets the
type the top-priority gap needs. Pure activity volume, with no mapping to the
highest-priority gap, is explicitly labeled "motion without progress" — see
the module's own `__main__` block for a worked two-check-in example matching
the brief's scenario almost exactly.

### Why a separate weekly planner, not just a longer narrative

The brief states almost verbatim that Priya doesn't need a dashboard, she
needs "here is what to do this week." A narrative describing gaps is still
information, not a plan. `weekly_planner.py` exists to convert the highest-
priority severe gaps into 2-4 concrete, capped tasks, each with an explicit
verification step — and explicitly does NOT use an LLM to decide which gaps
become tasks (that's deterministic, same matching-vs-judgment split as
`gap_analysis.py`), only to optionally polish phrasing. Remove this module
and the system regresses to giving Priya an accurate diagnosis with no
prescription, which is exactly the gap a first external review of this
project correctly identified.

### Why each task carries a gap-tied learning suggestion, not a tool list

A natural-feeling extension is "recommend AI tools like Claude or
NotebookLM that could help her learn faster." The wrong version of that
idea is a standalone directory of tools — that's exactly the unanchored,
context-free advice pattern the brief's "What Exists Today" section
criticizes about YouTube and coaching institutes: a recommendation that
doesn't know Priya's specific gap is no better than a generic video.
`LEARNING_AID_TEMPLATE` in `weekly_planner.py` is keyed by **action type**
(building vs. learning vs. applying), not by tool name, and only ever
attaches to a specific task for a specific gap — "paste your error message
into Claude and ask for the root cause" for a building-type gap is a
specific, checkable habit; "use Claude" is not. `eval_case_learning_aid_differs_by_action_type`
exists specifically to catch a regression where this degrades back into
generic, undifferentiated advice.

### Why persistence is a flat JSON file, not a database

`run_careergps.py`'s `save_profile_snapshot()` / `load_profile_snapshot()` /
`run_checkin()` functions exist because the brief's longitudinal requirement
(Scenario 3) can't be demonstrated from a single run — "motion without
progress" is inherently a comparison across at least two points in time.
Before this was wired in, `motion_vs_progress.py` was a correct, tested
module that the orchestrator never actually called - a real gap, also
caught by external review. The fix deliberately uses the simplest possible
persistence (one JSON file per profile id, sanitized against path
traversal) rather than a database, consistent with the brief's own
instruction not to overengineer; see the comment block above
`save_profile_snapshot()` for what would need to change if this became a
real multi-user product.

## A real limitation, documented rather than hidden

The evidence layer can only see what is written down or coded. In testing,
Priya's own resume (built to match the brief's persona) does not explicitly
list "communication" or "technical writing" as skills, even though her
internship plausibly involved both. The system correctly reports "no
evidence" for the Developer Relations and Technical Writer paths as a result
— it does not infer unwritten strengths. This is the right behavior for an
evidence-grounded system, but it means the product itself should tell users
explicitly: list everything, including soft skills, or the system cannot see
it. This is a known, intentional limitation, not a bug.

**Tied gap scores with zero evidence:** if a candidate provides no resume,
no GitHub repo, and no self-ratings, every role in the dataset correctly
computes a gap score of 1.00 (maximum possible gap, since there is no
evidence for anything). In this all-tied case, which alternate appears first
is just dataset iteration order, not a meaningful ranking — this is expected
behavior given genuinely empty input, not a bug. The readiness label
("not yet competitive") is still accurate either way.

## A real bug, found and fixed during development

`gap_analysis.py`'s skill matcher originally used raw substring containment
to compare evidence skills against JD requirement phrases. This caused a
single-character skill like "C" (a real entry on the test resume) to falsely
"match" inside unrelated phrases like "scalable backend applications" (which
contains the letter c), silently lowering computed gap scores. It was caught
by comparing two outputs of the same system that should have agreed and
didn't — see `evals/eval_cases.py` for the full failure → root cause → fix →
regression-test writeup, and `gap_analysis.py`'s `_fuzzy_skill_match()`
docstring for the corrected implementation.

## Pre-submission hardening pass

Before treating this as demo-ready, every module was stress-tested against
malformed input, boundary conditions, and a few adversarial cases. This
found and fixed five additional real bugs, each now covered by a permanent
regression test in `evals/eval_cases.py`:

1. **GitHub URL parser accepted shell-metacharacter-laden strings** — e.g.
   `repo$(whoami)` and a shellshock-style payload both parsed into a valid
   `(owner, repo)` tuple. Not actually exploitable (the subprocess call uses
   list-form args, never `shell=True`), but a malformed value reaching a
   constructed clone URL was the wrong behavior regardless. Fixed by
   validating against GitHub's actual documented username/repo character
   rules (alphanumeric + hyphen for owners, no consecutive hyphens, 39-char
   limit; alphanumeric + hyphen/underscore/dot for repo names, 100-char cap).

2. **CLI crashed with a raw traceback on bad input** — an unknown `--role`
   or a non-numeric `--self-rating` value produced a Python stack trace
   instead of a clean error message. Fixed with explicit validation and
   `sys.exit(1)` on the small set of expected failure modes.

3. **Malformed `--self-rating` entries failed silently** — `--self-rating
   "Python"` (no `=`) was silently dropped with no feedback, making it look
   like the run succeeded with the intended input when it hadn't. Fixed to
   print an explicit warning to stderr for every malformed or out-of-range
   rating, naming exactly what was ignored and why.

4. **`max_alternates=0` returned one alternate, not zero** — an off-by-one
   in `path_engine.py` checked the limit *after* appending to the list
   instead of before, so the boundary case silently produced one too many
   results.

5. **Motion tracker mislabeled "no severe gaps" as "motion without
   progress"** — when no severe gaps were passed in, the tracker fell
   through to the same verdict used for genuinely wasted effort, which is a
   meaningfully different and more pessimistic claim than "nothing urgent
   to measure against." Given its own verdict category.

6. **Empty/whitespace LLM narratives shipped as-is** — `honesty_calibrator`'s
   `calibrate_or_fallback()` only checked for banned phrases, so a
   completely empty model response technically "passed" (no banned phrases
   in nothing) and would have been shown to the user as the assessment.
   Fixed with an explicit emptiness guard ahead of the phrase check.

7. **`CAREERGPS_API_KEY=""` was treated as "set"** — a blank environment
   variable (a common `.env` misconfiguration) caused the client to attempt
   a real API call with an empty key, failing with a confusing,
   unrelated-looking error instead of cleanly staying in stub mode. Fixed
   to treat empty/whitespace-only values the same as unset.

### A second pass: closing real functional gaps, not just bugs

An external review (a different model, asked to critique this project)
correctly identified two functional gaps that the bug-hardening pass above
didn't touch — the system had no concrete "this week" output and
`motion_vs_progress.py` existed but was never called by the orchestrator.
Both are now actually built, wired in, and tested (not just claimed):
`reasoning/weekly_planner.py` and the `--save-profile` / `--checkin` flow in
`run_careergps.py`. The two real, end-to-end check-ins shown in the
"weekly plan and longitudinal check-ins" section above are genuine output
from running this exact codebase, verified the same way as everything else
in this document — by running it and reading the result, not by trusting a
changelog. Four new regression tests cover this work in
`evals/eval_cases.py`: task capping, no-busywork-on-zero-gaps, the
check-in-without-a-saved-profile error path, and path-traversal safety on
the new profile-id-to-filename logic.

### A third pass: a self-audit against every scenario in the brief

Before building anything further, every named scenario in the brief
(Scenarios 1-5, resilience, output design) was checked directly against
the running code, not assumed from memory of having built it. This found
two more real gaps:

- **Scenario 4 (credential bias) had zero implementation.** Nothing in the
  codebase acknowledged that candidates from non-tier-1 colleges face real,
  documented lower callback rates at large brand-name companies. Fixed
  with `reasoning/credential_context.py`, which only activates on an
  explicit tier-2/3 signal (never guesses tier from a college name), states
  the pattern factually and sourced (real search results on Indian tech
  hiring, not assumption), and pairs it with the same kind of concrete,
  verifiable signal-amplification actions used everywhere else in this
  system — never implying the bias doesn't exist, never implying it's a
  permanent wall, consistent with the honesty rules in
  `honesty_calibrator.py`, which the credential note is itself checked
  against in `evals/eval_cases.py`.

- **`market/market_search.py` was tested standalone but never actually
  called by `run_careergps.py`.** A role outside the 5-role static dataset
  hit a hard error, not the resilient live-search fallback the module was
  built for. Fixed by wiring `search_market_data()` into `run_pipeline()`:
  an unmatched role now triggers a real live search attempt, and on
  success a `JDRecord` is constructed directly from the fetched
  requirement terms (never invented) and flows through the same gap
  analysis and weekly planner as every curated role. `path_engine.py`
  gained an `extra_jd` parameter for this purpose, keeping search logic
  entirely out of the path-scoring code. See `market/market_search.py`'s
  `default_search_fn` for the pluggable search backend (Serper.dev by
  default, swappable, requires `MARKET_SEARCH_API_KEY`) — with no key set,
  this fails cleanly with an informative error rather than crashing or
  fabricating requirements.

Both fixes are covered by new regression tests: `credential_context_silent_when_irrelevant`,
`credential_context_activates_and_passes_honesty`,
`live_search_integration_constructs_real_jd`, and
`live_search_no_key_fails_cleanly`.

Confirmed clean during this pass, not just assumed:

- **No shell injection path** — `subprocess.run()` for git clone uses
  list-form arguments, never `shell=True`; combined with bug #1's fix,
  there is no way attacker-controlled input reaches a shell.
- **No prompt-injection path from resume content** — neither
  `gap_analysis.py` nor `path_engine.py` ever pass raw resume text into an
  LLM prompt; both build prompts exclusively from already-structured,
  already-computed data (skill names, severities, numeric scores). Verified
  by grep, not assumed.
- **No arbitrary file read via `--resume`** — pypdf rejects non-PDF content
  at the structural level, so pointing `--resume` at e.g. `/etc/passwd`
  fails cleanly with no content extracted.
- **No path traversal via `--save-profile` / `--checkin` profile ids** —
  `_profile_path()` strips every character outside `[A-Za-z0-9_-]` before
  building a path, verified against `../../etc/passwd`-style inputs in
  multiple forms; all resolve safely inside `profiles/` or are rejected.
- **No temp-directory leaks** — `github_analyzer.py`'s cloned repo directory
  is removed via a `finally` block on both the success and failure paths;
  verified directly by checking `/tmp` before and after multiple runs,
  including failed clones.
- **No resource exhaustion from large inputs** — a 200-page synthetic resume
  parses in well under half a second; GitHub analysis is capped at 60 files
  and a 60-second clone timeout.

A note on scope: this is a local CLI research/demo tool, not a deployed
multi-user service, so traditional authentication/session concerns
(login, tokens, per-user authorization) don't apply yet. The hardening
above targets the risks that are actually live at this stage — malformed
input, injection surfaces, and silent failure modes — rather than adding
auth infrastructure the brief doesn't call for. The brief is explicit on
this point: *"do not overengineer... the smallest brain that lets an agent
do real work beats an elegant platform that never touches a real
company."*
