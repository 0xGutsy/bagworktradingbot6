"""
handlers/settings.py
---------------------
Everything under the Settings button lives here, shared identically
between the main dashboard and any token dashboard:

  🔑 Export Private Key  - shows the active wallet's raw private key,
                            behind a confirmation step (irreversible
                            to un-show once seen, so we ask first)
  👛 Manage Wallets       - list/switch/generate wallets (up to 10)
  💸 Priority Fee         - how much extra SOL to pay to land trades faster
  🛡️ Anti-MEV             - when on, boosts the fee past pumpapi.io's
                            0.00023 SOL threshold, which pumpapi.io
                            automatically routes as a Jito tip - real
                            front-running protection, not just a label
"""

from aiogram import Router, F
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from database.crud import (
    ensure_user_exists, list_wallets, create_wallet, set_active_wallet,
    get_wallet_by_id, get_user_settings, update_user_settings, MAX_WALLETS_PER_USER,
)
from security.wallet_crypto import decrypt_private_key
from solders.keypair import Keypair

router = Router()

# pumpapi.io auto-routes ~90% of any priorityFee >= this value as a Jito
# tip (see their docs) - that's what actually gives real MEV protection.
ANTI_MEV_PRIORITY_FEE = 0.0003


class SettingsStates(StatesGroup):
    waiting_for_fee = State()


def _main_settings_keyboard(settings) -> InlineKeyboardMarkup:
    mev_label = "🛡️ Anti-MEV: ON ✅" if settings.anti_mev_enabled else "🛡️ Anti-MEV: OFF"
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔑 Export Private Key", callback_data="settings:export_pk")],
        [InlineKeyboardButton(text="👛 Manage Wallets", callback_data="settings:wallets")],
        [InlineKeyboardButton(text=f"💸 Priority Fee: {settings.priority_fee_sol} SOL", callback_data="settings:set_fee")],
        [InlineKeyboardButton(text=mev_label, callback_data="settings:toggle_mev")],
        [InlineKeyboardButton(text="🏠 Main Dashboard", callback_data="main_dashboard")],
    ])


async def build_settings_content(telegram_id: int, username: str | None) -> tuple[str, InlineKeyboardMarkup]:
    await ensure_user_exists(telegram_id, username)
    settings = await get_user_settings(telegram_id)
    text = (
        "⚙️ <b>Settings</b>\n\n"
        f"Priority fee: <b>{settings.priority_fee_sol} SOL</b> per trade\n"
        f"Anti-MEV: <b>{'ON' if settings.anti_mev_enabled else 'OFF'}</b>\n\n"
        "<i>Anti-MEV boosts your priority fee enough to trigger automatic Jito-tip routing, "
        "which protects against front-running.</i>"
    )
    return text, _main_settings_keyboard(settings)


async def show_settings(message: Message, telegram_id: int, username: str | None):
    text, keyboard = await build_settings_content(telegram_id, username)
    await message.answer(text, reply_markup=keyboard)


# --- Entry points ---
@router.message(Command("settings"))
@router.message(F.text == "⚙️ Settings")
async def cmd_settings(message: Message):
    await show_settings(message, message.from_user.id, message.from_user.username)


@router.callback_query(F.data == "open_settings")
async def handle_open_settings_callback(callback: CallbackQuery):
    """Reached from a token dashboard's Settings button - same content as the main menu's."""
    await show_settings(callback.message, callback.from_user.id, callback.from_user.username)
    await callback.answer()


@router.callback_query(F.data == "settings:back")
async def handle_back(callback: CallbackQuery):
    text, keyboard = await build_settings_content(callback.from_user.id, callback.from_user.username)
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


# --- Export Private Key ---
@router.callback_query(F.data == "settings:export_pk")
async def handle_export_pk_prompt(callback: CallbackQuery):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⚠️ Yes, show my private key", callback_data="settings:export_pk_confirm")],
        [InlineKeyboardButton(text="◀️ Cancel", callback_data="settings:back")],
    ])
    await callback.message.edit_text(
        "🔑 <b>Export Private Key</b>\n\n"
        "This reveals full control over your <b>active</b> wallet's funds.\n\n"
        "⚠️ Anyone who sees this message can drain the wallet. Only continue if "
        "you're in a private chat, and delete the message immediately after copying it.",
        reply_markup=kb,
    )
    await callback.answer()


