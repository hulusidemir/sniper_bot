# Crypto Sniper Bot V2 🚀

An advanced, multi-strategy Python trading bot engineered for the cryptocurrency markets using Bybit's Unified Trading API (V5). This bot is designed to identify high-probability trade setups by analyzing market regimes, technical indicators, and order flow data.

## 🔥 Key Features

-   **Intelligent Asset Selection**: scans and selects the top 30 coins by volume (USDT pairs) every hour, filtering out stablecoins and risky tokens.
-   **Market Regime Detection**: Automatically switches strategies based on market conditions (Trend vs. Range) using ADX on the 4-Hour timeframe.
-   **Dual-Core Strategy Engine**:
    -   **Trend Module**: Capitalizes on strong moves using EMA(50), Parabolic SAR, and confirmed Volume usage (1.5x avg).
    -   **Range Module**: Snipes reversal points using RSI & MFI with strict but optimized overbought/oversold logic.
-   **TD Sequential Reversal**: Identifies potential trend exhaustion points (Green 9 / Red 9) for high RR trades.
-   **Gatekeeper Security System**: Validates every signal against:
    -   **Open Interest (OI)** changes.
    -   **Funding Rates** to avoid crowded trades.
    -   **Long/Short Ratios**.
-   **Instant Notification**: Sends detailed alerts to Telegram including Entry, Stop Loss, and Analysis Reasoning.

## 🛠 Installation & Setup

### Prerequisites
- Python 3.8+
- A Bybit Account (API Key required)
- A Telegram Bot (Token & Chat ID required)

### 1. Clone & Install
```bash
git clone https://github.com/hulusidemir/sniper_bot.git
cd sniper_bot
pip install -r requirements.txt
```

### 2. Secure Configuration
Create a `.env` file in the root directory and add your credentials. **Never share this file!**

```env
BYBIT_API_KEY=your_api_key_here
BYBIT_API_SECRET=your_api_secret_here
BYBIT_TESTNET=False
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

### 3. Run the Bot
```bash
python bot.py
```

## 🧠 Trading Logic Details

| Component | Timeframe | Indicators / Logic |
| :--- | :--- | :--- |
| **Trend Regim** | 4H | ADX > 25 |
| **Range Regime** | 4H | ADX < 25 |
| **Entry Trigger** | 15m | **Trend:** Price/EMA50 + PSAR + Vol > 1.5x Avg<br>**Range:** RSI < 30 & MFI < 35 (Long) / RSI > 70 & MFI > 65 (Short) |
| **Confirmation** | 15m | OI Growth, Funding < 0.05% (Long), LS Ratio Checks |

## ⚠️ Disclaimer

This software is for **educational purposes only**. Cryptocurrency trading involves significant risk. The authors are not responsible for any financial losses. Always test on Testnet first.
