"""RecallGuard pipeline: fetch -> clean -> load. The dashboard is web.py.

    python pipeline.py fetch   download TİTCK recall announcements into data/raw/
    python pipeline.py clean   clean them step by step, write data/clean/*.parquet and CLEANING_REPORT.md
    python pipeline.py load    read the clean Parquet files (needed columns and rows only) into data/recallguard.db
    python pipeline.py all     clean + load (uses the raw data already in the repository)
    python pipeline.py review  pick random announcements to check the extraction by hand
"""

import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
RAW_PATH = os.path.join(ROOT, "data", "raw", "announcements.jsonl")
INDEX_PATH = os.path.join(ROOT, "data", "raw", "list_index.jsonl")
CLEAN_DIR = os.path.join(ROOT, "data", "clean")
REPORT_PATH = os.path.join(ROOT, "CLEANING_REPORT.md")
DB_PATH = os.path.join(ROOT, "data", "recallguard.db")


class PipelineError(Exception):
    """A step cannot run, for example because the step before it has not run yet."""


def relative(path):
    return os.path.relpath(path, ROOT)


def cmd_fetch(args):
    from recallguard.scraper import FetchError, fetch_all
    try:
        new, total = fetch_all(RAW_PATH, INDEX_PATH)
    except FetchError as error:
        raise PipelineError(f"{error}. Announcements downloaded so far are kept; run fetch again later.")
    print(f"Done: {new} new announcements, {total} in {relative(RAW_PATH)}")


def cmd_clean(args):
    from recallguard.cleaning import clean
    if not os.path.exists(RAW_PATH):
        raise PipelineError(f"{relative(RAW_PATH)} not found. Run: python pipeline.py fetch")
    announcements, lots, quarantine = clean(RAW_PATH, INDEX_PATH, CLEAN_DIR, REPORT_PATH)
    print(f"Clean: {len(announcements)} announcements, {len(lots)} lot rows, {len(quarantine)} quarantined.")
    print(f"Report: {relative(REPORT_PATH)}")


def cmd_load(args):
    from recallguard.database import build
    from recallguard.loader import read_clean
    paths = [os.path.join(CLEAN_DIR, name) for name in ("announcements.parquet", "lots.parquet")]
    if not all(os.path.exists(path) for path in paths):
        raise PipelineError("clean data not found. Run: python pipeline.py clean")
    announcements, lots = read_clean(CLEAN_DIR)
    counts = build(DB_PATH, announcements, lots)
    print("Database: " + ", ".join(f"{n} {table}" for table, n in counts.items()) + f" in {relative(DB_PATH)}")


def cmd_all(args):
    cmd_clean(args)
    cmd_load(args)
    print("Next: python web.py   then open http://127.0.0.1:5000")


def cmd_review(args):
    import pandas as pd
    from recallguard.extract import lots
    path = os.path.join(CLEAN_DIR, "announcements.parquet")
    if not os.path.exists(path):
        raise PipelineError("clean data not found. Run: python pipeline.py clean")
    clean = pd.read_parquet(path, filters=[("status", "==", "clean")])
    sample = clean.sample(args.n, random_state=args.seed).reset_index(drop=True)
    found = lots(sample["text"])
    found["shown"] = found["lot"] + " (" + found["expiry_text"].fillna("no SKT") + ")"
    sample["lots_found"] = found.groupby("row")["shown"].agg("; ".join).reindex(sample.index).fillna("")
    sample["correct"] = ""
    sample["note"] = ""
    out = os.path.join(CLEAN_DIR, "review_sample.csv")
    sample[["url", "date", "action", "product_type", "recall_class", "reason", "company", "lots_found",
            "correct", "note", "text"]].to_csv(out, index=False)
    print(f"Wrote {args.n} announcements to {relative(out)}. Open it, compare each row with its text "
          f"and fill in 'correct' (yes/no) and 'note'. Record the results in MANUAL_CHECKS.md.")


def count_type(text):
    if not text.isdigit() or not 1 <= int(text) <= 100:
        raise argparse.ArgumentTypeError("must be a whole number from 1 to 100")
    return int(text)


COMMANDS = {"fetch": cmd_fetch, "clean": cmd_clean, "load": cmd_load, "all": cmd_all, "review": cmd_review}
HELP = {"fetch": "download recall announcements from titck.gov.tr (about 6 minutes)",
        "clean": "clean the raw announcements and write CLEANING_REPORT.md",
        "load": "read the clean Parquet files into the SQLite database",
        "all": "clean + load",
        "review": "write a random sample of announcements to check by hand"}


def main(argv=None):
    if sys.version_info < (3, 12):
        print("error: RecallGuard needs Python 3.12 or newer", file=sys.stderr)
        return 1
    parser = argparse.ArgumentParser(prog="pipeline.py", description="RecallGuard data pipeline")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    parsers = {}
    for name, text in HELP.items():
        parsers[name] = sub.add_parser(name, help=text, description=text)
    parsers["review"].add_argument("--n", type=count_type, default=20, help="how many (default 20)")
    parsers["review"].add_argument("--seed", type=count_type, default=1, help="random seed (default 1)")
    args = parser.parse_args(argv)
    try:
        COMMANDS[args.command](args)
    except BrokenPipeError:
        return 0
    except PipelineError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, ValueError) as error:
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ncancelled; finished steps are kept", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
