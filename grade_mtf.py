import argparse
import json
import os
import time
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from mtf_journal import load_signals_log, merge_external_signals, save_signals_log

IST = ZoneInfo("Asia/Kolkata")
TERMINAL_STATUSES = {"WIN_T1", "WIN_T2", "STOPPED_OUT", "UNTRIGGERED", "AMBIGUOUS"}
ALLOWED_STRATEGIES = {"ST5_HOLD_TO_VWAP"}


def _parse_ts_ist(rec: dict[str, Any]) -> datetime | None:
    ts_val = rec.get("ts")
    if ts_val:
        try:
            dt = datetime.fromisoformat(str(ts_val))
            if dt.tzinfo is None:
                return dt.replace(tzinfo=IST)
            return dt.astimezone(IST)
        except Exception:
            pass
    candle_ts = rec.get("candle_ts")
    if candle_ts is not None:
        try:
            return datetime.fromtimestamp(int(candle_ts), tz=IST)
        except Exception:
            return None
    return None


def _proxy_url(target_url: str) -> str:
    proxy = (os.environ.get("CUSTOM_PROXY_URL") or "").strip()
    if not proxy:
        return target_url
    if "{url}" in proxy:
        return proxy.replace("{url}", requests.utils.quote(target_url, safe=""))
    if proxy.endswith(("?", "&", "=")):
        return f"{proxy}{requests.utils.quote(target_url, safe='')}"
    return f"{proxy.rstrip('/')}/?url={requests.utils.quote(target_url, safe='')}"


