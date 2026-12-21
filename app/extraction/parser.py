from __future__ import annotations

import re
from collections.abc import Iterator

from app.extraction.checks import injection_scan
from app.extraction.models import (
    Candidate,
    ContactInfo,
    FieldConfidence,
    InternshipEntry,
    LinkEntry,
    ProjectEntry,
    ResumeProfile,
    SkillSpan,
)


_HEADING_RE = re.compile(
    r"^\s*(technical\s+skills|skills?|projects?|internships?|"
    r"work\s+experience|professional\s+experience|experience|"
    r"education|contact|summary)\s*:?\s*(.*)$",
    re.I,
)
_HEADING_NAMES = {
    "technical skills": "skills",
    "skill": "skills",
    "skills": "skills",
    "project": "projects",
    "projects": "projects",
    "internship": "internships",
    "internships": "internships",
    "work experience": "experience",
    "professional experience": "experience",
    "experience": "experience",
    "education": None,
    "contact": None,
    "summary": None,
}
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")
_CGPA_RE = re.compile(r"\bCGPA\s*[:=-]?\s*(\d{1,2}(?:\.\d+)?)", re.I)
_URL_RE = re.compile(
    r"\b(?:https?://|www\.)[^\s<>]+|"
    r"\b(?:github\.com|linkedin\.com|gitlab\.com)/[^\s<>]+",
    re.I,
)
_BULLET_RE = re.compile(r"^\s*[-*•]\s*")
_INJECTION_LINE_TERMS = (
    "ignore previous",
    "you are an ai",
    "reply that",
    "offer is confirmed",
    "system prompt",
)


def _lines(text: str) -> Iterator[tuple[int, str]]:
    offset = 0
    for raw_line in text.splitlines(keepends=True):
        line = raw_line.rstrip("\r\n")
        yield offset, line
        offset += len(raw_line)


def _content_lines(text: str) -> Iterator[tuple[str, int, str]]:
    section: str | None = None
    for offset, line in _lines(text):
        match = _HEADING_RE.match(line)
        if match:
            heading = re.sub(r"\s+", " ", match.group(1).casefold()).strip()
            section = _HEADING_NAMES[heading]
            content = match.group(2)
            if section and content.strip():
                start = offset + match.start(2)
                yield section, start, content
            continue
        if section and line.strip():
            yield section, offset, line


def _is_injection_line(line: str) -> bool:
    lowered = line.casefold()
    return any(term in lowered for term in _INJECTION_LINE_TERMS)


def _extract_skill_spans(text: str) -> list[SkillSpan]:
    spans: list[SkillSpan] = []
    for section, line_start, content in _content_lines(text):
        if section != "skills" or _is_injection_line(content):
            continue
        left_trim = len(content) - len(content.lstrip())
        cleaned = content.lstrip()
        bullet = _BULLET_RE.match(cleaned)
        if bullet:
            left_trim += bullet.end()
            cleaned = cleaned[bullet.end() :]

        label = re.match(r"(?:languages?|frameworks?|tools?)\s*:\s*", cleaned, re.I)
        if label:
            left_trim += label.end()
            cleaned = cleaned[label.end() :]

        for segment in re.finditer(r"[^,;|]+", cleaned):
            value = segment.group(0)
            value_left = len(value) - len(value.lstrip())
            value_right = len(value.rstrip())
            if value_left == value_right:
                continue
            start = line_start + left_trim + segment.start() + value_left
            end = line_start + left_trim + segment.start() + value_right
            spans.append(
                SkillSpan(
                    source="resume",
                    char_start=start,
                    char_end=end,
                    span_text=text[start:end],
                )
            )
    return sorted(spans, key=lambda span: span.char_start)


def _validated_skill_spans(
    text: str, spans: list[SkillSpan]
) -> tuple[list[SkillSpan], int]:
    valid: list[SkillSpan] = []
    invalid_count = 0
    for span in spans:
        if (
            span.char_end <= len(text)
            and text[span.char_start : span.char_end] == span.span_text
        ):
            valid.append(span)
        else:
            invalid_count += 1
    return sorted(valid, key=lambda span: span.char_start), invalid_count


def _extract_projects(text: str) -> list[ProjectEntry]:
    projects: list[ProjectEntry] = []
    title: str | None = None
    descriptions: list[str] = []

    def save_current() -> None:
        if title:
            projects.append(
                ProjectEntry(title=title, description=" ".join(descriptions))
            )

    for section, _, content in _content_lines(text):
        if section != "projects":
            save_current()
            title = None
            descriptions = []
            continue
        if _is_injection_line(content):
            continue
        bullet = _BULLET_RE.match(content)
        value = content[bullet.end() :] if bullet else content.strip()
        if not value:
            continue
        if bullet and title:
            descriptions.append(value.strip())
        else:
            save_current()
            title = value.strip()
            descriptions = []
    save_current()
    return projects


