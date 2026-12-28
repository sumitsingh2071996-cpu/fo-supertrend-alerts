import os
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import requests

from mtf_journal import append_mtf_signal

IST = ZoneInfo("Asia/Kolkata")


def _to_ist_iso(ts_val: Any) -> str:
    if isinstance(ts_val, (int, float)):
        return datetime.fromtimestamp(int(ts_val), tz=IST).isoformat()
    if ts_val:
        try:
            dt = datetime.fromisoformat(str(ts_val))
            if dt.tzinfo is None:
                return dt.replace(tzinfo=IST).isoformat()
            return dt.astimezone(IST).isoformat()
        except Exception:
            pass
    return datetime.now(IST).isoformat()


def send_telegram_text(text: str) -> bool:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat_id:
        return False
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"},
        timeout=15,
    )
    resp.raise_for_status()
    return True


def format_mtf_alert(alert: dict[str, Any]) -> str:
    symbol = str(alert.get("symbol") or alert.get("ticker") or "")
    side = str(alert.get("side") or "").upper()
    strategy_id = str(alert.get("strategy_id") or "MTF_PRECISION")
    entry = alert.get("entry")
    sl = alert.get("sl")
    t1 = alert.get("t1")
    t2 = alert.get("t2", t1)
    vwap = "YES" if alert.get("vwap_aligned") else "NO"
    return (
        f"<b>{symbol}</b> ({side}) · <code>{strategy_id}</code>\n"
        f"Entry: {entry} | SL: {sl}\n"
        f"T1: {t1} | T2: {t2} | VWAP: {vwap}"
    )


def dispatch_mtf_alert(
    alert: dict[str, Any],
    signals_log_path: str = "signals_log.json",
) -> bool:
    """Send Telegram MTF alert and append/deduplicate into signals_log.json."""
    symbol = str(alert.get("symbol") or alert.get("ticker") or "").strip()
    ticker = str(alert.get("ticker") or symbol).strip()
    ts_iso = _to_ist_iso(alert.get("ts") or alert.get("candle_ts"))
    side = str(alert.get("side") or "").strip().upper()
    strategy_id = str(alert.get("strategy_id") or "MTF_PRECISION").strip()

    send_telegram_text(format_mtf_alert(alert))

    payload = {
        "symbol": symbol,
        "ticker": ticker,
        "ts": ts_iso,
        "side": side,
        "entry": float(alert.get("entry") or 0.0),
        "sl": float(alert.get("sl") or 0.0),
        "t1": float(alert.get("t1") or 0.0),
        "t2": float(alert.get("t2") if alert.get("t2") is not None else (alert.get("t1") or 0.0)),
        "vwap_aligned": bool(alert.get("vwap_aligned", False)),
        "strategy_id": strategy_id,
        "source": "TELEGRAM_PY",
        "status": "PENDING",
    }
    return append_mtf_signal(payload, path=signals_log_path)
