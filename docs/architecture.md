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
        CA[Cortex Analyst<br/>text-to-SQL]
        CS[Cortex Search<br/>call notes index]
        OSI -. generates / documents .-> SV
        SV --> CA
    end

    subgraph Slack
        BOT[Bolt bot<br/>Socket Mode, runs locally]
        U((Employee))
    end

    M --> ST
    S --> ST
    MART --> SV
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
| Semantic layer | Snowflake semantic views | Business definitions (win rate, new logos, pipeline value) that Cortex Analyst reads |
| Standard | OSI (Apache Ossie) | Vendor-neutral document for the same metrics, written by dbt, so they are not locked to one tool ([semantic-layer.md](semantic-layer.md)) |
| Structured Q&A | Cortex Analyst | Turns a question into SQL against the semantic view |
| Unstructured Q&A | Cortex Search | Retrieves relevant call notes ("why do we lose to Rivalis?") |
| Activation | Slack Bolt app | Where employees ask; replies with the answer, the SQL, and sources |
| Quality | Automated evals | Golden questions scored against Cortex Analyst's answers, so changes are measured ([evals.md](evals.md)) |

## Request flow (step 3)

1. An employee mentions the bot in Slack.
2. The bot routes the question: numbers go to Cortex Analyst, "why/what did they say" goes to Cortex Search, and some questions use both.
3. Cortex Analyst returns SQL generated from the semantic view; the bot runs it and formats the result.
4. The reply shows the answer, the SQL (for trust), and links to source notes.
