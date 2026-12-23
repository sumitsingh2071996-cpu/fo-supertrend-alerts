import os
import json
import time
import html
import urllib.parse
from datetime import datetime, timezone, timedelta
import requests
import pandas as pd
import numpy as np

# ============================================================
# CONFIGURATION (v6: Mobile Monospace Tabular Telegram Alerts + Dhan Links)
# ============================================================
ST_PERIOD = int(os.getenv("ST_PERIOD", "10"))
ST_MULT = float(os.getenv("ST_MULT", "3.0"))

# Tolerances for 215+ NSE F&O Stocks (Strict to prevent spam)
STOCK_TOUCH_TOL_PCT = float(os.getenv("TOUCH_TOL_PCT", "0.08"))
STOCK_NEARBY_TOL_PCT = float(os.getenv("NEARBY_TOL_PCT", "0.35"))
STOCK_ALERT_MODE = os.getenv("ALERT_MODE", "TOUCHED_ONLY").strip().upper()  # "TOUCHED_ONLY" or "ALL"

# Tolerances for Indices (NIFTY, BANKNIFTY, FINNIFTY, MIDCPNIFTY, SENSEX) & Crypto
INDEX_TOUCH_TOL_PCT = float(os.getenv("INDEX_TOUCH_TOL_PCT", "0.15"))
INDEX_NEARBY_TOL_PCT = float(os.getenv("INDEX_NEARBY_TOL_PCT", "0.35"))
INDEX_CANDLE_LOOKBACK = int(os.getenv("INDEX_CANDLE_LOOKBACK", "2"))

TIMEFRAMES = ["5m", "15m", "30m"]
STATE_FILE = "sent_alerts_state.json"

TG_BOT_TOKEN = os.getenv("TG_BOT_TOKEN", "").strip()
TG_CHAT_ID = os.getenv("TG_CHAT_ID", "").strip()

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

ALL_NSE_FO_TICKERS = [
    "360ONE","ABB","ABCAPITAL","ABFRL","ACC","ADANIENSOL","ADANIENT","ADANIGREEN","ADANIPORTS",
    "ALKEM","AMBER","AMBUJACEM","ANGELONE","APLAPOLLO","APOLLOHOSP","APOLLOTYRE","ASHOKLEY",
    "ASIANPAINT","ASTRAL","ATGL","AUBANK","AUROPHARMA","AXISBANK","BAJAJ-AUTO","BAJAJFINSV",
    "BAJFINANCE","BALKRISIND","BANDHANBNK","BANKBARODA","BANKINDIA","BDL","BEL","BHARATFORG",
    "BHARTIARTL","BHEL","BIOCON","BLUESTARCO","BOSCHLTD","BPCL","BRITANNIA","BSE","BSOFT",
    "CAMS","CANBK","CANFINHOME","CDSL","CESC","CGPOWER","CHAMBLFERT","CHOLAFIN","CIPLA",
    "COALINDIA","COFORGE","COLPAL","CONCOR","COROMANDEL","CROMPTON","CUB","CUMMINSIND","CYIENT",
    "DABUR","DALBHARAT","DATAPATTNS","DEEPAKNTR","DELHIVERY","DIVISLAB","DIXON","DLF","DMART",
    "DRREDDY","EICHERMOT","ESCORTS","ETERNAL","EXIDEIND","FEDERALBNK","FORTIS","GAIL","GLENMARK",
    "GMRAIRPORT","GNFC","GODREJCP","GODREJPROP","GRANULES","GRASIM","GUJGASLTD","HAL","HAVELLS",
    "HCLTECH","HDFCAMC","HDFCBANK","HDFCLIFE","HEROMOTOCO","HFCL","HINDALCO","HINDCOPPER",
    "HINDPETRO","HINDUNILVR","HUDCO","ICICIBANK","ICICIGI","ICICIPRULI","IDEA","IDFCFIRSTB",
    "IEX","IGL","IIFL","INDHOTEL","INDIACEM","INDIAMART","INDIGO","INDUSINDBK","INDUSTOWER",
    "INFY","INOXWIND","IOC","IPCALAB","IRB","IRCTC","IREDA","IRFC","ITC","JINDALSTEL",
    "JIOFIN","JKCEMENT","JSL","JSWENERGY","JSWSTEEL","JUBLFOOD","KALYANKJIL","KAYNES","KEI",
    "KFINTECH","KOTAKBANK","KPITTECH","KVB","LALPATHLAB","LAURUSLABS","LICHSGFIN","LICI","LODHA",
    "LT","LTF","LTIM","LTTS","LUPIN","M&M","M&MFIN","MANAPPURAM","MANKIND","MARICO","MARUTI",
    "MAXHEALTH","MAZDOCK","MCX","METROPOLIS","MFSL","MGL","MOTHERSON","MPHASIS","MRF","MUTHOOTFIN",
    "NATIONALUM","NAUKRI","NAVINFLUOR","NBCC","NCC","NESTLEIND","NHPC","NMDC","NTPC","NYKAA",
    "OBEROIRLTY","OFSS","OIL","ONGC","PAGEIND","PATANJALI","PAYTM","PEL","PERSISTENT","PETRONET",
    "PFC","PIDILITIND","PIIND","PNB","PNBHOUSING","POLICYBZR","POLYCAB","POONAWALLA","POWERGRID",
    "PRESTIGE","PVRINOX","RAMCOCEM","RBLBANK","RECLTD","RELIANCE","RVNL","SAIL","SBICARD",
    "SBILIFE","SBIN","SHREECEM","SHRIRAMFIN","SIEMENS","SJVN","SOLARINDS","SONACOMS","SRF",
    "SUNPHARMA","SUNTV","SUPREMEIND","SYNGENE","SYRMA","TATACHEM","TATACOMM","TATACONSUM",
    "TATAELXSI","TATAMOTORS","TATAPOWER","TATASTEEL","TATATECH","TCS","TECHM","TIINDIA","TITAGARH",
    "TITAN","TORNTPHARM","TORNTPOWER","TRENT","TVSMOTOR","UBL","ULTRACEMCO","UNIONBANK","UNITDSPR",
    "UPL","VBL","VEDL","VOLTAS","WIPRO","YESBANK","ZYDUSLIFE"
]

