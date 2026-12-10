# Project plan

**Goal:** learn how to build conversational analytics end to end, and leave a clear,
reproducible portfolio piece. Use case: any employee can ask sales questions in Slack
(pipeline, lead conversion, new logos) and get a trustworthy answer.

**Constraints:** zero spend. Free tiers and trials only, used for learning and testing.

## Step 1. Repo, data and accounts (about 1 day)  ✓ done

- [x] GitHub repo (private while building, made public in step 4) with README, architecture diagram and `docs/`
- [x] dbt Core project that runs locally on DuckDB (no accounts needed)
- [x] Synthetic layer generator: leads that convert into Maven opportunities, and call notes
- [x] Load the Maven CRM dataset and build on DuckDB (all 52 models, seeds and tests pass)
- [x] Create a free Slack workspace (see [setup-accounts.md](setup-accounts.md))
- [ ] Snowflake trial: **wait** until step 2's models are done, so the 30-day clock is not wasted

## Step 2. dbt models and the semantic layer (about 3 to 5 days)

- Finish marts: pipeline, conversion funnel, new logos, rep performance; add tests
- Write metric definitions in OSI / Apache Ossie YAML
- Start the Snowflake trial; run `dbt build --target snowflake`
- Create Snowflake semantic views from dbt (`dbt_semantic_view` package), with synonyms and verified queries

## Step 3. Cortex Analyst + Cortex Search behind Slack (about 3 to 5 days)

- Cortex Analyst on the semantic view for text-to-SQL
- Cortex Search service over `fct_call_notes`
- Python Slack Bolt bot in Socket Mode, run locally (no hosting, no public URL)
- Replies include the answer, the SQL that ran, and source notes

## Step 4. Portfolio write-up (about 1 to 2 days)

- Architecture and design decisions, what OSI adds, sample questions with results
- Cost notes (how it stayed free), limitations, short demo GIF
- Make the repo public

## Cost guardrails

| Service | Free option | Guardrail |
|---|---|---|
| dbt | dbt Core (open source) | Develop on DuckDB first |
| Snowflake | 30-day trial with free credits | X-Small warehouse, 60 s auto-suspend, resource monitor. Trial suspends at the end, no auto-upgrade |
| Slack | Free workspace | Bot runs locally in Socket Mode |

**Open decision:** Snowflake Cortex (AI) features stay off on a trial until a payment card
is added. Adding one is not charged while trial credits last, but it is your choice.
Without it, steps 1, 2 and 4 still work. Source: [Snowflake trial accounts](https://docs.snowflake.com/en/user-guide/admin-trial-account).

## References

- [OSI specs finalized (Snowflake blog)](https://www.snowflake.com/en/blog/open-semantic-interchanges-specs-finalized/)
- [Getting started with dbt and semantic views using Apache Ossie](https://www.snowflake.com/en/developers/guides/getting-started-with-dbt-and-semantic-views-using-apache-ossie/)
- [dbt semantic view package](https://www.snowflake.com/en/engineering-blog/dbt-semantic-view-package/)
- [Maven CRM Sales Opportunities dataset](https://mavenanalytics.io/data-playground/crm-sales-opportunities)
