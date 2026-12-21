from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.models import LLMResponse


class MockLLM:
    def __init__(self, fixtures_dir: str | Path | None = None):
        if fixtures_dir is None:
            fixtures_dir = Path(__file__).resolve().parents[2] / "evals" / "fixtures"
        self.fixtures_dir = Path(fixtures_dir)

    def complete(
        self, prompt_name: str, variables: dict[str, object]
    ) -> LLMResponse:
        if prompt_name == "inbox_classification":
            fixture_path = self.fixtures_dir / "inbox_classification.json"
            if not fixture_path.is_file():
                raise FileNotFoundError(f"MockLLM fixture not found: {fixture_path}")
            with fixture_path.open("r", encoding="utf-8") as file:
                fixture = json.load(file)
            return LLMResponse(
                content=json.dumps(fixture, sort_keys=True),
                input_tokens=0,
                output_tokens=0,
                cost=0.0,
            )
        if prompt_name != "shortlist_scoring":
            raise ValueError(f"No MockLLM fixture handler for prompt: {prompt_name}")
        fixture_path = self.fixtures_dir / "shortlist_scoring.json"
        if not fixture_path.is_file():
            raise FileNotFoundError(f"MockLLM fixture not found: {fixture_path}")
        with fixture_path.open("r", encoding="utf-8") as file:
            fixture = json.load(file)
        result = self._score_candidates(variables, fixture)
        return LLMResponse(
            content=json.dumps(result, sort_keys=True),
            input_tokens=0,
            output_tokens=0,
            cost=0,
        )

    @staticmethod
    def _score_candidates(
        variables: dict[str, object], fixture: dict[str, Any]
    ) -> dict[str, object]:
        candidates = variables.get("candidates", [])
        if not isinstance(candidates, list):
            raise ValueError("MockLLM candidates must be a list")
        scored: list[dict[str, object]] = []
        for candidate in candidates:
            if not isinstance(candidate, dict):
                raise ValueError("MockLLM candidate data must be objects")
            evidence = candidate.get("evidence", [])
            if not isinstance(evidence, list):
                raise ValueError("MockLLM candidate evidence must be a list")
            matched_must: set[str] = set()
            matched_nice: set[str] = set()
            for item in evidence:
                if not isinstance(item, dict):
                    continue
                matched_must.update(item.get("matched_must_have", []))
                matched_nice.update(item.get("matched_nice_to_have", []))
            score = (
                len(matched_must) * float(fixture["must_have_weight"])
                + len(matched_nice) * float(fixture["nice_to_have_weight"])
            )
            sprint_score = candidate.get("sprint_score")
            if sprint_score is not None:
                score += float(sprint_score) * float(fixture["sprint_weight"])
            reason_limit = int(fixture["max_reasons"])
            ranked_evidence = sorted(
                evidence,
                key=lambda item: (
                    -(len(item.get("matched_must_have", [])) * 2
                      + len(item.get("matched_nice_to_have", []))),
                    item.get("source", ""),
                    item.get("char_start", 0),
                ),
            )
            reasons = [
                {
                    "claim": (
                        "Demonstrated "
                        + ", ".join(
                            item.get("matched_must_have", [])
                            + item.get("matched_nice_to_have", [])
                        )
                    )
                    if item.get("matched_must_have")
                    or item.get("matched_nice_to_have")
                    else f'Sprint evidence {item.get("span_text", "")}',
                    "evidence_id": item["evidence_id"],
                }
                for item in ranked_evidence[:reason_limit]
            ]
            scored.append(
                {
                    "candidate_id": candidate["candidate_id"],
                    "score": score,
                    "reasons": reasons,
                }
            )
        scored.sort(key=lambda item: (-float(item["score"]), item["candidate_id"]))
        return {"candidates": scored}