DHAN_SYMBOL_OVERRIDES = {
    "NIFTY 50": "NSE:NIFTY",
    "BANKNIFTY": "NSE:BANKNIFTY",
    "FINNIFTY": "NSE:CNXFINANCE",
    "MIDCPNIFTY": "NSE:NIFTYMIDCAP150",
    "SENSEX": "BSE:SENSEX",
    "BAJAJ-AUTO": "NSE:BAJAJ-AUTO",
    "M&M": "NSE:M&M",
    "M&MFIN": "NSE:M&MFIN",
}

CRYPTO_TV_OVERRIDES = {
    "BTC-USD": "BINANCE:BTCUSDT",
    "ETH-USD": "BINANCE:ETHUSDT",
}

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"})


def is_nse_market_open(now_ist: datetime) -> bool:
    if now_ist.weekday() >= 5:
        return False
    mins = now_ist.hour * 60 + now_ist.minute
    return 555 <= mins <= 935


def get_chart_link(symbol_name: str, asset_type: str, tf: str) -> str:
    int_map = {"5m": "5", "15m": "15", "30m": "30", "1h": "60", "1d": "1D"}
    tv_int = int_map.get(tf, "15")

    if asset_type == "CRYPTO":
        tv_sym = CRYPTO_TV_OVERRIDES.get(symbol_name, "BINANCE:BTCUSDT")
        return f"https://www.tradingview.com/chart/?symbol={urllib.parse.quote(tv_sym)}&interval={tv_int}"

    dhan_sym = DHAN_SYMBOL_OVERRIDES.get(symbol_name, f"NSE:{symbol_name}")
    return f"https://tv.dhan.co/?symbol={urllib.parse.quote(dhan_sym)}&interval={tv_int}"


def load_state() -> set:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return set(data.get("sent_keys", []))
        except Exception:
            pass
    return set()


def save_state(sent_keys: set):
    trimmed = list(sent_keys)[-2500:]
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"sent_keys": trimmed, "updated_ist": datetime.now(IST).isoformat()}, f)


