"""Delay classifier (gradient boosting) + ablation + permutation importance.

Target: departure delay > 15 min (mart.mart_ml_flight_features.is_delayed_15).
Split: chronological 65 % train / 15 % validation (threshold tuning) / 20 % test, so the model is
always evaluated on *later* days than it was trained on.

Feature groups answer the assignment question "weather vs network position":
  calendar_airline  month, weekday, hour, airline                      (operational baseline)
  weather           temperature, wind, gusts, precipitation, snow, ... (Open-Meteo at origin, scheduled hour)
  network           degree, betweenness, PageRank, route popularity    (OpenFlights + observed graph)
"""
from __future__ import annotations

import logging

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import HistGradientBoostingClassifier  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    average_precision_score, confusion_matrix, precision_recall_curve, roc_auc_score, roc_curve,
)

from ..config import get_settings  # noqa: E402
from ..db import read_sql, write_table  # noqa: E402

log = logging.getLogger(__name__)

WEATHER = ["temperature_c", "humidity_pct", "precipitation_mm", "snowfall_cm", "cloud_cover_pct",
           "pressure_hpa", "wind_speed_kmh", "wind_gust_kmh", "visibility_m", "weather_severity"]
NETWORK = ["origin_degree", "origin_out_degree", "dest_degree", "route_flights_count",
           "route_popularity_pct", "distance_miles", "origin_of_betweenness", "origin_of_pagerank",
           "origin_obs_betweenness", "dest_obs_betweenness"]
CALENDAR = ["month", "day_of_week", "dep_hour", "is_weekend", "airline_code"]
GROUPS = {"weather": WEATHER, "network": NETWORK, "calendar_airline": CALENDAR}
CATEGORICAL = {"airline_code"}

ABLATION_SETS = {
    "calendar_airline (baseline)": ["calendar_airline"],
    "weather only": ["weather"],
    "network only": ["network"],
    "weather + network": ["weather", "network"],
    "baseline + weather": ["calendar_airline", "weather"],
    "baseline + network": ["calendar_airline", "network"],
    "all features": ["calendar_airline", "weather", "network"],
}


def _features(groups: list[str], active: dict[str, list[str]]) -> list[str]:
    return [f for g in groups for f in active[g]]


def _active_groups(df: pd.DataFrame) -> dict[str, list[str]]:
    """Drop columns that are entirely NULL (e.g. visibility with the archive endpoint):
    gradient boosting cannot bin an all-missing feature."""
    return {g: [c for c in cols if df[c].notna().any()] for g, cols in GROUPS.items()}


def _make_model(features: list[str]) -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        max_iter=300, learning_rate=0.08, max_leaf_nodes=31, min_samples_leaf=40,
        l2_regularization=1.0, early_stopping=True, validation_fraction=0.1, n_iter_no_change=15,
        categorical_features=[f in CATEGORICAL for f in features], random_state=42,
    )


def load_dataset() -> tuple[pd.DataFrame, list[str]]:
    s = get_settings()
    df = read_sql(f"SELECT * FROM mart.mart_ml_flight_features WHERE flight_id % {int(s.ml_sample_mod)} = 0")
    net = read_sql("SELECT airport_key, of_betweenness, of_pagerank, obs_betweenness FROM analytics.airport_network_metrics")
    o = net.rename(columns={"airport_key": "origin_airport", "of_betweenness": "origin_of_betweenness",
                            "of_pagerank": "origin_of_pagerank", "obs_betweenness": "origin_obs_betweenness"})
    d = net[["airport_key", "obs_betweenness"]].rename(
        columns={"airport_key": "dest_airport", "obs_betweenness": "dest_obs_betweenness"})
    df = df.merge(o, on="origin_airport", how="left").merge(d, on="dest_airport", how="left")
    categories = sorted(df["airline"].dropna().unique())
    df["airline_code"] = pd.Categorical(df["airline"], categories=categories).codes.astype(float)
    df["flight_date"] = pd.to_datetime(df["flight_date"])
    return df, categories


def chrono_split(df: pd.DataFrame):
    dates = np.sort(df["flight_date"].unique())
    c1, c2 = dates[int(len(dates) * 0.65)], dates[int(len(dates) * 0.80)]
    return df[df.flight_date < c1], df[(df.flight_date >= c1) & (df.flight_date < c2)], df[df.flight_date >= c2]


def _best_f1_threshold(y, p) -> float:
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec * rec / np.clip(prec + rec, 1e-9, None)
    return float(thr[np.nanargmax(f1[:-1])]) if len(thr) else 0.5


