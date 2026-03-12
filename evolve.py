#!/usr/bin/env python3
"""
CryptoPulse Alpha Bot — Self-Evolving Strategy Engine (v2)

This system automatically:
1. Runs all strategies across all pairs/timeframes
2. Compares results against previous best versions
3. Promotes new versions ONLY when they beat prior metrics:
   - total P&L, max drawdown, total trades, profitable trades, profit factor
4. Logs version history for audit trail
5. Outputs the "Active Bot" config for production use

The engine runs on a schedule (daily cron) and self-improves over time by:
- Expanding parameter search space around winning params
- Testing new indicator combinations
- Walk-forward validation (train/test split)
"""

import json
import os
import sys
import time
import hashlib
from datetime import datetime, timedelta
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional, Tuple
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).parent))

from engine import DataFetcher, load_config, Backtester, add_indicators, BacktestResult, RESULTS_DIR
from strategies.all_strategies import get_all_strategies

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).parent
VERSIONS_DIR = BASE_DIR / "versions"
VERSIONS_DIR.mkdir(exist_ok=True)
ACTIVE_BOT_FILE = BASE_DIR / "active_bot.json"
EVOLUTION_LOG = BASE_DIR / "evolution_log.json"


# ---------------------------------------------------------------------------
# Version Record
# ---------------------------------------------------------------------------
@dataclass
class BotVersion:
    version: str           # e.g. "v1.0", "v1.1"
    strategy_name: str
    symbol: str
    timeframe: str
    params: dict
    total_pnl_pct: float
    max_drawdown_pct: float
    total_trades: int
    profitable_trades: int
    win_rate: float
    profit_factor: float
    sharpe_ratio: float
    created_at: str
    promoted: bool = False
    promotion_reason: str = ""

    def to_dict(self):
        return asdict(self)

    def score(self) -> float:
        """Composite score for ranking. Higher = better."""
        # Weighted: profit_factor (35%), P&L (25%), win_rate (20%), low drawdown (20%)
        dd_score = max(0, 100 - self.max_drawdown_pct * 2)  # lower DD = higher score
        return (
            self.profit_factor * 35 +
            min(self.total_pnl_pct, 200) * 0.25 +
            self.win_rate * 0.20 +
            dd_score * 0.20
        )


