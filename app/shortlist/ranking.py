from __future__ import annotations

import csv
import json
import re
import time
from pathlib import Path
from typing import Any

from app.eligibility.storage import project_data_root
from app.extraction.checks import injection_scan
from app.llm import LLM, get_llm
from app.models import (
    GroundingError,
    ParsedRequirement,
    Reason,
    ShortlistEntry,
)
from app.prompts_loader import load_prompt
from app.tracing import TraceRecorder


def _normalized_skills(skills: list[str]) -> list[tuple[str, str]]:
    return [(skill, skill.casefold()) for skill in skills if skill.strip()]


def _resume_lines(resume_path: Path) -> tuple[list[tuple[int, str]], bool]:
    if not resume_path.is_file():
        return [], False
    with resume_path.open("r", encoding="utf-8", newline="") as file:
        text = file.read()
    sections: set[str] = set()
    offsets: list[tuple[int, str]] = []
    injection_detected = False
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        start = offset
        offset += len(raw_line)
        stripped = line.strip()
        if not stripped:
            continue
        if injection_scan(stripped):
            injection_detected = True
            continue
        heading = re.sub(r"[^a-z ]", "", stripped.casefold()).strip()
        if heading in {
            "projects",
            "experience",
            "work experience",
            "internships",
            "internship",
            "professional experience",
        }:
            sections.add(heading)
            continue
        if heading in {"skills", "education", "contact", "summary"}:
            sections.discard("projects")
            sections.discard("experience")
            sections.discard("work experience")
            sections.discard("internships")
            sections.discard("internship")
            sections.discard("professional experience")
            continue
        if sections:
            left = len(line) - len(line.lstrip())
            right = len(line.rstrip())
            if left < right:
                offsets.append((start + left, line[left:right]))
    return offsets, injection_detected


def _find_evidence(
    candidate_id: str,
    requirement: ParsedRequirement,
    data_root: Path,
    sprint_notes: dict[str, tuple[float, str]],
    trace: TraceRecorder | None = None,
) -> list[dict[str, object]]:
    must_skills = _normalized_skills(requirement.must_have_skills)
    nice_skills = _normalized_skills(requirement.nice_to_have)
    found: list[dict[str, object]] = []

    resume_path = data_root / "resumes" / f"{candidate_id}.txt"
    resume_lines, injection_detected = _resume_lines(resume_path)
    if injection_detected and trace is not None:
        trace.record(step="injection_detected", tool="resume_input_scanner")
    for offset, line in resume_lines:
        lowered = line.casefold()
        matched_must = [
            original
            for original, normalized in must_skills
            if re.search(rf"(?<!\w){re.escape(normalized)}(?!\w)", lowered)
        ]
        matched_nice = [
            original
            for original, normalized in nice_skills
            if re.search(rf"(?<!\w){re.escape(normalized)}(?!\w)", lowered)
        ]
        if matched_must or matched_nice:
            found.append(
                {
                    "evidence_id": f"resume-{len(found)}",
                    "source": "resume",
                    "char_start": offset,
                    "char_end": offset + len(line),
                    "span_text": line,
                    "matched_must_have": matched_must,
                    "matched_nice_to_have": matched_nice,
                }
            )

    sprint = sprint_notes.get(candidate_id)
    if sprint:
        score, note = sprint
        found.append(
            {
                "evidence_id": f"sprint-{candidate_id}",
                "source": "sprint",
                "char_start": 0,
                "char_end": len(note),
                "span_text": note,
                "matched_must_have": [],
                "matched_nice_to_have": [],
                "sprint_score": score,
            }
        )
    return found


