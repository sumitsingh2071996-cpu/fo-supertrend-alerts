import os
import pandas as pd

from mtf_journal import append_signal
from st_ladder import detect_st5_decision_tree


def record_ladder_signals(
    symbol: str,
    df_5m: pd.DataFrame,
    last_closed_ts_iso: str,
    log_path: str = "signals_log.json",
) -> list[dict]:
    """Runs ST5_HOLD_TO_VWAP and ST5_FAIL_TO_ST15 on closed 5m bars and appends new entries."""
    touch_tol = float(os.getenv("TOUCH_TOL_PCT", "0.10")) / 100.0
    min_rr = float(os.getenv("LADDER_MIN_RR", "1.2"))
    period = int(os.getenv("ST_PERIOD", "10"))
    mult = float(os.getenv("ST_MULT", "3"))

    hits = detect_st5_decision_tree(
        df_5m,
        touch_tol_pct=touch_tol,
        min_rr=min_rr,
        period=period,
        mult=mult,
    )
    logged: list[dict] = []
    for hit in hits:
        inserted = append_signal(
            symbol=symbol,
            ts=last_closed_ts_iso,
            side=hit["side"],
            entry=hit["entry"],
            sl=hit["sl"],
            t1=hit["t1"],
            t2=hit["t2"],
            vwap_aligned=hit["vwap_aligned"],
            strategy_id=hit["strategy_id"],
            path=log_path,
        )
        if inserted:
            logged.append(hit)
    return logged
