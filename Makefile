.PHONY: setup setup-step3 data deps build validate evals evals-freeze evals-demo test ask bot evals-llm \
        sf-build sf-publish sf-diagnose sf-check sf-evals-golden \
        mcp-test mcp-check mcp-config mcp-install-desktop docs clean

VENV := .venv
BIN  := $(VENV)/bin
DBT  := cd dbt && ../$(BIN)/dbt
# dbt does not read .env, so export it first for the Snowflake targets
ENV  := set -a; [ -f .env ] && . ./.env; set +a;
# Snowflake once .env has an account, otherwise the local DuckDB file. Override with TARGET=duckdb.
TARGET  ?= $(shell grep -Eqs '^SNOWFLAKE_ACCOUNT=[A-Za-z0-9]' .env && echo snowflake || echo duckdb)
PROFILE ?= tuned

setup:            ## create a virtualenv and install dbt + DuckDB
	python3 -m venv $(VENV)
	$(BIN)/pip install -q -r requirements.txt
	test -f dbt/profiles.yml || cp dbt/profiles.example.yml dbt/profiles.yml

setup-step3:      ## step 3 extras: dbt-snowflake + Slack Bolt, and a .env to fill in
	$(BIN)/pip install -q -r requirements-snowflake.txt
	test -f .env || cp .env.example .env

data:             ## unzip the Maven CSVs and generate the synthetic layer
	@test -f data/crm_sales_opportunities.zip || (echo "Download the dataset first: see dbt/seeds/maven_crm/README.md" && exit 1)
	unzip -o -j data/crm_sales_opportunities.zip '*.csv' -d dbt/seeds/maven_crm
	$(BIN)/python scripts/generate_synthetic.py

deps:             ## install dbt packages (dbt_semantic_view, used on Snowflake only)
	$(DBT) deps --profiles-dir .

build: deps       ## load seeds, build models, run tests (DuckDB); also writes target/osi_document.json
	$(DBT) build --profiles-dir .

validate:         ## check the Ossie document and semantic view against the DuckDB marts
	$(BIN)/python scripts/validate_semantic_layer.py

evals:            ## self-check: score the golden SQL against the frozen answers (must be 100%)
	$(BIN)/python evals/run_evals.py score --candidate golden --min-accuracy 1.0

evals-freeze:     ## recompute expected answers after changing a golden question or the data
	$(BIN)/python evals/run_evals.py freeze

evals-demo:       ## score a deliberately flawed analyst, to see the evals catch mistakes
	$(BIN)/python evals/run_evals.py score --candidate file:evals/candidates/naive_analyst.yml

test:             ## offline tests of the free analyst (fake LLM server, DuckDB)
	$(BIN)/python -m unittest discover -s tests -v

ask:              ## ask one question: make ask Q="What is our win rate by region?" [TARGET=duckdb|snowflake]
	$(BIN)/python -m analyst ask "$(Q)" --target $(TARGET) --profile $(PROFILE)

bot:              ## run the Slack bot locally in Socket Mode [TARGET=duckdb|snowflake]
	$(BIN)/python bot/slack_app.py --target $(TARGET) --profile $(PROFILE)

evals-llm:        ## score the free LLM: make evals-llm PROFILE=ossie|tuned [TARGET=duckdb|snowflake] [IDS=id1,id2]
	$(BIN)/python evals/run_evals.py score --candidate llm --profile $(PROFILE) --target $(TARGET) --save-answers $(if $(IDS),--ids $(IDS))

sf-build:         ## dbt build on the Snowflake trial (also builds SV_SALES)
	$(ENV) $(DBT) deps --profiles-dir . && ../$(BIN)/dbt build --target snowflake --profiles-dir .

sf-publish:       ## publish SV_SALES_OSSIE from the Ossie document dbt wrote
	$(BIN)/python scripts/prepare_ossie_for_snowflake.py
	$(ENV) $(DBT) run-operation publish_semantic_view --target snowflake --profiles-dir . --args '{view_name: sv_sales_ossie}'

sf-diagnose:      ## try rewrites of the Ossie document to see which Snowflake's loader accepts
	$(BIN)/python scripts/diagnose_ossie.py

sf-check:         ## check both semantic views against the marts, and the read-only role
	$(BIN)/python scripts/check_snowflake.py

sf-evals-golden:  ## golden SQL on Snowflake must still score 100% (same data, same answers)
	$(BIN)/python evals/run_evals.py score --candidate golden --target snowflake --min-accuracy 1.0

mcp-test:         ## offline tests of the MCP server (fake Snowflake, no login)
	$(BIN)/python -m unittest tests.test_mcp_server -v

mcp-check:        ## start the MCP server like a client does and query both semantic views on Snowflake
	$(BIN)/python scripts/check_mcp.py

mcp-config:       ## print the settings for Claude Desktop, Claude Code and the MCP Inspector
	@$(BIN)/python scripts/mcp_config.py

mcp-install-desktop: ## add the MCP server to Claude Desktop's config (keeps other servers, saves a .bak)
	$(BIN)/python scripts/mcp_config.py --install-desktop

docs:             ## browse model docs + lineage at http://localhost:8080
	$(DBT) docs generate --profiles-dir . && $(DBT) docs serve --profiles-dir .

clean:
	rm -rf dbt/target dbt/logs dbt/dbt_packages logs *.duckdb evals/reports
