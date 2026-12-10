"""Find out which form of the Ossie document Snowflake's loader accepts.

`make sf-publish` failed on the trial with:
  Unsupported expression in the definition of derived metric CONVERTED_LEADS

Ossie metrics live at model level, not under a dataset, so the loader has to work out which
logical table each metric belongs to. When it can't, it makes a *derived* metric, and derived
metrics may only combine other metrics, not aggregate columns. Snowflake doesn't document how
it decides, so this script asks it: it tries several rewrites of the same document, each as a
throwaway view, and prints which ones load. Then it drops the throwaway views.

  Variants tried (whole document):
    original        the document exactly as dbt wrote it
    field_names     metric formulas use the dataset's field names (leads.converted_lead_count)
                    instead of raw columns (leads.converted_flag). This is the one that loaded
                    on 2026-12-10; scripts/prepare_ossie_for_snowflake.py now does it for publish.
    no_collisions   metrics named like a dataset ("leads", "opportunities") renamed, so
                    "leads.x" can't be read as a metric reference
    both            field_names + no_collisions
  Then each metric alone with the original document, to list exactly which ones fail.

  python scripts/diagnose_ossie.py        (make sf-diagnose; uses the TRANSFORMER role)
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from analyst.env import load_dotenv  # noqa: E402

OSI = ROOT / "dbt" / "target" / "osi_document.json"
SCRATCH = "ossie_diag"


def expr(o) -> str:
    return o["expression"]["dialects"][0]["expression"]


def set_expr(o, e: str):
    for d in o["expression"]["dialects"]:
        d["expression"] = e


def field_names(doc: dict) -> dict:
    """Rewrite table.column in metric formulas to table.<field whose expression is that column>."""
    doc = copy.deepcopy(doc)
    model = doc["semantic_model"][0]
    by_col = {}
    for d in model["datasets"]:
        for f in d["fields"]:
            by_col.setdefault((d["name"], expr(f)), f["name"])
    for m in model["metrics"]:
        set_expr(m, re.sub(r"\b([a-z_]+)\.([a-z_]+)\b",
                           lambda x: f"{x.group(1)}.{by_col.get((x.group(1), x.group(2)), x.group(2))}", expr(m)))
    return doc


def no_collisions(doc: dict) -> dict:
    doc = copy.deepcopy(doc)
    model = doc["semantic_model"][0]
    datasets = {d["name"] for d in model["datasets"]}
    for m in model["metrics"]:
        if m["name"] in datasets:
            m["name"] = f"total_{m['name']}"
    return doc


def named(doc: dict, name: str) -> dict:
    doc = copy.deepcopy(doc)
    doc["semantic_model"][0]["name"] = name
    return doc


def main():
    load_dotenv()
    import snowflake.connector

    env = os.environ
    con = snowflake.connector.connect(
        account=env["SNOWFLAKE_ACCOUNT"], user=env["SNOWFLAKE_USER"],
        private_key_file=os.path.expanduser(env["SNOWFLAKE_PRIVATE_KEY_PATH"]),
        role=env.get("SNOWFLAKE_ROLE", "TRANSFORMER"), warehouse=env.get("SNOWFLAKE_WAREHOUSE", "TRANSFORM_XS"),
        database=env.get("SNOWFLAKE_DATABASE", "CONVO_ANALYTICS"),
    )
    cur = con.cursor()
    db = cur.execute("select current_database()").fetchone()[0]
    schema = f"{db}.SEMANTIC"
    original = json.loads(OSI.read_text())
    print(f"Ossie document: {OSI.relative_to(ROOT)}, {len(original['semantic_model'][0]['metrics'])} metrics; loading into {schema}\n")

    def try_load(doc: dict, view: str) -> str | None:
        try:
            cur.execute("call system$create_semantic_view_from_ossie_yaml(%s, %s)", (schema, json.dumps(named(doc, view))))
            cur.execute(f"drop semantic view if exists {schema}.{view}")
            return None
        except Exception as e:
            return " ".join(str(e).split())[:220]

    print("1. Whole document, four ways")
    variants = {
        "original": original,
        "field_names": field_names(original),
        "no_collisions": no_collisions(original),
        "both": no_collisions(field_names(original)),
    }
    for label, doc in variants.items():
        err = try_load(doc, f"{SCRATCH}_{label}")
        print(f"  {'LOADS ' if err is None else 'FAILS '} {label}" + (f": {err}" if err else ""))

    print("\n2. Original document, one metric at a time")
    for m in original["semantic_model"][0]["metrics"]:
        doc = copy.deepcopy(original)
        doc["semantic_model"][0]["metrics"] = [copy.deepcopy(m)]
        err = try_load(doc, f"{SCRATCH}_metric")
        print(f"  {'ok  ' if err is None else 'FAIL'}  {m['name']:<22} {expr(m)}" + (f"\n        {err}" if err else ""))

    print("\nPaste everything above into the project thread.")


if __name__ == "__main__":
    main()
