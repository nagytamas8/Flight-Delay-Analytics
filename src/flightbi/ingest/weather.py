"""Open-Meteo hourly weather loader: paged by airport and date range, cached as Parquet.

Modes (WEATHER_MODE):
  api       real REST calls to Open-Meteo (archive or historical-forecast endpoint)
  synthetic deterministic offline weather, used with the generated sample data
All timestamps are requested/stored in UTC (timezone=GMT); dbt joins flights on UTC hour.
"""
from __future__ import annotations

import logging
import time
import zlib
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from ..config import get_settings
from ..db import copy_dataframe, pg_connection, read_sql
from . import ddl

log = logging.getLogger(__name__)

ENDPOINTS = {
    "archive": "https://archive-api.open-meteo.com/v1/archive",
    "historical-forecast": "https://historical-forecast-api.open-meteo.com/v1/forecast",
}
HOURLY_VARS = [
    "temperature_2m", "relative_humidity_2m", "precipitation", "rain", "snowfall",
    "cloud_cover", "pressure_msl", "wind_speed_10m", "wind_gusts_10m", "weather_code",
]
# raw.weather_hourly columns after airport_iata/time_utc
VALUE_COLUMNS = HOURLY_VARS + ["visibility"]


# --------------------------------------------------------------------------- airport selection
def select_airports(top_n: int | None = None) -> list[dict]:
    """Busiest origin airports (+ coordinates) and the date window to fetch.

    The window is padded by one day on each side: local departure times convert to UTC hours
    that spill into the neighbouring day.
    """
    s = get_settings()
    top_n = top_n or s.weather_top_n
    sql = """
    WITH vol AS (
      SELECT origin_airport AS iata, count(*) AS n
      FROM raw.bts_flights
      WHERE origin_airport ~ '^[A-Z]{3}$'
      GROUP BY 1
    ), of AS (
      SELECT DISTINCT ON (iata) iata, latitude::float8 AS lat, longitude::float8 AS lon
      FROM raw.openflights_airports
      WHERE iata ~ '^[A-Z]{3}$' AND latitude IS NOT NULL
      ORDER BY iata, airport_id::int
    )
    SELECT v.iata,
           coalesce(of.lat, b.latitude::float8) AS latitude,
           coalesce(of.lon, b.longitude::float8) AS longitude,
           v.n AS flights
    FROM vol v
    LEFT JOIN of ON of.iata = v.iata
    LEFT JOIN raw.bts_airports b ON b.iata_code = v.iata
    WHERE coalesce(of.lat, b.latitude::float8) IS NOT NULL
    ORDER BY v.n DESC
    LIMIT :n
    """
    airports = read_sql(sql, {"n": top_n})
    window = read_sql(
        """SELECT min(make_date(year::int, month::int, day::int)) AS d0,
                  max(make_date(year::int, month::int, day::int)) AS d1
           FROM raw.bts_flights WHERE year ~ '^[0-9]+$'"""
    ).iloc[0]
    start = (pd.Timestamp(window["d0"]) - pd.Timedelta(days=1)).date().isoformat()
    end = (pd.Timestamp(window["d1"]) + pd.Timedelta(days=1)).date().isoformat()
    return [
        {
            "iata": r.iata,
            "latitude": float(r.latitude),
            "longitude": float(r.longitude),
            "start_date": start,
            "end_date": end,
        }
        for r in airports.itertuples()
    ]


# --------------------------------------------------------------------------- real API
def _date_chunks(start: date, end: date, days: int):
    cur = start
    while cur <= end:
        nxt = min(cur + timedelta(days=days - 1), end)
        yield cur, nxt
        cur = nxt + timedelta(days=1)


def _fetch_chunk(session: requests.Session, iata: str, lat: float, lon: float,
                 start: date, end: date, max_attempts: int = 6) -> pd.DataFrame:
    s = get_settings()
    hourly = list(HOURLY_VARS) + (["visibility"] if s.weather_endpoint == "historical-forecast" else [])
    params = {
        "latitude": round(lat, 4), "longitude": round(lon, 4),
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "hourly": ",".join(hourly), "timezone": "GMT",
        "wind_speed_unit": "kmh", "precipitation_unit": "mm", "temperature_unit": "celsius",
    }
    url = ENDPOINTS[s.weather_endpoint]
    for attempt in range(1, max_attempts + 1):
        resp = session.get(url, params=params, timeout=60)
        if resp.status_code == 200:
            payload = resp.json()["hourly"]
            df = pd.DataFrame(payload).rename(columns={"time": "time_utc"})
            df.insert(0, "airport_iata", iata)
            for col in VALUE_COLUMNS:
                if col not in df:
                    df[col] = np.nan
            return df
        if resp.status_code in (429, 500, 502, 503, 504):
            wait = float(resp.headers.get("Retry-After", 0)) or min(5 * 2 ** (attempt - 1), 120)
            log.warning("%s %s..%s -> HTTP %s, retry %d/%d in %.0fs",
                        iata, start, end, resp.status_code, attempt, max_attempts, wait)
            time.sleep(wait)
            continue
        resp.raise_for_status()
    raise RuntimeError(f"Open-Meteo gave up for {iata} {start}..{end}")


