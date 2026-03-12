#!/usr/bin/env python3
"""
CryptoPulse Alpha Bot — Live Signal Scanner

Runs the ACTIVE BOT strategy against latest candle data from Bybit.
Generates BUY/SELL signals in real-time for all configured pairs.

Usage: python3 signal_scanner.py
Cron:  Every 4h at candle close
"""

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).parent))

from engine import DataFetcher, load_config, Backtester, add_indicators
from strategies.all_strategies import (
    strategy_rsi, strategy_ema_cross, strategy_bb_bounce,
    strategy_macd_volume, strategy_breakout, strategy_mean_reversion,
    strategy_triple_ema, strategy_volume_rsi
)

BASE_DIR = Path(__file__).parent
ACTIVE_BOT_FILE = BASE_DIR / "active_bot.json"
LIVE_SIGNALS_FILE = BASE_DIR / "live_signals.json"
LIVE_TRADES_FILE = BASE_DIR / "live_trades.json"
OPEN_POSITIONS_FILE = BASE_DIR / "open_positions.json"

STRATEGY_MAP = {
    "RSI_Reversal": strategy_rsi,
    "EMA_Crossover": strategy_ema_cross,
    "BB_Bounce": strategy_bb_bounce,
    "MACD_Volume": strategy_macd_volume,
    "Breakout_20d": strategy_breakout,
    "Mean_Reversion": strategy_mean_reversion,
    "Triple_EMA": strategy_triple_ema,
    "Volume_RSI_Momentum": strategy_volume_rsi,
}

# Also match evolved variants
def get_strategy_fn(name: str):
    for key, fn in STRATEGY_MAP.items():
        if name.startswith(key):
            return fn
    return None


def load_json(path: Path, default=None):
    if path.exists():
        with open(path) as f:
            return json.load(f)
    return default if default is not None else {}


def save_json(path: Path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2, default=str)


def calc_confidence(df, idx, params):
    """Calculate signal confidence based on indicator alignment."""
    row = df.iloc[idx]
    score = 0
    total = 0

    # RSI alignment
    if "rsi" in df.columns:
        total += 1
        if row["rsi"] < 30:
            score += 1  # oversold = BUY aligned
        elif row["rsi"] > 70:
            score += 1  # overbought = SELL aligned

    # BB alignment
    if "bb_lower" in df.columns:
        total += 1
        if row["close"] < row["bb_lower"] or row["close"] > row["bb_upper"]:
            score += 1

    # MACD alignment
    if "macd_hist" in df.columns:
        total += 1
        if abs(row["macd_hist"]) > 0:
            score += 1

    # Volume spike
    if "vol_ratio" in df.columns:
        total += 1
        if row["vol_ratio"] > 1.5:
            score += 1

    # EMA trend
    if "ema_9" in df.columns and "ema_21" in df.columns:
        total += 1
        if row["ema_9"] > row["ema_21"] or row["ema_9"] < row["ema_21"]:
            score += 1

    if total == 0:
        return "MEDIUM"
    ratio = score / total
    if ratio >= 0.7:
        return "HIGH"
    elif ratio >= 0.4:
        return "MEDIUM"
    return "LOW"


def estimate_hold_time(active_bot):
    """Estimate hold time based on timeframe and backtest stats."""
    tf = active_bot.get("timeframe", "4h")
    tf_hours = {"1h": 1, "4h": 4, "1d": 24, "15m": 0.25, "5m": 0.083}.get(tf, 4)
    avg_candles = max(2, active_bot.get("total_trades", 7))
    # Rough estimate: avg trade lasts ~4 candles
    hold_h = tf_hours * 4
    if hold_h < 1:
        return f"~{int(hold_h * 60)}m"
    return f"~{int(hold_h)}h ({int(hold_h / tf_hours)} candles)"


