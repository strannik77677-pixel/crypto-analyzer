"""Purged walk-forward по кварталам: модель квартала Q обучается только на сделках,
закрытых до (начало Q − эмбарго). Порог — медиана вероятностей на обучающем окне."""
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler

EMBARGO = pd.Timedelta(days=7)


def make_model(kind: str):
    if kind == "gbm":
        return HistGradientBoostingClassifier(max_depth=3, random_state=0)
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), LogisticRegression(max_iter=2000))


def train_window(trades: pd.DataFrame, fold_start: pd.Timestamp) -> pd.Series:
    """Маска обучающих сделок: закрыты раньше начала фолда минус эмбарго (purging + embargo)."""
    return pd.to_datetime(trades["exit_time"]) < fold_start - EMBARGO


def run(trades: pd.DataFrame, X: pd.DataFrame, kind: str, folds: list[pd.Timestamp], min_train: int = 150) -> pd.DataFrame:
    y = (trades["R"] > 0).astype(int)
    entry = pd.to_datetime(trades["entry_time"])
    out = []
    for a, b in zip(folds[:-1], folds[1:]):
        tr = train_window(trades, a)
        te = (entry >= a) & (entry < b)
        if tr.sum() < min_train or te.sum() == 0:
            continue
        m = make_model(kind).fit(X[tr], y[tr])
        p_tr = m.predict_proba(X[tr])[:, 1]
        thr = float(np.median(p_tr))
        p = m.predict_proba(X[te])[:, 1]
        auc = roc_auc_score(y[te], p) if y[te].nunique() == 2 else np.nan
        part = trades[te].copy()
        part["p"], part["thr"], part["take"], part["fold"], part["auc"] = p, thr, p >= thr, a, auc
        out.append(part)
    return pd.concat(out) if out else pd.DataFrame()
