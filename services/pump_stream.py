"""
services/pump_stream.py
-------------------------
Replaces the fee-based migration-status check with a completely free
one, using pumpapi.io's public WebSocket stream instead of a paid
per-lookup call. Also feeds the free, self-built Launch Risk / Dump Risk
system (see services/launch_risk.py) for tokens someone has
actually opened the dashboard for.

How it works: this file runs a single background task (started once,
in main.py) that stays connected to the stream and quietly listens to
EVERY trade happening across pump.fun/Raydium/Meteora. For every
event it sees, it updates a small in-memory "cheat sheet" (the _cache
dict below) with that token's latest known pool and bonding-curve
reserves - used for migration status, free and instant.

For Launch Risk specifically, we do NOT record every trade
happening across the entire network (that would be a huge, mostly
useless firehose) - only for tokens someone has actually watched via
watch_mint(), added the moment a user opens that token's dashboard.

Honest tradeoff: a token only shows up here once the bot has seen at
least one live trade for it since it last restarted. A token nobody
has traded in a while might briefly show "unknown" until its next
trade. This is the cost of doing it for free instead of paying for an
on-demand lookup or a full historical indexer.
"""

import asyncio
import json
import logging
import time

import websockets

from database.crud import record_launch_event

logger = logging.getLogger(__name__)

STREAM_URL = "wss://stream.pumpapi.io/"

# Pump.fun's original bonding-curve constants: every token launches with
# 1,073,000,000 virtual tokens in the curve. Of the 1B real total supply,
# 793,100,000 are meant to be sold before migration; the remaining
# 206,900,000 stay reserved as liquidity for the post-migration pool.
# Tracking TOKEN reserves (not SOL raised) matters because the curve is a
# constant-product curve (x*y=k) - price accelerates near the end, so a
# straight-line SOL measurement understates progress late in the curve.
# These are well-documented values for pump.fun's original curve design,
# not something I can verify live from here - if pump.fun has adjusted
# them, this may need retuning, but the token-reserve approach itself is
# the structurally correct fix regardless of the exact constants.
_INITIAL_VIRTUAL_TOKENS = 1_073_000_000.0
_TOKENS_TO_SELL_FOR_COMPLETION = 793_100_000.0

# The actual cheat sheet: {mint: {"pool": ..., "vQuoteInBondingCurve": ..., "migrated": bool, "last_updated": ...}}
_cache: dict[str, dict] = {}

# Tokens someone has actually looked at - only these get their individual
# buy/sell events recorded for Launch Risk analysis.
_watched_mints: set[str] = set()


def watch_mint(mint: str) -> None:
    """Call this whenever a user opens a token's dashboard - starts recording its real trade history from now on."""
    _watched_mints.add(mint)


def get_migration_status_from_cache(mint: str) -> dict | None:
    """
    Returns {"migrated": bool, "pool": str, "progress_pct": int|None},
    or None if we haven't seen any stream activity for this token yet.
    """
    entry = _cache.get(mint)
    if entry is None:
        return None

    if entry.get("migrated"):
        return {"migrated": True, "pool": entry.get("pool", "unknown"), "progress_pct": None}

    progress_pct = None
    v_tokens = entry.get("vTokensInBondingCurve")
    if v_tokens is not None:
        tokens_sold = _INITIAL_VIRTUAL_TOKENS - v_tokens
        raw_pct = tokens_sold / _TOKENS_TO_SELL_FOR_COMPLETION * 100
        progress_pct = max(0, min(100, round(raw_pct)))

    return {"migrated": False, "pool": entry.get("pool", "pump"), "progress_pct": progress_pct}


def get_token_uri_from_cache(mint: str) -> str | None:
    """
    Returns the token's IPFS metadata URI if the stream has seen it -
    this is the SAME file pump.fun itself writes at creation and never
    changes after migration, so it's a reliable free image source that
    works whether or not the token has migrated yet.
    """
    entry = _cache.get(mint)
    return entry.get("uri") if entry else None


def saw_creation_event(mint: str) -> bool:
    """
    True only if the bot was watching this token from its actual
    "create" event - needed for Launch Risk assessment to be
    trustworthy (we can't reliably judge a launch we didn't see).
    """
    entry = _cache.get(mint)
    return bool(entry and entry.get("saw_create"))


