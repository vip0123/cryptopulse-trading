#!/usr/bin/env python3
"""
CryptoPulse Alpha Bot — Backtesting Engine
Fetches historical OHLCV from Bybit, runs strategy combinations, ranks results.
"""

import json
import os
import sys
import time
import csv
from datetime import datetime, timedelta
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Optional, Tuple
import importlib

import ccxt
import pandas as pd
import numpy as np

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config" / "bybit_config.json"
DATA_DIR = BASE_DIR / "data"
RESULTS_DIR = BASE_DIR / "results"

DATA_DIR.mkdir(exist_ok=True)
RESULTS_DIR.mkdir(exist_ok=True)


def load_config() -> dict:
    with open(CONFIG_PATH) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Data Fetcher — downloads OHLCV from Bybit via ccxt
# ---------------------------------------------------------------------------
class DataFetcher:
    def __init__(self, config: dict):
        self.exchange = ccxt.bybit({
            "apiKey": config["api_key"],
            "secret": config["api_secret"],
            "options": {"defaultType": "spot", "recvWindow": 60000},
        })
        self.exchange.load_markets()
        self.config = config

    def fetch_ohlcv(self, symbol: str, timeframe: str = "1h",
                    days: int = 180) -> pd.DataFrame:
        """Fetch OHLCV candles and cache to CSV."""
        safe_sym = symbol.replace("/", "_")
        cache_file = DATA_DIR / f"{safe_sym}_{timeframe}_{days}d.csv"

        if cache_file.exists():
            age_h = (time.time() - cache_file.stat().st_mtime) / 3600
            if age_h < 12:
                df = pd.read_csv(cache_file, parse_dates=["timestamp"])
                print(f"  [cache] {symbol} {timeframe} — {len(df)} candles")
                return df

        since = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)
        all_candles = []
        print(f"  [fetch] {symbol} {timeframe} from Bybit …", end="", flush=True)

        while True:
            try:
                candles = self.exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
            except Exception as e:
                print(f" error: {e}")
                break
            if not candles:
                break
            all_candles.extend(candles)
            since = candles[-1][0] + 1
            if len(candles) < 1000:
                break
            time.sleep(0.15)  # rate limit

        if not all_candles:
            print(" no data")
            return pd.DataFrame()

        df = pd.DataFrame(all_candles, columns=["timestamp", "open", "high", "low", "close", "volume"])
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
        df.drop_duplicates(subset="timestamp", inplace=True)
        df.sort_values("timestamp", inplace=True)
        df.reset_index(drop=True, inplace=True)
        df.to_csv(cache_file, index=False)
        print(f" {len(df)} candles")
        return df

    def fetch_all_pairs(self, timeframe: str = "1h") -> Dict[str, pd.DataFrame]:
        """Fetch OHLCV for all configured trading pairs."""
        days = self.config.get("backtest_period_days", 180)
        data = {}
        for pair in self.config["trading_pairs"]:
            df = self.fetch_ohlcv(pair, timeframe, days)
            if not df.empty:
                data[pair] = df
        return data


