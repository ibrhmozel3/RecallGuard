"""Reads the cleaned Parquet files for the database, loading only what it needs.

The Parquet files keep every column the cleaning produced, and announcements.parquet keeps
every raw announcement with its status (clean / quarantined / replay). The loader asks
pyarrow for the needed columns only, and for the clean rows only (`filters=`), so the
other columns and rows are never read into memory.
"""

import os

import pandas as pd

ANNOUNCEMENT_COLUMNS = ["url", "date", "product_type", "action", "recall_class", "reason", "company",
                        "company_key", "text"]
LOT_COLUMNS = ["url", "lot", "lot_key", "product", "dosage_form", "strength_value", "strength_unit",
               "strength_mg", "expiry", "days_to_expiry"]


def read_clean(clean_dir):
    """Returns (announcements, lots) ready for database.build."""
    announcements = pd.read_parquet(os.path.join(clean_dir, "announcements.parquet"),
                                    columns=ANNOUNCEMENT_COLUMNS, filters=[("status", "==", "clean")])
    lots = pd.read_parquet(os.path.join(clean_dir, "lots.parquet"), columns=LOT_COLUMNS)
    return announcements, lots
