from datetime import date
from decimal import Decimal

import duckdb

from app.eligibility import apply_hard_filters, load_candidates
from app.models import ParsedRequirement


def _connection(tmp_path, rows):
    path = tmp_path / "candidates.csv"
    path.write_text(
        "candidate_id,name,university,program,batch,cgpa,city,available_from,role_preferences,email\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )
    conn = duckdb.connect(":memory:")
    load_candidates(conn, path)
    return conn


def _row(candidate_id, batch=2028, cgpa=7.5, city="Pune", available="2027-01-01"):
    return (
        f'{candidate_id},Name,University,BTech,{batch},{cgpa},{city},'
        f'{available},"Engineer",name@example.test'
    )


def test_required_batch_excludes_other_batch(tmp_path):
    conn = _connection(tmp_path, [_row("S0001", batch=2027), _row("S0002")])
    requirement = ParsedRequirement(
        batch=2028,
        cgpa_cutoff=Decimal("7.5"),
        location="remote",
        start_date=date(2027, 1, 11),
    )
    assert apply_hard_filters(requirement, conn) == ["S0002"]


def test_cgpa_cutoff_is_inclusive(tmp_path):
    conn = _connection(tmp_path, [_row("S0001", cgpa=7.49), _row("S0002", cgpa=7.5)])
    requirement = ParsedRequirement(
        batch=2028,
        cgpa_cutoff=Decimal("7.5"),
        location="remote",
        start_date=date(2027, 1, 11),
    )
    assert apply_hard_filters(requirement, conn) == ["S0002"]


def test_location_filters_only_for_onsite_roles(tmp_path):
    conn = _connection(tmp_path, [_row("S0001", city="Pune"), _row("S0002", city="Delhi")])
    onsite = ParsedRequirement(
        batch=2028,
        cgpa_cutoff=Decimal("7"),
        location="on-site",
        allowed_cities=["Pune"],
        start_date=date(2027, 1, 11),
    )
    remote = onsite.model_copy(update={"location": "remote", "allowed_cities": []})
    assert apply_hard_filters(onsite, conn) == ["S0001"]
    assert apply_hard_filters(remote, conn) == ["S0001", "S0002"]


def test_availability_must_be_on_or_before_start_date(tmp_path):
    conn = _connection(
        tmp_path,
        [_row("S0001", available="2027-01-11"), _row("S0002", available="2027-01-12")],
    )
    requirement = ParsedRequirement(
        batch=2028,
        cgpa_cutoff=Decimal("7"),
        location="remote",
        start_date=date(2027, 1, 11),
    )
    assert apply_hard_filters(requirement, conn) == ["S0001"]
