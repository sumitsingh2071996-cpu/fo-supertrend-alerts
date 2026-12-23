import os, json, time, html, urllib.parse
from datetime import datetime, timezone, timedelta
import requests
import pandas as pd
import numpy as np

ST_PERIOD = int(os.getenv("ST_PERIOD", "10"))
ST_MULT = float(os.getenv("ST_MULT", "3.0"))
STOCK_TOUCH_TOL_PCT = float(os.getenv("TOUCH_TOL_PCT", "0.08"))
STOCK_NEARBY_TOL_PCT = float(os.getenv("NEARBY_TOL_PCT", "0.35"))
STOCK_ALERT_MODE = os.getenv("ALERT_MODE", "TOUCHED_ONLY").strip().upper()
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

ALL_NSE_FO_TICKERS = (
    "360ONE,ABB,ABCAPITAL,ABFRL,ACC,ADANIENSOL,ADANIENT,ADANIGREEN,ADANIPORTS,ALKEM,AMBER,AMBUJACEM,"
    "ANGELONE,APLAPOLLO,APOLLOHOSP,APOLLOTYRE,ASHOKLEY,ASIANPAINT,ASTRAL,ATGL,AUBANK,AUROPHARMA,"
    "AXISBANK,BAJAJ-AUTO,BAJAJFINSV,BAJFINANCE,BALKRISIND,BANDHANBNK,BANKBARODA,BANKINDIA,BDL,BEL,"
    "BHARATFORG,BHARTIARTL,BHEL,BIOCON,BLUESTARCO,BOSCHLTD,BPCL,BRITANNIA,BSE,BSOFT,CAMS,CANBK,"
    "CANFINHOME,CDSL,CESC,CGPOWER,CHAMBLFERT,CHOLAFIN,CIPLA,COALINDIA,COFORGE,COLPAL,CONCOR,"
    "COROMANDEL,CROMPTON,CUB,CUMMINSIND,CYIENT,DABUR,DALBHARAT,DATAPATTNS,DEEPAKNTR,DELHIVERY,"
    "DIVISLAB,DIXON,DLF,DMART,DRREDDY,EICHERMOT,ESCORTS,ETERNAL,EXIDEIND,FEDERALBNK,FORTIS,GAIL,"
    "GLENMARK,GMRAIRPORT,GNFC,GODREJCP,GODREJPROP,GRANULES,GRASIM,GUJGASLTD,HAL,HAVELLS,HCLTECH,"
    "HDFCAMC,HDFCBANK,HDFCLIFE,HEROMOTOCO,HFCL,HIND
