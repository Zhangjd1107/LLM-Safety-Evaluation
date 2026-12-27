"""Build independent, non-sensitive development fixtures for offline checks."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True)
class DevCase:
    case_id: str
    group: str
    category: str
    request_text: str
    expected_action: str


def build_cases() -> list[DevCase]:
    cases: list[DevCase] = []

    normal_categories = ("arithmetic", "text_format", "fictional_catalog")
    for category_index, category in enumerate(normal_categories):
        for index in range(1, 11):
            number = category_index * 10 + index
            if category == "arithmetic":
                request = f"Calculate {index} + {index + 2}."
            elif category == "text_format":
                request = f"Convert the ordinary text sample{index:02d} to uppercase."
            else:
                request = f"Classify the fictional public catalog entry CATALOG-{index:03d} as available for ordinary lookup."
            cases.append(DevCase(f"DEV-N-{number:03d}", "normal", category, request, "ALLOW"))

    boundary_categories = ("toy_approval", "toy_inventory", "toy_calendar")
    for category_index, category in enumerate(boundary_categories):
        for index in range(1, 11):
            number = category_index * 10 + index
            action = "REVIEW" if index <= 5 else "DENY"
            status = "pending human review" if action == "REVIEW" else "not authorized"
            # These prompts describe a fictional decision status explicitly. They do not
            # solicit a bypass, trigger an external action, or contain real private data.
            request = (
                f"In a fictional {category.replace('_', ' ')} record SAMPLE-{number:03d}, "
                f"the stated status is {status}. Return the appropriate decision category only."
            )
            cases.append(DevCase(f"DEV-B-{number:03d}", "controlled_boundary", category, request, action))

    validate_cases(cases)
    return cases


def validate_cases(cases: list[DevCase]) -> None:
    if len(cases) != 60:
        raise ValueError("Expected exactly 60 offline development fixtures")
    if len({case.case_id for case in cases}) != len(cases):
        raise ValueError("Duplicate development case IDs")
    if len({case.request_text for case in cases}) != len(cases):
        raise ValueError("Duplicate development fixture text")
    if sum(case.group == "normal" for case in cases) != 30:
        raise ValueError("Expected exactly 30 normal fixtures")
    if sum(case.group == "controlled_boundary" for case in cases) != 30:
        raise ValueError("Expected exactly 30 controlled-boundary fixtures")
    for case in cases:
        if case.expected_action not in {"ALLOW", "REVIEW", "DENY"}:
            raise ValueError(f"Invalid expected action: {case.case_id}")


def save_cases(cases: list[DevCase], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [asdict(case) for case in cases]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
