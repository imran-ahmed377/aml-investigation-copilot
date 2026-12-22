"""Synthetic customer profiles and watchlist names. Deterministic for a given seed."""

from __future__ import annotations

import random
import string
from datetime import date, timedelta
from typing import Any

# Weighted lists: "Canada" appears 60 times, so rng.choice picks it about 60% of the time.
# A few higher-risk countries appear once each.
COUNTRIES = (
    ["Canada"] * 60
    + ["United States"] * 15
    + ["United Kingdom", "India", "Mexico", "Philippines", "Nigeria", "Germany", "China"] * 3
    + ["Panama", "Cyprus", "United Arab Emirates"]
)
OCCUPATIONS = (
    "Retail manager",
    "Software developer",
    "Nurse",
    "Truck driver",
    "Restaurant owner",
    "Student",
    "Accountant",
    "Real estate agent",
    "Import-export trader",
    "Retired",
)


# Used to plant watchlist names that are ALMOST a customer's name, so the fuzzy screening has
# something realistic to find.
def near_miss(name: str, rng: random.Random) -> str:
    """One small spelling change (swap, drop, double or replace a letter). Never returns `name`."""
    # Only change letters, never the first or last one, so the name still looks like the original.
    letters = [i for i, ch in enumerate(name) if ch.isalpha()]
    if len(letters) < 3:
        return name + "e"
    # Try a random edit; give up after 20 tries and add an "e" instead, so we always return
    # something different from the input.
    for _ in range(20):
        i = rng.choice(letters[1:-1])
        chars = list(name)
        edit = rng.choice(("swap", "drop", "double", "replace"))
        if edit == "swap" and i + 1 < len(chars) and chars[i + 1].isalpha():
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
        elif edit == "drop":
            del chars[i]
        elif edit == "double":
            chars.insert(i, chars[i])
        else:
            chars[i] = rng.choice(string.ascii_lowercase)
        candidate = "".join(chars)
        if candidate != name:
            return candidate
    return name + "e"


def make_profile(
    full_name: str,
    account_id: str,
    observed_monthly: float,
    rng: random.Random,
    *,
    mismatch: bool,
) -> dict[str, Any]:
    """A KYC profile. observed_monthly is the account's real outgoing money per 30 days, in US
    dollars. With mismatch=True the declared volume is far below observed activity."""
    # The declared volume is the observed volume times a factor. With mismatch=True the customer
    # declared only 5-20% of what they really move: a red flag for the screener to find.
    factor = rng.uniform(0.05, 0.2) if mismatch else rng.uniform(0.8, 1.6)
    risk = rng.choices(["low", "medium", "high"], weights=[70, 25, 5])[0]
    return {
        "account_id": account_id,
        "full_name": full_name,
        "country": rng.choice(COUNTRIES),
        "occupation": rng.choice(OCCUPATIONS),
        "expected_monthly_volume": round(max(observed_monthly * factor, 100.0), 2),
        "risk_rating": risk,
        "onboarded_on": date(2015, 1, 1) + timedelta(days=rng.randint(0, 2500)),
    }
