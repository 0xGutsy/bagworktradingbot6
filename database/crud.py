"""
database/crud.py
-----------------
"CRUD" is just a common name for "Create/Read/Update/Delete" helpers -
small reusable functions that talk to the database so we don't repeat
the same code in every feature file.
"""

from sqlalchemy import select
from solders.keypair import Keypair

from database.db import async_session
from database.models import User, Wallet, UserSettings, LaunchEvent
from security.wallet_crypto import encrypt_private_key

MAX_WALLETS_PER_USER = 10


async def ensure_user_exists(telegram_id: int, username: str | None) -> User:
    """Looks up a user by their Telegram ID, creating them if they're new."""
    async with async_session() as session:
        result = await session.execute(select(User).where(User.telegram_id == telegram_id))
        user = result.scalar_one_or_none()
        if user is None:
            user = User(telegram_id=telegram_id, username=username)
            session.add(user)
            await session.commit()
            await session.refresh(user)
        return user


# --- Wallets (multi-wallet support) ---

async def get_active_wallet(telegram_id: int) -> Wallet:
    """
    Returns the user's current active wallet, auto-generating their
    very first wallet if they don't have one yet.
    """
    user = await ensure_user_exists(telegram_id, None)

    async with async_session() as session:
        result = await session.execute(
            select(Wallet).where(Wallet.user_id == user.id, Wallet.is_active == True)  # noqa: E712
        )
        wallet = result.scalar_one_or_none()
        if wallet:
            return wallet

        # No active wallet - check if they have any wallets at all first
        result = await session.execute(select(Wallet).where(Wallet.user_id == user.id))
        any_wallet = result.scalar_one_or_none()
        if any_wallet:
            any_wallet.is_active = True
            await session.commit()
            await session.refresh(any_wallet)
            return any_wallet

    # Brand new user - generate their first wallet
    return await create_wallet(telegram_id, make_active=True)


async def create_wallet(telegram_id: int, make_active: bool = False) -> Wallet | None:
    """
    Generates a brand-new real Solana wallet for this user. Returns
    None if they've already hit the 10-wallet cap instead of creating
    an 11th.
    """
    user = await ensure_user_exists(telegram_id, None)

    async with async_session() as session:
        result = await session.execute(select(Wallet).where(Wallet.user_id == user.id))
        existing = result.scalars().all()

        if len(existing) >= MAX_WALLETS_PER_USER:
            return None

        if make_active:
            for w in existing:
                w.is_active = False

        keypair = Keypair()
        wallet = Wallet(
            user_id=user.id,
            public_key=str(keypair.pubkey()),
            encrypted_private_key=encrypt_private_key(bytes(keypair)),
            label=f"Wallet {len(existing) + 1}",
            is_active=make_active or len(existing) == 0,  # first-ever wallet is always active
        )
        session.add(wallet)
        await session.commit()
        await session.refresh(wallet)
        return wallet


async def list_wallets(telegram_id: int) -> list[Wallet]:
    user = await ensure_user_exists(telegram_id, None)
    async with async_session() as session:
        result = await session.execute(
            select(Wallet).where(Wallet.user_id == user.id).order_by(Wallet.id)
        )
        return list(result.scalars().all())


async def set_active_wallet(telegram_id: int, wallet_id: int) -> bool:
    """Switches the active wallet. Returns False if that wallet doesn't belong to this user."""
    user = await ensure_user_exists(telegram_id, None)
    async with async_session() as session:
        result = await session.execute(select(Wallet).where(Wallet.user_id == user.id))
        wallets = result.scalars().all()

        target = next((w for w in wallets if w.id == wallet_id), None)
        if target is None:
            return False

        for w in wallets:
            w.is_active = (w.id == wallet_id)
        await session.commit()
        return True


async def get_wallet_by_id(telegram_id: int, wallet_id: int) -> Wallet | None:
    """Ownership-checked wallet lookup - used for things like exporting a private key."""
    user = await ensure_user_exists(telegram_id, None)
    async with async_session() as session:
        result = await session.execute(
            select(Wallet).where(Wallet.id == wallet_id, Wallet.user_id == user.id)
        )
        return result.scalar_one_or_none()


# --- Settings ---

async def get_user_settings(telegram_id: int) -> UserSettings:
    """Returns the user's trading settings, creating default ones if needed."""
    user = await ensure_user_exists(telegram_id, None)
    async with async_session() as session:
        result = await session.execute(select(UserSettings).where(UserSettings.user_id == user.id))
        settings = result.scalar_one_or_none()
        if settings is None:
            settings = UserSettings(user_id=user.id)
            session.add(settings)
            await session.commit()
            await session.refresh(settings)
        return settings


async def update_user_settings(telegram_id: int, **fields) -> UserSettings:
    await get_user_settings(telegram_id)  # ensures a row exists first
    user = await ensure_user_exists(telegram_id, None)
    async with async_session() as session:
        result = await session.execute(select(UserSettings).where(UserSettings.user_id == user.id))
        settings = result.scalar_one()
        for key, value in fields.items():
            setattr(settings, key, value)
        await session.commit()
        await session.refresh(settings)
        return settings


# --- Launch events (free, stream-sourced - basis for Launch Risk / Dump Risk) ---

async def record_launch_event(contract_address: str, wallet_address: str, action: str, token_amount: float) -> None:
    """Records one real buy/sell seen on the live stream, for a token someone has actually pasted into the bot."""
    async with async_session() as session:
        session.add(LaunchEvent(
            contract_address=contract_address, wallet_address=wallet_address,
            action=action, token_amount=token_amount,
        ))
        await session.commit()


async def get_launch_events_for_mint(contract_address: str) -> list[LaunchEvent]:
    """All recorded buy/sell events for a token, oldest first (needed to see the earliest buyers in order)."""
    async with async_session() as session:
        result = await session.execute(
            select(LaunchEvent)
            .where(LaunchEvent.contract_address == contract_address)
            .order_by(LaunchEvent.created_at.asc())
        )
        return list(result.scalars().all())
