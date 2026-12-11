#!/usr/bin/env python3
"""Create the Superset database connection, datasets, charts and the "Flight Delay Risk" dashboard
through Superset's REST API. Idempotent: re-running updates charts instead of duplicating them.

Env: SUPERSET_URL (default http://superset:8088), SUPERSET_ADMIN_USER / SUPERSET_ADMIN_PASSWORD,
     WAREHOUSE_HOST/PORT/DB/USER/PASSWORD (used to build the connection URI Superset will use).
Usage: python bootstrap_dashboard.py [--dry-run]
"""
from __future__ import annotations

import json
import os
import sys
import time
from urllib.parse import quote_plus

import requests

BASE = os.environ.get("SUPERSET_URL", "http://superset:8088").rstrip("/")
USER = os.environ.get("SUPERSET_ADMIN_USER", "admin")
PASSWORD = os.environ.get("SUPERSET_ADMIN_PASSWORD", "admin")
DB_NAME = "Flight Warehouse"
DASHBOARD_TITLE = "Flight Delay Risk"
DASHBOARD_SLUG = "flight-delay-risk"


def warehouse_uri() -> str:
    h = os.environ.get("WAREHOUSE_HOST", "postgres")
    p = os.environ.get("WAREHOUSE_PORT", "5432")
    d = os.environ.get("WAREHOUSE_DB", "warehouse")
    u = quote_plus(os.environ.get("WAREHOUSE_USER", "bi"))
    w = quote_plus(os.environ.get("WAREHOUSE_PASSWORD", "bi_password"))
    return f"postgresql+psycopg2://{u}:{w}@{h}:{p}/{d}"


