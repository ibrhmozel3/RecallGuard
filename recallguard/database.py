"""Step 3 of the pipeline: store the cleaned data in SQLite.

Tables:
    companies      (id, key, name)
    announcements  (id, url, date, product_type, action, recall_class, reason, company_id -> companies)
    lots           (id, announcement_id -> announcements, lot_no, lot_key, product, dosage_form,
                    strength_value, strength_unit, strength_mg, expiry, days_to_expiry)

The whole database is rebuilt from the cleaned Parquet files in one transaction, so a failed
load never leaves half a database behind. strength_mg is only filled for mass units; IU and %
have no conversion factor to mg, so it stays NULL for them.
"""

import os
import sqlite3

import pandas as pd

SCHEMA = [
    """CREATE TABLE companies (
        id   INTEGER PRIMARY KEY,
        key  TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE announcements (
        id           INTEGER PRIMARY KEY,
        url          TEXT NOT NULL UNIQUE,
        date         TEXT NOT NULL,
        product_type TEXT,
        action       TEXT,
        recall_class TEXT CHECK (recall_class IS NULL OR recall_class IN ('1A', '1B', '2A', '2B', '3A', '3B')),
        reason       TEXT,
        company_id   INTEGER REFERENCES companies(id),
        text         TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE lots (
        id              INTEGER PRIMARY KEY,
        announcement_id INTEGER NOT NULL REFERENCES announcements(id),
        lot_no          TEXT NOT NULL,
        lot_key         TEXT NOT NULL,
        product         TEXT,
        dosage_form     TEXT,
        strength_value  REAL,
        strength_unit   TEXT CHECK (strength_unit IS NULL OR strength_unit IN ('mg', 'g', 'mcg', 'IU', '%')),
        strength_mg     REAL CHECK (strength_mg IS NULL OR strength_mg > 0),
        expiry          TEXT,
        days_to_expiry  INTEGER,
        UNIQUE (announcement_id, lot_no)
    ) STRICT""",
    "CREATE INDEX idx_announcements_date ON announcements(date)",
    "CREATE INDEX idx_lots_key ON lots(lot_key)",
]


def connect(path):
    conn = sqlite3.connect(path, autocommit=True)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def iso_day(dates):
    return pd.to_datetime(dates).dt.strftime("%Y-%m-%d")


def build(db_path, announcements, lots):
    """Replaces the database at db_path with the cleaned tables. Returns row counts.

    Ids are attached with merges and every table is written with DataFrame.to_sql, inside one
    transaction on a temporary file that only replaces the real database when everything worked."""
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    temp_path = db_path + ".tmp"
    if os.path.exists(temp_path):
        os.remove(temp_path)
    conn = connect(temp_path)
    try:
        conn.execute("BEGIN")
        for statement in SCHEMA:
            conn.execute(statement)

        companies = (announcements.dropna(subset=["company_key"]).drop_duplicates(subset=["company_key"])
                     [["company_key", "company"]].set_axis(["key", "name"], axis=1))
        companies.to_sql("companies", conn, if_exists="append", index=False)
        company_ids = pd.read_sql_query("SELECT key AS company_key, id AS company_id FROM companies", conn)

        rows = announcements.merge(company_ids, on="company_key", how="left", validate="many_to_one")
        rows = rows.assign(date=iso_day(rows["date"]))[
            ["url", "date", "product_type", "action", "recall_class", "reason", "company_id", "text"]]
        rows.astype({"company_id": "Int64"}).to_sql("announcements", conn, if_exists="append", index=False)
        announcement_ids = pd.read_sql_query("SELECT url, id AS announcement_id FROM announcements", conn)

        rows = lots.merge(announcement_ids, on="url", how="left", validate="many_to_one")
        rows = rows.assign(lot_no=rows["lot"], expiry=iso_day(rows["expiry"]),
                           days_to_expiry=rows["days_to_expiry"].astype("Int64"))[
            ["announcement_id", "lot_no", "lot_key", "product", "dosage_form", "strength_value", "strength_unit",
             "strength_mg", "expiry", "days_to_expiry"]]
        rows.to_sql("lots", conn, if_exists="append", index=False)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        conn.close()
        os.remove(temp_path)
        raise
    counts = {table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
              for table in ("companies", "announcements", "lots")}
    conn.close()
    os.replace(temp_path, db_path)
    return counts


def read(db_path, sql, params=()):
    """Runs one SELECT and returns a DataFrame."""
    conn = connect(db_path)
    try:
        return pd.read_sql_query(sql, conn, params=params)
    finally:
        conn.close()
