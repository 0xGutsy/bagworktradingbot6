"""
services/token_safety.py
--------------------------
Blocks tokens with dangerous technical characteristics before a user
can buy them - this is about TECHNICAL scams (the token's code can
steal or freeze your funds), not about price risk or "this looks like
a bad project." Based on pumpapi.io's own scam-detection guide:
https://pumpapi.io/tutorials/detect_scam_tokens

Two important things from that guide, both implemented here:

1. This check is not necessary while a token is still natively on the
   pump.fun (or Bonk) bonding curve - those launchpads guarantee
   trust by design. It only matters once a token has migrated to a
   real pool (Pump AMM, Raydium CPMM, Meteora, etc.), so a token still
   on the native curve is never blocked by this check.

2. Every trade event on the free live stream already includes
   mintAuthority/freezeAuthority/tokenProgram/tokenExtensions
   directly - so if we've seen ANY recent activity for a token, we
   already have this data for free, instantly, no RPC call needed.
   Only falls back to a fresh RPC lookup if the stream hasn't seen
   this token yet. Results are cached for 30 minutes either way.
"""

import time
from services.solana_rpc import get_mint_account_info
from services.pump_stream import get_cached_mint_safety

TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
CACHE_TTL_SECONDS = 1800  # 30 minutes

# Known legitimate stablecoins are EXPECTED to have freezeAuthority set
# (regulators require it) - this is normal for them, not a scam signal.
KNOWN_STABLECOIN_MINTS = {
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # USDC
    "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB",  # USDT
}

DANGEROUS_EXTENSIONS = {
    "transferFeeConfig": "transferFeeConfig found (honeypot risk - a hidden fee can be taken on every transfer)",
    "transferHook": "transferHook found (custom code runs on every transfer - can block or redirect your trade)",
    "permanentDelegate": "permanentDelegate found (a separate wallet can move your tokens without your permission)",
    "defaultAccountState": "defaultAccountState found (new token accounts can be frozen by default)",
    "nonTransferable": "nonTransferable found (this token cannot be sold or transferred at all)",
    "memoTransfer": "memoTransfer found (transfers may be restricted/require a memo)",
    "pausableConfig": "pausableConfig found (all transfers can be paused at any time)",
    "cpiGuard": "cpiGuard found (can block certain program interactions, including trading)",
    "confidentialTransferMint": "confidentialTransferMint found (balances/transfers can be hidden - hard to verify safety)",
    "confidentialMintBurn": "confidentialMintBurn found (mint/burn amounts can be hidden - hard to verify supply)",
    "confidentialTransferFeeConfig": "confidentialTransferFeeConfig found (hidden fees on transfers)",
}

# Pools where pumpapi.io's guide says this check isn't necessary - the
# launchpad itself guarantees trust for tokens still native here.
TRUSTED_NATIVE_POOLS = {"pump", "raydium-launchpad"}

_cache: dict[str, tuple[float, dict]] = {}


def _extract_reasons(info: dict, token_extensions: dict | None, is_token_2022: bool, mint: str) -> list[str]:
    reasons = []

    if info.get("mintAuthority") is not None:
        reasons.append("mintAuthority is enabled (supply can be inflated at any time)")

    if info.get("freezeAuthority") is not None and mint not in KNOWN_STABLECOIN_MINTS:
        reasons.append("freezeAuthority is enabled (your tokens can be frozen)")

    if is_token_2022 and token_extensions:
        for ext_name in token_extensions:
            if ext_name in DANGEROUS_EXTENSIONS:
                reasons.append(DANGEROUS_EXTENSIONS[ext_name])

    return reasons


async def check_token_safety(mint: str) -> dict:
    """
    Returns {"safe": bool, "reasons": [str, ...], "temporary_error": bool,
    "enforced": bool}. enforced=False means the token is still natively
    on pump.fun/Bonk, where this check isn't meaningful per the guide -
    "safe" will be True in that case regardless of what's found.
    """
    now = time.time()
    cached = _cache.get(mint)
    if cached and (now - cached[0]) < CACHE_TTL_SECONDS:
        return cached[1]

    # Fast path: the live stream already gives us this data on every
    # trade event, for free, instantly - no RPC call needed at all.
    cached_data = get_cached_mint_safety(mint)

    if cached_data is not None:
        pool = cached_data.get("pool")
        is_token_2022 = cached_data.get("tokenProgram") == "spl-token-2022"
        reasons = _extract_reasons(
            {"mintAuthority": cached_data.get("mintAuthority"), "freezeAuthority": cached_data.get("freezeAuthority")},
            cached_data.get("tokenExtensions"), is_token_2022, mint,
        )
        enforced = pool not in TRUSTED_NATIVE_POOLS
        result = {
            "safe": True if not enforced else len(reasons) == 0,
            "temporary_error": False, "enforced": enforced,
            "reasons": reasons if enforced else [],
        }
        _cache[mint] = (now, result)
        return result

    # Slow path: haven't seen this token on the stream yet - fall back to a direct RPC lookup
    try:
        account = await get_mint_account_info(mint)
    except Exception:
        # A real network/timeout failure, NOT "we checked and it's bad" -
        # deliberately not cached, so the next attempt gets a fresh try.
        return {
            "safe": False, "temporary_error": True, "enforced": True,
            "reasons": ["Couldn't verify this token's safety right now (network issue) - please try again"],
        }

    if account is None:
        result = {
            "safe": False, "temporary_error": False, "enforced": True,
            "reasons": ["Couldn't read this token's mint account - it may not exist"],
        }
        _cache[mint] = (now, result)
        return result

    parsed = (account.get("data") or {}).get("parsed") or {}
    info = parsed.get("info", {})

    if parsed.get("type") != "mint":
        result = {"safe": False, "temporary_error": False, "enforced": True, "reasons": ["This address isn't a token mint"]}
        _cache[mint] = (now, result)
        return result

    is_token_2022 = account.get("owner") == TOKEN_2022_PROGRAM_ID
    extension_names = [e.get("extension") for e in info.get("extensions", [])] if is_token_2022 else []
    reasons = _extract_reasons(info, {name: {} for name in extension_names}, is_token_2022, mint)

    # No stream data means we don't know the current pool for certain - RPC alone
    # can't tell us that, so we play it safe and enforce the check either way.
    result = {"safe": len(reasons) == 0, "temporary_error": False, "enforced": True, "reasons": reasons}
    _cache[mint] = (now, result)
    return result