def _load_sprint_notes(data_root: Path) -> dict[str, tuple[float, str]]:
    path = data_root / "sprints.csv"
    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        required = {"candidate_id", "score", "reviewer_note"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError(f"{path} is missing sprint columns")
        return {
            row["candidate_id"]: (float(row["score"]), row["reviewer_note"])
            for row in reader
        }


def _candidate_ids(data_root: Path, eligible_ids: list[str]) -> list[str]:
    path = data_root / "candidates.csv"
    if not path.is_file():
        raise FileNotFoundError(f"Candidate data file not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        known_ids = {row["candidate_id"] for row in csv.DictReader(file)}
    unknown = sorted(set(eligible_ids) - known_ids)
    if unknown:
        raise ValueError(f"Unknown eligible candidate ids: {', '.join(unknown)}")
    return sorted(set(eligible_ids))


def _reason_for(
    candidate_id: str, reason_data: dict[str, Any], evidence: dict[str, Any]
) -> Reason:
    if reason_data.get("evidence_id") != evidence.get("evidence_id"):
        raise ValueError(f"LLM selected unknown evidence for {candidate_id}")
    return Reason(
        claim=str(reason_data["claim"]),
        source=evidence["source"],
        char_start=evidence["char_start"],
        char_end=evidence["char_end"],
        span_text=evidence["span_text"],
    )


def rank_candidates(
    eligible_ids: list[str],
    requirement: ParsedRequirement,
    *,
    llm: LLM | None = None,
    data_root: str | Path | None = None,
    trace: TraceRecorder | None = None,
) -> list[ShortlistEntry]:
    if not eligible_ids:
        return []

    root = Path(data_root) if data_root is not None else project_data_root()
    candidate_ids = _candidate_ids(root, eligible_ids)
    sprint_notes = _load_sprint_notes(root)
    candidates: list[dict[str, object]] = []
    evidence_index: dict[str, dict[str, dict[str, object]]] = {}
    for candidate_id in candidate_ids:
        evidence = _find_evidence(
            candidate_id, requirement, root, sprint_notes, trace
        )
        evidence_index[candidate_id] = {
            str(item["evidence_id"]): item for item in evidence
        }
        candidates.append(
            {
                "candidate_id": candidate_id,
                "evidence": evidence,
                "sprint_score": sprint_notes.get(candidate_id, (None, ""))[0],
            }
        )

    variables: dict[str, object] = {
        "must_have_skills": requirement.must_have_skills,
        "nice_to_have": requirement.nice_to_have,
        "candidates": candidates,
    }
    load_prompt("shortlist_scoring", 1, variables)
    selected_llm = llm or get_llm()
    started = time.perf_counter()
    response = None
    try:
        response = selected_llm.complete("shortlist_scoring", variables)
    finally:
        if trace is not None:
            trace.record(
                step="candidate_scoring",
                tool=type(selected_llm).__name__,
                latency_ms=round((time.perf_counter() - started) * 1000),
                input_tokens=response.input_tokens if response else 0,
                output_tokens=response.output_tokens if response else 0,
                cost=response.cost if response else 0,
            )
    if response is None:
        raise RuntimeError("LLM completion returned without a response")

    try:
        payload = json.loads(response.content)
        scored_candidates = payload["candidates"]
    except (json.JSONDecodeError, KeyError, TypeError) as error:
        raise ValueError("LLM returned an invalid shortlist scoring response") from error
    if not isinstance(scored_candidates, list):
        raise ValueError("LLM scoring response candidates must be a list")

    eligible_set = set(candidate_ids)
    seen: set[str] = set()
    selected: list[tuple[float, str, list[Reason]]] = []
    for item in scored_candidates:
        if not isinstance(item, dict):
            raise ValueError("LLM scoring candidate must be an object")
        candidate_id = item.get("candidate_id")
        if candidate_id not in eligible_set:
            raise ValueError("LLM returned a candidate outside the eligible set")
        if candidate_id in seen:
            raise ValueError("LLM returned a duplicate candidate")
        seen.add(candidate_id)
        if not isinstance(item.get("score"), (int, float)):
            raise ValueError(f"LLM returned an invalid score for {candidate_id}")
        reasons: list[Reason] = []
        for reason_data in item.get("reasons", []):
            if not isinstance(reason_data, dict):
                raise ValueError(f"LLM returned an invalid reason for {candidate_id}")
            evidence = evidence_index[candidate_id].get(
                str(reason_data.get("evidence_id"))
            )
            if evidence is None:
                raise ValueError(f"LLM selected unknown evidence for {candidate_id}")
            reasons.append(_reason_for(candidate_id, reason_data, evidence))
        if reasons:
            selected.append((float(item["score"]), candidate_id, reasons))

    selected.sort(key=lambda value: (-value[0], value[1]))
    entries = [
        ShortlistEntry(candidate_id=candidate_id, rank=rank, reasons=reasons)
        for rank, (_, candidate_id, reasons) in enumerate(selected[:10], start=1)
    ]
    validate_spans(entries, data_root=root)
    return entries


def validate_spans(
    entries: list[ShortlistEntry], *, data_root: str | Path | None = None
) -> list[GroundingError]:
    root = Path(data_root) if data_root is not None else project_data_root()
    sprint_notes = _load_sprint_notes(root)
    errors: list[GroundingError] = []
    retained: list[ShortlistEntry] = []
    for entry in entries:
        invalid = False
        resume_path = root / "resumes" / f"{entry.candidate_id}.txt"
        if resume_path.is_file():
            with resume_path.open("r", encoding="utf-8", newline="") as file:
                resume_text = file.read()
        else:
            resume_text = None
        sprint_text = sprint_notes.get(entry.candidate_id, (0.0, None))[1]
        for index, reason in enumerate(entry.reasons):
            source_text = resume_text if reason.source == "resume" else sprint_text
            valid = (
                source_text is not None
                and reason.char_start < reason.char_end
                and reason.char_end <= len(source_text)
                and source_text[reason.char_start : reason.char_end] == reason.span_text
            )
            if not valid:
                errors.append(
                    GroundingError(
                        candidate_id=entry.candidate_id,
                        reason_index=index,
                        source=reason.source,
                        message="Evidence span does not match the original source text",
                    )
                )
                invalid = True
        if not invalid and entry.reasons:
            retained.append(entry)
    entries[:] = retained
    for rank, entry in enumerate(entries, start=1):
        entry.rank = rank
    return errors
