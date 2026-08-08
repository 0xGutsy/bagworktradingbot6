"""
main.py
-------
This is the file that actually starts the bot. Think of it as the
"power button" - everything else is just parts sitting quietly until
this file wires them together and switches it on.
"""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from config import BOT_TOKEN
from database.db import init_db
from handlers.dashboard import router as dashboard_router
from handlers.wallet import router as wallet_router
from handlers.trade import router as trade_router
from handlers.settings import router as settings_router
from services.pump_stream import run_stream_listener

logging.basicConfig(level=logging.INFO)


async def main():
    # Make sure our "spreadsheets" (database tables) exist before anything else runs
    await init_db()

    # Start the free background listener that keeps migration status and
    # Launch Risk data up to date (see services/pump_stream.py) - runs
    # alongside the bot.
    asyncio.create_task(run_stream_listener())

    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    # Sets what shows up when someone taps the "Menu" button in Telegram
    await bot.set_my_commands([
        BotCommand(command="start", description="Your gateway to pump.fun trading"),
        BotCommand(command="dashboard", description="Show your main dashboard"),
        BotCommand(command="trade", description="Open a token's Buy & Sell dashboard"),
        BotCommand(command="wallet", description="View your active wallet"),
        BotCommand(command="leaderboard", description="See top callers"),
        BotCommand(command="me", description="Your personal stats"),
        BotCommand(command="settings", description="Wallets, fees, Anti-MEV"),
    ])

    dp = Dispatcher(storage=MemoryStorage())

    # Plug in features. Order matters a little: trade_router owns "💰 Buy & Sell"
    # and wallet_router/settings_router own their own commands, so they're
    # registered before dashboard_router (which only has fallback/placeholder
    # handlers).
    dp.include_router(wallet_router)
    dp.include_router(trade_router)
    dp.include_router(settings_router)
    dp.include_router(dashboard_router)

    # This tells Telegram to keep sending us messages until we stop the program
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
