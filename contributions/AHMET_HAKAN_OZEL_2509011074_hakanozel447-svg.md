# Ahmet Hakan Özel: Parquet loader, database, analysis and dashboard

**Name:** Ahmet Hakan Özel · **Student ID:** 2509011074 · **GitHub:** [hakanozel447-svg](https://github.com/hakanozel447-svg)

## What I built

- `recallguard/loader.py`: reads the cleaned Parquet files for the database, only the needed columns
  and only the clean rows (`pd.read_parquet(columns=…, filters=[("status", "==", "clean")])`).
- `recallguard/database.py`: the SQLite schema (`companies`, `announcements`, `lots` with foreign keys,
  `UNIQUE` and `CHECK` rules, including the strength unit). Ids are attached with `merge` and each table
  is written with `to_sql`, in a temporary file inside one transaction that replaces the old database
  only when everything worked.
- `recallguard/analysis.py`: the metrics with SQL `JOIN`s and pandas: recalled lots per company with
  their share, recall classes, shelf life left at recall (median vs mean, outliers by the 1.5 × IQR rule),
  what happened after precautionary stops (a `crosstab` of lot × action), dosage forms, reasons per
  year, and the lot search.
- `recallguard/charts.py`: seven charts, each answering one question, with the denominator written on
  the chart: matplotlib (through pandas' `DataFrame.plot` and `bar_label`) and a seaborn heatmap of
  reason × year. `CHART_NOTES` says why each chart type was chosen.
- `web.py`: the Flask dashboard: filters, key numbers, the ALERT for new announcements, the charts, the
  cleaning funnel, the "Is my lot recalled?" search, the cleaning report page, and the `/pipeline` page
  that shows the messy raw data, every cleaning fix, the Parquet files and the database tables.
- `requirements.txt`, `recallguard/__init__.py`, `tests/__init__.py`, `tests/test_web.py`

## Decisions I made

- Lots are counted by a lot key (company + lot number), not by rows, because one lot can appear in
  several announcements.
- Every rate is shown with its denominator, and the mean is always shown next to the median.
- Chart types follow the data: a heatmap for two categories (reason × year) instead of many crossing
  lines, a histogram for one number per lot, horizontal bars for long names.
- The dashboard only listens on 127.0.0.1, validates every filter, and never puts user input into SQL text.
