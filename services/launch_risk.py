"""
services/launch_risk.py
--------------------------
The bot's main risk signal for a freshly launched memecoin: how
concentrated the earliest buyers were right after the token launched.
A launch where a handful of wallets grabbed most of the early supply
is a classic setup for a coordinated dump.

Produces one of four labels:
  - Toxic Launch          - extreme concentration, high dump risk
  - High Risk             - heavy concentration
  - Medium Risk            - some concentration, worth a look
  - Healthier Early Flow  - broadly distributed early buying

IMPORTANT LIMITATION: this can only give a real answer for tokens the
bot was watching from their actual creation moment onward (see
watch_mint() + saw_creation_event() in pump_stream.py). If the bot
started watching a token after it already existed, there is no way
to reconstruct its true launch pattern for free - this returns
"assessed: False" in that case rather than guessing.
"""

import time
from datetime import timedelta
from services.launch_events_cache import get_cached_launch_events
from services.pump_stream import saw_creation_event

EARLY_WINDOW_SECONDS = 120   # how long after launch counts as "the launch window"
TOP_N_WALLETS = 5             # how many of the biggest early buyers we look at

# Concentration thresholds for the top 5 early wallets' share of early volume
TOXIC_THRESHOLD = 0.80
HIGH_THRESHOLD = 0.50
MEDIUM_THRESHOLD = 0.25

RESULT_CACHE_TTL_SECONDS = 60
_result_cache: dict[str, tuple[float, dict]] = {}


def _tier_for_share(share: float) -> tuple[str, str, str]:
    """Returns (tier_key, label, emoji)."""
    if share >= TOXIC_THRESHOLD:
        return "toxic", "Toxic Launch", "☠️"
    elif share >= HIGH_THRESHOLD:
        return "high", "High Risk", "🔴"
    elif share >= MEDIUM_THRESHOLD:
        return "medium", "Medium Risk", "🟡"
    else:
        return "healthy", "Healthier Early Flow", "🟢"


async def assess_launch_risk(mint: str) -> dict:
    """
    Returns one of:
      {"assessed": False, "tier": None, "label": "Unknown", ...}
      {"assessed": True, "tier": "toxic"/"high"/"medium"/"healthy", "label": str,
       "emoji": str, "top_wallets_share_pct": int,
       "risky_wallet_addresses": [...], "reason": str}
    risky_wallet_addresses is only populated for "toxic"/"high" tiers.
    """
    now = time.time()
    cached = _result_cache.get(mint)
    if cached and (now - cached[0]) < RESULT_CACHE_TTL_SECONDS:
        return cached[1]

    result = await _compute_launch_risk(mint)
    _result_cache[mint] = (now, result)
    return result


async def _compute_launch_risk(mint: str) -> dict:
    if not saw_creation_event(mint):
        return {
            "assessed": False, "tier": None, "label": "Unknown", "emoji": "❔",
            "top_wallets_share_pct": None, "risky_wallet_addresses": [],
            "reason": "Bot didn't observe this token's launch - can't assess launch risk reliably",
        }

    events = await get_cached_launch_events(mint)  # oldest first
    buy_events = [e for e in events if e.action == "buy"]

    if not buy_events:
        return {
            "assessed": False, "tier": None, "label": "Unknown", "emoji": "❔",
            "top_wallets_share_pct": None, "risky_wallet_addresses": [],
            "reason": "No buy activity recorded yet",
        }

    launch_time = buy_events[0].created_at
    window_end = launch_time + timedelta(seconds=EARLY_WINDOW_SECONDS)
    early_buys = [e for e in buy_events if e.created_at <= window_end]

    total_early_volume = sum(e.token_amount for e in early_buys)
    if total_early_volume <= 0:
        return {
            "assessed": False, "tier": None, "label": "Unknown", "emoji": "❔",
            "top_wallets_share_pct": None, "risky_wallet_addresses": [],
            "reason": "No measurable early volume yet",
        }

    per_wallet_volume: dict[str, float] = {}
    for e in early_buys:
        per_wallet_volume[e.wallet_address] = per_wallet_volume.get(e.wallet_address, 0.0) + e.token_amount

    ranked_wallets = sorted(per_wallet_volume.items(), key=lambda kv: kv[1], reverse=True)[:TOP_N_WALLETS]
    top_wallets_volume = [volume for _, volume in ranked_wallets]
    top_wallet_addresses = [wallet for wallet, _ in ranked_wallets]
    top_share = sum(top_wallets_volume) / total_early_volume
    top_share_pct = round(top_share * 100)

    tier, label, emoji = _tier_for_share(top_share)

    return {
        "assessed": True,
        "tier": tier,
        "label": label,
        "emoji": emoji,
        "top_wallets_share_pct": top_share_pct,
        # Only meaningful to exclude/flag for the risky tiers
        "risky_wallet_addresses": top_wallet_addresses if tier in ("toxic", "high") else [],
        "reason": (
            f"Top {TOP_N_WALLETS} early wallets hold {top_share_pct}% of tokens bought "
            f"in the first {EARLY_WINDOW_SECONDS // 60} minutes"
        ),
    }
