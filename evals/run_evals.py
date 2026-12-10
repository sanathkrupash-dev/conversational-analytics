"""Automated evals for the conversational analytics bot.

An eval is a repeatable test of an AI system: a fixed set of questions with known right
answers, a way to get the system's answers, and a scorer that compares the two.

  freeze   run every golden_sql and save the expected answers to evals/expected_answers.json
  score    get a candidate answer for every question, compare it with the expected answer,
           and write a report to evals/reports/

Candidates (where the answers to score come from):
  golden                       the golden SQL itself. A self-check: must score 100%.
  file:<path.yml>              hand-written or saved SQL per question id, run on DuckDB
                               (see candidates/naive_analyst.yml for a deliberately flawed one)
  llm                          the free LLM analyst (analyst/text_to_sql.py) writes the SQL from
                               the semantic layer. --profile ossie (baseline) or tuned, and
                               --target duckdb (local) or snowflake. Step 3's system under test.
  cortex                       OPTIONAL, only if a card is ever added to the Snowflake account:
                               Snowflake Cortex Analyst on a semantic view (evals/cortex_analyst.py)

Examples:
  python evals/run_evals.py freeze
  python evals/run_evals.py score --candidate golden
  python evals/run_evals.py score --candidate file:evals/candidates/naive_analyst.yml
  python evals/run_evals.py score --candidate llm --profile ossie --save-answers
  python evals/run_evals.py score --candidate llm --profile tuned --target snowflake
  python evals/run_evals.py score --candidate llm --ids rev_total,new_logos_total   # a few, to save free quota
  python evals/run_evals.py score --candidate cortex --semantic-view CONVO_ANALYTICS.SEMANTIC.SV_SALES
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import itertools
import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
EVALS = ROOT / "evals"
GOLDEN = EVALS / "golden_questions.yml"
EXPECTED = EVALS / "expected_answers.json"
REPORTS = EVALS / "reports"
DEFAULT_DB = Path(os.environ.get("DUCKDB_PATH", ROOT / "conversational_analytics.duckdb"))

DEFAULT_REL_TOL = 0.005  # 0.5%


# --------------------------------------------------------------------------- loading


def load_cases(path: Path = GOLDEN) -> list[dict]:
    data = yaml.safe_load(path.read_text())
    cases = data["cases"]
    ids = [c["id"] for c in cases]
    dupes = [i for i, n in Counter(ids).items() if n > 1]
    if dupes:
        sys.exit(f"duplicate case ids in {path}: {dupes}")
    return cases


def duckdb_runner(db_path: Path):
    import duckdb

    if not db_path.exists():
        sys.exit(f"{db_path} not found. Run `make build` first.")
    con = duckdb.connect(str(db_path), read_only=True)

    def run(sql: str) -> dict:
        cur = con.execute(sql)
        return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchall()]}

    return run


def sql_runner(args):
    """DuckDB by default; with --target snowflake the same SQL runs on the trial (read-only role)."""
    if args.target == "duckdb":
        return duckdb_runner(args.db)
    sys.path.insert(0, str(ROOT))
    from analyst.env import load_dotenv
    from analyst.warehouse import get_warehouse

    load_dotenv()
    return get_warehouse("snowflake").run


# --------------------------------------------------------------------------- normalising


def norm_value(v):
    """Make values from DuckDB, Snowflake and JSON comparable."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float, decimal.Decimal)):
        return float(v)
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time(0) else v.isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    s = str(v).strip()
    # Snowflake returns numbers and dates as strings over the REST API.
    try:
        return float(s)
    except ValueError:
        pass
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10] if s[10:].strip(" T0:.") == "" else s
    return s.lower()


def norm_result(result: dict) -> dict:
    return {"columns": result["columns"], "rows": [[norm_value(v) for v in r] for r in result["rows"]]}


def values_match(expected, got, rel_tol: float) -> bool:
    if isinstance(expected, float) and isinstance(got, float):
        if math.isclose(expected, got, rel_tol=rel_tol, abs_tol=1e-9):
            return True
        # A rate given as a percentage (64.2 instead of 0.642) still counts as right.
        # Only for fractional values, so a count of 1 never matches 100.
        is_rate = abs(expected) < 1 and not expected.is_integer()
        return is_rate and math.isclose(expected * 100, got, rel_tol=rel_tol)
    return expected == got


# --------------------------------------------------------------------------- scoring


def rows_match(exp_rows, got_rows, rel_tol, order_matters) -> bool:
    if len(exp_rows) != len(got_rows):
        return False
    if order_matters:
        return all(all(values_match(e, g, rel_tol) for e, g in zip(er, gr)) for er, gr in zip(exp_rows, got_rows))
    # Unordered: greedy matching of each expected row to an unused candidate row.
    unused = list(got_rows)
    for er in exp_rows:
        hit = next((i for i, gr in enumerate(unused) if all(values_match(e, g, rel_tol) for e, g in zip(er, gr))), None)
        if hit is None:
            return False
        unused.pop(hit)
    return True


