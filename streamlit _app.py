import streamlit as st
import pandas as pd
import numpy as np
import requests

st.set_page_config(page_title="Aurum — Gold Signal Bot", page_icon="💛", layout="centered")

CONFIG = {
    "symbol": "GC=F",
    "daily_period": "1y",
    "h1_period": "60d",
    "swing_left": 2,
    "swing_right": 2,
    "min_lower_highs": 2,
    "aggressive_candles": 3,
    "aggressive_move_pct": 50,
    "account_balance": 1000,
    "risk_pct": 10,
}

def _fetch(interval, range_):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{CONFIG['symbol']}?interval={interval}&range={range_}"
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=20).json()
    res = r["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "Open": q["open"], "High": q["high"], "Low": q["low"], "Close": q["close"], "Volume": q["volume"]
    }, index=pd.to_datetime(ts, unit="s", utc=True))
    return df.dropna()

@st.cache_data(ttl=300)
def get_data():
    daily = _fetch("1d", "1y")
    h1 = _fetch("60m", "60d")
    h4 = h1.resample("4h").agg({
        "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"
    }).dropna()
    return {"DAILY": daily, "4H": h4, "1H": h1}

def find_swings(df, left=2, right=2):
    swings = []
    highs = df["High"].values
    lows = df["Low"].values
    for i in range(left, len(df) - right):
        win_h = highs[i-left:i+right+1]
        win_l = lows[i-left:i+right+1]
        if highs[i] == win_h.max() and (win_h == highs[i]).sum() == 1:
            swings.append({"position": i, "time": df.index[i], "type": "HIGH", "price": float(highs[i])})
        if lows[i] == win_l.min() and (win_l == lows[i]).sum() == 1:
            swings.append({"position": i, "time": df.index[i], "type": "LOW", "price": float(lows[i])})
    swings.sort(key=lambda x: x["position"])
    clean = []
    for s in swings:
        if clean and clean[-1]["type"] == s["type"]:
            continue
        clean.append(s)
    return clean

def daily_bias(swings):
    highs = [s for s in swings if s["type"] == "HIGH"]
    lows = [s for s in swings if s["type"] == "LOW"]
    if len(highs) < 2 or len(lows) < 2:
        return "UNCLEAR"
    hh = highs[-1]["price"] > highs[-2]["price"]
    hl = lows[-1]["price"] > lows[-2]["price"]
    lh = highs[-1]["price"] < highs[-2]["price"]
    ll = lows[-1]["price"] < lows[-2]["price"]
    if hh and hl: return "BULLISH"
    if lh and ll: return "BEARISH"
    return "SIDEWAYS"

def h4_indication(swings, bias):
    highs = [s for s in swings if s["type"] == "HIGH"]
    lows = [s for s in swings if s["type"] == "LOW"]
    if bias == "BEARISH" and len(highs) >= 2 and highs[-1]["price"] < highs[-2]["price"]:
        return {"level": highs[-1]["price"], "position": highs[-1]["position"], "direction": "BEARISH"}
    if bias == "BULLISH" and len(lows) >= 2 and lows[-1]["price"] > lows[-2]["price"]:
        return {"level": lows[-1]["price"], "position": lows[-1]["position"], "direction": "BULLISH"}
    return None

def is_aggressive(df):
    if len(df) < CONFIG["aggressive_candles"]:
        return {"flag": False, "move_pct": 0.0, "direction": None}
    last = df.tail(CONFIG["aggressive_candles"])
    bodies = (last["Close"] - last["Open"]).abs()
    ranges = (last["High"] - last["Low"]).replace(0, np.nan)
    clean = (bodies / ranges) > 0.6
    same_dir = (last["Close"] > last["Open"]).all() or (last["Close"] < last["Open"]).all()
    total_move = abs(last["Close"].iloc[-1] - last["Open"].iloc[0])
    total_range = last["High"].max() - last["Low"].min()
    move_pct = float(total_move / total_range * 100) if total_range > 0 else 0.0
    direction = "BULLISH" if (last["Close"] > last["Open"]).all() else "BEARISH"
    return {
        "flag": bool(clean.all() and same_dir and move_pct >= CONFIG["aggressive_move_pct"]),
        "move_pct": round(move_pct, 1),
        "direction": direction,
    }

def h1_continuation(swings, indication, bias):
    if not indication:
        return None
    highs = [s for s in swings if s["type"] == "HIGH"]
    lows = [s for s in swings if s["type"] == "LOW"]
    if indication["direction"] == "BEARISH":
        lower_highs = sum(1 for i in range(1, len(highs)) if highs[i]["price"] < highs[i-1]["price"])
        if lower_highs >= CONFIG["min_lower_highs"]:
            return {"signal": "SELL", "sl": highs[-1]["price"] * 1.001}
    else:
        higher_lows = sum(1 for i in range(1, len(lows)) if lows[i]["price"] > lows[i-1]["price"])
        if higher_lows >= CONFIG["min_lower_highs"]:
            return {"signal": "BUY", "sl": lows[-1]["price"] * 0.999}
    return None

def calculate_lot_size(account_balance, risk_pct, entry, sl):
    risk_amount = account_balance * (risk_pct / 100)
    sl_distance = abs(entry - sl)
    if sl_distance == 0:
        return 0.0
    return round(risk_amount / (sl_distance * 100), 2)

# ---------- UI ----------
st.title("💛 Aurum")
st.caption("XAUUSD ICC Signal Bot")

balance = st.number_input("Account Balance ($)", value=1000, step=100)
risk = st.slider("Risk %", 1, 25, 10)

data = get_data()
d_swings = find_swings(data["DAILY"])
h4_swings = find_swings(data["4H"])
h1_swings = find_swings(data["1H"])

bias = daily_bias(d_swings)
indication = h4_indication(h4_swings, bias)
continuation = h1_continuation(h1_swings, indication, bias)
aggressive = is_aggressive(data["4H"])

col1, col2 = st.columns(2)
col1.metric("Daily Bias", bias)
col2.metric("Signal", continuation["signal"] if continuation else "WAIT")

st.subheader("4H Indication")
st.write(indication if indication else "None")

st.subheader("Aggressive Override (report-only)")
st.write(aggressive)

if continuation:
    entry = float(data["1H"]["Close"].iloc[-1])
    lot = calculate_lot_size(balance, risk, entry, continuation["sl"])
    st.success(f"Entry: {entry:.2f} | SL: {continuation['sl']:.2f} | Lot: {lot}")
else:
    st.info("No setup right now — waiting ⏳")

st.caption("Live execution: OFF 🔒")
