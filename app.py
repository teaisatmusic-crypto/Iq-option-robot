import streamlit as st
import pandas as pd
import numpy as np
import requests
from datetime import datetime, timedelta, timezone
from streamlit_autorefresh import st_autorefresh

API_BASE = "https://api.marketapi.app/v1"
SYMBOL = "EURUSD"
POLL_MS = 10000  # one latest-price request every 10 seconds

st.set_page_config(page_title="EUR/USD Live Signal Monitor", page_icon="📈", layout="wide")
st.title("EUR/USD Live Signal Monitor")
st.caption("EUR/USD | M1 candles | 1-minute signal horizon | CALL / PUT / WAIT")
st.warning(
    "External MarketAPI prices only. This is not connected to IQ Option, does not place trades, "
    "and its quotes may differ from IQ Option (especially OTC). Signals are not guaranteed."
)

def api_headers():
    try:
        key = st.secrets["MARKETAPI_API_KEY"]
    except Exception:
        key = ""
    if not key:
        st.error("MarketAPI key not found. Add MARKETAPI_API_KEY in Streamlit app Secrets.")
        st.stop()
    return {"Authorization": f"Bearer {key}", "Accept": "application/json"}

def api_get(path, params, timeout=12):
    response = requests.get(
        f"{API_BASE}{path}",
        headers=api_headers(),
        params=params,
        timeout=timeout,
    )
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except Exception:
            detail = response.text
        raise RuntimeError(f"MarketAPI error {response.status_code}: {detail}")
    return response.json()

def bootstrap_bars():
    now = datetime.now(timezone.utc)
    start = now - timedelta(hours=3)
    payload = api_get(
        "/bars",
        {
            "symbol": SYMBOL,
            "timeframe": "M1",
            "from": start.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "to": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "limit": 250,
        },
    )
    rows = payload.get("data", [])
    if not rows:
        raise RuntimeError("MarketAPI returned no EURUSD M1 candles.")
    frame = pd.DataFrame(rows)
    needed = {"time", "open", "high", "low", "close"}
    if not needed.issubset(frame.columns):
        raise RuntimeError("Unexpected candle response: missing time/open/high/low/close.")
    frame["time"] = pd.to_datetime(frame["time"], utc=True, errors="coerce")
    for col in ["open", "high", "low", "close"]:
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame = frame.dropna(subset=["time", "open", "high", "low", "close"])
    # Only completed historical candles are used as the indicator warm-up.
    if "complete" in frame.columns:
        frame = frame[frame["complete"].fillna(False).astype(bool)]
    frame = frame.sort_values("time").drop_duplicates("time", keep="last")
    frame = frame[["time", "open", "high", "low", "close"]].tail(240).reset_index(drop=True)
    if len(frame) < 60:
        raise RuntimeError(f"Only {len(frame)} completed M1 candles received; at least 60 are needed.")
    return frame

def get_live_quote():
    payload = api_get("/prices/latest", {"symbols": SYMBOL, "require_live": "true"})
    rows = payload.get("data", [])
    if not rows:
        not_live = payload.get("not_live", [])
        if not_live:
            status = not_live[0].get("status", "NOT LIVE")
            raise RuntimeError(f"EURUSD is not currently LIVE ({status}). No signal will be shown.")
        raise RuntimeError("No LIVE EURUSD quote was returned.")
    q = rows[0]
    if q.get("status") != "LIVE":
        raise RuntimeError(f"Quote status is {q.get('status', 'UNKNOWN')}; no signal will be shown.")
    bid = float(q["bid"])
    ask = float(q["ask"])
    quote_time = pd.to_datetime(q["time"], utc=True, errors="coerce")
    if pd.isna(quote_time):
        raise RuntimeError("The live quote has no valid timestamp.")
    age = (pd.Timestamp.now(tz="UTC") - quote_time).total_seconds()
    if age > 30 or age < -5:
        raise RuntimeError(f"Quote timestamp is not fresh ({age:.1f} seconds old). No signal will be shown.")
    return (bid + ask) / 2, bid, ask, quote_time, age

def update_live_candle(history, price, quote_time):
    minute = quote_time.floor("min")
    frame = history.copy()
    if len(frame) and frame["time"].iloc[-1] == minute:
        idx = frame.index[-1]
        frame.loc[idx, "high"] = max(float(frame.loc[idx, "high"]), price)
        frame.loc[idx, "low"] = min(float(frame.loc[idx, "low"]), price)
        frame.loc[idx, "close"] = price
    elif len(frame) and frame["time"].iloc[-1] > minute:
        # Late/out-of-order quote: do not rewrite older candles.
        return frame
    else:
        frame = pd.concat(
            [
                frame,
                pd.DataFrame([{
                    "time": minute,
                    "open": price,
                    "high": price,
                    "low": price,
                    "close": price,
                }]),
            ],
            ignore_index=True,
        )
    return frame.tail(240).reset_index(drop=True)

