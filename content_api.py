#!/usr/bin/env python3
"""
CryptoPulse Alpha Bot — Daily Content & Signal API

Generates daily marketing content from the active bot's performance
for Twitter, Telegram, Discord — WITHOUT exposing strategy logic.

Users see RESULTS (signals, P&L, win rate) but never the code/params.
"""

import json
import sys
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).parent
ACTIVE_BOT_FILE = BASE_DIR / "active_bot.json"
EVOLUTION_LOG = BASE_DIR / "evolution_log.json"


def load_active_bot() -> dict:
    if not ACTIVE_BOT_FILE.exists():
        return None
    with open(ACTIVE_BOT_FILE) as f:
        return json.load(f)


def load_evolution_log() -> list:
    if not EVOLUTION_LOG.exists():
        return []
    with open(EVOLUTION_LOG) as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Public API response (safe to expose — NO strategy internals)
# ---------------------------------------------------------------------------
def get_public_bot_status() -> dict:
    """Returns bot performance data safe for public display."""
    bot = load_active_bot()
    if not bot:
        return {"status": "no_active_bot"}

    log = load_evolution_log()
    promoted = [e for e in log if e.get("promoted")]

    return {
        "status": "active",
        "version": bot["version"],
        "asset": bot["symbol"],
        "timeframe": bot["timeframe"],
        "performance": {
            "total_pnl_pct": bot["total_pnl_pct"],
            "max_drawdown_pct": bot["max_drawdown_pct"],
            "total_trades": bot["total_trades"],
            "profitable_trades": bot["profitable_trades"],
            "win_rate": bot["win_rate"],
            "profit_factor": bot["profit_factor"],
            "sharpe_ratio": bot["sharpe_ratio"],
        },
        "evolution": {
            "total_versions": len(promoted),
            "last_updated": bot.get("created_at"),
        },
        # NEVER expose: strategy_name, params, or any strategy logic
    }


# ---------------------------------------------------------------------------
# Signal Generator (for paid subscribers only)
# ---------------------------------------------------------------------------
def get_current_signal() -> dict:
    """
    Returns the current trade signal based on the active bot.
    This is what paid users see — action (BUY/SELL/HOLD) without knowing why.
    """
    bot = load_active_bot()
    if not bot:
        return {"signal": "HOLD", "reason": "Bot initializing"}

    # In production, this would run the active strategy on live data
    # and return the real-time signal
    return {
        "signal": "PENDING",
        "asset": bot["symbol"],
        "timeframe": bot["timeframe"],
        "bot_version": bot["version"],
        "note": "Connect to live data feed to generate real-time signals",
    }


# ---------------------------------------------------------------------------
# Social Media Content Templates
# ---------------------------------------------------------------------------
def generate_twitter_post() -> str:
    bot = load_active_bot()
    if not bot:
        return None

    log = load_evolution_log()
    promoted = [e for e in log if e.get("promoted")]

    templates = [
        (
            f"🤖 CryptoPulse Alpha Bot {bot['version']} — Daily Update\n\n"
            f"📊 {bot['symbol']} | {bot['timeframe']} timeframe\n"
            f"✅ P&L: {bot['total_pnl_pct']:+.1f}%\n"
            f"📉 Max Drawdown: {bot['max_drawdown_pct']:.1f}%\n"
            f"🎯 Win Rate: {bot['win_rate']:.0f}% ({bot['profitable_trades']}/{bot['total_trades']} trades)\n"
            f"⚡ Profit Factor: {bot['profit_factor']:.2f}\n\n"
            f"The bot has evolved through {len(promoted)} versions, each one beating the last.\n\n"
            f"🔓 Get live signals → cryptopulse.uno/bot\n"
            f"#crypto #trading #algotrading #bitcoin"
        ),
        (
            f"Our AI trading bot just upgraded to {bot['version']} 🧬\n\n"
            f"It only promotes itself when ALL metrics improve:\n"
            f"• Higher P&L ✅\n"
            f"• Lower drawdown ✅\n"
            f"• More profitable trades ✅\n"
            f"• Better profit factor ✅\n\n"
            f"Current stats on {bot['symbol']}:\n"
            f"P&L: {bot['total_pnl_pct']:+.1f}% | Win: {bot['win_rate']:.0f}% | PF: {bot['profit_factor']:.2f}\n\n"
            f"No scripts to copy. No Pine code to steal.\n"
            f"Just signals that work. → cryptopulse.uno/bot"
        ),
        (
            f"Most trading bots stay the same forever.\n\n"
            f"Ours evolves daily. 🧬\n\n"
            f"CryptoPulse Alpha Bot {bot['version']}:\n"
            f"• Tests 32+ strategy variants across 20 pairs\n"
            f"• Walk-forward validates on unseen data\n"
            f"• Promotes ONLY when it beats itself\n\n"
            f"Result: {bot['total_pnl_pct']:+.1f}% P&L with {bot['max_drawdown_pct']:.1f}% max drawdown\n\n"
            f"Subscribe for signals 👇\n"
            f"cryptopulse.uno/pricing"
        ),
    ]

    # Rotate by day of month
    idx = datetime.utcnow().day % len(templates)
    return templates[idx]


