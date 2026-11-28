import os
import json
import requests
import yfinance as yf
import pandas as pd
from pathlib import Path

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
STATE_FILE = Path("state.json")

def send(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    response = requests.post(url, json={"chat_id": CHAT_ID, "text": text}, timeout=20)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")

def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_candle": None, "pending": None}

def save_state(state):
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

def main():
    data = yf.download("GC=F", period="10d", interval="1h", auto_adjust=False, progress=False)
    if data.empty:
        raise RuntimeError("Yahoo Finance returned no hourly gold data.")
    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)
    data = data.dropna(subset=["Close", "High", "Low"])
    if len(data) < 55:
        raise RuntimeError("Not enough hourly candles to calculate indicators.")

    # Ignore the currently forming hourly candle.
    candle = data.iloc[-2]
    candle_time = data.index[-2]
    candle_id = str(candle_time)
    state = load_state()
    if state.get("last_candle") == candle_id:
        print("This completed H1 candle was already processed.")
        return

    close = data["Close"]
    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1/14, adjust=False).mean()
    rs = gain / loss.replace(0, float("nan"))
    rsi = 100 - (100 / (1 + rs))

    i = len(data) - 2
    price = float(candle["Close"])
    e20 = float(ema20.iloc[i])
    e50 = float(ema50.iloc[i])
    rsi_now = float(rsi.iloc[i])
    high = float(candle["High"])
    low = float(candle["Low"])
    previous_high = float(data["High"].iloc[i-1])
    previous_low = float(data["Low"].iloc[i-1])

    pending = state.get("pending")
    if pending:
        direction = pending["direction"]
        confirmed = (direction == "BUY" and price > previous_high) or (direction == "SELL" and price < previous_low)
        invalidated = (direction == "BUY" and price < pending["invalidation"]) or (direction == "SELL" and price > pending["invalidation"])
        if confirmed:
            send(f"✅ Gold Hunter AI | تأیید احتمالی برگشت {direction}\nقیمت: {price:.2f}\nتایم‌فریم: H1\nاین پیام سیگنال قطعی یا توصیه مالی نیست.")
            state["pending"] = None
        elif invalidated:
            send(f"⚠️ Gold Hunter AI | سناریوی {direction} نامعتبر شد.\nقیمت: {price:.2f}")
            state["pending"] = None

    if not state.get("pending"):
        direction = None
        if price > e50 and e20 > e50 and low <= e20 * 1.002 and rsi_now < 55:
            direction = "BUY"
            invalidation = low
        elif price < e50 and e20 < e50 and high >= e20 * 0.998 and rsi_now > 45:
            direction = "SELL"
            invalidation = high

        if direction:
            send(f"🔔 Gold Hunter AI | هشدار اول: ورود به محدوده اصلاح {direction}\nقیمت بسته‌شدن: {price:.2f}\nEMA20: {e20:.2f} | EMA50: {e50:.2f}\nRSI: {rsi_now:.1f}\nتایم‌فریم: H1\nمنتظر تأیید کندل بعدی بمانید؛ این هشدار توصیه مالی نیست.")
            state["pending"] = {"direction": direction, "invalidation": invalidation, "created": candle_id}

    state["last_candle"] = candle_id
    save_state(state)
    print(f"Processed {candle_id} at {price:.2f}")

if __name__ == "__main__":
    main()
