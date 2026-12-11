"""Weather <-> delay correlation analysis (writes analytics.weather_correlations)."""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from ..config import get_settings
from ..db import read_sql, write_table

log = logging.getLogger(__name__)

WEATHER_FEATURES = [
    "temperature_c", "humidity_pct", "precipitation_mm", "snowfall_cm", "cloud_cover_pct",
    "pressure_hpa", "wind_speed_kmh", "wind_gust_kmh", "visibility_m", "weather_severity",
    "is_adverse_weather",
]
NETWORK_FEATURES = ["origin_degree", "origin_out_degree", "dest_degree", "route_flights_count",
                    "route_popularity_pct", "distance_miles"]


def load_sample(columns: list[str] | None = None) -> pd.DataFrame:
    s = get_settings()
    cols = "*" if not columns else ", ".join(columns)
    sql = f"SELECT {cols} FROM mart.mart_ml_flight_features WHERE flight_id % {int(s.ml_sample_mod)} = 0"
    return read_sql(sql)


def run() -> pd.DataFrame:
    df = load_sample()
    log.info("correlation sample: %d rows", len(df))
    # cap extreme outliers so a few 1000-minute delays do not dominate Pearson
    delay = df["departure_delay_min"].clip(upper=df["departure_delay_min"].quantile(0.99))
    target = df["is_delayed_15"].astype(float)
    rows = []
    for feat in WEATHER_FEATURES + NETWORK_FEATURES:
        if feat not in df or df[feat].notna().sum() < 100:
            continue
        x = df[feat].astype(float)
        m = x.notna()
        rows.append({
            "feature": feat,
            "feature_group": "weather" if feat in WEATHER_FEATURES else "network",
            "n": int(m.sum()),
            "pearson_dep_delay": float(np.corrcoef(x[m], delay[m])[0, 1]),
            "spearman_dep_delay": float(x[m].rank().corr(delay[m].rank())),
            "point_biserial_delayed15": float(np.corrcoef(x[m], target[m])[0, 1]),
        })
    out = pd.DataFrame(rows)
    out["abs_spearman"] = out["spearman_dep_delay"].abs()
    out = out.sort_values("abs_spearman", ascending=False).reset_index(drop=True)
    write_table(out, "weather_correlations")
    log.info("correlations written:\n%s", out.head(10).to_string())
    return out
