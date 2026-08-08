"""
handlers/trade.py
------------------
This is where real trades happen. /trade <CA> shows a token dashboard
with Buy and Sell buttons; tapping one actually executes that trade
using the user's ACTIVE bot-managed wallet (see Settings for
multi-wallet support).

Every trade goes through these exact steps:
  1. Ask pumpapi.io to build the trade (we only send them the PUBLIC key)
  2. Decrypt the active wallet's private key IN MEMORY ONLY
  3. Sign the transaction ourselves
  4. Immediately discard the decrypted key from memory
  5. Broadcast the signed transaction to Solana ourselves
  6. Record what happened (success or failure) in the database

Trading works identically whether a token is still on the pump.fun
bonding curve or has already migrated to PumpSwap/Raydium/Meteora -
pumpapi.io auto-detects the right pool, so no special-casing is
needed here. The dashboard just also SHOWS migration status.

The main risk signal shown here is Launch Risk / Dump Risk (see
services/launch_risk.py) - how concentrated the earliest buyers were
right after a token launched. Toxic/High Risk launches are hard-
blocked in Safety Mode and warned-but-allowed in Normal Mode.

Pool Safety (services/pool_safety.py) is checked alongside the
technical scam check - even a totally legitimate token can be traded
through a scam pool someone else set up, so this is a separate check
on the POOL itself (who created it, how much liquidity is locked).
"""

import re
import asyncio
from aiogram import Router, F
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from sqlalchemy import select
from solders.keypair import Keypair

from database.db import async_session
from database.crud import ensure_user_exists, get_active_wallet, get_user_settings
from database.models import Wallet, Trade
from security.wallet_crypto import decrypt_private_key
from services.pumpapi import get_unsigned_trade_tx, sign_trade_transaction
from services.solana_rpc import send_signed_transaction, get_token_balance
from services.dexscreener import get_token_info
from services.pump_stream import get_migration_status_from_cache, get_token_uri_from_cache, watch_mint
from services.pumpfun_image import get_pumpfun_token_image
from services.ipfs_metadata import get_image_from_metadata_uri
from services.token_safety import check_token_safety
from services.launch_risk import assess_launch_risk
from services.pool_safety import assess_pool_safety
from handlers.dashboard import _build_main_dashboard, back_to_dashboard_keyboard

router = Router()

BUY_AMOUNTS = [0.1, 0.5, 1.0, 2.0]     # in SOL
SELL_PERCENTS = [10, 20, 50, 100]       # % of holdings

# Solana addresses are base58 (no 0, O, I, l) and 32-44 characters long.
# Used to detect a pasted contract address in any plain message.
SOLANA_ADDRESS_PATTERN = r"^[1-9A-HJ-NP-Za-km-z]{32,44}$"


class TradeStates(StatesGroup):
    waiting_for_ca = State()
    waiting_for_buy_amount = State()
    waiting_for_sell_percent = State()


def _bar(pct: int) -> str:
    filled = pct // 10
    return "█" * filled + "░" * (10 - filled)


def trade_dashboard_keyboard(mint: str) -> InlineKeyboardMarkup:
    buy_row = [
        InlineKeyboardButton(text=f"BUY {amt}", callback_data=f"buy:{mint}:{amt}")
        for amt in BUY_AMOUNTS
    ]
    buy_x_row = [InlineKeyboardButton(text="BUY X", callback_data=f"buyx:{mint}")]
    sell_row = [
        InlineKeyboardButton(text=f"SELL {pct}%", callback_data=f"sell:{mint}:{pct}")
        for pct in SELL_PERCENTS
    ]
    sell_pct_row = [InlineKeyboardButton(text="SELL %", callback_data=f"sellx:{mint}")]
    utility_row = [InlineKeyboardButton(text="🔄 Refresh", callback_data=f"refresh:{mint}")]
    nav_row = [
        InlineKeyboardButton(text="🏠 Main Dashboard", callback_data="main_dashboard"),
        InlineKeyboardButton(text="⚙️ Settings", callback_data="open_settings"),
    ]
    return InlineKeyboardMarkup(inline_keyboard=[
        buy_row, buy_x_row, sell_row, sell_pct_row, utility_row, nav_row,
    ])


