# ruff: noqa: E402

import sys
import faulthandler
from sys import stderr
from logging import FileHandler, getLogger

faulthandler.enable(file=stderr, all_threads=True)

from .core.config_manager import Config

Config.load()

from datetime import datetime
from logging import Formatter
from time import localtime

from pytz import timezone

from . import LOGGER, bot_loop

for _h in getLogger().handlers:
    if isinstance(_h, FileHandler):
        try:
            faulthandler.enable(file=_h.stream.fileno(), all_threads=True)
        except Exception:
            pass
        break

from .core.tg_client import TgClient


async def main():
    from asyncio import gather

    from .core.startup import (
        load_configurations,
        load_settings,
        save_settings,
        update_variables,
    )
    from .helpers.bot_utils import clean_all

    await load_settings()

    from .helpers.bot_commands import BotCommands

    BotCommands.refresh_commands()

    try:
        tz = timezone(Config.TIMEZONE)
    except Exception:
        from pytz import utc

        tz = utc

    def changetz(*args):
        try:
            return datetime.now(tz).timetuple()
        except Exception:
            return localtime()

    Formatter.converter = changetz

    await TgClient.start_bot()
    await gather(load_configurations(), update_variables())
    await save_settings()
    await clean_all()


bot_loop.run_until_complete(main())


def _handle_asyncio_exception(loop, context):
    exc = context.get("exception")
    if exc and isinstance(exc, (KeyError, ValueError)):
        msg = str(exc)
        msg_lower = msg.lower()
        if "unknown constructor" in msg_lower or "server sent an unknown" in msg_lower:
            LOGGER.warning(f"Pyrogram schema mismatch (tg side): {msg}")
            return
    loop.default_exception_handler(context)


bot_loop.set_exception_handler(_handle_asyncio_exception)

from .core.handlers import add_handlers

bot_loop.run_until_complete(add_handlers())

from .modules import restart_notification

try:
    bot_loop.run_until_complete(restart_notification())
except Exception as e:
    LOGGER.error(f"restart_notification error: {e}")

from .helpers.tunnel_monitor import start_tunnel_monitor

start_tunnel_monitor()

LOGGER.info("Zake Client(s) & Services Started !")
bot_loop.run_forever()
