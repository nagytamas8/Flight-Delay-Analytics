"""Central configuration, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

# src/flightbi/config.py -> repo root (or /opt/airflow inside the container)
_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    data_dir: Path
    cache_dir: Path
    artifact_dir: Path
    weather_mode: str          # api | synthetic
    weather_endpoint: str      # archive | historical-forecast
    weather_top_n: int
    weather_chunk_days: int
    weather_request_delay: float
    ml_sample_mod: int
    flights_chunk_rows: int
    flights_max_rows: int      # 0 = unlimited

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+psycopg2://{quote_plus(self.db_user)}:{quote_plus(self.db_password)}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )

    @property
    def openflights_dir(self) -> Path:
        return self.data_dir / "openflights"

    @property
    def bts_dir(self) -> Path:
        return self.data_dir / "bts"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        db_host=_env("WAREHOUSE_HOST", "localhost"),
        db_port=int(_env("WAREHOUSE_PORT", "5432")),
        db_name=_env("WAREHOUSE_DB", "warehouse"),
        db_user=_env("WAREHOUSE_USER", "bi"),
        db_password=_env("WAREHOUSE_PASSWORD", "bi_password"),
        data_dir=Path(_env("DATA_DIR", str(_ROOT / "data" / "raw"))),
        cache_dir=Path(_env("CACHE_DIR", str(_ROOT / "data" / "cache"))),
        artifact_dir=Path(_env("ARTIFACT_DIR", str(_ROOT / "artifacts"))),
        weather_mode=_env("WEATHER_MODE", "api"),
        weather_endpoint=_env("WEATHER_ENDPOINT", "archive"),
        weather_top_n=int(_env("WEATHER_TOP_N", "60")),
        weather_chunk_days=int(_env("WEATHER_CHUNK_DAYS", "92")),
        weather_request_delay=float(_env("WEATHER_REQUEST_DELAY", "1.0")),
        ml_sample_mod=int(_env("ML_SAMPLE_MOD", "10")),
        flights_chunk_rows=int(_env("FLIGHTS_CHUNK_ROWS", "250000")),
        flights_max_rows=int(_env("FLIGHTS_MAX_ROWS", "0")),
    )