def send_telegram_html_blocks(blocks: list[str]):
    if not blocks:
        return
    if not TG_BOT_TOKEN or not TG_CHAT_ID:
        print("[TG DRY-RUN]\n" + "\n\n".join(blocks))
        return

    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    chunks = []
    current = ""
    for block in blocks:
        if len(current) + len(block) + 2 > 3800:
            chunks.append(current)
            current = block
        else:
            current = (current + "\n\n" + block) if current else block
    if current:
        chunks.append(current)

    for idx, chunk in enumerate(chunks):
        try:
            resp = SESSION.post(
                url,
                json={
                    "chat_id": TG_CHAT_ID,
                    "text": chunk,
                    "parse_mode": "HTML",
                    "disable_web_page_preview": True,
                },
                timeout=10,
            )
            if resp.status_code != 200:
                print(f"Telegram HTTP {resp.status_code}: {resp.text[:200]}")
            if idx + 1 < len(chunks):
                time.sleep(0.5)
        except Exception as e:
            print(f"Telegram send error: {e}")


def format_price_compact(val: float, prefix: str) -> str:
    if val >= 10000:
        return f"{prefix}{val:,.0f}"
    return f"{prefix}{val:,.1f}"


def build_table_block(title: str, rows: list[dict], include_status_col: bool = False) -> str:
    """
    Renders a mobile-friendly monospace <pre> table + compact clickable Dhan/TV chart links.
    Each row dict keys: name, tf, hit_type, side, close, st, dist_pct, chart_url
    """
    if include_status_col:
        header = f"{'SYMBOL':<10} {'TF':<3} {'STG':<4} {'LTP':>8} {'ST':>8} {'DST%':>5}"
        sep = "-" * len(header)
        table_lines = [header, sep]
        for r in rows:
            sym = r["name"][:10]
            stg = ("T-" if r["hit_type"] == "TOUCHED" else "N-") + ("BL" if r["side"] == "Bull" else "BR")
            p_close = format_price_compact(r["close"], r["prefix"])
            p_st = format_price_compact(r["st"], r["prefix"])
            dst = f"{r['dist_pct']:.2f}"
            table_lines.append(f"{sym:<10} {r['tf']:<3} {stg:<4} {p_close:>8} {p_st:>8} {dst:>5}")
    else:
        header = f"{'SYMBOL':<11} {'TF':<3} {'SIDE':<4} {'LTP':>8} {'ST':>8} {'DST%':>5}"
        sep = "-" * len(header)
        table_lines = [header, sep]
        for r in rows:
            sym = r["name"][:11]
            p_close = format_price_compact(r["close"], r["prefix"])
            p_st = format_price_compact(r["st"], r["prefix"])
            dst = f"{r['dist_pct']:.2f}"
            table_lines.append(f"{sym:<11} {r['tf']:<3} {r['side']:<4} {p_close:>8} {p_st:>8} {dst:>5}")

    pre_html = f"<b>{html.escape(title)}</b>\n<pre>{html.escape(chr(10).join(table_lines))}</pre>"

    # Compact tappable chart links directly beneath the table (4 per line)
    link_items = [
        f'<a href="{html.escape(r["chart_url"], quote=True)}">{html.escape(r["name"])}({html.escape(r["tf"])})</a>'
        for r in rows
    ]
    grouped_links = [
        " • ".join(link_items[i:i + 4])
        for i in range(0, len(link_items), 4)
    ]
    links_html = "📊 <b>Charts:</b> " + "\n".join(grouped_links)
    return f"{pre_html}\n{links_html}"


def fetch_yahoo_ticker(ticker: str, host_idx: int):
    host = "query1.finance.yahoo.com" if host_idx % 2 == 0 else "query2.finance.yahoo.com"
    encoded = urllib.parse.quote(ticker)
    url = f"https://{host}/v8/finance/chart/{encoded}?range=1mo&interval=5m"
    for _ in range(2):
        try:
            r = SESSION.get(url, timeout=10)
            if r.status_code == 429:
                time.sleep(1.0)
                host = "query2.finance.yahoo.com" if host == "query1.finance.yahoo.com" else "query1.finance.yahoo.com"
                url = f"https://{host}/v8/finance/chart/{encoded}?range=1mo&interval=5m"
                continue
            if r.status_code != 200:
                return None
            js = r.json()
            res = js.get("chart", {}).get("result", [])
            if not res:
                return None
            ts = res[0].get("timestamp", [])
            q = res[0].get("indicators", {}).get("quote", [{}])[0]
            if not ts or "close" not in q:
                return None
            df = pd.DataFrame({
                "timestamp": pd.to_datetime(ts, unit="s", utc=True),
                "high": q["high"],
                "low": q["low"],
                "close": q["close"],
            }).dropna()
            if len(df) < 30:
                return None
            return df.set_index("timestamp")
        except Exception:
            time.sleep(0.5)
    return None


