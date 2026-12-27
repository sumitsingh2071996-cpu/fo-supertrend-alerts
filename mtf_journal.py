import json
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def _normalize_record(rec: dict[str, Any]) -> dict[str, Any]:
    r = dict(rec)
    if not r.get("ts") and r.get("candle_ts"):
        try:
            r["ts"] = datetime.fromtimestamp(int(r["candle_ts"]), tz=IST).isoformat()
        except Exception:
            r["ts"] = ""
    symbol = str(r.get("symbol", "") or "").strip()
    ticker = str(r.get("ticker", "") or "").strip()
    if not symbol and ticker:
        symbol = ticker
    if symbol.endswith(".NS") and not r.get("isIndex") and not r.get("isCrypto"):
        r.setdefault("ticker", symbol)
    r["symbol"] = symbol
    r.setdefault("strategy_id", "MTF_PRECISION")
    r.setdefault("status", "PENDING")
    return r


def load_signals_log(path: str = "signals_log.json") -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("signals"), list):
            items = data["signals"]
        elif isinstance(data, list):
            items = data
        else:
            return []
        return [_normalize_record(rec) for rec in items if isinstance(rec, dict)]
    except Exception:
        return []


def save_signals_log(records: list[dict[str, Any]], path: str = "signals_log.json") -> None:
    p = Path(path)
    normalized = [_normalize_record(rec) for rec in records if isinstance(rec, dict)]
    p.write_text(json.dumps(normalized, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _signal_key(rec: dict[str, Any]) -> tuple[str, str, str, str]:
    return (
        str(rec.get("symbol", "")),
        str(rec.get("ts", "")),
        str(rec.get("side", "")),
        str(rec.get("strategy_id", "MTF_PRECISION")),
    )


def append_signal(
    symbol: str,
    ts: str,
    side: str,
    entry: float,
    sl: float,
    t1: float,
    t2: float,
    vwap_aligned: bool = False,
    strategy_id: str = "MTF_PRECISION",
    path: str = "signals_log.json",
    extra: dict[str, Any] | None = None,
) -> bool:
    records = load_signals_log(path)
    record: dict[str, Any] = {
        "symbol": symbol,
        "ts": ts,
        "side": side,
        "entry": float(entry),
        "sl": float(sl),
        "t1": float(t1),
        "t2": float(t2),
        "vwap_aligned": bool(vwap_aligned),
        "strategy_id": strategy_id or "MTF_PRECISION",
        "status": "PENDING",
    }
    if extra:
        record.update(extra)

    record = _normalize_record(record)
    existing_keys = {_signal_key(r) for r in records}
    key = _signal_key(record)
    if key in existing_keys:
        return False

    records.append(record)
    save_signals_log(records, path)
    return True


def append_mtf_signal(
    *args: Any,
    strategy_id: str = "MTF_PRECISION",
    **kwargs: Any,
) -> bool:
    """Backward-compatible entry point expected by st_scanner.py."""
    if len(args) == 1 and isinstance(args[0], dict):
        payload = dict(args[0])
        path = kwargs.get("path", payload.pop("path", "signals_log.json"))
        return append_signal(
            symbol=str(payload.get("symbol", "")),
            ts=str(payload.get("ts", "")),
            side=str(payload.get("side", "")),
            entry=float(payload.get("entry", 0.0)),
            sl=float(payload.get("sl", 0.0)),
            t1=float(payload.get("t1", 0.0)),
            t2=float(payload.get("t2", payload.get("t1", 0.0))),
            vwap_aligned=bool(payload.get("vwap_aligned", False)),
            strategy_id=str(payload.get("strategy_id", strategy_id or "MTF_PRECISION")),
            path=path,
            extra={
                k: v
                for k, v in payload.items()
                if k not in {"symbol", "ts", "side", "entry", "sl", "t1", "t2", "vwap_aligned", "strategy_id", "status"}
            } or None,
        )

    kwargs.setdefault("strategy_id", strategy_id)
    return append_signal(*args, **kwargs)


def merge_external_signals(
    records: list[dict[str, Any]],
    external_paths: list[str],
) -> list[dict[str, Any]]:
    merged = [_normalize_record(r) for r in records if isinstance(r, dict)]
    seen = {_signal_key(r) for r in merged}
    for ext_path in external_paths:
        for rec in load_signals_log(ext_path):
            key = _signal_key(rec)
            if key not in seen:
                seen.add(key)
                merged.append(rec)
    return merged