# ----------------------------------------------------------------------------- metric helpers
def sql_metric(expr: str, label: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": expr, "label": label, "hasCustomLabel": True}


RATE = "CAST(SUM(delayed_flights) AS FLOAT) / NULLIF(SUM(flights), 0)"
M_DELAY_RATE = sql_metric(RATE, "Delay rate (>15 min)")

COMMON = {"adhoc_filters": [], "extra_form_data": {}, "time_range": "No filter"}


def where(expr: str) -> dict:
    return {"expressionType": "SQL", "sqlExpression": expr, "clause": "WHERE"}


def table_params(columns: list[str], order_col: str, asc: bool, limit: int, filters=None) -> dict:
    return {**COMMON, "viz_type": "table", "query_mode": "raw", "all_columns": columns,
            "order_by_cols": [json.dumps([order_col, asc])], "row_limit": limit, "server_pagination": False,
            "include_search": False, "table_timestamp_format": "smart_date", "adhoc_filters": filters or []}


def heatmap_params(x: str, y: str, show_values: bool) -> dict:
    """Superset 4.0.x ships the classic `heatmap` chart (heatmap_v2 arrived in a later release)."""
    return {**COMMON, "viz_type": "heatmap", "all_columns_x": x, "all_columns_y": y, "metric": M_DELAY_RATE,
            "normalize_across": "heatmap", "linear_color_scheme": "blue_white_yellow",
            "xscale_interval": 1, "yscale_interval": 1, "canvas_image_rendering": "pixelated",
            "left_margin": "auto", "bottom_margin": "auto", "show_legend": True, "show_perc": False,
            "show_values": show_values, "sort_x_axis": "alpha_asc", "sort_y_axis": "alpha_asc",
            "y_axis_format": ".1%", "row_limit": 10000}


US_VIEWPORT = {"longitude": -97, "latitude": 38.5, "zoom": 3.1, "bearing": 0, "pitch": 0}


# ----------------------------------------------------------------------------- readable names
# Applied as dataset column "verbose names": every table header, axis, legend and tooltip uses them.
LABELS = {
    "risk_rank": "Risk rank", "airport_key": "Airport (IATA code)", "city": "City", "state": "State",
    "flights": "Flights", "delayed_share": "Share of flights delayed > 15 min",
    "cancelled_rate": "Cancellation rate", "p90_dep_delay_min": "90th-percentile departure delay (min)",
    "avg_dep_delay_min": "Average departure delay (min)", "weather_delay_share": "Share of delay minutes caused by weather",
    "degree": "Direct connections (route-network degree)", "in_degree": "Incoming connections", "out_degree": "Outgoing connections",
    "obs_betweenness": "Hub-bridge score (betweenness centrality)", "of_betweenness": "Hub-bridge score, OpenFlights network",
    "obs_pagerank": "Network importance (PageRank)", "delay_spread_score": "Delay-spread score (0-1)",
    "overall_risk_score": "Overall risk score (0-100)", "delay_risk_index": "Delay risk index (0-100)",
    "delay_band": "Delay level", "route_key": "Route (origin-destination)", "distance_miles": "Distance (miles)",
    "model_mean_delay_prob": "Model-predicted delay probability", "route_risk_score": "Route risk score (0-100)",
    "feature": "Feature", "feature_group": "Feature group", "n": "Sample size",
    "spearman_dep_delay": "Spearman correlation with delay", "pearson_dep_delay": "Pearson correlation with delay",
    "point_biserial_delayed15": "Correlation with 'delayed > 15 min'", "threshold_type": "Decision threshold type",
    "threshold": "Decision threshold", "roc_auc": "ROC-AUC", "pr_auc": "PR-AUC", "precision": "Precision",
    "recall": "Recall", "f1": "F1 score", "tn": "True negatives (on time, predicted on time)",
    "fp": "False positives (on time, predicted delayed)", "fn": "False negatives (delayed, predicted on time)",
    "tp": "True positives (delayed, predicted delayed)", "auc_drop_mean": "AUC drop when feature is shuffled",
    "auc_drop_std": "AUC drop, std. deviation", "metric": "Network metric",
    "spearman_with_delayed_share": "Spearman correlation with delay rate", "n_airports": "Airports",
    "feature_set": "Feature set", "wind_band": "Wind gust", "precip_band": "Precipitation",
    "temp_band": "Temperature", "visibility_band": "Visibility", "dep_hour": "Scheduled departure hour (local)",
    "month": "Month", "full_date": "Date", "month_start": "Month", "airline_name": "Airline", "cause": "Delay cause",
    "delay_minutes": "Delay minutes", "latitude": "Latitude", "longitude": "Longitude",
    "n_features": "Number of features", "auc_gain_vs_baseline": "AUC gain vs. baseline",
    "marginal_auc_contribution": "Marginal AUC contribution",
}


def axes(x_title: str, y_title: str) -> dict:
    return {"x_axis_title": x_title, "x_axis_title_margin": 30, "y_axis_title": y_title,
            "y_axis_title_margin": 50, "y_axis_title_position": "Left"}

# ----------------------------------------------------------------------------- chart catalogue
# (name, dataset "schema.table", params). Row/width layout is in LAYOUT below.
CHARTS: list[tuple[str, str, dict]] = [
    ("KPI - Flights", "mart.mart_daily_kpi",
     {**COMMON, "viz_type": "big_number_total", "metric": sql_metric("SUM(flights)", "Flights"),
      "y_axis_format": "SMART_NUMBER", "subheader": "scheduled flights in period"}),
    ("KPI - Delay rate", "mart.mart_daily_kpi",
     {**COMMON, "viz_type": "big_number_total", "metric": M_DELAY_RATE, "y_axis_format": ".1%",
      "subheader": "departures > 15 min late"}),
    ("KPI - Cancellation rate", "mart.mart_daily_kpi",
     {**COMMON, "viz_type": "big_number_total",
      "metric": sql_metric("CAST(SUM(cancelled_flights) AS FLOAT) / NULLIF(SUM(flights), 0)", "Cancellation rate"),
      "y_axis_format": ".2%"}),
    ("KPI - Model ROC-AUC", "analytics.model_metrics",
     {**COMMON, "viz_type": "big_number_total", "metric": sql_metric("MAX(roc_auc)", "ROC-AUC"),
      "y_axis_format": ".3f", "subheader": "delay > 15 min, chronological test set"}),

    ("Delay rate and adverse weather share over time", "mart.mart_daily_kpi",
     {**COMMON, "viz_type": "echarts_timeseries_line", "x_axis": "full_date", "time_grain_sqla": "P1W",
      "metrics": [M_DELAY_RATE,
                  sql_metric("CAST(SUM(adverse_weather_share * flights) AS FLOAT) / NULLIF(SUM(flights), 0)",
                             "Adverse-weather share of departures")],
      "groupby": [], "row_limit": 10000, "show_legend": True, "rich_tooltip": True, "y_axis_format": ".0%",
      "truncate_metric": True, "comparison_type": "values", **axes("Week", "Share of departures")}),
    ("Delay minutes by BTS cause", "mart.mart_delay_causes_month",
     {**COMMON, "viz_type": "echarts_timeseries_bar", "x_axis": "month_start", "time_grain_sqla": "P1M",
      "metrics": [sql_metric("SUM(delay_minutes)", "Delay minutes")], "groupby": ["cause"], "stack": "Stack",
      "row_limit": 10000, "show_legend": True, "rich_tooltip": True, "y_axis_format": "SMART_NUMBER", **axes("Month", "Delay minutes")}),

    ("Airport map - delay band", "mart.mart_airport_risk",
     {**COMMON, "viz_type": "deck_scatter", "spatial": {"type": "latlong", "lonCol": "longitude", "latCol": "latitude"},
      "row_limit": 1000, "dimension": "delay_band", "color_scheme": "supersetColors",
      "point_radius_fixed": {"type": "metric", "value": sql_metric("MAX(flights)", "flights")},
      "multiplier": 1, "point_unit": "square_m", "min_radius": 6, "max_radius": 40, "opacity": 80,
      "viewport": US_VIEWPORT, "autozoom": False, "mapbox_style": "mapbox://styles/mapbox/light-v9",
      "legend_position": "tr", "legend_format": ",d"}),
    ("Riskiest routes - arcs", "mart.mart_route_risk",
     {**COMMON, "viz_type": "deck_arc",
      "start_spatial": {"type": "latlong", "lonCol": "origin_lon", "latCol": "origin_lat"},
      "end_spatial": {"type": "latlong", "lonCol": "dest_lon", "latCol": "dest_lat"},
      "row_limit": 60, "dimension": "delay_band", "color_scheme": "supersetColors", "stroke_width": 2,
      "viewport": US_VIEWPORT, "autozoom": False, "mapbox_style": "mapbox://styles/mapbox/light-v9",
      "adhoc_filters": [where("risk_rank <= 60")], "legend_position": "tr"}),

        ("Heatmap - wind x precipitation", "mart.mart_weather_delay_heatmap",
     heatmap_params("wind_band", "precip_band", True)),
        ("Heatmap - temperature x visibility", "mart.mart_weather_delay_heatmap",
     heatmap_params("temp_band", "visibility_band", True)),
        ("Heatmap - month x departure hour", "mart.mart_time_heatmap",
     heatmap_params("dep_hour", "month", False)),

    ("Riskiest airports", "mart.mart_airport_risk",
     table_params(["risk_rank", "airport_key", "city", "flights", "delayed_share", "cancelled_rate",
                   "p90_dep_delay_min", "weather_delay_share", "degree", "obs_betweenness",
                   "delay_spread_score", "overall_risk_score"], "risk_rank", True, 15)),
    ("Riskiest routes", "mart.mart_route_risk",
     table_params(["risk_rank", "route_key", "flights", "distance_miles", "delayed_share",
                   "model_mean_delay_prob", "avg_dep_delay_min", "route_risk_score"], "risk_rank", True, 20)),

    ("Delay rate by airline and month", "mart.mart_airline_month_kpi",
     {**COMMON, "viz_type": "echarts_timeseries_line", "x_axis": "month_start", "time_grain_sqla": "P1M",
      "metrics": [M_DELAY_RATE],
      "groupby": ["airline_name"], "row_limit": 10000, "show_legend": True, "rich_tooltip": True, "y_axis_format": ".0%", **axes("Month", "Share of flights delayed > 15 min")}),
    ("Weather and network correlations with delay", "analytics.weather_correlations",
     table_params(["feature", "feature_group", "n", "spearman_dep_delay", "pearson_dep_delay", "point_biserial_delayed15"],
                  "abs_spearman", False, 25)),

    ("Model ablation - ROC-AUC by feature set", "analytics.model_ablation",
     {**COMMON, "viz_type": "echarts_timeseries_bar", "x_axis": "feature_set", "metrics": [sql_metric("MAX(roc_auc)", "ROC-AUC")],
      "groupby": [], "row_limit": 20, "show_legend": False, "y_axis_format": ".3f", "y_axis_bounds": [0.5, None],
      "orientation": "vertical", "show_value": True, **axes("Feature set used by the model", "ROC-AUC (higher = better)")}),
    ("Permutation importance by feature group", "analytics.feature_importance",
     {**COMMON, "viz_type": "echarts_timeseries_bar", "x_axis": "feature",
      "metrics": [sql_metric("MAX(auc_drop_mean)", "AUC drop when permuted")], "groupby": [], "row_limit": 10,
      "adhoc_filters": [where("level = 'group'")], "show_legend": False, "y_axis_format": ".3f", "show_value": True, **axes("Feature group", "AUC drop when shuffled (bigger = more important)")}),
    ("Model metrics and confusion matrix", "analytics.model_metrics",
     table_params(["threshold_type", "threshold", "roc_auc", "pr_auc", "precision", "recall", "f1", "tn", "fp", "fn", "tp"],
                  "threshold", True, 5)),
    ("Top features (permutation importance)", "analytics.feature_importance",
     table_params(["feature", "feature_group", "auc_drop_mean", "auc_drop_std"], "auc_drop_mean", False, 15,
                  [where("level = 'feature'")])),
    ("Network position vs delay rate (Spearman)", "analytics.network_delay_correlation",
     table_params(["metric", "spearman_with_delayed_share", "n_airports"], "spearman_with_delayed_share", False, 10)),
]

LAYOUT: list[list[tuple[str, int, int]]] = [   # rows of (chart name, width out of 12, height)
    [("KPI - Flights", 3, 18), ("KPI - Delay rate", 3, 18), ("KPI - Cancellation rate", 3, 18), ("KPI - Model ROC-AUC", 3, 18)],
    [("Delay rate and adverse weather share over time", 8, 50), ("Delay minutes by BTS cause", 4, 50)],
    [("Airport map - delay band", 6, 62), ("Riskiest routes - arcs", 6, 62)],
    [("Heatmap - wind x precipitation", 4, 50), ("Heatmap - temperature x visibility", 4, 50), ("Heatmap - month x departure hour", 4, 50)],
    [("Riskiest airports", 7, 50), ("Riskiest routes", 5, 50)],
    [("Delay rate by airline and month", 6, 50), ("Weather and network correlations with delay", 6, 50)],
    [("Model ablation - ROC-AUC by feature set", 4, 50), ("Permutation importance by feature group", 4, 50), ("Model metrics and confusion matrix", 4, 50)],
    [("Top features (permutation importance)", 6, 45), ("Network position vs delay rate (Spearman)", 6, 45)],
]


# ----------------------------------------------------------------------------- REST client
class Superset:
    def __init__(self) -> None:
        self.s = requests.Session()

    def wait_ready(self, timeout: int = int(os.environ.get("SUPERSET_WAIT_SECONDS", "600"))) -> None:
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.s.get(f"{BASE}/health", timeout=5).status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(5)
        raise TimeoutError(f"Superset not reachable at {BASE}")

    def login(self) -> None:
        r = self.s.post(f"{BASE}/api/v1/security/login", json={
            "username": USER, "password": PASSWORD, "provider": "db", "refresh": True}, timeout=30)
        r.raise_for_status()
        self.s.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        c = self.s.get(f"{BASE}/api/v1/security/csrf_token/", timeout=30)
        c.raise_for_status()
        self.s.headers.update({"X-CSRFToken": c.json()["result"], "Referer": BASE})

    def _check(self, r: requests.Response) -> dict:
        if not r.ok:
            raise RuntimeError(f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text[:500]}")
        return r.json()

    def find(self, resource: str, col: str, value: str) -> int | None:
        q = f"(filters:!((col:{col},opr:eq,value:'{value}')))"
        res = self._check(self.s.get(f"{BASE}/api/v1/{resource}/", params={"q": q}, timeout=30))
        return res["result"][0]["id"] if res.get("count") else None

    def ensure_database(self) -> int:
        existing = self.find("database", "database_name", DB_NAME)
        if existing:
            return existing
        body = {"database_name": DB_NAME, "engine": "postgresql", "sqlalchemy_uri": warehouse_uri(),
                "expose_in_sqllab": True, "allow_ctas": False, "allow_dml": False}
        return self._check(self.s.post(f"{BASE}/api/v1/database/", json=body, timeout=60))["id"]

    def ensure_dataset(self, db_id: int, schema: str, table: str) -> int:
        q = f"(filters:!((col:table_name,opr:eq,value:'{table}'),(col:schema,opr:eq,value:'{schema}')))"
        res = self._check(self.s.get(f"{BASE}/api/v1/dataset/", params={"q": q}, timeout=30))
        if res.get("count"):
            ds_id = res["result"][0]["id"]
            self.s.put(f"{BASE}/api/v1/dataset/{ds_id}/refresh", timeout=60)      # pick up new columns
            return ds_id
        return self._check(self.s.post(f"{BASE}/api/v1/dataset/", json={
            "database": db_id, "schema": schema, "table_name": table}, timeout=60))["id"]

    def apply_labels(self, ds_id: int) -> None:
        """Give dataset columns human-readable verbose names (used by all charts/tables)."""
        ds = self._check(self.s.get(f"{BASE}/api/v1/dataset/{ds_id}", timeout=30))["result"]
        keep = ("id", "column_name", "verbose_name", "description", "expression", "filterable", "groupby",
                "is_active", "is_dttm", "python_date_format", "type", "advanced_data_type")
        cols = []
        for c in ds["columns"]:
            col = {k: c[k] for k in keep if k in c}
            if c["column_name"] in LABELS:
                col["verbose_name"] = LABELS[c["column_name"]]
            cols.append(col)
        self._check(self.s.put(f"{BASE}/api/v1/dataset/{ds_id}", json={"columns": cols}, timeout=60))

    def upsert_chart(self, name: str, ds_id: int, params: dict, dashboard_id: int) -> int:
        params = {**params, "datasource": f"{ds_id}__table"}
        body = {"slice_name": name, "viz_type": params["viz_type"], "datasource_id": ds_id,
                "datasource_type": "table", "params": json.dumps(params), "dashboards": [dashboard_id]}
        existing = self.find("chart", "slice_name", name)
        if existing:
            self._check(self.s.put(f"{BASE}/api/v1/chart/{existing}", json=body, timeout=60))
            return existing
        return self._check(self.s.post(f"{BASE}/api/v1/chart/", json=body, timeout=60))["id"]

    def ensure_dashboard(self) -> int:
        existing = self.find("dashboard", "slug", DASHBOARD_SLUG)
        if existing:
            return existing
        return self._check(self.s.post(f"{BASE}/api/v1/dashboard/", json={
            "dashboard_title": DASHBOARD_TITLE, "slug": DASHBOARD_SLUG, "published": True}, timeout=30))["id"]

    def set_layout(self, dash_id: int, chart_ids: dict[str, int]) -> None:
        pos: dict = {
            "DASHBOARD_VERSION_KEY": "v2",
            "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
            "GRID_ID": {"type": "GRID", "id": "GRID_ID", "children": [], "parents": ["ROOT_ID"]},
            "HEADER_ID": {"id": "HEADER_ID", "type": "HEADER", "meta": {"text": DASHBOARD_TITLE}},
        }
        for r_i, row in enumerate(LAYOUT, start=1):
            row_id = f"ROW-{r_i}"
            pos["GRID_ID"]["children"].append(row_id)
            pos[row_id] = {"type": "ROW", "id": row_id, "children": [],
                           "parents": ["ROOT_ID", "GRID_ID"], "meta": {"background": "BACKGROUND_TRANSPARENT"}}
            for c_i, (name, width, height) in enumerate(row, start=1):
                cid = f"CHART-{r_i}-{c_i}"
                pos[row_id]["children"].append(cid)
                pos[cid] = {"type": "CHART", "id": cid, "children": [],
                            "parents": ["ROOT_ID", "GRID_ID", row_id],
                            "meta": {"width": width, "height": height, "chartId": chart_ids[name], "sliceName": name}}
        body = {"position_json": json.dumps(pos), "json_metadata": json.dumps({"refresh_frequency": 0})}
        self._check(self.s.put(f"{BASE}/api/v1/dashboard/{dash_id}", json=body, timeout=60))


def main() -> int:
    layout_names = {n for row in LAYOUT for n, _, _ in row}
    assert layout_names == {c[0] for c in CHARTS}, "LAYOUT and CHARTS out of sync"
    if "--dry-run" in sys.argv:
        print(json.dumps([{"name": n, "dataset": d, "params": p} for n, d, p in CHARTS], indent=2)[:3000])
        print(f"OK: {len(CHARTS)} charts in {len(LAYOUT)} rows")
        return 0

    api = Superset()
    api.wait_ready()
    api.login()
    db_id = api.ensure_database()
    datasets = {d: None for _, d, _ in CHARTS}
    for key in datasets:
        schema, table = key.split(".")
        datasets[key] = api.ensure_dataset(db_id, schema, table)
        try:
            api.apply_labels(datasets[key])
        except Exception as exc:
            print(f"labels not applied for {key}: {exc}", file=sys.stderr)
    dash_id = api.ensure_dashboard()

    chart_ids, failures = {}, []
    for name, ds, params in CHARTS:
        try:
            chart_ids[name] = api.upsert_chart(name, datasets[ds], params, dash_id)
            print(f"chart ok: {name}")
        except Exception as exc:                       # keep going: one bad chart must not block the rest
            failures.append((name, str(exc)))
            print(f"chart FAILED: {name}: {exc}", file=sys.stderr)
    if failures:
        # layout only for charts that exist
        ok = set(chart_ids)
        for row in LAYOUT:
            row[:] = [c for c in row if c[0] in ok]
    api.set_layout(dash_id, chart_ids)
    print(f"Dashboard ready: {BASE}/superset/dashboard/{DASHBOARD_SLUG}/  ({len(chart_ids)}/{len(CHARTS)} charts)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