def _cm_row(name: str, kind: str, thr: float, y, p, auc: float, ap: float, n_tr: int, n_te: int) -> dict:
    pred = (p >= thr).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    return {
        "model_name": name, "threshold_type": kind, "threshold": thr, "roc_auc": auc, "pr_auc": ap,
        "accuracy": (tp + tn) / len(y), "precision": prec, "recall": rec,
        "f1": 2 * prec * rec / max(prec + rec, 1e-9),
        "tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp),
        "n_train": n_tr, "n_test": n_te, "positive_rate_test": float(np.mean(y)),
        "trained_at": pd.Timestamp.now("UTC").tz_localize(None),
    }


def _group_permutation(model, X: pd.DataFrame, y, features, active, base_auc, repeats=3, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for g, cols in active.items():
        cols = [c for c in cols if c in features]
        drops = []
        for _ in range(repeats):
            Xp = X.copy()
            perm = rng.permutation(len(Xp))
            Xp[cols] = Xp[cols].to_numpy()[perm]               # shuffle the whole group together
            drops.append(base_auc - roc_auc_score(y, model.predict_proba(Xp)[:, 1]))
        rows.append({"feature": g, "feature_group": g, "level": "group",
                     "auc_drop_mean": float(np.mean(drops)), "auc_drop_std": float(np.std(drops))})
    return rows


def _feature_permutation(model, X: pd.DataFrame, y, features, active, base_auc, repeats=2, seed=1):
    rng = np.random.default_rng(seed)
    group_of = {f: g for g, cols in active.items() for f in cols}
    rows = []
    for f in features:
        drops = []
        for _ in range(repeats):
            Xp = X.copy()
            Xp[f] = Xp[f].to_numpy()[rng.permutation(len(Xp))]
            drops.append(base_auc - roc_auc_score(y, model.predict_proba(Xp)[:, 1]))
        rows.append({"feature": f, "feature_group": group_of[f], "level": "feature",
                     "auc_drop_mean": float(np.mean(drops)), "auc_drop_std": float(np.std(drops))})
    return rows


def run() -> dict:
    s = get_settings()
    s.artifact_dir.mkdir(parents=True, exist_ok=True)
    df, categories = load_dataset()
    train, valid, test = chrono_split(df)
    active = _active_groups(train)
    log.info("rows: train=%d valid=%d test=%d, delayed rate=%.3f", len(train), len(valid), len(test), df.is_delayed_15.mean())
    y_tr, y_va, y_te = train.is_delayed_15.to_numpy(), valid.is_delayed_15.to_numpy(), test.is_delayed_15.to_numpy()

    # ---------------- ablation: how much does each feature group explain?
    ablation, base_auc = [], None
    for name, groups in ABLATION_SETS.items():
        feats = _features(groups, active)
        m = _make_model(feats).fit(train[feats], y_tr)
        p = m.predict_proba(test[feats])[:, 1]
        auc, ap = roc_auc_score(y_te, p), average_precision_score(y_te, p)
        if base_auc is None:
            base_auc = auc
        ablation.append({"feature_set": name, "n_features": len(feats), "roc_auc": auc, "pr_auc": ap,
                         "auc_gain_vs_baseline": auc - base_auc})
        log.info("ablation %-28s AUC=%.4f AP=%.4f", name, auc, ap)
    abl = pd.DataFrame(ablation)
    full_auc = float(abl.loc[abl.feature_set == "all features", "roc_auc"].iloc[0])
    # marginal contribution of a group = AUC(all) - AUC(all without the group)
    marg = {
        "weather": full_auc - float(abl.loc[abl.feature_set == "baseline + network", "roc_auc"].iloc[0]),
        "network": full_auc - float(abl.loc[abl.feature_set == "baseline + weather", "roc_auc"].iloc[0]),
        "calendar_airline": full_auc - float(abl.loc[abl.feature_set == "weather + network", "roc_auc"].iloc[0]),
    }
    abl["marginal_auc_contribution"] = abl.feature_set.map(
        {"weather only": marg["weather"], "network only": marg["network"],
         "calendar_airline (baseline)": marg["calendar_airline"]})
    write_table(abl, "model_ablation")

    # ---------------- final model: all features
    feats = _features(["calendar_airline", "weather", "network"], active)
    model = _make_model(feats).fit(train[feats], y_tr)
    p_va, p_te = model.predict_proba(valid[feats])[:, 1], model.predict_proba(test[feats])[:, 1]
    thr = _best_f1_threshold(y_va, p_va)
    auc, ap = roc_auc_score(y_te, p_te), average_precision_score(y_te, p_te)
    metrics = pd.DataFrame([
        _cm_row("hist_gradient_boosting", "default 0.5", 0.5, y_te, p_te, auc, ap, len(train), len(test)),
        _cm_row("hist_gradient_boosting", "F1-optimal (tuned on validation)", thr, y_te, p_te, auc, ap, len(train), len(test)),
    ])
    write_table(metrics, "model_metrics")
    log.info("final model: ROC-AUC=%.4f PR-AUC=%.4f threshold=%.3f", auc, ap, thr)

    fpr, tpr, _ = roc_curve(y_te, p_te)
    idx = np.unique(np.linspace(0, len(fpr) - 1, 200).astype(int))
    write_table(pd.DataFrame({"fpr": fpr[idx], "tpr": tpr[idx]}), "roc_curve")

    # ---------------- importance (on at most 60k test rows)
    sub = test.sample(min(60000, len(test)), random_state=7)
    ys = sub.is_delayed_15.to_numpy()
    Xs = sub[feats].reset_index(drop=True)
    sub_auc = roc_auc_score(ys, model.predict_proba(Xs)[:, 1])
    imp = pd.DataFrame(_group_permutation(model, Xs, ys, feats, active, sub_auc) + _feature_permutation(model, Xs, ys, feats, active, sub_auc))
    write_table(imp, "feature_importance")

    # ---------------- risk scores per route / airport (descriptive, whole sample)
    df["pred"] = model.predict_proba(df[feats])[:, 1]
    routes = (df.groupby(["route_key", "origin_airport", "dest_airport"], as_index=False)
                .agg(n_sample=("pred", "size"), mean_pred_prob=("pred", "mean"), observed_delay_rate=("is_delayed_15", "mean")))
    routes = routes[routes.n_sample >= 5]
    routes["risk_rank"] = routes["mean_pred_prob"].rank(ascending=False, method="min").astype(int)
    write_table(routes, "route_risk_scores")
    airports = (df.groupby("origin_airport", as_index=False)
                  .agg(n_sample=("pred", "size"), mean_pred_prob=("pred", "mean"), observed_delay_rate=("is_delayed_15", "mean"))
                  .rename(columns={"origin_airport": "airport_key"}))
    write_table(airports, "airport_model_scores")

    # ---------------- artifacts
    joblib.dump({"model": model, "features": feats, "airline_categories": categories, "threshold": thr},
                s.artifact_dir / "delay_model.joblib")
    _plots(s.artifact_dir, fpr, tpr, auc, metrics, imp)
    return {"roc_auc": auc, "pr_auc": ap, "threshold": thr, "ablation": abl.to_dict("records"), "marginal": marg}


def _plots(out_dir, fpr, tpr, auc, metrics: pd.DataFrame, imp: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(5, 5))
    ax.plot(fpr, tpr, label=f"AUC = {auc:.3f}")
    ax.plot([0, 1], [0, 1], "--", color="grey")
    ax.set(xlabel="False positive rate", ylabel="True positive rate", title="ROC - delay > 15 min (test period)")
    ax.legend(loc="lower right")
    fig.tight_layout(); fig.savefig(out_dir / "roc_curve.png", dpi=130); plt.close(fig)

    row = metrics.iloc[1]
    cm = np.array([[row.tn, row.fp], [row.fn, row.tp]])
    fig, ax = plt.subplots(figsize=(4.5, 4))
    ax.imshow(cm, cmap="Blues")
    for (i, j), v in np.ndenumerate(cm):
        ax.text(j, i, f"{v:,}", ha="center", va="center", color="white" if v > cm.max() / 2 else "black")
    ax.set(xticks=[0, 1], yticks=[0, 1], xticklabels=["on time", "delayed"], yticklabels=["on time", "delayed"],
           xlabel="Predicted", ylabel="Actual", title=f"Confusion matrix (thr={row.threshold:.2f})")
    fig.tight_layout(); fig.savefig(out_dir / "confusion_matrix.png", dpi=130); plt.close(fig)

    top = imp[imp.level == "feature"].sort_values("auc_drop_mean").tail(15)
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.barh(top["feature"], top["auc_drop_mean"], xerr=top["auc_drop_std"])
    ax.set(xlabel="AUC drop when permuted", title="Permutation importance (top 15)")
    fig.tight_layout(); fig.savefig(out_dir / "feature_importance.png", dpi=130); plt.close(fig)
