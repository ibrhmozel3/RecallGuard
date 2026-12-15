"""RecallGuard dashboard (Flask). Run after the pipeline:

    python pipeline.py all
    python web.py              then open http://127.0.0.1:5000

Pages:
    /                 dashboard: key numbers, latest announcements, charts, cleaning funnel
    /lots?q=...       "is my lot recalled?" search by lot number, product or company
    /pipeline         the whole pipeline: messy raw data, every cleaning fix, Parquet files, database
    /report           the cleaning report
    /chart/<name>.png one chart, with the same filters as the dashboard
"""

import json
import os
import sqlite3
import sys
from datetime import date, datetime

import pandas as pd
from flask import Flask, Response, abort, render_template_string, request

from recallguard import analysis, charts

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(ROOT, "data", "recallguard.db")
CLEAN_DIR = os.path.join(ROOT, "data", "clean")
RAW_PATH = os.path.join(ROOT, "data", "raw", "announcements.jsonl")
SUMMARY_PATH = os.path.join(CLEAN_DIR, "summary.json")
STEPS_PATH = os.path.join(CLEAN_DIR, "steps.json")
REPORT_PATH = os.path.join(ROOT, "CLEANING_REPORT.md")
PRODUCT_TYPES = {"DRUG": "Medicines", "BIOCIDE": "Biocides (disinfectants)", "DEVICE": "Medical devices",
                 "COSMETIC": "Cosmetics"}
ACTION_NAMES = {"RECALL": "Recall", "USE_STOPPED": "Use stopped", "BLOCK_LIFTED": "Block lifted",
                "RECALL_CANCELLED": "Recall cancelled", None: "Other"}
NEW_DAYS = 30

app = Flask(__name__)

