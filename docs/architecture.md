# Architecture

```mermaid
flowchart LR
    subgraph Sources
        M[Maven CRM CSVs<br/>accounts, products,<br/>sales teams, pipeline]
        S[Synthetic layer<br/>leads, call notes]
    end

    subgraph dbt["dbt Core (transform)"]
        direction TB
        ST[staging<br/>clean + rename] --> INT[intermediate<br/>deal flags, new logo logic] --> MART[marts<br/>fct_opportunities, fct_leads,<br/>fct_call_notes, dims]
    end

    subgraph Snowflake
        direction TB
        SV[Semantic view<br/>metrics, dimensions,<br/>synonyms]
        OSI[(OSI / Apache Ossie<br/>document written by dbt)]
        OSI -. generates / documents .-> SV
    end

    subgraph Analyst["Free analyst (runs locally)"]
        direction TB
        CA[Text-to-SQL<br/>free LLM, prompt from<br/>the semantic layer]
        CS[Call-note search<br/>BM25 + LLM summary]
    end

    subgraph Slack
        BOT[Bolt bot<br/>Socket Mode, runs locally]
        U((Employee))
    end

    M --> ST
    S --> ST
    MART --> SV
    OSI -. prompt .-> CA
    SV -. synonyms, rules .-> CA
    CA -- "SQL (read-only role)" --> MART
    MART --> CS
    U -- "How many new logos<br/>did we win in Q3?" --> BOT
    BOT --> CA
    BOT --> CS
    CA -- "answer + SQL" --> BOT
    CS -- "matching notes" --> BOT
    BOT --> U

    DUCK[(DuckDB<br/>local dev)]
    MART -. "dev target<br/>(free, before trial)" .-> DUCK
```

## Why each piece is there

| Layer | Tool | Role |
|---|---|---|
| Data | Maven CRM + synthetic | Realistic B2B pipeline, plus the leads and free text Maven lacks |
| Transform | dbt Core | Tested, documented models; one codebase for DuckDB and Snowflake |
| Local warehouse | DuckDB | Free modelling before the 30-day Snowflake trial starts |
| Semantic layer | Snowflake semantic views | Business definitions (win rate, new logos, pipeline value), queryable in SQL and the source of the LLM prompt |
| Standard | OSI (Apache Ossie) | Vendor-neutral document for the same metrics, written by dbt, so they are not locked to one tool ([semantic-layer.md](semantic-layer.md)) |
| Structured Q&A | Free LLM (Groq free tier by default) | Turns a question into SQL using the semantic layer's definitions ([analyst.md](analyst.md)). Stands in for Cortex Analyst, which needs a card on a trial |
| Unstructured Q&A | BM25 search + LLM summary | Retrieves relevant call notes ("why do we lose to Rivalis?"). Stands in for Cortex Search |
| Activation | Slack Bolt app | Where employees ask; replies with the answer, the SQL, and sources |
| Quality | Automated evals | Golden questions scored against the analyst's answers, so changes are measured ([evals.md](evals.md)) |

## Request flow (step 3)

1. An employee mentions the bot in Slack.
2. The bot routes the question: numbers go to text-to-SQL, "why / what did they say" goes to call-note search.
3. The LLM writes SQL from the semantic layer's definitions; a guard checks it is read-only, and it runs as the read-only `ANALYST` role.
4. The reply shows the answer and the SQL (for trust), or the summary and the note ids it used.

If a payment card is ever added to the Snowflake account, Cortex Analyst can replace step 3
and be scored with the same evals (`--candidate cortex`).
