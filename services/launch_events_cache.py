"""
services/launch_events_cache.py
----------------------------------
Short-lived cache for raw launch events (buy/sell activity recorded
right after a token launches), so repeated Launch Risk checks on the
same token within a short window don't each hit the database fresh.
"""

import time
from database.crud import get_launch_events_for_mint

EVENTS_CACHE_TTL_SECONDS = 60

_cache: dict[str, tuple[float, list]] = {}


async def get_cached_launch_events(mint: str) -> list:
    now = time.time()
    cached = _cache.get(mint)
    if cached and (now - cached[0]) < EVENTS_CACHE_TTL_SECONDS:
        return cached[1]

    events = await get_launch_events_for_mint(mint)
    _cache[mint] = (now, events)
    return events
