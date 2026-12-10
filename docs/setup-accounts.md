# Account setup (all free)

## GitHub
This repo. Nothing else needed.

## dbt
No account. dbt Core is installed with `make setup` (Python package).

## Slack (do now)
1. Create a free workspace at <https://slack.com/get-started#/createnew>.
2. Later (step 3) create an app at <https://api.slack.com/apps>, turn on **Socket Mode**,
   and add the bot scopes `app_mentions:read`, `chat:write`, `im:history`.
3. Keep the tokens in a local `.env` file (git-ignored). Never commit them.

## Snowflake (wait for step 2)
1. Sign up for a 30-day trial at <https://signup.snowflake.com/>. Standard or Enterprise edition, any cloud/region that lists Cortex.
2. First thing after login, run the guardrails:

```sql
create warehouse if not exists TRANSFORM_XS
  warehouse_size = 'XSMALL' auto_suspend = 60 auto_resume = true initially_suspended = true;

create resource monitor if not exists TRIAL_GUARD
  with credit_quota = 50 frequency = monthly start_timestamp = immediately
  triggers on 80 percent do notify
           on 100 percent do suspend;
alter warehouse TRANSFORM_XS set resource_monitor = TRIAL_GUARD;
```

3. Cortex Analyst and Cortex Search need a payment card on the trial account (not charged while trial credits last). Decide before step 3.