async def _get_best_image(mint: str, token_info: dict | None) -> str | None:
    """Tries three free sources: DexScreener (checked first, no network call needed since
    it's already in token_info), then pump.fun's profile API and the token's own IPFS
    metadata IN PARALLEL (they're independent of each other, so there's no reason to wait
    for one before trying the other) - whichever resolves with a real image wins."""
    if token_info and token_info.get("image_url"):
        return token_info["image_url"]

    uri = get_token_uri_from_cache(mint)
    tasks = [get_pumpfun_token_image(mint)]
    if uri:
        tasks.append(get_image_from_metadata_uri(uri))

    results = await asyncio.gather(*tasks, return_exceptions=True)
    for result in results:
        if isinstance(result, str) and result:
            return result

    return None


async def _fetch_token_balance(mint: str, telegram_id: int) -> float:
    """Just the raw balance lookup - independent of token_info, so it can run alongside it."""
    try:
        wallet = await get_active_wallet(telegram_id)
        return await get_token_balance(wallet.public_key, mint)
    except Exception:
        return 0.0


def _format_balance_line(token_balance: float, token_info: dict | None) -> str:
    """Your balance of THIS token - hidden if worth under $1 (dust), per your request."""
    if token_balance > 0 and token_info and token_info.get("price_usd"):
        value_usd = token_balance * token_info["price_usd"]
        if value_usd >= 1.0:
            return f"\n👤 Your Balance: {token_balance:,.0f} tokens (~${value_usd:,.2f})"
    return ""


def _format_launch_risk_block(launch_risk: dict) -> str:
    if not launch_risk["assessed"]:
        return f"🎯 <b>Launch Risk:</b> {launch_risk['emoji']} Unknown\n<i>{launch_risk['reason']}</i>"

    pct = launch_risk["top_wallets_share_pct"]
    return (
        f"🎯 <b>Launch Risk:</b> {launch_risk['emoji']} {launch_risk['label']}\n"
        f"Top 5 early wallets: {_bar(pct)} {pct}%"
    )


def _format_pool_safety_block(pool_safety: dict, migrated: bool | None) -> str:
    if not pool_safety["assessed"]:
        if migrated is False:
            return "🏊 <b>Pool:</b> ➖ Not applicable yet (still on the native bonding curve)"
        return "🏊 <b>Pool:</b> ❔ Unknown (no live pool data yet)"

    if pool_safety["risky"]:
        return f"🏊 <b>Pool:</b> 🚨 Risky ({pool_safety['pool_created_by']}, {pool_safety['burned_liquidity_pct']}% locked)"

    burned = pool_safety["burned_liquidity_pct"]
    burned_str = f"{burned}% locked" if burned is not None else "official launchpad pool"
    return f"🏊 <b>Pool:</b> ✅ Safe ({burned_str})"