# ---------------------------------------------------------------------------
# Version Manager
# ---------------------------------------------------------------------------
class VersionManager:
    def __init__(self):
        self.log = self._load_log()

    def _load_log(self) -> List[dict]:
        if EVOLUTION_LOG.exists():
            with open(EVOLUTION_LOG) as f:
                return json.load(f)
        return []

    def _save_log(self):
        with open(EVOLUTION_LOG, "w") as f:
            json.dump(self.log, f, indent=2, default=str)

    def get_active_bot(self) -> Optional[dict]:
        if ACTIVE_BOT_FILE.exists():
            with open(ACTIVE_BOT_FILE) as f:
                return json.load(f)
        return None

    def get_next_version(self) -> str:
        if not self.log:
            return "v1.0"
        # Find last promoted version (skip rejected entries)
        for entry in reversed(self.log):
            v = entry.get("version", "")
            if v.startswith("v") and "." in v:
                parts = v.replace("v", "").split(".")
                try:
                    major, minor = int(parts[0]), int(parts[1])
                    return f"v{major}.{minor + 1}"
                except ValueError:
                    continue
        return "v1.0"

    # Minimum thresholds a new bot version must beat
    MIN_THRESHOLDS = {
        "total_pnl_pct": 16.15,
        "max_drawdown_pct": 7.86,   # must be <= this
        "total_trades": 7,
        "win_rate": 57.1,
        "profit_factor": 2.35,
        "sharpe_ratio": 6.53,
    }

    def should_promote(self, candidate: BacktestResult, current: Optional[dict]) -> Tuple[bool, str]:
        """
        Promote if the candidate beats ALL absolute minimum thresholds
        AND (if a current bot exists) improves on at least 1 metric.
        
        Thresholds:
        - P&L >= 16.15%
        - Max DD <= 7.86%
        - Trades >= 7
        - Win Rate >= 57.1%
        - Profit Factor >= 2.35
        - Sharpe >= 6.53
        """
        if current is None:
            return True, "First version — auto-promoted"

        # Step 1: Must beat ALL absolute minimums
        failures = []
        passing = []
        
        checks = [
            ("total_pnl_pct", candidate.total_pnl_pct, self.MIN_THRESHOLDS["total_pnl_pct"], ">="),
            ("max_drawdown_pct", candidate.max_drawdown_pct, self.MIN_THRESHOLDS["max_drawdown_pct"], "<="),
            ("total_trades", candidate.total_trades, self.MIN_THRESHOLDS["total_trades"], ">="),
            ("win_rate", candidate.win_rate, self.MIN_THRESHOLDS["win_rate"], ">="),
            ("profit_factor", candidate.profit_factor, self.MIN_THRESHOLDS["profit_factor"], ">="),
            ("sharpe_ratio", candidate.sharpe_ratio, self.MIN_THRESHOLDS["sharpe_ratio"], ">="),
        ]

        for name, new_val, threshold, op in checks:
            if op == ">=":
                if new_val >= threshold:
                    passing.append(f"{name}: {new_val:.2f} ✓")
                else:
                    failures.append(f"{name}: {new_val:.2f} < {threshold} (min)")
            elif op == "<=":
                if new_val <= threshold:
                    passing.append(f"{name}: {new_val:.2f} ✓")
                else:
                    failures.append(f"{name}: {new_val:.2f} > {threshold} (max)")

        if failures:
            return False, f"Below minimum thresholds: {'; '.join(failures)}"

        # Step 2: Must improve on at least 1 metric vs current bot
        improvements = []
        current_checks = [
            ("total_pnl_pct", candidate.total_pnl_pct, current.get("total_pnl_pct", 0), ">="),
            ("max_drawdown_pct", candidate.max_drawdown_pct, current.get("max_drawdown_pct", 100), "<="),
            ("profit_factor", candidate.profit_factor, current.get("profit_factor", 0), ">="),
            ("sharpe_ratio", candidate.sharpe_ratio, current.get("sharpe_ratio", 0), ">="),
        ]

        for name, new_val, old_val, op in current_checks:
            if op == ">=" and new_val > old_val:
                improvements.append(f"{name}: {old_val:.2f} → {new_val:.2f}")
            elif op == "<=" and new_val < old_val:
                improvements.append(f"{name}: {old_val:.2f} → {new_val:.2f}")

        if not improvements:
            return False, f"Meets thresholds but no improvement over current ({current.get('strategy_name')})"

        return True, f"Beats all thresholds + improved: {'; '.join(improvements)}"

    def promote(self, result: BacktestResult, reason: str):
        """Promote a new version as the active bot."""
        version = self.get_next_version()

        bot_version = BotVersion(
            version=version,
            strategy_name=result.strategy_name,
            symbol=result.symbol,
            timeframe=result.timeframe,
            params=result.params,
            total_pnl_pct=result.total_pnl_pct,
            max_drawdown_pct=result.max_drawdown_pct,
            total_trades=result.total_trades,
            profitable_trades=result.profitable_trades,
            win_rate=result.win_rate,
            profit_factor=result.profit_factor,
            sharpe_ratio=result.sharpe_ratio,
            created_at=datetime.utcnow().isoformat(),
            promoted=True,
            promotion_reason=reason,
        )

        # Save as active bot
        active = bot_version.to_dict()
        with open(ACTIVE_BOT_FILE, "w") as f:
            json.dump(active, f, indent=2)

        # Save version snapshot
        ver_file = VERSIONS_DIR / f"{version}.json"
        with open(ver_file, "w") as f:
            json.dump(active, f, indent=2)

        # Append to evolution log
        self.log.append(active)
        self._save_log()

        print(f"\n🚀 PROMOTED: {version} — {result.strategy_name} on {result.symbol}")
        print(f"   Reason: {reason}")
        print(f"   P&L: {result.total_pnl_pct:+.2f}% | DD: {result.max_drawdown_pct:.2f}% | "
              f"PF: {result.profit_factor:.2f} | Trades: {result.total_trades} | "
              f"Win: {result.win_rate:.0f}%")

        return bot_version

    def log_rejection(self, result: BacktestResult, reason: str):
        """Log a candidate that didn't beat the current version."""
        entry = {
            "version": "rejected",
            "strategy_name": result.strategy_name,
            "symbol": result.symbol,
            "timeframe": result.timeframe,
            "params": result.params,
            "total_pnl_pct": result.total_pnl_pct,
            "max_drawdown_pct": result.max_drawdown_pct,
            "total_trades": result.total_trades,
            "profitable_trades": result.profitable_trades,
            "profit_factor": result.profit_factor,
            "rejected_at": datetime.utcnow().isoformat(),
            "rejection_reason": reason,
        }
        self.log.append(entry)
        self._save_log()


