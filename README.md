# CryptoPulse Trading Bot

> Self-evolving algorithmic trading bot that backtests, evolves, and delivers signals via the CryptoPulse platform.

## How It Works

1. **8 strategies** × **8 parameter combinations** = 64 base variants
2. Daily **730-day backtest** across 21 trading pairs
3. **Self-evolution**: mutates parameters around winners (±10%, ±20%)
4. **Walk-forward validation**: 70/30 train/test split prevents overfitting
5. Only promotes new version when ALL metrics improve simultaneously
6. Delivers signals to [cryptopulse.uno/bot](https://cryptopulse.uno/bot) subscribers

## Performance

Bot performance is public at [cryptopulse.uno/bot](https://cryptopulse.uno/bot). Strategy internals (names, parameters, indicators) are never exposed.

## Architecture

```
engine.py              — Core backtester, indicator calculator, data fetcher
evolve.py              — Self-evolution engine with version management
data_downloader.py     — Historical OHLCV data → SQLite (3yr, 21 pairs)
signal_scanner.py      — Live signal scanner with position tracking
content_api.py         — Content generator for Twitter/Telegram/Discord
run_backtest.py        — Standalone backtest runner
strategies/            — Strategy implementations
config/                — Trading pairs, timeframes, exchange config
```

## Setup

```bash
# Clone
git clone https://github.com/vip0123/cryptopulse-trading.git
cd cryptopulse-trading

# Install dependencies
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your Bybit API credentials

# Download historical data (3 years)
python data_downloader.py --days 1095

# Run backtest
python run_backtest.py

# Run evolution
python evolve.py --days 730

# Scan for live signals
python signal_scanner.py
```

## Evolution Rules

A new version is promoted ONLY when ALL 5 metrics beat the current champion:
- ✅ Total P&L ≥ current
- ✅ Max Drawdown ≤ current (lower is better)
- ✅ Total Trades ≥ current
- ✅ Win Rate ≥ current
- ✅ Profit Factor ≥ current

## Cron Schedule (Production)

```cron
0 2 * * *    python data_downloader.py --days 1095   # Refresh data
0 3 * * *    python evolve.py --days 730             # Daily evolution
5 0,4,8,12,16,20 * * *  signal_scanner.py            # Signal scan every 4h
```

## Signal Delivery

Signals are delivered via the CryptoPulse platform:
- **Free**: Direction only, 1-hour delay
- **Pro ($19/mo)**: Full signal, real-time
- **Trader ($49/mo)**: Real-time + Telegram push
- **API ($99/mo)**: Real-time + webhook + historical

## Requirements

- Python 3.10+
- Bybit API credentials (read-only is sufficient for backtesting)
- SQLite3 (included with Python)

## Disclaimer

This bot is for educational and informational purposes. Past performance does not guarantee future results. Always do your own research. Never invest more than you can afford to lose.

## Links

- 🌐 [cryptopulse.uno/bot](https://cryptopulse.uno/bot)
- 📦 [SDK](https://www.npmjs.com/package/@cryptopulse/sdk)
- 🐦 [@Cryptopulse_uno](https://x.com/Cryptopulse_uno)

## License

MIT