async def _build_dashboard_content(mint: str, telegram_id: int, launch_risk: dict | None = None, pool_safety: dict | None = None) -> tuple[str, InlineKeyboardMarkup, str | None]:
    """Returns (text, keyboard, image_url_or_None). launch_risk/pool_safety can
    be passed in if already computed (e.g. by _show_token_dashboard moments ago)
    to avoid a redundant call - falls back to computing them fresh if not given."""
    watch_mint(mint)  # start (or continue) recording this token's real trade history

    if launch_risk is None:
        launch_risk = await assess_launch_risk(mint)
    if pool_safety is None:
        pool_safety = await assess_pool_safety(mint)

    # None of these three depend on each other's inputs - fetching them at
    # the same time instead of one after another is the biggest speed win
    # here (1 wait for whichever is slowest, instead of the sum of all three).
    token_info, token_balance = await asyncio.gather(
        get_token_info(mint),
        _fetch_token_balance(mint, telegram_id),
    )
    balance_line = _format_balance_line(token_balance, token_info)

    if token_info:
        mcap = token_info.get("mcap")
        mcap_line = f"\nMCAP: ${mcap:,.0f}" if mcap else ""
        header = f"🪙 <b>{token_info['name']} ({token_info['symbol']})</b>{mcap_line}"
    else:
        header = "🪙 <b>Token Dashboard</b>"

    image_url = await _get_best_image(mint, token_info)

    # Migration status - read from the free background stream cache (no cost, no network call here)
    migration = get_migration_status_from_cache(mint)
    if migration is None:
        migration_line = f"🟡 MIGRATING\n{_bar(0)} ?%"
    elif migration["migrated"]:
        migration_line = "✅ MIGRATED"
    else:
        pct = migration["progress_pct"] if migration["progress_pct"] is not None else 0
        migration_line = f"🟡 MIGRATING\n{_bar(pct)} {pct}%"

    launch_risk_block = _format_launch_risk_block(launch_risk)
    migrated_status = migration["migrated"] if migration else None
    pool_safety_block = _format_pool_safety_block(pool_safety, migrated_status)

    text = (
        f"{header}\n"
        f"{migration_line}\n\n"
        f"CA: <code>{mint}</code>{balance_line}\n\n"
        f"{launch_risk_block}\n"
        f"{pool_safety_block}"
    )
    return text, trade_dashboard_keyboard(mint), image_url


async def _show_token_dashboard(message: Message, mint: str, telegram_id: int | None = None, username: str | None = None):
    """
    message is only used to reply into the right chat (message.answer sends
    there regardless of who "authored" it). telegram_id/username default to
    message.from_user for normal incoming messages, but MUST be passed
    explicitly when called from a callback - callback.message.from_user
    would incorrectly resolve to the bot itself, not the person who tapped
    the button.
    """
    if telegram_id is None:
        telegram_id = message.from_user.id
        username = message.from_user.username

    await ensure_user_exists(telegram_id, username)
    await get_active_wallet(telegram_id)  # make sure they have a wallet before trading

    # These four don't depend on each other's results - run them at the same
    # time instead of one after another. The safety check involves a network
    # RPC call in the worst case, so this alone meaningfully cuts wait time.
    safety, user_settings, launch_risk, pool_safety = await asyncio.gather(
        check_token_safety(mint),
        get_user_settings(telegram_id),
        assess_launch_risk(mint),
        assess_pool_safety(mint),
    )

    # Technical scam check - ALWAYS blocks, in both modes
    if not safety["safe"]:
        if safety.get("temporary_error"):
            # This is NOT a real safety finding - just a network hiccup. Showing
            # the scary "UNSAFE TOKEN" banner for this would be misleading.
            retry_kb = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Try Again", callback_data=f"retry_dashboard:{mint}")],
                [InlineKeyboardButton(text="🏠 Main Dashboard", callback_data="main_dashboard")],
            ])
            await message.answer(
                "⚠️ <b>Couldn't verify this token right now</b>\n\n"
                "This is a temporary network issue, not a finding about the token itself. Try again in a moment.",
                reply_markup=retry_kb,
            )
            return

        reasons_text = "\n".join(f"• {reason}" for reason in safety["reasons"])
        await message.answer(
            "🚨 <b>UNSAFE TOKEN DETECTED</b>\n\n"
            "This token has been blocked.\n\n"
            f"<b>Reasons:</b>\n{reasons_text}\n\n"
            "<b>You cannot buy this token.</b>",
            reply_markup=back_to_dashboard_keyboard(),
        )
        return

    # Pool Safety check - a totally safe token can still be traded through a
    # scam pool someone else created. ALWAYS checked, gated by Trading Mode
    # the same way as Launch Risk.
    warning_banner = ""

    if pool_safety["assessed"] and pool_safety["risky"]:
        if user_settings.trading_mode == "safety":
            await message.answer(
                "🚨 <b>SCAM POOL DETECTED</b>\n\n"
                "This token has been blocked in Safety Mode.\n\n"
                f"Reason: {pool_safety['reason']}\n\n"
                "<b>You cannot buy this token in Safety Mode.</b>\n"
                "Switch to Normal Mode from the main dashboard if you want to proceed at "
                "your own risk (Normal Mode only warns, it doesn't block).",
                reply_markup=back_to_dashboard_keyboard(),
            )
            return
        else:
            warning_banner += (
                "⚠️ <b>SCAM POOL WARNING</b>\n"
                f"{pool_safety['reason']}\n"
                "Proceed with caution - Normal Mode allows this trade but does not block it.\n\n"
            )

    # Launch Risk check - behavior depends on the user's Trading Mode.
    # Toxic/High Risk tiers are the actionable ones; Medium/Healthy just
    # show as info on the dashboard with no interruption.

    if launch_risk["assessed"] and launch_risk["tier"] in ("toxic", "high"):
        if user_settings.trading_mode == "safety":
            await message.answer(
                f"🚨 <b>{launch_risk['label'].upper()} DETECTED</b>\n\n"
                "This token has been blocked in Safety Mode.\n\n"
                f"Reason: {launch_risk['reason']}\n\n"
                "<b>You cannot buy this token in Safety Mode.</b>\n"
                "Switch to Normal Mode from the main dashboard if you want to proceed at "
                "your own risk (Normal Mode only warns, it doesn't block).",
                reply_markup=back_to_dashboard_keyboard(),
            )
            return
        else:
            warning_banner = (
                f"⚠️ <b>{launch_risk['label'].upper()} WARNING</b>\n"
                f"{launch_risk['reason']}\n"
                "Proceed with caution - Normal Mode allows this trade but does not block it.\n\n"
            )

    text, keyboard, image_url = await _build_dashboard_content(mint, telegram_id, launch_risk, pool_safety)
    text = warning_banner + text
    if image_url:
        try:
            await message.answer_photo(photo=image_url, caption=text, reply_markup=keyboard)
            return
        except Exception:
            pass  # bad/broken image URL - fall back to text-only below
    await message.answer(text, reply_markup=keyboard)


