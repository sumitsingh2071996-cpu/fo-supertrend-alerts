import os, json, time, html, urllib.parse
from datetime import datetime, timezone, timedelta
import requests
import pandas as pd
import numpy as np
from mtf_journal import append_mtf_signal

ST_PERIOD = int(os.getenv("ST_PERIOD", "10"))
ST_MULT = float(os.getenv("ST_MULT", "3.0"))
STOCK_TOUCH_TOL_PCT = float(os.getenv("TOUCH_TOL_PCT", "0.08"))
STOCK_NEARBY_TOL_PCT = float(os.getenv("NEARBY_TOL_PCT", "0.35"))
STOCK_ALERT_MODE = os.getenv("ALERT_MODE", "TOUCHED_ONLY").strip().upper()
INDEX_TOUCH_TOL_PCT = float(os.getenv("INDEX_TOUCH_TOL_PCT", "0.15"))
INDEX_NEARBY_TOL_PCT = float(os.getenv("INDEX_NEARBY_TOL_PCT", "0.35"))
INDEX_CANDLE_LOOKBACK = int(os.getenv("INDEX_CANDLE_LOOKBACK", "2"))
TOP_STOCK_PICKS = int(os.getenv("TOP_STOCK_PICKS", "10"))
CLOSED_CANDLES_ONLY = os.getenv("CLOSED_CANDLES_ONLY", "true").strip().lower() == "true"
ENABLE_MTF_PRECISION = os.getenv("ENABLE_MTF_PRECISION", "true").strip().lower() == "true"
MTF_ANCHOR = os.getenv("MTF_ANCHOR", "15_30").strip().upper()
MTF_REQUIRE_1H = (MTF_ANCHOR == "15_30_1H") or (os.getenv("MTF_REQUIRE_1H", "false").strip().lower() == "true")
MTF_TOUCH_ONLY = os.getenv("MTF_TOUCH_ONLY", "true").strip().lower() == "true"
MTF_REQUIRE_VWAP = os.getenv("MTF_REQUIRE_VWAP", "true").strip().lower() == "true"
MTF_MIN_TURNOVER_CR = float(os.getenv("MTF_MIN_TURNOVER_CR", "0"))
SIGNALS_LOG_FILE = os.getenv("SIGNALS_LOG_FILE", "signals_log.json").strip()
YF_DEBUG_LIMIT = int(os.getenv("YF_DEBUG_LIMIT", "15"))

TIMEFRAMES = ["5m", "15m", "30m", "1h"]
STATE_FILE = "sent_alerts_state.json"
TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.getenv("TG_CHAT_ID", "").strip()
CUSTOM_PROXY_URL = os.getenv("CUSTOM_PROXY_URL", "").strip()
IST = timezone(timedelta(hours=5, minutes=30))

CRYPTO_ASSETS = [
    {"ticker": "BTC-USD", "binance": "BTCUSDT", "name": "BTC-USD", "type": "CRYPTO", "prefix": "$"},
    {"ticker": "ETH-USD", "binance": "ETHUSDT", "name": "ETH-USD", "type": "CRYPTO", "prefix": "$"},
]

FO_INDICES = [
    {"ticker": "^NSEI", "fallbacks": [], "name": "NIFTY 50", "type": "INDEX", "prefix": ""},
    {"ticker": "^NSEBANK", "fallbacks": [], "name": "BANKNIFTY", "type": "INDEX", "prefix": ""},
    {"ticker": "NIFTY_FIN_SERVICE.NS", "fallbacks": ["^CNXFIN"], "name": "FINNIFTY", "type": "INDEX", "prefix": ""},
    {"ticker": "NIFTY_MID_SELECT.NS", "fallbacks": ["^NSEMDCP50"], "name": "MIDCPNIFTY", "type": "INDEX", "prefix": ""},
    {"ticker": "^BSESN", "fallbacks": [], "name": "SENSEX", "type": "INDEX", "prefix": ""},
]

