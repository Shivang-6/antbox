from __future__ import annotations

import csv
import os
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def project_data_root() -> Path:
    return Path(os.getenv("ANTBOX_DATA_DIR", PROJECT_ROOT)).resolve()


def load_candidates(conn: Any, path: str | Path | None = None) -> int:
    csv_path = Path(path) if path is not None else project_data_root() / "candidates.csv"
    if not csv_path.is_file():
        raise FileNotFoundError(f"Candidate data file not found: {csv_path}")

    required = {
        "candidate_id",
        "name",
        "university",
        "program",
        "batch",
        "cgpa",
        "city",
        "available_from",
        "role_preferences",
        "email",
    }
    with csv_path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError(f"{csv_path} is missing candidate columns")
        rows = []
        seen_ids: set[str] = set()
        for line_number, row in enumerate(reader, start=2):
            candidate_id = (row["candidate_id"] or "").strip()
            if not candidate_id or candidate_id in seen_ids:
                raise ValueError(
                    f"Missing or duplicate candidate_id at {csv_path}:{line_number}"
                )
            seen_ids.add(candidate_id)
            rows.append(
                (
                    candidate_id,
                    row["name"].strip(),
                    row["university"].strip(),
                    row["program"].strip(),
                    int(row["batch"]),
                    Decimal(row["cgpa"]),
                    row["city"].strip(),
                    date.fromisoformat(row["available_from"].strip()),
                    row["role_preferences"].strip(),
                    row["email"].strip(),
                )
            )

    conn.execute(
        """
        CREATE OR REPLACE TABLE candidates (
            candidate_id VARCHAR PRIMARY KEY,
            name VARCHAR NOT NULL,
            university VARCHAR NOT NULL,
            program VARCHAR NOT NULL,
            batch INTEGER NOT NULL,
            cgpa DECIMAL(4, 2) NOT NULL,
            city VARCHAR NOT NULL,
            available_from DATE NOT NULL,
            role_preferences VARCHAR NOT NULL,
            email VARCHAR NOT NULL
        )
        """
    )
    if rows:
        conn.executemany(
            """
            INSERT INTO candidates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return len(rows)
