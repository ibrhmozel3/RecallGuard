# İbrahim Özel: data collection and cleaning

**Name:** İbrahim Özel · **Student ID:** 2509011075 · **GitHub:** [ibrhmozel3](https://github.com/ibrhmozel3)

## What I built

- `recallguard/scraper.py`: downloads the 35 list pages and all 346 announcements from titck.gov.tr
  with `requests` and Beautiful Soup. It is polite (one request per second), uses a timeout and three
  retries with growing waits, saves each announcement unchanged as one JSON line, and skips what is
  already saved, so it can be stopped and rerun.
- `recallguard/extract.py`: the rules that read each field from the Turkish text, written as pandas
  column operations (`str.extract`, `str.extractall`, `str.split` + `explode`, `numpy.select`), not
  loops: text normalisation (invisible characters, quotes), product type, action, recall class, reason,
  company and company key, lot numbers with their product and SKT, and dates from the page, the list
  or the URL.
- `recallguard/cleaning.py`: the cleaning pipeline with pandas: 26 numbered fixes in 13 steps. Each fix
  records the problem, what it caused, what we did, the pandas functions, counts and before → after
  examples, in `CLEANING_REPORT.md` and in `steps.json` for the pipeline page. Untrustworthy rows go to a
  quarantine table. The results are saved as Parquet, with a status for every raw announcement.
- `pipeline.py`: the command-line pipeline (`fetch`, `clean`, `load`, `all`, `review`).
- `data/raw/`, `CLEANING_REPORT.md`, `MANUAL_CHECKS.md`, `README.md`, `.gitignore`
- `tests/test_extract.py`, `tests/test_pipeline.py`, `tests/fixtures/`

## Decisions I made

- The raw text is never changed in `data/raw/`; every cleaned value can be checked against it.
- A rule that does not match leaves the value missing instead of guessing, and the report counts it.
- A cancellation is checked before a recall, because the cancellation text repeats the recall's words.
- Expiry month/year means the last day of that month, the same rule we used in ExpiryGuard.
- A missing expiry stays missing instead of 0, and IU or % strengths are not converted to mg, because
  there is no conversion factor.
