import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Bybit API Configuration
BYBIT_API_KEY = os.getenv("BYBIT_API_KEY")
BYBIT_API_SECRET = os.getenv("BYBIT_API_SECRET")
BYBIT_TESTNET = os.getenv("BYBIT_TESTNET", "False").lower() == "true"

# Telegram Configuration
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

# Bot Settings
TIMEFRAME_TREND = "240"  # 4 Hours in minutes
TIMEFRAME_ENTRY = "15"   # 15 Minutes
MIN_VOLUME = 10000000    # Minimum 24h Volume in USDT
CHECK_INTERVAL = 60      # Seconds between loops
REFRESH_SYMBOLS_INTERVAL = 1 # Minutes to refresh top symbols list
COOLDOWN_MINUTES = 30    # Minutes to wait before sending another alert for the same symbol
