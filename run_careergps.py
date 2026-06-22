"""
CareerGPS orchestrator.

This is the single entry point the rest of the system has been built
toward - it wires evidence extraction, gap analysis, path comparison, and
(optionally) tracking into one callable flow, mirroring the three things
Priya actually needs per the brief: where am I, where could I go, what do
I do this week.

Deliberately thin: this file contains almost no logic of its own. Every
real decision (evidence reconciliation rules, gap severity, honesty
constraints, path scoring) lives in its own module with its own tests.
The orchestrator's only job is sequencing and graceful degradation - if
one stage fails, later stages still run on whatever's available, per the
brief's resilience requirement.
"""

import sys
import json
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "evidence"))
sys.path.insert(0, str(ROOT / "market"))
sys.path.insert(0, str(ROOT / "reasoning"))
sys.path.insert(0, str(ROOT / "tracking"))

from resume_parser import parse_resume
from github_analyzer import analyze_github_repo
from reconciler import reconcile
from models import SelfReport, ResumeEvidence, GitHubEvidence
from path_engine import build_path_comparison
from jd_dataset import all_roles, JDRecord
from weekly_planner import build_weekly_plan
from motion_vs_progress import analyze_checkin, CheckIn
from credential_context import assess_credential_context
from market_search import search_market_data, default_search_fn

PROFILES_DIR = ROOT / "profiles"


@dataclass
class CareerGPSReport:
    candidate_name: str
    evidence_confidence: float
    missing_sources: list
    divergence_count: int
    requested_role: str
    requested_readiness: str
    requested_gap_score: float
    top_alternate_role: Optional[str]
    top_alternate_gap_score: Optional[float]
    framing_narrative: str
    weekly_plan: dict
    credential_context: dict
    full_evidence_profile: dict
    full_path_comparison: dict

    def to_json(self):
        return json.dumps(asdict(self), indent=2, default=str)

    def summary(self) -> str:
        """The three-things-only view per the brief's output design constraint."""
        lines = [
            f"=== Where {self.candidate_name} stands ===",
            f"Evidence confidence: {self.evidence_confidence} "
            f"({'some sources missing - ' + ', '.join(self.missing_sources) if self.missing_sources else 'all sources available'})",
            f"{self.divergence_count} skill(s) where self-rating and evidence disagree.",
            "",
            f"=== Where {self.candidate_name} could go ===",
            f"Requested: {self.requested_role} -> {self.requested_readiness} "
            f"(gap score {self.requested_gap_score:.2f})",
        ]
        if self.top_alternate_role:
            lines.append(
                f"Closest alternate: {self.top_alternate_role} "
                f"(gap score {self.top_alternate_gap_score:.2f})"
            )
        lines += ["", "=== Framing ===", self.framing_narrative]

        if self.credential_context.get("applies"):
            lines += ["", "=== A note on college tier ==="]
            lines.append(self.credential_context["factual_note"])
            lines.append("")
            lines.append("What measurably helps:")
            for a in self.credential_context["amplification_actions"]:
                lines.append(f"- {a}")

        tasks = self.weekly_plan.get("tasks", [])
        lines += ["", f"=== This week ==="]
        if tasks:
            for i, t in enumerate(tasks, 1):
                lines.append(f"{i}. {t['task']}")
                lines.append(f"   Why: {t['why']}")
                lines.append(f"   Verify: {t['verification']}")
                lines.append(f"   Learn faster: {t['learning_aid']}")
            skipped = self.weekly_plan.get("skipped_gap_count", 0)
            if skipped > 0:
                lines.append(f"   ({skipped} more gap(s) exist, intentionally left off this week's list)")
        else:
            lines.append("No severe or moderate gaps found - nothing urgent to assign this week.")
        return "\n".join(lines)


