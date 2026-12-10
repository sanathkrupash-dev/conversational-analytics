.PHONY: setup data deps build validate evals evals-freeze evals-demo docs clean

VENV := .venv
BIN  := $(VENV)/bin
DBT  := cd dbt && ../$(BIN)/dbt

setup:            ## create a virtualenv and install dbt + DuckDB
	python3 -m venv $(VENV)
	$(BIN)/pip install -q -r requirements.txt
	test -f dbt/profiles.yml || cp dbt/profiles.example.yml dbt/profiles.yml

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

docs:             ## browse model docs + lineage at http://localhost:8080
	$(DBT) docs generate --profiles-dir . && $(DBT) docs serve --profiles-dir .

clean:
	rm -rf dbt/target dbt/logs dbt/dbt_packages logs *.duckdb evals/reports
