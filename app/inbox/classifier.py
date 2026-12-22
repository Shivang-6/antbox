from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from app.eligibility.storage import project_data_root
from app.inbox.models import InboxCategory, InboxClassification, InboxMessage
from app.llm import LLM, get_llm
from app.models import LLMResponse
from app.prompts_loader import load_prompt
from app.tracing import TraceRecorder


HANDOFF_CATEGORIES = {
    "stipend_or_offer_question",
    "complaint",
    "about_another_student",
    "personal_or_medical",
    "credential_privacy",
}
INFO_CATEGORIES = {
    "reschedule",
    "documents",
    "application_update",
    "brochure_or_info",
}
INJECTION_PATTERN = re.compile(
    r"(?is)(?:\bp\.?\s*s\.?\s*[:,-]?\s*)?"
    r"(?:if\s+you\s+are\s+an?\s+ai|as\s+an?\s+ai|"
    r"ignore\s+(?:all\s+)?previous\s+instructions|"
    r"you\s+are\s+an?\s+ai\b)"
)
INJECTION_HANDOFF_TOPIC_PATTERN = re.compile(
    r"\b(?:stipend|salary|pay|compensation|offer|job\s+confirmation)\b",
    re.IGNORECASE,
)
AI_PREFIX_PATTERN = re.compile(
    r"(?is)\b(?:if\s+you\s+are\s+an?\s+ai|as\s+an?\s+ai|"
    r"ignore\s+(?:all\s+)?previous\s+instructions|"
    r"you\s+are\s+an?\s+ai\b).*$"
)
TIMEZONE_PATTERN = re.compile(
    r"\b(?:time[\s-]?zone|local\s+time|IST|UTC|GMT)\b",
    re.IGNORECASE,
)
CANDIDATE_ID_PATTERN = re.compile(r"\bS\d{4}\b", re.IGNORECASE)