def get_cached_mint_safety(mint: str) -> dict | None:
    """
    Returns {"mintAuthority", "freezeAuthority", "tokenProgram",
    "tokenExtensions", "pool"} straight from the live stream if we've
    seen ANY event for this mint - every trade event includes these
    fields directly, so this is instant and free, no RPC call needed.
    Returns None if we haven't seen this mint on the stream yet (the
    safety checker falls back to a direct RPC lookup in that case).
    """
    entry = _cache.get(mint)
    if entry is None or "mintAuthority" not in entry:
        return None
    return {
        "mintAuthority": entry.get("mintAuthority"),
        "freezeAuthority": entry.get("freezeAuthority"),
        "tokenProgram": entry.get("tokenProgram"),
        "tokenExtensions": entry.get("tokenExtensions"),
        "pool": entry.get("pool"),
    }


def get_cached_pool_safety(mint: str) -> dict | None:
    """
    Returns {"poolCreatedBy", "burnedLiquidity", "pool"} from the live
    stream, if seen. poolCreatedBy == "custom" means anyone (not the
    official launchpad) created this specific pool - a legitimate
    token can still have a scam pool set up by someone else entirely.
    burnedLiquidity is a percentage string like "0%" or "100%" - lower
    means the pool creator can still pull all the liquidity out
    whenever they want (classic rug setup).
    """
    entry = _cache.get(mint)
    if entry is None or "poolCreatedBy" not in entry:
        return None
    return {
        "poolCreatedBy": entry.get("poolCreatedBy"),
        "burnedLiquidity": entry.get("burnedLiquidity"),
        "pool": entry.get("pool"),
    }


def _update_cache(event: dict):
    mint = event.get("mint")
    pool = event.get("pool")
    if not mint or not pool:
        return  # not every event type carries a mint/pool (e.g. plain transfers) - skip those

    entry = _cache.setdefault(mint, {})
    entry["pool"] = pool
    if "vQuoteInBondingCurve" in event:
        entry["vQuoteInBondingCurve"] = event["vQuoteInBondingCurve"]
    if "vTokensInBondingCurve" in event:
        entry["vTokensInBondingCurve"] = event["vTokensInBondingCurve"]
    if event.get("uri"):
        entry["uri"] = event["uri"]
    if event.get("name"):
        entry["name"] = event["name"]
    if event.get("symbol"):
        entry["symbol"] = event["symbol"]
    if event.get("action") == "create":
        entry["saw_create"] = True
    # Every trade event carries these directly - free safety data, no RPC needed
    if "mintAuthority" in event:
        entry["mintAuthority"] = event["mintAuthority"]
    if "freezeAuthority" in event:
        entry["freezeAuthority"] = event["freezeAuthority"]
    if event.get("tokenProgram"):
        entry["tokenProgram"] = event["tokenProgram"]
    if event.get("tokenExtensions") is not None:
        entry["tokenExtensions"] = event["tokenExtensions"]
    if event.get("poolCreatedBy"):
        entry["poolCreatedBy"] = event["poolCreatedBy"]
    if event.get("burnedLiquidity") is not None:
        entry["burnedLiquidity"] = event["burnedLiquidity"]
    entry["last_updated"] = time.time()
    entry["migrated"] = (event.get("action") == "migrate") or (pool != "pump")


async def _maybe_record_launch_event(event: dict):
    """Only records buy/sell events for tokens someone is actually watching - keeps this free and lightweight."""
    mint = event.get("mint")
    action = event.get("action")
    wallet = event.get("txSigner")
    token_amount = event.get("tokenAmount")

    if mint in _watched_mints and action in ("buy", "sell") and wallet and token_amount is not None:
        await record_launch_event(mint, wallet, action, float(token_amount))


async def run_stream_listener():
    """
    Runs forever in the background, reconnecting automatically if the
    connection drops (pumpapi.io's own docs note this can happen).
    """
    while True:
        try:
            async with websockets.connect(STREAM_URL) as ws:
                logger.info("Connected to pumpapi.io data stream")
                async for message in ws:
                    try:
                        event = json.loads(message)
                        _update_cache(event)
                        await _maybe_record_launch_event(event)
                    except Exception:
                        continue  # skip anything malformed/unexpected, keep listening
        except Exception as e:
            logger.warning(f"Stream connection lost ({e}) - reconnecting in 5s...")
            await asyncio.sleep(5)