def fetch_5m_candles(ticker: str, days: int = 5) -> pd.DataFrame:
    if not ticker:
        return pd.DataFrame()
    period2 = int(time.time())
    period1 = period2 - max(1, days) * 86400
    yahoo_url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(ticker)}"
        f"?interval=5m&period1={period1}&period2={period2}&includePrePost=false"
    )
    url = _proxy_url(yahoo_url)
    headers = {"User-Agent": "Mozilla/5.0"}

    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
    except Exception:
        return pd.DataFrame()

    result = (payload.get("chart") or {}).get("result") or []
    if not result:
        return pd.DataFrame()

    entry = result[0]
    timestamps = entry.get("timestamp") or []
    quote = ((entry.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    volumes = quote.get("volume") or []

    n = min(len(timestamps), len(opens), len(highs), len(lows), len(closes))
    if n == 0:
        return pd.DataFrame()

    rows = []
    for i in range(n):
        if opens[i] is None or highs[i] is None or lows[i] is None or closes[i] is None:
            continue
        dt = datetime.fromtimestamp(int(timestamps[i]), tz=IST)
        rows.append(
            {
                "dt": dt,
                "open": float(opens[i]),
                "high": float(highs[i]),
                "low": float(lows[i]),
                "close": float(closes[i]),
                "volume": float(volumes[i]) if i < len(volumes) and volumes[i] is not None else 0.0,
            }
        )
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows).set_index("dt").sort_index()
    return df


def _resolve_ticker(rec: dict[str, Any]) -> str:
    ticker = str(rec.get("ticker") or "").strip()
    if ticker:
        return ticker
    symbol = str(rec.get("symbol") or "").strip()
    if not symbol:
        return ""
    if symbol.startswith("^") or symbol.endswith((".NS", "-USD")):
        return symbol
    if rec.get("isCrypto"):
        return f"{symbol}-USD"
    if rec.get("isIndex"):
        return symbol
    return f"{symbol}.NS"


def grade_record(rec: dict[str, Any], candles_cache: dict[str, pd.DataFrame]) -> dict[str, Any]:
    r = dict(rec)
    r["strategy_id"] = "ST5_HOLD_TO_VWAP"
    status = str(r.get("status") or "PENDING").upper()
    if status in TERMINAL_STATUSES:
        return r

    sig_dt = _parse_ts_ist(r)
    if sig_dt is None:
        return r

    ticker = _resolve_ticker(r)
    if not ticker:
        return r

    if ticker not in candles_cache:
        candles_cache[ticker] = fetch_5m_candles(ticker, days=5)
    df = candles_cache[ticker]
    if df.empty:
        return r

    same_day = df[df.index.date == sig_dt.date()]
    after_bars = same_day[same_day.index > sig_dt]
    if after_bars.empty:
        return r

    side = str(r.get("side") or "").upper()
    entry = float(r.get("entry") or 0.0)
    sl = float(r.get("sl") or 0.0)
    t1 = float(r.get("t1") or 0.0)
    t2 = float(r.get("t2") or t1)

    if entry <= 0 or sl <= 0:
        return r

    risk = abs(entry - sl)
    if risk <= 0:
        return r

    triggered = False
    hit_t1 = False
    for _, bar in after_bars.iterrows():
        hi = float(bar["high"])
        lo = float(bar["low"])

        if side == "BULL":
            if not triggered:
                if hi >= entry:
                    triggered = True
                else:
                    continue
            hit_sl = lo <= sl
            hit_t2_now = t2 > 0 and hi >= t2
            hit_t1_now = t1 > 0 and hi >= t1
            if hit_sl and (hit_t1_now or hit_t2_now):
                r["status"] = "AMBIGUOUS"
                r["realized_r"] = 0.0
                return r
            if hit_sl:
                r["status"] = "STOPPED_OUT"
                r["realized_r"] = -1.0
                return r
            if hit_t2_now:
                r["status"] = "WIN_T2"
                r["realized_r"] = round(abs(t2 - entry) / risk, 4)
                return r
            if hit_t1_now:
                hit_t1 = True
        elif side == "BEAR":
            if not triggered:
                if lo <= entry:
                    triggered = True
                else:
                    continue
            hit_sl = hi >= sl
            hit_t2_now = t2 > 0 and lo <= t2
            hit_t1_now = t1 > 0 and lo <= t1
            if hit_sl and (hit_t1_now or hit_t2_now):
                r["status"] = "AMBIGUOUS"
                r["realized_r"] = 0.0
                return r
            if hit_sl:
                r["status"] = "STOPPED_OUT"
                r["realized_r"] = -1.0
                return r
            if hit_t2_now:
                r["status"] = "WIN_T2"
                r["realized_r"] = round(abs(entry - t2) / risk, 4)
                return r
            if hit_t1_now:
                hit_t1 = True

    if hit_t1:
        r["status"] = "WIN_T1"
        r["realized_r"] = round(abs(t1 - entry) / risk, 4)
        return r

    now_ist = datetime.now(IST)
    session_close = sig_dt.replace(hour=15, minute=30, second=0, microsecond=0)
    if not triggered and now_ist > session_close + timedelta(minutes=15):
        r["status"] = "UNTRIGGERED"
        r["realized_r"] = 0.0

    return r


def build_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    by_strategy: dict[str, dict[str, Any]] = {}

    wins = 0
    losses = 0
    pending = 0
    untriggered_or_ambiguous = 0
    total_r = 0.0

    for rec in records:
        sid = "ST5_HOLD_TO_VWAP"
        bucket = by_strategy.setdefault(
            sid,
            {
                "total": 0,
                "graded": 0,
                "wins": 0,
                "losses": 0,
                "pending": 0,
                "untriggered_or_ambiguous": 0,
                "net_r": 0.0,
                "win_rate": 0.0,
            },
        )
        bucket["total"] += 1

        status = str(rec.get("status") or "PENDING").upper()
        r_val = float(rec.get("realized_r") or 0.0)

        if status in ("WIN_T1", "WIN_T2"):
            wins += 1
            bucket["wins"] += 1
            bucket["graded"] += 1
            bucket["net_r"] += r_val
            total_r += r_val
        elif status == "STOPPED_OUT":
            losses += 1
            bucket["losses"] += 1
            bucket["graded"] += 1
            bucket["net_r"] += r_val
            total_r += r_val
        elif status in ("UNTRIGGERED", "AMBIGUOUS"):
            untriggered_or_ambiguous += 1
            bucket["untriggered_or_ambiguous"] += 1
            bucket["net_r"] += r_val
            total_r += r_val
        else:
            pending += 1
            bucket["pending"] += 1

    graded_count = wins + losses
    for sid, stats in by_strategy.items():
        g = int(stats["graded"])
        p = int(stats["pending"])
        u = int(stats["untriggered_or_ambiguous"])
        stats["total"] = g + p + u
        stats["net_r"] = round(float(stats["net_r"]), 4)
        stats["win_rate"] = round((stats["wins"] / g) * 100.0, 2) if g > 0 else 0.0

    return {
        "updated_at_ist": datetime.now(IST).isoformat(),
        "total_records": len(records),
        "graded_count": graded_count,
        "wins": wins,
        "losses": losses,
        "pending": pending,
        "untriggered_or_ambiguous": untriggered_or_ambiguous,
        "win_rate": round((wins / graded_count) * 100.0, 2) if graded_count > 0 else 0.0,
        "net_r": round(float(total_r), 4),
        "by_strategy": by_strategy,
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Grade ST5_HOLD_TO_VWAP signals and build backtest summary.")
    parser.add_argument("--log", default="signals_log.json", help="Path to signals_log.json")
    parser.add_argument("--out", default="backtest_summary.json", help="Path to backtest_summary.json")
    parser.add_argument("--merge", nargs="*", default=[], help="Optional external signal JSON exports to merge")
    args = parser.parse_args()

    records = [
        r for r in load_signals_log(args.log)
        if str(r.get("strategy_id") or "").upper() in ALLOWED_STRATEGIES
    ]
    if args.merge:
        merged = merge_external_signals(records, args.merge)
        records = [
            r for r in merged
            if str(r.get("strategy_id") or "").upper() in ALLOWED_STRATEGIES
        ]

    candles_cache: dict[str, pd.DataFrame] = {}
    graded_records = [grade_record(rec, candles_cache) for rec in records]

    save_signals_log(graded_records, args.log)
    summary = build_summary(graded_records)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
