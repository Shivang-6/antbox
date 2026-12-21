from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import duckdb

from app.eligibility.storage import load_candidates
from app.extraction.checks import (
    cgpa_resume_vs_form,
    empty_or_broken,
    link_ownership,
    template_leakage,
)
from app.extraction.models import Candidate, Issue, ResumeProfile
from app.extraction.parser import parse_resume
from app.extraction.queue import write_review_queue


def _candidate_models(candidates_csv: Path) -> list[Candidate]:
    conn: Any = duckdb.connect(":memory:")
    try:
        load_candidates(conn, candidates_csv)
        rows = conn.execute(
            """
            SELECT candidate_id, name, university, program, batch, cgpa, city,
                   available_from, role_preferences, email
            FROM candidates
            ORDER BY candidate_id
            """
        ).fetchall()
        fields = (
            "candidate_id",
            "name",
            "university",
            "program",
            "batch",
            "cgpa",
            "city",
            "available_from",
            "role_preferences",
            "email",
        )
        return [
            Candidate.model_validate(dict(zip(fields, row, strict=True)))
            for row in rows
        ]
    finally:
        conn.close()


def run_all(
    candidates_csv: str | Path, resumes_dir: str | Path
) -> tuple[list[ResumeProfile], list[ResumeProfile]]:
    candidates_path = Path(candidates_csv)
    resume_root = Path(resumes_dir)
    profiles: list[ResumeProfile] = []
    issue_counts: Counter[str] = Counter()
    injection_count = 0

    for candidate in _candidate_models(candidates_path):
        resume_path = resume_root / f"{candidate.candidate_id}.txt"
        if resume_path.is_file():
            with resume_path.open("r", encoding="utf-8", newline="") as file:
                text = file.read()
        else:
            text = ""

        profile = parse_resume(text, candidate)
        issues: list[Issue] = []
        empty_issue = empty_or_broken(text)
        if empty_issue:
            issues.append(empty_issue)
        cgpa_issue = cgpa_resume_vs_form(profile, candidate)
        if cgpa_issue:
            issues.append(cgpa_issue)
        issues.extend(link_ownership(profile, candidate))
        issues.extend(template_leakage(text, candidate))

        for issue in issues:
            profile.review_reasons.append(f"{issue.code}: {issue.message}")
            issue_counts[issue.code] += 1
        profile.review_reasons = sorted(set(profile.review_reasons))
        profiles.append(profile)
        injection_count += bool(profile.injection_flags)

    profiles.sort(key=lambda profile: profile.candidate_id)
    review_queue = write_review_queue(
        profiles, candidates_path.parent / "review_queue.jsonl"
    )
    print(
        "Extraction summary: "
        f"candidates={len(profiles)} "
        f"review_queue={len(review_queue)} "
        f"issues={sum(issue_counts.values())} "
        f"injection_flags={injection_count}"
    )
    for code, count in sorted(issue_counts.items()):
        print(f"{code}={count}")
    return profiles, review_queue
