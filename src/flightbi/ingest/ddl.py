"""DDL for the RAW layer. Everything is TEXT: raw = exactly what the source delivered.
Typing, cleaning and joining happen in dbt (staging and mart layers)."""
from __future__ import annotations

from ..db import pg_connection

BTS_FLIGHT_COLUMNS = [
    "year", "month", "day", "day_of_week", "airline", "flight_number", "tail_number",
    "origin_airport", "destination_airport", "scheduled_departure", "departure_time",
    "departure_delay", "taxi_out", "wheels_off", "scheduled_time", "elapsed_time", "air_time",
    "distance", "wheels_on", "taxi_in", "scheduled_arrival", "arrival_time", "arrival_delay",
    "diverted", "cancelled", "cancellation_reason", "air_system_delay", "security_delay",
    "airline_delay", "late_aircraft_delay", "weather_delay",
]

WEATHER_COLUMNS = [
    "airport_iata", "time_utc", "temperature_2m", "relative_humidity_2m", "precipitation", "rain",
    "snowfall", "cloud_cover", "pressure_msl", "wind_speed_10m", "wind_gusts_10m", "weather_code",
    "visibility",
]

OPENFLIGHTS_AIRPORT_COLUMNS = [
    "airport_id", "name", "city", "country", "iata", "icao", "latitude", "longitude", "altitude",
    "tz_offset", "dst", "tz_database", "type", "source",
]
OPENFLIGHTS_AIRLINE_COLUMNS = [
    "airline_id", "name", "alias", "iata", "icao", "callsign", "country", "active",
]
OPENFLIGHTS_ROUTE_COLUMNS = [
    "airline", "airline_id", "source_airport", "source_airport_id", "dest_airport",
    "dest_airport_id", "codeshare", "stops", "equipment",
]
BTS_AIRPORT_COLUMNS = ["iata_code", "airport", "city", "state", "country", "latitude", "longitude"]
BTS_AIRLINE_COLUMNS = ["iata_code", "airline"]


def _table(name: str, columns: list[str], extra: str = "") -> str:
    cols = ",\n  ".join(f"{c} text" for c in columns)
    return f"CREATE TABLE IF NOT EXISTS raw.{name} (\n  {extra}{cols}\n);"


DDL = "\n".join(
    [
        "CREATE SCHEMA IF NOT EXISTS raw;",
        "CREATE SCHEMA IF NOT EXISTS staging;",
        "CREATE SCHEMA IF NOT EXISTS mart;",
        "CREATE SCHEMA IF NOT EXISTS analytics;",
        _table("openflights_airports", OPENFLIGHTS_AIRPORT_COLUMNS),
        _table("openflights_airlines", OPENFLIGHTS_AIRLINE_COLUMNS),
        _table("openflights_routes", OPENFLIGHTS_ROUTE_COLUMNS),
        _table("bts_airports", BTS_AIRPORT_COLUMNS),
        _table("bts_airlines", BTS_AIRLINE_COLUMNS),
        _table("bts_flights", BTS_FLIGHT_COLUMNS, extra="row_id bigint GENERATED ALWAYS AS IDENTITY,\n  "),
        _table("weather_hourly", WEATHER_COLUMNS),
        "CREATE INDEX IF NOT EXISTS ix_raw_weather_airport ON raw.weather_hourly (airport_iata);",
        """CREATE TABLE IF NOT EXISTS raw.load_audit (
  id bigserial PRIMARY KEY,
  source text NOT NULL,
  fingerprint text NOT NULL,
  rows_loaded bigint,
  loaded_at timestamptz NOT NULL DEFAULT now()
);""",
    ]
)


def ensure_raw_schema() -> None:
    with pg_connection() as conn, conn.cursor() as cur:
        cur.execute(DDL)


def already_loaded(cur, source: str, fingerprint: str) -> bool:
    cur.execute(
        "SELECT 1 FROM raw.load_audit WHERE source = %s AND fingerprint = %s LIMIT 1",
        (source, fingerprint),
    )
    return cur.fetchone() is not None


def record_load(cur, source: str, fingerprint: str, rows: int) -> None:
    cur.execute(
        "INSERT INTO raw.load_audit (source, fingerprint, rows_loaded) VALUES (%s, %s, %s)",
        (source, fingerprint, rows),
    )
