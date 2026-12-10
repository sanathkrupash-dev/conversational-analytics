"""Check the semantic layer locally, before any Snowflake account exists.

1. Ossie document (dbt/target/osi_document.json, written by `dbt parse`):
   - spec version is 0.1.1 (the version Snowflake's loader accepts)
   - every relationship points at the primary key of the table it references
   - every metric only uses columns that exist in the DuckDB marts
2. Metric values: every Ossie metric is computed on DuckDB straight from its Ossie
   expression and compared with the same number computed from the reporting marts.
3. Snowflake semantic view (dbt/models/semantic/sv_sales.sql) defines the same metric names
   as the Ossie document, so the two publishing paths stay in sync.
4. Verified queries in the semantic view do not repeat eval questions (no answer leakage).
5. After prepare_ossie_for_snowflake.py, every metric formula references declared Ossie fields
   (Snowflake's loader rejects the rest as "derived" metrics).

Usage: python scripts/validate_semantic_layer.py   (after `make build`)
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import duckdb
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
OSI = ROOT / "dbt" / "target" / "osi_document.json"
SV = ROOT / "dbt" / "models" / "semantic" / "sv_sales.sql"
GOLDEN = ROOT / "evals" / "golden_questions.yml"
DB = ROOT / "conversational_analytics.duckdb"

# The same numbers, computed independently from the reporting marts.
MART_CHECKS = {
    "revenue": "select sum(revenue_usd) from marts.mart_sales_performance",
    "won_deals": "select sum(won_deals) from marts.mart_sales_performance",
    "lost_deals": "select sum(lost_deals) from marts.mart_sales_performance",
    "closed_deals": "select sum(closed_deals) from marts.mart_sales_performance",
    "win_rate": "select sum(won_deals) * 1.0 / sum(closed_deals) from marts.mart_sales_performance",
    "avg_deal_size": "select sum(revenue_usd) / sum(won_deals) from marts.mart_sales_performance",
    "total_days_to_close": "select sum(total_days_to_close) from marts.mart_sales_performance",
    "avg_days_to_close": "select sum(total_days_to_close) * 1.0 / sum(closed_deals) from marts.mart_sales_performance",
    "new_logos": "select count(*) from marts.mart_new_logos",
    "open_opportunities": "select count(*) from marts.mart_pipeline",
    "pipeline_value": "select sum(pipeline_value_usd) from marts.mart_pipeline",
    "opportunities": "select (select count(*) from marts.mart_pipeline) + (select sum(closed_deals) from marts.mart_sales_performance)",
    "leads": "select sum(leads) from marts.mart_conversion_funnel",
    "converted_leads": "select sum(opportunities) from marts.mart_conversion_funnel",
    "leads_won": "select sum(won_deals) from marts.mart_conversion_funnel",
    "lead_new_logos": "select sum(new_logo_wins) from marts.mart_conversion_funnel",
    "lead_conversion_rate": "select sum(opportunities) * 1.0 / sum(leads) from marts.mart_conversion_funnel",
    "lead_to_win_rate": "select sum(won_deals) * 1.0 / sum(leads) from marts.mart_conversion_funnel",
}

errors: list[str] = []


def check(ok: bool, msg: str):
    print(("  ok    " if ok else "  FAIL  ") + msg)
    if not ok:
        errors.append(msg)


def expr(obj) -> str:
    return obj["expression"]["dialects"][0]["expression"]


def main():
    for path, hint in [(OSI, "run `make build` (dbt parse writes it)"), (DB, "run `make build`")]:
        if not path.exists():
            sys.exit(f"{path} not found: {hint}")
    doc = json.loads(OSI.read_text())
    con = duckdb.connect(str(DB), read_only=True)
    model = doc["semantic_model"][0]
    datasets = {d["name"]: d for d in model["datasets"]}
    metrics = {m["name"]: expr(m) for m in model["metrics"]}

    print("1. Ossie document")
    check(doc.get("version") == "0.1.1", f"spec version is 0.1.1 (got {doc.get('version')})")
    for r in model.get("relationships", []):
        pk = datasets[r["to"]].get("primary_key")
        check(r["to_columns"] == pk, f"relationship {r['name']} references the primary key of {r['to']}")
    columns = {}
    for name, d in datasets.items():
        table = d["source"].replace('"', "").split(".")[-1]
        columns[name] = {row[0] for row in con.execute(
            "select column_name from information_schema.columns where table_schema = 'marts' and table_name = ?", [table]).fetchall()}
    for name, e in metrics.items():
        refs = re.findall(r"\b([a-z_]+)\.([a-z_]+)\b", e)
        bad = [f"{t}.{c}" for t, c in refs if t not in datasets or c not in columns[t]]
        check(bool(refs) and not bad, f"metric {name} uses qualified, existing columns {bad or ''}".rstrip())

    print("2. Metric values: Ossie expression on DuckDB vs reporting marts")
    for name, e in sorted(metrics.items()):
        tables = sorted({t for t in re.findall(r"\b([a-z_]+)\.[a-z_]+\b", e) if t in datasets})
        if len(tables) != 1 or name not in MART_CHECKS:
            check(False, f"metric {name}: no single-table check defined")
            continue
        source = datasets[tables[0]]["source"]
        got = con.execute(f"select {e} from {source} as {tables[0]}").fetchone()[0]
        want = con.execute(MART_CHECKS[name]).fetchone()[0]
        check(math.isclose(float(got), float(want), rel_tol=1e-9), f"{name} = {float(got):,.4f} (marts: {float(want):,.4f})")
    missing = sorted(set(MART_CHECKS) - set(metrics))
    check(not missing, f"every mart check has an Ossie metric {missing or ''}".rstrip())

    print("3. Snowflake semantic view matches the Ossie metrics")
    sv = SV.read_text()
    block = sv.split("METRICS (", 1)[1].split("\nCOMMENT", 1)[0]
    sv_metrics = set(re.findall(r"^\s+[a-z_]+\.([a-z_]+) AS", block, flags=re.M))
    check(sv_metrics == set(metrics),
          f"same metric names (only in sv_sales: {sorted(sv_metrics - set(metrics))}, only in Ossie: {sorted(set(metrics) - sv_metrics)})")

    print("4. Verified queries do not leak eval questions")
    golden = [c["question"] for c in yaml.safe_load(GOLDEN.read_text())["cases"]]
    words = lambda s: set(re.findall(r"[a-z0-9]+", s.lower()))
    for vq in re.findall(r"QUESTION '([^']+)'", sv):
        overlap = max(len(words(vq) & words(g)) / len(words(vq) | words(g)) for g in golden)
        check(overlap < 0.6, f"verified query '{vq}' is not an eval question (max word overlap {overlap:.0%})")

    print("5. Ossie document is loadable by Snowflake (metrics reference declared fields)")
    from prepare_ossie_for_snowflake import metrics_on_fields, unresolved_refs

    bad = unresolved_refs(metrics_on_fields(doc))
    check(not bad, f"every metric formula uses declared fields {bad or ''}".rstrip())

    print()
    if errors:
        sys.exit(f"{len(errors)} check(s) failed")
    print("All semantic layer checks passed.")


if __name__ == "__main__":
    main()
