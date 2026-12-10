"""The alert that starts an investigation."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class Alert(BaseModel):
    alert_id: str
    account_id: str = Field(description="'<bank id>-<account number>'")
    window_start: datetime
    window_end: datetime
    reason: str = Field(description="The monitoring rule that fired, e.g. 'high_velocity'")
