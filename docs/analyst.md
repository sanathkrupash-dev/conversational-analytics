# The free analyst: text-to-SQL and call-note search without Cortex

Snowflake's Cortex Analyst (text-to-SQL) and Cortex Search (retrieval) need a payment card on
a trial account. This project keeps to zero spend, so [`analyst/`](../analyst/) does the same two
jobs with a free LLM. It is small on purpose, so every step is visible.

```mermaid
flowchart LR
    Q((Question)) --> R{router}
    R -- numbers --> P[prompt from the<br/>semantic layer]
    P --> L[free LLM<br/>Groq / Gemini / Ollama]
    L --> G[read-only<br/>SQL guard]
    G --> W[(DuckDB or<br/>Snowflake)]
    W -- error: one retry --> L
    W --> A[answer + SQL]
    R -- why / what did they say --> S[BM25 search<br/>+ filters]
    S --> L2[LLM summary<br/>citing note ids]
    L2 --> A2[answer + source notes]
```

## Text-to-SQL ([`text_to_sql.py`](../analyst/text_to_sql.py))

**The prompt is the semantic layer.** [`semantic_context.py`](../analyst/semantic_context.py) turns the
Apache Ossie document that dbt writes into a compact description of tables, columns, joins and
metric formulas (about 2,000 tokens). The model never sees the reporting marts that the golden
eval SQL uses, so the evals measure the semantic layer plus the model, not a shortcut.

Two prompt profiles mirror the two Snowflake semantic views:

| Profile | Built from | Snowflake equivalent | Adds |
|---|---|---|---|
| `ossie` | Ossie document only | `SV_SALES_OSSIE` | portable definitions: tables, joins, metric formulas |
| `tuned` | Ossie document + `sv_sales.sql` | `SV_SALES` | synonyms, comments, business rules ("today" is 2017-12-31), verified example queries |

See exactly what the model gets: `python -m analyst context --profile ossie`.

**Safety.** The SQL must be one `SELECT`/`WITH` statement with no DDL, DML or file-reading
functions, or it is refused without retry. It runs on a read-only DuckDB connection or as the
read-only `ANALYST` role in Snowflake, so even a missed case cannot change data.

**Self-repair.** If the warehouse rejects the SQL (wrong column, dialect slip), the error goes
back to the model once. This is the same pattern hosted text-to-SQL products use.

## Call-note search ([`note_search.py`](../analyst/note_search.py))

Cortex Search is a managed hybrid index. The stand-in:

1. loads `marts.fct_call_notes` (17,207 notes) into memory once,
2. filters on attributes named in the question (account, agent, product, region, and "losing"/"won" for the deal outcome),
3. ranks the rest with **BM25**, the standard keyword relevance formula,
4. asks the LLM to answer from the top 8 notes only, citing note ids.

Limit: it is keyword search, so "pricey" does not find "price is above their budget". Free
local embeddings would fix that (stretch goal in [plan.md](plan.md)).

## Routing ([`router.py`](../analyst/router.py))

A keyword rule: "why / said / objections / competitor..." goes to search unless the question
also asks for a count or rate. Users can force it with `notes:` or `data:`. No LLM call is spent
on routing, which matters on a free quota.

## Choosing the model

`LLM_PROVIDER` picks a preset in [`llm.py`](../analyst/llm.py); every preset uses the same
OpenAI-compatible API, so swapping is one line in `.env`. On HTTP 429 (free-tier rate limit) the
client waits as long as the server asks and retries, so long eval runs slow down instead of failing.

## Tests

`make test` runs everything above offline against a fake OpenAI-compatible server that answers
with the golden SQL: the HTTP client, 429 retry, prompt building, SQL guard, retry loop, router,
search, and a full 29-question eval run through the `llm` candidate.
