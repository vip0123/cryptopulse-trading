#!/usr/bin/env python3
"""
CryptoPulse Alpha Bot — 8 Trading Strategies (Expanded Params)
Each strategy returns a DataFrame with a 'signal' column: 1=buy, -1=sell, 0=hold
"""

import pandas as pd
import numpy as np


def strategy_rsi(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    buy_level = params.get("rsi_buy", 30)
    sell_level = params.get("rsi_sell", 70)
    df["signal"] = 0
    df.loc[df["rsi"] < buy_level, "signal"] = 1
    df.loc[df["rsi"] > sell_level, "signal"] = -1
    return df


def strategy_ema_cross(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    fast = params.get("fast_ema", 9)
    slow = params.get("slow_ema", 21)
    c = df["close"]
    ema_fast = c.ewm(span=fast, adjust=False).mean()
    ema_slow = c.ewm(span=slow, adjust=False).mean()
    df["signal"] = 0
    cross_up = (ema_fast > ema_slow) & (ema_fast.shift(1) <= ema_slow.shift(1))
    cross_down = (ema_fast < ema_slow) & (ema_fast.shift(1) >= ema_slow.shift(1))
    df.loc[cross_up, "signal"] = 1
    df.loc[cross_down, "signal"] = -1
    return df


def strategy_bb_bounce(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    df["signal"] = 0
    rsi_thresh = params.get("rsi_confirm", 40)
    df.loc[(df["close"] <= df["bb_lower"]) & (df["rsi"] < rsi_thresh), "signal"] = 1
    df.loc[(df["close"] >= df["bb_upper"]) & (df["rsi"] > (100 - rsi_thresh)), "signal"] = -1
    return df


def strategy_macd_volume(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    vol_mult = params.get("vol_multiplier", 1.5)
    df["signal"] = 0
    macd_cross_up = (df["macd"] > df["macd_signal"]) & (df["macd"].shift(1) <= df["macd_signal"].shift(1))
    macd_cross_down = (df["macd"] < df["macd_signal"]) & (df["macd"].shift(1) >= df["macd_signal"].shift(1))
    vol_high = df["vol_ratio"] > vol_mult
    df.loc[macd_cross_up & vol_high, "signal"] = 1
    df.loc[macd_cross_down, "signal"] = -1
    return df


def strategy_breakout(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    lookback = params.get("lookback", 20)
    df["signal"] = 0
    high_n = df["high"].rolling(lookback).max()
    low_n = df["low"].rolling(lookback).min()
    df.loc[(df["close"] > high_n.shift(1)), "signal"] = 1
    df.loc[(df["close"] < low_n.shift(1)), "signal"] = -1
    return df


def strategy_mean_reversion(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    rsi_low = params.get("rsi_low", 25)
    rsi_high = params.get("rsi_high", 75)
    df["signal"] = 0
    df.loc[(df["rsi"] < rsi_low) & (df["close"] < df["bb_lower"]), "signal"] = 1
    df.loc[(df["rsi"] > rsi_high) & (df["close"] > df["bb_upper"]), "signal"] = -1
    return df


def strategy_triple_ema(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    df["signal"] = 0
    bullish = (df["ema_9"] > df["ema_21"]) & (df["ema_21"] > df["ema_50"])
    bearish = (df["ema_9"] < df["ema_21"]) & (df["ema_21"] < df["ema_50"])
    momentum = df["close"] > df["close"].shift(1) + df["atr"] * 0.5
    df.loc[bullish & momentum, "signal"] = 1
    df.loc[bearish, "signal"] = -1
    return df


def strategy_volume_rsi(df: pd.DataFrame, params: dict) -> pd.DataFrame:
    vol_mult = params.get("vol_mult", 2.0)
    rsi_min = params.get("rsi_min", 40)
    rsi_max = params.get("rsi_max", 65)
    df["signal"] = 0
    vol_spike = df["vol_ratio"] > vol_mult
    rsi_ok = (df["rsi"] > rsi_min) & (df["rsi"] < rsi_max)
    price_up = df["close"] > df["close"].shift(1)
    df.loc[vol_spike & rsi_ok & price_up, "signal"] = 1
    df.loc[df["rsi"] > 75, "signal"] = -1
    return df


def get_all_strategies():
    """Return list of (name, function, parameter_grid) tuples — 8+ combos each."""
    return [
        ("RSI_Reversal", strategy_rsi, [
            {"rsi_buy": 25, "rsi_sell": 75, "stop_loss": 3, "take_profit": 6},
            {"rsi_buy": 30, "rsi_sell": 70, "stop_loss": 5, "take_profit": 10},
            {"rsi_buy": 20, "rsi_sell": 80, "stop_loss": 4, "take_profit": 8},
            {"rsi_buy": 35, "rsi_sell": 65, "stop_loss": 3, "take_profit": 5},
            {"rsi_buy": 28, "rsi_sell": 72, "stop_loss": 3, "take_profit": 7},
            {"rsi_buy": 22, "rsi_sell": 78, "stop_loss": 5, "take_profit": 12},
            {"rsi_buy": 32, "rsi_sell": 68, "stop_loss": 4, "take_profit": 9},
            {"rsi_buy": 18, "rsi_sell": 82, "stop_loss": 6, "take_profit": 15},
        ]),
        ("EMA_Crossover", strategy_ema_cross, [
            {"fast_ema": 9, "slow_ema": 21, "stop_loss": 4, "take_profit": 8},
            {"fast_ema": 5, "slow_ema": 13, "stop_loss": 3, "take_profit": 6},
            {"fast_ema": 12, "slow_ema": 26, "stop_loss": 5, "take_profit": 10},
            {"fast_ema": 8, "slow_ema": 34, "stop_loss": 5, "take_profit": 12},
            {"fast_ema": 7, "slow_ema": 20, "stop_loss": 3, "take_profit": 7},
            {"fast_ema": 10, "slow_ema": 30, "stop_loss": 4, "take_profit": 10},
            {"fast_ema": 6, "slow_ema": 18, "stop_loss": 3, "take_profit": 8},
            {"fast_ema": 15, "slow_ema": 50, "stop_loss": 6, "take_profit": 15},
        ]),
        ("BB_Bounce", strategy_bb_bounce, [
            {"rsi_confirm": 35, "stop_loss": 3, "take_profit": 6},
            {"rsi_confirm": 40, "stop_loss": 4, "take_profit": 8},
            {"rsi_confirm": 30, "stop_loss": 5, "take_profit": 10},
            {"rsi_confirm": 45, "stop_loss": 3, "take_profit": 5},
            {"rsi_confirm": 25, "stop_loss": 4, "take_profit": 12},
            {"rsi_confirm": 38, "stop_loss": 3, "take_profit": 7},
            {"rsi_confirm": 42, "stop_loss": 5, "take_profit": 9},
            {"rsi_confirm": 33, "stop_loss": 6, "take_profit": 15},
        ]),
        ("MACD_Volume", strategy_macd_volume, [
            {"vol_multiplier": 1.5, "stop_loss": 4, "take_profit": 8},
            {"vol_multiplier": 2.0, "stop_loss": 5, "take_profit": 10},
            {"vol_multiplier": 1.2, "stop_loss": 3, "take_profit": 6},
            {"vol_multiplier": 2.5, "stop_loss": 5, "take_profit": 12},
            {"vol_multiplier": 1.3, "stop_loss": 3, "take_profit": 7},
            {"vol_multiplier": 1.8, "stop_loss": 4, "take_profit": 9},
            {"vol_multiplier": 3.0, "stop_loss": 6, "take_profit": 15},
            {"vol_multiplier": 1.0, "stop_loss": 2, "take_profit": 5},
        ]),
        ("Breakout_20d", strategy_breakout, [
            {"lookback": 20, "stop_loss": 5, "take_profit": 10},
            {"lookback": 10, "stop_loss": 3, "take_profit": 8},
            {"lookback": 30, "stop_loss": 6, "take_profit": 15},
            {"lookback": 14, "stop_loss": 4, "take_profit": 10},
            {"lookback": 7, "stop_loss": 2, "take_profit": 5},
            {"lookback": 25, "stop_loss": 5, "take_profit": 12},
            {"lookback": 40, "stop_loss": 7, "take_profit": 18},
            {"lookback": 12, "stop_loss": 3, "take_profit": 7},
        ]),
        ("Mean_Reversion", strategy_mean_reversion, [
            {"rsi_low": 25, "rsi_high": 75, "stop_loss": 4, "take_profit": 8},
            {"rsi_low": 20, "rsi_high": 80, "stop_loss": 5, "take_profit": 10},
            {"rsi_low": 30, "rsi_high": 70, "stop_loss": 3, "take_profit": 6},
            {"rsi_low": 22, "rsi_high": 78, "stop_loss": 4, "take_profit": 12},
            {"rsi_low": 18, "rsi_high": 82, "stop_loss": 6, "take_profit": 15},
            {"rsi_low": 28, "rsi_high": 72, "stop_loss": 3, "take_profit": 7},
            {"rsi_low": 24, "rsi_high": 76, "stop_loss": 5, "take_profit": 9},
            {"rsi_low": 15, "rsi_high": 85, "stop_loss": 5, "take_profit": 10},
        ]),
        ("Triple_EMA", strategy_triple_ema, [
            {"atr_mult": 1.5, "stop_loss": 5, "take_profit": 10},
            {"atr_mult": 1.0, "stop_loss": 4, "take_profit": 8},
            {"atr_mult": 2.0, "stop_loss": 6, "take_profit": 12},
            {"atr_mult": 0.5, "stop_loss": 3, "take_profit": 6},
            {"atr_mult": 0.3, "stop_loss": 2, "take_profit": 5},
            {"atr_mult": 1.2, "stop_loss": 4, "take_profit": 9},
            {"atr_mult": 1.8, "stop_loss": 5, "take_profit": 14},
            {"atr_mult": 2.5, "stop_loss": 7, "take_profit": 18},
        ]),
        ("Volume_RSI_Momentum", strategy_volume_rsi, [
            {"vol_mult": 2.0, "rsi_min": 40, "rsi_max": 65, "stop_loss": 4, "take_profit": 8},
            {"vol_mult": 1.5, "rsi_min": 35, "rsi_max": 60, "stop_loss": 3, "take_profit": 6},
            {"vol_mult": 2.5, "rsi_min": 45, "rsi_max": 70, "stop_loss": 5, "take_profit": 10},
            {"vol_mult": 3.0, "rsi_min": 40, "rsi_max": 60, "stop_loss": 5, "take_profit": 12},
            {"vol_mult": 1.8, "rsi_min": 38, "rsi_max": 62, "stop_loss": 3, "take_profit": 7},
            {"vol_mult": 2.2, "rsi_min": 42, "rsi_max": 68, "stop_loss": 4, "take_profit": 9},
            {"vol_mult": 1.3, "rsi_min": 30, "rsi_max": 55, "stop_loss": 3, "take_profit": 5},
            {"vol_mult": 3.5, "rsi_min": 45, "rsi_max": 65, "stop_loss": 6, "take_profit": 15},
        ]),
    ]
