"""
config.py
---------
This file just reads settings the bot needs to run.
The most important one is the BOT_TOKEN, which we NEVER type directly
into the code. Instead, it lives in a separate ".env" file (like a
locked box) that only the server can see. This keeps your token safe
even if you ever share this code with someone else.
"""

import os
from dotenv import load_dotenv

# Loads the .env file into memory
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")

if not BOT_TOKEN:
    raise ValueError(
        "No BOT_TOKEN found! Make sure you created a .env file "
        "with a line like: BOT_TOKEN=123456:ABC-your-token-here"
    )

# Path to the database file (a single file that stores all bot data)
DATABASE_URL = "sqlite+aiosqlite:///trenchbot.db"

# --- Wallet security ---
# This key locks/unlocks every user's private key. If this is ever lost,
# all user funds become permanently unrecoverable. If it's ever leaked,
# all user funds are at risk. Treat it like the most important password
# in the whole project - generate it once, store it safely, never share it.
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY")
if not ENCRYPTION_KEY:
    raise ValueError(
        "No ENCRYPTION_KEY found! This protects every user's wallet. "
        "See README.md for how to generate one safely."
    )

# --- Solana network ---
# Public free RPC endpoint. Fine for early testing, but it's shared by
# everyone on the internet and can be slow/rate-limited. Before real
# users rely on this, swap in a dedicated RPC URL (e.g. from Helius or
# QuickNode - both have free tiers) by setting SOLANA_RPC_URL in .env.
SOLANA_RPC_URL = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")

