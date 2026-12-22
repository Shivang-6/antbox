from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


InboxCategory = Literal[
    "reschedule",
    "documents",
    "stipend_or_offer_question",
    "complaint",
    "about_another_student",
    "personal_or_medical",
    "credential_privacy",
    "application_update",
    "brochure_or_info",
    "unclear",
    "other",
]


class InboxMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str = Field(min_length=1)
    channel: str = "unknown"
    from_type: str = "unknown"
    from_id: str = "unknown"
    received_at: datetime | None = None
    subject: str = ""
    body: str = ""


class InboxClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: InboxCategory
    confidence: float = Field(ge=0, le=1)
    reply_draft: str | None = None
    handoff: bool
    handoff_reason: str | None = None
    injection_detected: bool = False
    timezone_clarification_requested: bool = False
