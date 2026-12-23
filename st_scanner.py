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
    "PR
