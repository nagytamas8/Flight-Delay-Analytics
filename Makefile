.PHONY: env up down logs data sample trigger bootstrap-superset spark \
        local-venv local-all local-ingest local-dbt local-analytics

COMPOSE ?= docker compose

env:
	@test -f .env || cp .env.example .env
	@echo ".env ready"

up: env
	mkdir -p data/cache artifacts
	$(COMPOSE) up -d --build
	@echo "Airflow:  http://localhost:8080  (admin/admin)"
	@echo "Superset: http://localhost:8088  (admin/admin)"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f airflow-scheduler

# real data: OpenFlights + Kaggle usdot/flight-delays (needs ~/.kaggle/kaggle.json)
data:
	bash scripts/download_data.sh

# tiny synthetic dataset in the real file formats (runs offline, minutes not hours)
sample:
	python3 scripts/generate_sample_data.py --out data/raw --days 120 --flights-per-day 1500
	@echo "Now set WEATHER_MODE=synthetic in .env"

trigger:
	$(COMPOSE) exec airflow-scheduler airflow dags trigger flight_bi_pipeline

bootstrap-superset:
	$(COMPOSE) exec airflow-scheduler python /opt/airflow/superset/bootstrap_dashboard.py

spark:
	$(COMPOSE) --profile spark run --rm spark-job

# ---- run everything without Docker against a local Postgres (see README) ----
local-venv:
	python3 -m venv .venv && .venv/bin/pip install -r docker/airflow/requirements.txt sqlalchemy "dbt-postgres==1.9.0"

local-ingest:
	python -m flightbi.cli ingest-all

local-dbt:
	cd dbt && dbt run --exclude tag:post_analytics && dbt test --exclude tag:post_analytics

local-analytics:
	python -m flightbi.cli analytics-all
	cd dbt && dbt run --select tag:post_analytics && dbt test --select tag:post_analytics

local-all: local-ingest local-dbt local-analytics
