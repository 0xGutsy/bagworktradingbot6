"""
services/ipfs_metadata.py
---------------------------
Fetches a token's IPFS metadata JSON (the same file pump.fun writes
when the token is first created) and pulls out its image. This works
for tokens both BEFORE and AFTER migration, since the metadata URI
never changes - only the trading pool does. The URI itself comes from
the free data stream cache (services/pump_stream.py), so this whole
path costs nothing.
"""

import httpx


async def get_image_from_metadata_uri(uri: str) -> str | None:
    try:
        async with httpx.AsyncClient(timeout=4, follow_redirects=True) as client:
            response = await client.get(uri)
            response.raise_for_status()
            data = response.json()
    except Exception:
        return None

    if isinstance(data, dict):
        return data.get("image")
    return None
