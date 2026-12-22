# Data

Everything is public or generated, so the repo can be shared and no real customer is involved.

## 1. Transactions: IBM AML, HI-Small

Download from [IBM Transactions for Anti-Money Laundering](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) on Kaggle (free account needed; the [GitHub page](https://github.com/IBM/AML-Data) links to it). Six variants exist; HI-Small is the smallest: about 5 million transactions, about 515,000 accounts, roughly 1 in 1,000 laundering ([paper](https://arxiv.org/abs/2306.16424)). Everything in it is synthetic.

Put the files here (check the exact names in your download):

```text
data/raw/HI-Small_Trans.csv
data/raw/HI-Small_Patterns.txt
```

**Check the formats before loading.** `src/copilot/data/ibm.py` expects:

- CSV columns by position: Timestamp (`2022/09/01 00:20`), From Bank, Account, To Bank, Account, Amount Received, Receiving Currency, Amount Paid, Payment Currency, Payment Format, Is Laundering.
- Pattern file: blocks that start with `BEGIN LAUNDERING ATTEMPT - <TYPE>: <description>`, list transactions in the CSV format, and end with `END LAUNDERING ATTEMPT - <TYPE>`.

If your files differ, fix the parser and its test (`tests/test_data_parsing.py`) first. Then:

```bash
make db-up
make load-data   # ~5M rows; labels go to eval.transaction_labels
```

Account IDs are `<bank id>-<account number>`, because account numbers are only unique within a bank. Transactions get a `txn_id` (their row number). Pattern rows have no ID, so the loader matches them to transactions on timestamp, accounts, amount, currency and format.

Not every laundering transaction belongs to a named pattern, so typology accuracy is scored only on alerts that have one.

**Only 1 to 10 September is loaded.** Normal activity in HI-Small stops at the end of 10 September 2022. The generator then lets the open laundering attempts finish, so 11 to 18 September hold only 11 to 396 rows a day, mostly laundering (232 of 396 on the 11th). With those days loaded, an alert window or a tool call reaching past the 10th would give the answer away. The loader leaves out every transaction from 11 September 00:00 (`--before`, default `copilot.data.ibm.NORMAL_DATA_ENDS`): 1,108 rows, 655 of them laundering. See [ADR 0006](adr/0006-no-leaks-through-dates.md).

## 2. Customer profiles and watchlist

```bash
make profiles
```

- One synthetic KYC profile per account: name, country, occupation, expected monthly volume, risk rating. The expected volume tracks real activity, except for about 3% of accounts where it is far too low (a red flag for the screener to find). It is in US dollars: each payment is converted at a rate taken from the data's own cross-currency payments (the median of at least 800 per currency), because adding rupees, yen and dollars as one unit made some volumes billions too big.
- A watchlist shaped like the [Consolidated Canadian Autonomous Sanctions List](https://www.international.gc.ca/world-monde/international_relations-relations_internationales/sanctions/consolidated-consolide.aspx?lang=eng), which Global Affairs Canada publishes in HTML, PDF and XML. It holds invented names plus near-miss spellings of some customers' names, so fuzzy matching has real hits and real non-hits to tell apart.

## 3. FINTRAC guidance

```bash
python scripts/ingest_guidance.py --dry-run   # look at the chunks first
make guidance
```

Fetches [money laundering and terrorist financing indicators for financial entities](https://fintrac-canafe.canada.ca/guidance-directives/transaction-operation/indicators-indicateurs/fin_mltf-eng) and [Reporting suspicious transactions to FINTRAC](https://fintrac-canafe.canada.ca/guidance-directives/transaction-operation/str-dod/str-dod-eng), splits them into one indicator per chunk and embeds them with `BAAI/bge-small-en-v1.5` (384 dimensions) into `investigation.guidance_chunks`. The chunker is generic: check its output against the live pages.

## 4. The alert queue

```bash
make alerts   # 60 development alerts, 150 held-out final alerts
```

- **Positives**: one alert per laundering attempt, on the attempt's central account (the receiver for fan-in, the sender for fan-out, the first sender for a cycle), with a window of whole days, from the day before the attempt to the day after it. Only complete attempts are used: every row the pattern file lists for them was loaded. That leaves 261 of the 370 attempts; 105 are needed.
- **Hard negatives**: accounts that never touch a laundering transaction, so flagging everything scores badly. Each one copies the window of one positive, paid two or more accounts on a day inside it, and gets the same reason from the monitoring rule. So window lengths, dates, times and reasons cannot give the answer away ([ADR 0006](adr/0006-no-leaks-through-dates.md)).
- **Reasons** come from one rule (`copilot.data.alerts.rule_reason`) applied to every alert from what the account did, so the reason never gives the label away.

## Schemas and roles: the label firewall

| Schema | Holds | Who can read it |
| --- | --- | --- |
| `investigation` | transactions, accounts, customers, watchlist, alerts, guidance chunks | `agent_reader` (MCP servers), `eval_reader`, owner |
| `eval` | transaction labels, laundering attempts, alert truth | `eval_reader` (eval runner), owner |
| `ops` | cases, decisions, final reports | owner (the API) |

`agent_reader` is read-only by default and has a 5-second statement timeout. `tests/test_db_roles.py` proves it cannot read `eval.*` or write anything. If that test ever fails, every accuracy number is meaningless.
