"""
handlers/wallet.py
-------------------
Handles the /wallet command - shows the user's ACTIVE wallet's
deposit address and (if reachable) live SOL balance. With multi-wallet
support now in Settings, this always reflects whichever wallet is
currently active.
"""

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from database.crud import ensure_user_exists, get_active_wallet
from services.solana_rpc import get_sol_balance

router = Router()


@router.message(Command("wallet"))
async def cmd_wallet(message: Message):
    await ensure_user_exists(message.from_user.id, message.from_user.username)
    wallet = await get_active_wallet(message.from_user.id)

    text = (
        f"👛 <b>{wallet.label}</b> (active)\n\n"
        f"<code>{wallet.public_key}</code>\n\n"
        "Send SOL to this address to fund your trading balance.\n"
        "⚠️ This wallet is managed by the bot - never share your private key, "
        "and only deposit what you're comfortable trading with.\n\n"
        "Manage additional wallets under ⚙️ Settings."
    )

    try:
        balance = await get_sol_balance(wallet.public_key)
        text += f"\n\n💰 Current balance: <b>{balance:.4f} SOL</b>"
    except Exception:
        text += "\n\n⚠️ Couldn't fetch your live balance right now - try again in a moment."

    await message.answer(text)
