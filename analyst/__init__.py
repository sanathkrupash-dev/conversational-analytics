"""Free, provider-agnostic stand-in for Cortex Analyst + Cortex Search.

  semantic_context  builds the LLM prompt from the semantic layer (Ossie document + sv_sales extras)
  llm               OpenAI-compatible chat client (Groq free tier, Gemini free tier, or local Ollama)
  warehouse         runs SQL on DuckDB (local) or Snowflake (trial)
  text_to_sql       question -> SQL -> rows, with a read-only guard and one self-repair retry
  note_search       BM25 keyword search over call notes, plus an optional LLM summary
  router            decides whether a question needs numbers (SQL) or call notes (search)
"""
