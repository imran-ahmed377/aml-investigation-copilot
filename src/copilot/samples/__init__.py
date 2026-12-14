"""Six sample alerts with known outcomes, for dry runs, the API demo and CI.

They are invented: the accounts do not exist in the IBM data. The fake agents
react to the words in each alert's reason.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files

from copilot.schemas import Alert, Typology


# The known right answer for a sample alert. It is kept apart from the Alert, so the answer
# never reaches the agents (only the evals look at it).
@dataclass(frozen=True)
class Truth:
    is_laundering: bool
    typology: Typology | None


# Read the bundled alerts.jsonl (one JSON object per line).
def load_sample_cases() -> list[tuple[Alert, Truth]]:
    text = files("copilot.samples").joinpath("alerts.jsonl").read_text(encoding="utf-8")
    cases = []
    for line in text.splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        # pop() removes "truth" from the record, so the Alert is built without it.
        truth = record.pop("truth")
        typology = Typology(truth["typology"]) if truth.get("typology") else None
        cases.append((Alert.model_validate(record), Truth(truth["is_laundering"], typology)))
    return cases


# Just the alerts, without the answers: what the CLI and the API use.
def load_sample_alerts() -> list[Alert]:
    return [alert for alert, _ in load_sample_cases()]