def run_pipeline(
    name: str,
    resume_pdf_path: Optional[str],
    github_repo_url: Optional[str],
    self_ratings: dict,
    target_role: str,
    target_location: str = "",
    college_tier: Optional[str] = None,
) -> CareerGPSReport:
    """
    Main pipeline entry point. Each stage degrades independently:
      - missing/bad resume -> ResumeEvidence(fetched=False), pipeline continues
      - missing/bad github -> GitHubEvidence(fetched=False), pipeline continues
      - target_role not in static JD dataset -> raises ValueError early,
        since there is nothing meaningful to compute without a role to compare against
    """
    if resume_pdf_path:
        resume_evidence = parse_resume(resume_pdf_path)
    else:
        resume_evidence = ResumeEvidence(raw_text="", fetched=False, error="No resume provided.")

    if github_repo_url:
        github_evidence = analyze_github_repo(github_repo_url)
    else:
        github_evidence = GitHubEvidence(repo_url="", fetched=False, error="No GitHub repo provided.")

    self_report = SelfReport(
        ratings=self_ratings, target_role=target_role, target_location=target_location,
    )

    profile = reconcile(self_report, resume_evidence, github_evidence, name=name)

    matching_roles = [r for r in all_roles() if target_role.lower() in r.lower()]
    extra_jd = None

    if not matching_roles:
        # Role isn't in the curated static dataset - attempt a live search
        # fallback rather than failing immediately. This is the resilience
        # path market_search.py was built for but, until now, never
        # actually wired into the orchestrator.
        live_result = search_market_data(target_role, target_location, default_search_fn)

        if not live_result.found or live_result.confidence == "none":
            raise ValueError(
                f"'{target_role}' not found in the static JD dataset, and live search "
                f"could not find market data for it either ({live_result.note}). "
                f"Available roles in the static dataset: {all_roles()}."
            )

        if live_result.confidence == "low":
            print(
                f"WARNING: live search found only thin data for '{target_role}' in "
                f"'{target_location}' ({live_result.note}). Proceeding, but treat the "
                f"resulting gap analysis with real caution - this is not as solid as "
                f"the curated roles.",
                file=sys.stderr,
            )

        # Construct a real JDRecord from the live search results - every
        # required_skill here is a literal term found in fetched search
        # result text (see market_search.extract_requirements_from_text),
        # never invented, same evidentiary bar as the static dataset.
        extra_jd = JDRecord(
            role=target_role,
            location=target_location or "unspecified",
            seniority="unknown",  # live search doesn't reliably determine this
            required_skills=live_result.requirement_snippets,
            required_experience="unknown - derived from live search, not a curated posting",
            source_note=f"Live search fallback, confidence={live_result.confidence}: {live_result.note}",
            raw_snippet=f"Source URLs: {', '.join(live_result.source_urls[:3])}",
        )

    comparison = build_path_comparison(profile, target_role, max_alternates=2, extra_jd=extra_jd)

    top_alt = comparison.alternate_paths[0] if comparison.alternate_paths else None

    weekly_plan = build_weekly_plan(comparison.requested_path.gap_result)
    cred_context = assess_credential_context(college_tier)

    return CareerGPSReport(
        candidate_name=name,
        evidence_confidence=profile.evidence_confidence,
        missing_sources=profile.missing_sources,
        divergence_count=len(profile.divergences),
        requested_role=comparison.requested_path.role,
        requested_readiness=comparison.requested_path.gap_result.overall_readiness,
        requested_gap_score=comparison.requested_path.gap_score,
        top_alternate_role=top_alt.role if top_alt else None,
        top_alternate_gap_score=top_alt.gap_score if top_alt else None,
        framing_narrative=comparison.framing_narrative,
        weekly_plan=json.loads(weekly_plan.to_json()),
        credential_context=asdict(cred_context),
        full_evidence_profile=json.loads(profile.to_json()),
        full_path_comparison=json.loads(comparison.to_json()),
    )


# ============================================================
# PERSISTENCE - simple JSON-file-per-candidate, enabling check-ins
# ============================================================
#
# Why JSON-on-disk and not a database: this is a local CLI tool used by
# one person at a time, run from the command line, for a capstone
# timeline. A database would be real overengineering for what is
# fundamentally "remember the last report so the next run can compare
# against it." If this becomes a real multi-user product later, this is
# the file to replace - everything else in the pipeline is unaffected,
# since persistence is intentionally isolated here rather than threaded
# through evidence/market/reasoning.

