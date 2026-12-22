# 0006: No label leaks through dates or alert windows

Status: accepted
Date: 2026-12-22

## Context

The label firewall (ADR 0002, `tests/test_db_roles.py`) stops agents from reading the answers. But an answer can also leak through the data itself. If something an agent can see predicts the label without any investigation, every eval number is meaningless.

Measured on the real HI-Small file:

- From 1 to 10 September 2022 there are 200,000 to 1.1 million transactions a day, about 1 in 1,000 of them laundering.
- From 11 to 18 September there are only 11 to 396 rows a day, mostly laundering (232 of 396 on the 11th). The generator stops normal activity after day 10 but lets open laundering attempts finish.
- Of the 370 laundering attempts, 261 end before 11 September, 102 cross into it and 7 happen entirely after it.

`scripts/build_alerts.py` gave a laundering alert the attempt's time span plus a day on each side, and a clean alert one busy day. About 109 laundering alerts would have had windows reaching into the near-empty days; no clean alert could.

## Decision

Treat only 1 to 10 September as the dataset.

1. **The loader leaves out every transaction from 11 September 00:00** (`--before`, default `copilot.data.ibm.NORMAL_DATA_ENDS`). That is 1,108 of 5,078,345 rows, 655 of them laundering. Leaving them out of the database, not only out of the alerts, matters: agents choose their own time windows when they call tools, so an agent looking at "the week after" must not find the near-empty days.
2. **Laundering alerts come only from complete attempts**: those where every row the pattern file lists was loaded. The loader stores each attempt's row count (`eval.laundering_attempts.n_rows`) so `build_alerts.py` can tell. An attempt cut in half would show a broken pattern and make typology accuracy unfair. 261 attempts remain; the alert queue needs 105.

## Consequences

- No date in the database or in an alert hints at the label.
- 109 attempts and 655 laundering transactions are not used. HI-Small has enough left for 60 development and 150 final alerts.
- The 1-in-1,000 rate and the dataset's documented size still hold almost exactly (5,077,237 rows loaded).
- The same review should be repeated for anything else an agent sees about an alert: window length and time of day, the account chosen, the reason text.
