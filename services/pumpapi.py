"""
services/pumpapi.py
--------------------
Talks to pumpapi.io to get a ready-to-sign Solana transaction for
buying or selling a pump.fun token, and signs it exactly the way
pumpapi.io's own official documentation recommends.

IMPORTANT DESIGN CHOICE: we only ever send the user's PUBLIC key here,
never their private key. pumpapi.io calls this "Local Transaction"
mode. They build the trade and hand back an unsigned transaction;
WE sign it ourselves using the wallet system we already built, and WE
broadcast it via our own Solana RPC. This means pumpapi.io's servers
never see, touch, or could ever leak any user's private key.

I can't test this against the live pumpapi.io service from my
workspace (no network access to it), so once you deploy this, a real
test trade is the way we confirm it works end-to-end.
"""

import httpx
from solders.keypair import Keypair
from solders.transaction import VersionedTransaction
from solders.message import to_bytes_versioned

PUMPAPI_URL = "https://api.pumpapi.io"


async def get_unsigned_trade_tx(
    public_key: str,
    action: str,          # "buy" or "sell"
    mint: str,             # the token's contract address
    amount,                 # SOL amount (buy) or a percent string like "20%" (sell)
    denominated_in_quote: str,  # "true" if `amount` is SOL, "false" if it's tokens/percent
    slippage: int = 20,
    priority_fee: float = 0.0001,
) -> bytes:
    """
    Asks pumpapi.io to build a trade transaction. Returns the raw,
    UNSIGNED transaction bytes - it still needs to be signed with the
    user's private key before it can actually be sent to Solana.
    """
    payload = {
        "publicKey": public_key,
        "action": action,
        "mint": mint,
        "amount": amount,
        "denominatedInQuote": denominated_in_quote,
        "slippage": slippage,
        "priorityFee": priority_fee,
    }

    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.post(PUMPAPI_URL, json=payload)
        response.raise_for_status()
        return response.content


def sign_trade_transaction(raw_tx_bytes: bytes, keypair: Keypair) -> bytes:
    """
    Signs an unsigned transaction from pumpapi.io.

    This mirrors pumpapi.io's own official example exactly (from their
    Trade API docs), rather than a simplified version, because I can't
    test this against their live service myself - matching their
    tested reference code is the safest bet:

    1. Find which "signer slot" in the transaction actually belongs to
       our wallet (a transaction can technically need more than one
       signature; we only ever fill the slot that's ours).
    2. Sign just that slot.
    3. Leave every other slot exactly as pumpapi.io sent it.

    Raises a clear error if our wallet isn't a required signer at all,
    instead of silently producing a broken transaction.
    """
    tx = VersionedTransaction.from_bytes(raw_tx_bytes)
    required_signers = list(tx.message.account_keys)[: tx.message.header.num_required_signatures]

    if keypair.pubkey() not in required_signers:
        raise ValueError("This wallet isn't a required signer for the transaction pumpapi.io built.")

    signer_index = required_signers.index(keypair.pubkey())
    signatures = list(tx.signatures)
    signatures[signer_index] = keypair.sign_message(to_bytes_versioned(tx.message))

    signed_tx = VersionedTransaction.populate(tx.message, signatures)
    return bytes(signed_tx)
