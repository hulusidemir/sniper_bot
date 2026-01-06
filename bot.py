import time
import schedule
import pandas as pd
import pandas_ta as ta
import logging
import asyncio
import telegram
import traceback
from pybit.unified_trading import HTTP
from datetime import datetime
import config

# Configure Logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

class SniperBot:
    def __init__(self):
        self.session = HTTP(
            testnet=config.BYBIT_TESTNET,
            api_key=config.BYBIT_API_KEY,
            api_secret=config.BYBIT_API_SECRET
        )
        self.active_symbols = []
        self.bot = telegram.Bot(token=config.TELEGRAM_BOT_TOKEN)
        self.last_alert_times = {}
        
    def fetch_top_symbols(self):
        """
        Step 0: Dynamic Coin Filtering
        Fetches top 50 coins by volume, filters stablecoins, selects top 20.
        """
        try:
            logger.info("Fetching top symbols...")
            response = self.session.get_tickers(category="linear")
            if response['retCode'] != 0:
                logger.error(f"Error fetching tickers: {response['retMsg']}")
                return

            tickers = response['result']['list']
            
            # Filter out stablecoin pairs and non-USDT pairs
            filtered_tickers = [
                t for t in tickers 
                if t['symbol'].endswith('USDT') 
                and not t['symbol'].startswith(('USDC', 'USDE', 'DAI', 'TUSD', 'BUSD'))
            ]
            
            # Sort by 24h Turnover (turnover24h is volume in quote currency i.e. USDT)
            # Ensure turnover24h is float
            for t in filtered_tickers:
                t['turnover24h'] = float(t.get('turnover24h', 0))
                
            # Filter by Minimum Volume
            high_volume_tickers = [t for t in filtered_tickers if t['turnover24h'] > config.MIN_VOLUME]
            
            # Sort by volume just for logging/debugging purposes
            sorted_tickers = sorted(high_volume_tickers, key=lambda x: x['turnover24h'], reverse=True)
            
            self.active_symbols = [t['symbol'] for t in sorted_tickers]
            
            logger.info(f"Updated active symbols: {len(self.active_symbols)} coins with volume > {config.MIN_VOLUME}")
            
        except Exception as e:
            logger.error(f"Exception in fetch_top_symbols: {e}")

    def fetch_candles(self, symbol, interval, limit=200):
        """
        Fetches candles for a symbol.
        """
        try:
            response = self.session.get_kline(
                category="linear",
                symbol=symbol,
                interval=interval,
                limit=limit
            )
            if response['retCode'] != 0:
                logger.error(f"Error fetching candles for {symbol}: {response['retMsg']}")
                return None

            # Data comes in [startTime, open, high, low, close, volume, turnover]
            # Convert to DataFrame
            data = response['result']['list']
            df = pd.DataFrame(data, columns=['startTime', 'open', 'high', 'low', 'close', 'volume', 'turnover'])
            
            # Bybit returns data in reverse order (newest first), we need oldest first for TA
            df = df.iloc[::-1].reset_index(drop=True)
            
            # Type conversion
            df['startTime'] = pd.to_numeric(df['startTime'])
            df['open'] = df['open'].astype(float)
            df['high'] = df['high'].astype(float)
            df['low'] = df['low'].astype(float)
            df['close'] = df['close'].astype(float)
            df['volume'] = df['volume'].astype(float)
            
            return df
        except Exception as e:
            logger.error(f"Exception fetching candles for {symbol}: {e}")
            return None

    def calculate_indicators(self, df):
        """
        Calculates technical indicators.
        """
        # Ensure no duplicate columns to start with
        df = df.loc[:, ~df.columns.duplicated()]

        # ADX (14)
        adx = df.ta.adx(length=14)
        if adx is not None:
            # Drop columns from adx that are already in df to avoid duplicates
            adx = adx.drop(columns=[c for c in adx.columns if c in df.columns], errors='ignore')
            df = pd.concat([df, adx], axis=1)
        
        # EMA (50)
        ema = df.ta.ema(length=50)
        if isinstance(ema, pd.DataFrame):
            ema = ema.drop(columns=[c for c in ema.columns if c in df.columns], errors='ignore')
            df = pd.concat([df, ema], axis=1)
        else:
            df['EMA_50'] = ema
        
        # Parabolic SAR
        # pandas_ta psar returns two columns: PSARl_0.02_0.2 and PSARs_0.02_0.2 usually
        psar = df.ta.psar()
        if psar is not None:
            psar = psar.drop(columns=[c for c in psar.columns if c in df.columns], errors='ignore')
            df = pd.concat([df, psar], axis=1)
            # Combine into single SAR column for easier logic
            # PSARl is long SAR (below price), PSARs is short SAR (above price)
            # We can just take the non-NaN value or combine them
            psar_cols = [c for c in df.columns if c.startswith('PSAR')]
            if len(psar_cols) >= 2:
                 df['SAR'] = df[psar_cols[0]].combine_first(df[psar_cols[1]])
        
        # Volume MA (20)
        vol = df['volume']
        if isinstance(vol, pd.DataFrame):
            vol = vol.iloc[:, 0]
        df['VOL_MA_20'] = vol.rolling(window=20).mean()
        
        # RSI (14)
        df['RSI_14'] = df.ta.rsi(length=14)
        
        # MFI (14)
        df['MFI_14'] = df.ta.mfi(length=14)
        
        # ATR (14) for Stop Loss
        df['ATR_14'] = df.ta.atr(length=14)
        
        # TD Sequential (Bonus)
        # Logic: 
        # Green 9 (Buy? User said Buy): Close > Close[4] for 9 bars? 
        # Standard Green 9 is usually Sell setup. 
        # Standard Red 9 is usually Buy setup.
        # I will implement the counters.
        
        df['TD_UP'] = 0
        df['TD_DOWN'] = 0
        
        for i in range(4, len(df)):
            if df['close'].iloc[i] > df['close'].iloc[i-4]:
                df.at[i, 'TD_UP'] = df['TD_UP'].iloc[i-1] + 1
                df.at[i, 'TD_DOWN'] = 0
            elif df['close'].iloc[i] < df['close'].iloc[i-4]:
                df.at[i, 'TD_DOWN'] = df['TD_DOWN'].iloc[i-1] + 1
                df.at[i, 'TD_UP'] = 0
            else:
                df.at[i, 'TD_UP'] = 0
                df.at[i, 'TD_DOWN'] = 0
                
        return df

    def get_market_regime(self, symbol):
        """
        Step 1: Market Regime Detection (4H)
        """
        df_4h = self.fetch_candles(symbol, config.TIMEFRAME_TREND)
        if df_4h is None or df_4h.empty:
            return None
            
        df_4h = self.calculate_indicators(df_4h)
        
        # Get latest completed candle (iloc[-1] is current forming candle, iloc[-2] is last closed)
        # User said "Fetch 4H candles... Calculate ADX". Usually we look at the latest closed value or current.
        # For signals, usually last closed is safer, but for regime, current might be okay.
        # Let's use the last closed candle to be safe and stable.
        last_candle = df_4h.iloc[-2] 
        
        # ADX column name in pandas_ta is usually ADX_14
        adx_val = last_candle.get('ADX_14')
        
        if adx_val is None:
            return None
            
        if adx_val > 25:
            return "TREND"
        elif adx_val < 20:
            return "RANGE"
        else:
            return "NEUTRAL"

    def check_gatekeeper(self, symbol, signal_type):
        """
        Step 3: Gatekeeper Filters (OI & Funding)
        """
        try:
            # 1. Open Interest
            oi_response = self.session.get_open_interest(
                category="linear",
                symbol=symbol,
                intervalTime="15min", # Check change over last 15m?
                limit=2 # Get last 2 data points to calc change
            )
            
            if oi_response['retCode'] != 0:
                return False, "OI Error"
                
            oi_list = oi_response['result']['list']
            # Sort by timestamp descending (newest first) just to be safe
            oi_list.sort(key=lambda x: int(x['timestamp']), reverse=True)
            
            if len(oi_list) < 2:
                return False, "Not enough OI data"
                
            current_oi = float(oi_list[0]['openInterest'])
            prev_oi = float(oi_list[1]['openInterest'])
            
            oi_change_percent = ((current_oi - prev_oi) / prev_oi) * 100
            
            if oi_change_percent <= 0:
                return False, f"OI Decreasing ({oi_change_percent:.2f}%)"
                
            # 2. Funding Rate
            funding_response = self.session.get_tickers(
                category="linear",
                symbol=symbol
            )
            
            if funding_response['retCode'] != 0:
                return False, "Funding Error"
                
            ticker_data = funding_response['result']['list'][0]
            funding_rate = float(ticker_data['fundingRate'])
            next_funding_time = int(ticker_data['nextFundingTime'])
            
            # Fetch Funding Interval
            instrument_resp = self.session.get_instruments_info(category="linear", symbol=symbol)
            funding_interval_hours = 8 # Default
            if instrument_resp['retCode'] == 0:
                funding_interval_mins = int(instrument_resp['result']['list'][0].get('fundingInterval', 480))
                funding_interval_hours = funding_interval_mins / 60
            
            # Calculate Countdown
            now_ms = int(time.time() * 1000)
            remaining_ms = next_funding_time - now_ms
            remaining_mins = max(0, remaining_ms / 60000)
            remaining_hours = int(remaining_mins // 60)
            remaining_mins_only = int(remaining_mins % 60)
            countdown_str = f"{remaining_hours}h {remaining_mins_only}m"
            
            if signal_type == "LONG" and funding_rate > 0.0005: # 0.05%
                return False, f"Funding too high for Long ({funding_rate:.4f})"
            
            if signal_type == "SHORT" and funding_rate < -0.0005: # -0.05%
                return False, f"Funding too low for Short ({funding_rate:.4f})"
            
            # 3. Long/Short Ratio
            ls_ratio_str = "N/A"
            try:
                ls_response = self.session.get_long_short_ratio(
                    category="linear",
                    symbol=symbol,
                    period="15min",
                    limit=1
                )
                if ls_response['retCode'] == 0 and ls_response['result']['list']:
                    latest_ls = ls_response['result']['list'][0]
                    buy_ratio = float(latest_ls['buyRatio'])
                    sell_ratio = float(latest_ls['sellRatio'])
                    ls_ratio_str = f"L: {buy_ratio:.2f} / S: {sell_ratio:.2f}"
            except Exception as e:
                logger.warning(f"Could not fetch LS Ratio for {symbol}: {e}")

            return True, {
                "oi_change": oi_change_percent, 
                "funding_rate": funding_rate,
                "funding_interval": funding_interval_hours,
                "funding_countdown": countdown_str,
                "ls_ratio": ls_ratio_str
            }
            
        except Exception as e:
            logger.error(f"Gatekeeper error for {symbol}: {e}")
            return False, str(e)

    async def send_telegram_alert(self, symbol, regime, direction, price, stop_loss, gatekeeper_data, reason):
        """
        Step 4: Telegram Alert
        """
        message = (
            f"🚀 SNIPER SIGNAL DETECTED 🚀\n\n"
            f"Symbol: {symbol}\n"
            f"Market Regime: {regime}\n"
            f"Direction: {direction}\n"
            f"Entry Price: {price}\n"
            f"Stop Loss: {stop_loss:.4f}\n\n"
            f"Order Flow Data:\n"
            f"OI Change (15m): {gatekeeper_data['oi_change']:.2f}%\n"
            f"Funding Rate: {gatekeeper_data['funding_rate']:.6f}\n"
            f"Funding Interval: Every {gatekeeper_data['funding_interval']:.0f} Hours\n"
            f"Next Funding: {gatekeeper_data['funding_countdown']}\n"
            f"L/S Ratio (15m): {gatekeeper_data['ls_ratio']}\n\n"
            f"Reason: {reason}"
        )
        try:
            await self.bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=message)
            logger.info(f"Telegram alert sent for {symbol}")
        except Exception as e:
            logger.error(f"Failed to send Telegram alert: {e}")

    async def send_startup_message(self):
        """
        Sends a message to Telegram when the bot starts.
        """
        message = "🤖 SNIPER BOT ACTIVATED 🤖\n\nScanning the market..."
        try:
            await self.bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=message)
            logger.info("Startup message sent to Telegram.")
        except Exception as e:
            logger.error(f"Failed to send startup message: {e}")

    async def analyze_symbol(self, symbol):
        """
        Main analysis logic for a single symbol
        """
        # Step 1: Regime
        regime = self.get_market_regime(symbol)
        if not regime or regime == "NEUTRAL":
            return

        # Step 2: Strategy (15m)
        df_15m = self.fetch_candles(symbol, config.TIMEFRAME_ENTRY)
        if df_15m is None or df_15m.empty:
            return
            
        df_15m = self.calculate_indicators(df_15m)
        curr = df_15m.iloc[-1] # Current candle (forming) or last closed? 
        # Usually signals are taken on CLOSE of the candle. 
        # If we run this every minute, we should check if the *last closed* candle triggered the signal
        # OR if the current price meets conditions.
        # "Check for new candle closures" implies we look at the just-closed candle.
        candle = df_15m.iloc[-2] 
        
        signal = None
        reason = ""
        
        # MODULE A: TREND
        if regime == "TREND":
            # Long: Close > EMA(50) AND SAR < Price AND Vol > Vol_MA
            # Short: Close < EMA(50) AND SAR > Price AND Vol > Vol_MA
            
            # SAR check: 
            # If SAR column exists. pandas_ta SAR is often one column with values.
            # If SAR < Low (or Close), it's bullish. If SAR > High (or Close), it's bearish.
            # Let's assume SAR value comparison to Close for simplicity or Low/High if strict.
            # User said "Parabolic SAR is below price".
            
            sar_val = candle.get('SAR')
            ema_50 = candle.get('EMA_50')
            vol = candle.get('volume')
            vol_ma = candle.get('VOL_MA_20')
            close = candle['close']
            
            if sar_val and ema_50 and vol and vol_ma:
                if close > ema_50 and sar_val < close and vol > vol_ma:
                    signal = "LONG"
                    reason = "Trend: Price > EMA50 + SAR Bullish + Vol Spike"
                elif close < ema_50 and sar_val > close and vol > vol_ma:
                    signal = "SHORT"
                    reason = "Trend: Price < EMA50 + SAR Bearish + Vol Spike"

        # MODULE B: RANGE
        elif regime == "RANGE":
            # Long: RSI < 30 AND MFI < 20
            # Short: RSI > 70 AND MFI > 80
            rsi = candle.get('RSI_14')
            mfi = candle.get('MFI_14')
            
            if rsi and mfi:
                if rsi < 30 and mfi < 20:
                    signal = "LONG"
                    reason = "Range: Oversold (RSI < 30 & MFI < 20)"
                elif rsi > 70 and mfi > 80:
                    signal = "SHORT"
                    reason = "Range: Overbought (RSI > 70 & MFI > 80)"

        # BONUS: TD Sequential
        # User: Green 9 for Buy, Red 9 for Sell.
        # My implementation: TD_UP counts consecutive closes > close[4]. (Green setup usually)
        # TD_DOWN counts consecutive closes < close[4]. (Red setup usually)
        # If user wants "Green 9 for Buy", they might mean "If we have a Green 9, Buy".
        # But standard is Red 9 = Buy. 
        # I will stick to the user's text literally: "Green 9 for Buy".
        # So if TD_UP == 9 -> Buy.
        # If TD_DOWN == 9 -> Sell.
        
        td_up = candle.get('TD_UP')
        td_down = candle.get('TD_DOWN')
        
        if td_up == 9:
            # User requested Green 9 for Buy
            # If we already have a signal, maybe this confirms it? Or is it a standalone?
            # "Implement a basic TD Sequential logic... if possible"
            # Let's treat it as an additional signal or confirmation.
            # For now, let's make it a standalone trigger if no other signal, or enhance reason.
            if not signal:
                signal = "LONG"
                reason = "TD Sequential: Green 9 (User Rule)"
            else:
                reason += " + TD Green 9"
                
        if td_down == 9:
            # User requested Red 9 for Sell
            if not signal:
                signal = "SHORT"
                reason = "TD Sequential: Red 9 (User Rule)"
            else:
                reason += " + TD Red 9"

        if signal:
            # Check cooldown (30 minutes)
            last_alert = self.last_alert_times.get(symbol, 0)
            if time.time() - last_alert < (config.COOLDOWN_MINUTES * 60):
                logger.info(f"Signal for {symbol} suppressed due to cooldown.")
                return

            # Step 3: Gatekeeper
            is_valid, gatekeeper_data = self.check_gatekeeper(symbol, signal)
            
            if is_valid:
                # Calculate Stop Loss
                atr = candle.get('ATR_14', 0)
                stop_loss = 0
                if signal == "LONG":
                    stop_loss = candle['close'] - (2 * atr)
                else:
                    stop_loss = candle['close'] + (2 * atr)
                
                # Step 4: Alert
                await self.send_telegram_alert(
                    symbol, regime, signal, candle['close'], stop_loss, gatekeeper_data, reason
                )
                
                # Update last alert time
                self.last_alert_times[symbol] = time.time()
            else:
                logger.info(f"Signal for {symbol} rejected by Gatekeeper: {gatekeeper_data}")

    async def run_cycle(self):
        logger.info("Starting analysis cycle...")
        if not self.active_symbols:
            self.fetch_top_symbols()
            
        for symbol in self.active_symbols:
            await self.analyze_symbol(symbol)
            # Small delay to avoid hitting rate limits too hard in the loop
            await asyncio.sleep(0.1) 
        logger.info("Cycle completed.")

