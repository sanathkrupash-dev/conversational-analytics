"""Check what step 2 could not test locally, once dbt has built on the Snowflake trial.

  1. Both semantic views exist: SV_SALES (sv_sales.sql via dbt_semantic_view) and
     SV_SALES_OSSIE (Ossie document via the publish_semantic_view macro).
  2. Every metric, queried through each semantic view with the SEMANTIC_VIEW() clause,
     equals the same number computed straight from the reporting marts.
  3. A grouped query (revenue by region) agrees too, through SEMANTIC_VIEW() and through the
     standard SQL form (SELECT ..., AGG(metric) FROM view GROUP BY ...).
  4. The read-only ANALYST role (used by the bot and evals) can read the marts and views,
     and cannot create anything.

None of this needs Cortex: semantic views are plain SQL objects.

  python scripts/check_snowflake.py      (make sf-check)

If a check fails, paste the output into the project thread; the error text says what to fix.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from analyst.env import load_dotenv  # noqa: E402
from analyst.warehouse import SnowflakeWarehouse  # noqa: E402
from validate_semantic_layer import MART_CHECKS, OSI  # noqa: E402

VIEWS = ("SV_SALES", "SV_SALES_OSSIE")
results: list[tuple[bool, str]] = []


def check(ok: bool, msg: str):
    print(("  ok    " if ok else "  FAIL  ") + msg, flush=True)
    results.append((ok, msg))


def scalar(wh, sql):
    return wh.run(sql)["rows"][0][0]


def try_check(label, fn):
    try:
        fn()
    except Exception as e:
        check(False, f"{label}: {str(e).strip().splitlines()[0][:300]}")


def main():
    load_dotenv()
    wh = SnowflakeWarehouse.from_env()  # ANALYST role by default
    db = wh.run("select current_database()")["rows"][0][0]
    print(f"Connected: database {db}, role {scalar(wh, 'select current_role()')}, warehouse {scalar(wh, 'select current_warehouse()')}")

    print("1. Semantic views exist")
    found = set()
    try:
        res = wh.run(f"show semantic views in database {db}")
        name_col = [c.lower() for c in res["columns"]].index("name")
        found = {r[name_col].upper() for r in res["rows"]}
    except Exception as e:
        check(False, f"show semantic views: {e}")
    for v in VIEWS:
        check(v in found, f"{v} exists" + ("" if v in found else " (run `make sf-build` / `make sf-publish`)"))

    model = json.loads(OSI.read_text())["semantic_model"][0]
    # The logical table a metric belongs to, e.g. revenue -> opportunities (first table its formula uses).
    metric_table = {m["name"]: re.search(r"\b([a-z_]+)\.[a-z_]+", m["expression"]["dialects"][0]["expression"]).group(1)
                    for m in model["metrics"]}

    # SV_SALES scopes each metric to a table (opportunities.revenue). The Ossie loader creates
    # Ossie's model-level metrics as view-level metrics, referenced by bare name (revenue).
    def metric_ref(view: str, name: str) -> str:
        return name if view.endswith("_OSSIE") else f"{metric_table[name]}.{name}"

    print("2. Every metric through each semantic view equals the marts")
    for v in (x for x in VIEWS if x in found):
        fq = f"{db}.SEMANTIC.{v}"
        for name, mart_sql in sorted(MART_CHECKS.items()):
            def one(name=name, mart_sql=mart_sql, fq=fq, v=v):
                got = scalar(wh, f"select * from semantic_view({fq} metrics {metric_ref(v, name)})")
                want = scalar(wh, mart_sql)
                ok = got is not None and math.isclose(float(got), float(want), rel_tol=1e-6)
                check(ok, f"{v}.{name} = {float(got or 0):,.4f} (marts: {float(want):,.4f})")
            try_check(f"{v}.{name}", one)

    print("3. Grouped query: revenue by region")
    want = {r[0]: float(r[1]) for r in wh.run(
        "select regional_office, sum(revenue_usd) from marts.mart_sales_performance group by 1")["rows"]}
    for v in (x for x in VIEWS if x in found):
        fq = f"{db}.SEMANTIC.{v}"
        forms = {
            "SEMANTIC_VIEW()": f"select * from semantic_view({fq} dimensions sales_agents.regional_office metrics {metric_ref(v, 'revenue')})",
            "standard SQL": f"select regional_office, agg(revenue) from {fq} group by regional_office",
        }
        for form, sql in forms.items():
            def grouped(sql=sql, v=v, form=form):
                got = {r[0]: float(r[1]) for r in wh.run(sql)["rows"]}
                ok = got.keys() == want.keys() and all(math.isclose(got[k], want[k], rel_tol=1e-6) for k in want)
                check(ok, f"{v} {form}: {len(got)} regions match the marts")
            try_check(f"{v} {form}", grouped)

    print("4. ANALYST role is read-only")
    try:
        wh.run("create schema if not exists ANALYST_WRITE_TEST")
        check(False, "ANALYST could create a schema: re-run snowflake/01_setup.sql grants")
        wh.run("drop schema if exists ANALYST_WRITE_TEST")
    except Exception:
        check(True, "ANALYST cannot create objects")
    try_check("ANALYST reads call notes", lambda: check(scalar(wh, "select count(*) from marts.fct_call_notes") > 0,
                                                         "ANALYST reads marts.fct_call_notes"))

    failed = [m for ok, m in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed.")
    wh.con.close()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
