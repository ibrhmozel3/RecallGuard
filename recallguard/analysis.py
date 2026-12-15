"""Step 4: metrics computed from the database with SQL and pandas.

Every rate is returned together with its denominator, and every average with its median,
because a few extreme values (a lot recalled 5 years before expiry) can pull a mean far
away from the typical case.
"""

import numpy as np
import pandas as pd

from .database import read

LOTS = """
    SELECT l.lot_key, l.lot_no, l.product, l.dosage_form, l.strength_unit, l.expiry, l.days_to_expiry,
           a.date, a.action, a.product_type, a.recall_class, a.reason, a.url, c.name AS company
    FROM lots l
    JOIN announcements a ON a.id = l.announcement_id
    LEFT JOIN companies c ON c.id = a.company_id
"""


def filters_sql(product_type=None, year_from=None, year_to=None, prefix="a."):
    where, params = [], []
    if product_type:
        where.append(f"{prefix}product_type = ?")
        params.append(product_type)
    if year_from:
        where.append(f"substr({prefix}date, 1, 4) >= ?")
        params.append(str(year_from))
    if year_to:
        where.append(f"substr({prefix}date, 1, 4) <= ?")
        params.append(str(year_to))
    return (" WHERE " + " AND ".join(where)) if where else "", params


def lots_table(db, **filters):
    where, params = filters_sql(**filters)
    return read(db, LOTS + where, params)


def announcements_table(db, **filters):
    where, params = filters_sql(**filters)
    return read(db, """SELECT a.*, c.name AS company FROM announcements a
                       LEFT JOIN companies c ON c.id = a.company_id""" + where, params)


def overview(db, **filters):
    ann = announcements_table(db, **filters)
    lots = lots_table(db, **filters)
    recalled = lots.loc[lots["action"] == "RECALL"]
    return {
        "announcements": len(ann),
        "distinct lots": int(lots["lot_key"].nunique()),
        "recalled lots": int(recalled["lot_key"].nunique()),
        "companies": int(ann["company_id"].nunique()),
        "first": ann["date"].min() if len(ann) else "-",
        "last": ann["date"].max() if len(ann) else "-",
    }


def per_year(db, **filters):
    ann = announcements_table(db, **filters)
    ann["year"] = ann["date"].str[:4]
    table = ann.pivot_table(index="year", columns="action", values="id", aggfunc="count", fill_value=0)
    return table.sort_index()


def top_companies(db, limit=10, **filters):
    """Companies by number of distinct recalled lots, with their share of all recalled lots."""
    lots = lots_table(db, **filters)
    recalled = lots.loc[lots["action"] == "RECALL"].drop_duplicates(subset="lot_key")
    counts = recalled.groupby("company").size().sort_values(ascending=False)
    total = int(counts.sum())
    result = counts.head(limit).rename("lots").to_frame()
    result["share %"] = (100 * result["lots"] / total).round(1) if total else 0.0
    return result, total


def recall_classes(db, **filters):
    ann = announcements_table(db, **filters)
    recalls = ann.loc[ann["action"] == "RECALL"]
    return recalls["recall_class"].fillna("not stated").value_counts().sort_index(), len(recalls)


def reasons(db, **filters):
    ann = announcements_table(db, **filters)
    return ann["reason"].fillna("not stated").value_counts()


def outliers_iqr(values):
    """Values outside 1.5 × IQR from the quartiles (the boxplot rule)."""
    if len(values) < 4:
        return values.iloc[0:0]
    q1, q3 = values.quantile(0.25), values.quantile(0.75)
    spread = q3 - q1
    return values[(values < q1 - 1.5 * spread) | (values > q3 + 1.5 * spread)]


def expiry_at_recall(db, **filters):
    """How long recalled lots still had before expiry, one value per distinct lot."""
    lots = lots_table(db, **filters)
    recalled = lots.loc[(lots["action"] == "RECALL") & lots["days_to_expiry"].notna()]
    recalled = recalled.drop_duplicates(subset="lot_key")
    days = recalled["days_to_expiry"].astype(float)
    all_recalled = int(lots.loc[lots["action"] == "RECALL", "lot_key"].nunique())
    if days.empty:
        return {"lots": 0, "all recalled lots": all_recalled}, days
    out = outliers_iqr(days)
    return {
        "lots": len(days),
        "all recalled lots": all_recalled,
        "median months": round(float(days.median()) / 30.44, 1),
        "mean months": round(float(days.mean()) / 30.44, 1),
        "already expired": int((days < 0).sum()),
        "within 6 months of expiry": int(((days >= 0) & (days <= 183)).sum()),
        "outliers": len(out),
        "outlier range months": (round(float(out.min()) / 30.44, 1), round(float(out.max()) / 30.44, 1))
        if len(out) else None,
    }, days


def precaution_outcomes(db, **filters):
    """What happened to lots whose use was stopped as a precaution (USE_STOPPED).
    A crosstab gives one row per lot and one column per action; numpy.select picks the outcome."""
    lots = lots_table(db, **filters)
    events = pd.crosstab(lots["lot_key"], lots["action"]).reindex(
        columns=["USE_STOPPED", "RECALL", "BLOCK_LIFTED", "RECALL_CANCELLED"], fill_value=0) > 0
    stopped = events[events["USE_STOPPED"]]
    outcome = pd.Series(np.select([stopped["RECALL"], stopped["BLOCK_LIFTED"] | stopped["RECALL_CANCELLED"]],
                                  ["recalled", "cleared"], "no follow-up announced"), index=stopped.index)
    return outcome.value_counts(), len(stopped)


def dosage_forms(db, **filters):
    """Distinct recalled lots per dosage form; lots whose product name gives no form are counted apart."""
    lots = lots_table(db, **filters)
    recalled = lots.loc[lots["action"] == "RECALL"].drop_duplicates(subset="lot_key")
    return recalled["dosage_form"].fillna("form not written").value_counts(), len(recalled)


def reasons_by_year(db, **filters):
    """Announcements per reason and year (a crosstab), reasons ordered by their total."""
    ann = announcements_table(db, **filters)
    table = pd.crosstab(ann["reason"].fillna("not stated"), ann["date"].str[:4])
    return table.loc[table.sum(axis=1).sort_values(ascending=False).index]


def find_lot(db, query, limit=50):
    """Lots whose number or product contains the query (case-insensitive)."""
    like = f"%{query.strip()}%"
    return read(db, LOTS + " WHERE l.lot_no LIKE ? OR l.product LIKE ? OR c.name LIKE ? "
                           "ORDER BY a.date DESC LIMIT ?", (like, like, like, limit))


def latest(db, limit=5):
    return read(db, """SELECT a.date, a.action, a.product_type, c.name AS company, a.url,
                              (SELECT COUNT(*) FROM lots l WHERE l.announcement_id = a.id) AS lots
                       FROM announcements a LEFT JOIN companies c ON c.id = a.company_id
                       ORDER BY a.date DESC LIMIT ?""", (limit,))
