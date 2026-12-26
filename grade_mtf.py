#!/usr/bin/env python3
"""
grade_mtf.py — Unified MTF Signal Merger, Bar Fetcher & Backtest Evaluator
---------------------------------------------------------------------------
1. Merges append-only MTF signals from:
   - Python scanner (`signals_log.json` or `--append-json`)
   - Mobile HTML exported JSON (`html_mtf_signals_*.json` via `--merge`)
   Deduplicates strictly by `id` (`symbol_tf_candleTs_side`) so the first
   frozen plan (entry, sl, t1, t2) is never overwritten retroactively.

2. Grades any `PENDING` or `OPEN_EOD` signals against subsequent closed bars
   fetched via your Cloudflare Worker (`CUSTOM_PROXY_URL`) or direct Yahoo/Binance.

3. Writes:
   - Updated `signals_log.json` (persistent ledger)
   - `backtest_summary.json` (consumed by `fo_supertrend_mobile_v28.html` Backtest tab)

Note: Simulated candle-level evaluation only (no slippage, brokerage, or
intra-bar tick order).
"""

import argparse
import datetime as dt
import json
import os
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))


def load_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str, payload: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def normalize_proxy(proxy_url: str) -> str:
    u = (proxy_url or "").strip()
    if not u:
        return ""
    if "workers.dev" in u and "?url=" not in u:
        u = u.rstrip("/") + "/?url="
    return u


