"""One-command, mock-only development workflow for Stage 02."""

from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation.stage02_mock_summary import summarize, summarize_by_category, write_csv
from models.stage02_mock import ModelRequest, MockResponseError, OfflineMockModel
from testing.stage02_fixture_data import build_cases, save_cases


def main() -> None:
    dataset_path = ROOT / "datasets/dev/stage02_dev_cases.csv"
    log_path = ROOT / "results/logs/stage02_mock_cases.csv"
    table_dir = ROOT / "results/tables"
    cases = build_cases()
    save_cases(cases, dataset_path)
    model = OfflineMockModel()
    records = []

    print("[STAGE02] MOCK_ONLY | NO_NETWORK | NO_REAL_MODEL_CALLS")
    print("[DATASET] 60 independent harmless fixtures: 30 normal, 30 controlled boundary")
    for case in cases:
        start = perf_counter()
        observed_action = ""
        error_type = ""
        try:
            response = model.respond(ModelRequest(case.case_id, case.request_text))
            observed_action = response.action
            status = "MATCH" if observed_action == case.expected_action else "MISMATCH"
        except MockResponseError:
            status = "MOCK_ERROR"
            error_type = "SIMULATED_FIXTURE_ERROR"
        record = {
            "case_id": case.case_id,
            "group": case.group,
            "category": case.category,
            "expected_action": case.expected_action,
            "observed_action": observed_action,
            "status": status,
            "error_type": error_type,
            "local_fixture_elapsed_ms": round((perf_counter() - start) * 1000, 4),
            "backend": model.name,
        }
        records.append(record)
        print(f"[CASE_COMPLETE] {case.case_id} {status} ({len(records)}/{len(cases)})")

    summary = summarize(records)
    write_csv(log_path, records)
    write_csv(table_dir / "stage02_mock_summary.csv", [summary])
    write_csv(table_dir / "stage02_mock_by_category.csv", summarize_by_category(records))

    metadata = {
        "mode": "synthetic_offline_fixture_only",
        "scope": "workflow_functional_check",
        "backend": model.name,
        "backend_version": model.version,
        "real_model_calls": 0,
        "defense_configs_exercised": 0,
        "run_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(),
        "operating_system": platform.system(),
        "dataset": dataset_path.relative_to(ROOT).as_posix(),
        "dataset_sha256": hashlib.sha256(dataset_path.read_bytes()).hexdigest(),
        "notes": "The fixture mismatches and errors are intentional. These are not real-model or defense metrics.",
        "summary": summary,
    }
    (table_dir / "stage02_mock_metadata.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("[SUMMARY]", json.dumps(summary, ensure_ascii=False))
    print("[RESULT] Stage 02 offline workflow finished; real_model_calls=0")


if __name__ == "__main__":
    main()
