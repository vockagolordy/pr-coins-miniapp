import asyncio
import os
from contextlib import suppress
from urllib.parse import urlsplit

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from apps.bot.notices import deliver_notices
from packages.db.connection import create_engine


def create_dispatcher(app_url: str) -> Dispatcher:
    url = urlsplit(app_url)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("MINI_APP_URL must be an HTTPS URL without credentials")
    dispatcher = Dispatcher()

    @dispatcher.message(CommandStart(), lambda message: message.chat.type == "private")
    async def start(message: Message):
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Открыть Пиар-коины", web_app=WebAppInfo(url=app_url))]
            ]
        )
        await message.answer("Добро пожаловать! Откройте приложение форума.", reply_markup=keyboard)

    return dispatcher


async def main():
    dispatcher = create_dispatcher(os.environ["MINI_APP_URL"])
    async with Bot(os.environ["BOT_TOKEN"]) as bot:
        engine = create_engine()
        notices = asyncio.create_task(deliver_notices(engine, bot))
        try:
            await dispatcher.start_polling(bot, close_bot_session=False)
        finally:
            notices.cancel()
            with suppress(asyncio.CancelledError):
                await notices
            await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
