#!/usr/bin/env python3
"""
CryptoPulse — Historical Data Downloader

Downloads 2-3 years of OHLCV data from Bybit and saves to local SQLite.
Run once, then evolve.py reads from local DB instead of API.

Usage:
  python3 data_downloader.py              # Download all pairs, all timeframes
  python3 data_downloader.py --days 1095  # 3 years
  python3 data_downloader.py --pair BTC/USDT --timeframe 4h
"""

import argparse
import json
import os
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path

import ccxt
import pandas as pd

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config" / "bybit_config.json"
DB_FILE = BASE_DIR / "data" / "historical.db"


def load_config():
    with open(CONFIG_FILE) as f:
        return json.load(f)


def init_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS ohlcv (
            symbol TEXT,
            timeframe TEXT,
            timestamp INTEGER,
            open REAL,
            high REAL,
            low REAL,
            close REAL,
            volume REAL,
            PRIMARY KEY (symbol, timeframe, timestamp)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS download_log (
            symbol TEXT,
            timeframe TEXT,
            last_downloaded TEXT,
            candle_count INTEGER,
            oldest_ts INTEGER,
            newest_ts INTEGER,
            PRIMARY KEY (symbol, timeframe)
        )
    """)
    conn.commit()
    return conn


def get_existing_range(conn, symbol, timeframe):
    """Get oldest and newest timestamps for a symbol/timeframe."""
    row = conn.execute(
        "SELECT MIN(timestamp), MAX(timestamp), COUNT(*) FROM ohlcv WHERE symbol=? AND timeframe=?",
        (symbol, timeframe)
    ).fetchone()
    return row[0], row[1], row[2]


def download_pair(exchange, conn, symbol, timeframe, days=730):
    """Download OHLCV data for one pair, paginating as needed."""
    tf_ms = {
        "1m": 60_000, "5m": 300_000, "15m": 900_000,
        "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000,
    }
    candle_ms = tf_ms.get(timeframe, 14_400_000)
    
    since = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)
    now_ms = int(datetime.utcnow().timestamp() * 1000)
    
    # Check what we already have
    oldest, newest, count = get_existing_range(conn, symbol, timeframe)
    
    if oldest and newest:
        # Only fetch what's missing: before oldest and after newest
        ranges = []
        if oldest > since:
            ranges.append(("backfill", since, oldest))
        if newest < now_ms - candle_ms * 2:
            ranges.append(("update", newest + candle_ms, now_ms))
        if not ranges:
            print(f"  ✅ {symbol} {timeframe} — {count} candles, up to date")
            return count
    else:
        ranges = [("full", since, now_ms)]

    total_new = 0
    for label, start, end in ranges:
        cursor = start
        while cursor < end:
            try:
                candles = exchange.fetch_ohlcv(symbol, timeframe, since=cursor, limit=1000)
                if not candles:
                    break
                
                rows = [(symbol, timeframe, c[0], c[1], c[2], c[3], c[4], c[5]) for c in candles]
                conn.executemany(
                    "INSERT OR REPLACE INTO ohlcv (symbol, timeframe, timestamp, open, high, low, close, volume) VALUES (?,?,?,?,?,?,?,?)",
                    rows
                )
                conn.commit()
                total_new += len(candles)
                
                last_ts = candles[-1][0]
                if last_ts <= cursor:
                    break  # No progress
                cursor = last_ts + candle_ms
                
                time.sleep(0.15)  # Rate limit
                
            except Exception as e:
                print(f"    ⚠️ {symbol} {label}: {e}")
                time.sleep(1)
                break
    
    _, _, final_count = get_existing_range(conn, symbol, timeframe)
    
    # Update download log
    conn.execute("""
        INSERT OR REPLACE INTO download_log (symbol, timeframe, last_downloaded, candle_count, oldest_ts, newest_ts)
        VALUES (?, ?, ?, ?, 
            (SELECT MIN(timestamp) FROM ohlcv WHERE symbol=? AND timeframe=?),
            (SELECT MAX(timestamp) FROM ohlcv WHERE symbol=? AND timeframe=?))
    """, (symbol, timeframe, datetime.utcnow().isoformat(), final_count, symbol, timeframe, symbol, timeframe))
    conn.commit()
    
    print(f"  📥 {symbol} {timeframe} — +{total_new} new, {final_count} total")
    return final_count


def load_from_db(symbol: str, timeframe: str, days: int = 730, db_path: Path = DB_FILE) -> pd.DataFrame:
    """Load OHLCV data from local SQLite. Use this in engine.py instead of API calls."""
    if not db_path.exists():
        return pd.DataFrame()
    
    conn = sqlite3.connect(str(db_path))
    since = int((datetime.utcnow() - timedelta(days=days)).timestamp() * 1000)
    
    df = pd.read_sql_query(
        "SELECT timestamp, open, high, low, close, volume FROM ohlcv WHERE symbol=? AND timeframe=? AND timestamp>=? ORDER BY timestamp",
        conn, params=(symbol, timeframe, since)
    )
    conn.close()
    
    if not df.empty:
        df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
    return df


def main():
    parser = argparse.ArgumentParser(description="Download historical OHLCV data")
    parser.add_argument("--days", type=int, default=730, help="Days of history (default: 730 = 2 years)")
    parser.add_argument("--pair", type=str, help="Single pair (e.g. BTC/USDT)")
    parser.add_argument("--timeframe", type=str, default="4h", help="Timeframe (default: 4h)")
    parser.add_argument("--db", type=str, default=str(DB_FILE), help="Database path")
    args = parser.parse_args()

    config = load_config()
    exchange = ccxt.bybit({
        "apiKey": config.get("api_key", ""),
        "secret": config.get("api_secret", ""),
        "options": {"defaultType": "spot"},
    })
    exchange.load_markets()

    conn = init_db(Path(args.db))
    pairs = [args.pair] if args.pair else config["trading_pairs"]
    
    print(f"\n📦 CryptoPulse Data Downloader")
    print(f"   Pairs: {len(pairs)} | Timeframe: {args.timeframe} | Days: {args.days}")
    print(f"   DB: {args.db}\n")

    total = 0
    for symbol in pairs:
        if symbol not in exchange.markets:
            print(f"  ⚠️ {symbol} — not on Bybit, skipping")
            continue
        count = download_pair(exchange, conn, symbol, args.timeframe, args.days)
        total += count

    # Summary
    print(f"\n{'='*50}")
    print(f"📊 Download complete: {total:,} total candles in DB")
    
    log = conn.execute("SELECT symbol, timeframe, candle_count, last_downloaded FROM download_log ORDER BY symbol").fetchall()
    for sym, tf, cnt, dt in log:
        print(f"   {sym} {tf}: {cnt} candles")
    
    db_size = os.path.getsize(args.db) / (1024 * 1024)
    print(f"\n   DB size: {db_size:.1f} MB")
    conn.close()


if __name__ == "__main__":
    main()
