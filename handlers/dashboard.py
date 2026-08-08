"""
handlers/dashboard.py
----------------------
This is the bot's home screen (/start). Shows the user's active
wallet address, live SOL balance, current Trading Mode, and the main
action buttons - attached directly to this message as inline buttons,
so the dashboard behaves like a proper "home menu" the same way the
token dashboard does.

Every other screen (Leaderboard, My Stats, Settings, any token
dashboard) includes a "🏠 Main Dashboard" button so users can always
get back home from anywhere.
"""

from aiogram import Router, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from database.crud import ensure_user_exists, get_active_wallet, get_user_settings, update_user_settings
from services.solana_rpc import get_sol_balance

router = Router()


def main_dashboard_keyboard(trading_mode: str) -> InlineKeyboardMarkup:
    switch_label = "⚡ Switch to Normal Mode" if trading_mode == "safety" else "🛡️ Switch to Safety Mode"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Buy & Sell", callback_data="dash:buy_sell")],
        [
            InlineKeyboardButton(text="📊 Leaderboard", callback_data="dash:leaderboard"),
            InlineKeyboardButton(text="👤 My Stats", callback_data="dash:mystats"),
        ],
        [InlineKeyboardButton(text="⚙️ Settings", callback_data="open_settings")],
        [InlineKeyboardButton(text=switch_label, callback_data="toggle_trading_mode")],
    ])


def back_to_dashboard_keyboard() -> InlineKeyboardMarkup:
    """A single 'go home' button, attached to every non-dashboard screen."""
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Main Dashboard", callback_data="main_dashboard")]
    ])


async def _dashboard_text(telegram_id: int, username: str | None) -> str:
    await ensure_user_exists(telegram_id, username)
    wallet = await get_active_wallet(telegram_id)
    settings = await get_user_settings(telegram_id)

    try:
        balance = await get_sol_balance(wallet.public_key)
        balance_line = f"{balance:.4f} SOL"
    except Exception:
        balance_line = "⚠️ couldn't fetch right now"

    mode_label = "Safety Mode 🛡️ (Recommended)" if settings.trading_mode == "safety" else "Normal Mode ⚡"

    return (
        "🩸 <b>Trench Sol Trading Bot</b>\n"
        "<i>Instant safety + launch risk checks for pump.fun tokens - paste a CA and go.</i>\n\n"
        f"👛 <b>Active Wallet ({wallet.label}):</b>\n<code>{wallet.public_key}</code>\n\n"
        f"💰 <b>Balance:</b> {balance_line}\n\n"
        "🛡️ <b>Trading Mode</b>\n"
        f"Current Mode: <b>{mode_label}</b>\n\n"
        "• <b>Normal Mode:</b> Faster trading. Only blocks clear technical scams. "
        "Warns on toxic/high-risk launches but doesn't block them.\n"
        "• <b>Safety Mode:</b> Maximum protection. Blocks technical scams AND "
        "toxic/high-risk launches. Recommended for safer trading."
    )


async def _build_main_dashboard(telegram_id: int, username: str | None) -> tuple[str, InlineKeyboardMarkup]:
    text = await _dashboard_text(telegram_id, username)
    settings = await get_user_settings(telegram_id)
    return text, main_dashboard_keyboard(settings.trading_mode)


@router.message(CommandStart())
async def cmd_start(message: Message):
    text, keyboard = await _build_main_dashboard(message.from_user.id, message.from_user.username)
    await message.answer(text, reply_markup=keyboard)


@router.message(Command("dashboard"))
async def cmd_dashboard(message: Message):
    text, keyboard = await _build_main_dashboard(message.from_user.id, message.from_user.username)
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(F.data == "toggle_trading_mode")
async def handle_toggle_trading_mode(callback: CallbackQuery):
    settings = await get_user_settings(callback.from_user.id)
    new_mode = "normal" if settings.trading_mode == "safety" else "safety"
    await update_user_settings(callback.from_user.id, trading_mode=new_mode)

    text, keyboard = await _build_main_dashboard(callback.from_user.id, callback.from_user.username)
    try:
        await callback.message.edit_text(text, reply_markup=keyboard)
    except Exception:
        pass
    await callback.answer(f"Switched to {'Safety' if new_mode == 'safety' else 'Normal'} Mode")


# --- Leaderboard ---
async def _send_leaderboard(message: Message):
    await message.answer(
        "📊 <b>Leaderboard</b>\n\n<i>(Top callers ranking coming soon — button confirmed working!)</i>",
        reply_markup=back_to_dashboard_keyboard(),
    )


@router.message(Command("leaderboard"))
async def cmd_leaderboard(message: Message):
    await _send_leaderboard(message)


@router.callback_query(F.data == "dash:leaderboard")
async def handle_leaderboard_callback(callback: CallbackQuery):
    await _send_leaderboard(callback.message)
    await callback.answer()


# --- My Stats ---
async def _send_my_stats(message: Message):
    await message.answer(
        "👤 <b>My Stats</b>\n\n<i>(Your trade history and stats coming soon — button confirmed working!)</i>",
        reply_markup=back_to_dashboard_keyboard(),
    )


@router.message(Command("me"))
async def cmd_me(message: Message):
    await _send_my_stats(message)


@router.callback_query(F.data == "dash:mystats")
async def handle_mystats_callback(callback: CallbackQuery):
    await _send_my_stats(callback.message)
    await callback.answer()