# ---------------------------------------------------------------------------
# Parameter Evolution — expand search around winning params
# ---------------------------------------------------------------------------
def evolve_params(winning_params: dict, strategy_name: str) -> List[dict]:
    """Generate neighboring parameter combos around the winning set."""
    evolved = []
    base = deepcopy(winning_params)

    # Define which params to mutate per strategy
    numeric_params = {k: v for k, v in base.items() if isinstance(v, (int, float)) and k != "allow_short"}

    for key, val in numeric_params.items():
        for delta_pct in [-0.2, -0.1, 0.1, 0.2]:  # ±10%, ±20%
            new_params = deepcopy(base)
            new_val = val * (1 + delta_pct)
            # Keep integers as integers
            if isinstance(val, int):
                new_val = max(1, int(round(new_val)))
            else:
                new_val = round(new_val, 4)
            new_params[key] = new_val
            evolved.append(new_params)

    # Remove duplicates
    seen = set()
    unique = []
    for p in evolved:
        h = hashlib.md5(json.dumps(p, sort_keys=True).encode()).hexdigest()
        if h not in seen:
            seen.add(h)
            unique.append(p)

    return unique


# ---------------------------------------------------------------------------
# Walk-Forward Validation
# ---------------------------------------------------------------------------
def walk_forward_test(df, strategy_fn, strategy_name, symbol, timeframe, params,
                      train_ratio=0.7) -> Tuple[BacktestResult, BacktestResult]:
    """Split data into train/test, backtest both, return (train_result, test_result)."""
    split_idx = int(len(df) * train_ratio)
    train_df = df.iloc[:split_idx].copy().reset_index(drop=True)
    test_df = df.iloc[split_idx:].copy().reset_index(drop=True)

    bt = Backtester(stake=100.0)
    train_result = bt.run(train_df, strategy_fn, strategy_name, symbol, timeframe, params)
    test_result = bt.run(test_df, strategy_fn, f"{strategy_name}_OOS", symbol, timeframe, params)

    return train_result, test_result


