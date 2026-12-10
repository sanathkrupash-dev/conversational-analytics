"""Build the text-to-SQL prompt from the semantic layer.

The LLM never sees the reporting marts the golden eval SQL uses. It only sees what the
semantic layer declares, the same information Cortex Analyst would get from a semantic view:

  profile "ossie"  only the Apache Ossie (OSI) document dbt writes (dbt/target/osi_document.json):
                   tables, fields, joins and metric formulas. The portable baseline, like SV_SALES_OSSIE.
  profile "tuned"  the Ossie document plus what Ossie 0.1.1 cannot carry yet, read from the
                   Snowflake semantic view definition (dbt/models/semantic/sv_sales.sql):
                   synonyms, comments, business rules (AI_SQL_GENERATION) and verified queries.
                   The equivalent of SV_SALES.

So the evals can still compare "baseline vs tuned semantic layer", now with a free LLM.

  python -m analyst context --profile tuned      # print the prompt to see what the model gets
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OSI = ROOT / "dbt" / "target" / "osi_document.json"
SV = ROOT / "dbt" / "models" / "semantic" / "sv_sales.sql"

PROFILES = ("ossie", "tuned")

DIALECT_HINTS = {
    "duckdb": "DuckDB SQL. Date literals as DATE '2017-01-01'; quarters with date_trunc('quarter', col).",
    "snowflake": "Snowflake SQL. Date literals as DATE '2017-01-01'; quarters with date_trunc('quarter', col).",
}

IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass
class Extras:
    """What sv_sales.sql adds on top of the Ossie document."""

    synonyms: dict[tuple[str, str], list[str]] = field(default_factory=dict)  # (table, name) -> synonyms
    comments: dict[tuple[str, str], str] = field(default_factory=dict)
    # The same comments keyed by the column they describe, so an Ossie field with another name
    # (days_to_close_total -> days_to_close) still gets the fact's own description.
    comments_by_column: dict[tuple[str, str], str] = field(default_factory=dict)
    table_synonyms: dict[str, list[str]] = field(default_factory=dict)
    table_comments: dict[str, str] = field(default_factory=dict)
    instructions: str = ""
    verified_queries: list[tuple[str, str]] = field(default_factory=list)  # (question, sql)


# --------------------------------------------------------------------------- parsing sv_sales.sql


def _unquote(s: str) -> str:
    return s.replace("''", "'")


def _synonyms(chunk: str) -> list[str]:
    m = re.search(r"WITH SYNONYMS = \(([^)]*)\)", chunk)
    return [_unquote(s) for s in re.findall(r"'((?:[^']|'')*)'", m.group(1))] if m else []


def _comment(chunk: str) -> str:
    m = re.search(r"COMMENT = '((?:[^']|'')*)'", chunk)
    return _unquote(m.group(1)) if m else ""


def _block(sql: str, name: str) -> str:
    """Body of a top-level `NAME ( ... )` block, matching parentheses and skipping strings."""
    start = re.search(rf"^{name} \(", sql, flags=re.M)
    if not start:
        return ""
    i, depth, in_str = start.end(), 1, False
    while i < len(sql) and depth:
        ch = sql[i]
        if ch == "'":
            in_str = not in_str
        elif not in_str:
            depth += ch == "("
            depth -= ch == ")"
        i += 1
    return sql[start.end(): i - 1]


def _entries(body: str) -> list[tuple[str, str, str]]:
    """Split a FACTS/DIMENSIONS/METRICS body into (table, name, chunk) entries."""
    heads = list(re.finditer(r"^\s{2}([a-z_]+)\.([a-z_]+) AS ", body, flags=re.M))
    return [(h.group(1), h.group(2), body[h.end(): (heads[i + 1].start() if i + 1 < len(heads) else len(body))])
            for i, h in enumerate(heads)]


def parse_sv_extras(path: Path = SV) -> Extras:
    sql = path.read_text()
    sql = re.sub(r"\{#-?.*?-?#\}", "", sql, flags=re.S)  # drop the Jinja comment header
    ex = Extras()
    tables = _block(sql, "TABLES")
    for m in re.finditer(r"^\s{2}([a-z_]+) AS \{\{ ref\('([a-z_]+)'\) \}\}(.*?)(?=^\s{2}[a-z_]+ AS \{\{|\Z)", tables, flags=re.M | re.S):
        alias, chunk = m.group(1), m.group(3)
        ex.table_synonyms[alias] = _synonyms(chunk)
        ex.table_comments[alias] = _comment(chunk)
    for block in ("FACTS", "DIMENSIONS", "METRICS"):
        for table, name, chunk in _entries(_block(sql, block)):
            if syn := _synonyms(chunk):
                ex.synonyms[(table, name)] = syn
            if com := _comment(chunk):
                ex.comments[(table, name)] = com
                column = chunk.split("\n", 1)[0].strip()
                if block != "METRICS" and IDENT.match(column):
                    ex.comments_by_column.setdefault((table, column), com)
    m = re.search(r"AI_SQL_GENERATION '((?:[^']|'')*)'", sql)
    ex.instructions = _unquote(m.group(1)) if m else ""
    for q, s in re.findall(r"QUESTION '((?:[^']|'')*)'.*?SQL '((?:[^']|'')*)'", _block(sql, "AI_VERIFIED_QUERIES"), flags=re.S):
        ex.verified_queries.append((_unquote(q), _unquote(s)))
    return ex


# --------------------------------------------------------------------------- the prompt


def _expr(obj) -> str:
    return obj["expression"]["dialects"][0]["expression"]


def _also(syns: list[str]) -> str:
    return f" Also called: {', '.join(syns)}." if syns else ""


def build_context(profile: str = "tuned", dialect: str = "duckdb", osi_path: Path = OSI, sv_path: Path = SV) -> str:
    if profile not in PROFILES:
        raise ValueError(f"profile must be one of {PROFILES}")
    if not osi_path.exists():
        raise FileNotFoundError(f"{osi_path} not found: run `make build` (dbt writes the Ossie document)")
    model = json.loads(osi_path.read_text())["semantic_model"][0]
    ex = parse_sv_extras(sv_path) if profile == "tuned" else Extras()
    datasets = {d["name"]: d for d in model["datasets"]}
    physical = {name: ".".join(p.strip('"') for p in d["source"].split(".")[-2:]) for name, d in datasets.items()}

    out = [
        f"You are a careful sales analyst. Write ONE read-only {dialect} SQL query that answers the user's question "
        "using only the tables, columns, joins and metric formulas below.",
        "",
        "## Tables (always use these aliases)",
    ]
    for name, d in datasets.items():
        desc = ex.table_comments.get(name) or " ".join(d.get("description", "").split())
        out.append(f"{physical[name]} AS {name}: {desc}{_also(ex.table_synonyms.get(name, []))}")
        out.append(f"  primary key: {', '.join(d.get('primary_key', []))}")
        for f in d["fields"]:
            e = _expr(f)
            if not IDENT.match(e) or e == "1":
                continue  # computed helper fields (CASE ...) are covered by the metric formulas
            key = (name, f["name"])
            label = e if e == f["name"] else f"{e} (also known as {f['name']})"
            # A column's own comment beats the Ossie measure's description ("Sum of days ...").
            desc = ex.comments.get(key) or ex.comments_by_column.get((name, e)) or f.get("description", "")
            line = f"  - {label}"
            if desc or ex.synonyms.get(key):
                line += f": {desc}{_also(ex.synonyms.get(key, []))}".rstrip()
            out.append(line)
        # Columns used only inside metric formulas still need to be visible to the model.
        listed = {_expr(f) for f in d["fields"]}
        used = sorted({c for m in model["metrics"] for t, c in re.findall(r"\b([a-z_]+)\.([a-z_]+)\b", _expr(m))
                       if t == name and c not in listed})
        if used:
            out.append(f"  - also: {', '.join(used)} (0/1 flags or amounts used by the metrics)")

    out += ["", "## Joins (only these)"]
    for r in model.get("relationships", []):
        on = " and ".join(f"{r['from']}.{a} = {r['to']}.{b}" for a, b in zip(r["from_columns"], r["to_columns"]))
        out.append(f"- {r['from']} -> {r['to']} on {on}")

    out += ["", "## Metrics (use these exact formulas; group by dimensions as needed)"]
    for m in model["metrics"]:
        t = re.search(r"\b([a-z_]+)\.", _expr(m))
        key = (t.group(1) if t else "", m["name"])
        desc = ex.comments.get(key) or m.get("description", "")
        out.append(f"- {m['name']} = {_expr(m)}: {desc}{_also(ex.synonyms.get(key, []))}")

    out += ["", "## Rules",
            f"- Dialect: {DIALECT_HINTS.get(dialect, dialect)}",
            "- SELECT or WITH only. Never modify data. Refer to tables by their full name with the alias above.",
            "- Return the columns the question asks for, with readable aliases. Return numbers as numbers, not formatted strings.",
            "- If the question names a top N or an order, add ORDER BY and LIMIT."]
    if ex.instructions:
        out.append(f"- Business rules: {ex.instructions}")

    if ex.verified_queries:
        out += ["", "## Verified examples"]
        for q, s in ex.verified_queries:
            for alias, table in physical.items():  # __opportunities is sv_sales's name for the logical table
                s = re.sub(rf"\b__{alias}\b", table, s)
            out.append(f"Q: {q}\n```sql\n{s}\n```")

    out += ["", "## Reply format",
            "Reply with the SQL in one ```sql code block, then one short sentence saying what it computes.",
            "If the question cannot be answered from these tables, reply only: CANNOT_ANSWER: <reason>"]
    return "\n".join(out)
