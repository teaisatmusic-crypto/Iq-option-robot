import streamlit as st
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone

st.set_page_config(page_title="IQ Option AI Signal Robot", page_icon="📈", layout="wide")

st.title("📈 IQ Option AI Signal Robot")
st.caption("1-minute scalping • Manual confirmation • Demo / CSV candle analysis")
st.warning(
    "Signal assistant only — it does not connect to IQ Option, fetch IQ Option quotes, "
    "or place trades. Use demo data or upload OHLC candles from a source you are authorised to use."
)

# ---------- Indicators ----------
def heikin_ashi(df):
    ha = pd.DataFrame(index=df.index)
    ha["ha_close"] = (df["open"] + df["high"] + df["low"] + df["close"]) / 4
    ha_open = np.zeros(len(df))
    if len(df):
        ha_open[0] = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
        for i in range(1, len(df)):
            ha_open[i] = (ha_open[i-1] + ha["ha_close"].iloc[i-1]) / 2
    ha["ha_open"] = ha_open
    ha["ha_high"] = pd.concat([df["high"], ha["ha_open"], ha["ha_close"]], axis=1).max(axis=1)
    ha["ha_low"] = pd.concat([df["low"], ha["ha_open"], ha["ha_close"]], axis=1).min(axis=1)
    return ha

def calculate(df):
    d = df.copy().reset_index(drop=True)
    d["ema9"] = d["close"].ewm(span=9, adjust=False).mean()
    d["ema21"] = d["close"].ewm(span=21, adjust=False).mean()

    delta = d["close"].diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    d["rsi"] = (100 - (100 / (1 + rs))).fillna(50)

    fast = d["close"].ewm(span=12, adjust=False).mean()
    slow = d["close"].ewm(span=26, adjust=False).mean()
    d["macd"] = fast - slow
    d["macd_signal"] = d["macd"].ewm(span=9, adjust=False).mean()
    d["macd_hist"] = d["macd"] - d["macd_signal"]

    d["bb_mid"] = d["close"].rolling(20).mean()
    bb_std = d["close"].rolling(20).std()
    d["bb_upper"] = d["bb_mid"] + 2 * bb_std
    d["bb_lower"] = d["bb_mid"] - 2 * bb_std

    ha = heikin_ashi(d)
    d = pd.concat([d, ha], axis=1)

    # Recent rolling support/resistance zones (approximate, not guaranteed levels)
    d["support"] = d["low"].rolling(20).min()
    d["resistance"] = d["high"].rolling(20).max()
    return d

def make_demo(n=240, seed=17):
    rng = np.random.default_rng(seed)
    # Synthetic one-minute candles, deliberately labelled as simulated.
    start = datetime.now(timezone.utc).replace(second=0, microsecond=0) - timedelta(minutes=n)
    drift = np.sin(np.linspace(0, 10, n)) * 0.00008 + 0.00001
    changes = rng.normal(drift, 0.00045, n)
    close = 1.085 + np.cumsum(changes)
    open_ = np.r_[close[0], close[:-1]]
    spread = rng.uniform(0.00008, 0.00035, n)
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    return pd.DataFrame({
        "time": [start + timedelta(minutes=i) for i in range(n)],
        "open": open_, "high": high, "low": low, "close": close
    })

def validate_upload(frame):
    frame = frame.copy()
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    aliases = {"date":"time", "datetime":"time", "timestamp":"time",
               "o":"open", "h":"high", "l":"low", "c":"close"}
    frame = frame.rename(columns=aliases)
    needed = ["open", "high", "low", "close"]
    missing = [c for c in needed if c not in frame.columns]
    if missing:
        raise ValueError("CSV must contain open, high, low, close columns. Missing: " + ", ".join(missing))
    for c in needed:
        frame[c] = pd.to_numeric(frame[c], errors="coerce")
    frame = frame.dropna(subset=needed)
    if "time" not in frame.columns:
        frame["time"] = range(len(frame))
    return frame.tail(1000).reset_index(drop=True)