# --- Entry point 1: typed command with the CA already included ---
@router.message(Command("trade"))
async def cmd_trade(message: Message, command: CommandObject):
    if not command.args:
        await message.answer(
            "Usage: <code>/trade &lt;contract address&gt;</code>\n\n"
            "Example:\n<code>/trade 7xKXtg2CW3nY6SDyBhZzM4FTjbLDkP8Uy5NNqjZ8pump</code>"
        )
        return
    await _show_token_dashboard(message, command.args.strip())


# --- Entry point 2: "💰 Buy & Sell" button -> ask for the CA first ---
@router.message(F.text == "💰 Buy & Sell")
async def start_buy_sell(message: Message, state: FSMContext):
    await state.set_state(TradeStates.waiting_for_ca)
    await message.answer("💰 <b>Buy & Sell</b>\n\nPaste the pump.fun contract address (CA) you want to trade:")


@router.callback_query(F.data == "dash:buy_sell")
async def start_buy_sell_inline(callback: CallbackQuery, state: FSMContext):
    """Same as the message-based entry point above, triggered from the main dashboard's inline button."""
    await state.set_state(TradeStates.waiting_for_ca)
    await callback.message.answer("💰 <b>Buy & Sell</b>\n\nPaste the pump.fun contract address (CA) you want to trade:")
    await callback.answer()


@router.message(StateFilter(TradeStates.waiting_for_ca))
async def receive_trade_ca(message: Message, state: FSMContext):
    ca = message.text.strip()
    if len(ca) < 32 or len(ca) > 44:
        await message.answer("⚠️ That doesn't look like a valid Solana address. Please paste the CA again:")
        return
    await state.clear()
    await _show_token_dashboard(message, ca)