def generate_telegram_post() -> str:
    bot = load_active_bot()
    if not bot:
        return None

    return (
        f"🤖 *Alpha Bot {bot['version']} — Daily Report*\n\n"
        f"📊 *{bot['symbol']}* | {bot['timeframe']}\n\n"
        f"┌ Total P&L: `{bot['total_pnl_pct']:+.2f}%`\n"
        f"├ Max Drawdown: `{bot['max_drawdown_pct']:.2f}%`\n"
        f"├ Trades: `{bot['total_trades']}` ({bot['profitable_trades']} profitable)\n"
        f"├ Win Rate: `{bot['win_rate']:.1f}%`\n"
        f"├ Profit Factor: `{bot['profit_factor']:.2f}`\n"
        f"└ Sharpe Ratio: `{bot['sharpe_ratio']:.2f}`\n\n"
        f"🧬 Self-evolved through multiple versions\n"
        f"Each version must beat ALL prior metrics to go live.\n\n"
        f"🔔 [Get live trade signals](https://cryptopulse.uno/pricing)\n"
        f"📱 Subscribe → never miss an alpha signal"
    )


def generate_discord_embed() -> dict:
    bot = load_active_bot()
    if not bot:
        return None

    return {
        "embeds": [{
            "title": f"🤖 Alpha Bot {bot['version']} — Daily Report",
            "color": 0x00FF88 if bot["total_pnl_pct"] > 0 else 0xFF4444,
            "fields": [
                {"name": "Asset", "value": bot["symbol"], "inline": True},
                {"name": "Timeframe", "value": bot["timeframe"], "inline": True},
                {"name": "Total P&L", "value": f"{bot['total_pnl_pct']:+.2f}%", "inline": True},
                {"name": "Max Drawdown", "value": f"{bot['max_drawdown_pct']:.2f}%", "inline": True},
                {"name": "Win Rate", "value": f"{bot['win_rate']:.0f}%", "inline": True},
                {"name": "Profit Factor", "value": f"{bot['profit_factor']:.2f}", "inline": True},
                {"name": "Trades", "value": f"{bot['profitable_trades']}/{bot['total_trades']}", "inline": True},
            ],
            "footer": {"text": "Self-evolving • cryptopulse.uno/bot"},
            "timestamp": datetime.utcnow().isoformat(),
        }]
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"

    if action == "status":
        print(json.dumps(get_public_bot_status(), indent=2))
    elif action == "signal":
        print(json.dumps(get_current_signal(), indent=2))
    elif action == "twitter":
        post = generate_twitter_post()
        if post:
            print(post)
        else:
            print("No active bot.")
    elif action == "telegram":
        post = generate_telegram_post()
        if post:
            print(post)
        else:
            print("No active bot.")
    elif action == "discord":
        embed = generate_discord_embed()
        if embed:
            print(json.dumps(embed, indent=2))
        else:
            print("No active bot.")
    else:
        print(f"Usage: {sys.argv[0]} [status|signal|twitter|telegram|discord]")
