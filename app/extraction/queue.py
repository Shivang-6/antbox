from __future__ import annotations

import json
from pathlib import Path
from collections.abc import Iterable

from app.extraction.models import ResumeProfile


def _needs_review(profile: ResumeProfile) -> bool:
    return bool(profile.review_reasons) or any(
        confidence.value < 0.6 for confidence in profile.confidence.values()
    )


def write_review_queue(
    profiles: Iterable[ResumeProfile],
    output_path: str | Path = "review_queue.jsonl",
) -> list[ResumeProfile]:
    queued = sorted(
        (profile for profile in profiles if _needs_review(profile)),
        key=lambda profile: profile.candidate_id,
    )
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as file:
        for profile in queued:
            file.write(
                json.dumps(
                    profile.model_dump(mode="json"),
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            )
    return queued