LAYOUT = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>RecallGuard</title>
<style>
  :root { --ink:#1D2B2A; --muted:#5E7C78; --bg:#F6F8F7; --card:#fff; --red:#B3261E; --green:#1F8A70; --amber:#E8A33D; }
  * { box-sizing: border-box; }
  body { margin:0; font-family: system-ui, -apple-system, Segoe UI, sans-serif; color:var(--ink); background:var(--bg); }
  header { background:#123C3A; color:#fff; padding:14px 24px; display:flex; gap:24px; align-items:baseline; flex-wrap:wrap; }
  header b { font-size:20px; } header a { color:#D7E8E2; text-decoration:none; }
  main { max-width:1200px; margin:0 auto; padding:20px 16px 40px; }
  .card { background:var(--card); border-radius:10px; padding:16px; box-shadow:0 1px 3px rgba(0,0,0,.06); }
  .grid { display:grid; gap:16px; grid-template-columns:repeat(auto-fit, minmax(460px, 1fr)); margin-top:16px; align-items:start; }
  @media (max-width: 520px) { .grid { grid-template-columns:1fr; } }
  .kpis { display:grid; gap:12px; grid-template-columns:repeat(auto-fit, minmax(150px, 1fr)); }
  .kpi b { display:block; font-size:28px; } .kpi span { color:var(--muted); font-size:13px; }
  img { width:100%; height:auto; }
  table { width:100%; border-collapse:collapse; font-size:14px; }
  th, td { text-align:left; padding:6px 8px; border-bottom:1px solid #E3EAE7; vertical-align:top; }
  .alert { background:#FDECEA; border-radius:10px; padding:12px 16px; margin-bottom:16px; }
  .alert b { color:var(--red); }
  .tag { font-size:12px; padding:2px 8px; border-radius:10px; background:#EEF4F2; white-space:nowrap; }
  .tag.RECALL { background:#FDECEA; color:var(--red); } .tag.USE_STOPPED { background:#FBEFD9; }
  .tag.BLOCK_LIFTED, .tag.RECALL_CANCELLED { background:#E3F3EE; color:var(--green); }
  form.filters { display:flex; gap:10px; flex-wrap:wrap; align-items:end; margin-bottom:16px; }
  label { font-size:13px; color:var(--muted); display:flex; flex-direction:column; gap:4px; }
  input, select, button { font:inherit; padding:6px 8px; border:1px solid #C9D6D2; border-radius:6px; }
  button { background:#123C3A; color:#fff; border:0; cursor:pointer; }
  .muted { color:var(--muted); font-size:13px; } .error { color:var(--red); }
  pre { white-space:pre-wrap; font-size:13px; }
  .funnel td:last-child { text-align:right; }
  .note { color:var(--muted); font-size:13px; margin:6px 2px 0; }
  .flow { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin:8px 0 16px; }
  .flow span { background:#123C3A; color:#fff; padding:6px 12px; border-radius:16px; font-size:14px; }
  .flow i { color:var(--muted); font-style:normal; }
  .step { margin-top:16px; } .step h3 { margin:0 0 4px; }
  .fix { border-left:3px solid var(--red); padding:4px 12px; margin:10px 0; }
  .fix b { color:var(--red); }
  code { background:#EEF4F2; padding:1px 4px; border-radius:4px; font-size:13px; }
  .before { color:var(--red); } .after { color:var(--green); }
  .scroll { overflow-x:auto; }
</style></head><body>
<header><b>RecallGuard</b><span>Drug recall announcements of TİTCK, cleaned and analysed</span>
<a href="/">Dashboard</a><a href="/lots">Is my lot recalled?</a><a href="/pipeline">Pipeline</a><a href="/report">Cleaning report</a></header>
<main>{{ body|safe }}</main></body></html>"""

DASHBOARD = """
{% for msg in messages %}<p class="error">{{ msg }}</p>{% endfor %}
{% if new %}<div class="alert"><b>ALERT:</b> {{ new|length }} announcement(s) in the last {{ new_days }} days.
  Newest: {{ new[0].company or "unknown company" }} – {{ action_names.get(new[0].action, "Other") }} on {{ new[0].date }}.
  Next step: <a href="/lots?q={{ new[0].company or '' }}">check your stock for this company's lots</a>.</div>{% endif %}
<form class="filters">
  <label>Product type<select name="type"><option value="">All</option>
    {% for key, name in types.items() %}<option value="{{ key }}" {% if key == f.product_type %}selected{% endif %}>{{ name }}</option>{% endfor %}
  </select></label>
  <label>From year<input name="from" size="6" value="{{ f.year_from or '' }}"></label>
  <label>To year<input name="to" size="6" value="{{ f.year_to or '' }}"></label>
  <button>Apply</button> <a class="muted" href="/">reset</a>
</form>
<div class="kpis">
  <div class="card kpi"><b>{{ o["announcements"] }}</b><span>announcements</span></div>
  <div class="card kpi"><b>{{ o["recalled lots"] }}</b><span>lots recalled</span></div>
  <div class="card kpi"><b>{{ o["distinct lots"] }}</b><span>lots named in any announcement</span></div>
  <div class="card kpi"><b>{{ o["companies"] }}</b><span>companies</span></div>
  <div class="card kpi"><b>{{ e.get("median months", "–") }}</b><span>median months left before expiry at recall
    (mean {{ e.get("mean months", "–") }})</span></div>
  <div class="card kpi"><b>{{ o["first"][:4] }}–{{ o["last"][:4] }}</b><span>{{ o["first"] }} to {{ o["last"] }}</span></div>
</div>
<div class="grid">
  {% for name in chart_names %}<div class="card"><img src="/chart/{{ name }}.png?{{ query }}" alt="{{ name }} chart">
    <p class="note">{{ notes[name] }}</p></div>{% endfor %}
  <div class="card"><h3>Latest announcements</h3><table>
    {% for row in latest %}<tr><td>{{ row.date }}</td><td><span class="tag {{ row.action }}">{{ action_names.get(row.action, "Other") }}</span></td>
      <td>{{ row.company or "–" }}<br><span class="muted">{{ row.lots }} lot(s) · <a href="{{ row.url }}">source</a></span></td></tr>{% endfor %}
  </table></div>
  {% if summary %}<div class="card"><h3>From raw data to clean data</h3><table class="funnel">
    <tr><td>Announcements downloaded</td><td>{{ summary["raw announcements"] }}</td></tr>
    <tr><td>− replays removed</td><td>{{ summary["removed as replays"] }}</td></tr>
    <tr><td>− quarantined (no text, no date, or not a recall)</td><td>{{ summary["quarantined"] }}</td></tr>
    <tr><td><b>Clean announcements</b></td><td><b>{{ summary["clean announcements"] }}</b></td></tr>
    <tr><td>Lot rows extracted</td><td>{{ summary["lot rows"] }}</td></tr>
    <tr><td>Companies after unifying spellings</td><td>{{ summary["companies"] }}</td></tr>
    <tr><td>Fixes applied</td><td>{{ summary["fixes applied"] }}</td></tr>
  </table><p class="muted">Every fix is shown on the <a href="/pipeline">pipeline page</a> and in the
  <a href="/report">cleaning report</a>.</p></div>{% endif %}
</div>
<p class="muted">Precautionary stops: {{ p_total }} lots. Expiry statistics use {{ e.get("lots", 0) }} of
{{ e.get("all recalled lots", 0) }} recalled lots (the others state no expiry date).
Source: titck.gov.tr announcements. Outliers by the 1.5 × IQR rule: {{ e.get("outliers", 0) }}.</p>
"""

LOTS = """
<h2>Is my lot recalled?</h2>
<p class="muted">Search by lot number, product name or company. Every announcement that names the lot is listed,
so you can see if a block was lifted or a recall cancelled later.</p>
<form class="filters"><label>Lot, product or company<input name="q" size="32" value="{{ q }}" autofocus></label><button>Search</button></form>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
{% if q and not error %}
  {% if rows %}
  {% if recalled %}<div class="alert"><b>ALERT:</b> {{ recalled|length }} matching lot(s) were recalled:
    {{ recalled|join(", ") }}. Next step: take these lots off the shelf and return them to the supplier.</div>{% endif %}
  <div class="card"><table><tr><th>Date</th><th>Action</th><th>Lot</th><th>Product</th><th>Expiry</th><th>Company</th></tr>
  {% for r in rows %}<tr><td>{{ r.date }}</td><td><span class="tag {{ r.action }}">{{ action_names.get(r.action, "Other") }}</span></td>
    <td><b>{{ r.lot_no }}</b></td><td>{{ r.product or "–" }}</td><td>{{ r.expiry or "–" }}</td>
    <td>{{ r.company or "–" }} · <a href="{{ r.url }}">source</a></td></tr>{% endfor %}
  </table></div>
  {% else %}<p>No announcement mentions "{{ q }}".</p>{% endif %}
{% endif %}
"""


def page(template, **values):
    body = render_template_string(template, action_names=ACTION_NAMES, **values)
    return render_template_string(LAYOUT, body=body)


def read_filters(args):
    """Reads the filter form. Bad values are ignored and reported, never passed to SQL."""
    messages, filters = [], {"product_type": None, "year_from": None, "year_to": None}
    kind = args.get("type", "")
    if kind:
        if kind in PRODUCT_TYPES:
            filters["product_type"] = kind
        else:
            messages.append("Unknown product type ignored.")
    for key, name in (("from", "year_from"), ("to", "year_to")):
        text = args.get(key, "").strip()
        if text:
            if text.isdigit() and len(text) == 4 and 2015 <= int(text) <= 2100:
                filters[name] = int(text)
            else:
                messages.append(f"Year '{text[:10]}' ignored: use 4 digits between 2015 and 2100.")
    return filters, messages


def require_database():
    if not os.path.exists(DB_PATH):
        abort(503, "No database yet. Run: python pipeline.py all")


@app.errorhandler(503)
def not_ready(error):
    return page("<p class='error'>{{ message }}</p>", message=error.description), 503


@app.route("/")
def dashboard():
    require_database()
    filters, messages = read_filters(request.args)
    latest = analysis.latest(DB_PATH, 6).to_dict("records")
    cutoff = date.today().toordinal() - NEW_DAYS
    new = [row for row in latest if datetime.strptime(row["date"], "%Y-%m-%d").toordinal() >= cutoff]
    expiry, _ = analysis.expiry_at_recall(DB_PATH, **filters)
    _, p_total = analysis.precaution_outcomes(DB_PATH, **filters)
    summary = None
    if os.path.exists(SUMMARY_PATH):
        with open(SUMMARY_PATH, encoding="utf-8") as f:
            summary = json.load(f)
    query = "&".join(f"{k}={v}" for k, v in (("type", filters["product_type"]), ("from", filters["year_from"]),
                                              ("to", filters["year_to"])) if v)
    return page(DASHBOARD, messages=messages, f=filters, types=PRODUCT_TYPES, o=analysis.overview(DB_PATH, **filters),
                e=expiry, p_total=p_total, latest=latest, new=new, new_days=NEW_DAYS, summary=summary,
                chart_names=list(charts.CHARTS), notes=charts.CHART_NOTES, query=query)


@app.route("/chart/<name>.png")
def chart(name):
    require_database()
    if name not in charts.CHARTS:
        abort(404)
    filters, _ = read_filters(request.args)
    return Response(charts.CHARTS[name](DB_PATH, **filters), mimetype="image/png")


@app.route("/lots")
def lots():
    require_database()
    q = request.args.get("q", "").strip()
    error, rows, recalled = None, [], []
    if q:
        if len(q) < 3 or len(q) > 60 or not q.isprintable():
            error = "Type 3 to 60 normal characters."
        else:
            found = analysis.find_lot(DB_PATH, q)
            rows = found.to_dict("records")
            recalled = sorted(found.loc[found["action"] == "RECALL", "lot_no"].unique())
    return page(LOTS, q=q, rows=rows, recalled=recalled, error=error)


PIPELINE = """
<h2>The pipeline, from messy data to the dashboard</h2>
<div class="flow"><span>1. fetch</span><i>→</i><span>2. clean ({{ summary["fixes applied"] }} fixes)</span><i>→</i>
  <span>3. Parquet</span><i>→</i><span>4. SQLite</span><i>→</i><span>5. dashboard</span></div>

<div class="card"><h3>1. Raw data: {{ raw_count }} announcements as published on titck.gov.tr</h3>
<p class="muted">Saved unchanged in <code>data/raw/announcements.jsonl</code> by <code>python pipeline.py fetch</code>.
Invisible characters are shown as <code>⟨U+202A⟩</code>; an empty date block as <code>(empty)</code>.</p>
<div class="scroll"><table><tr><th>title</th><th>published</th><th>body (start)</th></tr>
{% for r in raw %}<tr><td>{{ r.title }}</td><td>{{ r.published }}</td><td>{{ r.body }}</td></tr>{% endfor %}
</table></div></div>

<div class="card step"><h3>2. Cleaning: {{ summary["fixes applied"] }} fixes in {{ steps|length }} steps</h3>
<p class="muted">Code: <code>recallguard/cleaning.py</code> and <code>recallguard/extract.py</code>. Every fix is a pandas
column operation; no loop over rows.</p></div>
{% for step in steps %}<div class="card step">
  <h3>Step {{ loop.index }}: {{ step.title }}</h3>
  <p class="muted">Rows {{ step.before }} → {{ step.after }} · pandas:
    {% for name in step.functions %}<code>{{ name }}</code> {% endfor %}</p>
  {% for fix in step.fixes %}<div class="fix"><b>Fix {{ fix.number }}.</b> {{ fix.problem }}<br>
    <span class="muted">Caused:</span> {{ fix.caused }}<br><span class="muted">Did:</span> {{ fix.fix }}</div>{% endfor %}
  {% if step.examples %}<div class="scroll"><table><tr><th>before</th><th>after</th></tr>
    {% for b, a in step.examples %}<tr><td class="before"><code>{{ b }}</code></td><td class="after"><code>{{ a }}</code></td></tr>{% endfor %}
  </table></div>{% endif %}
  {% if step.counts %}<details><summary class="muted">counts</summary><table>
    {% for k, v in step.counts.items() %}<tr><td>{{ k }}</td><td>{{ v }}</td></tr>{% endfor %}</table></details>{% endif %}
</div>{% endfor %}

<div class="card step"><h3>3. Parquet files</h3>
<p class="muted"><code>clean</code> writes every raw announcement with its status, and one row per lot.
<code>load</code> reads only the needed columns and only the clean rows:
<code>pd.read_parquet(path, columns=[…], filters=[("status", "==", "clean")])</code>.</p>
<table><tr><th>file</th><th>size</th><th>rows</th><th>columns</th></tr>
{% for f in parquet %}<tr><td>{{ f.name }}</td><td>{{ f.size }}</td><td>{{ f.rows }}</td><td class="muted">{{ f.columns }}</td></tr>{% endfor %}
</table><p class="muted">Status of the raw announcements: {% for k, v in status.items() %}{{ k }} {{ v }}{% if not loop.last %}, {% endif %}{% endfor %}.</p></div>

<div class="card step"><h3>4. SQLite database</h3>
<p class="muted"><code>data/recallguard.db</code>, rebuilt in one transaction. Foreign keys, CHECK and UNIQUE constraints
reject bad rows.</p>
<table><tr><th>table</th><th>rows</th><th>definition</th></tr>
{% for t in tables %}<tr><td>{{ t.name }}</td><td>{{ t.rows }}</td><td><pre>{{ t.sql }}</pre></td></tr>{% endfor %}
</table></div>

<div class="card step"><h3>5. Dashboard</h3><p><a href="/">Open the dashboard</a> · <a href="/lots">search a lot</a>.</p></div>
"""


def pipeline_data():
    """Everything the pipeline page shows, read from the files each step wrote."""
    raw = pd.read_json(RAW_PATH, lines=True, dtype=False)
    messy = raw["body"].str.contains("[\u202a\u202c]", regex=True).fillna(False) & (raw["published"].fillna("") == "")
    shown = raw[messy].head(3).assign(
        published=lambda x: x["published"].fillna("").replace("", "(empty)"),
        body=lambda x: x["body"].str.slice(0, 260).str.replace("\u202a", "⟨U+202A⟩").str.replace("\u202c", "⟨U+202C⟩")
        .str.replace("\xa0", "⟨NBSP⟩") + "…")
    with open(STEPS_PATH, encoding="utf-8") as f:
        steps = json.load(f)
    parquet = [{"name": name, "size": f"{os.path.getsize(os.path.join(CLEAN_DIR, name)) / 1024:.0f} KB",
                "rows": len(frame), "columns": ", ".join(frame.columns)}
               for name, frame in ((name, pd.read_parquet(os.path.join(CLEAN_DIR, name)))
                                   for name in ("announcements.parquet", "lots.parquet"))]
    status = pd.read_parquet(os.path.join(CLEAN_DIR, "announcements.parquet"), columns=["status"])["status"]
    conn = sqlite3.connect(DB_PATH)
    try:
        tables = pd.read_sql_query("SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY rowid", conn)
        rows = pd.read_sql_query("""SELECT 'companies' AS name, COUNT(*) AS rows FROM companies
                                    UNION ALL SELECT 'announcements', COUNT(*) FROM announcements
                                    UNION ALL SELECT 'lots', COUNT(*) FROM lots""", conn)
        tables = tables.merge(rows, on="name", how="left")
    finally:
        conn.close()
    return {"raw_count": len(raw), "raw": shown.to_dict("records"), "steps": steps, "parquet": parquet,
            "status": status.value_counts().to_dict(), "tables": tables.to_dict("records")}


@app.route("/pipeline")
def pipeline():
    require_database()
    if not os.path.exists(STEPS_PATH) or not os.path.exists(SUMMARY_PATH):
        abort(503, "No cleaning results yet. Run: python pipeline.py all")
    with open(SUMMARY_PATH, encoding="utf-8") as f:
        summary = json.load(f)
    return page(PIPELINE, summary=summary, **pipeline_data())



@app.route("/report")
def report():
    if not os.path.exists(REPORT_PATH):
        abort(503, "No cleaning report yet. Run: python pipeline.py clean")
    with open(REPORT_PATH, encoding="utf-8") as f:
        return page("<div class='card'><pre>{{ text }}</pre></div>", text=f.read())


def main():
    if sys.version_info < (3, 12):
        print("error: RecallGuard needs Python 3.12 or newer", file=sys.stderr)
        return 1
    if not os.path.exists(DB_PATH):
        print("error: no database yet. Run first: python pipeline.py all", file=sys.stderr)
        return 1
    print("Dashboard: http://127.0.0.1:5000  (stop with Ctrl+C)")
    app.run(host="127.0.0.1", port=5000, debug=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