def _profile_path(profile_id: str) -> Path:
    safe_id = "".join(c for c in profile_id if c.isalnum() or c in "-_").strip()
    if not safe_id:
        raise ValueError(f"'{profile_id}' is not a usable profile id after sanitization.")
    return PROFILES_DIR / f"{safe_id}.json"


def save_profile_snapshot(profile_id: str, report: CareerGPSReport, check_in_history: list[dict] | None = None) -> Path:
    """
    Saves the report plus an accumulating check-in history list. Each
    call appends to history rather than overwriting it, so multiple
    check-ins build up over time - this is what makes longitudinal
    tracking possible across separate CLI invocations on different days.
    """
    PROFILES_DIR.mkdir(parents=True, exist_ok=True)
    path = _profile_path(profile_id)

    existing_history = []
    if path.exists():
        try:
            existing_data = json.loads(path.read_text())
            existing_history = existing_data.get("check_in_history", [])
        except (json.JSONDecodeError, OSError):
            pass  # corrupted/unreadable existing file - start fresh rather than crash

    data = {
        "profile_id": profile_id,
        "latest_report": json.loads(report.to_json()),
        "check_in_history": existing_history + (check_in_history or []),
    }
    path.write_text(json.dumps(data, indent=2, default=str))
    return path


def load_profile_snapshot(profile_id: str) -> Optional[dict]:
    path = _profile_path(profile_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError) as e:
        print(f"WARNING: profile file for '{profile_id}' exists but could not be read ({e}). "
              f"Treating as no prior history.", file=sys.stderr)
        return None


def run_checkin(
    profile_id: str,
    actions_taken: list[dict],
    new_evidence_skills: list[str],
    period_label: str = "this period",
) -> dict:
    """
    Loads the most recent saved report for profile_id, pulls its severe
    gaps, and runs analyze_checkin against the new actions. Returns a
    dict with both the check-in verdict and the loaded prior context, so
    the CLI can show "here's what changed since last time."

    Raises ValueError if no saved profile exists - a check-in needs
    something to check in AGAINST, so this is a real, expected failure
    mode (user ran --checkin before ever running a normal report), not
    an edge case to silently paper over.
    """
    snapshot = load_profile_snapshot(profile_id)
    if snapshot is None:
        raise ValueError(
            f"No saved profile found for '{profile_id}'. Run a normal report first with "
            f"--save-profile '{profile_id}' before using --checkin."
        )

    severe_gaps = [
        g["skill"] for g in snapshot["latest_report"]["full_path_comparison"]["requested_path"]["gap_result"]["gaps"]
        if g["gap_severity"] == "severe"
    ]

    check_in = CheckIn(
        check_in_date=period_label,
        actions_taken=actions_taken,
        new_evidence_skills=new_evidence_skills,
    )
    result = analyze_checkin(check_in, severe_gaps, period_label=period_label)
    result_dict = json.loads(result.to_json())

    save_profile_snapshot(profile_id, _report_from_dict(snapshot["latest_report"]), check_in_history=[result_dict])

    return {
        "check_in_result": result_dict,
        "prior_readiness": snapshot["latest_report"]["requested_readiness"],
        "total_check_ins": len(snapshot["check_in_history"]) + 1,
    }