ALL_NSE_FO_TICKERS = (
    "360ONE,ABB,ABCAPITAL,ABFRL,ACC,ACUTAAS,ADANIENSOL,ADANIENT,ADANIGREEN,ADANIPORTS,ADANIPOWER,"
    "ALKEM,AMBER,AMBUJACEM,ANANDRATHI,ANGELONE,APARINDS,APLAPOLLO,APOLLOHOSP,APOLLOTYRE,ASHOKLEY,"
    "ASIANPAINT,ASTRAL,ATHERENERG,ATGL,AUBANK,AUROPHARMA,AXISBANK,BAJAJ-AUTO,BAJAJFINSV,BAJFINANCE,"
    "BALKRISIND,BANDHANBNK,BANKBARODA,BANKINDIA,BDL,BEL,BHARATFORG,BHARTIARTL,BHEL,BIOCON,"
    "BLUESTARCO,BOSCHLTD,BPCL,BRITANNIA,BSE,BSOFT,CAMS,CANBK,CANFINHOME,CDSL,CESC,CGPOWER,"
    "CHAMBLFERT,CHOLAFIN,CIPLA,COALINDIA,COCHINSHIP,COFORGE,COLPAL,CONCOR,COROMANDEL,CROMPTON,"
    "CUB,CUMMINSIND,CYIENT,DABUR,DALBHARAT,DATAPATTNS,DEEPAKNTR,DELHIVERY,DIVISLAB,DIXON,DLF,"
    "DMART,DRREDDY,EICHERMOT,ESCORTS,ETERNAL,EXIDEIND,FEDERALBNK,FORCEMOT,FORTIS,GAIL,GLENMARK,"
    "GMRAIRPORT,GNFC,GODFRYPHLP,GODREJCP,GODREJPROP,GRANULES,GRASIM,GUJGASLTD,GVT&D,HAL,HAVELLS,"
    "HCLTECH,HDFCAMC,HDFCBANK,HDFCLIFE,HEROMOTOCO,HFCL,HINDALCO,HINDCOPPER,HINDPETRO,HINDUNILVR,"
    "HINDZINC,HUDCO,HYUNDAI,ICICIBANK,ICICIGI,ICICILIFE,IDEA,IDFCFIRSTB,IEX,IGL,IIFL,INDHOTEL,"
    "INDIACEM,INDIAMART,INDIANB,INDIGO,INDUSINDBK,INDUSTOWER,INFY,INOXWIND,IOC,IPCALAB,IRB,IRCTC,"
    "IREDA,IRFC,ITC,JINDALSTEL,JIOFIN,JKCEMENT,JSL,JSWENERGY,JSWSTEEL,JUBLFOOD,KALYANKJIL,KAYNES,"
    "KEI,KFINTECH,KOTAKBANK,KPITTECH,KVB,LALPATHLAB,LAURUSLABS,LICHSGFIN,LICI,LODHA,LT,LTF,LTM,"
    "LTTS,LUPIN,M&M,M&MFIN,MAHABANK,MANAPPURAM,MANKIND,MARICO,MARUTI,MAXHEALTH,MAZDOCK,MCX,"
    "METROPOLIS,MFSL,MGL,MOTHERSON,MPHASIS,MRF,MUTHOOTFIN,NATIONALUM,NAUKRI,NAVINFLUOR,NBCC,NCC,"
    "NESTLEIND,NHPC,NMDC,NTPC,NYKAA,OBEROIRLTY,OFSS,OIL,ONGC,PAGEIND,PATANJALI,PAYTM,PERSISTENT,"
    "PETRONET,PFC,PIDILITIND,PIIND,PNB,PNBHOUSING,POLICYBZR,POLYCAB,POONAWALLA,POWERGRID,"
    "POWERINDIA,PRESTIGE,PVRINOX,RAMCOCEM,RBLBANK,RECLTD,RELIANCE,RVNL,SAIL,SBICARD,SBILIFE,SBIN,"
    "SHREECEM,SHRIRAMFIN,SIEMENS,SJVN,SOLARINDS,SONACOMS,SRF,SUNPHARMA,SUNTV,SUPREMEIND,SYNGENE,"
    "SYRMA,TATACHEM,TATACOMM,TATACONSUM,TATAELXSI,TATAPOWER,TATASTEEL,TATATECH,TCS,TECHM,TIINDIA,"
    "TITAGARH,TITAN,TMPV,TORNTPHARM,TORNTPOWER,TRENT,TVSMOTOR,UBL,ULTRACEMCO,UNIONBANK,UNITDSPR,"
    "UPL,VBL,VEDL,VOLTAS,WIPRO,YESBANK,ZYDUSLIFE"
).split(",")

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})
_YF_DEBUG_COUNT = 0


def _index_to_unix_sec(idx_obj) -> np.ndarray:
    dt_idx = pd.DatetimeIndex(idx_obj)
    if dt_idx.tz is None:
        dt_idx = dt_idx.tz_localize("UTC")
    else:
        dt_idx = dt_idx.tz_convert("UTC")
    try:
        dt_idx = dt_idx.as_unit("ns")
    except Exception:
        pass
    return dt_idx.asi8 // 10**9


def is_nse_market_open(now_ist: datetime) -> bool:
    if now_ist.weekday() >= 5:
        return False
    mins = now_ist.hour * 60 + now_ist.minute
    return 555 <= mins <= 935


def load_state() -> set:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f).get("sent_keys", []))
        except Exception:
            pass
    return set()


def save_state(sent_keys: set):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"sent_keys": list(sent_keys)[-2500:], "updated_ist": datetime.now(IST).isoformat()}, f)