def job():
    # This is a synchronous wrapper for the schedule library if needed, 
    # but since we are using asyncio, we might just run a loop in main.
    pass

async def main():
    bot = SniperBot()
    
    # Send startup message
    await bot.send_startup_message()
    
    # Initial fetch
    bot.fetch_top_symbols()
    
    # Schedule symbol refresh every hour
    last_refresh = time.time()
    
    while True:
        current_time = time.time()
        
        # Refresh symbols every hour
        if current_time - last_refresh > 3600:
            bot.fetch_top_symbols()
            last_refresh = current_time
            
        await bot.run_cycle()
        
        # Wait for next minute
        await asyncio.sleep(config.CHECK_INTERVAL)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Bot stopped by user.")
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        try:
            # Create a temporary bot instance to send the message if the main one isn't accessible
            # But we can't easily access the 'bot' variable from main() scope here.
            # So we create a new telegram bot instance just for this notification.
            temp_bot = telegram.Bot(token=config.TELEGRAM_BOT_TOKEN)
            error_message = f"⚠️ BOT CRASHED!\n\nError: {str(e)}\n\nTraceback:\n{traceback.format_exc()}"
            # Since we are outside asyncio loop, we need to run this async
            asyncio.run(temp_bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=error_message))
        except Exception as send_error:
            logger.error(f"Failed to send crash notification: {send_error}")
        raise e
