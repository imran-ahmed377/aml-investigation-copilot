# Data

Nothing in this folder is committed except this file. See [docs/data.md](../docs/data.md) for the full story.

1. Download the **HI-Small** files from [IBM Transactions for Anti-Money Laundering](https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml) on Kaggle (you need a free Kaggle account).
2. Put them here:

```text
data/raw/HI-Small_Trans.csv
data/raw/HI-Small_Patterns.txt
```

3. Load them: `make db-up && make load-data`.

`data/processed/` is for anything the scripts write out.
