# Crypto Sniper Bot

A multi-threaded Python trading bot that analyzes the crypto market using the Bybit Unified Trading API (V5).

## Features

- **Dynamic Symbol Selection**: Automatically scans top 20 volume coins.
- **Market Regime Detection**: Uses ADX on 4H timeframe to determine Trend vs Range.
- **Dual Strategy Modules**:
  - **Trend**: EMA(50) + Parabolic SAR + Volume.
  - **Range**: RSI + MFI.
- **Gatekeeper Filters**: Open Interest and Funding Rate checks.
- **Telegram Alerts**: Sends detailed buy/sell signals.

## Setup

1.  **Install Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

2.  **Configuration**:
    - Open `config.py`.
    - Add your Bybit API Key and Secret.
    - Add your Telegram Bot Token and Chat ID.
    - Adjust settings if needed.

3.  **Run the Bot**:
    ```bash
    python bot.py
    ```

## Logic

- **Timeframes**: 4H for Trend, 15m for Entry.
- **Loop**: Checks every 60 seconds.
- **Symbols**: Refreshes top volume symbols every hour.

## Disclaimer

This bot is for educational purposes. Use at your own risk.