def score_case(case: dict, expected: dict, candidate: dict | None) -> dict:
    """Return {passed, reason}. Column names are ignored; values decide.

    The candidate may have extra columns and any column order: every way of picking
    candidate columns for the required golden columns is tried.
    """
    cmp = case.get("compare") or {}
    rel_tol = cmp.get("rel_tol", DEFAULT_REL_TOL)
    order_matters = cmp.get("order_matters", False)
    if candidate is None:
        return {"passed": False, "reason": "no answer"}
    if candidate.get("error"):
        return {"passed": False, "reason": f"error: {candidate['error'][:200]}"}

    exp = norm_result(expected)
    got = norm_result(candidate)
    match_cols = cmp.get("match", list(range(len(exp["columns"]))))
    exp_rows = [[r[i] for i in match_cols] for r in exp["rows"]]
    n_got_cols = len(got["columns"])

    if not got["rows"]:
        return {"passed": False, "reason": "empty result"}
    if len(got["rows"]) != len(exp_rows):
        return {"passed": False, "reason": f"expected {len(exp_rows)} row(s), got {len(got['rows'])}"}
    if n_got_cols < len(match_cols):
        return {"passed": False, "reason": f"expected at least {len(match_cols)} column(s), got {n_got_cols}"}

    for cols in itertools.permutations(range(n_got_cols), len(match_cols)):
        got_rows = [[r[i] for i in cols] for r in got["rows"]]
        if rows_match(exp_rows, got_rows, rel_tol, order_matters):
            return {"passed": True, "reason": "match"}
    if order_matters:
        # Distinguish "right values, wrong order" from wrong values: useful when debugging.
        for cols in itertools.permutations(range(n_got_cols), len(match_cols)):
            got_rows = [[r[i] for i in cols] for r in got["rows"]]
            if rows_match(exp_rows, got_rows, rel_tol, False):
                return {"passed": False, "reason": "right values, wrong order"}
    return {"passed": False, "reason": "values differ"}


# --------------------------------------------------------------------------- candidates


def golden_candidate(run):
    def answer(case):
        return {"sql": case["golden_sql"], **run(case["golden_sql"])}

    return answer


def file_candidate(run, path: Path):
    data = yaml.safe_load(path.read_text())
    answers = {a["id"]: a for a in data["answers"]}

    def answer(case):
        a = answers.get(case["id"])
        if a is None:
            return None
        try:
            return {"sql": a["sql"], **run(a["sql"])}
        except Exception as e:  # a broken SQL is a failed answer, not a crash
            return {"sql": a["sql"], "error": str(e), "columns": [], "rows": []}

    return answer


def llm_candidate(profile: str, target: str):
    """The free LLM analyst: semantic-layer prompt -> SQL -> run on DuckDB or Snowflake."""
    sys.path.insert(0, str(ROOT))
    from analyst.env import load_dotenv
    from analyst.llm import ChatLLM
    from analyst.text_to_sql import Analyst
    from analyst.warehouse import get_warehouse

    load_dotenv()
    llm = ChatLLM.from_env()
    analyst = Analyst(llm, get_warehouse(target), profile=profile)

    def answer(case):
        res = analyst.answer(case["question"])
        return {k: res.get(k) for k in ("sql", "columns", "rows", "error", "attempts")}

    return answer, llm


def cortex_candidate(semantic_view: str):
    from cortex_analyst import CortexAnalyst  # step 3; needs Snowflake credentials

    client = CortexAnalyst(semantic_view=semantic_view)

    def answer(case):
        try:
            return client.answer(case["question"])
        except Exception as e:
            return {"sql": None, "error": str(e), "columns": [], "rows": []}

    return answer


# --------------------------------------------------------------------------- commands


def cmd_freeze(args):
    run = duckdb_runner(args.db)
    out = {}
    for case in load_cases():
        res = norm_result(run(case["golden_sql"]))
        if not res["rows"]:
            sys.exit(f"{case['id']}: golden SQL returned no rows")
        out[case["id"]] = res
    EXPECTED.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"froze {len(out)} expected answers -> {EXPECTED.relative_to(ROOT)}")