def get_signal(row):
    votes = []
    reasons = []

    # EMA trend
    if row["ema9"] > row["ema21"]:
        votes.append(1); reasons.append("EMA 9 above EMA 21: bullish trend")
    elif row["ema9"] < row["ema21"]:
        votes.append(-1); reasons.append("EMA 9 below EMA 21: bearish trend")
    else:
        votes.append(0); reasons.append("EMA trend is neutral")

    # RSI momentum, avoiding extreme chase entries
    if 50 < row["rsi"] < 70:
        votes.append(1); reasons.append(f"RSI {row['rsi']:.1f}: positive momentum")
    elif 30 < row["rsi"] < 50:
        votes.append(-1); reasons.append(f"RSI {row['rsi']:.1f}: negative momentum")
    else:
        votes.append(0); reasons.append(f"RSI {row['rsi']:.1f}: neutral / extreme zone")

    # MACD
    if row["macd"] > row["macd_signal"] and row["macd_hist"] > 0:
        votes.append(1); reasons.append("MACD above signal: bullish momentum")
    elif row["macd"] < row["macd_signal"] and row["macd_hist"] < 0:
        votes.append(-1); reasons.append("MACD below signal: bearish momentum")
    else:
        votes.append(0); reasons.append("MACD has no clear directional confirmation")

    # Heikin Ashi candle direction
    if row["ha_close"] > row["ha_open"]:
        votes.append(1); reasons.append("Heikin Ashi candle is bullish")
    elif row["ha_close"] < row["ha_open"]:
        votes.append(-1); reasons.append("Heikin Ashi candle is bearish")
    else:
        votes.append(0); reasons.append("Heikin Ashi is neutral")

    # Bollinger: use midline trend confirmation, avoid simplistic band-touch entries
    if pd.notna(row["bb_mid"]) and row["close"] > row["bb_mid"]:
        votes.append(1); reasons.append("Price above Bollinger midline")
    elif pd.notna(row["bb_mid"]) and row["close"] < row["bb_mid"]:
        votes.append(-1); reasons.append("Price below Bollinger midline")
    else:
        votes.append(0); reasons.append("Bollinger position is neutral")

    # S/R proximity filter
    support = row["support"]
    resistance = row["resistance"]
    near_support = pd.notna(support) and (row["close"] - support) <= max(row["close"] * 0.0005, 1e-9)
    near_resistance = pd.notna(resistance) and (resistance - row["close"]) <= max(row["close"] * 0.0005, 1e-9)
    if near_resistance:
        votes.append(-1); reasons.append("Near recent resistance: caution for BUY")
    elif near_support:
        votes.append(1); reasons.append("Near recent support: caution for SELL")
    else:
        votes.append(0); reasons.append("No close support/resistance interaction")

    score = int(sum(votes))
    if score >= 4:
        signal = "BUY"
    elif score <= -4:
        signal = "SELL"
    else:
        signal = "WAIT"
    confidence = round(abs(score) / len(votes) * 100)
    return signal, score, confidence, reasons, votes

# ---------- Sidebar ----------
st.sidebar.header("Robot settings")
st.sidebar.write("**Style:** Scalping")
st.sidebar.write("**Universe:** All available assets (choose the asset represented by your uploaded file)")
st.sidebar.write("**Timeframe:** 1 minute")
st.sidebar.write("**Mode:** Live signals for manual confirmation")
asset = st.sidebar.text_input("Asset name", value="EUR/USD")
source = st.sidebar.radio("Candle source", ["Simulated demo candles", "Upload OHLC CSV"], index=0)
uploaded = None
if source == "Upload OHLC CSV":
    uploaded = st.sidebar.file_uploader("Upload 1-minute candles (.csv)", type=["csv"])

st.sidebar.markdown("---")
st.sidebar.caption("Indicators enabled: EMA • RSI • MACD • Heikin Ashi • Support/Resistance • Bollinger Bands")
st.sidebar.caption("Minimum history recommended: 60 candles; 100–200+ is better.")

