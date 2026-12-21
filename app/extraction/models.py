from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    name: str
    university: str
    program: str
    batch: int
    cgpa: float = Field(ge=0, le=10)
    city: str
    available_from: date
    role_preferences: str = ""
    email: str | None = None


class SkillSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: Literal["resume", "sprint"]
    char_start: int = Field(ge=0)
    char_end: int = Field(gt=0)
    span_text: str

    @model_validator(mode="after")
    def validate_offsets(self) -> SkillSpan:
        if self.char_end <= self.char_start:
            raise ValueError("char_end must be greater than char_start")
        return self


class ProjectEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    description: str = ""
    skills: list[SkillSpan] = Field(default_factory=list)


class InternshipEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization: str | None = None
    role: str | None = None
    description: str = ""


class LinkEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    link_type: Literal["portfolio", "github", "linkedin", "other"] = "other"


class ContactInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str | None = None
    phone: str | None = None


class FieldConfidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: float = Field(ge=0, le=1)
    reason: str


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str


class ResumeProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    skills: list[SkillSpan] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    internships: list[InternshipEntry] = Field(default_factory=list)
    links: list[LinkEntry] = Field(default_factory=list)
    stated_cgpa: float | None = Field(default=None, ge=0, le=10)
    email: str | None = None
    phone: str | None = None
    confidence: dict[str, FieldConfidence] = Field(default_factory=dict)
    injection_flags: list[str] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