def send_telegram_html_blocks(blocks: list[str], time_str: str):
    if not blocks:
        return
    header_line = (
        f'🔔 <b>Supertrend({ST_PERIOD},{int(ST_MULT)}) Alert</b> • <code>{time_str}</code> • '
        f'<a href="https://charts.dhan.co/">Open Dhan Chart</a> • '
        f'<a href="https://www.tradingview.com/chart/?symbol=BINANCE%3ABTCUSDT&interval=15">BTC Chart</a>'
    )
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("[TG DRY-RUN]\n" + header_line + "\n\n" + "\n\n".join(blocks))
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    chunks, current = [], header_line
    for block in blocks:
        if len(current) + len(block) + 2 > 3800:
            chunks.append(current)
            current = f"{header_line}\n\n{block}"
        else:
            current = f"{current}\n\n{block}"
    if current:
        chunks.append(current)
    for idx, chunk in enumerate(chunks):
        try:
            SESSION.post(
                url,
                json={"chat_id": TG_CHAT_ID, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": True},
                timeout=10,
            )
            if idx + 1 < len(chunks):
                time.sleep(0.5)
        except Exception as e:
            print(f"Telegram send error: {e}")


def fmt_px(val: float, prefix: str) -> str:
    return f"{prefix}{val:,.0f}" if val >= 10000 else f"{prefix}{val:,.1f}"


def fmt_turnover(cr: float) -> str:
    if cr >= 10:
        return f"{cr:.0f}Cr"
    if cr >= 1:
        return f"{cr:.1f}Cr"
    return f"{cr * 100:.0f}L"


def build_clean_table(title: str, rows: list[dict], mode: str = "STOCK") -> str:
    out = [f"<b>{html.escape(title)}</b>"]
    if mode == "MTF":
        out.append("<code>SYM         SIDE  ENTRY        SL           TARGET</code>")
        for r in rows:
            sym = f"{r['name'][:11]:<11}"
            side_c = ("BL" if r["side"] == "Bull" else "BR") + (r.get("vwap_tag") or "")
            line = f"{sym} {side_c:<4}  {r['entry_rng']:<12} {r['sl_rng']:<12} {r['tgt_rng']}"
            out.append(f"<code>{html.escape(line)}</code>")
    elif mode == "INDEX":
        out.append("<code>SYMBOL     TF  STG   LTP      ST    DST%</code>")
        for r in rows:
            sym = f"{r['name'][:10]:<10}"
            stg = ("T-" if r["hit_type"] == "TOUCHED" else "N-") + ("BL" if r["side"] == "Bull" else "BR")
            line = f"{sym} {r['tf']:<3} {stg:<4} {fmt_px(r['close'], r['prefix']):>7} {fmt_px(r['st'], r['prefix']):>7} {r['dist_pct']:>4.2f}%"
            out.append(f"<code>{html.escape(line)}</code>")
    else:
        out.append("<code>SYMBOL      TF  STG  LTP      ST    VAL   DST%</code>")
        for r in rows:
            sym = f"{r['name'][:11]:<11}"
            stg = "TCH" if r["hit_type"] == "TOUCHED" else "NER"
            val_str = fmt_turnover(r["turnover_cr"])
            line = f"{sym} {r['tf']:<3} {stg:<3} {fmt_px(r['close'], r['prefix']):>7} {fmt_px(r['st'], r['prefix']):>7} {val_str:>5} {r['dist_pct']:>4.2f}%"
            out.append(f"<code>{html.escape(line)}</code>")
    return "\n".join(out)


def _wrap_proxy(target_url: str) -> str:
    if not CUSTOM_PROXY_URL:
        return target_url
    base = CUSTOM_PROXY_URL
    if "workers.dev" in base and "?url=" not in base:
        base = base.rstrip("/") + "/?url="
    return base + urllib.parse.quote(target_url, safe="")


def _log_yf_debug(msg: str):
    global _YF_DEBUG_COUNT
    if _YF_DEBUG_COUNT < YF_DEBUG_LIMIT:
        _YF_DEBUG_COUNT += 1
        print(msg)


def fetch_yahoo_ticker(ticker: str, host_idx: int):
    host = "query1.finance.yahoo.com" if host_idx % 2 == 0 else "query2.finance.yahoo.com"
    raw_url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(ticker)}?range=1mo&interval=5m"
    url = _wrap_proxy(raw_url)
    for attempt in range(2):
        try:
            r = SESSION.get(url, timeout=12)
            if r.status_code == 429:
                _log_yf_debug(f"[YF_429] {ticker} attempt={attempt+1}")
                time.sleep(1.5 * (attempt + 1))
                host = "query2.finance.yahoo.com" if host == "query1.finance.yahoo.com" else "query1.finance.yahoo.com"
                raw_url = f"https://{host}/v8/finance/chart/{urllib.parse.quote(ticker)}?range=1mo&interval=5m"
                url = _wrap_proxy(raw_url)
                continue
            if r.status_code != 200:
                _log_yf_debug(f"[YF_HTTP] {ticker} status={r.status_code} body={r.text[:120]!r}")
                return None
            res = r.json().get("chart", {}).get("result", [])
            if not res:
                _log_yf_debug(f"[YF_EMPTY_RES] {ticker}")
                return None
            ts = res[0].get("timestamp", [])
            q = res[0].get("indicators", {}).get("quote", [{}])[0]
            if not ts or "close" not in q:
                _log_yf_debug(f"[YF_NO_CLOSE] {ticker}")
                return None
            vols = q.get("volume") or [0] * len(ts)
            ts_series = pd.to_datetime(ts, unit="s", utc=True)
            df = pd.DataFrame({
                "timestamp": ts_series,
                "high": q["high"],
                "low": q["low"],
                "close": q["close"],
                "volume": vols,
            }).dropna(subset=["high", "low", "close"])
            ts_sec = _index_to_unix_sec(df["timestamp"])
            ist_sec = ts_sec + 19800
            sec_in_day = ist_sec - (ist_sec // 86400) * 86400
            df = df[(sec_in_day >= 33300) & (sec_in_day < 55800)]
            df["volume"] = df["volume"].fillna(0.0)
            if len(df) < 30:
                _log_yf_debug(f"[YF_SHORT] {ticker} rows={len(df)}")
                return None
            return df.set_index("timestamp")
        except Exception as e:
            _log_yf_debug(f"[YF_EXC] {ticker} err={type(e).__name__}: {e}")
            time.sleep(0.5)
    return None


def fetch_binance_tf(binance_symbol: str, tf: str):
    b_map = {"5m": "5m", "15m": "15m", "30m": "30m", "1h": "1h", "1d": "1d"}
    b_int = b_map.get(tf, "5m")
    for ep in [
        f"https://data-api.binance.vision/api/v3/klines?symbol={binance_symbol}&interval={b_int}&limit=200",
        f"https://api.binance.com/api/v3/klines?symbol={binance_symbol}&interval={b_int}&limit=200",
    ]:
        try:
            r = SESSION.get(ep, timeout=8)
            if r.status_code == 200 and isinstance(r.json(), list) and len(r.json()) > 30:
                df = pd.DataFrame(r.json(), columns=["open_time","open","high","low","close","vol","close_time","qav","trades","tbbav","tbqav","ignore"])
                df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
                for col in ["high", "low", "close"]:
                    df[col] = df[col].astype(float)
                df["volume"] = df["vol"].astype(float)
                return df[["timestamp", "high", "low", "close", "volume"]].set_index("timestamp")
        except Exception:
            continue
    return None


def fetch_asset_tf_map(item: dict, host_idx: int) -> dict:
    tf_map = {}
    if item["type"] == "CRYPTO":
        req_tfs = list(TIMEFRAMES) if MTF_REQUIRE_1H else [t for t in TIMEFRAMES if t != "1h"]
        for tf in req_tfs:
            df_tf = fetch_binance_tf(item["binance"], tf)
            if df_tf is not None:
                tf_map[tf] = df_tf
        return tf_map

    df_5m = None
    for tk in [item["ticker"]] + item.get("fallbacks", []):
        df_5m = fetch_yahoo_ticker(tk, host_idx)
        if df_5m is not None:
            break
    if df_5m is None:
        return tf_map

    tf_map["5m"] = df_5m
    for tf in TIMEFRAMES:
        if tf == "1h" and not MTF_REQUIRE_1H:
            continue
        if tf != "5m":
            tf_map[tf] = resample_nse_session_aligned(df_5m, tf)
    return tf_map


def compute_session_vwap(df_5m: pd.DataFrame):
    if df_5m is None or df_5m.empty:
        return None
    ts_utc = _index_to_unix_sec(df_5m.index)
    ist_sec = ts_utc + 19800
    ist_day = ist_sec // 86400
    sec_in_day = ist_sec - ist_day * 86400
    mask = (sec_in_day >= 33300) & (sec_in_day < 55800)
    sub = df_5m[mask]
    if sub.empty:
        return None
    days = ist_day[mask]
    cur_day = days[-1]
    day_sub = sub[days == cur_day]
    tp = (day_sub["high"].to_numpy(dtype=float) + day_sub["low"].to_numpy(dtype=float) + day_sub["close"].to_numpy(dtype=float)) / 3.0
    vol = day_sub["volume"].to_numpy(dtype=float)
    tot_vol = float(np.sum(vol))
    if tot_vol <= 0:
        return None
    return float(np.sum(tp * vol) / tot_vol)


def build_plan(data_df: pd.DataFrame, idx: int, st_val: float, is_bull: bool, item: dict) -> dict:
    closes = data_df["close"].to_numpy(dtype=float)
    highs = data_df["high"].to_numpy(dtype=float)
    lows = data_df["low"].to_numpy(dtype=float)
    close = float(closes[idx])
    entry = float(highs[idx] if is_bull else lows[idx])
    if not (np.isfinite(entry) and entry > 0 and np.isfinite(close) and close > 0):
        return {"entry": "—", "sl": "—", "t1": "—", "t2": "—", "note": "Invalid price", "status": "INVALID"}
    sign = 1.0 if is_bull else -1.0
    buf = close * (0.0003 if item["type"] == "INDEX" else 0.0008)
    sl = (min(float(lows[idx]), st_val) - buf) if is_bull else (max(float(highs[idx]), st_val) + buf)
    risk = abs(entry - sl)
    risk_pct = (risk / entry) * 100.0
    status = "Waiting for break"
    for k in range(idx + 1, len(closes)):
        hit_entry = float(highs[k]) > entry if is_bull else float(lows[k]) < entry
        hit_sl = float(lows[k]) <= sl if is_bull else float(highs[k]) >= sl
        if hit_entry and hit_sl:
            status = "Entry+SL same bar"
            break
        if hit_sl:
            status = "SL hit pre-entry"
            break
        if hit_entry:
            status = "Triggered"
            break
    max_risk_pct = 0.4 if item["type"] == "INDEX" else 1.2
    if risk_pct > max_risk_pct:
        status = "Wide SL"
    prefix = item["prefix"]
    t1 = entry + sign * 1.5 * risk
    t2 = entry + sign * 2.5 * risk
    return {
        "entry_val": float(entry),
        "sl_val": float(sl),
        "t1_val": float(t1),
        "t2_val": float(t2),
        "risk_pct": float(risk_pct),
        "entry": f"{'>' if is_bull else '<'}{fmt_px(entry, prefix)}",
        "sl": fmt_px(sl, prefix),
        "t1": fmt_px(t1, prefix),
        "t2": fmt_px(t2, prefix),
        "note": f"{status} ({risk_pct:.2f}%)",
    }


def compute_5m_liquidity(df_5m: pd.DataFrame) -> tuple[float, float]:
    if df_5m is None or len(df_5m) < 5 or "volume" not in df_5m.columns:
        return 0.0, 0.0
    vols = df_5m["volume"].to_numpy(dtype=float)
    closes = df_5m["close"].to_numpy(dtype=float)
    cur_vol = max(vols[-1], vols[-2])
    lookback_slice = vols[-22:-2] if len(vols) >= 22 else vols[:-1]
    avg_vol = float(np.mean(lookback_slice)) if len(lookback_slice) > 0 else 0.0
    rvol = (cur_vol / avg_vol) if avg_vol > 0 else 1.0
    turnover_cr = (cur_vol * closes[-1]) / 1e7
    return rvol, turnover_cr


def resample_nse_session_aligned(df_5m: pd.DataFrame, tf: str) -> pd.DataFrame:
    if tf == "5m":
        return df_5m
    step_mins = {"15m": 15, "30m": 30, "1h": 60}.get(tf, 15)
    step_sec = step_mins * 60

    ts_utc = _index_to_unix_sec(df_5m.index)
    ist_sec = ts_utc + 19800
    ist_day = ist_sec // 86400
    sec_in_day = ist_sec - (ist_day * 86400)
    valid_mask = (sec_in_day >= 33300) & (sec_in_day < 55800)
    df_valid = df_5m[valid_mask]
    if df_valid.empty:
        return df_valid
    ist_day = ist_day[valid_mask]
    sec_in_day = sec_in_day[valid_mask]
    sec_since_open = sec_in_day - 33300
    bar_idx_in_day = sec_since_open // step_sec

    bucket_keys = (ist_day * 10000) + bar_idx_in_day
    tmp = df_valid.copy()
    tmp["_bucket"] = bucket_keys
    tmp["_ts"] = df_valid.index

    grouped = tmp.groupby("_bucket", sort=True).agg(
        timestamp=("_ts", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        volume=("volume", "sum"),
    )
    return grouped.set_index("timestamp").dropna(subset=["high", "low", "close"])


def is_bar_closed(bar_start_ts: int, tf: str, now_ts: int, is_crypto: bool) -> bool:
    step_mins = {"5m": 5, "15m": 15, "30m": 30, "1h": 60, "1d": 1440}.get(tf, 5)
    if is_crypto:
        if step_mins >= 1440:
            return now_ts >= ((bar_start_ts // 86400) + 1) * 86400
        return now_ts >= (bar_start_ts + step_mins * 60)
    bar_ist_sec = bar_start_ts + 19800
    bar_day_start_utc = (bar_ist_sec // 86400) * 86400 - 19800
    session_close_utc = bar_day_start_utc + 55800
    if step_mins >= 1440:
        return now_ts >= session_close_utc
    candle_end_utc = min(bar_start_ts + step_mins * 60, session_close_utc)
    return now_ts >= candle_end_utc


def compute_supertrend_series(df: pd.DataFrame, period: int, mult: float):
    highs, lows, closes = df["high"].to_numpy(dtype=float), df["low"].to_numpy(dtype=float), df["close"].to_numpy(dtype=float)
    timestamps = _index_to_unix_sec(df.index)
    n = len(closes)
    if n < period + 2:
        return None
    tr = np.zeros(n)
    tr[0] = highs[0] - lows[0]
    for i in range(1, n):
        tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
    atr = np.zeros(n)
    atr[period - 1] = np.mean(tr[:period])
    for i in range(period, n):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period
    upper, lower, direction, st = np.zeros(n), np.zeros(n), np.ones(n, dtype=int), np.zeros(n)
    for i in range(period - 1, n):
        hl2 = (highs[i] + lows[i]) / 2.0
        raw_u, raw_l = hl2 + mult * atr[i], hl2 - mult * atr[i]
        if i == period - 1:
            upper[i], lower[i], st[i] = raw_u, raw_l, raw_l
            continue
        upper[i] = raw_u if (raw_u < upper[i - 1] or closes[i - 1] > upper[i - 1]) else upper[i - 1]
        lower[i] = raw_l if (raw_l > lower[i - 1] or closes[i - 1] < lower[i - 1]) else lower[i - 1]
        direction[i] = (1 if closes[i] > upper[i] else -1) if st[i - 1] == upper[i - 1] else (-1 if closes[i] < lower[i] else 1)
        st[i] = lower[i] if direction[i] == 1 else upper[i]
    return st, direction, highs, lows, closes, timestamps


def classify_candle(high: float, low: float, close: float, st_val: float, st_dir: int, touch_tol_pct: float, nearby_tol_pct: float):
    dist_pct = abs(close - st_val) / st_val
    touch_buf = st_val * (touch_tol_pct / 100.0)
    nearby_tol = nearby_tol_pct / 100.0
    if st_dir == 1:
        if low <= (st_val + touch_buf) and close >= (st_val - touch_buf):
            return "TOUCHED", "Bull", dist_pct * 100.0
        if close > st_val and ((close - st_val) / st_val) <= nearby_tol:
            return "NEARBY", "Bull", dist_pct * 100.0
    else:
        if high >= (st_val - touch_buf) and close <= (st_val + touch_buf):
            return "TOUCHED", "Bear", dist_pct * 100.0
        if close < st_val and ((st_val - close) / st_val) <= nearby_tol:
            return "NEARBY", "Bear", dist_pct * 100.0
    return "NONE", "", dist_pct * 100.0


def _append_mtf_signal_safe(record: dict, log_path: str) -> bool:
    """Support both dict-based and keyword-based append_mtf_signal signatures."""
    try:
        return bool(append_mtf_signal(record, path=log_path))
    except TypeError:
        pass
    try:
        return bool(append_mtf_signal(record, log_path=log_path))
    except TypeError:
        pass
    return bool(
        append_mtf_signal(
            symbol=record["symbol"],
            candle_ts=record["candle_ts"],
            side=record["side"],
            close=record["close"],
            st_val=record["st_val"],
            high=record["high"],
            low=record["low"],
            tf=record["tf"],
            ticker=record["ticker"],
            is_index=record["isIndex"],
            is_crypto=record["isCrypto"],
            vwap_aligned=record["vwap_aligned"],
            turnover_cr=record["turnover_cr"],
            rvol=record["rvol"],
            log_path=log_path,
        )
    )


def run_scan():
    now_ist = datetime.now(IST)
    now_ts = int(now_ist.timestamp())
    nse_open = is_nse_market_open(now_ist) or (os.getenv("FORCE_NSE_SCAN", "false").lower() == "true")
    watchlist = list(CRYPTO_ASSETS)
    if nse_open:
        watchlist.extend(FO_INDICES)
        watchlist.extend([{"ticker": f"{sym}.NS", "name": sym, "type": "STOCK", "prefix": "₹"} for sym in ALL_NSE_FO_TICKERS])

    sent_keys = load_state()
    index_rows, crypto_rows, mtf_precision_rows = [], [], []
    bull_stock_candidates, bear_stock_candidates = [], []
    ok_count = 0
    logged_mtf_count = 0

    for idx, item in enumerate(watchlist):
        tf_map = fetch_asset_tf_map(item, idx)
        if not tf_map:
            continue
        ok_count += 1
        is_crypto = item["type"] == "CRYPTO"
        is_priority = item["type"] in ("INDEX", "CRYPTO")
        rvol, turnover_cr = compute_5m_liquidity(tf_map.get("5m")) if item["type"] == "STOCK" else (1.0, 0.0)
        session_vwap = compute_session_vwap(tf_map.get("5m")) if item["type"] == "STOCK" else None

        touch_tol = INDEX_TOUCH_TOL_PCT if is_priority else STOCK_TOUCH_TOL_PCT
        nearby_tol = INDEX_NEARBY_TOL_PCT if is_priority else STOCK_NEARBY_TOL_PCT
        lookback = INDEX_CANDLE_LOOKBACK if is_priority else 1

        mtf_dirs = {}
        for m_tf in ("5m", "15m", "30m", "1h"):
            d_m = tf_map.get(m_tf)
            if d_m is None:
                continue
            s_m = compute_supertrend_series(d_m, ST_PERIOD, ST_MULT)
            if s_m is None:
                continue
            e_m = len(s_m[4]) - 1
            if CLOSED_CANDLES_ONLY:
                while e_m >= ST_PERIOD and not is_bar_closed(int(s_m[5][e_m]), m_tf, now_ts, is_crypto):
                    e_m -= 1
            if e_m >= ST_PERIOD:
                mtf_dirs[m_tf] = int(s_m[1][e_m])

        for tf in TIMEFRAMES:
            if tf == "1h" and not MTF_REQUIRE_1H:
                continue
            df_tf = tf_map.get(tf)
            if df_tf is None:
                continue
            series = compute_supertrend_series(df_tf, ST_PERIOD, ST_MULT)
            if series is None:
                continue
            st_arr, dir_arr, highs, lows, closes, ts_arr = series
            n_bars = len(closes)

            end_bar = n_bars - 1
            if CLOSED_CANDLES_ONLY:
                while end_bar >= ST_PERIOD and not is_bar_closed(int(ts_arr[end_bar]), tf, now_ts, is_crypto):
                    end_bar -= 1
                if end_bar < ST_PERIOD:
                    continue

            start_bar = max(ST_PERIOD, end_bar - lookback + 1)
            for bar_i in range(end_bar, start_bar - 1, -1):
                st_val, st_dir = float(st_arr[bar_i]), int(dir_arr[bar_i])
                close, candle_ts = float(closes[bar_i]), int(ts_arr[bar_i])
                hit_type, side_lbl, dist_pct = classify_candle(
                    float(highs[bar_i]), float(lows[bar_i]), close, st_val, st_dir, touch_tol, nearby_tol
                )
                if hit_type == "NONE":
                    continue
                if not is_priority and STOCK_ALERT_MODE == "TOUCHED_ONLY" and hit_type != "TOUCHED":
                    continue

                alert_key = f"{item['ticker']}_{tf}_{ST_PERIOD}_{ST_MULT}_{hit_type}_{candle_ts}"
                if alert_key in sent_keys:
                    continue

                row = {
                    "name": item["name"], "tf": tf, "hit_type": hit_type, "side": side_lbl,
                    "close": close, "st": st_val, "dist_pct": dist_pct, "prefix": item["prefix"],
                    "rvol": rvol, "turnover_cr": turnover_cr, "alert_key": alert_key
                }
                if item["type"] == "INDEX":
                    sent_keys.add(alert_key)
                    index_rows.append(row)
                elif item["type"] == "CRYPTO":
                    sent_keys.add(alert_key)
                    crypto_rows.append(row)
                elif side_lbl == "Bull":
                    bull_stock_candidates.append(row)
                else:
                    bear_stock_candidates.append(row)

                if ENABLE_MTF_PRECISION and tf == "5m" and is_bar_closed(candle_ts, tf, now_ts, is_crypto):
                    hit_ok = (hit_type == "TOUCHED") if MTF_TOUCH_ONLY else (hit_type in ("TOUCHED", "NEARBY"))
                    if hit_ok:
                        d15, d30, d1h = mtf_dirs.get("15m"), mtf_dirs.get("30m"), mtf_dirs.get("1h")
                        vwap_ok = None if session_vwap is None else ((close >= session_vwap) if st_dir == 1 else (close <= session_vwap))
                        vol_ok = (item["type"] != "STOCK") or (turnover_cr >= MTF_MIN_TURNOVER_CR)
                        aligned = (d15 == st_dir and d30 == st_dir) and (True if not MTF_REQUIRE_1H else d1h == st_dir) and vol_ok
                        if MTF_REQUIRE_VWAP and vwap_ok is False:
                            aligned = False
                        if aligned:
                            plan = build_plan(df_tf, bar_i, st_val, st_dir == 1, item)
                            p_row = dict(row)
                            p_row["entry_rng"] = plan["entry"]
                            p_row["sl_rng"] = plan["sl"]
                            p_row["tgt_rng"] = f"{plan['t1']}/{plan['t2']}"
                            p_row["vwap_tag"] = "" if vwap_ok is None else ("V+" if vwap_ok else "V-")
                            mtf_precision_rows.append(p_row)

                            dt_ist = datetime.fromtimestamp(candle_ts, tz=IST)
                            side_code = "BULL" if st_dir == 1 else "BEAR"
                            record = {
                                "id": f"{item['name']}_5m_{candle_ts}_{side_code}_MTF_PRECISION",
                                "strategy_id": "MTF_PRECISION",
                                "source": "TELEGRAM_PY",
                                "symbol": item["name"],
                                "ticker": item["ticker"],
                                "isIndex": item["type"] == "INDEX",
                                "isCrypto": is_crypto,
                                "tf": "5m",
                                "side": side_code,
                                "candle_ts": candle_ts,
                                "signal_time_ist": dt_ist.strftime("%I:%M %p").lower(),
                                "session_end_ts": candle_ts + 300,
                                "close": close,
                                "st_val": st_val,
                                "high": float(highs[bar_i]),
                                "low": float(lows[bar_i]),
                                "entry": plan.get("entry_val", close),
                                "sl": plan.get("sl_val", st_val),
                                "t1": plan.get("t1_val", close),
                                "t2": plan.get("t2_val", close),
                                "risk_pct": round(float(plan.get("risk_pct", 0.0)), 3),
                                "vwap_aligned": vwap_ok,
                                "turnover_cr": turnover_cr,
                                "rvol": rvol,
                                "status": "PENDING",
                                "ts": dt_ist.isoformat(),
                            }
                            try:
                                if _append_mtf_signal_safe(record, SIGNALS_LOG_FILE):
                                    logged_mtf_count += 1
                            except Exception as e:
                                print(f"MTF journal write error ({item['name']}): {e}")

        if item["type"] == "STOCK" and (idx + 1) % 10 == 0:
            time.sleep(0.35)

    vol_rank_fn = lambda r: (0 if r["hit_type"] == "TOUCHED" else 1, -r["turnover_cr"], -r["rvol"], r["dist_pct"])
    bull_stock_candidates.sort(key=vol_rank_fn)
    bear_stock_candidates.sort(key=vol_rank_fn)

    top_bull_stocks, seen_bull = [], set()
    for r in bull_stock_candidates:
        if r["name"] not in seen_bull:
            seen_bull.add(r["name"])
            top_bull_stocks.append(r)
            sent_keys.add(r["alert_key"])
        if len(top_bull_stocks) >= TOP_STOCK_PICKS:
            break

    top_bear_stocks, seen_bear = [], set()
    for r in bear_stock_candidates:
        if r["name"] not in seen_bear:
            seen_bear.add(r["name"])
            top_bear_stocks.append(r)
            sent_keys.add(r["alert_key"])
        if len(top_bear_stocks) >= TOP_STOCK_PICKS:
            break

    save_state(sent_keys)
    total_new = len(index_rows) + len(crypto_rows) + len(top_bull_stocks) + len(top_bear_stocks)
    print(
        f"Completed: OK={ok_count}/{len(watchlist)} | Indices={len(index_rows)}, Crypto={len(crypto_rows)}, "
        f"TopBull={len(top_bull_stocks)}, TopBear={len(top_bear_stocks)} | MTF_Logged={logged_mtf_count}"
    )

    if total_new > 0:
        rank_fn = lambda r: (0 if r["hit_type"] == "TOUCHED" else 1, r["dist_pct"])
        index_rows.sort(key=rank_fn)
        crypto_rows.sort(key=rank_fn)

        blocks = []
        if mtf_precision_rows:
            mtf_precision_rows.sort(key=lambda r: (-r["turnover_cr"], -r["rvol"], r["dist_pct"]))
            mtf_seen, mtf_top = set(), []
            for r in mtf_precision_rows:
                if r["name"] not in mtf_seen:
                    mtf_seen.add(r["name"])
                    mtf_top.append(r)
                if len(mtf_top) >= 10:
                    break
            anchor_lbl = "15m+30m+1h" if MTF_REQUIRE_1H else "15m+30m"
            hit_lbl = "5m TCH" if MTF_TOUCH_ONLY else "5m TCH/NER"
            blocks.append(build_clean_table(f"⚡ MTF PRECISION ({len(mtf_top)}) • {hit_lbl} + {anchor_lbl}", mtf_top, mode="MTF"))
        if index_rows:
            blocks.append(build_clean_table(f"📊 INDICES ({len(index_rows)}) • T=Touch, N=Near", index_rows, mode="INDEX"))
        if crypto_rows:
            blocks.append(build_clean_table(f"₿ CRYPTO ({len(crypto_rows)}) • T=Touch, N=Near", crypto_rows, mode="INDEX"))
        if top_bull_stocks:
            blocks.append(build_clean_table(f"🟢 TOP {len(top_bull_stocks)} HIGH-VOL BULL STOCKS", top_bull_stocks, mode="STOCK"))
        if top_bear_stocks:
            blocks.append(build_clean_table(f"🔴 TOP {len(top_bear_stocks)} HIGH-VOL BEAR STOCKS", top_bear_stocks, mode="STOCK"))
        send_telegram_html_blocks(blocks, now_ist.strftime("%I:%M %p IST"))


if __name__ == "__main__":
    run_scan()
