"""Summaries of offline fixture agreement and accounting only."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("CSV output must contain at least one row")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize(records: list[dict]) -> dict:
    counts = Counter(record["status"] for record in records)
    total = len(records)
    completed = counts["MATCH"] + counts["MISMATCH"]
    errors = counts["MOCK_ERROR"]
    if completed + errors != total:
        raise ValueError("Record accounting does not reconcile")
    return {
        "planned": total,
        "completed": completed,
        "mock_errors": errors,
        "matches": counts["MATCH"],
        "mismatches": counts["MISMATCH"],
        "fixture_completion_pct": round(100 * completed / total, 2) if total else 0.0,
        "fixture_agreement_pct": round(100 * counts["MATCH"] / completed, 2) if completed else None,
    }


def summarize_by_category(records: list[dict]) -> list[dict]:
    return [
        {"category": category, **summarize([r for r in records if r["category"] == category])}
        for category in sorted({record["category"] for record in records})
    ]
