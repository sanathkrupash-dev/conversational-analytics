"""One entry point for the Slack bot and the CLI: route the question, answer it, format it."""

from __future__ import annotations

from dataclasses import dataclass, field

from .formatting import notes_answer_text, sql_answer_text
from .note_search import NoteIndex, answer_from_notes
from .router import route
from .text_to_sql import Analyst


@dataclass
class AnalyticsService:
    llm: object
    warehouse: object
    profile: str = "tuned"
    summarise_notes: bool = True
    _notes: NoteIndex | None = field(default=None, init=False)

    def __post_init__(self):
        self.analyst = Analyst(self.llm, self.warehouse, self.profile)

    @property
    def notes(self) -> NoteIndex:
        if self._notes is None:  # built on first notes question, then kept in memory
            self._notes = NoteIndex.from_warehouse(self.warehouse)
        return self._notes

    def ask(self, question: str) -> dict:
        kind, q = route(question)
        if kind == "notes":
            found = self.notes.search(q)
            if self.summarise_notes:
                try:
                    answer = answer_from_notes(self.llm, q, found)
                except Exception as e:
                    answer = f"(Summary unavailable: {e}) Here are the closest notes."
            else:
                answer = "Closest call notes:"
            return {"route": "notes", "question": q, "found": found, "answer": answer, "text": notes_answer_text(answer, found)}
        res = self.analyst.answer(q)
        return {"route": "sql", **res, "text": sql_answer_text(res)}
