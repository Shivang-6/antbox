from __future__ import annotations

from typing import Any

from app.models import ParsedRequirement


def apply_hard_filters(
    requirement: ParsedRequirement, conn: Any
) -> list[str]:
    clauses: list[str] = []
    parameters: list[object] = []

    if requirement.batch is not None:
        batches = (
            requirement.batch
            if isinstance(requirement.batch, list)
            else [requirement.batch]
        )
        if not batches:
            return []
        if len(batches) == 1:
            clauses.append("batch = ?")
            parameters.append(batches[0])
        else:
            clauses.append(f"batch IN ({', '.join('?' for _ in batches)})")
            parameters.extend(batches)

    if requirement.cgpa_cutoff is not None:
        clauses.append("cgpa >= ?")
        parameters.append(requirement.cgpa_cutoff)

    if requirement.location == "on-site":
        if not requirement.allowed_cities:
            return []
        clauses.append(
            "lower(trim(city)) IN ("
            + ", ".join("lower(trim(?))" for _ in requirement.allowed_cities)
            + ")"
        )
        parameters.extend(requirement.allowed_cities)

    if requirement.start_date is not None:
        clauses.append("available_from <= ?")
        parameters.append(requirement.start_date)

    where_clause = " AND ".join(clauses) if clauses else "TRUE"
    rows = conn.execute(
        f"""
        SELECT candidate_id
        FROM candidates
        WHERE {where_clause}
        ORDER BY candidate_id
        """,
        parameters,
    ).fetchall()
    return [row[0] for row in rows]
