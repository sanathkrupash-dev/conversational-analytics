"""Question -> SQL -> rows, the job Cortex Analyst does, with a free LLM.

1. Send the semantic-layer prompt (semantic_context.py) and the question to the LLM.
2. Pull the SQL out of the reply and check it is a single read-only query.
3. Run it. If the warehouse rejects it, send the error back once and let the model fix it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .semantic_context import build_context

FORBIDDEN = re.compile(
    r"\b(insert|update|delete|merge|drop|create|alter|truncate|grant|revoke|call|copy|put|execute|"
    r"attach|detach|pragma|install|load|export|import|use|set)\b"
    r"|\b(read_csv\w*|read_parquet|read_json\w*|read_text|read_blob|glob|system\$\w+)\s*\(",
    re.I,
)
SQL_BLOCK = re.compile(r"```(?:sql)?\s*(.*?)```", re.S | re.I)


class UnsafeSQL(ValueError):
    pass


def _strip_literals(sql: str) -> str:
    """Remove string literals and comments, so keyword checks don't trip on 'Closed - Lost' text."""
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    sql = re.sub(r"--[^\n]*", "", sql)
    return re.sub(r"/\*.*?\*/", "", sql, flags=re.S)


def extract_sql(reply: str) -> str | None:
    """SQL from a ```sql block (checked later by check_read_only), or a bare SELECT/WITH reply."""
    m = SQL_BLOCK.search(reply)
    if m:
        return m.group(1).strip().rstrip(";").strip() or None
    sql = reply.strip().rstrip(";").strip()
    return sql if re.match(r"^(select|with)\b", sql, re.I) else None


def check_read_only(sql: str) -> str:
    bare = _strip_literals(sql)
    if ";" in bare:
        raise UnsafeSQL("only one statement is allowed")
    if not re.match(r"^\s*(select|with)\b", bare, re.I):
        raise UnsafeSQL("only SELECT or WITH queries are allowed")
    if m := FORBIDDEN.search(bare):
        raise UnsafeSQL(f"'{m.group(0).strip()}' is not allowed in a read-only query")
    return sql


def explanation_of(reply: str) -> str:
    text = SQL_BLOCK.sub("", reply).strip()
    return " ".join(text.split())[:400]


@dataclass
class Analyst:
    llm: object  # anything with .chat(messages) -> str
    warehouse: object  # anything with .run(sql) -> {columns, rows} and .dialect
    profile: str = "tuned"
    max_attempts: int = 2

    def __post_init__(self):
        self.system = build_context(self.profile, self.warehouse.dialect)

    def answer(self, question: str) -> dict:
        messages = [{"role": "system", "content": self.system}, {"role": "user", "content": question}]
        result = {"question": question, "sql": None, "explanation": "", "columns": [], "rows": [], "error": None, "attempts": 0}
        for attempt in range(1, self.max_attempts + 1):
            result["attempts"] = attempt
            try:
                reply = self.llm.chat(messages)
            except Exception as e:  # LLM down or out of quota: a failed answer, not a crash
                result["error"] = f"LLM error: {e}"
                return result
            if "CANNOT_ANSWER" in reply and not SQL_BLOCK.search(reply):
                result["error"] = reply.split("CANNOT_ANSWER", 1)[1].lstrip(": ").strip() or "cannot answer"
                result["cannot_answer"] = True
                return result
            sql = extract_sql(reply)
            result["explanation"] = explanation_of(reply)
            if sql is None:
                feedback = "Your reply had no SQL query. Reply with the SQL in one ```sql code block."
            else:
                result["sql"] = sql
                try:
                    check_read_only(sql)
                    result.update(self.warehouse.run(sql), error=None)
                    return result
                except UnsafeSQL as e:
                    result["error"] = f"blocked: {e}"
                    return result  # never retry around the safety check
                except Exception as e:
                    result["error"] = str(e).strip().splitlines()[0][:300]
                    feedback = f"That query failed with this error:\n{result['error']}\nReply with a corrected query."
            messages += [{"role": "assistant", "content": reply}, {"role": "user", "content": feedback}]
        if result["error"] is None:
            result["error"] = "no SQL returned"
        return result
