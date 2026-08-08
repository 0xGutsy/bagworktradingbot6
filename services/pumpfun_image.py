"""
services/pumpfun_image.py
---------------------------
Best-effort fetch of a token's image directly from pump.fun's own
profile API. Costs nothing - it's a free HTTP request, no wallet or
fee involved either way.

Honest caveat: this endpoint isn't in pump.fun's official documented
API - it was found by inspecting network traffic, so it could change
or stop working without warning. Used only as a fallback when
DexScreener doesn't have an image yet (common for tokens still on the
bonding curve, pre-migration).
"""

import httpx

PUMPFUN_BALANCE_URL = "https://profile-api.pump.fun/balance/tokens/{mint}"


async def get_pumpfun_token_image(mint: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.get(PUMPFUN_BALANCE_URL.format(mint=mint))
            response.raise_for_status()
            data = response.json()
    except Exception:
        return None

    if isinstance(data, dict):
        image = data.get("token_image") or data.get("image_uri") or data.get("image")
        if image:
            return image
    return None
