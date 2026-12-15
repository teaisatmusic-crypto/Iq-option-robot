# IQ Option AI Signal Robot — Demo

## What it does
- Analyses 1-minute OHLC candles.
- Calculates EMA 9/21, RSI 14, MACD, Heikin Ashi, rolling support/resistance, and Bollinger Bands.
- Displays BUY / SELL / WAIT with the reasons and a transparent agreement score.
- Supports simulated demo candles or a CSV upload.

## Important limitations
This is a signal-analysis demo, not an IQ Option integration. It does not log in to IQ Option, read live IQ Option prices, or execute trades. Use only candle data you are authorised to access. OTC quotes can differ from external market feeds. The score is not a win probability and does not guarantee results.

## Run on Windows / Mac / Linux
1. Install Python 3.10 or newer.
2. Extract the ZIP.
3. Open a terminal in the extracted folder.
4. Run:
   `python -m pip install -r requirements.txt`
5. Run:
   `python -m streamlit run app.py`
6. Open the local address Streamlit prints (usually `http://localhost:8501`).

## Run on Android
The easiest route is a cloud Python environment that supports Streamlit, or a computer on the same network. Android terminal apps may work but setup can vary. This ZIP is not an Android APK.

## CSV format
CSV needs columns:
`time,open,high,low,close`
The time column is optional. Values must be numeric. Use one-minute candles and ideally at least 100 rows. If your export uses `date` or `datetime`, the app recognises those as time columns.

## Signal rules
Six checks vote bullish, bearish or neutral:
1. EMA 9 versus EMA 21
2. RSI momentum
3. MACD versus signal line
4. Heikin Ashi candle direction
5. Price versus Bollinger midline
6. Proximity to recent support/resistance

BUY = score >= +4; SELL = score <= -4; otherwise WAIT.
