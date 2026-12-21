from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from app.eligibility.rules import apply_hard_filters
from app.llm import LLM
from app.models import ClarificationRequest, ParsedRequirement, ShortlistEntry
from app.shortlist.ranking import rank_candidates
from app.tracing import TraceRecorder


def clarify(requirement: ParsedRequirement) -> ClarificationRequest:
    if requirement.contradiction_flags:
        question = (
            "The requirement contains "
            + ", ".join(requirement.contradiction_flags)
            + "; which constraint should take precedence?"
        )
    else:
        missing = []
        if requirement.batch is None:
            missing.append("the required batch")
        if requirement.cgpa_cutoff is None:
            missing.append("the CGPA cutoff or confirmation that there is none")
        if requirement.location is None:
            missing.append("whether the role is remote or on-site")
        elif requirement.location == "on-site" and not requirement.allowed_cities:
            missing.append("the on-site city")
        if requirement.start_date is None:
            missing.append("the latest acceptable start date")
        question = "Could you clarify " + ", ".join(missing) + "?"
    return ClarificationRequest(question=question)


def shortlist_candidates(
    requirement: ParsedRequirement,
    conn: Any,
    *,
    llm: LLM | None = None,
    data_root: str | Path | None = None,
    trace: TraceRecorder | None = None,
) -> list[ShortlistEntry]:
    started = time.perf_counter()
    try:
        eligible_ids = apply_hard_filters(requirement, conn)
    finally:
        if trace is not None:
            trace.record(
                step="eligibility",
                tool="DuckDB",
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
    return rank_candidates(
        eligible_ids,
        requirement,
        llm=llm,
        data_root=data_root,
        trace=trace,
    )
