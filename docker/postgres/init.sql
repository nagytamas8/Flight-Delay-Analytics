-- Runs once, when the Postgres volume is created.
-- The default DB (POSTGRES_DB=warehouse) holds the data warehouse.
CREATE DATABASE airflow;
CREATE DATABASE superset;

\connect warehouse
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS mart;
CREATE SCHEMA IF NOT EXISTS analytics;
