import numpy as np
import pandas as pd


def calc_supertrend(df: pd.DataFrame, period: int = 10, mult: float = 3.0) -> pd.DataFrame:
    """Computes Wilder ATR Supertrend(period, mult) returning st_val and st_dir (1=bull, -1=bear)."""
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    close = df["Close"].astype(float)

    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    atr = tr.ewm(alpha=1.0 / period, adjust=False).mean()

    hl2 = (high + low) / 2.0
    basic_ub = hl2 + mult * atr
    basic_lb = hl2 - mult * atr

    n = len(df)
    final_ub = np.zeros(n)
    final_lb = np.zeros(n)
    st_val = np.zeros(n)
    st_dir = np.ones(n, dtype=int)

    for i in range(n):
        if i == 0:
            final_ub[i] = basic_ub.iloc[i]
            final_lb[i] = basic_lb.iloc[i]
            st_dir[i] = 1
            st_val[i] = final_lb[i]
            continue

        final_ub[i] = (
            basic_ub.iloc[i]
            if (basic_ub.iloc[i] < final_ub[i - 1] or close.iloc[i - 1] > final_ub[i - 1])
            else final_ub[i - 1]
        )
        final_lb[i] = (
            basic_lb.iloc[i]
            if (basic_lb.iloc[i] > final_lb[i - 1] or close.iloc[i - 1] < final_lb[i - 1])
            else final_lb[i - 1]
        )

        if st_dir[i - 1] == 1:
            if close.iloc[i] < final_lb[i]:
                st_dir[i] = -1
                st_val[i] = final_ub[i]
            else:
                st_dir[i] = 1
                st_val[i] = final_lb[i]
        else:
            if close.iloc[i] > final_ub[i]:
                st_dir[i] = 1
                st_val[i] = final_lb[i]
            else:
                st_dir[i] = -1
                st_val[i] = final_ub[i]

    return pd.DataFrame({"st_val": st_val, "st_dir": st_dir}, index=df.index)


def calc_session_vwap(df: pd.DataFrame) -> pd.Series:
    """Computes intraday session VWAP reset per trading date."""
    tp = (df["High"] + df["Low"] + df["Close"]) / 3.0
    vol = df["Volume"].fillna(0).astype(float)
    pv = tp * vol
    day_key = df.index.date
    cum_pv = pv.groupby(day_key).cumsum()
    cum_vol = vol.groupby(day_key).cumsum().replace(0, np.nan)
    return (cum_pv / cum_vol).fillna(tp)


def prepare_ladder_frame(df_5m: pd.DataFrame, period: int = 10, mult: float = 3.0) -> pd.DataFrame:
    """Attaches st5_val, st15_val, st30_val, and session vwap onto a closed-bar 5m DataFrame."""
    out = df_5m.copy()
    st5 = calc_supertrend(out, period=period, mult=mult)
    out["st5_val"] = st5["st_val"]
    out["st5_dir"] = st5["st_dir"]

    for rule, col in [("15min", "st15_val"), ("30min", "st30_val")]:
        df_tf = (
            out.resample(rule, label="left", closed="left", origin="start_day", offset="15min")
            .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
            .dropna()
        )
        if len(df_tf) >= period + 2:
            st_tf = calc_supertrend(df_tf, period=period, mult=mult)
            out[col] = st_tf["st_val"].reindex(out.index, method="ffill")
        else:
            out[col] = np.nan

    out["vwap"] = calc_session_vwap(out)
    return out


def detect_st5_decision_tree(
    df_5m: pd.DataFrame,
    touch_tol_pct: float = 0.0010,
    min_rr: float = 1.2,
    sl_buffer_pct: float = 0.0005,
    period: int = 10,
    mult: float = 3.0,
) -> list[dict]:
    """
    Evaluates the 5m Supertrend decision tree on the latest closed 5m bar:
      - ST5_HOLD_TO_VWAP: 5m ST touched & sustained -> targets session VWAP
      - ST5_FAIL_TO_ST15: 5m ST touched & rejected/failed -> targets 15m ST
    """
    if df_5m is None or len(df_5m) < period + 5:
        return []

    df = prepare_ladder_frame(df_5m, period=period, mult=mult)
    prev = df.iloc[-2]
    curr = df.iloc[-1]

    if pd.isna(curr["st5_val"]) or pd.isna(curr["st15_val"]) or pd.isna(curr["vwap"]):
        return []

    st5 = float(curr["st5_val"])
    prev_st5 = float(prev["st5_val"])
    st15 = float(curr["st15_val"])
    vwap = float(curr["vwap"])

    c_close = float(curr["Close"])
    c_high = float(curr["High"])
    c_low = float(curr["Low"])

    touched_prev = (
        abs(float(prev["Low"]) - prev_st5) / prev_st5 <= touch_tol_pct
        or abs(float(prev["High"]) - prev_st5) / prev_st5 <= touch_tol_pct
    )
    touched_curr = (
        abs(c_low - st5) / st5 <= touch_tol_pct
        or abs(c_high - st5) / st5 <= touch_tol_pct
    )
    if not (touched_prev or touched_curr):
        return []

    signals = []

    if c_close > st5 and vwap > c_close:
        entry = c_high
        sl = min(c_low, float(prev["Low"]), st5) * (1.0 - sl_buffer_pct)
        risk = entry - sl
        if risk > 0 and (vwap - entry) / risk >= min_rr:
            signals.append({
                "strategy_id": "ST5_HOLD_TO_VWAP",
                "side": "BULL",
                "entry": round(entry, 4),
                "sl": round(sl, 4),
                "t1": round(vwap, 4),
                "t2": round(entry + 2.0 * risk, 4),
                "vwap_aligned": True,
            })
    elif c_close < st5 and vwap < c_close:
        entry = c_low
        sl = max(c_high, float(prev["High"]), st5) * (1.0 + sl_buffer_pct)
        risk = sl - entry
        if risk > 0 and (entry - vwap) / risk >= min_rr:
            signals.append({
                "strategy_id": "ST5_HOLD_TO_VWAP",
                "side": "BEAR",
                "entry": round(entry, 4),
                "sl": round(sl, 4),
                "t1": round(vwap, 4),
                "t2": round(entry - 2.0 * risk, 4),
                "vwap_aligned": True,
            })

    if c_close < st5 and st15 < c_close:
        entry = c_low
        sl = max(c_high, float(prev["High"]), st5) * (1.0 + sl_buffer_pct)
        risk = sl - entry
        if risk > 0 and (entry - st15) / risk >= min_rr:
            signals.append({
                "strategy_id": "ST5_FAIL_TO_ST15",
                "side": "BEAR",
                "entry": round(entry, 4),
                "sl": round(sl, 4),
                "t1": round(st15, 4),
                "t2": round(entry - 2.0 * risk, 4),
                "vwap_aligned": bool(c_close < vwap),
            })
    elif c_close > st5 and st15 > c_close:
        entry = c_high
        sl = min(c_low, float(prev["Low"]), st5) * (1.0 - sl_buffer_pct)
        risk = entry - sl
        if risk > 0 and (st15 - entry) / risk >= min_rr:
            signals.append({
                "strategy_id": "ST5_FAIL_TO_ST15",
                "side": "BULL",
                "entry": round(entry, 4),
                "sl": round(sl, 4),
                "t1": round(st15, 4),
                "t2": round(entry + 2.0 * risk, 4),
                "vwap_aligned": bool(c_close > vwap),
            })

    return signals