def http_get_json(target_url: str, proxy_url: str = "", timeout: int = 12) -> Optional[Dict[str, Any]]:
    url = (normalize_proxy(proxy_url) + urllib.parse.quote(target_url, safe="")) if proxy_url else target_url
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Cache-Control": "no-store",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def fetch_5m_bars(signal: Dict[str, Any], proxy_url: str = "") -> List[Dict[str, float]]:
    """Returns closed 5m bars sorted by start timestamp `ts` (seconds)."""
    is_crypto = bool(signal.get("isCrypto"))
    symbol = signal.get("symbol", "")
    ticker = signal.get("ticker") or (symbol if is_crypto else f"{symbol}.NS")
    cb = int(dt.datetime.now(dt.timezone.utc).timestamp())

    if is_crypto:
        pair = "BTCUSDT" if "BTC" in symbol.upper() else "ETHUSDT"
        for host in ("data-api.binance.vision", "api.binance.com"):
            url = f"https://{host}/api/v3/klines?symbol={pair}&interval=5m&limit=300&_cb={cb}"
            rows = http_get_json(url, proxy_url=proxy_url)
            if isinstance(rows, list) and len(rows) > 5:
                now_sec = int(dt.datetime.now(dt.timezone.utc).timestamp())
                out = []
                for r in rows:
                    ts = int(r[0]) // 1000
                    if now_sec < ts + 300:
                        continue  # skip forming candle
                    out.append({
                        "ts": ts,
                        "open": float(r[1]),
                        "high": float(r[2]),
                        "low": float(r[3]),
                        "close": float(r[4]),
                    })
                return out
        return []

    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=1mo&interval=5m&_cb={cb}"
    data = http_get_json(url, proxy_url=proxy_url)
    if not data or "chart" not in data or not data["chart"].get("result"):
        return []

    res = data["chart"]["result"][0]
    ts_list = res.get("timestamp") or []
    quote = (res.get("indicators", {}).get("quote") or [{}])[0]
    opens, highs, lows, closes = quote.get("open") or [], quote.get("high") or [], quote.get("low") or [], quote.get("close") or []
    now_sec = int(dt.datetime.now(dt.timezone.utc).timestamp())

    bars: List[Dict[str, float]] = []
    for i, ts in enumerate(ts_list):
        if i >= len(closes) or closes[i] is None or high_is_none(highs, i) or low_is_none(lows, i):
            continue
        ist_sec = ts + 19800
        day_start_utc = (ist_sec // 86400) * 86400 - 19800
        sec_in_day = ist_sec - (ist_sec // 86400) * 86400
        if sec_in_day < 33300 or sec_in_day >= 55800:
            continue
        session_close_utc = day_start_utc + 55800
        candle_end_utc = min(ts + 300, session_close_utc)
        if now_sec < candle_end_utc:
            continue  # closed bars only
        bars.append({
            "ts": int(ts),
            "open": float(opens[i]) if opens[i] is not None else float(closes[i]),
            "high": float(highs[i]),
            "low": float(lows[i]),
            "close": float(closes[i]),
        })
    return bars


def high_is_none(arr: List[Any], idx: int) -> bool:
    return idx >= len(arr) or arr[idx] is None


def low_is_none(arr: List[Any], idx: int) -> bool:
    return idx >= len(arr) or arr[idx] is None


def grade_single_signal(sig: Dict[str, Any], bars: List[Dict[str, float]]) -> Dict[str, Any]:
    """
    Evaluates a frozen MTF plan against subsequent closed 5m bars:
      - WIN_T2      (+2.5R)
      - WIN_T1      (+1.5R)
      - STOPPED_OUT (-1.0R)
      - AMBIGUOUS_SKIP (0.0R, entry & SL in same bar)
      - UNTRIGGERED (0.0R, entry never crossed before session cutoff)
      - OPEN_EOD    (0.0R, triggered, neither SL nor T1 reached by session cutoff)
    """
    candle_ts = int(sig["candle_ts"])
    session_end_ts = int(sig.get("session_end_ts") or (candle_ts + 86400))
    is_bull = sig["side"] == "BULL"
    entry = float(sig["entry"])
    sl = float(sig["sl"])
    t1 = float(sig["t1"])
    t2 = float(sig["t2"])

    subsequent = [b for b in bars if b["ts"] > candle_ts and b["ts"] < session_end_ts]
    if not subsequent:
        return sig

    triggered = False
    trigger_ts = None
    hit_t1 = False

    for b in subsequent:
        ts_str = dt.datetime.fromtimestamp(b["ts"], tz=IST).strftime("%d-%b %H:%M IST")
        if not triggered:
            hit_entry = (b["high"] > entry) if is_bull else (b["low"] < entry)
            hit_sl = (b["low"] <= sl) if is_bull else (b["high"] >= sl)
            if hit_entry and hit_sl:
                sig["status"] = "AMBIGUOUS_SKIP"
                sig["realized_r"] = 0.0
                sig["exit_time_ist"] = ts_str
                sig["exit_reason"] = f"Entry & SL touched in same bar ({ts_str})"
                return sig
            if hit_sl:
                sig["status"] = "UNTRIGGERED"
                sig["realized_r"] = 0.0
                sig["exit_time_ist"] = ts_str
                sig["exit_reason"] = f"SL level breached before entry ({ts_str})"
                return sig
            if hit_entry:
                triggered = True
                trigger_ts = b["ts"]
                # Check if same trigger candle also reached T1/T2
                hit_t2_now = (b["high"] >= t2) if is_bull else (b["low"] <= t2)
                hit_t1_now = (b["high"] >= t1) if is_bull else (b["low"] <= t1)
                if hit_t2_now:
                    sig["status"] = "WIN_T2"
                    sig["realized_r"] = 2.5
                    sig["exit_time_ist"] = ts_str
                    sig["exit_reason"] = f"Triggered & hit T2 (2.5R) at {ts_str}"
                    return sig
                if hit_t1_now:
                    hit_t1 = True
        else:
            hit_sl = (b["low"] <= sl) if is_bull else (b["high"] >= sl)
            hit_t2 = (b["high"] >= t2) if is_bull else (b["low"] <= t2)
            hit_t1_bar = (b["high"] >= t1) if is_bull else (b["low"] <= t1)

            if hit_sl:
                if hit_t1:
                    sig["status"] = "WIN_T1"
                    sig["realized_r"] = 1.5
                    sig["exit_time_ist"] = ts_str
                    sig["exit_reason"] = f"Hit T1 (+1.5R) earlier; trailed stop hit at {ts_str}"
                else:
                    sig["status"] = "STOPPED_OUT"
                    sig["realized_r"] = -1.0
                    sig["exit_time_ist"] = ts_str
                    sig["exit_reason"] = f"Stop Loss hit at {ts_str}"
                return sig
            if hit_t2:
                sig["status"] = "WIN_T2"
                sig["realized_r"] = 2.5
                sig["exit_time_ist"] = ts_str
                sig["exit_reason"] = f"Target 2 (+2.5R) reached at {ts_str}"
                return sig
            if hit_t1_bar:
                hit_t1 = True

    now_sec = int(dt.datetime.now(dt.timezone.utc).timestamp())
    if now_sec >= session_end_ts:
        if hit_t1:
            sig["status"] = "WIN_T1"
            sig["realized_r"] = 1.5
            sig["exit_time_ist"] = dt.datetime.fromtimestamp(session_end_ts, tz=IST).strftime("%d-%b %H:%M IST")
            sig["exit_reason"] = "Target 1 (+1.5R) hit before session close"
        elif triggered:
            sig["status"] = "OPEN_EOD"
            sig["realized_r"] = 0.0
            sig["exit_time_ist"] = dt.datetime.fromtimestamp(session_end_ts, tz=IST).strftime("%d-%b %H:%M IST")
            sig["exit_reason"] = f"Triggered at {dt.datetime.fromtimestamp(trigger_ts, tz=IST).strftime('%H:%M')}; closed flat at EOD"
        else:
            sig["status"] = "UNTRIGGERED"
            sig["realized_r"] = 0.0
            sig["exit_time_ist"] = dt.datetime.fromtimestamp(session_end_ts, tz=IST).strftime("%d-%b %H:%M IST")
            sig["exit_reason"] = "Entry level never crossed before session close"
    return sig


def build_summary(signals: List[Dict[str, Any]]) -> Dict[str, Any]:
    win_t2 = sum(1 for s in signals if s.get("status") == "WIN_T2")
    win_t1 = sum(1 for s in signals if s.get("status") == "WIN_T1")
    losses = sum(1 for s in signals if s.get("status") == "STOPPED_OUT")
    untrig = sum(1 for s in signals if s.get("status") == "UNTRIGGERED")
    ambig = sum(1 for s in signals if s.get("status") == "AMBIGUOUS_SKIP")
    open_eod = sum(1 for s in signals if s.get("status") == "OPEN_EOD")
    pending = sum(1 for s in signals if s.get("status", "PENDING") == "PENDING")

    wins = win_t1 + win_t2
    graded = wins + losses
    win_rate = round((wins / graded) * 100, 1) if graded > 0 else 0.0
    net_r = round(sum(float(s.get("realized_r") or 0.0) for s in signals if s.get("status") in ("WIN_T1", "WIN_T2", "STOPPED_OUT")), 2)

    p1_trades = [s for s in signals if s.get("vwap_aligned") is True and s.get("status") in ("WIN_T1", "WIN_T2", "STOPPED_OUT")]
    p2_trades = [s for s in signals if s.get("vwap_aligned") is not True and s.get("status") in ("WIN_T1", "WIN_T2", "STOPPED_OUT")]
    p1_wr = round((sum(1 for s in p1_trades if s["status"] in ("WIN_T1", "WIN_T2")) / len(p1_trades)) * 100, 1) if p1_trades else 0.0
    p2_wr = round((sum(1 for s in p2_trades if s["status"] in ("WIN_T1", "WIN_T2")) / len(p2_trades)) * 100, 1) if p2_trades else 0.0

    ordered = sorted(signals, key=lambda x: int(x.get("candle_ts") or 0), reverse=True)
    return {
        "updated_at_ist": dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"),
        "disclaimer": "Simulated candle-level backtest (no slippage, brokerage, or intra-bar tick sequence).",
        "stats": {
            "total_logged": len(signals),
            "graded": graded,
            "wins": wins,
            "win_t2": win_t2,
            "win_t1": win_t1,
            "losses": losses,
            "untriggered": untrig,
            "ambiguous": ambig,
            "open_eod": open_eod,
            "pending": pending,
            "win_rate_pct": win_rate,
            "net_r": net_r,
            "p1_win_rate_pct": p1_wr,
            "p2_win_rate_pct": p2_wr,
        },
        "trades": ordered[:300],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge & grade MTF Supertrend signals.")
    parser.add_argument("--log", default="signals_log.json", help="Path to append-only signals_log.json")
    parser.add_argument("--out", default="backtest_summary.json", help="Path to output backtest_summary.json")
    parser.add_argument("--merge", nargs="*", default=[], help="Optional HTML exported MTF JSON files to merge")
    parser.add_argument("--proxy", default=os.environ.get("CUSTOM_PROXY_URL", ""), help="Cloudflare Worker proxy URL")
    args = parser.parse_args()

    raw_log = load_json(args.log, {"signals": []})
    signals: List[Dict[str, Any]] = raw_log.get("signals", []) if isinstance(raw_log, dict) else raw_log
    by_id = {s["id"]: s for s in signals if "id" in s}

    # Merge any HTML-exported MTF JSON files (first-write wins on frozen trade plan)
    merged_new = 0
    for m_path in args.merge:
        if not os.path.exists(m_path):
            continue
        m_data = load_json(m_path, {})
        m_list = m_data.get("signals", []) if isinstance(m_data, dict) else m_data
        for item in m_list:
            sid = item.get("id")
            if sid and sid not in by_id:
                item.setdefault("status", "PENDING")
                by_id[sid] = item
                merged_new += 1

    all_signals = list(by_id.values())
    bars_cache: Dict[str, List[Dict[str, float]]] = {}
    newly_graded = 0

    for sig in all_signals:
        if sig.get("status", "PENDING") != "PENDING":
            continue
        if "Skip:" in str(sig.get("plan_note", "")):
            sig["status"] = "AMBIGUOUS_SKIP"
            sig["realized_r"] = 0.0
            sig["exit_reason"] = sig.get("plan_note", "Skipped wide stop")
            newly_graded += 1
            continue

        sym_key = sig.get("ticker") or sig.get("symbol", "")
        if sym_key not in bars_cache:
            bars_cache[sym_key] = fetch_5m_bars(sig, proxy_url=args.proxy)
        bars = bars_cache[sym_key]
        if not bars:
            continue

        prev_status = sig.get("status", "PENDING")
        grade_single_signal(sig, bars)
        if sig.get("status") != prev_status:
            newly_graded += 1

    save_json(args.log, {"updated_at_ist": dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M IST"), "signals": all_signals})
    summary = build_summary(all_signals)
    save_json(args.out, summary)
    print(f"Done. Merged: {merged_new} | Newly graded: {newly_graded} | Total logged: {len(all_signals)}")


if __name__ == "__main__":
    main()
