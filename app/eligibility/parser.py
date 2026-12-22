from __future__ import annotations

import calendar
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from app.models import ParsedRequirement


class NeedsClarification(ValueError):
    def __init__(self, question: str, requirement: ParsedRequirement):
        super().__init__(question)
        self.question = question
        self.requirement = requirement


MONTHS = {name.casefold(): index for index, name in enumerate(calendar.month_name) if name}
MONTHS.update(
    {name.casefold(): index for index, name in enumerate(calendar.month_abbr) if name}
)
MONTH_TOKEN = "|".join(
    re.escape(name) for name in sorted(MONTHS, key=lambda value: -len(value))
)
DATE_PATTERN = re.compile(
    rf"\b(?:(?P<day>\d{{1,2}})\s+(?P<month>{MONTH_TOKEN})(?:\s*,?\s*(?P<year>20\d{{2}}))?"
    rf"|(?P<month_first>{MONTH_TOKEN})\s+(?P<day_first>\d{{1,2}})(?:\s*,?\s*(?P<year_first>20\d{{2}}))?"
    rf"|(?P<iso>20\d{{2}}-\d{{2}}-\d{{2}}))\b",
    re.IGNORECASE,
)


def _unquoted_text(text: str, req_format: str) -> str:
    format_name = req_format.casefold().strip()
    if "." in format_name:
        format_name = format_name.rsplit(".", 1)[-1]
    if format_name.lstrip(".") in {"eml", "email"}:
        lines: list[str] = []
        in_quote = False
        header_quote = False
        header_quote_has_content = False
        quote_header_pattern = re.compile(r"^\s*On\b.+\bwrote:\s*$", re.IGNORECASE)
        for line in text.splitlines():
            if line.lstrip().startswith(">"):
                in_quote = True
                header_quote_has_content = header_quote or header_quote_has_content
                continue
            if quote_header_pattern.match(line):
                in_quote = True
                header_quote = True
                header_quote_has_content = False
                continue
            if in_quote and not line.strip():
                if header_quote and header_quote_has_content:
                    in_quote = False
                    header_quote = False
                    header_quote_has_content = False
                continue
            if in_quote and (line.startswith((" ", "\t")) or header_quote):
                header_quote_has_content = True
                continue
            if in_quote:
                in_quote = False
                header_quote = False
                header_quote_has_content = False
            lines.append(line)
        return "\n".join(lines)
    return text


def _batch_mentions(text: str) -> list[set[int]]:
    mentions: list[set[int]] = []
    year_list = r"20\d{2}(?:\s*(?:,|/|\band\b|\bor\b)\s*20\d{2})*"
    batch_pattern = re.compile(
        rf"\b(?P<before>{year_list})\s+batch(?:es)?\b|"
        rf"\bbatch(?:es)?(?:\s+of)?\s*(?P<after>{year_list})\b",
        re.IGNORECASE,
    )
    lines = text.splitlines()
    explicit_mentions: list[tuple[int, set[int]]] = []
    for match in batch_pattern.finditer(text):
        years = match.group("before") or match.group("after")
        mention = {int(value) for value in re.findall(r"\b20\d{2}\b", years)}
        mentions.append(mention)
        line_index = text.count("\n", 0, match.start())
        explicit_mentions.append((line_index, mention))

    slack_prefix = re.compile(r"^\s*\[\d{1,2}:\d{2}\]\s+[^:]+:\s*")
    followup_pattern = re.compile(
        rf"^\s*(?P<years>{year_list})\s*,?\s+cgpa\b",
        re.IGNORECASE,
    )
    for index, line in enumerate(lines):
        if not re.search(r"\bbatch(?:es)?\b", line, re.IGNORECASE):
            continue
        if any(line_index == index for line_index, _ in explicit_mentions):
            continue
        for followup_line in lines[index + 1 : index + 3]:
            content = slack_prefix.sub("", followup_line)
            match = followup_pattern.search(content)
            if match:
                mentions.append(
                    {
                        int(value)
                        for value in re.findall(r"\b20\d{2}\b", match.group("years"))
                    }
                )
                break
    return mentions


