"""Train scikit-learn Linear Regression on historical closes and persist the model."""
from __future__ import annotations

import os
from datetime import datetime, timezone

import joblib
import numpy as np
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

MODEL_DIR = os.path.join(os.path.dirname(__file__), "models")
MIN_ROWS = 40


def _features_from_closes(closes: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Target is next-day close. Features: time, lag1, lag5, MA5, MA10."""
    rows = []
    targets = []
    for i in range(10, len(closes) - 1):
        window = closes[: i + 1]
        ma5 = float(np.mean(window[-5:]))
        ma10 = float(np.mean(window[-10:]))
        rows.append([i, float(closes[i]), float(closes[i - 4]), ma5, ma10])
        targets.append(float(closes[i + 1]))
    return np.array(rows, dtype=float), np.array(targets, dtype=float)


def _moving_average(closes: list[float], period: int) -> list:
    out = []
    for i in range(len(closes)):
        if i < period - 1:
            out.append(None)
        else:
            out.append(round(float(np.mean(closes[i - period + 1 : i + 1])), 4))
    return out


def train_linear_regression(symbol: str, dates: list[str], closes: list[float], ma_period: int = 20):
    prices = np.array(closes, dtype=float)
    if len(prices) < MIN_ROWS:
        raise ValueError(f"Need at least {MIN_ROWS} trading days to train, got {len(prices)}")

    X, y = _features_from_closes(prices)
    if len(y) < 20:
        raise ValueError("Not enough feature rows after lagged windows")

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, shuffle=False
    )

    model = LinearRegression()
    model.fit(X_train, y_train)

    train_pred = model.predict(X_train)
    test_pred = model.predict(X_test)

    os.makedirs(MODEL_DIR, exist_ok=True)
    model_path = os.path.join(MODEL_DIR, f"{symbol.upper().split()[0]}.joblib")
    joblib.dump(
        {
            "model": model,
            "symbol": symbol.upper(),
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "n_train": int(len(X_train)),
            "n_test": int(len(X_test)),
        },
        model_path,
    )

    last_i = len(prices) - 1
    last_window = prices
    next_features = np.array(
        [
            [
                last_i,
                float(prices[-1]),
                float(prices[-5]) if len(prices) >= 5 else float(prices[-1]),
                float(np.mean(last_window[-5:])),
                float(np.mean(last_window[-10:])),
            ]
        ]
    )
    next_price = float(model.predict(next_features)[0])
    last_price = float(prices[-1])
    chart_lr = [None] * len(prices)
    for idx, feat in enumerate(X):
        chart_idx = idx + 11
        if chart_idx < len(chart_lr):
            chart_lr[chart_idx] = round(float(model.predict(feat.reshape(1, -1))[0]), 4)

    slope_proxy = float(model.coef_[0]) if len(model.coef_) else 0.0
    trend = "Upward" if next_price >= last_price else "Downward"

    return {
        "symbol": symbol.upper(),
        "algorithm": "sklearn.linear_model.LinearRegression",
        "trained": True,
        "model_file": os.path.basename(model_path),
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "samples_total": int(len(prices)),
        "samples_train": int(len(X_train)),
        "samples_test": int(len(X_test)),
        "features": ["day_index", "close_lag1", "close_lag5", "ma5", "ma10"],
        "target": "next_day_close",
        "train_r2": round(float(r2_score(y_train, train_pred)), 4),
        "test_r2": round(float(r2_score(y_test, test_pred)), 4),
        "test_mae": round(float(mean_absolute_error(y_test, test_pred)), 4),
        "test_rmse": round(float(mean_squared_error(y_test, test_pred) ** 0.5), 4),
        "coefficients": [round(float(c), 6) for c in model.coef_],
        "intercept": round(float(model.intercept_), 6),
        "last_price": round(last_price, 4),
        "predicted_next_close": round(next_price, 4),
        "trend": trend,
        "slope_day_index": round(slope_proxy, 6),
        "dates": dates,
        "prices": [round(float(p), 4) for p in prices],
        "moving_average": _moving_average(list(map(float, prices)), ma_period),
        "regression_line": chart_lr,
        "ma_period": ma_period,
    }
