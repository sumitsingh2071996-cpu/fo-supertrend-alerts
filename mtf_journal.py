#!/usr/bin/env python3
"""
mtf_journal.py — Drop-in append helper for st_scanner.py
Matches the exact schema & deduplication key (`symbol_tf_candleTs_side`)
used by `grade_mtf.py` and `fo_supertrend_mobile_v28.html`.
"""

import datetime as dt
import json
import os
from typing import Any, Dict, List, Optional

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def compute_session_end_ts(candle_ts: int, is_crypto: bool = False) -> int:
    if is_crypto:
        return int(candle_ts) + 86400
    ist_sec = int(candle_ts) + 19800
    day_start_utc = (ist_sec // 86400) * 86400 - 19800
    return day_start_utc + 55800  # 15:30 IST


def build_mtf_plan(
    high: float,
    low: float,
    close: float,
    st_val: float,
    is_bull: bool,
    is_index: bool = False,
) -> Dict[str, Any]:
    sign = 1.0 if is_bull else -1.0
    entry = float(high if is_bull else low)
    buf = close * (0.0003 if is_index else 0.0008)
    sl = (min(low, st_val) - buf) if is_bull else (max(high, st_val) + buf)
    risk = abs(entry - sl)
    risk_pct = (risk / entry) * 100.0 if entry > 0 else 0.0
    t1 = entry + sign * 1.5 * risk
    t2 = entry + sign * 2.5 * risk
    max_risk = 0.4 if is_index else 1.2
    note = ("Skip: stop too wide" if risk_pct > max_risk else "Waiting for break") + f" · risk {risk_pct:.2f}%"
    return {
        "entry": round(entry, 4),
        "sl": round(sl, 4),
        "t1": round(t1, 4),
        "t2": round(t2, 4),
        "risk_pct": round(risk_pct, 3),
        "note": note,
    }


def append_mtf_signal(
    symbol: str,
    candle_ts: int,
    side: str,
    close: float,
    st_val: float,
    high: float,
    low: float,
    tf: str = "5m",
    ticker: Optional[str] = None,
    is_index: bool = False,
    is_crypto: bool = False,
    vwap_aligned: Optional[bool] = None,
    turnover_cr: float = 0.0,
    rvol: float = 1.0,
    log_path: str = "signals_log.json",
) -> bool:
    """Appends one frozen MTF signal if `id` is not already present. Returns True if added."""
    side_norm = side.upper()
    sig_id = f"{symbol}_{tf}_{int(candle_ts)}_{side_norm}"

    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        signals: List[Dict[str, Any]] = data.get("signals", []) if isinstance(data, dict) else data
    else:
        signals = []

    if any(s.get("id") == sig_id for s in signals):
        return False

    plan = build_mtf_plan(
        high=high,
        low=low,
        close=close,
        st_val=st_val,
        is_bull=(side_norm == "BULL"),
        is_index=is_index,
    )
    record = {
        "id": sig_id,
        "source": "PYTHON_CRON",
        "symbol": symbol,
        "ticker": ticker or (symbol if is_crypto else f"{symbol}.NS"),
        "isIndex": bool(is_index),
        "isCrypto": bool(is_crypto),
        "tf": tf,
        "side": side_norm,
        "candle_ts": int(candle_ts),
        "signal_time_ist": dt.datetime.fromtimestamp(int(candle_ts), tz=IST).strftime("%H:%M"),
        "session_end_ts": compute_session_end_ts(int(candle_ts), is_crypto=is_crypto),
        "close": round(float(close), 4),
        "st_val": round(float(st_val), 4),
        "entry": plan["entry"],
        "sl": plan["sl"],
        "t1": plan["t1"],
        "t2": plan["t2"],
        "risk_pct": plan["risk_pct"],
        "plan_note": plan["note"],
        "vwap_aligned": vwap_aligned,
        "turnover_cr": round(float(turnover_cr), 2),
        "rvol": round(float(rvol), 2),
        "status": "PENDING",
    }

    signals.append(record)
    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "updated_at_ist": dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
                "signals": signals,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    return True