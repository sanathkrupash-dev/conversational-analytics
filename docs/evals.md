# Automated evals, explained

## The problem evals solve

A chatbot that answers "What's our win rate?" can be wrong in ways that look right. It
might divide by all deals instead of closed deals and say 48% instead of 63%. Nobody
notices, because the answer is a plausible number in a confident sentence.

You can't fix that by trying a few questions by hand after every change. You change a
synonym, an instruction or a metric and something that used to work breaks quietly.
**Automated evals** are how you catch that: a fixed set of questions with known right
answers, run by a script, that gives a score you can track.

Think of them as unit tests for an AI system. The difference is that an AI system is not
deterministic and is rarely 100% right, so instead of pass/fail for the whole build you
watch a **score**, and you ask whether a change made it go up or down.

## The three parts of an eval

| Part | In this project | File |
|---|---|---|
| **Dataset**: questions with known right answers (a "golden set") | 29 sales questions an employee might ask, each with hand-written SQL that gives the right answer from the dbt marts | [`evals/golden_questions.yml`](../evals/golden_questions.yml) |
| **System under test**: the thing producing answers | Cortex Analyst on the Snowflake semantic view (step 3). For now, a stand-in "analyst" | [`evals/candidates/`](../evals/candidates/) |
| **Grader**: compares the answer with the right one | A script that runs both and compares the result tables | [`evals/run_evals.py`](../evals/run_evals.py) |

## How the grader decides

Text-to-SQL has a handy property: the answer is a table of numbers, so you can check it
exactly instead of asking another model whether it "looks right". This is called
**execution accuracy**: run the candidate's SQL, run the golden SQL, compare the results.

The grader is forgiving about form and strict about substance:

- **Column names and order don't matter.** `revenue, manager` and `manager, total_rev` are the same answer.
- **Extra columns are fine.** Returning the manager as well as the agent is not wrong.
- **Rates can be fractions or percentages.** 0.632 and 63.2 both count.
- **Numbers get a 0.5% tolerance**, so rounding doesn't fail a correct answer.
- **Row order matters only when the question says so** ("top 5", "highest first").
- **For "which one" questions only the name has to match** (`compare: {match: [0]}`).

It never compares SQL text. Two very different queries that return the same numbers both pass.

## How the golden set is built

Each question is tagged so the score can be sliced:

- **category**: revenue, performance, pipeline, funnel, new logos
- **difficulty**: easy (one metric), medium (a filter or a breakdown), hard (a nuance a model can get wrong)

The hard ones carry the most signal. Each has a `notes` line explaining the trap:

| Question | The trap |
|---|---|
| How many new logos have we won? | Counting won deals (4,238) instead of first wins per account (85) |
| How many new customers did we win in Q2 2017? | Counting accounts with any win in Q2 instead of first wins |
| Which region had the most revenue last quarter? | "Last quarter" means Q4 2017 (the data ends then), not the real calendar |
| How many open deals have been engaged for more than 180 days? | Measuring age from today's real date makes every deal stale |
| On average, how many days to close a won deal? | The standard metric covers all closed deals, not just won ones |

The golden SQL reads the **reporting marts** (`mart_*`), while Cortex Analyst will read the
**semantic view** built on the fact and dimension tables. Two independent routes to the same
number: if they disagree, one of them is wrong, and the eval tells you which question to look at.

Expected answers are computed once and frozen in
[`evals/expected_answers.json`](../evals/expected_answers.json). That means a change to the
data or models that moves an answer shows up as a diff you can review, instead of the answer
key silently changing with it.

## Try it

```bash
make build        # build the marts on DuckDB
make evals        # self-check: the golden SQL must score 100% against the frozen answers
make evals-demo   # score a deliberately flawed analyst
```

`make evals-demo` scores [`naive_analyst.yml`](../evals/candidates/naive_analyst.yml), SQL that
a rushed analyst or a model might write. It gets **19 of 29 (66%)**, and **1 of 7 hard
questions**. See the [example report](evals-example-report.md).

One of its answers is a good lesson. For "Which manager's team has the highest win rate?" it
averages each agent's win rate, which is the wrong method, but here it happens to pick the
right manager, so it passes. Evals score answers, not reasoning. A bigger, more varied golden
set makes lucky passes rarer.

## How this will be used in step 3

```bash
python evals/run_evals.py score --candidate cortex --semantic-view CONVO_ANALYTICS.SEMANTIC.SV_SALES
```

This sends every question to Cortex Analyst, runs the SQL it writes, and scores the result.
The experiments that become possible:

1. **Baseline**: score `SV_SALES_OSSIE`, the view published straight from the Ossie document, which has no synonyms or instructions.
2. **Add context**: score `SV_SALES`, which adds synonyms, SQL instructions and verified queries. Did the score go up? On which categories?
3. **Fix and re-run**: for each failure, read the SQL Cortex wrote, improve the semantic view (a synonym, a description, an instruction), and re-run. Keep changes that raise the score without breaking other questions.

Each run costs a few Cortex credits, so the set is kept to about 30 questions.

## Rules that keep evals honest

- **Never put eval questions in the verified queries.** Cortex Analyst would then be recalling the answer instead of working it out, and the score would be meaningless. [`scripts/validate_semantic_layer.py`](../scripts/validate_semantic_layer.py) checks for this.
- **Don't tune on everything.** If you edit the semantic view until every eval question passes, you may only have taught it these 29 questions. A common practice is to hold back a few questions you never look at while tuning and check them at the end.
- **Change one thing at a time** and re-run, so you know what caused a change in score.
- **Read the failures, not just the score.** A failure can be the model's fault, a vague question, or a wrong golden answer. All three happen.
- **Expect some noise.** Language models can answer the same question differently on different runs. Run twice before trusting a small change.

## Where evals go next

This project uses execution accuracy because the answers are numbers. Other kinds of eval
you will see elsewhere:

- **LLM-as-judge**: another model grades free-text answers against a rubric. Useful for Cortex Search answers in step 3 ("does this summary of call notes answer the question?").
- **Retrieval evals**: did search return the right documents (precision and recall)?
- **Human review**: people rate a sample of real answers. Slower, but catches what scripts miss.
- **Regression gating in CI**: fail a pull request if the score drops below a threshold (`--min-accuracy`).
