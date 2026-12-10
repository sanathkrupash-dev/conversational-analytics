-- One-time setup for the Snowflake 30-day trial. No payment card, so no Cortex: not needed.
-- Paste into a Snowsight SQL worksheet and run all (Ctrl/Cmd+Shift+Enter) as ACCOUNTADMIN.
-- Safe to re-run. Before running, paste your public key into step 4 (see docs/setup-accounts.md).

use role accountadmin;

-- 1. Cost guardrails ------------------------------------------------------------------
-- The trial comes with $400 of credits. These keep usage to a small fraction of that.
create warehouse if not exists TRANSFORM_XS
  warehouse_size = 'XSMALL'      -- smallest size: 1 credit per running hour
  auto_suspend = 60              -- stop after 60 s idle, so idle time costs nothing
  auto_resume = true
  initially_suspended = true;

-- The trial's default warehouse gets the same limits, in case something uses it.
alter warehouse if exists COMPUTE_WH set warehouse_size = 'XSMALL' auto_suspend = 60;

-- Account-level monitor: covers every warehouse. Notifies at 50% and 80%, suspends at 100%.
create resource monitor if not exists TRIAL_GUARD
  with credit_quota = 20 frequency = monthly start_timestamp = immediately
  triggers on 50 percent do notify
           on 80 percent do notify
           on 100 percent do suspend
           on 110 percent do suspend_immediate;
alter account set resource_monitor = TRIAL_GUARD;

-- 2. Roles -----------------------------------------------------------------------------
-- TRANSFORMER: dbt builds models and semantic views.   ANALYST: read-only, for the bot and evals.
create role if not exists TRANSFORMER;
create role if not exists ANALYST;
grant role ANALYST to role TRANSFORMER;
grant role TRANSFORMER to role SYSADMIN;
grant usage on warehouse TRANSFORM_XS to role ANALYST;
grant operate on warehouse TRANSFORM_XS to role TRANSFORMER;

-- 3. Database and schemas (same layout as DuckDB) ---------------------------------------
create database if not exists CONVO_ANALYTICS;
create schema if not exists CONVO_ANALYTICS.RAW;
create schema if not exists CONVO_ANALYTICS.STAGING;
create schema if not exists CONVO_ANALYTICS.INTERMEDIATE;
create schema if not exists CONVO_ANALYTICS.MARTS;
create schema if not exists CONVO_ANALYTICS.SEMANTIC;
create schema if not exists CONVO_ANALYTICS.DBT;
grant ownership on database CONVO_ANALYTICS to role TRANSFORMER copy current grants;
grant ownership on schema CONVO_ANALYTICS.RAW to role TRANSFORMER copy current grants;
grant ownership on schema CONVO_ANALYTICS.STAGING to role TRANSFORMER copy current grants;
grant ownership on schema CONVO_ANALYTICS.INTERMEDIATE to role TRANSFORMER copy current grants;
grant ownership on schema CONVO_ANALYTICS.MARTS to role TRANSFORMER copy current grants;
grant ownership on schema CONVO_ANALYTICS.SEMANTIC to role TRANSFORMER copy current grants;
grant ownership on schema CONVO_ANALYTICS.DBT to role TRANSFORMER copy current grants;

-- ANALYST can read the marts and query the semantic views, now and after every dbt rebuild.
grant usage on database CONVO_ANALYTICS to role ANALYST;
grant usage on schema CONVO_ANALYTICS.MARTS to role ANALYST;
grant usage on schema CONVO_ANALYTICS.SEMANTIC to role ANALYST;
grant select on all tables in schema CONVO_ANALYTICS.MARTS to role ANALYST;
grant select on future tables in schema CONVO_ANALYTICS.MARTS to role ANALYST;
grant select on future views in schema CONVO_ANALYTICS.MARTS to role ANALYST;
grant select on future semantic views in schema CONVO_ANALYTICS.SEMANTIC to role ANALYST;

-- 4. A service user for dbt, the evals and the bot (key-pair login, no password, no MFA prompts)
create user if not exists CA_SVC
  type = service
  default_role = ANALYST
  default_warehouse = TRANSFORM_XS
  comment = 'dbt + Slack bot for the conversational analytics prototype';
-- Paste the body of ~/.snowflake/ca_svc_key.pub (without the BEGIN/END lines) between the quotes:
alter user CA_SVC set rsa_public_key = 'PASTE_PUBLIC_KEY_HERE';
grant role TRANSFORMER to user CA_SVC;
grant role ANALYST to user CA_SVC;

-- 5. Check -----------------------------------------------------------------------------
show warehouses like 'TRANSFORM_XS';
show resource monitors;
show grants to role ANALYST;