def _report_from_dict(d: dict) -> CareerGPSReport:
    """Reconstructs a CareerGPSReport from its saved JSON form, for re-saving after a check-in."""
    return CareerGPSReport(**{k: d[k] for k in CareerGPSReport.__dataclass_fields__})


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run the CareerGPS pipeline end to end.")
    parser.add_argument("--name", default="Candidate")
    parser.add_argument("--resume", help="Path to resume PDF")
    parser.add_argument("--github", help="GitHub repo URL")
    parser.add_argument("--role", help="Target role, e.g. 'Backend Engineer' (required unless --checkin)")
    parser.add_argument("--location", default="")
    parser.add_argument(
        "--college-tier", default=None,
        help="Optional, e.g. 'tier-2', 'tier-3', 'NAAC B+'. Only adds context if a "
             "lower-tier signal is detected; silent otherwise.",
    )
    parser.add_argument(
        "--self-rating", action="append", default=[],
        help="Format: 'Skill=Level' e.g. --self-rating 'Python=3' (repeatable)",
    )
    parser.add_argument("--full-json", action="store_true", help="Print full JSON instead of summary")
    parser.add_argument(
        "--save-profile", metavar="PROFILE_ID",
        help="Save this run's report to profiles/PROFILE_ID.json for future check-ins",
    )
    parser.add_argument(
        "--checkin", metavar="PROFILE_ID",
        help="Run a check-in against a previously saved profile instead of a full report",
    )
    parser.add_argument(
        "--action", action="append", default=[],
        help="For --checkin: format 'description|action_type|related_skill' (repeatable). "
             "action_type must be learning, building, or applying.",
    )
    parser.add_argument(
        "--new-evidence", action="append", default=[],
        help="For --checkin: a skill name with new evidence since last check-in (repeatable).",
    )
    args = parser.parse_args()

    if args.checkin:
        actions = []
        for item in args.action:
            parts = item.split("|")
            if len(parts) != 3:
                print(
                    f"WARNING: ignoring '--action {item}' - expected format "
                    f"'description|action_type|related_skill'.", file=sys.stderr,
                )
                continue
            description, action_type, related_skill = (p.strip() for p in parts)
            if action_type not in ("learning", "building", "applying"):
                print(
                    f"WARNING: ignoring '--action {item}' - action_type must be "
                    f"'learning', 'building', or 'applying', got '{action_type}'.", file=sys.stderr,
                )
                continue
            actions.append({
                "description": description, "action_type": action_type,
                "related_skill": related_skill or None,
            })

        try:
            result = run_checkin(
                profile_id=args.checkin,
                actions_taken=actions,
                new_evidence_skills=args.new_evidence,
            )
        except ValueError as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)

        if args.full_json:
            print(json.dumps(result, indent=2, default=str))
        else:
            cr = result["check_in_result"]
            print(f"=== Check-in for '{args.checkin}' (check-in #{result['total_check_ins']}) ===")
            print(f"Verdict: {cr['verdict']}")
            print(cr["explanation"])
        sys.exit(0)

    if not args.role:
        print("Error: --role is required unless using --checkin.", file=sys.stderr)
        sys.exit(1)

    ratings = {}
    for item in args.self_rating:
        if "=" not in item:
            print(
                f"WARNING: ignoring '--self-rating {item}' - expected format is "
                f"'SkillName=Level' (e.g. 'Python=3'). This rating was NOT recorded.",
                file=sys.stderr,
            )
            continue
        k, v = item.split("=", 1)
        skill_name = k.strip()
        if not skill_name:
            print(f"WARNING: ignoring '--self-rating {item}' - empty skill name.", file=sys.stderr)
            continue
        try:
            level = int(v.strip())
        except ValueError:
            print(
                f"WARNING: ignoring '--self-rating {item}' - '{v.strip()}' is not a number. "
                f"Levels must be integers 0-5.",
                file=sys.stderr,
            )
            continue
        if not (0 <= level <= 5):
            print(
                f"WARNING: ignoring '--self-rating {item}' - level must be 0-5, got {level}.",
                file=sys.stderr,
            )
            continue
        ratings[skill_name] = level

    try:
        report = run_pipeline(
            name=args.name,
            resume_pdf_path=args.resume,
            github_repo_url=args.github,
            self_ratings=ratings,
            target_role=args.role,
            target_location=args.location,
            college_tier=args.college_tier,
        )
    except ValueError as e:
        # run_pipeline raises ValueError for a small set of known,
        # expected user-input problems (e.g. role not in the JD dataset)
        # - these get a clean one-line message, not a stack trace, since
        # this is the most likely real input mistake a user will hit.
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.save_profile:
        saved_path = save_profile_snapshot(args.save_profile, report)
        print(f"(Profile saved to {saved_path} - use --checkin '{args.save_profile}' later)", file=sys.stderr)

    if args.full_json:
        print(report.to_json())
    else:
        print(report.summary())
