"""Call-note search, the job Cortex Search does, for free.

Cortex Search is a managed hybrid (keyword + vector) index. This stand-in keeps the same
idea in about a hundred lines, so you can see every moving part:

1. Load marts.fct_call_notes (17k short notes) from the warehouse once.
2. Filters: if the question names an account, agent, product, region, competitor or an
   outcome ("losing", "won"), only notes that match are searched. Cortex Search calls these
   attribute filters.
3. Rank the rest with BM25, the classic keyword-relevance formula search engines use.
4. Optionally ask the LLM to answer from the top notes only, citing note ids.

It is keyword search, not vector search, so "price" won't match "expensive". That is a
known limit, written up in docs/plan.md as a stretch goal (free local embeddings).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

STOPWORDS = set("""
a an and are as at be by did do does for from had has have how i in is it its me my of on or our
so that the their them they this to us was we were what when where which who why will with you your
deal deals customer customers call calls note notes say said tell about any
""".split())

OUTCOME_WORDS = {
    "Lost": {"lose", "losing", "lost", "loss", "losses"},
    "Won": {"win", "winning", "won", "wins"},
}
FILTER_COLUMNS = ("account_name", "sales_agent", "product_name", "regional_office")


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for w in words:
        if w in STOPWORDS or len(w) < 2:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]  # crude plural folding: objections -> objection
        out.append(w)
    return out


@dataclass
class NoteIndex:
    notes: list[dict]
    k1: float = 1.5
    b: float = 0.75
    tf: list[Counter] = field(init=False)
    df: Counter = field(init=False)
    avg_len: float = field(init=False)

    def __post_init__(self):
        self.tf = [Counter(tokenize(n["note_text"])) for n in self.notes]
        self.df = Counter(t for c in self.tf for t in c)
        self.avg_len = sum(sum(c.values()) for c in self.tf) / max(len(self.tf), 1)
        self.values = {col: sorted({n[col] for n in self.notes if n.get(col)}, key=len, reverse=True) for col in FILTER_COLUMNS}

    @classmethod
    def from_warehouse(cls, warehouse) -> "NoteIndex":
        res = warehouse.run(
            "select note_id, opportunity_id, call_date, sales_agent, regional_office, account_name, "
            "product_name, deal_stage, note_text from marts.fct_call_notes",
            max_rows=None,
        )
        cols = [c.lower() for c in res["columns"]]
        return cls([dict(zip(cols, r)) for r in res["rows"]])

    def filters_for(self, question: str) -> dict:
        """Attribute filters mentioned in the question (longest names first, so 'GTX Plus Pro' beats 'GTX Pro')."""
        q = question.lower()
        found = {}
        for col, values in self.values.items():
            for v in values:
                if re.search(rf"(?<![a-z0-9]){re.escape(v.lower())}(?![a-z0-9])", q):
                    found[col] = v
                    break
        words = set(re.findall(r"[a-z]+", q))
        for stage, triggers in OUTCOME_WORDS.items():
            if words & triggers:
                found["deal_stage"] = stage
        return found

    def _bm25(self, i: int, terms: list[str]) -> float:
        n, score = len(self.notes), 0.0
        length = sum(self.tf[i].values())
        for t in terms:
            f = self.tf[i].get(t)
            if not f:
                continue
            idf = math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))
            score += idf * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * length / self.avg_len))
        return score

    def search(self, question: str, k: int = 8, filters: dict | None = None) -> dict:
        filters = self.filters_for(question) if filters is None else filters
        # Words used as filters still count for ranking (a competitor name is in the text).
        terms = tokenize(question)
        hits = []
        for i, n in enumerate(self.notes):
            if any(str(n.get(col)) != str(v) for col, v in filters.items()):
                continue
            s = self._bm25(i, terms)
            if s > 0 or not terms:
                hits.append((s, i))
        hits.sort(key=lambda x: (-x[0], self.notes[x[1]]["note_id"]))
        return {"filters": filters, "matches": len(hits), "notes": [{**self.notes[i], "score": round(s, 3)} for s, i in hits[:k]]}


SUMMARY_PROMPT = """You answer questions about sales calls using ONLY the call notes given.
Write two to four sentences. Cite the note ids you rely on in square brackets, like [N000123].
If the notes don't answer the question, say so plainly. Don't invent numbers that aren't in the notes."""


def answer_from_notes(llm, question: str, found: dict) -> str:
    if not found["notes"]:
        return "I found no call notes that match that question."
    lines = [f"[{n['note_id']}] {n['call_date']} | {n['account_name'] or 'unknown account'} | {n['product_name']} | "
             f"{n['deal_stage']} | {n['note_text']}" for n in found["notes"]]
    user = f"Question: {question}\n\nCall notes ({found['matches']} matched, top {len(lines)} shown):\n" + "\n".join(lines)
    return llm.chat([{"role": "system", "content": SUMMARY_PROMPT}, {"role": "user", "content": user}]).strip()
