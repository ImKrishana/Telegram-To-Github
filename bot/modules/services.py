from asyncio import to_thread
from html import escape

from aiofiles import open as aiopen
from cloudscraper import create_scraper
from pyrogram.enums import ButtonStyle

from .. import LOGGER
from ..core.config_manager import Config
from ..helpers.bot_utils import new_task
from ..helpers.db_handler import database
from ..helpers.message_utils import ButtonMaker
from ..helpers.filters import CustomFilters
from ..helpers.message_utils import (
    delete_message,
    edit_reply_markup,
    send_file,
    send_message,
)


@new_task
async def start(_, message):
    userid = message.from_user.id
    buttons = ButtonMaker()
    if Config.REPO_URL:
        buttons.url_button("Repo", Config.REPO_URL)
    if Config.SUPPORT_URL:
        buttons.url_button("Support", Config.SUPPORT_URL)
    reply_markup = buttons.build_menu(2) if any(buttons.buttons.values()) else None

    if len(message.command) > 1 and message.command[1] == "thezake":
        await delete_message(message)

    if await CustomFilters.authorized(_, message):
        await send_message(
            message,
            "<i>Bot is up and running. You are an authorized user.</i>",
            reply_markup,
        )
    else:
        await send_message(
            message,
            "<i>You are not an authorized user! Deploy your own TheZake bot</i>",
            reply_markup,
        )
    await database.set_pm_users(userid)


@new_task
async def log(_, message):
    uid = message.from_user.id
    buttons = ButtonMaker()
    buttons.data_button("Log Disp", f"log {uid} disp")
    buttons.data_button("Web Log", f"log {uid} web")
    buttons.data_button("Close", f"log {uid} close", style=ButtonStyle.DANGER)
    await send_file(message, "log.txt", buttons=buttons.build_menu(2))


@new_task
async def log_cb(_, query):
    data = query.data.split()
    message = query.message
    user_id = query.from_user.id
    if user_id != int(data[1]):
        await query.answer("Not Yours!", show_alert=True)
    elif data[2] == "close":
        await query.answer()
        await delete_message(message, message.reply_to_message)
    elif data[2] == "disp":
        await query.answer("Fetching Log..")
        async with aiopen("log.txt", "r") as f:
            content = await f.read()

        def parse(line):
            parts = line.split("] [", 1)
            return f"[{parts[1]}" if len(parts) > 1 else line

        try:
            res, total = [], 0
            for line in reversed(content.splitlines()):
                line = parse(line)
                res.append(line)
                total += len(line) + 1
                if total > 3500:
                    break

            log_text = escape("\n".join(reversed(res)))
            text = (
                f"<b>Showing Last {len(res)} Lines from log.txt:</b> \n\n"
                "----------<b>START LOG</b>----------\n\n"
                f"<blockquote expandable>{log_text}</blockquote>\n"
                "----------<b>END LOG</b>----------"
            )

            btn = ButtonMaker()
            btn.data_button("Close", f"log {user_id} close", style=ButtonStyle.DANGER)
            await send_message(message, text, btn.build_menu(1))
            await edit_reply_markup(message, None)
        except Exception as err:
            LOGGER.error(f"TG Log Display : {str(err)}")
    elif data[2] == "web":
        boundary = "R1eFDeaC554BUkLF"
        headers = {
            "Content-Type": f"multipart/form-data; boundary=----WebKitFormBoundary{boundary}",
            "Origin": "https://spaceb.in",
            "Referer": "https://spaceb.in/",
            "sec-ch-ua": '"Not-A.Brand";v="99", "Chromium";v="124"',
            "sec-ch-ua-mobile": "?1",
            "sec-ch-ua-platform": '"Android"',
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-User": "?1",
            "Upgrade-Insecure-Requests": "1",
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36",
        }

        async with aiopen("log.txt", "r") as f:
            content = await f.read()

        body = (
            f"------WebKitFormBoundary{boundary}\r\n"
            f'Content-Disposition: form-data; name="content"\r\n\r\n'
            f"{content}\r\n"
            f"------WebKitFormBoundary{boundary}--\r\n"
        )

        resp = await to_thread(
            create_scraper().request,
            "POST",
            "https://spaceb.in/",
            headers=headers,
            data=body,
        )
        if resp.status_code == 200:
            await query.answer("Generating..")
            btn = ButtonMaker()
            btn.url_button("📨 Web Paste (SB)", resp.url, style=ButtonStyle.PRIMARY)
            await edit_reply_markup(message, btn.build_menu(1))
        else:
            await query.answer("Web Paste Failed ! Check Logs", show_alert=True)