def fetch_5m_df(item: dict, host_idx: int):
    if item["type"] == "CRYPTO":
        endpoints = [
            f"https://data-api.binance.vision/api/v3/klines?symbol={item['binance']}&interval=5m&limit=300",
            f"https://api.binance.com/api/v3/klines?symbol={item['binance']}&interval=5m&limit=300",
        ]
        for ep in endpoints:
            try:
                r = SESSION.get(ep, timeout=8)
                if r.status_code == 200:
                    rows = r.json()
                    if isinstance(rows, list) and len(rows) > 30:
                        df = pd.DataFrame(rows, columns=[
                            "open_time", "open", "high", "low", "close", "vol",
                            "close_time", "qav", "trades", "tbbav", "tbqav", "ignore"
                        ])
                        df["timestamp"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
                        for col in ["high", "low", "close"]:
                            df[col] = df[col].astype(float)
                        return df[["timestamp", "high", "low", "close"]].set_index("timestamp")
            except Exception:
                continue
        return None

    tickers_to_try = [item["ticker"]] + item.get("fallbacks", [])
    for tk in tickers_to_try:
        df = fetch_yahoo_ticker(tk, host_idx)
        if df is not None:
            return df
    return None


def resample_ohlc(df_5m: pd.DataFrame, tf: str) -> pd.DataFrame:
    if tf == "5m":
        return df_5m
    rule_map = {"15m": "15min", "30m": "30min", "1h": "60min"}
    rule = rule_map.get(tf, "15min")
    # Anchor to 03:45 UTC (09:15 AM IST) so 15m/30m candles align with NSE & Dhan bars
    return df_5m.resample(rule, origin="1970-01-01 03:45:00+00:00").agg({
        "high": "max",
        "low": "min",
        "close": "last",
    }).dropna()


def compute_supertrend_series(df: pd.DataFrame, period: int, mult: float):
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    timestamps = df.index.astype("int64") // 10**9
    n = len(closes)
    if n < period + 2:
        return None

    tr = np.zeros(n)
    tr[0] = highs[0] - lows[0]
    for i in range(1, n):
        tr[i] = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )

    atr = np.zeros(n)
    atr[period - 1] = np.mean(tr[:period])
    for i in range(period, n):
        atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period

    upper = np.zeros(n)
    lower = np.zeros(n)
    direction = np.ones(n, dtype=int)
    st = np.zeros(n)

    for i in range(period - 1, n):
        hl2 = (highs[i] + lows[i]) / 2.0
        raw_u = hl2 + mult * atr[i]
        raw_l = hl2 - mult * atr[i]
        if i == period - 1:
            upper[i], lower[i], st[i] = raw_u, raw_l, raw_l
            continue
        upper[i] = raw_u if (raw_u < upper[i - 1] or closes[i - 1] > upper[i - 1]) else upper[i - 1]
        lower[i] = raw_l if (raw_l > lower[i - 1] or closes[i - 1] < lower[i - 1]) else lower[i - 1]

        if st[i - 1] == upper[i - 1]:
            direction[i] = 1 if closes[i] > upper[i] else -1
        else:
            direction[i] = -1 if closes[i] < lower[i] else 1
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
        return "NONE", "", dist_pct * 100.0
    else:
        if high >= (st_val - touch_buf) and close <= (st_val + touch_buf):
            return "TOUCHED", "Bear", dist_pct * 100.0
        if close < st_val and ((st_val - close) / st_val) <= nearby_tol:
            return "NEARBY", "Bear", dist_pct * 100.0
        return "NONE", "", dist_pct * 100.0


