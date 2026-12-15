import streamlit as st
import pandas as pd
import numpy as np

st.set_page_config(page_title="IQ Option Binary Signal Robot", page_icon="📈")
st.title("IQ Option Binary Signal Robot")
st.caption("1-minute candles | 1-minute binary expiry | CALL / PUT / WAIT")
st.warning("Demo/CSV analysis only. No IQ Option connection, live quotes, automatic scanning or trade execution.")

with st.sidebar:
    asset=st.text_input("Asset", "EUR/USD")
    st.write("Timeframe: 1 minute")
    st.write("Binary expiry: 1 minute")
    source=st.radio("Candle source", ["Simulated demo candles","Upload OHLC CSV"])

def demo(n=240):
    rng=np.random.default_rng(12)
    close=1.08+np.cumsum(rng.normal(0,0.00035,n))
    op=np.r_[close[0],close[:-1]]
    return pd.DataFrame({"open":op,"high":np.maximum(op,close)+0.00015,"low":np.minimum(op,close)-0.00015,"close":close})

if source=="Upload OHLC CSV":
    f=st.file_uploader("Upload CSV with open, high, low, close columns",type=["csv"])
    if f is None: st.info("Choose a CSV file."); st.stop()
    df=pd.read_csv(f); df.columns=[str(x).strip().lower() for x in df.columns]
    if not {"open","high","low","close"}.issubset(df.columns): st.error("CSV needs open, high, low, close columns."); st.stop()
    df=df[["open","high","low","close"]]
else: df=demo()
for col in ["open","high","low","close"]: df[col]=pd.to_numeric(df[col],errors="coerce")
df=df.dropna().reset_index(drop=True)
if len(df)<60: st.error("At least 60 valid candles are recommended."); st.stop()
c=df.close
ema=lambda s,n:s.ewm(span=n,adjust=False).mean()
delta=c.diff(); gain=delta.clip(lower=0).ewm(alpha=1/14,adjust=False).mean(); loss=(-delta.clip(upper=0)).ewm(alpha=1/14,adjust=False).mean()
df["ema9"]=ema(c,9); df["ema21"]=ema(c,21); df["rsi"]= (100-100/(1+(gain/loss.replace(0,np.nan)))).fillna(50)
macd=ema(c,12)-ema(c,26); df["macd_hist"]=macd-ema(macd,9)
df["bb_mid"]=c.rolling(20).mean(); sd=c.rolling(20).std(); df["bb_up"]=df.bb_mid+2*sd; df["bb_low"]=df.bb_mid-2*sd
ha_c=(df.open+df.high+df.low+df.close)/4
ha_o=pd.Series(index=df.index,dtype=float); ha_o.iloc[0]=(df.open.iloc[0]+df.close.iloc[0])/2
for i in range(1,len(df)): ha_o.iloc[i]=(ha_o.iloc[i-1]+ha_c.iloc[i-1])/2
df["ha_o"]=ha_o; df["ha_c"]=ha_c
# Generate at the penultimate completed candle; last candle represents the next 1-minute expiry close.
i=len(df)-2; s=df.iloc[i]; exp=df.iloc[-1]; w=df.iloc[max(0,i-19):i+1]
support=w.low.min(); resistance=w.high.max()
checks={
"EMA":1 if s.ema9>s.ema21 else -1,
"RSI":1 if 52<s.rsi<70 else (-1 if 30<s.rsi<48 else 0),
"MACD":1 if s.macd_hist>0 else -1,
"Heikin Ashi":1 if s.ha_c>s.ha_o else -1,
"Support/Resistance":1 if (s.close-support)<(resistance-s.close) else -1,
"Bollinger Bands":1 if s.close>s.bb_mid else -1}
score=sum(checks.values())
signal="CALL" if score>=4 else ("PUT" if score<=-4 else "WAIT")
st.subheader(f"{asset} | 1-minute expiry")
a,b,c1,d=st.columns(4); a.metric("Signal",signal); b.metric("Score",f"{score:+d}/6"); c1.metric("RSI",f"{s.rsi:.1f}"); d.metric("Signal close",f"{s.close:.5f}")
st.write("### Indicator checks")
for name,v in checks.items(): st.write(f"**{name}:** "+("Bullish" if v==1 else ("Bearish" if v==-1 else "Neutral")))
st.write("### Hypothetical 1-minute expiry check")
st.write(f"Signal candle close: `{s.close:.5f}`")
st.write(f"Following candle close: `{exp.close:.5f}`")
if signal=="CALL": result="WIN" if exp.close>s.close else ("LOSS" if exp.close<s.close else "TIE")
elif signal=="PUT": result="WIN" if exp.close<s.close else ("LOSS" if exp.close>s.close else "TIE")
else: result="NOT TRADED"
st.metric("Historical/demo direction result",result)
st.caption("Close-to-close illustration only; excludes payout, spreads, execution delay, ties/refunds and IQ Option quote differences. Not a prediction.")
st.line_chart(df.tail(80)[["close","ema9","ema21","bb_mid","bb_up","bb_low"]])
st.write(f"Estimated support: {support:.5f} | Resistance: {resistance:.5f}")
st.info("Only use completed 1-minute candles. Confirm the asset and quote on IQ Option. Never treat a signal as guaranteed; practise on demo.")