if source == "Upload OHLC CSV":
    if uploaded is None:
        st.info("Upload a CSV containing open, high, low and close columns. A time column is optional.")
        st.stop()
    try:
        raw = validate_upload(pd.read_csv(uploaded))
        data_label = "Uploaded candles"
    except Exception as e:
        st.error(str(e))
        st.stop()
else:
    raw = make_demo()
    data_label = "SIMULATED DEMO DATA — not live market prices"

if len(raw) < 35:
    st.error("Please provide at least 35 candles; 60 or more is recommended.")
    st.stop()

df = calculate(raw)
latest = df.iloc[-1]
signal, score, confidence, reasons, votes = get_signal(latest)

st.subheader(f"{asset} • 1-minute scalping")
st.caption(data_label + " • Signals are calculated from the latest candle in the file.")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Signal", signal)
c2.metric("Agreement score", f"{score:+d} / 6")
c3.metric("Indicator agreement", f"{confidence}%")
c4.metric("Latest close", f"{latest['close']:.5f}")

if signal == "BUY":
    st.success("BUY setup detected — review the chart and confirm manually.")
elif signal == "SELL":
    st.error("SELL setup detected — review the chart and confirm manually.")
else:
    st.info("WAIT — indicator agreement is not strong enough.")

st.markdown("### Why the robot produced this signal")
for reason, vote in zip(reasons, votes):
    prefix = "Bullish" if vote > 0 else ("Bearish" if vote < 0 else "Neutral")
    st.write(f"- **{prefix}:** {reason}")

st.markdown("### Indicator readings")
metrics = st.columns(4)
metrics[0].metric("EMA 9", f"{latest['ema9']:.5f}")
metrics[1].metric("EMA 21", f"{latest['ema21']:.5f}")
metrics[2].metric("RSI (14)", f"{latest['rsi']:.1f}")
metrics[3].metric("MACD histogram", f"{latest['macd_hist']:.6f}")

metrics2 = st.columns(4)
metrics2[0].metric("Bollinger upper", "—" if pd.isna(latest["bb_upper"]) else f"{latest['bb_upper']:.5f}")
metrics2[1].metric("Bollinger mid", "—" if pd.isna(latest["bb_mid"]) else f"{latest['bb_mid']:.5f}")
metrics2[2].metric("Bollinger lower", "—" if pd.isna(latest["bb_lower"]) else f"{latest['bb_lower']:.5f}")
metrics2[3].metric("Recent support", "—" if pd.isna(latest["support"]) else f"{latest['support']:.5f}")

st.markdown("### Recent candles and moving averages")
chart = df.tail(120).copy()
st.line_chart(chart.set_index("time")[["close", "ema9", "ema21", "bb_mid"]], height=320)

st.markdown("### Signal history")
history = []
for i in range(max(34, len(df)-100), len(df)):
    r = df.iloc[i]
    s, sc, conf, _, _ = get_signal(r)
    history.append({"Candle": str(raw.iloc[i]["time"]), "Close": round(float(r["close"]), 6),
                    "Signal": s, "Score": sc, "Agreement %": conf})
hist = pd.DataFrame(history)
st.dataframe(hist.tail(30), use_container_width=True, hide_index=True)

csv = hist.to_csv(index=False).encode("utf-8")
st.download_button("Download signal history (CSV)", csv, file_name="iq_option_signal_history.csv", mime="text/csv")

st.markdown("---")
st.subheader("How to interpret it")
st.write(
    "The robot combines six directional checks. BUY requires a score of at least +4; "
    "SELL requires -4 or lower; otherwise it says WAIT. This is a transparent rule-based "
    "demo, not a trained predictive AI model. A high agreement score is not a probability "
    "of winning and does not guarantee a profitable trade."
)
st.caption("Always test on a demo account first. One-minute/binary-options trading is highly risky; avoid martingale and never risk money you cannot afford to lose.")