# ---------------------------------------------------------------------------
# Technical Indicators
# ---------------------------------------------------------------------------
def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add common TA indicators to OHLCV DataFrame."""
    c = df["close"]

    # RSI (14)
    delta = c.diff()
    gain = delta.where(delta > 0, 0).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))

    # EMA
    df["ema_9"] = c.ewm(span=9, adjust=False).mean()
    df["ema_21"] = c.ewm(span=21, adjust=False).mean()
    df["ema_50"] = c.ewm(span=50, adjust=False).mean()

    # MACD
    ema12 = c.ewm(span=12, adjust=False).mean()
    ema26 = c.ewm(span=26, adjust=False).mean()
    df["macd"] = ema12 - ema26
    df["macd_signal"] = df["macd"].ewm(span=9, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]

    # Bollinger Bands
    sma20 = c.rolling(20).mean()
    std20 = c.rolling(20).std()
    df["bb_upper"] = sma20 + 2 * std20
    df["bb_lower"] = sma20 - 2 * std20
    df["bb_mid"] = sma20
    df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"]

    # ATR (14)
    high_low = df["high"] - df["low"]
    high_close = (df["high"] - c.shift()).abs()
    low_close = (df["low"] - c.shift()).abs()
    tr = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    df["atr"] = tr.rolling(14).mean()

    # Volume SMA
    df["vol_sma_20"] = df["volume"].rolling(20).mean()
    df["vol_ratio"] = df["volume"] / df["vol_sma_20"].replace(0, np.nan)

    # Price change %
    df["pct_change"] = c.pct_change() * 100

    # 20-day high/low
    df["high_20"] = df["high"].rolling(20).max()
    df["low_20"] = df["low"].rolling(20).min()

    return df


# ---------------------------------------------------------------------------
# Backtester
# ---------------------------------------------------------------------------
@dataclass
class Trade:
    entry_time: str
    exit_time: str
    entry_price: float
    exit_price: float
    direction: str  # "long" or "short"
    pnl_pct: float
    pnl_abs: float


@dataclass
class BacktestResult:
    strategy_name: str
    symbol: str
    timeframe: str
    params: dict
    total_pnl_pct: float = 0.0
    max_drawdown_pct: float = 0.0
    total_trades: int = 0
    profitable_trades: int = 0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    avg_trade_pnl: float = 0.0
    max_win: float = 0.0
    max_loss: float = 0.0
    trades: List[Trade] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("trades")
        d["trade_count"] = len(self.trades)
        return d


class Backtester:
    def __init__(self, stake: float = 100.0):
        self.stake = stake

    def run(self, df: pd.DataFrame, strategy_fn, strategy_name: str,
            symbol: str, timeframe: str, params: dict) -> BacktestResult:
        """
        Run backtest. strategy_fn(df, params) should return df with 'signal' column:
          1 = buy, -1 = sell, 0 = hold
        """
        df = add_indicators(df.copy())
        df = strategy_fn(df, params)

        if "signal" not in df.columns:
            return BacktestResult(strategy_name, symbol, timeframe, params)

        trades: List[Trade] = []
        position = None  # (entry_idx, entry_price, direction)
        sl_pct = params.get("stop_loss", 5.0) / 100
        tp_pct = params.get("take_profit", 10.0) / 100

        for i in range(len(df)):
            row = df.iloc[i]
            sig = row.get("signal", 0)

            if position is not None:
                entry_idx, entry_price, direction = position
                if direction == "long":
                    pnl_pct = (row["close"] - entry_price) / entry_price
                else:
                    pnl_pct = (entry_price - row["close"]) / entry_price

                # Check SL/TP
                hit_sl = pnl_pct <= -sl_pct
                hit_tp = pnl_pct >= tp_pct
                exit_signal = (direction == "long" and sig == -1) or \
                              (direction == "short" and sig == 1)

                if hit_sl or hit_tp or exit_signal:
                    if hit_sl:
                        pnl_pct = -sl_pct
                    elif hit_tp:
                        pnl_pct = tp_pct

                    trades.append(Trade(
                        entry_time=str(df.iloc[entry_idx]["timestamp"]),
                        exit_time=str(row["timestamp"]),
                        entry_price=entry_price,
                        exit_price=row["close"],
                        direction=direction,
                        pnl_pct=round(pnl_pct * 100, 4),
                        pnl_abs=round(self.stake * pnl_pct, 4),
                    ))
                    position = None

            elif sig == 1:
                position = (i, row["close"], "long")
            elif sig == -1 and params.get("allow_short", False):
                position = (i, row["close"], "short")

        # Calculate result metrics
        result = BacktestResult(strategy_name, symbol, timeframe, params, trades=trades)
        if not trades:
            return result

        pnls = [t.pnl_pct for t in trades]
        result.total_trades = len(trades)
        result.profitable_trades = sum(1 for p in pnls if p > 0)
        result.win_rate = round(result.profitable_trades / result.total_trades * 100, 2)
        result.total_pnl_pct = round(sum(pnls), 2)
        result.avg_trade_pnl = round(np.mean(pnls), 4)
        result.max_win = round(max(pnls), 2) if pnls else 0
        result.max_loss = round(min(pnls), 2) if pnls else 0

        # Profit factor
        gross_profit = sum(p for p in pnls if p > 0)
        gross_loss = abs(sum(p for p in pnls if p < 0))
        result.profit_factor = round(gross_profit / gross_loss, 4) if gross_loss > 0 else 999.0

        # Max drawdown
        equity = [self.stake]
        for p in pnls:
            equity.append(equity[-1] * (1 + p / 100))
        peak = equity[0]
        max_dd = 0
        for e in equity:
            if e > peak:
                peak = e
            dd = (peak - e) / peak * 100
            if dd > max_dd:
                max_dd = dd
        result.max_drawdown_pct = round(max_dd, 2)

        # Sharpe ratio (annualized, assuming daily trades)
        if len(pnls) > 1 and np.std(pnls) > 0:
            result.sharpe_ratio = round(np.mean(pnls) / np.std(pnls) * np.sqrt(252), 4)

        return result


# ---------------------------------------------------------------------------
# Strategy Runner — run all combos and rank
# ---------------------------------------------------------------------------
def run_all_strategies(data: Dict[str, pd.DataFrame], strategies: list,
                       timeframe: str = "1h") -> List[BacktestResult]:
    """Run all strategies across all symbols and parameter combos."""
    bt = Backtester(stake=100.0)
    all_results: List[BacktestResult] = []

    for strat_name, strat_fn, param_grid in strategies:
        for params in param_grid:
            for symbol, df in data.items():
                if len(df) < 100:
                    continue
                result = bt.run(df, strat_fn, strat_name, symbol, timeframe, params)
                if result.total_trades >= 5:  # min trades filter
                    all_results.append(result)
                    print(f"  {strat_name} | {symbol} | P&L: {result.total_pnl_pct:+.1f}% | "
                          f"DD: {result.max_drawdown_pct:.1f}% | Trades: {result.total_trades} | "
                          f"Win: {result.win_rate:.0f}% | PF: {result.profit_factor:.2f}")

    # Sort by profit factor (filtered by drawdown < 30%)
    all_results.sort(key=lambda r: (
        r.profit_factor if r.max_drawdown_pct < 30 and r.profit_factor < 999 else 0
    ), reverse=True)

    return all_results


def save_results(results: List[BacktestResult], filename: str = "backtest_results.json"):
    """Save ranked results to JSON."""
    out = [r.to_dict() for r in results[:100]]  # top 100
    path = RESULTS_DIR / filename
    with open(path, "w") as f:
        json.dump(out, f, indent=2, default=str)
    print(f"\n✅ Saved {len(out)} results to {path}")

    # Also save CSV summary
    csv_path = RESULTS_DIR / filename.replace(".json", ".csv")
    if out:
        keys = out[0].keys()
        with open(csv_path, "w", newline="") as cf:
            w = csv.DictWriter(cf, fieldnames=keys)
            w.writeheader()
            w.writerows(out)
        print(f"✅ CSV summary: {csv_path}")

    return path
