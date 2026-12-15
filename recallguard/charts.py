"""Step 5: charts, each one answering one question. Returned as PNG bytes.

matplotlib draws every chart (through pandas' DataFrame.plot where possible); the reason x year
heatmap uses seaborn, which adds the colour scale and the number in each cell.
CHART_NOTES says the question of each chart and why that chart type was chosen.
"""

import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import seaborn as sns

from . import analysis

ACTION_COLORS = {"RECALL": "#B3261E", "USE_STOPPED": "#E8A33D", "BLOCK_LIFTED": "#1F8A70",
                 "RECALL_CANCELLED": "#5E7C78"}
ACTION_LABELS = {"RECALL": "Recall", "USE_STOPPED": "Use stopped (precaution)",
                 "BLOCK_LIFTED": "Block lifted", "RECALL_CANCELLED": "Recall cancelled"}
INK = "#1D2B2A"
MUTED = "#5E7C78"


def figure(width=7.5, height=4.2):
    fig, ax = plt.subplots(figsize=(width, height), dpi=110)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(colors=INK, labelsize=9)
    return fig, ax


def png(fig):
    buffer = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buffer, format="png")
    plt.close(fig)
    return buffer.getvalue()


def empty(message="No data for these filters"):
    fig, ax = figure()
    ax.axis("off")
    ax.text(0.5, 0.5, message, ha="center", va="center", color=MUTED)
    return png(fig)


def title(ax, text):
    ax.set_title(text, loc="left", color=INK, fontsize=11)


def per_year(db, **filters):
    table = analysis.per_year(db, **filters)
    if table.empty:
        return empty()
    columns = [action for action in ACTION_COLORS if action in table]
    fig, ax = figure()
    table[columns].rename(columns=ACTION_LABELS).plot.bar(
        stacked=True, ax=ax, color=[ACTION_COLORS[c] for c in columns], width=0.8, rot=0)
    ax.set_xlabel(f"last year: until {analysis.overview(db, **filters)['last']}", color=MUTED, fontsize=8)
    ax.set_ylim(0, table[columns].sum(axis=1).max() * 1.3)
    ax.set_ylabel("announcements", color=INK)
    title(ax, "Announcements per year, by what they announce")
    ax.legend(frameon=False, fontsize=8, ncol=2, loc="upper left")
    return png(fig)


def recall_classes(db, **filters):
    counts, total = analysis.recall_classes(db, **filters)
    if total == 0:
        return empty()
    fig, ax = figure(height=3.0)
    bars = ax.bar(counts.index, counts.values,
                  color=["#8FA9A4" if c == "not stated" else "#B3261E" for c in counts.index])
    ax.bar_label(bars, fontsize=8, color=INK)
    ax.set_ylabel("recall announcements", color=INK)
    title(ax, f"Recall class (1 = most serious, A = down to patients) · {total} recalls")
    return png(fig)


def reasons_by_year(db, **filters):
    table = analysis.reasons_by_year(db, **filters)
    if table.empty:
        return empty()
    fig, ax = figure(height=4.6)
    sns.heatmap(table, annot=True, fmt="d", cmap="Reds", linewidths=0.5, cbar_kws={"label": "announcements"},
                annot_kws={"fontsize": 7}, ax=ax)
    ax.set_xlabel("")
    ax.set_ylabel("")
    title(ax, "Why: reason of each announcement, per year")
    return png(fig)


def top_companies(db, **filters):
    table, total = analysis.top_companies(db, **filters)
    if table.empty:
        return empty()
    table = table.iloc[::-1]
    fig, ax = figure(height=4.6)
    bars = ax.barh(table.index.str.slice(0, 38), table["lots"], color="#B3261E")
    ax.bar_label(bars, labels=table["share %"].astype(str) + "%", padding=3, fontsize=8, color=MUTED)
    ax.set_xlabel(f"recalled lots (share of the {total} recalled lots with a known company)", color=INK)
    title(ax, "Companies with the most recalled lots")
    return png(fig)