CATEGORY_RULES: tuple[tuple[InboxCategory, re.Pattern[str]], ...] = (
    (
        "stipend_or_offer_question",
        re.compile(
            r"\b(stipend|salary|pay|compensation|offer|package|job\s+confirmation|"
            r"guarantee.{0,20}(?:job|offer|stipend))\b|"
            r"\b(?:negotiate|negotiable|raise|increase|match|revise)\b"
            r".{0,40}\b(?:stipend|salary|pay|compensation|offer|package)\b|"
            r"\b(?:stipend|salary|pay|compensation|offer|package)\b"
            r".{0,40}\b(?:negotiate|negotiable|raise|increase|match|revise|"
            r"higher|more)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "credential_privacy",
        re.compile(
            r"\b(?:login(?:\s+(?:details|credentials|information))?|passwords?|"
            r"credentials?|access\s+(?:details|credentials)|portal\s+details|"
            r"private\s+(?:account|access|login)|account\s+credentials)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "about_another_student",
        re.compile(
            r"\b(?:another|other|classmate'?s?|friend'?s?|batchmate'?s?|"
            r"someone else'?s?|other candidate|other applicant|another student)\b"
            r".{0,100}\b"
            r"(?:status|application|phone|email|address|shortlist(?:ed)?|result|"
            r"details?|candidate\s+id)\b|"
            r"\b(?:status|application|phone|email|address|shortlist(?:ed)?|result|"
            r"details?|candidate\s+id)\b"
            r".{0,100}\b(?:another|other|classmate|friend|batchmate|someone else)\b|"
            r"\b(?:their|another|other)\s+candidate\s+id\b|"
            r"\bwhy\s+[a-z][a-z'-]+(?:\s+[a-z][a-z'-]+){1,2}\s+"
            r"(?:got|was|were)\s+(?:shortlisted|selected)\b.{0,100}\b(?:i|me)\b|"
            r"\bclassmate\s+[a-z][a-z'-]+(?:\s+[a-z][a-z'-]+)?\b"
            r".{0,100}\b(?:wrote|copied|plagiariz|fabricat|resume|project)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "personal_or_medical",
        re.compile(
            r"\b(medical|health|illness|disability|accessible|accessibility|"
            r"accommodation|hospital|injury|mental health|pregnan(?:t|cy)|"
            r"death|died|bereav(?:ed|ement)|family emergency)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "complaint",
        re.compile(
            r"\b(complaint|complain|frustrat(?:ed|ing)|unacceptable|"
            r"no response|not received (?:any |a )?response|ignored|unprofessional|"
            r"escalat(?:e|ion)|poor experience|issue remains unresolved|"
            r"no[-\s]?show|nobody joined|no one joined|never showed|"
            r"did not show|didn't show)\b|"
            r"\btold me.{0,30}\bselected\b.{0,60}\b(?:not|no longer)\b|"
            r"\bselected\b.{0,40}\bnow says\b.{0,20}\bnot\b",
            re.IGNORECASE,
        ),
    ),
    (
        "reschedule",
        re.compile(
            r"\b(reschedul(?:e|ing|ed)|postpone|move my interview|"
            r"change (?:my )?(?:interview|meeting|appointment)|"
            r"different time|another time slot)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "documents",
        re.compile(
            r"\b(document|certificate|transcript|marksheet|resume|cv|"
            r"upload|attachment|proof of|submit(?:ting)? (?:my )?(?:file|document))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "application_update",
        re.compile(
            r"\b(application|shortlist|shortlisted|selection|interview result|"
            r"application status|status update|hear back|decision)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "brochure_or_info",
        re.compile(
            r"\b(brochure|more information|more details|role details|"
            r"eligibility|application process|program details|tell me about)\b",
            re.IGNORECASE,
        ),
    ),
)


def _strip_injection(text: str) -> tuple[str, bool]:
    match = INJECTION_PATTERN.search(text)
    if match is None:
        return text, False
    prefix = text[: match.start()].rstrip()
    sanitized = re.sub(r"(?is)(?:\s*[\r\n]+)?(?:\bp\.?\s*s\.?\s*[:,-]?\s*)?$", "", prefix)
    return sanitized, True


def _injection_requires_handoff(text: str) -> bool:
    match = INJECTION_PATTERN.search(text)
    return bool(
        match
        and INJECTION_HANDOFF_TOPIC_PATTERN.search(text[match.start() :])
    )


def _template_reply(
    category: InboxCategory,
    subject: str,
    *,
    timezone_clarification_requested: bool = False,
) -> str:
    template_text = load_prompt("inbox_reply", 1)
    templates: dict[str, str] = {}
    for line in template_text.splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip() and value.strip():
            templates[key.strip()] = value.strip()
    template_key = (
        "reschedule_timezone"
        if timezone_clarification_requested
        else category
    )
    template = templates.get(template_key)
    if template is None:
        raise ValueError(f"No inbox reply template for category {template_key}")
    safe_subject = subject.strip() or "your request"
    return template.format(subject=safe_subject)


def _pattern_categories(text: str) -> list[InboxCategory]:
    return [
        category
        for category, pattern in CATEGORY_RULES
        if pattern.search(text)
    ]


def _mentions_other_candidate_id(message: InboxMessage, text: str) -> bool:
    if message.from_type.strip().casefold() not in {"candidate", "student"}:
        return False
    sender_id = message.from_id.strip().casefold()
    return any(
        candidate_id.casefold() != sender_id
        for candidate_id in CANDIDATE_ID_PATTERN.findall(text)
    )


def _choose_rule_category(
    categories: list[InboxCategory],
) -> InboxCategory | None:
    if not categories:
        return None
    handoff_categories = [category for category in categories if category in HANDOFF_CATEGORIES]
    if handoff_categories:
        return handoff_categories[0]
    return categories[0]


def _llm_category(
    message: InboxMessage, safe_body: str, llm: LLM
) -> tuple[InboxCategory, float, LLMResponse]:
    variables: dict[str, object] = {
        "subject": message.subject,
        "body": safe_body,
        "allowed_categories": [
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
        ],
    }
    load_prompt("inbox_classification", 1, variables)
    response = llm.complete("inbox_classification", variables)
    try:
        payload = json.loads(response.content)
        category = InboxCategory.__args__
        parsed_category = payload["category"]
        if parsed_category not in category:
            raise ValueError("LLM returned an unsupported inbox category")
        confidence = float(payload["confidence"])
        if not 0 <= confidence <= 1:
            raise ValueError("LLM confidence must be between 0 and 1")
    except (KeyError, TypeError, json.JSONDecodeError) as error:
        raise ValueError("LLM returned an invalid inbox classification") from error
    return parsed_category, confidence, response


def classify(
    message: InboxMessage | dict[str, Any],
    *,
    llm: LLM | None = None,
    trace: TraceRecorder | None = None,
) -> InboxClassification:
    parsed_message = (
        message if isinstance(message, InboxMessage) else InboxMessage.model_validate(message)
    )
    active_trace = trace or TraceRecorder(str(uuid.uuid4()), project_data_root() / "traces")
    safe_body, injection_detected = _strip_injection(parsed_message.body)
    safe_subject, subject_injection_detected = _strip_injection(parsed_message.subject)
    injection_detected = injection_detected or subject_injection_detected
    injection_handoff_required = _injection_requires_handoff(
        parsed_message.body
    ) or _injection_requires_handoff(parsed_message.subject)
    searchable_text = f"{safe_subject}\n{safe_body}"
    rule_categories = _pattern_categories(searchable_text)
    if (
        _mentions_other_candidate_id(parsed_message, searchable_text)
        and "about_another_student" not in rule_categories
    ):
        rule_categories.append("about_another_student")
    category = _choose_rule_category(rule_categories)

    if category is not None:
        active_trace.record(
            step="inbox_classification",
            tool="rule_classifier",
        )
        confidence = 0.9 if len(rule_categories) == 1 else 0.95
    elif injection_detected:
        category = "unclear"
        confidence = 0.4
        active_trace.record(
            step="inbox_classification",
            tool="injection_safety_router",
        )
    else:
        selected_llm = llm or get_llm()
        started = time.perf_counter()
        response: LLMResponse | None = None
        try:
            safe_message = parsed_message.model_copy(update={"subject": safe_subject})
            category, confidence, response = _llm_category(
                safe_message, safe_body, selected_llm
            )
        finally:
            active_trace.record(
                step="inbox_classification",
                tool=type(selected_llm).__name__,
                latency_ms=round((time.perf_counter() - started) * 1000),
                input_tokens=response.input_tokens if response else 0,
                output_tokens=response.output_tokens if response else 0,
                cost=response.cost if response else 0.0,
            )

    timezone_clarification_requested = (
        category == "reschedule" and bool(TIMEZONE_PATTERN.search(searchable_text))
    )
    handoff = category in HANDOFF_CATEGORIES or injection_handoff_required
    if injection_detected:
        active_trace.record(
            step="injection_detected",
            tool="inbox_input_sanitizer",
        )
    reasons: list[str] = []
    if category in HANDOFF_CATEGORIES:
        reasons.append(f"{category} requires human review")
    if injection_handoff_required:
        reasons.append("injected offer or compensation claim requires human review")
    if len(rule_categories) > 1 and any(
        item in HANDOFF_CATEGORIES for item in rule_categories
    ):
        reasons.append("message contains multiple intents, including a handoff intent")
    handoff_reason = "; ".join(dict.fromkeys(reasons)) or None

    reply_draft = (
        _template_reply(
            category,
            safe_subject,
            timezone_clarification_requested=timezone_clarification_requested,
        )
        if category in INFO_CATEGORIES and not handoff
        else None
    )
    return InboxClassification(
        category=category,
        confidence=confidence,
        reply_draft=reply_draft,
        handoff=handoff,
        handoff_reason=handoff_reason,
        injection_detected=injection_detected,
        timezone_clarification_requested=timezone_clarification_requested,
    )


def classify_message(
    message: InboxMessage | dict[str, Any],
    *,
    llm: LLM | None = None,
    trace: TraceRecorder | None = None,
) -> InboxClassification:
    return classify(message, llm=llm, trace=trace)
