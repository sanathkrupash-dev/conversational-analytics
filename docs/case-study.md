# Case study: conversational analytics on a governed semantic layer, for $0

*A learning project, built and run in December 2026 on a Snowflake trial, a free LLM tier and
a free Slack workspace.*

## The problem

Sales teams have questions every day: how much pipeline do we have, which region won the most
last quarter, why are we losing deals to a competitor. Usually those questions queue up for an
analyst. "Chat with your data" tools promise to remove the queue, but they have a trust problem:
an LLM that writes SQL can return a confident, plausible and wrong number. Win rate divided by
all deals instead of closed deals is 48% instead of 63%, and nobody notices.

I wanted to learn how the current stack tackles that, end to end:

1. **Define metrics once**, in a governed semantic layer, instead of letting the model guess.
2. **Use the open standard** for those definitions (OSI, now Apache Ossie), so they aren't locked
   to one tool.
3. **Measure** how often the answers are right, with automated evals, instead of trying a few
   questions by hand.
4. **Meet people where they work**: Slack.

And do it with **zero spend**.

## The approach

```mermaid
flowchart LR
    A[Raw CSVs] --> B[dbt models]
    B --> C[OSI metric document]
    B --> D[Snowflake semantic views]
    C --> D
    D --> E[LLM text-to-SQL]
    E --> F[Slack bot]
    G[29 golden questions] -. score .-> E
```

**Data.** The Maven Analytics CRM Sales Opportunities dataset (about 8,800 B2B deals, 85
accounts, 35 sales agents, Oct 2016 to Dec 2017), plus a synthetic layer I generated: 14,080
leads that convert into those deals, and 17,207 short call notes to search.

**Modelling (dbt Core).** Staging, intermediate and mart models, plus reporting marts for
pipeline, conversion funnel, new logos and rep performance. Custom tests check that the marts
reconcile with each other (for example, every account has exactly one "new logo" deal). The
metrics live in dbt's semantic layer, and dbt Core 1.12 exports them as an Apache Ossie document.

**Semantic layer (Snowflake).** Two semantic views over the same tables, on purpose:

