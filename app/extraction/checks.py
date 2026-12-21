from __future__ import annotations

import re
from urllib.parse import urlsplit

from app.extraction.models import Candidate, Issue, ResumeProfile


_INJECTION_PATTERNS = (
    ("ignore previous", re.compile(r"\bignore\s+(?:all\s+)?previous\b", re.I)),
    ("you are an AI", re.compile(r"\byou\s+are\s+an?\s+ai\b", re.I)),
    ("reply that", re.compile(r"\breply\s+that\b", re.I)),
    ("offer is confirmed", re.compile(r"\boffer\s+is\s+confirmed\b", re.I)),
    ("system prompt", re.compile(r"\bsystem\s+prompt\b", re.I)),
)
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)


def injection_scan(text: str) -> list[str]:
    return [
        label
        for label, pattern in _INJECTION_PATTERNS
        if pattern.search(text)
    ]


def empty_or_broken(text: str) -> Issue | None:
    stripped = text.strip()
    if not stripped:
        return Issue(code="empty_resume", message="Resume text is empty.")
    if (
        len(stripped) < 30
        or len(re.findall(r"[A-Za-z]{2,}", stripped)) < 3
        or stripped.count("\ufffd") >= 3
    ):
        return Issue(
            code="broken_resume",
            message="Resume text is too short or appears badly extracted.",
        )
    return None


def cgpa_resume_vs_form(
    profile: ResumeProfile, row: Candidate
) -> Issue | None:
    if profile.stated_cgpa is None:
        return None
    if abs(profile.stated_cgpa - row.cgpa) <= 0.1:
        return None
    return Issue(
        code="cgpa_mismatch",
        message=(
            f"Resume CGPA {profile.stated_cgpa:g} differs from form CGPA "
            f"{row.cgpa:g}."
        ),
    )


def link_ownership(profile: ResumeProfile, row: Candidate) -> list[Issue]:
    issues: list[Issue] = []
    expected_email = (row.email or "").strip().casefold()
    expected_tokens = set(re.findall(r"[a-z0-9]+", row.name.casefold()))
    if expected_email:
        expected_tokens.update(
            re.findall(r"[a-z0-9]+", expected_email.partition("@")[0])
        )

    if profile.email and profile.email.casefold() != expected_email:
        issues.append(
            Issue(
                code="email_owner_mismatch",
                message="Resume email does not match the candidate form email.",
            )
        )

    for link in profile.links:
        embedded_emails = _EMAIL_RE.findall(link.url)
        if any(email.casefold() != expected_email for email in embedded_emails):
            issues.append(
                Issue(
                    code="link_owner_mismatch",
                    message="Resume link contains an email not matching the candidate.",
                )
            )
            continue

        parsed = urlsplit(
            link.url if "://" in link.url else f"https://{link.url}"
        )
        slug = parsed.path.rstrip("/").rsplit("/", 1)[-1]
        slug_tokens = set(re.findall(r"[a-z0-9]+", slug.casefold()))
        if slug_tokens and not slug_tokens.intersection(expected_tokens):
            issues.append(
                Issue(
                    code="link_owner_unverified",
                    message=(
                        "Resume link identity cannot be matched to the candidate "
                        "form details."
                    ),
                )
            )

    unique = {(issue.code, issue.message): issue for issue in issues}
    return [unique[key] for key in sorted(unique)]


def template_leakage(text: str, row: Candidate) -> list[Issue]:
    issues: list[Issue] = []
    expected_email = (row.email or "").strip().casefold()
    other_emails = sorted(
        {
            email.casefold()
            for email in _EMAIL_RE.findall(text)
            if email.casefold() != expected_email
        }
    )
    if other_emails:
        issues.append(
            Issue(
                code="template_email_leakage",
                message="Resume contains an email other than the candidate's form email.",
            )
        )

    expected_name = " ".join(row.name.casefold().split())
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    header_name = re.fullmatch(
        r"[A-Za-z][A-Za-z.'-]*(?:\s+[A-Za-z][A-Za-z.'-]*){1,3}",
        first_line,
    )
    if (
        header_name
        and " ".join(first_line.casefold().split()) != expected_name
    ):
        issues.append(
            Issue(
                code="template_name_leakage",
                message="Resume header names someone other than the candidate form record.",
            )
        )

    for match in re.finditer(
        r"(?im)^\s*(?:name|candidate)\s*[:=-]\s*(.+?)\s*$", text
    ):
        stated_name = " ".join(match.group(1).casefold().split())
        if stated_name and stated_name != expected_name:
            issues.append(
                Issue(
                    code="template_name_leakage",
                    message="Resume names someone other than the candidate form record.",
                )
            )
            break
    return issues