def scan_signals():
    """Main scanning function."""
    active_bot = load_json(ACTIVE_BOT_FILE)
    if not active_bot:
        print("❌ No active bot found")
        return []

    strategy_name = active_bot["strategy_name"]
    strategy_fn = get_strategy_fn(strategy_name)
    if strategy_fn is None:
        print(f"❌ Strategy '{strategy_name}' not found")
        return []

    params = active_bot["params"]
    timeframe = active_bot.get("timeframe", "4h")
    sl_pct = params.get("stop_loss", 4) / 100
    tp_pct = params.get("take_profit", 8) / 100

    config = load_config()
    fetcher = DataFetcher(config)

    # Load existing state
    open_positions = load_json(OPEN_POSITIONS_FILE, {})
    live_trades = load_json(LIVE_TRADES_FILE, [])
    new_signals = []
    closed_trades = []

    print(f"\n🔍 Scanning {len(config['trading_pairs'])} pairs with {strategy_name} ({timeframe})")
    print(f"   Params: {params}")
    print(f"   SL: {sl_pct*100}% | TP: {tp_pct*100}%\n")

    for symbol in config["trading_pairs"]:
        try:
            # Fetch recent data (30 days for signal generation)
            df = fetcher.fetch_ohlcv(symbol, timeframe, days=30)
            if df.empty or len(df) < 50:
                continue

            # Add indicators
            df = add_indicators(df)

            # Run strategy
            df = strategy_fn(df, params)

            if "signal" not in df.columns:
                continue

            # Check the LATEST candle for signal
            latest = df.iloc[-1]
            prev = df.iloc[-2] if len(df) > 1 else None
            signal = int(latest.get("signal", 0))
            price = float(latest["close"])
            ts = str(latest["timestamp"])

            # Check if we have an open position
            if symbol in open_positions:
                pos = open_positions[symbol]
                entry_price = pos["price"]

                if pos["signal"] == "BUY":
                    pnl_pct = (price - entry_price) / entry_price * 100
                else:
                    pnl_pct = (entry_price - price) / entry_price * 100

                # Check SL/TP hit or opposite signal
                hit_sl = pnl_pct <= -(sl_pct * 100)
                hit_tp = pnl_pct >= (tp_pct * 100)
                opposite = (pos["signal"] == "BUY" and signal == -1) or \
                           (pos["signal"] == "SELL" and signal == 1)

                if hit_sl or hit_tp or opposite:
                    exit_reason = "stop_loss" if hit_sl else ("take_profit" if hit_tp else "signal")
                    if hit_sl:
                        pnl_pct = -(sl_pct * 100)
                    elif hit_tp:
                        pnl_pct = tp_pct * 100

                    closed = {
                        "symbol": symbol,
                        "direction": pos["signal"],
                        "entry_price": entry_price,
                        "entry_time": pos["timestamp"],
                        "exit_price": price,
                        "exit_time": ts,
                        "pnl_pct": round(pnl_pct, 2),
                        "exit_reason": exit_reason,
                        "version": active_bot["version"],
                        "closed_at": datetime.utcnow().isoformat(),
                    }
                    closed_trades.append(closed)
                    live_trades.append(closed)
                    del open_positions[symbol]
                    print(f"  ✅ CLOSED {pos['signal']} {symbol}: {pnl_pct:+.2f}% ({exit_reason})")

            # Generate new signal
            if signal == 1 and symbol not in open_positions:
                sig_data = {
                    "signal": "BUY",
                    "symbol": symbol,
                    "price": price,
                    "timestamp": ts,
                    "scanned_at": datetime.utcnow().isoformat(),
                    "strategy": strategy_name,
                    "version": active_bot["version"],
                    "stop_loss": round(price * (1 - sl_pct), 2),
                    "take_profit": round(price * (1 + tp_pct), 2),
                    "stop_loss_pct": round(sl_pct * 100, 1),
                    "take_profit_pct": round(tp_pct * 100, 1),
                    "hold_estimate": estimate_hold_time(active_bot),
                    "confidence": calc_confidence(df, -1, params),
                    "rsi": round(float(latest.get("rsi", 0)), 1),
                    "active": True,
                }
                new_signals.append(sig_data)
                open_positions[symbol] = {
                    "signal": "BUY",
                    "price": price,
                    "timestamp": ts,
                }
                print(f"  🟢 BUY {symbol} @ {price} | SL: {sig_data['stop_loss']} | TP: {sig_data['take_profit']}")

            elif signal == -1 and symbol not in open_positions:
                sig_data = {
                    "signal": "SELL",
                    "symbol": symbol,
                    "price": price,
                    "timestamp": ts,
                    "scanned_at": datetime.utcnow().isoformat(),
                    "strategy": strategy_name,
                    "version": active_bot["version"],
                    "stop_loss": round(price * (1 + sl_pct), 2),
                    "take_profit": round(price * (1 - tp_pct), 2),
                    "stop_loss_pct": round(sl_pct * 100, 1),
                    "take_profit_pct": round(tp_pct * 100, 1),
                    "hold_estimate": estimate_hold_time(active_bot),
                    "confidence": calc_confidence(df, -1, params),
                    "rsi": round(float(latest.get("rsi", 0)), 1),
                    "active": True,
                }
                new_signals.append(sig_data)
                open_positions[symbol] = {
                    "signal": "SELL",
                    "price": price,
                    "timestamp": ts,
                }
                print(f"  🔴 SELL {symbol} @ {price} | SL: {sig_data['stop_loss']} | TP: {sig_data['take_profit']}")

        except Exception as e:
            print(f"  ⚠️ Error scanning {symbol}: {e}")
            continue

    # Build current signals list (new + still-open positions)
    all_signals = new_signals.copy()
    for symbol, pos in open_positions.items():
        # Check if already in new_signals
        if not any(s["symbol"] == symbol for s in new_signals):
            all_signals.append({
                "signal": pos["signal"],
                "symbol": symbol,
                "price": pos["price"],
                "timestamp": pos["timestamp"],
                "scanned_at": datetime.utcnow().isoformat(),
                "strategy": strategy_name,
                "version": active_bot["version"],
                "stop_loss": round(pos["price"] * (1 - sl_pct if pos["signal"] == "BUY" else 1 + sl_pct), 2),
                "take_profit": round(pos["price"] * (1 + tp_pct if pos["signal"] == "BUY" else 1 - tp_pct), 2),
                "stop_loss_pct": round(sl_pct * 100, 1),
                "take_profit_pct": round(tp_pct * 100, 1),
                "hold_estimate": estimate_hold_time(active_bot),
                "confidence": "MEDIUM",
                "active": True,
            })

    # Calculate running stats
    if live_trades:
        total_pnl = sum(t["pnl_pct"] for t in live_trades)
        wins = [t for t in live_trades if t["pnl_pct"] > 0]
        # Win streak
        streak = 0
        for t in reversed(live_trades):
            if t["pnl_pct"] > 0:
                streak += 1
            else:
                break

        stats = {
            "total_trades": len(live_trades),
            "wins": len(wins),
            "losses": len(live_trades) - len(wins),
            "win_rate": round(len(wins) / len(live_trades) * 100, 1) if live_trades else 0,
            "total_pnl": round(total_pnl, 2),
            "win_streak": streak,
            "last_updated": datetime.utcnow().isoformat(),
        }
    else:
        stats = {"total_trades": 0, "wins": 0, "losses": 0, "win_rate": 0, "total_pnl": 0, "win_streak": 0}

    # Save everything
    save_json(LIVE_SIGNALS_FILE, {"signals": all_signals, "stats": stats, "updated_at": datetime.utcnow().isoformat()})
    save_json(OPEN_POSITIONS_FILE, open_positions)
    save_json(LIVE_TRADES_FILE, live_trades)

    print(f"\n📊 Results:")
    print(f"   New signals: {len(new_signals)}")
    print(f"   Open positions: {len(open_positions)}")
    print(f"   Closed this scan: {len(closed_trades)}")
    print(f"   Total live trades: {len(live_trades)}")
    if live_trades:
        print(f"   Running P&L: {stats['total_pnl']:+.2f}%")
        print(f"   Win streak: {stats['win_streak']}")

    return {"new_signals": new_signals, "closed": closed_trades, "stats": stats}


if __name__ == "__main__":
    result = scan_signals()
    print(json.dumps(result, indent=2, default=str))