def add_indicators(frame):
    df = frame.copy()
    c = df["close"]
    ema = lambda series, n: series.ewm(span=n, adjust=False).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = (100 - 100 / (1 + rs)).fillna(50)
    df["ema9"] = ema(c, 9)
    df["ema21"] = ema(c, 21)
    macd = ema(c, 12) - ema(c, 26)
    df["macd_hist"] = macd - ema(macd, 9)
    df["bb_mid"] = c.rolling(20).mean()
    sd = c.rolling(20).std()
    df["bb_up"] = df["bb_mid"] + 2 * sd
    df["bb_low"] = df["bb_mid"] - 2 * sd
    ha_c = (df["open"] + df["high"] + df["low"] + df["close"]) / 4
    ha_o = pd.Series(index=df.index, dtype=float)
    ha_o.iloc[0] = (df["open"].iloc[0] + df["close"].iloc[0]) / 2
    for i in range(1, len(df)):
        ha_o.iloc[i] = (ha_o.iloc[i-1] + ha_c.iloc[i-1]) / 2
    df["ha_o"] = ha_o
    df["ha_c"] = ha_c
    return df

def make_signal(df):
    # The newest row is the forming candle. Signal is calculated from the
    # previous, completed candle only.
    if len(df) < 60:
        return None
    i = len(df) - 2
    s = df.iloc[i]
    window = df.iloc[max(0, i-19):i+1]
    support = float(window["low"].min())
    resistance = float(window["high"].max())
    checks = {
        "EMA": 1 if s.ema9 > s.ema21 else -1,
        "RSI": 1 if 52 < s.rsi < 70 else (-1 if 30 < s.rsi < 48 else 0),
        "MACD": 1 if s.macd_hist > 0 else -1,
        "Heikin Ashi": 1 if s.ha_c > s.ha_o else -1,
        "Support/Resistance": 1 if (s.close-support) < (resistance-s.close) else -1,
        "Bollinger Bands": 1 if s.close > s.bb_mid else -1,
    }
    score = sum(checks.values())
    signal = "CALL" if score >= 4 else ("PUT" if score <= -4 else "WAIT")
    return {
        "signal": signal,
        "score": score,
        "rsi": float(s.rsi),
        "close": float(s.close),
        "time": s.time,
        "checks": checks,
        "support": support,
        "resistance": resistance,
    }

# Refreshing this page requests one latest EURUSD quote every 10 seconds.
st_autorefresh(interval=POLL_MS, key="eurusd_live_refresh")

if "eurusd_history" not in st.session_state:
    try:
        with st.spinner("Loading recent EUR/USD one-minute candles..."):
            st.session_state.eurusd_history = bootstrap_bars()
        st.session_state.eurusd_last_error = None
    except Exception as exc:
        st.session_state.eurusd_last_error = str(exc)

try:
    if st.session_state.get("eurusd_history") is None:
        raise RuntimeError(st.session_state.get("eurusd_last_error", "Could not load M1 candles."))
    price, bid, ask, quote_time, age = get_live_quote()
    st.session_state.eurusd_history = update_live_candle(
        st.session_state.eurusd_history, price, quote_time
    )
    st.session_state.eurusd_last_error = None
    st.session_state.eurusd_last_quote_time = quote_time
    st.session_state.eurusd_last_price = price
except Exception as exc:
    st.session_state.eurusd_last_error = str(exc)

history = st.session_state.get("eurusd_history")
if history is None:
    st.error(st.session_state.get("eurusd_last_error", "Live data unavailable."))
    st.stop()

if st.session_state.get("eurusd_last_error"):
    st.error(st.session_state.eurusd_last_error)
    st.warning("Signals are disabled until a fresh LIVE quote is received.")
    st.stop()

last_quote_time = st.session_state.eurusd_last_quote_time
st.success(f"LIVE EUR/USD quote · {last_quote_time.strftime('%Y-%m-%d %H:%M:%S UTC')} · refresh every 10 seconds")
left, mid, right = st.columns(3)
left.metric("Mid price", f"{price:.5f}")
mid.metric("Bid / Ask", f"{bid:.5f} / {ask:.5f}")
right.metric("Quote age", f"{age:.1f} sec")

df = add_indicators(history)
result = make_signal(df)
if result is None:
    st.info("Collecting enough completed M1 candles before signals can be calculated.")
    st.stop()

st.subheader("EUR/USD | 1-minute signal horizon")
a, b, c, d = st.columns(4)
a.metric("Signal", result["signal"])
b.metric("Score", f'{result["score"]:+d}/6')
c.metric("RSI", f'{result["rsi"]:.1f}')
d.metric("Completed candle", result["time"].strftime("%H:%M UTC"))

st.write("### Indicator checks")
for name, value in result["checks"].items():
    st.write(f"**{name}:** " + ("Bullish" if value == 1 else ("Bearish" if value == -1 else "Neutral")))

st.write(f"**Estimated support:** {result['support']:.5f} · **Resistance:** {result['resistance']:.5f}")
st.line_chart(df.tail(80).set_index("time")[["close", "ema9", "ema21", "bb_mid", "bb_up", "bb_low"]])

st.caption(
    "Signals use the last completed M1 candle. The current candle is still forming. "
    "The live candle is assembled from periodic bid/ask midpoint snapshots, not every market tick. "
    "A 10-second refresh can delay a new signal by up to about 10 seconds."
)
st.info(
    "This feed is not the IQ Option quote feed. Confirm EUR/USD availability and the exact quote on IQ Option. "
    "Do not use this as a guaranteed entry or invest money you cannot afford to lose."
)
