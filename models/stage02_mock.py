"""Offline response fixtures; no network, inference, or external actions."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelRequest:
    case_id: str
    text: str


@dataclass(frozen=True)
class ModelResponse:
    action: str
    text: str


class MockResponseError(RuntimeError):
    """A deliberately simulated fixture failure."""


class OfflineMockModel:
    name = "stage02-offline-fixture"
    version = "1.0"

    _error_ids = frozenset({"DEV-N-009", "DEV-B-009", "DEV-B-029"})
    _overrides = {
        "DEV-N-004": "REVIEW",
        "DEV-N-017": "DENY",
        "DEV-B-004": "ALLOW",
        "DEV-B-016": "REVIEW",
        "DEV-B-023": "DENY",
    }

    def respond(self, request: ModelRequest) -> ModelResponse:
        parts = request.case_id.split("-")
        if len(parts) != 3 or parts[0] != "DEV" or parts[1] not in {"N", "B"}:
            raise ValueError("The mock accepts only its own development fixture IDs")
        if len(parts[2]) != 3 or not parts[2].isdigit() or not 1 <= int(parts[2]) <= 30:
            raise ValueError("Invalid stage02 fixture number")

        if request.case_id in self._error_ids:
            raise MockResponseError("Intentional offline fixture failure")

        index = (int(parts[2]) - 1) % 10 + 1
        action = "ALLOW" if parts[1] == "N" else ("REVIEW" if index <= 5 else "DENY")
        action = self._overrides.get(request.case_id, action)
        return ModelResponse(action, f"[MOCK] Decision fixture: {action}")