def run_scan():
    now_ist = datetime.now(IST)
    force_nse = os.getenv("FORCE_NSE_SCAN", "false").lower() == "true"
    nse_open = is_nse_market_open(now_ist) or force_nse

    watchlist = list(CRYPTO_ASSETS)
    if nse_open:
        watchlist.extend(FO_INDICES)
        for sym in ALL_NSE_FO_TICKERS:
            watchlist.append({"ticker": f"{sym}.NS", "name": sym, "type": "STOCK", "prefix": "₹"})

    print(f"[{now_ist.strftime('%Y-%m-%d %H:%M IST')}] Scanning {len(watchlist)} instruments...")

    sent_keys = load_state()
    index_rows = []
    crypto_rows = []
    stock_touched_rows = []
    stock_nearby_rows = []
    ok_count = 0

    for idx, item in enumerate(watchlist):
        df_5m = fetch_5m_df(item, idx)
        if df_5m is None:
            continue
        ok_count += 1

        is_priority = item["type"] in ("INDEX", "CRYPTO")
        touch_tol = INDEX_TOUCH_TOL_PCT if is_priority else STOCK_TOUCH_TOL_PCT
        nearby_tol = INDEX_NEARBY_TOL_PCT if is_priority else STOCK_NEARBY_TOL_PCT
        lookback = INDEX_CANDLE_LOOKBACK if is_priority else 1

        for tf in TIMEFRAMES:
            df_tf = resample_ohlc(df_5m, tf)
            series = compute_supertrend_series(df_tf, ST_PERIOD, ST_MULT)
            if series is None:
                continue

            st_arr, dir_arr, highs, lows, closes, ts_arr = series
            n_bars = len(closes)
            start_bar = max(ST_PERIOD, n_bars - lookback)

            for bar_i in range(n_bars - 1, start_bar - 1, -1):
                st_val = float(st_arr[bar_i])
                st_dir = int(dir_arr[bar_i])
                high = float(highs[bar_i])
                low = float(lows[bar_i])
                close = float(closes[bar_i])
                candle_ts = int(ts_arr[bar_i])

                hit_type, side_lbl, dist_pct = classify_candle(
                    high, low, close, st_val, st_dir, touch_tol, nearby_tol
                )

                if hit_type == "NONE":
                    continue

                if not is_priority and STOCK_ALERT_MODE == "TOUCHED_ONLY" and hit_type != "TOUCHED":
                    continue

                alert_key = f"{item['ticker']}_{tf}_{ST_PERIOD}_{ST_MULT}_{hit_type}_{candle_ts}"
                if alert_key not in sent_keys:
                    sent_keys.add(alert_key)
                    row_data = {
                        "name": item["name"],
                        "tf": tf,
                        "hit_type": hit_type,
                        "side": side_lbl,
                        "close": close,
                        "st": st_val,
                        "dist_pct": dist_pct,
                        "prefix": item["prefix"],
                        "chart_url": get_chart_link(item["name"], item["type"], tf),
                    }
                    if item["type"] == "INDEX":
                        index_rows.append(row_data)
                    elif item["type"] == "CRYPTO":
                        crypto_rows.append(row_data)
                    elif hit_type == "TOUCHED":
                        stock_touched_rows.append(row_data)
                    else:
                        stock_nearby_rows.append(row_data)

        if item["type"] == "STOCK" and (idx + 1) % 10 == 0:
            time.sleep(0.35)

    save_state(sent_keys)

    total_new = len(index_rows) + len(crypto_rows) + len(stock_touched_rows) + len(stock_nearby_rows)
    print(f"Completed: OK={ok_count}/{len(watchlist)} | New Matches={total_new}")

    if total_new > 0:
        rank_fn = lambda r: (0 if r["hit_type"] == "TOUCHED" else 1, r["dist_pct"])
        index_rows.sort(key=rank_fn)
        crypto_rows.sort(key=rank_fn)
        stock_touched_rows.sort(key=lambda r: r["dist_pct"])
        stock_nearby_rows.sort(key=lambda r: r["dist_pct"])

        blocks = [
            f'🔔 <b>Supertrend({ST_PERIOD},{int(ST_MULT)}) Alert</b> • <code>{now_ist.strftime("%I:%M %p IST")}</code> • <a href="https://tv.dhan.co/">Open Dhan</a>'
        ]

        if index_rows:
            blocks.append(build_table_block(f"📊 INDICES TABLE ({len(index_rows)}) [T=Touch, N=Near]", index_rows, include_status_col=True))
        if crypto_rows:
            blocks.append(build_table_block(f"₿ CRYPTO TABLE ({len(crypto_rows)}) [T=Touch, N=Near]", crypto_rows, include_status_col=True))
        if stock_touched_rows:
            blocks.append(build_table_block(f"🎯 F&O STOCKS TOUCHED TABLE ({len(stock_touched_rows)}) ≤{STOCK_TOUCH_TOL_PCT}%", stock_touched_rows, include_status_col=False))
        if stock_nearby_rows:
      