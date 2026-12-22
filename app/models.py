from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ParsedRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch: int | list[int] | None = None
    cgpa_cutoff: Decimal | None = None
    location: Literal["on-site", "remote"] | None = None
    allowed_cities: list[str] = Field(default_factory=list)
    start_date: date | None = None
    must_have_skills: list[str] = Field(default_factory=list)
    nice_to_have: list[str] = Field(default_factory=list)
    contradiction_flags: list[str] = Field(default_factory=list)


class Reason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim: str
    source: Literal["resume", "sprint"]
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    span_text: str


class ShortlistEntry(BaseModel):
    candidate_id: str
    rank: int = Field(ge=1)
    reasons: list[Reason] = Field(min_length=1)


class ShortlistResponse(BaseModel):
    run_id: str
    entries: list[ShortlistEntry] = Field(max_length=10)


class ClarificationRequest(BaseModel):
    question: str


class GroundingError(BaseModel):
    candidate_id: str
    reason_index: int
    source: Literal["resume", "sprint"]
    message: str


class LLMResponse(BaseModel):
    content: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0


class Trace(BaseModel):
    run_id: str
    timestamp: str
    step: str
    tool: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cost: float = 0.0
    input_id: str | None = None
    predicted: Any | None = None
    expected: Any | None = None
    message_id: str | None = None
