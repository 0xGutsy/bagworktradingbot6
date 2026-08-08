"""
services/solana_rpc.py
-----------------------
This file talks directly to the Solana blockchain: checking real,
live wallet balances, and (new) broadcasting real signed transactions
so trades actually happen on-chain.

IMPORTANT: I can't test the actual network calls in this file from my
workspace (it's sandboxed away from live blockchain servers), so while
the code itself is written carefully and follows the standard Solana
JSON-RPC format, you'll be the one confirming it works once deployed.
If something looks wrong, send me the exact error message and I'll fix it.
"""

import base64
import httpx
from config import SOLANA_RPC_URL

LAMPORTS_PER_SOL = 1_000_000_000  # Solana's smallest unit, like cents to a dollar


async def get_sol_balance(public_key: str) -> float:
    """Returns how much SOL (not tokens - the native currency) a wallet holds."""
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(
            SOLANA_RPC_URL,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getBalance",
                "params": [public_key],
            },
        )
        response.raise_for_status()
        data = response.json()
        lamports = data["result"]["value"]
        return lamports / LAMPORTS_PER_SOL


async def get_token_balance(owner_public_key: str, token_mint_address: str) -> float:
    """
    Returns how many units of a specific token (identified by its
    Contract Address / mint address) a wallet holds. Returns 0.0 if
    the wallet holds none (or has never touched that token).
    """
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(
            SOLANA_RPC_URL,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getTokenAccountsByOwner",
                "params": [
                    owner_public_key,
                    {"mint": token_mint_address},
                    {"encoding": "jsonParsed"},
                ],
            },
        )
        response.raise_for_status()
        data = response.json()
        accounts = data["result"]["value"]

        if not accounts:
            return 0.0

        # A wallet could technically have more than one token account for
        # the same mint - we add them all together to get the true total.
        total = 0.0
        for account in accounts:
            amount_info = account["account"]["data"]["parsed"]["info"]["tokenAmount"]
            total += float(amount_info["uiAmount"] or 0.0)

        return total


async def is_token_holder(owner_public_key: str, token_mint_address: str) -> bool:
    """Simple yes/no: does this wallet currently hold any amount of this token?"""
    balance = await get_token_balance(owner_public_key, token_mint_address)
    return balance > 0.0


async def get_mint_account_info(mint: str) -> dict | None:
    """
    Returns the mint account's parsed on-chain data - which token
    program it belongs to, its mint/freeze authorities, and (for
    Token-2022 mints) its active extensions. This is the data the
    safety filter checks. Returns None if the address isn't a real
    mint account at all.
    """
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(
            SOLANA_RPC_URL,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "getAccountInfo",
                "params": [mint, {"encoding": "jsonParsed"}],
            },
        )
        response.raise_for_status()
        data = response.json()
        return data.get("result", {}).get("value")


async def send_signed_transaction(signed_tx_bytes: bytes) -> str:
    """
    Broadcasts an already-signed transaction to the Solana network.
    Returns the transaction signature (a unique ID you can look up
    on solscan.io to see the trade).
    """
    encoded_tx = base64.b64encode(signed_tx_bytes).decode()

    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(
            SOLANA_RPC_URL,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "sendTransaction",
                "params": [encoded_tx, {"encoding": "base64", "preflightCommitment": "confirmed"}],
            },
        )
        response.raise_for_status()
        data = response.json()

        if "error" in data:
            raise RuntimeError(data["error"].get("message", str(data["error"])))

        return data["result"]