def _cache_path(iata: str, start: date, end: date) -> Path:
    s = get_settings()
    d = s.cache_dir / "weather" / s.weather_endpoint
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{iata}_{start}_{end}.parquet"


def _api_weather(iata: str, lat: float, lon: float, start: date, end: date) -> pd.DataFrame:
    s = get_settings()
    frames = []
    with requests.Session() as session:
        for a, b in _date_chunks(start, end, s.weather_chunk_days):
            path = _cache_path(iata, a, b)
            if path.exists():
                frames.append(pd.read_parquet(path))
                continue
            df = _fetch_chunk(session, iata, lat, lon, a, b)
            df.to_parquet(path, index=False)          # PyArrow-backed cache -> re-runs are free
            frames.append(df)
            time.sleep(s.weather_request_delay)       # stay inside the free-tier rate limit
    return pd.concat(frames, ignore_index=True)


# --------------------------------------------------------------------------- synthetic weather
_GRID_START = pd.Timestamp("2010-01-01")
_GRID_END = pd.Timestamp("2030-12-31 23:00")


def synthetic_weather(iata: str, lat: float, start: date | str, end: date | str) -> pd.DataFrame:
    """Deterministic fake weather. Values depend only on (iata, absolute hour), so any slice
    requested by the generator and by the loader is identical."""
    rng = np.random.default_rng(zlib.crc32(iata.encode()))
    hours = pd.date_range(_GRID_START, _GRID_END, freq="h")
    n = len(hours)
    doy = hours.dayofyear.to_numpy()
    hod = hours.hour.to_numpy()

    def smooth(window: int) -> np.ndarray:
        x = np.convolve(rng.normal(size=n + window - 1), np.ones(window) / window, mode="valid")
        return (x - x.mean()) / x.std()

    storm = smooth(36)            # multi-day weather systems
    local = smooth(6)             # short-term variation
    seasonal = -1.0 * np.cos(2 * np.pi * (doy - 15) / 365.25)
    amp = 8 + 0.25 * max(abs(lat) - 25, 0)
    temp = 15 - 0.45 * (abs(lat) - 35) + amp * seasonal + 4 * np.sin(2 * np.pi * (hod - 9) / 24) + 2 * local
    wind = np.clip(11 + 5 * storm + 2 * local + rng.normal(0, 1.5, n), 1, None)
    gust = wind * 1.5 + np.abs(rng.normal(0, 3, n))
    p_wet = 1 / (1 + np.exp(-(2.0 * (storm - 1.1))))
    precip = np.where(rng.random(n) < p_wet, rng.exponential(1.8, n), 0.0)
    snowfall = np.where(temp < 0, precip * 0.8, 0.0)
    rain = np.where(temp >= 0, precip, 0.0)
    cloud = np.clip(50 + 22 * storm + 10 * local + rng.normal(0, 8, n), 0, 100)
    humidity = np.clip(65 + 12 * storm + rng.normal(0, 8, n), 15, 100)
    pressure = 1013 - 5 * storm + rng.normal(0, 1.5, n)
    code = np.zeros(n, dtype=int)
    code[cloud > 80] = 3
    code[(humidity > 96) & (wind < 6)] = 45
    code[rain > 0.1] = 61
    code[snowfall > 0.1] = 71
    code[(gust > 65) & (precip > 2)] = 95

    df = pd.DataFrame({
        "airport_iata": iata,
        "time_dt": hours,
        "temperature_2m": temp.round(1), "relative_humidity_2m": humidity.round(0),
        "precipitation": precip.round(2), "rain": rain.round(2), "snowfall": snowfall.round(2),
        "cloud_cover": cloud.round(0), "pressure_msl": pressure.round(1),
        "wind_speed_10m": wind.round(1), "wind_gusts_10m": gust.round(1),
        "weather_code": code, "visibility": np.nan,
    })
    mask = (df["time_dt"] >= pd.Timestamp(start)) & (df["time_dt"] < pd.Timestamp(end) + pd.Timedelta(days=1))
    df = df.loc[mask].reset_index(drop=True)
    df.insert(1, "time_utc", df["time_dt"].dt.strftime("%Y-%m-%dT%H:%M"))
    return df.drop(columns="time_dt")


# --------------------------------------------------------------------------- public entry point
def load_airport_weather(iata: str, latitude: float, longitude: float,
                         start_date: str, end_date: str) -> dict:
    """Fetch (or read from cache) and load one airport. Idempotent: replaces that airport's rows."""
    s = get_settings()
    ddl.ensure_raw_schema()
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if s.weather_mode == "synthetic":
        df = synthetic_weather(iata, latitude, start, end)
    elif s.weather_mode == "api":
        df = _api_weather(iata, latitude, longitude, start, end)
    else:
        raise ValueError(f"Unknown WEATHER_MODE {s.weather_mode!r}")

    with pg_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM raw.weather_hourly WHERE airport_iata = %s", (iata,))
        rows = copy_dataframe(cur, df, "raw.weather_hourly", ddl.WEATHER_COLUMNS)
    log.info("weather %s: %d hourly rows", iata, rows)
    return {"iata": iata, "rows": rows}


def load_all_weather() -> list[dict]:
    """Sequential variant used by the CLI (Airflow maps one task per airport instead)."""
    return [load_airport_weather(**a) for a in (
        {k: v for k, v in item.items() if k != "flights"} for item in select_airports()
    )]
