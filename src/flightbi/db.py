"""Database helpers (psycopg2 for bulk COPY, SQLAlchemy for pandas)."""
from __future__ import annotations

import io
from contextlib import contextmanager
from typing import Iterator, Sequence

import pandas as pd
import psycopg2
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from .config import get_settings


def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@contextmanager
def pg_connection() -> Iterator["psycopg2.extensions.connection"]:
    """Plain psycopg2 connection; commits on success, rolls back on error."""
    s = get_settings()
    conn = psycopg2.connect(
        host=s.db_host, port=s.db_port, dbname=s.db_name, user=s.db_user, password=s.db_password
    )
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def copy_dataframe(cur, df: pd.DataFrame, table: str, columns: Sequence[str]) -> int:
    """Bulk-load a DataFrame with COPY. NaN/None become NULL."""
    buf = io.StringIO()
    df.loc[:, list(columns)].to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    cols = ", ".join(columns)
    cur.copy_expert(f"COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '')", buf)
    return len(df)


def read_sql(sql: str, params: dict | None = None) -> pd.DataFrame:
    with get_engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def write_table(df: pd.DataFrame, name: str, schema: str = "analytics") -> None:
    """Replace analytics.<name> with the DataFrame."""
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    df.to_sql(name, engine, schema=schema, if_exists="replace", index=False, chunksize=5000, method="multi")
