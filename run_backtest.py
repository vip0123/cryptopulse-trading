#!/usr/bin/env python3
"""
CryptoPulse Alpha Bot — Main Runner
Usage: python3 run_backtest.py [--timeframe 1h] [--pairs BTC/USDT,ETH/USDT] [--top 20]
"""

import sys
import json
import argparse
from pathlib import Path
from datetime import datetime

# Add parent dir to path
sys.path.insert(0, str(Path(__file__).parent))

from engine import DataFetcher, load_config, run_all_strategies, save_results, RESULTS_DIR
from strategies.all_strategies import get_all_strategies


def main():
    parser = argparse.ArgumentParser(description="CryptoPulse Alpha Bot Backtester")
    parser.add_argument("--timeframe", default="1h", help="Candle timeframe (5m/15m/1h/4h/1d)")
    parser.add_argument("--pairs", default=None, help="Comma-separated pairs to test (default: all)")
    parser.add_argument("--top", type=int, default=20, help="Show top N results")
    parser.add_argument("--days", type=int, default=None, help="Override backtest period in days")
    args = parser.parse_args()

    config = load_config()
    if args.pairs:
        config["trading_pairs"] = [p.strip() for p in args.pairs.split(",")]
    if args.days:
        config["backtest_period_days"] = args.days

    print(f"\n{'='*70}")
    print(f"🤖 CRYPTOPULSE ALPHA BOT — BACKTEST ENGINE")
    print(f"{'='*70}")
    print(f"  Exchange:   Bybit")
    print(f"  Pairs:      {len(config['trading_pairs'])}")
    print(f"  Timeframe:  {args.timeframe}")
    print(f"  Period:     {config['backtest_period_days']} days")
    print(f"  Strategies: 8 × 4 param combos = 32 variants")
    print(f"  Total runs: 32 × {len(config['trading_pairs'])} pairs = {32 * len(config['trading_pairs'])}")
    print(f"{'='*70}\n")

    # 1. Fetch data
    print("📊 Step 1: Fetching historical data from Bybit …")
    fetcher = DataFetcher(config)
    data = fetcher.fetch_all_pairs(args.timeframe)
    print(f"  ✅ Got data for {len(data)}/{len(config['trading_pairs'])} pairs\n")

    if not data:
        print("❌ No data fetched. Check API keys and pair availability.")
        sys.exit(1)

    # 2. Run all strategies
    print("🧪 Step 2: Running backtests …\n")
    strategies = get_all_strategies()
    results = run_all_strategies(data, strategies, args.timeframe)

    # 3. Save results
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    filename = f"backtest_{args.timeframe}_{timestamp}.json"
    save_results(results, filename)

    # 4. Print leaderboard
    print(f"\n{'='*70}")
    print(f"🏆 TOP {min(args.top, len(results))} STRATEGIES")
    print(f"{'='*70}")
    print(f"{'Rank':>4} | {'Strategy':<22} | {'Pair':<12} | {'P&L%':>8} | {'DD%':>6} | {'Trades':>6} | {'Win%':>5} | {'PF':>6}")
    print(f"{'-'*4:>4}-+-{'-'*22:<22}-+-{'-'*12:<12}-+-{'-'*8:>8}-+-{'-'*6:>6}-+-{'-'*6:>6}-+-{'-'*5:>5}-+-{'-'*6:>6}")

    for i, r in enumerate(results[:args.top]):
        print(f"{i+1:>4} | {r.strategy_name:<22} | {r.symbol:<12} | "
              f"{r.total_pnl_pct:>+7.1f}% | {r.max_drawdown_pct:>5.1f}% | "
              f"{r.total_trades:>6} | {r.win_rate:>4.0f}% | {r.profit_factor:>6.2f}")

    # 5. Best strategy summary
    if results:
        best = results[0]
        print(f"\n{'='*70}")
        print(f"⭐ BEST STRATEGY")
        print(f"{'='*70}")
        print(f"  Name:            {best.strategy_name}")
        print(f"  Pair:            {best.symbol}")
        print(f"  Timeframe:       {best.timeframe}")
        print(f"  Parameters:      {json.dumps(best.params)}")
        print(f"  Total P&L:       {best.total_pnl_pct:+.2f}%")
        print(f"  Max Drawdown:    {best.max_drawdown_pct:.2f}%")
        print(f"  Total Trades:    {best.total_trades}")
        print(f"  Profitable:      {best.profitable_trades} ({best.win_rate:.1f}%)")
        print(f"  Profit Factor:   {best.profit_factor:.4f}")
        print(f"  Sharpe Ratio:    {best.sharpe_ratio:.4f}")
        print(f"  Avg Trade P&L:   {best.avg_trade_pnl:+.4f}%")
        print(f"  Max Win:         {best.max_win:+.2f}%")
        print(f"  Max Loss:        {best.max_loss:+.2f}%")
        print(f"{'='*70}\n")

    print(f"📁 Full results: {RESULTS_DIR}/{filename}")
    return results


if __name__ == "__main__":
    main()