def cmd_score(args):
    cases = load_cases()
    if not EXPECTED.exists():
        sys.exit("No expected answers yet. Run: python evals/run_evals.py freeze")
    expected = json.loads(EXPECTED.read_text())
    missing = [c["id"] for c in cases if c["id"] not in expected]
    if missing:
        sys.exit(f"expected answers missing for {missing}. Re-run freeze.")

    if args.ids:
        wanted = set(args.ids.split(","))
        unknown = wanted - {c["id"] for c in cases}
        if unknown:
            sys.exit(f"unknown case ids: {sorted(unknown)}")
        cases = [c for c in cases if c["id"] in wanted]

    llm = None
    if args.candidate == "golden":
        answer, label = golden_candidate(sql_runner(args)), f"golden_{args.target}"
    elif args.candidate.startswith("file:"):
        path = Path(args.candidate[5:])
        answer, label = file_candidate(sql_runner(args), path), path.stem
    elif args.candidate == "llm":
        answer, llm = llm_candidate(args.profile, args.target)
        label = f"llm_{args.profile}_{llm.label}_{args.target}".replace(":", "-")
    elif args.candidate == "cortex":
        if not args.semantic_view:
            sys.exit("--semantic-view is required for the cortex candidate")
        sys.path.insert(0, str(EVALS))
        answer, label = cortex_candidate(args.semantic_view), "cortex_" + args.semantic_view.split(".")[-1].lower()
    else:
        sys.exit(f"unknown candidate {args.candidate}")

    results = []
    for n, case in enumerate(cases, 1):
        if llm is not None:
            print(f"[{n}/{len(cases)}] {case['id']}", file=sys.stderr, flush=True)
        cand = answer(case)
        verdict = score_case(case, expected[case["id"]], cand)
        results.append({
            "id": case["id"],
            "question": case["question"],
            "category": case["category"],
            "difficulty": case["difficulty"],
            **verdict,
            "sql": (cand or {}).get("sql"),
        })

    summary = summarise(results)
    if llm is not None:
        summary["llm"] = {"model": llm.model, "calls": llm.usage.calls,
                          "prompt_tokens": llm.usage.prompt_tokens, "completion_tokens": llm.usage.completion_tokens}
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    REPORTS.mkdir(exist_ok=True)
    base = REPORTS / f"{label}-{stamp}"
    base.with_suffix(".json").write_text(json.dumps({"candidate": label, "summary": summary, "results": results}, indent=1, default=str))
    md = render_markdown(label, summary, results)
    base.with_suffix(".md").write_text(md)
    print(md)
    print(f"report -> {base.relative_to(ROOT)}.md")
    if args.save_answers:
        # Save the generated SQL as a file candidate: re-score later for free, without calling the LLM.
        saved = {"answers": [{"id": r["id"], "sql": r["sql"]} for r in results if r.get("sql")]}
        path = base.with_suffix(".answers.yml")
        path.write_text(yaml.safe_dump(saved, sort_keys=False, width=1000))
        print(f"answers -> {path.relative_to(ROOT)}  (re-score: --candidate file:{path.relative_to(ROOT)})")
    if args.min_accuracy is not None and summary["accuracy"] < args.min_accuracy:
        sys.exit(f"accuracy {summary['accuracy']:.1%} is below --min-accuracy {args.min_accuracy:.0%}")


def summarise(results):
    def acc(rs):
        return {"passed": sum(r["passed"] for r in rs), "total": len(rs),
                "accuracy": round(sum(r["passed"] for r in rs) / len(rs), 4)}

    by = lambda key: {k: acc([r for r in results if r[key] == k]) for k in sorted({r[key] for r in results})}
    return {**acc(results), "by_category": by("category"), "by_difficulty": by("difficulty")}


def render_markdown(label, s, results):
    lines = [f"# Eval report: {label}", "",
             f"**Accuracy: {s['passed']}/{s['total']} ({s['accuracy']:.0%})**", ""]
    if "llm" in s:
        u = s["llm"]
        lines += [f"Model `{u['model']}`: {u['calls']} calls, {u['prompt_tokens'] + u['completion_tokens']:,} tokens.", ""]
    lines += ["| Slice | Passed | Accuracy |", "|---|---|---|"]
    for group in ("by_difficulty", "by_category"):
        for k, v in s[group].items():
            lines.append(f"| {k} | {v['passed']}/{v['total']} | {v['accuracy']:.0%} |")
    lines += ["", "| | Question | Result |", "|---|---|---|"]
    for r in results:
        mark = "PASS" if r["passed"] else "FAIL"
        lines.append(f"| {mark} | {r['question']} | {r['reason']} |")
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", type=Path, default=DEFAULT_DB, help="DuckDB file built by dbt")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("freeze", help="compute and save expected answers")
    s = sub.add_parser("score", help="score a candidate against the expected answers")
    s.add_argument("--candidate", default="golden", help="golden | file:<path.yml> | llm | cortex")
    s.add_argument("--profile", default="tuned", choices=["ossie", "tuned"], help="semantic-layer prompt, for --candidate llm")
    s.add_argument("--target", default="duckdb", choices=["duckdb", "snowflake"], help="where candidate SQL runs (golden, file: and llm)")
    s.add_argument("--ids", help="comma-separated case ids to run (default: all)")
    s.add_argument("--save-answers", action="store_true", help="also save the generated SQL as a re-scorable file candidate")
    s.add_argument("--semantic-view", help="fully qualified semantic view, for --candidate cortex")
    s.add_argument("--min-accuracy", type=float, help="exit non-zero below this accuracy (0-1), for CI")
    args = p.parse_args()
    {"freeze": cmd_freeze, "score": cmd_score}[args.cmd](args)


if __name__ == "__main__":
    main()
