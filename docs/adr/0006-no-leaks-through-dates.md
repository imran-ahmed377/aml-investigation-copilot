# 0006: No label leaks through dates or alert windows

Status: accepted
Date: 2026-12-22

## Context

The label firewall (ADR 0002, `tests/test_db_roles.py`) stops agents from reading the answers. But an answer can also leak through the data itself. If something an agent can see predicts the label without any investigation, every eval number is meaningless.

Measured on the real HI-Small file:

- From 1 to 10 September 2022 there are 200,000 to 1.1 million transactions a day, about 1 in 1,000 of them laundering.
- From 11 to 18 September there are only 11 to 396 rows a day, mostly laundering (232 of 396 on the 11th). The generator stops normal activity after day 10 but lets open laundering attempts finish.
- Of the 370 laundering attempts, 261 end before 11 September, 102 cross into it and 7 happen entirely after it.

`scripts/build_alerts.py` gave a laundering alert the attempt's time span plus a day on each side, and a clean alert one busy day (five or more accounts paid). About 109 laundering alerts would have had windows reaching into the near-empty days; no clean alert could.

The window's shape leaked too. Even with only 1 to 10 September loaded, every clean alert was exactly 1.0 day long and started at midnight, while laundering alerts were 2.0 to 9.7 days long and all 105 started at an odd time of day (the attempt's first transaction, minus a day). Clean alerts also bunched on the first days (77 of 105 started before 3 September). Any one of these lets a model guess the label from the alert alone.

With the windows matched, the reason text still leaked: 51 of 105 laundering alerts said `unusual_activity` against 4 of 105 clean ones, and 68 clean alerts said `high_velocity` against 21 laundering ones. Clean accounts were picked for being busy, so the rule mostly called them high velocity. The rule itself never looks at the label; who it was run on did the damage.

## Decision

Treat only 1 to 10 September as the dataset.

1. **The loader leaves out every transaction from 11 September 00:00** (`--before`, default `copilot.data.ibm.NORMAL_DATA_ENDS`). That is 1,108 of 5,078,345 rows, 655 of them laundering. Leaving them out of the database, not only out of the alerts, matters: agents choose their own time windows when they call tools, so an agent looking at "the week after" must not find the near-empty days.
2. **Laundering alerts come only from complete attempts**: those where every row the pattern file lists was loaded. The loader stores each attempt's row count (`eval.laundering_attempts.n_rows`) so `build_alerts.py` can tell. An attempt cut in half would show a broken pattern and make typology accuracy unfair. 261 attempts remain; the alert queue needs 105.
3. **Clean alerts copy the windows of laundering alerts.** A laundering alert's window is whole days: from midnight on the day before the attempt's first transaction to midnight after the day after its last one, kept inside the loaded data (`copilot.data.alerts.attempt_window`). Each clean alert takes an exact copy of one laundering alert's window, on a clean account that was active (paid two or more accounts) on a day inside it and has no alert yet (`pick_clean_partner`). So both kinds have the same lengths, the same start dates and always start at midnight. Each pair goes into the same split (dev or final), so each split is balanced too.
4. **Clean alerts also copy the reason.** The monitoring rule (`rule_reason`) runs on the laundering alert's account and window first. A clean candidate is accepted only if the same rule, on its own activity in the same window, gives the same reason (`pick_clean_partner(..., fits=...)`). Candidates are tried in random order until one fits. The rule is unchanged, and still the same for both kinds. This is also why the candidates need only two payees on one day, not five as before: the laundering accounts with `unusual_activity` dealt with only 2 to 8 accounts in their window, so no account that paid five in a single day could ever match them.

## Consequences

- No date in the database, and no window date, length, time of day or reason in an alert, hints at the label. The only other thing an alert shows is the account ID, which carries no meaning.
- 109 attempts and 655 laundering transactions are not used. HI-Small has enough left for 60 development and 150 final alerts.
- The 1-in-1,000 rate and the dataset's documented size still hold almost exactly (5,077,237 rows loaded).
- A clean account may be quiet on some days of its copied window. That is fine: real alert windows often cover quiet days too.
- Measured after the window rule (seed 11): both kinds have exactly the same start days and lengths (2 to 10 days), every window starts and ends at midnight, and none passes 11 September.
- Measured after the reason rule (seed 11): both kinds have the same reasons (21 `high_velocity`, 33 `many_counterparties`, 51 `unusual_activity`), in equal pairs in each split.
- Within one reason, the raw numbers an agent can fetch (how many payments, to how many accounts) still differ a little. Medians, clean against laundering: `unusual_activity` 13 against 11 payments, 4 accounts each; `high_velocity` 32 against 27 payments; `many_counterparties` 70 against 43 payments, 11 against 16 accounts. Reading those is the investigation itself, so they stay. A simple baseline that guesses from those numbers alone, run in the eval harness, would show whether the task has become too easy.