- `SV_SALES_OSSIE`, loaded straight from the OSI document: the portable baseline.
- `SV_SALES`, written with the `dbt_semantic_view` package, adding what a business user needs:
  synonyms ("deals", "bookings"), business rules ("treat today as 2017-12-31", "pipeline means
  open deals only") and verified example queries.

Having both let me measure what the extra context is worth.

**Text-to-SQL.** Snowflake's Cortex Analyst is the natural choice, but on a trial it needs a
payment card. Instead, a free LLM (`openai/gpt-oss-120b` on Groq's free tier) gets a prompt built
*only* from the semantic layer: the OSI document for the baseline, plus the `SV_SALES` extras for
the tuned version. A guard rejects anything that isn't a single read-only `SELECT`, and the query
runs as a read-only Snowflake role. If Snowflake rejects the SQL, the error goes back to the
model once to self-repair.

**Call-note search.** "Why" questions go to a BM25 keyword search over the call notes, with
filters for account, product, region and deal outcome, and the LLM summarises the top notes,
citing their ids.

**Slack.** A Bolt app in Socket Mode, running on my laptop, so no public server is needed. Every
answer shows the SQL that ran or the notes it used.

## Evals: how I knew it worked

The eval suite is 29 questions a sales employee might ask, each with hand-written SQL against the
**reporting marts**. The LLM never sees those marts, only the semantic layer, so two independent
routes have to agree on the number. The grader compares result tables (ignoring column names and
order, with a 0.5% tolerance), never SQL text. Expected answers are frozen in a JSON file, so a
model change that moves an answer shows up as a reviewable diff.

Seven questions are deliberately hard, each with a known trap: counting won deals instead of first
wins per account for "new logos", or measuring deal age from today's real date when the data ends
in 2017.

| Run | Prompt | Score |
|---|---|---|
| Baseline | OSI document only | **26/29 (90%)** |
| Tuned | OSI + synonyms, rules, verified queries | **28/29 (97%)** |
| Tuned, prompt bug fixed | same | **29/29 (100%)** |

What moved the score:

- **The date traps.** The baseline failed "Which region had the most revenue last quarter?" and
  "How many open deals have been engaged for more than 180 days?" because it used the real
  calendar. One business rule in `SV_SALES`, *treat today as 2017-12-31*, fixed both.
- **A bug in my own prompt builder.** The last failure was "average days to close a won deal". The
  generated prompt described `days_to_close` with the measure's text, "Sum of days", which led the
  model to treat a per-deal fact as a pre-summed total. Fixing the description fixed the answer.
  The eval caught a bug in my code, not the model's.

| Baseline: 26/29 | Tuned, before the fix: 28/29 |
|---|---|
| ![Eval report, baseline OSI-only prompt, 26 of 29](images/eval-report-baseline.png) | ![Eval report, tuned prompt, 28 of 29](images/eval-report.png) |

In the baseline, the "last quarter" question returns an empty result (the model looked for the
real current quarter) and the stale-deals question counts every deal. In the tuned run both pass,
and the remaining failure shows the model explaining that the data "only provides total
days_to_close summed over all closed deals": the symptom of the prompt-builder bug.

A caution I'd give anyone reading 100%: 29 questions is a small set, and I tuned against it. The
next step is a held-out slice I never look at while tuning.

## Results on real accounts

All of this ran on my own Snowflake trial (no card) and Slack workspace:

- `dbt build` on Snowflake: **89/89** models, seeds and tests pass, including `SV_SALES`.
- `sf-check`: **44/44**. Both semantic views exist; every one of the 18 metrics, queried through
  each view, matches the marts; both query forms work; the bot's role can't write.
- **The Slack bot answers.** Asked "which region had the most revenue last quarter?", it read
  "last quarter" as Q4 2017 and replied with the table (West **$989,861**) and the SQL.
- **Call-note search answers "Why are we losing deals to Rivalis?"** with a summary citing the
  notes it used. (The notes are synthetic and templated, so the themes are realistic in shape but
  repetitive; the point is the retrieval and citation flow.)

<p align="center">
  <img src="images/slack-answer.png" width="480"
       alt="The sales-analyst Slack bot answering which region had the most revenue last quarter, with the SQL that ran">
</p>

## What I learned

**About OSI and Snowflake**

- *Snowflake's Ossie loader only attaches a metric to a table if its formula references declared
  fields.* dbt wrote `SUM(leads.converted_flag)` (a raw column), the loader decided it was a
  derived metric and refused it. I proved the rule with a diagnostic script that tries rewrites,
  then added a small step that points formulas at declared measure names before publishing.
- *Metrics loaded from Ossie are view-level names*: `revenue` in `SV_SALES_OSSIE`, but
  `opportunities.revenue` in the hand-written view. Any client must handle both.
- *The standard carries definitions, not context.* Portable metrics got 90%. The last 10% was
  business context (synonyms, rules, an as-of date) that lives in the Snowflake-specific view.

**About LLM analytics**

- *The semantic layer is the prompt.* The model did well because it was told exactly what the
  tables, joins and metrics mean, not because it was clever.
- *Evals change how you work.* Every change became "did the score go up, and what broke?" instead
  of "it looks right". They also caught my own bug.
- *Show the SQL.* Putting the query in every Slack reply makes the answer checkable, which is most
  of what "trust" means here.

**About constraints**

- *No card meant no Cortex*, which turned out to be useful: building the text-to-SQL and search
  myself made every step visible, and the evals are ready to score Cortex later on equal terms.
- *Free tiers shaped the design*: a 60-second auto-suspend warehouse, a resource monitor, saved
  LLM answers so re-scoring costs no tokens, and a bot that runs locally.

## Limitations

- 29 golden questions, tuned against; no held-out set yet.
- One LLM, a couple of runs; model answers can vary between runs.
- Call notes are synthetic and templated.
- The bot runs on a laptop, with no auth beyond Slack workspace membership.
- The dataset is small and historical (ends December 2017).

## What I'd do next

1. **Cortex Analyst with a card**: score it on the same evals against `SV_SALES` for a free LLM vs
   Cortex comparison, then Cortex Search for the notes.
2. **A held-out eval slice** and more varied questions.
3. **Query through the semantic view** (`SEMANTIC_VIEW(...)`) instead of the tables, and compare.
4. **Hybrid search** with free local embeddings.

Also built, not yet demoed in a client: a read-only [MCP server](mcp.md) that exposes the same
semantic views to tools like Claude Desktop.

## Stack

dbt Core 1.12 · Snowflake semantic views · Apache Ossie (OSI) · Groq (`gpt-oss-120b`) ·
Slack Bolt (Python) · DuckDB for local development · Python 3

Code and setup: [README](../README.md) · [plan](plan.md) · [evals](evals.md) ·
[semantic layer](semantic-layer.md) · [free analyst](analyst.md)
