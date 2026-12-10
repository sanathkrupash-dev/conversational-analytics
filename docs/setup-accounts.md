# Account setup (all free, no payment card anywhere)

| Account | Needed for | Cost |
|---|---|---|
| GitHub | this repo | free |
| dbt | nothing to sign up for: dbt Core is a Python package (`make setup`) | free |
| Slack | the bot's workspace (done in step 1) and an app (step 3) | free workspace |
| Groq | the free LLM that writes SQL and summarises call notes | free tier, no card |
| Snowflake | warehouse + semantic views (step 3) | 30-day trial, no card |

Everything secret goes in `.env` (git-ignored). `make setup-step3` creates it from
[`.env.example`](../.env.example).

## 0. Your laptop (once)

1. Python 3.10 or newer. On a Mac with Python from python.org, also run **Install Certificates.command**
   (in `/Applications/Python 3.x/`), or downloads fail with SSL certificate errors.
2. Download the Maven CRM zip and save it as `data/crm_sales_opportunities.zip`
   (see [the data README](../dbt/seeds/maven_crm/README.md)).
3. `make setup data build`: the local DuckDB build from steps 1 and 2. Step 3 builds on it
   (`make setup-step3` comes after `make setup`).

## 1. Free LLM: Groq (5 minutes)

1. Sign in at <https://console.groq.com> (Google, GitHub or email). It does not ask for a card.
2. **API Keys > Create API Key**. Copy it into `.env` as `LLM_API_KEY=...`.
3. Check your limits under **Settings > Limits**. In late 2026 the free tier for
   `openai/gpt-oss-120b` was about 30 requests and 8,000 tokens per minute and 200,000 tokens
   per day. One question uses about 3,000 tokens, so a full eval run (29 questions) is roughly
   half a day's quota. `openai/gpt-oss-20b` has its own separate quota.
4. Try it: `make ask Q="What is our win rate by region?"` (runs on local DuckDB).

Groq says it does not train on API inputs. Alternatives, same code, change `LLM_PROVIDER`:

- `gemini`: Google AI Studio free tier (<https://aistudio.google.com/apikey>), no card. Free-tier prompts may be used by Google to improve its products, which is fine for this public sample data but not for real company data.
- `ollama`: a model on your own laptop (<https://ollama.com>), no account and no limits, but a 7B model writes weaker SQL than the hosted ones.

## 2. Snowflake trial (15 minutes; starts the 30-day clock)

1. Go to <https://signup.snowflake.com/>. Fill in name, email, company ("Personal"), role.
2. Choose **Standard** edition (credits go further than Enterprise) and any cloud and region near you.
   It does not ask for a card. Without one, Cortex AI features stay off, and that's fine: this
   project uses the free LLM instead.
3. Open the activation email, choose a username and password, and set up MFA when asked.
4. In Snowsight, note your **account identifier**: account menu (bottom left) > your account >
   **View account details** > *Account identifier* (looks like `ORGNAME-ACCOUNTNAME`). Put it in `.env`
   as `SNOWFLAKE_ACCOUNT`.
5. Make a key pair for the service user that dbt and the bot log in as (no password, no MFA prompts):

   ```bash
   mkdir -p ~/.snowflake
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out ~/.snowflake/ca_svc_key.p8 -nocrypt
   openssl rsa -in ~/.snowflake/ca_svc_key.p8 -pubout -out ~/.snowflake/ca_svc_key.pub
   chmod 600 ~/.snowflake/ca_svc_key.p8
   cat ~/.snowflake/ca_svc_key.pub    # copy the lines between BEGIN and END
   ```

6. Open [`snowflake/01_setup.sql`](../snowflake/01_setup.sql), paste the public key where it says
   `PASTE_PUBLIC_KEY_HERE`, then paste the whole script into a new SQL file in Snowsight
   (**Workspaces > + > SQL File**; older accounts call it **Projects > Worksheets > +**), make sure the
   role is **ACCOUNTADMIN**, and **Run All**. It creates:
   - warehouse `TRANSFORM_XS`: X-Small, auto-suspends after 60 seconds idle
   - resource monitor `TRIAL_GUARD`: 20 credits a month for the whole account, emails at 50% and 80%, suspends at 100%
   - roles `TRANSFORMER` (dbt builds) and `ANALYST` (read-only, used by the bot and evals)
   - database `CONVO_ANALYTICS` with the same schemas as DuckDB, and user `CA_SVC`
7. Back on your laptop: `make setup-step3`, then `make sf-build`, `make sf-publish`, `make sf-check`
   (see [plan.md](plan.md), step 3). If `sf-publish` fails, `make sf-diagnose` shows which form of
   the Ossie document Snowflake's loader accepts.

The trial suspends itself at the end of 30 days. It never upgrades to paid on its own.

## 3. Slack app (10 minutes)

1. At <https://api.slack.com/apps> choose **Create New App > From a manifest**, pick your workspace,
   and paste [`bot/manifest.yml`](../bot/manifest.yml).
2. **Install App** > Install to workspace. Copy the **Bot User OAuth Token** (`xoxb-...`) into `.env`
   as `SLACK_BOT_TOKEN`.
3. **Basic Information > App-Level Tokens > Generate**, scope `connections:write`. Copy the
   `xapp-...` token into `.env` as `SLACK_APP_TOKEN`.
4. `make bot` (or `make bot TARGET=snowflake`), then in Slack invite the bot to a channel
   (`/invite @sales-analyst`) and mention it, or DM it.

Socket Mode means the bot opens a connection from your laptop to Slack. Nothing is hosted and
no public URL is needed; the bot only answers while `make bot` is running.