@router.callback_query(F.data == "settings:export_pk_confirm")
async def handle_export_pk_confirm(callback: CallbackQuery):
    wallets = await list_wallets(callback.from_user.id)
    active = next((w for w in wallets if w.is_active), None)
    if not active:
        await callback.answer("No active wallet found.", show_alert=True)
        return

    secret_bytes = decrypt_private_key(active.encrypted_private_key)
    keypair = Keypair.from_bytes(secret_bytes)
    private_key_str = str(keypair)
    del secret_bytes, keypair

    await callback.message.answer(
        f"🔑 <b>{active.label}</b> private key:\n\n<code>{private_key_str}</code>\n\n"
        "⚠️ Delete this message now that you've copied it."
    )
    await callback.answer()


# --- Manage Wallets ---
def _wallets_keyboard(wallets) -> InlineKeyboardMarkup:
    rows = []
    for w in wallets:
        label = f"{'✅ ' if w.is_active else ''}{w.label} ({w.public_key[:4]}...{w.public_key[-4:]})"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"settings:switch:{w.id}")])
    if len(wallets) < MAX_WALLETS_PER_USER:
        rows.append([InlineKeyboardButton(text="➕ Generate New Wallet", callback_data="settings:new_wallet")])
    rows.append([InlineKeyboardButton(text="◀️ Back", callback_data="settings:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "settings:wallets")
async def handle_wallets_menu(callback: CallbackQuery):
    wallets = await list_wallets(callback.from_user.id)
    await callback.message.edit_text(
        f"👛 <b>Your Wallets</b> ({len(wallets)}/{MAX_WALLETS_PER_USER})\n\n"
        "Tap a wallet to make it active, or generate a new one.",
        reply_markup=_wallets_keyboard(wallets),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("settings:switch:"))
async def handle_switch_wallet(callback: CallbackQuery):
    wallet_id = int(callback.data.split(":")[2])
    ok = await set_active_wallet(callback.from_user.id, wallet_id)
    if not ok:
        await callback.answer("Couldn't find that wallet.", show_alert=True)
        return

    wallets = await list_wallets(callback.from_user.id)
    await callback.message.edit_text(
        f"👛 <b>Your Wallets</b> ({len(wallets)}/{MAX_WALLETS_PER_USER})\n\n"
        "Tap a wallet to make it active, or generate a new one.",
        reply_markup=_wallets_keyboard(wallets),
    )
    await callback.answer("✅ Active wallet switched!")


@router.callback_query(F.data == "settings:new_wallet")
async def handle_new_wallet(callback: CallbackQuery):
    wallet = await create_wallet(callback.from_user.id)
    if wallet is None:
        await callback.answer(f"You've hit the {MAX_WALLETS_PER_USER}-wallet limit.", show_alert=True)
        return

    wallets = await list_wallets(callback.from_user.id)
    await callback.message.edit_text(
        f"👛 <b>Your Wallets</b> ({len(wallets)}/{MAX_WALLETS_PER_USER})\n\n"
        "Tap a wallet to make it active, or generate a new one.",
        reply_markup=_wallets_keyboard(wallets),
    )
    await callback.answer(f"✅ {wallet.label} created!")


# --- Priority Fee ---
@router.callback_query(F.data == "settings:set_fee")
async def handle_set_fee_prompt(callback: CallbackQuery, state: FSMContext):
    await state.set_state(SettingsStates.waiting_for_fee)
    await callback.message.answer(
        "💸 Send the priority fee you want to use, in SOL (e.g. <code>0.0002</code>).\n\n"
        "Higher = trades land faster but cost a little more. Typical range: 0.0001–0.0005."
    )
    await callback.answer()


@router.message(StateFilter(SettingsStates.waiting_for_fee))
async def handle_set_fee_value(message: Message, state: FSMContext):
    try:
        fee = float(message.text.strip())
        if fee <= 0 or fee > 0.05:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ That doesn't look like a valid fee. Send a number like <code>0.0002</code>:")
        return

    await update_user_settings(message.from_user.id, priority_fee_sol=fee)
    await state.clear()
    await message.answer(f"✅ Priority fee updated to <b>{fee} SOL</b>.")


# --- Anti-MEV toggle ---
@router.callback_query(F.data == "settings:toggle_mev")
async def handle_toggle_mev(callback: CallbackQuery):
    settings = await get_user_settings(callback.from_user.id)
    new_state = not settings.anti_mev_enabled
    updated_fields = {"anti_mev_enabled": new_state}
    if new_state:
        updated_fields["priority_fee_sol"] = ANTI_MEV_PRIORITY_FEE
    await update_user_settings(callback.from_user.id, **updated_fields)

    text, keyboard = await build_settings_content(callback.from_user.id, callback.from_user.username)
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer("✅ Anti-MEV " + ("enabled" if new_state else "disabled"))
