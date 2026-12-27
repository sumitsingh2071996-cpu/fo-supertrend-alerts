import json
from pathlib import Path
from typing import Any


def load_signals_log(path: str = "signals_log.json") -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_signals_log(records: list[dict[str, Any]], path: str = "signals_log.json") -> None:
    p = Path(path)
    p.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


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
    merged = list(records)
    seen = {_signal_key(r) for r in merged}
    for ext_path in external_paths:
        for rec in load_signals_log(ext_path):
            if not isinstance(rec, dict):
                continue
            rec.setdefault("strategy_id", "MTF_PRECISION")
            rec.setdefault("status", "PENDING")
            key = _signal_key(rec)
            if key not in seen:
                seen.add(key)
                merged.append(rec)
    return merged
