"""Rewrite the Ossie document so Snowflake's loader attaches each metric to its table.

Found on the trial with `make sf-diagnose` (2026-12-10): SYSTEM$CREATE_SEMANTIC_VIEW_FROM_OSSIE_YAML
puts a metric on a logical table only when its formula references *fields declared in that
dataset*. dbt exports formulas on raw columns (SUM(opportunities.won_flag)) while the declared
field is the measure (won_deal_count, whose expression is won_flag). The loader then treats the
metric as a model-level "derived" metric, and derived metrics can't aggregate columns:

  Unsupported expression in the definition of derived metric CONVERTED_LEADS

The fix: rewrite table.column to table.<field whose expression is that column>, which gives the
same numbers. Only metric formulas change; datasets and relationships are untouched.

  python scripts/prepare_ossie_for_snowflake.py   # writes dbt/target/osi_document_snowflake.json
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dbt" / "target" / "osi_document.json"
OUT = ROOT / "dbt" / "target" / "osi_document_snowflake.json"
REF = re.compile(r"\b([a-z_]+)\.([a-z_]+)\b")


def expr(o) -> str:
    return o["expression"]["dialects"][0]["expression"]


def field_index(model: dict) -> dict[tuple[str, str], set[str]]:
    """(dataset, column or field name) -> field names it can be referenced by."""
    idx: dict[tuple[str, str], list[str]] = {}
    for d in model["datasets"]:
        for f in d["fields"]:
            idx.setdefault((d["name"], f["name"]), []).insert(0, f["name"])  # a field named like the column wins
            idx.setdefault((d["name"], expr(f)), []).append(f["name"])
    return idx


def metrics_on_fields(doc: dict) -> dict:
    doc = copy.deepcopy(doc)
    model = doc["semantic_model"][0]
    idx = field_index(model)

    def to_field(m: re.Match) -> str:
        table, col = m.group(1), m.group(2)
        names = idx.get((table, col))
        return f"{table}.{names[0]}" if names else m.group(0)

    for m in model["metrics"]:
        new = REF.sub(to_field, expr(m))
        for d in m["expression"]["dialects"]:
            d["expression"] = new
    return doc


def unresolved_refs(doc: dict) -> list[str]:
    """Metric references that are not declared fields (each would make the loader fail)."""
    model = doc["semantic_model"][0]
    fields = {(d["name"], f["name"]) for d in model["datasets"] for f in d["fields"]}
    return [f"{m['name']}: {t}.{c}" for m in model["metrics"] for t, c in REF.findall(expr(m)) if (t, c) not in fields]


def main():
    if not SRC.exists():
        sys.exit(f"{SRC} not found: run dbt first (make sf-build or make build)")
    doc = metrics_on_fields(json.loads(SRC.read_text()))
    bad = unresolved_refs(doc)
    if bad:
        sys.exit("metric formulas reference columns with no Ossie field, Snowflake would reject them:\n  " + "\n  ".join(bad))
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(doc['semantic_model'][0]['metrics'])} metrics on declared fields")


if __name__ == "__main__":
    main()