@router.callback_query(F.data.startswith("buy:"))
async def handle_buy(callback: CallbackQuery):
    _, mint, sol_amount = callback.data.split(":")
    await callback.answer("Submitting buy...")
    await _execute_trade(
        callback.message, callback.from_user,
        action="buy", mint=mint, amount=float(sol_amount),
        denominated_in_quote="true", display_amount=f"{sol_amount} SOL",
    )


@router.callback_query(F.data.startswith("sell:"))
async def handle_sell(callback: CallbackQuery):
    _, mint, percent = callback.data.split(":")
    await callback.answer("Submitting sell...")
    await _execute_trade(
        callback.message, callback.from_user,
        action="sell", mint=mint, amount=f"{percent}%",
        denominated_in_quote="false", display_amount=f"{percent}% of holdings",
    )


# --- Custom BUY X (type your own SOL amount) ---
@router.callback_query(F.data.startswith("buyx:"))
async def handle_buy_x_prompt(callback: CallbackQuery, state: FSMContext):
    mint = callback.data.split(":")[1]
    await state.update_data(mint=mint)
    await state.set_state(TradeStates.waiting_for_buy_amount)
    await callback.message.answer("💰 How much SOL do you want to buy with? Send a number, e.g. <code>0.75</code>:")
    await callback.answer()


@router.message(StateFilter(TradeStates.waiting_for_buy_amount))
async def receive_buy_amount(message: Message, state: FSMContext):
    try:
        sol_amount = float(message.text.strip())
        if sol_amount <= 0 or sol_amount > 1000:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ That doesn't look like a valid amount. Send a number like <code>0.75</code>:")
        return

    data = await state.get_data()
    mint = data["mint"]
    await state.clear()
    await _execute_trade(
        message, message.from_user,
        action="buy", mint=mint, amount=sol_amount,
        denominated_in_quote="true", display_amount=f"{sol_amount} SOL",
    )


# --- Custom SELL % (type your own percentage) ---
@router.callback_query(F.data.startswith("sellx:"))
async def handle_sell_x_prompt(callback: CallbackQuery, state: FSMContext):
    mint = callback.data.split(":")[1]
    await state.update_data(mint=mint)
    await state.set_state(TradeStates.waiting_for_sell_percent)
    await callback.message.answer("💰 What % of your holdings do you want to sell? Send a number, e.g. <code>35</code>:")
    await callback.answer()


@router.message(StateFilter(TradeStates.waiting_for_sell_percent))
async def receive_sell_percent(message: Message, state: FSMContext):
    try:
        percent = float(message.text.strip())
        if percent <= 0 or percent > 100:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ That doesn't look like a valid percentage. Send a number from 1-100:")
        return

    data = await state.get_data()
    mint = data["mint"]
    await state.clear()
    percent_str = str(int(percent)) if percent == int(percent) else str(percent)
    await _execute_trade(
        message, message.from_user,
        action="sell", mint=mint, amount=f"{percent_str}%",
        denominated_in_quote="false", display_amount=f"{percent_str}% of holdings",
    )


