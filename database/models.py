"""
database/models.py
-------------------
Think of this file as designing the "spreadsheets" the bot will use
to remember things. Each class below = one spreadsheet (table).
Each attribute = one column in that spreadsheet.
"""

from datetime import datetime
from sqlalchemy import String, BigInteger, Float, ForeignKey, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    """One row per Telegram user who has ever pressed /start."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    opted_in_leaderboard: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class Wallet(Base):
    """
    A user can have up to 10 of these. Exactly one is marked active at
    a time - that's the wallet used for trading and balance checks.
    """
    __tablename__ = "wallets"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    public_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    encrypted_private_key: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(String(32), default="Wallet 1")
    is_active: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class UserSettings(Base):
    """One row per user: trading preferences (fees, slippage, anti-MEV, trading mode)."""
    __tablename__ = "user_settings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), unique=True, index=True)
    priority_fee_sol: Mapped[float] = mapped_column(default=0.0001)
    slippage_percent: Mapped[int] = mapped_column(default=20)
    buyback_fee_percent: Mapped[float] = mapped_column(default=0.0)  # used once the Buyback Wallet stage is built
    anti_mev_enabled: Mapped[bool] = mapped_column(default=False)
    trading_mode: Mapped[str] = mapped_column(String(10), default="safety")  # "safety" or "normal"


class BuybackPool(Base):
    """One row per token's community buyback wallet (built in a later stage)."""
    __tablename__ = "buyback_pools"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    contract_address: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    deposit_wallet: Mapped[str] = mapped_column(String(64))
    goal_sol: Mapped[float] = mapped_column(default=0.0)
    current_sol: Mapped[float] = mapped_column(default=0.0)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class Trade(Base):
    """One row per actual executed buy/sell order (real money moving)."""
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    contract_address: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(4))  # "buy" or "sell"
    amount: Mapped[str] = mapped_column(String(32))  # e.g. "0.5" (SOL) or "20%" (of holdings)
    tx_signature: Mapped[str | None] = mapped_column(String(128), nullable=True)
    success: Mapped[bool] = mapped_column(default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


class LaunchEvent(Base):
    """
    One row per real buy/sell seen on the live data stream, for any
    token a user has actually pasted into the bot (not the whole
    global firehose - that would be wasteful). This is the raw
    material Launch Risk / Dump Risk analysis is computed from: how
    concentrated the earliest buyers were right after a token launched.
    Only reflects activity from whenever the bot started watching a
    given token onward - not full historical depth.
    """
    __tablename__ = "launch_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    contract_address: Mapped[str] = mapped_column(String(64), index=True)
    wallet_address: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(4))  # "buy" or "sell"
    token_amount: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)
