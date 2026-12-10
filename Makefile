.PHONY: setup data build docs clean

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

build:            ## load seeds, build models, run tests (DuckDB)
	$(DBT) build --profiles-dir .

docs:             ## browse model docs + lineage at http://localhost:8080
	$(DBT) docs generate --profiles-dir . && $(DBT) docs serve --profiles-dir .

clean:
	rm -rf dbt/target dbt/logs logs *.duckdb
