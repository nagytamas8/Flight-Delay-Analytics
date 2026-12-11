"""End-to-end flight delay BI pipeline.

 check_inputs -> init_schema -> [load_openflights, load_bts] -> select_weather_airports
   -> load_weather (one mapped task per airport, paged by date range)
   -> dbt_run_core -> dbt_test_core
   -> [network_analysis, weather_correlations] -> train_model
   -> dbt_run_post -> dbt_test_post -> bootstrap_superset

Loaders are idempotent: unchanged files are skipped (fingerprint in raw.load_audit) and weather
API pages are cached as Parquet, so a daily run is cheap when nothing changed.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow import DAG
from airflow.decorators import task
from airflow.models.param import Param
from airflow.operators.bash import BashOperator

DBT_DIR = os.environ.get("DBT_PROJECT_DIR", "/opt/airflow/dbt")
DBT = f"cd {DBT_DIR} && dbt"

default_args = {
    "owner": "bi",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
}

with DAG(
    dag_id="flight_bi_pipeline",
    description="OpenFlights + BTS flights + Open-Meteo -> Postgres raw/staging/mart -> analytics -> Superset",
    schedule="@daily",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    params={"force_reload": Param(False, type="boolean", description="Reload source files even if unchanged")},
    tags=["bi", "flights", "dbt"],
) as dag:

    @task
    def check_inputs() -> None:
        from flightbi.config import get_settings

        s = get_settings()
        needed = [
            s.openflights_dir / "airports.dat", s.openflights_dir / "airlines.dat", s.openflights_dir / "routes.dat",
            s.bts_dir / "flights.csv", s.bts_dir / "airports.csv", s.bts_dir / "airlines.csv",
        ]
        missing = [str(p) for p in needed if not p.exists()]
        if missing:
            raise FileNotFoundError(f"Missing: {missing}. Run `make data` or `make sample` on the host first.")

    @task
    def init_schema() -> None:
        from flightbi.ingest import ddl

        ddl.ensure_raw_schema()

    @task(execution_timeout=timedelta(hours=1))
    def load_openflights(**context) -> dict:
        from flightbi.ingest import files

        return files.load_openflights(force=bool(context["params"]["force_reload"]))

    @task(execution_timeout=timedelta(hours=2))
    def load_bts(**context) -> dict:
        from flightbi.ingest import files

        return files.load_bts(force=bool(context["params"]["force_reload"]))

    @task
    def select_weather_airports() -> list[dict]:
        from flightbi.ingest import weather

        return weather.select_airports()

    @task(max_active_tis_per_dag=2, retries=4, retry_delay=timedelta(minutes=3), execution_timeout=timedelta(hours=1))
    def load_weather(airport: dict) -> dict:
        from flightbi.ingest import weather

        return weather.load_airport_weather(**airport)

    dbt_run_core = BashOperator(
        task_id="dbt_run_core",
        bash_command=f"{DBT} run --exclude tag:post_analytics",
        trigger_rule="all_success",
    )
    dbt_test_core = BashOperator(
        task_id="dbt_test_core",
        bash_command=f"{DBT} test --exclude tag:post_analytics",
    )

    @task(execution_timeout=timedelta(hours=1))
    def network_analysis() -> None:
        from flightbi.analytics import network

        network.run()

    @task(execution_timeout=timedelta(hours=1))
    def weather_correlations() -> None:
        from flightbi.analytics import correlation

        correlation.run()

    @task(execution_timeout=timedelta(hours=2))
    def train_model() -> dict:
        from flightbi.analytics import model

        res = model.run()
        return {"roc_auc": res["roc_auc"], "pr_auc": res["pr_auc"], "marginal": res["marginal"]}

    dbt_run_post = BashOperator(
        task_id="dbt_run_post",
        bash_command=f"{DBT} run --select tag:post_analytics",
    )
    dbt_test_post = BashOperator(
        task_id="dbt_test_post",
        bash_command=f"{DBT} test --select tag:post_analytics",
    )

    bootstrap_superset = BashOperator(
        task_id="bootstrap_superset",
        bash_command="python ${SUPERSET_BOOTSTRAP:-/opt/airflow/superset/bootstrap_dashboard.py}",
        retries=3,
    )

    # ------------------------------------------------------------------ wiring
    inputs = check_inputs()
    schema = init_schema()
    of = load_openflights()
    bts = load_bts()
    airports = select_weather_airports()
    weather_loads = load_weather.expand(airport=airports)

    inputs >> schema >> [of, bts]
    bts >> airports                       # airport list + date window come from raw.bts_flights
    of >> airports                        # coordinates come from raw.openflights_airports
    weather_loads >> dbt_run_core >> dbt_test_core

    net, corr, model_task = network_analysis(), weather_correlations(), train_model()
    dbt_test_core >> net >> model_task
    dbt_test_core >> corr
    [model_task, corr] >> dbt_run_post >> dbt_test_post >> bootstrap_superset
