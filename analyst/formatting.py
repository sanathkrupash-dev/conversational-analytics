"""Turn results into short text for Slack (mrkdwn) or the terminal."""

from __future__ import annotations

import datetime as dt
import decimal

MAX_ROWS_SHOWN = 15


def fmt_value(col: str, v) -> str:
    if v is None:
        return "-"
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()[:10]
    if isinstance(v, (int, float, decimal.Decimal)) and not isinstance(v, bool):
        f, c = float(v), col.lower()
        if any(k in c for k in ("rate", "share", "pct", "percent")) and abs(f) <= 1:
            return f"{f:.1%}"
        if any(k in c for k in ("usd", "revenue", "value", "size", "bookings", "amount")):
            return f"${f:,.0f}"
        return f"{f:,.0f}" if f.is_integer() else f"{f:,.2f}"
    return str(v)


def table_text(columns: list[str], rows: list[list]) -> str:
    shown = [[fmt_value(c, v) for c, v in zip(columns, r)] for r in rows[:MAX_ROWS_SHOWN]]
    widths = [max(len(str(c)), *(len(r[i]) for r in shown)) if shown else len(str(c)) for i, c in enumerate(columns)]
    line = lambda cells: "  ".join(str(x).ljust(w) for x, w in zip(cells, widths)).rstrip()  # noqa: E731
    out = [line(columns), line("-" * w for w in widths), *(line(r) for r in shown)]
    if len(rows) > MAX_ROWS_SHOWN:
        out.append(f"... {len(rows) - MAX_ROWS_SHOWN} more rows")
    return "\n".join(out)


def headline(columns: list[str], rows: list[list]) -> str:
    """One-line answer when the result is a single value or a single row."""
    if len(rows) == 1 and len(columns) == 1:
        return f"*{columns[0].replace('_', ' ')}:* {fmt_value(columns[0], rows[0][0])}"
    if len(rows) == 1:
        return " · ".join(f"*{c.replace('_', ' ')}:* {fmt_value(c, v)}" for c, v in zip(columns, rows[0]))
    return f"{len(rows)} rows"


def sql_answer_text(res: dict) -> str:
    if res.get("error"):
        if res.get("cannot_answer"):
            return f"I can't answer that from the sales data: {res['error']}"
        text = f"Sorry, I couldn't answer that. ({res['error']})"
        return text + (f"\n*SQL tried:*\n```{res['sql']}```" if res.get("sql") else "")
    parts = [headline(res["columns"], res["rows"])]
    if len(res["rows"]) > 1 or len(res["columns"]) > 1:
        parts.append(f"```{table_text(res['columns'], res['rows'])}```")
    if res.get("explanation"):
        parts.append(f"_{res['explanation']}_")
    parts.append(f"*SQL that ran:*\n```{res['sql']}```")
    return "\n".join(parts)


def notes_answer_text(answer: str, found: dict) -> str:
    filt = ", ".join(f"{k.replace('_', ' ')} = {v}" for k, v in found["filters"].items())
    src = "\n".join(f"• `{n['note_id']}` {n['call_date']} {n['account_name'] or ''} ({n['deal_stage']}): {n['note_text'][:140]}"
                    for n in found["notes"][:5])
    head = f"{answer}\n\n*Source notes* ({found['matches']} matched" + (f"; filters: {filt}" if filt else "") + "):"
    return f"{head}\n{src}"
