"""
services/pool_safety.py
--------------------------
Implements pumpapi.io's scam-pool detection guide:
https://pumpapi.io/tutorials/detect_scam_pools

The key insight: even a completely legitimate, safe token can be
traded through a SCAM POOL. Anyone can create their own liquidity
pool for any token - a bad actor can buy a real token, spin up their
own pool for it on PumpSwap/Raydium/Meteora, and wait for traders to
land in their trap. A token passing every mint/freeze/extension check
tells you nothing about whether the POOL itself is safe.

Two signals, straight from the live stream (free, instant, no RPC):
  - poolCreatedBy: "custom" means anyone set this pool up, not the
    official launchpad. If it's "pump" or "raydium-launchpad", the
    pool came from a real migration, which is safe by design.
  - burnedLiquidity: what % of the pool's liquidity is permanently
    locked. Low/zero means the pool creator can pull all of it out
    whenever they want - a classic rug setup.
"""

from services.pump_stream import get_cached_pool_safety

# Pools created directly by a trusted launchpad migration - never "custom"
TRUSTED_POOL_CREATORS = {"pump", "raydium-launchpad", "pump-amm", "meteora"}

BURNED_LIQUIDITY_SAFE_THRESHOLD = 50  # % - below this, treat as a real rug risk


def _parse_burned_pct(burned_liquidity) -> int | None:
    if burned_liquidity is None:
        return None
    try:
        return int(str(burned_liquidity).replace("%", "").strip())
    except (ValueError, TypeError):
        return None


async def assess_pool_safety(mint: str) -> dict:
    """
    Returns {"assessed": bool, "risky": bool, "pool_created_by": str|None,
    "burned_liquidity_pct": int|None, "reason": str}.
    assessed=False means we haven't seen live pool data for this token
    yet (no stream activity) - there's nothing to flag or clear.
    """
    data = get_cached_pool_safety(mint)

    if data is None:
        return {
            "assessed": False, "risky": False, "pool_created_by": None,
            "burned_liquidity_pct": None, "reason": "No live pool data seen yet",
        }

    created_by = data.get("poolCreatedBy")
    burned_pct = _parse_burned_pct(data.get("burnedLiquidity"))

    is_custom = created_by == "custom"
    is_low_liquidity_burn = burned_pct is not None and burned_pct < BURNED_LIQUIDITY_SAFE_THRESHOLD

    risky = is_custom and is_low_liquidity_burn

    if risky:
        reason = (
            f"This pool was created by an unofficial third party (not the launchpad itself), "
            f"and only {burned_pct}% of its liquidity is locked - the creator could pull the rest out at any time."
        )
    elif is_custom:
        reason = f"Pool created by a third party, but {burned_pct}% of liquidity is locked - lower rug risk."
    else:
        reason = "Pool came from an official launchpad migration."

    return {
        "assessed": True, "risky": risky, "pool_created_by": created_by,
        "burned_liquidity_pct": burned_pct, "reason": reason,
    }
