"""Проверки на утечку будущего в ML-части."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("sklearn")
from src.ml.features import hourly_features, features_at_entry, FEATURES
from src.ml.walk_forward import train_window, EMBARGO


def _h1(n=24 * 120, seed=3):
    rng = np.random.default_rng(seed)
    t = pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC")
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.003, "low": np.minimum(o, c) * 0.997,
                         "close": c, "volume": rng.uniform(1, 10, n)}, index=t)


def test_features_do_not_use_future():
    h = _h1()
    cut = h.index[2000]
    full = hourly_features(h)
    part = hourly_features(h[h.index <= cut])
    pd.testing.assert_frame_equal(full.loc[:cut], part, check_dtype=False)


def test_features_taken_from_hour_before_entry():
    h = _h1()
    f = hourly_features(h)
    t = pd.DataFrame({"symbol": ["X"], "entry_time": [h.index[2500]]})
    x = features_at_entry(t, {"X": f})
    assert np.allclose(x.iloc[0].to_numpy(), f.iloc[2499][FEATURES].to_numpy(), equal_nan=True)


def test_purged_train_window_excludes_overlapping_trades():
    start = pd.Timestamp("2024-04-01", tz="UTC")
    tr = pd.DataFrame({"exit_time": [start - EMBARGO - pd.Timedelta(hours=1), start - pd.Timedelta(days=1), start + pd.Timedelta(days=1)]})
    assert train_window(tr, start).tolist() == [True, False, False]
