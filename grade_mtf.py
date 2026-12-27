
import argparse
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests

from mtf_journal import load_signals_log, merge_external_signals, save_signals_log

IST = ZoneInfo("Asia/Kolkata")


def _parse_ts_ist(ts_str: str) -> datetime | None:
    if not ts_str:
        return None
    try:
        dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except Exception:
        return None


def fetch_5m_candles(symbol: str, proxy_url: str = "") -> pd.DataFrame:
    yf_url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1mo&interval=5m"
    url = f"{proxy_url.rstrip('/')}/?url={requests.utils.quote(yf_url, safe='')}" if proxy_url else yf_url
    headers = {"User-Agent": "Mozilla/5.0"}

    resp = requests.get(url, headers=headers, timeout=20)
    resp.raise_for_status()
    payload = resp.json()

    result = (payload.get("chart", {}).get("result") or [None])[0]
    if not result:
        return pd.DataFrame()

    timestamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    if not timestamps or not quote:
        return pd.DataFrame()

    df = pd.DataFrame({
        "Open": quote.get("open"),
        "High": quote.get("high"),
        "Low": quote.get("low"),
        "Close": quote.get("close"),
        "Volume": quote.get("volume"),
    }, index=pd.to_datetime(timestamps, unit="s", utc=True).tz_convert(IST))
    return df.dropna(subset=["High", "Low", "Close"])


def grade_record(rec: dict[str, Any], df_5m: pd.DataFrame) -> dict[str, Any]:
    out = dict(rec)
    out.setdefault("strategy_id", "MTF_PRECISION")

    if out.get("status") in ("WIN_T1", "WIN_T2", "STOPPED_OUT", "UNTRIGGERED", "AMBIGUOUS"):
        return out

    sig_dt = _parse_ts_ist(str(out.get("ts", "")))
    if sig_dt is None or df_5m.empty:
        out["status"] = "PENDING"
        return out

    same_day = df_5m[df_5m.index.date == sig_dt.date()]
    after_bars = same_day[same_day.index > sig_dt]
    if after_bars.empty:
        out["status"] = "UNTRIGGERED"
        out["realized_r"] = 0.0
        return out

    side = str(out.get("side", "BULL")).upper()
    entry = float(out["entry"])
    sl = float(out["sl"])
    t1 = float(out["t1"])
    t2 = float(out.get("t2", t1))
    risk = abs(entry - sl) or 1e-6

    triggered = False
    for _, row in after_bars.iterrows():
        hi = float(row["High"])
        lo = float(row["Low"])

        if not triggered:
            if side == "BULL" and hi >= entry:
                triggered = True
            elif side == "BEAR" and lo <= entry:
                triggered = True
            else:
                continue

        if side == "BULL":
            hit_sl = lo <= sl
            hit_t2 = hi >= t2 and t2 > entry
            hit_t1 = hi >= t1 and t1 > entry
        else:
            hit_sl = hi >= sl
            hit_t2 = lo <= t2 and t2 < entry
            hit_t1 = lo <= t1 and t1 < entry

        if hit_sl and (hit_t1 or hit_t2):
            out["status"] = "AMBIGUOUS"
            out["realized_r"] = 0.0
            return out
        if hit_sl:
            out["status"] = "STOPPED_OUT"
            out["realized_r"] = -1.0
            return out
        if hit_t2:
            out["status"] = "WIN_T2"
            out["realized_r"] = round(abs(t2 - entry) / risk, 2)
            return out
        if hit_t1:
            out["status"] = "WIN_T1"
            out["realized_r"] = round(abs(t1 - entry) / risk, 2)
            return out

    out["status"] = "UNTRIGGERED" if not triggered else "PENDING"
    if out["status"] == "UNTRIGGERED":
        out["realized_r"] = 0.0
    return out


def build_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    graded = [r for r in records if r.get("status") in ("WIN_T1", "WIN_T2", "STOPPED_OUT")]
    wins = sum(1 for r in graded if str(r.get("status", "")).startswith("WIN"))
    losses = sum(1 for r in graded if r.get("status") == "STOPPED_OUT")
    pending = sum(1 for r in records if r.get("status") == "PENDING")
    untrig_amb = sum(1 for r in records if r.get("status") in ("UNTRIGGERED", "AMBIGUOUS"))
    net_r = round(sum(float(r.get("realized_r", 0.0)) for r in graded), 2)

    by_strategy: dict[str, dict[str, Any]] = {}
    for rec in records:
        sid = str(rec.get("strategy_id", "MTF_PRECISION"))
        bucket = by_strategy.setdefault(sid, {"total": 0, "wins": 0, "losses": 0, "pending": 0, "net_r": 0.0})
        status = rec.get("status", "PENDING")
        if status in ("WIN_T1", "WIN_T2", "STOPPED_OUT"):
            bucket["total"] += 1
            bucket["net_r"] = round(bucket["net_r"] + float(rec.get("realized_r", 0.0)), 2)
            if str(status).startswith("WIN"):
                bucket["wins"] += 1
            else:
                bucket["losses"] += 1
        elif status == "PENDING":
            bucket["pending"] += 1

    for sid, b in by_strategy.items():
        b["win_rate"] = round((b["wins"] / b["total"]) * 100.0, 1) if b["total"] else 0.0

    return {
        "updated_at_ist": datetime.now(IST).isoformat(),
        "total_records": len(records),
        "graded_count": len(graded),
        "wins": wins,
        "losses": losses,
        "pending": pending,
        "untriggered_or_ambiguous": untrig_amb,
        "win_rate": round((wins / len(graded)) * 100.0, 1) if graded else 0.0,
        "net_r": net_r,
        "by_strategy": by_strategy,
        "records": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--log", default="signals_log.json")
    parser.add_argument("--out", default="backtest_summary.json")
    parser.add_argument("--merge", nargs="*", default=[])
    args = parser.parse_args()

    proxy_url = os.getenv("CUSTOM_PROXY_URL", "")

    records = load_signals_log(args.log)
    if args.merge:
        records = merge_external_signals(records, args.merge)

    cache: dict[str, pd.DataFrame] = {}
    graded_records = []
    for rec in records:
        sym = str(rec.get("symbol", ""))
        if sym not in cache:
            try:
                cache[sym] = fetch_5m_candles(sym, proxy_url=proxy_url)
            except Exception:
                cache[sym] = pd.DataFrame()
        graded_records.append(grade_record(rec, cache[sym]))

    save_signals_log(graded_records, args.log)
    summary = build_summary(graded_records)
    Path(args.out).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