async def _execute_trade(reply_target: Message, tg_user, action: str, mint: str, amount, denominated_in_quote: str, display_amount: str):
    status_msg = await reply_target.answer(f"⏳ Step 1/3: Building the {action.upper()} transaction...")

    user = await ensure_user_exists(tg_user.id, tg_user.username)
    wallet = await get_active_wallet(tg_user.id)
    user_settings = await get_user_settings(tg_user.id)

    try:
        # Step 1: ask pumpapi.io to build the trade (public key only, never the private key)
        raw_tx_bytes = await get_unsigned_trade_tx(
            public_key=wallet.public_key,
            action=action,
            mint=mint,
            amount=amount,
            denominated_in_quote=denominated_in_quote,
            slippage=user_settings.slippage_percent,
            priority_fee=user_settings.priority_fee_sol,
        )
        await status_msg.edit_text(
            f"✅ Step 1/3: Transaction built ({len(raw_tx_bytes)} bytes)\n"
            f"⏳ Step 2/3: Signing with your wallet..."
        )

        # Step 2-4: decrypt just long enough to sign, then let it go out of scope
        async with async_session() as session:
            result = await session.execute(select(Wallet).where(Wallet.id == wallet.id))
            db_wallet = result.scalar_one()
            secret_key_bytes = decrypt_private_key(db_wallet.encrypted_private_key)

        keypair = Keypair.from_bytes(secret_key_bytes)
        signed_tx_bytes = sign_trade_transaction(raw_tx_bytes, keypair)
        del secret_key_bytes, keypair  # explicitly drop the decrypted key from memory

        await status_msg.edit_text(
            f"✅ Step 1/3: Transaction built\n"
            f"✅ Step 2/3: Signed successfully\n"
            f"⏳ Step 3/3: Broadcasting to Solana..."
        )

        # Step 5: broadcast
        signature = await send_signed_transaction(signed_tx_bytes)

        # Step 6: record success
        async with async_session() as session:
            session.add(Trade(
                user_id=user.id, contract_address=mint, action=action,
                amount=str(amount), tx_signature=signature, success=True,
            ))
            await session.commit()

        await status_msg.edit_text(
            f"✅ <b>{action.upper()} successful</b>\n\n"
            f"Amount: {display_amount}\n"
            f"Token: <code>{mint}</code>\n\n"
            f"🔗 https://solscan.io/tx/{signature}"
        )

    except Exception as e:
        async with async_session() as session:
            session.add(Trade(
                user_id=user.id, contract_address=mint, action=action,
                amount=str(amount), success=False, error_message=str(e),
            ))
            await session.commit()

        await status_msg.edit_text(
            f"{status_msg.text}\n\n"
            f"❌ <b>Failed at this step</b>\n<code>{e}</code>\n\n"
            f"<i>If it got past Step 1, the trade engine and your wallet setup are working correctly - "
            f"this failure is most likely just an empty wallet (no SOL to cover the trade + network fee).</i>"
        )


async def _refresh_dashboard_message(message: Message, mint: str, telegram_id: int):
    """Rebuilds and re-renders a token dashboard in place. Photo messages need
    edit_caption, text-only messages need edit_text - handled either way."""
    text, keyboard, _ = await _build_dashboard_content(mint, telegram_id)
    try:
        if message.photo:
            await message.edit_caption(caption=text, reply_markup=keyboard)
        else:
            await message.edit_text(text, reply_markup=keyboard)
    except Exception:
        pass  # Telegram sometimes errors on a no-op edit (identical content) - safe to ignore


@router.callback_query(F.data.startswith("retry_dashboard:"))
async def handle_retry_dashboard(callback: CallbackQuery):
    mint = callback.data.split(":")[1]
    await callback.answer("Retrying...")
    await _show_token_dashboard(callback.message, mint, callback.from_user.id, callback.from_user.username)


@router.callback_query(F.data.startswith("refresh:"))
async def handle_refresh(callback: CallbackQuery):
    mint = callback.data.split(":")[1]
    await _refresh_dashboard_message(callback.message, mint, callback.from_user.id)
    await callback.answer("🔄 Refreshed!")


@router.callback_query(F.data == "main_dashboard")
async def handle_main_dashboard(callback: CallbackQuery):
    text, keyboard = await _build_main_dashboard(callback.from_user.id, callback.from_user.username)
    await callback.message.answer(text, reply_markup=keyboard)
    await callback.answer()


# --- Entry point 3: user just pastes a CA with no command/button first ---
# StateFilter(None) means this only fires when the user isn't already in the
# middle of some other flow (like typing a custom log note), so it can't
# accidentally hijack text meant for a different feature.
@router.message(StateFilter(None), F.text.regexp(SOLANA_ADDRESS_PATTERN))
async def detect_pasted_ca(message: Message, state: FSMContext):
    await _show_token_dashboard(message, message.text.strip())
