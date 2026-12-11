"""Batch loaders for the static CSV/DAT sources (OpenFlights, BTS flights/airports/airlines)."""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from ..config import get_settings
from ..db import copy_dataframe, pg_connection
from . import ddl

log = logging.getLogger(__name__)


def _fingerprint(*paths: Path) -> str:
    parts = []
    for p in paths:
        st = p.stat()
        parts.append(f"{p.name}:{st.st_size}:{int(st.st_mtime)}")
    return "|".join(parts)


def _require(*paths: Path) -> None:
    missing = [str(p) for p in paths if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Missing input files: " + ", ".join(missing)
            + ". Run `make data` (real data) or `make sample` (synthetic sample)."
        )


def _read_dat(path: Path, columns: list[str]) -> pd.DataFrame:
    """OpenFlights .dat files: headerless CSV, \\N = NULL."""
    df = pd.read_csv(
        path, header=None, names=columns, dtype=str,
        keep_default_na=False, na_values=["\\N", ""], encoding="utf-8",
    )
    return df


def load_openflights(force: bool = False) -> dict:
    s = get_settings()
    files = {
        "airports": s.openflights_dir / "airports.dat",
        "airlines": s.openflights_dir / "airlines.dat",
        "routes": s.openflights_dir / "routes.dat",
    }
    _require(*files.values())
    ddl.ensure_raw_schema()
    fp = _fingerprint(*files.values())
    result = {}
    with pg_connection() as conn, conn.cursor() as cur:
        if not force and ddl.already_loaded(cur, "openflights", fp):
            log.info("OpenFlights unchanged (%s), skipping", fp)
            return {"skipped": True}
        specs = [
            ("airports", "raw.openflights_airports", ddl.OPENFLIGHTS_AIRPORT_COLUMNS),
            ("airlines", "raw.openflights_airlines", ddl.OPENFLIGHTS_AIRLINE_COLUMNS),
            ("routes", "raw.openflights_routes", ddl.OPENFLIGHTS_ROUTE_COLUMNS),
        ]
        for key, table, cols in specs:
            df = _read_dat(files[key], cols)
            cur.execute(f"TRUNCATE {table}")
            result[key] = copy_dataframe(cur, df, table, cols)
            log.info("%s: %d rows", table, result[key])
        ddl.record_load(cur, "openflights", fp, sum(result.values()))
    return result


def _load_small_csv(cur, path: Path, table: str, columns: list[str]) -> int:
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    df.columns = [c.strip().lower() for c in df.columns]
    df = df.reindex(columns=columns)
    cur.execute(f"TRUNCATE {table}")
    return copy_dataframe(cur, df, table, columns)


def load_bts(force: bool = False) -> dict:
    """Flights (millions of rows, chunked COPY) plus the small airports/airlines lookups."""
    s = get_settings()
    flights = s.bts_dir / "flights.csv"
    airports = s.bts_dir / "airports.csv"
    airlines = s.bts_dir / "airlines.csv"
    _require(flights, airports, airlines)
    ddl.ensure_raw_schema()
    fp = _fingerprint(flights, airports, airlines) + f"|max={s.flights_max_rows}"
    result: dict = {}
    with pg_connection() as conn, conn.cursor() as cur:
        if not force and ddl.already_loaded(cur, "bts", fp):
            log.info("BTS unchanged (%s), skipping", fp)
            return {"skipped": True}

        result["airports"] = _load_small_csv(cur, airports, "raw.bts_airports", ddl.BTS_AIRPORT_COLUMNS)
        result["airlines"] = _load_small_csv(cur, airlines, "raw.bts_airlines", ddl.BTS_AIRLINE_COLUMNS)

        cur.execute("TRUNCATE raw.bts_flights RESTART IDENTITY")
        total = 0
        reader = pd.read_csv(
            flights, dtype=str, keep_default_na=False, na_values=[""],
            chunksize=s.flights_chunk_rows, low_memory=False,
        )
        for chunk in reader:
            chunk.columns = [c.strip().lower() for c in chunk.columns]
            chunk = chunk.reindex(columns=ddl.BTS_FLIGHT_COLUMNS)
            if s.flights_max_rows and total + len(chunk) > s.flights_max_rows:
                chunk = chunk.iloc[: s.flights_max_rows - total]
            total += copy_dataframe(cur, chunk, "raw.bts_flights", ddl.BTS_FLIGHT_COLUMNS)
            log.info("raw.bts_flights: %d rows loaded", total)
            if s.flights_max_rows and total >= s.flights_max_rows:
                break
        result["flights"] = total
        cur.execute("ANALYZE raw.bts_flights")
        ddl.record_load(cur, "bts", fp, total)
    return result