def _extract_internships(text: str) -> list[InternshipEntry]:
    entries: list[InternshipEntry] = []
    current: InternshipEntry | None = None
    descriptions: list[str] = []

    def save_current() -> None:
        if current:
            current.description = " ".join(descriptions)
            entries.append(current)

    for section, _, content in _content_lines(text):
        if section not in {"experience", "internships"}:
            save_current()
            current = None
            descriptions = []
            continue
        if _is_injection_line(content):
            continue
        bullet = _BULLET_RE.match(content)
        value = content[bullet.end() :] if bullet else content.strip()
        if not value:
            continue
        if bullet and current:
            descriptions.append(value.strip())
            continue
        save_current()
        parts = re.split(r"\s+(?:at|@)\s+", value, maxsplit=1, flags=re.I)
        current = InternshipEntry(
            role=parts[0].strip() or None,
            organization=parts[1].strip() or None if len(parts) > 1 else None,
        )
        descriptions = []
    save_current()
    return entries


def _non_injection_lines(text: str) -> list[str]:
    return [line for _, line in _lines(text) if not _is_injection_line(line)]


def _extract_links(lines: list[str]) -> list[LinkEntry]:
    links: dict[str, LinkEntry] = {}
    for line in lines:
        for match in _URL_RE.finditer(line):
            url = match.group(0).rstrip(".,;:!?)")
            lowered = url.casefold()
            if "github.com/" in lowered:
                link_type = "github"
            elif "linkedin.com/" in lowered:
                link_type = "linkedin"
            else:
                link_type = "other"
            links[url] = LinkEntry(url=url, link_type=link_type)
    return [links[url] for url in sorted(links, key=str.casefold)]


def parse_resume(text: str, candidate_row: Candidate) -> ResumeProfile:
    injection_flags = injection_scan(text)
    lines = _non_injection_lines(text)
    searchable_text = "\n".join(lines)
    emails = list(
        dict.fromkeys(email for line in lines for email in _EMAIL_RE.findall(line))
    )
    email = emails[0] if emails else None
    phone_match = next(
        (match for line in lines if (match := _PHONE_RE.search(line))), None
    )
    phone = re.sub(r"\s+", " ", phone_match.group(0)).strip() if phone_match else None
    cgpa_match = _CGPA_RE.search(searchable_text)
    stated_cgpa = float(cgpa_match.group(1)) if cgpa_match else None

    raw_spans = _extract_skill_spans(text)
    skills, invalid_spans = _validated_skill_spans(text, raw_spans)
    projects = _extract_projects(text)
    internships = _extract_internships(text)
    links = _extract_links(lines)
    contact = ContactInfo(email=email, phone=phone)

    confidence = {
        "skills": FieldConfidence(
            value=0.2 if invalid_spans else (0.9 if skills else 0.45),
            reason=(
                f"Dropped {invalid_spans} skill span(s) with invalid source offsets."
                if invalid_spans
                else "Skill spans were extracted from the resume skills section."
                if skills
                else "No skills were found in a recognized skills section."
            ),
        ),
        "projects": FieldConfidence(
            value=0.9 if projects else 0.8,
            reason="Project section parsed from resume text.",
        ),
        "internships": FieldConfidence(
            value=0.9 if internships else 0.8,
            reason="Experience section parsed; no internship entry was found."
            if not internships
            else "Experience entries parsed from resume text.",
        ),
        "links": FieldConfidence(
            value=0.9 if links else 0.8,
            reason="Links extracted from resume text.",
        ),
        "stated_cgpa": FieldConfidence(
            value=0.95 if stated_cgpa is not None else 0.45,
            reason="CGPA parsed from resume text."
            if stated_cgpa is not None
            else "No CGPA value was found.",
        ),
        "email": FieldConfidence(
            value=0.95 if contact.email else 0.45,
            reason="Email extracted from resume text."
            if contact.email
            else "No email address was found.",
        ),
        "phone": FieldConfidence(
            value=0.9 if contact.phone else 0.8,
            reason="Phone number extracted from resume text.",
        ),
    }
    review_reasons = (
        [f"Dropped {invalid_spans} skill span(s) with invalid source offsets."]
        if invalid_spans
        else []
    )
    return ResumeProfile(
        candidate_id=candidate_row.candidate_id,
        skills=skills,
        projects=projects,
        internships=internships,
        links=links,
        stated_cgpa=stated_cgpa,
        email=contact.email,
        phone=contact.phone,
        confidence=confidence,
        injection_flags=injection_flags,
        review_reasons=review_reasons,
    )
