"""Six sample alerts with known outcomes, for dry runs, the API demo and CI.

They are invented: the accounts do not exist in the IBM data. The fake agents
react to the words in each alert's reason.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files

from copilot.schemas import Alert, Typology


@dataclass(frozen=True)
class Truth:
    is_laundering: bool
    typology: Typology | None


def load_sample_cases() -> list[tuple[Alert, Truth]]:
    text = files("copilot.samples").joinpath("alerts.jsonl").read_text(encoding="utf-8")
    cases = []
    for line in text.splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        truth = record.pop("truth")
        typology = Typology(truth["typology"]) if truth.get("typology") else None
        cases.append((Alert.model_validate(record), Truth(truth["is_laundering"], typology)))
    return cases


def load_sample_alerts() -> list[Alert]:
    return [alert for alert, _ in load_sample_cases()]
