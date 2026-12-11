"""Network analysis with NetworkX (writes analytics.airport_network_metrics).

Two graphs:
  * OpenFlights route network (directed, all airports in the dataset): structural importance
    (degree, PageRank, sampled betweenness)
  * Observed flight network from the BTS data (directed, weighted by flight count)
The delay-spread score marks airports that are both central in the observed network AND chronically late:
the places where a delay is most likely to be passed on to many other airports.
"""
from __future__ import annotations

import logging

import networkx as nx
import numpy as np
import pandas as pd

from ..db import read_sql, write_table

log = logging.getLogger(__name__)


def _pct_rank(s: pd.Series) -> pd.Series:
    return s.rank(pct=True, method="average")


def run(betweenness_samples: int = 300, seed: int = 42) -> pd.DataFrame:
    airports = read_sql("SELECT airport_key FROM mart.dim_airport")
    keys = set(airports["airport_key"])

    # ---- 1) OpenFlights route network
    pairs = read_sql("SELECT DISTINCT source_airport AS a, dest_airport AS b FROM staging.stg_routes")
    g_of = nx.DiGraph()
    g_of.add_edges_from(pairs[["a", "b"]].itertuples(index=False, name=None))
    k = min(betweenness_samples, g_of.number_of_nodes())
    bt_of = nx.betweenness_centrality(g_of, k=k, seed=seed, normalized=True)
    pr_of = nx.pagerank(g_of, alpha=0.85)
    log.info("OpenFlights graph: %d nodes, %d edges", g_of.number_of_nodes(), g_of.number_of_edges())

    # ---- 2) observed network, weights = flights; shortest paths prefer busy routes (distance = 1/flights)
    routes = read_sql(
        "SELECT origin_airport_key AS a, dest_airport_key AS b, flights_count AS w FROM mart.dim_route"
    )
    g_obs = nx.DiGraph()
    for a, b, w in routes.itertuples(index=False, name=None):
        g_obs.add_edge(a, b, weight=float(w), distance=1.0 / float(w))
    bt_obs = nx.betweenness_centrality(g_obs, weight="distance", normalized=True)
    pr_obs = nx.pagerank(g_obs, weight="weight")
    wdeg = dict(g_obs.degree(weight="weight"))
    core = nx.core_number(nx.Graph(g_obs))
    log.info("observed graph: %d nodes, %d edges", g_obs.number_of_nodes(), g_obs.number_of_edges())

    kpi = read_sql("SELECT airport_key, delayed_share, avg_dep_delay_min, flights FROM mart.mart_airport_kpi")
    df = pd.DataFrame({"airport_key": sorted(keys)})
    df["of_in_degree"] = df.airport_key.map(lambda x: g_of.in_degree(x) if x in g_of else 0)
    df["of_out_degree"] = df.airport_key.map(lambda x: g_of.out_degree(x) if x in g_of else 0)
    df["of_betweenness"] = df.airport_key.map(bt_of).fillna(0.0)
    df["of_pagerank"] = df.airport_key.map(pr_of).fillna(0.0)
    df["obs_betweenness"] = df.airport_key.map(bt_obs).fillna(0.0)
    df["obs_pagerank"] = df.airport_key.map(pr_obs).fillna(0.0)
    df["obs_weighted_degree"] = df.airport_key.map(wdeg).fillna(0.0)
    df["k_core"] = df.airport_key.map(core).fillna(0).astype(int)

    df = df.merge(kpi, on="airport_key", how="left")
    # spread score: central in the observed network AND late. Rank-based so it is scale free.
    centrality = 0.6 * _pct_rank(df["obs_betweenness"]) + 0.4 * _pct_rank(df["obs_weighted_degree"])
    lateness = _pct_rank(df["delayed_share"].fillna(df["delayed_share"].median()))
    df["delay_spread_score"] = (centrality * lateness).round(4)
    df.loc[df["delayed_share"].isna(), "delay_spread_score"] = np.nan   # not enough traffic to judge
    df["spread_rank"] = df["delay_spread_score"].rank(ascending=False, method="min")

    out = df.drop(columns=["delayed_share", "avg_dep_delay_min", "flights"])
    write_table(out, "airport_network_metrics")

    # centrality vs delay: do hubs delay more? (reported, also stored as a one-row table)
    m = df.dropna(subset=["delayed_share"])
    corr = pd.DataFrame([{
        "metric": c,
        "spearman_with_delayed_share": float(m[c].rank().corr(m["delayed_share"].rank())),
        "n_airports": int(len(m)),
    } for c in ["of_in_degree", "of_out_degree", "of_betweenness", "obs_betweenness", "obs_weighted_degree", "k_core"]])
    write_table(corr, "network_delay_correlation")
    log.info("centrality vs delay share:\n%s", corr.to_string())
    return out
