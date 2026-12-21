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