def _parse_cgpa(text: str) -> tuple[Decimal | None, list[Decimal], bool]:
    values: list[Decimal] = []
    patterns = (
        r"\b(?:minimum\s+)?cgpa\s*(?:of\s*)?(?:is\s*)?(?:>=|at least|minimum|of)?\s*"
        r"(\d{1,2}(?:\.\d+)?)\s*(?:\+|or above|and above|minimum)?",
        r"\b(\d{1,2}(?:\.\d+)?)\s*(?:\+|or above|and above)\s*(?:cgpa|gpa)\b",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            try:
                value = Decimal(match.group(1))
            except InvalidOperation:
                continue
            if Decimal("0") <= value <= Decimal("10"):
                values.append(value)
    no_grade_filter = bool(
        re.search(
            r"\b(?:do not|don't|does not|doesn't)\s+(?:filter|screen|exclude)\s+"
            r"(?:on\s+)?(?:grades?|cgpa|gpa)|\bno\s+(?:cgpa|gpa|grade)\s+(?:cutoff|filter)\b",
            text,
            re.IGNORECASE,
        )
    )
    unique = list(dict.fromkeys(values))
    return (unique[0] if len(unique) == 1 else None), unique, no_grade_filter


def _parse_location(text: str) -> tuple[str | None, list[str], bool, bool]:
    remote = bool(
        re.search(
            r"\bremote\b.{0,50}\b(?:fine|ok|okay|allowed|work|from)\b|"
            r"\b(?:work|working)\s+remote\b|"
            r"(?<!not )(?<!no )\bremote\b(?=\s*(?:[,.;:!?]|$))",
            text,
            re.IGNORECASE | re.DOTALL,
        )
    )
    onsite_matches = list(
        re.finditer(
            r"\b(?:on[- ]?site|onsite|sit with (?:our|the) team)\b",
            text,
            re.IGNORECASE,
        )
    )
    cities: set[str] = set()
    for match in onsite_matches:
        context = text[match.end() : match.end() + 140]
        city_match = re.search(
            r"\b(?:in|at)\s+([A-Za-z][A-Za-z .'-]*?)(?=[,.;:\n!?]|$)",
            context,
        )
        if city_match:
            city = city_match.group(1).strip()
            if city.casefold() not in {"the city", "any city", "a location"}:
                cities.add(city)
    return (
        "on-site" if onsite_matches else ("remote" if remote else None),
        sorted(cities, key=str.casefold),
        remote,
        bool(onsite_matches),
    )


def _parse_dates(text: str) -> list[date]:
    values: list[date] = []
    lines = text.splitlines()
    start_context = re.compile(
        r"\b(start|starting|available|availability|begin|joining)\b",
        re.IGNORECASE,
    )
    start_line_indices = [
        index for index, line in enumerate(lines) if start_context.search(line)
    ]
    relevant_indices = {
        index
        for start_index in start_line_indices
        for index in range(start_index, min(start_index + 3, len(lines)))
    }

    for index in sorted(relevant_indices):
        line = lines[index]
        date_matches = list(DATE_PATTERN.finditer(line))
        date_matches.extend(
            re.finditer(
                rf"\bfirst\s+of\s+({MONTH_TOKEN})(?:\s+(20\d{{2}}))?\b",
                line,
                re.IGNORECASE,
            )
        )
        for match in date_matches:
            if match.groupdict().get("iso"):
                try:
                    values.append(date.fromisoformat(match.group("iso")))
                except ValueError:
                    continue
                continue
            if match.groupdict().get("day"):
                day = int(match.group("day"))
                month_name = match.group("month")
                year = int(match.group("year") or 2027)
            elif match.groupdict().get("month_first"):
                day = int(match.group("day_first"))
                month_name = match.group("month_first")
                year = int(match.group("year_first") or 2027)
            else:
                day = 1
                month_name = match.group(1)
                year = int(match.group(2) or 2027)
            month = MONTHS.get(month_name.casefold())
            if month is not None:
                try:
                    values.append(date(year, month, day))
                except ValueError:
                    continue
    return list(dict.fromkeys(values))


def _section_skills(text: str, kind: str) -> list[str]:
    lines = text.splitlines()
    heading_name = "must have" if kind == "must" else "nice to have"
    heading = re.compile(rf"^\s*#+\s*{re.escape(heading_name)}\s*:?\s*$", re.I)
    if kind == "must":
        for index, line in enumerate(lines):
            if heading.match(line):
                section: list[str] = []
                for section_line in lines[index + 1 :]:
                    if re.match(r"^\s*#+\s+", section_line):
                        break
                    if re.match(r"^\s*[-*]\s+", section_line):
                        section.append(section_line)
                return _split_skill_values("\n".join(section))
    else:
        for index, line in enumerate(lines):
            if heading.match(line):
                section = []
                for section_line in lines[index + 1 :]:
                    if re.match(r"^\s*#+\s+", section_line):
                        break
                    if re.match(r"^\s*[-*]\s+", section_line):
                        section.append(section_line)
                return _split_skill_values("\n".join(section))

    if kind == "must":
        patterns = (
            r"(?im)\bcore stuff\s*:\s*([^\r\n]*)",
            r"(?is)\bhands-on with\s+(.+?)(?:[.!?\n]|$)",
            r"(?is)\bstrong\s+(.+?)(?:[.!?\n]|$)",
            r"(?im)\bcore (?:skills?|requirements?)\s*:\s*([^\r\n]*)",
            r"(?is)\bmust\s+have\s+(.+?)(?:[.!?\n]|$)",
        )
    else:
        patterns = (
            r"(?im)\bbonus if\s+([^\r\n]*)",
            r"(?is)\bif they also know\s+(.+?)(?:,\s*even better|[.!?\n]|$)",
            r"(?im)([^.\r\n]+?)\s+would help\b",
        )

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return _split_skill_values(match.group(1))
    return []


def _split_skill_values(values: str) -> list[str]:
    values = re.sub(r"(?i)\b(and|or)\b", ",", values)
    skills = []
    for item in re.split(r"[,;\n]", values):
        skill = item.strip(" \t\r\n-*.:;")
        skill = re.sub(r"(?i)^(strong|solid)\s+", "", skill)
        skill = re.sub(r"(?i),?\s*even better$", "", skill)
        if skill:
            skills.append(skill)
    return list(dict.fromkeys(skills))


def parse_requirement(req_text: str, req_format: str) -> ParsedRequirement:
    if not req_text.strip():
        raise NeedsClarification(
            "Could you provide the partner requirement details?", ParsedRequirement()
        )

    text = _unquoted_text(req_text, req_format)
    batch_mentions = _batch_mentions(text)
    flattened_batches = set().union(*batch_mentions) if batch_mentions else set()
    batch: int | list[int] | None
    if len(batch_mentions) > 1 and len({tuple(sorted(x)) for x in batch_mentions}) > 1:
        batch = None
    elif len(flattened_batches) == 1:
        batch = next(iter(flattened_batches))
    elif flattened_batches:
        batch = sorted(flattened_batches)
    else:
        batch = None

    cgpa_cutoff, cgpa_values, no_grade_filter = _parse_cgpa(text)
    location, allowed_cities, remote, onsite = _parse_location(text)
    dates = _parse_dates(text)
    start_date = dates[0] if len(dates) == 1 else None
    flags: list[str] = []

    if len({tuple(sorted(values)) for values in batch_mentions}) > 1:
        flags.append("conflicting batch requirements")
    if len(cgpa_values) > 1 or (cgpa_values and no_grade_filter):
        flags.append("conflicting CGPA requirements")
    if remote and onsite:
        flags.append("conflicting remote and on-site requirements")
    if onsite and not allowed_cities:
        flags.append("on-site requirement does not specify a known city")
    if len(dates) > 1:
        flags.append("conflicting availability start dates")

    requirement = ParsedRequirement(
        batch=batch,
        cgpa_cutoff=cgpa_cutoff,
        location=location,
        allowed_cities=allowed_cities,
        start_date=start_date,
        must_have_skills=_section_skills(text, "must"),
        nice_to_have=_section_skills(text, "nice"),
        contradiction_flags=flags,
    )

    if flags:
        raise NeedsClarification(
            f"The requirement has {', '.join(flags)}. Which value should be used?",
            requirement,
        )

    missing: list[str] = []
    if batch is None:
        missing.append("required batch")
    if cgpa_cutoff is None and not no_grade_filter:
        missing.append("minimum CGPA or confirmation that there is no CGPA cutoff")
    if location is None:
        missing.append("remote/on-site location policy")
    if start_date is None:
        missing.append("availability start date")
    if location == "on-site" and not allowed_cities:
        missing.append("on-site city")
    if missing:
        raise NeedsClarification(
            f"Could you clarify the {', '.join(missing)}?", requirement
        )

    return requirement
