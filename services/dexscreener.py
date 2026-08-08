"""
services/dexscreener.py
-------------------------
Gets basic token info (name, symbol, market cap) from DexScreener's
free public API - no key needed.

Honest limitation: brand-new pump.fun tokens that are still on the
bonding curve (haven't migrated to a real DEX pool yet) often won't
show up here yet, since DexScreener tracks DEX trading pairs. That's
normal, not a bug - the dashboard falls back gracefully when this
happens.
"""

import httpx

DEXSCREENER_URL = "https://api.dexscreener.com/latest/dex/tokens/{address}"


async def get_token_info(mint: str) -> dict | None:
    """Returns {'name', 'symbol', 'mcap', 'image_url', 'price_usd'} if found, otherwise None."""
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.get(DEXSCREENER_URL.format(address=mint))
            response.raise_for_status()
            data = response.json()
    except Exception:
        return None

    pairs = data.get("pairs") or []
    if not pairs:
        return None

    pair = pairs[0]
    base_token = pair.get("baseToken", {})
    mcap = pair.get("fdv") or pair.get("marketCap")
    image_url = (pair.get("info") or {}).get("imageUrl")
    price_usd = pair.get("priceUsd")

    return {
        "name": base_token.get("name") or "Unknown",
        "symbol": base_token.get("symbol") or "?",
        "mcap": mcap,
        "image_url": image_url,
        "price_usd": float(price_usd) if price_usd else None,
    }
