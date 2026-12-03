from datetime import datetime
from os import execl as osexecl
from sys import executable

from aiofiles import open as aiopen
from aiofiles.os import path as aiopath, remove
from pytz import timezone
from pyrogram.enums import ButtonStyle
from pyrogram.types import LinkPreviewOptions

from bot.version import get_version

from .. import DOWNLOAD_DIR, LOGGER
from ..core.config_manager import Config
from ..core.tg_client import TgClient
from ..helpers.bot_utils import THREAD_POOL, cmd_exec, new_task
from ..helpers.message_utils import ButtonMaker
from ..helpers.message_utils import delete_message, send_message


@new_task
async def restart_bot(_, message):
    buttons = ButtonMaker()
    buttons.data_button("Yes!", "botrestart confirm", style=ButtonStyle.SUCCESS)
    buttons.data_button("No!", "botrestart cancel", style=ButtonStyle.DANGER)
    await send_message(
        message,
        "<i>Are you really sure you want to restart the bot ?</i>",
        buttons.build_menu(2),
    )


@new_task
async def confirm_restart(_, query):
    await query.answer()
    data = query.data.split()
    message = query.message
    reply_to = message.reply_to_message
    await delete_message(message)
    if data[1] != "confirm":
        await delete_message(reply_to)
        return

    restart_message = await send_message(reply_to, "<i>Restarting...</i>")

    await TgClient.stop()
    THREAD_POOL.shutdown(wait=False)

    await cmd_exec(["pkill", "-9", "-f", "gunicorn"])
    await cmd_exec(["python3", "updater.py"])

    try:
        async with aiopen(".restartmsg", "w") as f:
            await f.write(f"{restart_message.chat.id}\n{restart_message.id}\n")
    except Exception:
        pass

    try:
        await cmd_exec(["rm", "-rf", DOWNLOAD_DIR])
    except Exception:
        pass

    osexecl(executable, executable, "-m", "bot")


def _restart_header(now):
    return (
        "⌬ <b><i>Restarted Successfully!</i></b>\n"
        f"┟ <b>Date:</b> {now.strftime('%d/%m/%y')}\n"
        f"┠ <b>Time:</b> {now.strftime('%I:%M:%S %p')}\n"
        f"┠ <b>TimeZone:</b> {Config.TIMEZONE}\n"
        f"┠ <b>Branch:</b> {Config.UPSTREAM_BRANCH}\n"
        f"┖ <b>Version:</b> {get_version()}"
    )


async def restart_notification():
    if not await aiopath.isfile(".restartmsg"):
        return
    try:
        with open(".restartmsg") as f:
            chat_id, msg_id = map(int, f)
    except Exception:
        chat_id, msg_id = 0, 0

    now = datetime.now(timezone(Config.TIMEZONE))
    try:
        await TgClient.bot.edit_message_text(
            chat_id=chat_id,
            message_id=msg_id,
            text=_restart_header(now),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )
    except Exception as e:
        LOGGER.error(e)
    await remove(".restartmsg")