def dosage_forms(db, **filters):
    counts, total = analysis.dosage_forms(db, **filters)
    if total == 0:
        return empty()
    counts = counts.iloc[::-1]
    fig, ax = figure(height=3.4)
    bars = ax.barh(counts.index, counts.values,
                   color=["#8FA9A4" if name == "form not written" else "#123C3A" for name in counts.index])
    ax.bar_label(bars, labels=counts.astype(str) + " (" + (100 * counts / total).round(1).astype(str) + "%)",
                 padding=3, fontsize=8, color=MUTED)
    ax.set_xlabel(f"recalled lots (out of {total})", color=INK)
    title(ax, "What kind of products are recalled? (dosage form from the product name)")
    return png(fig)


def expiry_at_recall(db, **filters):
    stats, days = analysis.expiry_at_recall(db, **filters)
    if days.empty:
        return empty("No recalled lots with an expiry date")
    months = days / 30.44
    fig, ax = figure()
    ax.hist(months, bins=range(int(months.min()) - 1, int(months.max()) + 2, 3), color="#1F8A70",
            edgecolor="white")
    ax.axvline(stats["median months"], color=INK, linestyle="--", linewidth=1)
    ax.text(stats["median months"], ax.get_ylim()[1] * 0.92, f"  median {stats['median months']} months",
            color=INK, fontsize=8)
    ax.axvline(0, color="#B3261E", linewidth=1)
    ax.set_xlabel("months between the recall and the lot's expiry date (left of red line = already expired)",
                  color=INK, fontsize=8)
    ax.set_ylabel("recalled lots", color=INK)
    title(ax, f"Remaining shelf life at recall ({stats['lots']} of {stats['all recalled lots']} "
              "recalled lots state an expiry)")
    return png(fig)


def precaution_outcomes(db, **filters):
    counts, total = analysis.precaution_outcomes(db, **filters)
    if total == 0:
        return empty("No precautionary stops for these filters")
    order = ["no follow-up announced", "cleared", "recalled"]
    values = counts.reindex(order, fill_value=0)
    fig, ax = figure(height=3.0)
    bars = ax.barh(order, values, color=["#8FA9A4", "#1F8A70", "#B3261E"])
    ax.bar_label(bars, labels=values.astype(str) + " (" + (100 * values / total).round().astype(int).astype(str)
                 + "%)", padding=3, fontsize=8, color=INK)
    ax.set_xlabel(f"lots (out of {total} lots whose use was stopped)", color=INK)
    title(ax, "What happened after a precautionary stop?")
    return png(fig)


CHARTS = {
    "per_year": per_year,
    "recall_classes": recall_classes,
    "reasons_by_year": reasons_by_year,
    "top_companies": top_companies,
    "dosage_forms": dosage_forms,
    "expiry_at_recall": expiry_at_recall,
    "precaution_outcomes": precaution_outcomes,
}

CHART_NOTES = {
    "per_year": "How many announcements each year, and of which kind? Stacked bars: the total per year and "
                "its parts in one bar; years are categories, so bars, not a line.",
    "recall_classes": "How serious are the recalls? A few categories with counts: a plain bar chart with the "
                      "number on each bar ('not stated' in grey, so it is not mistaken for a class).",
    "reasons_by_year": "Why, and did it change over time? Two categories (reason × year) with a count in each "
                       "cell: a heatmap shows the whole table at once; 11 lines on a line chart would cross.",
    "top_companies": "Who? Long company names read best on horizontal bars; the label is the share of all "
                     "recalled lots, so the bar is not read without its denominator.",
    "dosage_forms": "What kind of product? Horizontal bars sorted by size, with the share; lots whose name "
                    "gives no form are kept as their own grey bar instead of being dropped.",
    "expiry_at_recall": "How long before expiry are lots recalled? One number per lot, so a histogram shows the "
                        "shape; the median is marked because a few lots recalled years early pull the mean up.",
    "precaution_outcomes": "Is a precautionary stop usually followed by a recall? Three outcomes of one group "
                           "of lots: bars with count and percentage.",
}