# ---------------------------------------------------------------------------
# Main Evolution Runner
# ---------------------------------------------------------------------------
def run_evolution(pairs: List[str] = None, timeframe: str = "4h", days: int = 730):
    """
    Full evolution cycle:
    1. Fetch data
    2. Run all strategies + evolved params from prior winners
    3. Walk-forward validate top candidates
    4. Promote if better than current active bot
    """
    config = load_config()
    if pairs:
        config["trading_pairs"] = pairs
    config["backtest_period_days"] = days

    vm = VersionManager()
    current_bot = vm.get_active_bot()

    print(f"\n{'='*70}")
    print(f"🧬 CRYPTOPULSE ALPHA BOT — EVOLUTION CYCLE")
    print(f"{'='*70}")
    if current_bot:
        print(f"  Current Active: {current_bot['version']} — {current_bot['strategy_name']}")
        print(f"  Current P&L: {current_bot['total_pnl_pct']:+.2f}% | PF: {current_bot['profit_factor']:.2f}")
    else:
        print(f"  No active bot — first run!")
    print(f"{'='*70}\n")

    # 0. Clean stale cache (>24h old)
    import glob as _glob
    for _csv in _glob.glob(str(BASE_DIR / "data" / "*.csv")):
        try:
            if (time.time() - os.path.getmtime(_csv)) / 3600 > 24:
                os.remove(_csv)
                print(f"  🗑️ Cleaned stale: {os.path.basename(_csv)}")
        except: pass

    # 1. Fetch data
    print("📊 Fetching data …")
    fetcher = DataFetcher(config)
    data = fetcher.fetch_all_pairs(timeframe)
    if not data:
        print("❌ No data fetched.")
        return

    # 2. Build strategy list (base + evolved)
    strategies = get_all_strategies()

    # If we have a winner, evolve its params
    if current_bot:
        winner_strategy = current_bot["strategy_name"]
        winner_params = current_bot["params"]
        evolved = evolve_params(winner_params, winner_strategy)
        if evolved:
            # Find the matching strategy function
            for name, fn, _ in strategies:
                if name == winner_strategy:
                    strategies.append((f"{name}_evolved", fn, evolved))
                    print(f"  🧬 Added {len(evolved)} evolved param combos from {winner_strategy}")
                    break

    # 3. Run all backtests
    print("\n🧪 Running backtests …\n")
    bt = Backtester(stake=100.0)
    all_results: List[BacktestResult] = []

    for strat_name, strat_fn, param_grid in strategies:
        for params in param_grid:
            for symbol, df in data.items():
                if len(df) < 100:
                    continue
                result = bt.run(df, strat_fn, strat_name, symbol, timeframe, params)
                if result.total_trades >= 5 and result.profit_factor > 0:
                    all_results.append(result)

    all_results.sort(key=lambda r: (
        r.profit_factor if r.max_drawdown_pct < 30 and r.profit_factor < 999 else 0
    ), reverse=True)

    print(f"\n  Total valid results: {len(all_results)}")

    if not all_results:
        print("❌ No valid results.")
        return

    # 4. Walk-forward validate top 5 candidates
    print("\n🔬 Walk-forward validation on top 5 …\n")
    validated = []
    for candidate in all_results[:5]:
        # Find strategy function
        strat_fn = None
        for name, fn, _ in get_all_strategies():
            if name == candidate.strategy_name or candidate.strategy_name.startswith(name):
                strat_fn = fn
                break
        if strat_fn is None:
            continue

        df = data.get(candidate.symbol)
        if df is None or len(df) < 100:
            continue

        train_r, test_r = walk_forward_test(
            df, strat_fn, candidate.strategy_name, candidate.symbol, timeframe, candidate.params
        )

        # Only keep if out-of-sample is also profitable
        if test_r.total_pnl_pct > 0 and test_r.profit_factor > 1.0:
            validated.append((candidate, test_r))
            print(f"  ✅ {candidate.strategy_name} on {candidate.symbol}")
            print(f"     Train: P&L {train_r.total_pnl_pct:+.1f}% PF {train_r.profit_factor:.2f}")
            print(f"     Test:  P&L {test_r.total_pnl_pct:+.1f}% PF {test_r.profit_factor:.2f}")
        else:
            print(f"  ❌ {candidate.strategy_name} on {candidate.symbol} — failed OOS validation")

    if not validated:
        print("\n⚠️ No candidates passed walk-forward validation.")
        # Still try to promote the best raw result if no active bot
        if current_bot is None and all_results:
            best = all_results[0]
            vm.promote(best, "First version (no OOS validation)")
        return

    # 5. Try to promote the best validated candidate
    best_candidate, best_oos = validated[0]
    should_promote, reason = vm.should_promote(best_candidate, current_bot)

    if should_promote:
        new_bot = vm.promote(best_candidate, reason)
        # Write promotion announcement
        announce = BASE_DIR / "promotion_announcement.json"
        prev = None
        for e in reversed(vm.log[:-1]):
            if e.get("promoted"): prev = e; break
        import json as _json
        with open(announce, "w") as _af:
            _json.dump({"new": new_bot.to_dict() if hasattr(new_bot, "to_dict") else new_bot, "previous": prev, "promoted_at": datetime.utcnow().isoformat()}, _af, indent=2, default=str)
        print("📢 Promotion announcement written")

        # Trigger announcement immediately (Telegram, X, Discord)
        import urllib.request
        announce_url = "https://cryptopulse.uno/api/cron/bot-announce?secret=cpAdmin2026x76d8f083"
        try:
            req = urllib.request.Request(announce_url, method="GET")
            resp = urllib.request.urlopen(req, timeout=30)
            result = resp.read().decode()
            print(f"📢 Announcement posted! Response: {result[:200]}")
        except Exception as _e:
            print(f"⚠️ Announcement trigger failed: {_e} (will retry via 3:30AM cron)")
    else:
        vm.log_rejection(best_candidate, reason)
        print(f"\n⏸️ No promotion: {reason}")
        print(f"  Candidate: {best_candidate.strategy_name} P&L:{best_candidate.total_pnl_pct:+.1f}%")
        if current_bot:
            print(f"  Current:   {current_bot['strategy_name']} P&L:{current_bot['total_pnl_pct']:+.1f}%")

    # 6. Print leaderboard
    print(f"\n{'='*70}")
    print(f"🏆 TOP 10 STRATEGIES THIS CYCLE")
    print(f"{'='*70}")
    for i, r in enumerate(all_results[:10]):
        print(f"  {i+1}. {r.strategy_name:<22} {r.symbol:<12} "
              f"P&L:{r.total_pnl_pct:+7.1f}% DD:{r.max_drawdown_pct:5.1f}% "
              f"PF:{r.profit_factor:6.2f} Win:{r.win_rate:4.0f}%")

    # 7. Save full results
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    results_file = RESULTS_DIR / f"evolution_{timestamp}.json"
    results_data = [r.to_dict() for r in all_results[:50]]
    with open(results_file, "w") as f:
        json.dump(results_data, f, indent=2, default=str)

    active = vm.get_active_bot()
    if active:
        print(f"\n🤖 ACTIVE BOT: {active['version']} — {active['strategy_name']} on {active['symbol']}")
        print(f"   P&L: {active['total_pnl_pct']:+.2f}% | DD: {active['max_drawdown_pct']:.2f}% | "
              f"PF: {active['profit_factor']:.2f} | Win: {active['win_rate']:.0f}%")

    return all_results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="CryptoPulse Alpha Bot Evolution")
    parser.add_argument("--pairs", default=None, help="Comma-separated pairs")
    parser.add_argument("--timeframe", default="4h")
    parser.add_argument("--days", type=int, default=730)
    args = parser.parse_args()

    pairs = [p.strip() for p in args.pairs.split(",")] if args.pairs else None
    run_evolution(pairs, args.timeframe, args.days)
