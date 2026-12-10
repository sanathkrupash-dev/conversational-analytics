"""Decide where a question goes: numbers (text-to-SQL) or call notes (search).

A keyword rule, not an LLM call, so it costs nothing and is easy to reason about.
Users can force a route with a prefix: "notes: ..." or "data: ...".
"""

from __future__ import annotations

import re

NOTE_HINTS = re.compile(
    r"\b(why|said|say|says|saying|mention\w*|notes?|calls?|objections?|feedback|complain\w*|concerns?|"
    r"worried|reasons?|competitors?|against|pilot|next steps?)\b",
    re.I,
)
NUMBER_HINTS = re.compile(r"\b(how many|how much|total|count|number of|rate|average|avg|sum|top \d+|percent\w*|share)\b", re.I)


def route(question: str) -> tuple[str, str]:
    """Return (route, question without any prefix). route is 'sql' or 'notes'."""
    m = re.match(r"^\s*(notes|search|data|sql)\s*:\s*(.*)$", question, re.I | re.S)
    if m:
        return ("notes" if m.group(1).lower() in ("notes", "search") else "sql"), m.group(2).strip()
    if NOTE_HINTS.search(question) and not NUMBER_HINTS.search(question):
        return "notes", question.strip()
    return "sql", question.strip()
