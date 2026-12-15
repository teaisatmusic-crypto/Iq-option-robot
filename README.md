# EUR/USD Live Signal Monitor (Version 3)

## What it does
- Requests EUR/USD live bid/ask quotes from MarketAPI.
- Loads recent completed M1 candles to warm up the indicators.
- Builds the current M1 candle from 10-second live quote snapshots.
- Calculates EMA, RSI, MACD, Heikin Ashi, support/resistance and Bollinger Bands.
- Displays CALL / PUT / WAIT for manual review only.

## Important limitations
- This is an external MarketAPI feed, not IQ Option's own quote feed.
- It does not log in to IQ Option, execute trades, or guarantee outcomes.
- The forming candle is assembled from periodic quote snapshots, not every tick.
- A 10-second refresh may delay a signal by up to about 10 seconds.
- The provider charges 1 credit per returned latest quote. At a 10-second refresh, one symbol uses about 6 credits/minute while the app is open. The free allowance is limited.
- If the provider reports a stale, closed or unavailable quote, signals are disabled.

## Install on Streamlit Community Cloud
1. Replace your repository's `app.py` with this `app.py`.
2. Replace `requirements.txt` with the supplied `requirements.txt`.
3. Commit both files to the `main` branch.
4. In Streamlit app Settings -> Secrets, add:
   `MARKETAPI_API_KEY = "your-private-key"`
5. Reboot the app if it does not redeploy automatically.

Never put the API key in GitHub or share it in chat.
