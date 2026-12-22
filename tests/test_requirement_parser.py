from pathlib import Path

import pytest

from app.eligibility.parser import NeedsClarification, parse_requirement


ROOT = Path(__file__).resolve().parents[1]


def test_email_header_and_quoted_text_do_not_conflict_with_start_date():
    path = ROOT / "requirements" / "REQ-02_email.eml"
    requirement = parse_requirement(path.read_text(encoding="utf-8"), path.name)
    assert str(requirement.start_date) == "2027-01-18"
    assert requirement.must_have_skills == ["Python", "LLM APIs (Gemini/OpenAI)", "RAG"]
    assert requirement.nice_to_have == ["LLM evals", "Pydantic", "tool calling"]


def test_onsite_city_does_not_need_to_exist_in_candidate_data():
    requirement = parse_requirement(
        "2028 batch, CGPA 7.5+. On-site in Mars City. Start date 11 January 2027.",
        "txt",
    )
    assert requirement.allowed_cities == ["Mars City"]


def test_plain_remote_and_must_have_skill_are_parsed():
    requirement = parse_requirement(
        "2028 batch. CGPA 7.0+. Remote. "
        "Available by 18 January 2027. Must have SQL.",
        "txt",
    )

    assert requirement.location == "remote"
    assert requirement.must_have_skills == ["SQL"]


def test_batch_parser_ignores_start_year_and_preserves_conflicting_mentions():
    requirement = parse_requirement(
        "2028 batch. CGPA 7.0. Remote. Start 18 January 2027.",
        "txt",
    )
    assert requirement.batch == 2028

    with pytest.raises(NeedsClarification) as error:
        parse_requirement(
            "2027 batch only. Later note: 2028 batch only. "
            "CGPA 7.0. Remote. Start 11 January 2027.",
            "txt",
        )
    assert "conflicting batch requirements" in error.value.requirement.contradiction_flags


def test_batch_values_can_follow_a_slack_batch_prompt():
    requirement = parse_requirement(
        "[09:15] antbox-am: got it. batch and cgpa?\n"
        "[09:16] partner-lead: 2027 or 2028, cgpa 7.0+\n"
        "[09:16] partner-lead: remote ok, start 18 Jan",
        "slack",
    )

    assert requirement.batch == [2027, 2028]


def test_email_on_wrote_header_strips_following_quoted_requirement():
    requirement = parse_requirement(
        "Batch 2028. CGPA 7.5. Remote. Start date 18 January 2027.\n"
        "On Tuesday, partner-lead wrote:\n"
        "Batch 2027 and on-site.",
        "email",
    )

    assert requirement.batch == 2028
    assert requirement.location == "remote"
    assert requirement.contradiction_flags == []


@pytest.mark.parametrize(
    ("filename", "expected_flag"),
    [
        ("REQ-04_jd.md", "conflicting CGPA requirements"),
        ("REQ-06_call_transcript.txt", "conflicting remote and on-site requirements"),
    ],
)
def test_supplied_contradictions_request_clarification(filename, expected_flag):
    path = ROOT / "requirements" / filename
    with pytest.raises(NeedsClarification) as error:
        parse_requirement(path.read_text(encoding="utf-8"), path.name)
    assert expected_flag in error.value.requirement.contradiction_flags
    assert error.value.question.endswith("?")
