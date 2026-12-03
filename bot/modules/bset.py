from asyncio import sleep
from functools import partial
from io import BytesIO
from time import time

from pyrogram.enums import ButtonStyle
from pyrogram.filters import create
from pyrogram.handlers import MessageHandler

from .. import auth_chats, sudo_users
from ..core.config_manager import Config, DEFAULT_CONFIG
from ..helpers.bot_utils import new_task
from ..helpers.db_handler import database
from ..helpers.message_utils import ButtonMaker
from ..helpers.message_utils import (
    delete_message,
    edit_message,
    send_file,
    send_message,
)

handler_dict = {}

BOOL_VARS = ["SET_COMMANDS"]

PROTECTED_VARS = {
    "TELEGRAM_HASH",
    "TELEGRAM_API",
    "OWNER_ID",
    "BOT_TOKEN",
    "DATABASE_URL",
}

RESTART_VARS = {
    "OWNER_ID",
    "TELEGRAM_HASH",
    "TELEGRAM_API",
    "BOT_TOKEN",
    "TG_PROXY",
    "AUTHORIZED_CHATS",
    "DATABASE_URL",
}

DEFAULT_DESP = {
    "GITHUB_PAT": "GitHub Personal Access Token (scope: repo, delete_repo optional).",
    "AUTHORIZED_CHATS": "User/Chat IDs authorized to use the bot. Space-separated. Supports thread IDs with | separator.",
    "BOT_TOKEN": "Telegram Bot Token from @BotFather.",
    "DATABASE_URL": "MongoDB connection string for persistent storage.",
    "OWNER_ID": "Telegram User ID of the bot owner.",
    "SET_COMMANDS": "Auto-set bot commands on start. Default: True.",
    "SUDO_USERS": "User IDs with sudo access. Space-separated.",
    "TELEGRAM_API": "Telegram API ID from my.telegram.org.",
    "TELEGRAM_HASH": "Telegram API Hash from my.telegram.org.",
    "TG_PROXY": "SOCKS5 proxy for Telegram connection. Format: socks5://user:pass@ip:port.",
    "TIMEZONE": "Timezone for messages. Default: Asia/Kolkata.",
    "UPSTREAM_REPO": "GitHub repo URL for bot updates.",
    "UPSTREAM_BRANCH": "Branch for updates. Default: main.",
    "UPTIMEROBOT_API_KEY": "UptimeRobot Main API key. Auto-creates and updates a monitor for BASE_URL.",
    "UPTIMEROBOT_MONITOR_NAME": "Monitor name used in UptimeRobot. Default: TheZake.",
    "REPO_URL": "Repo button link shown in /start.",
    "SUPPORT_URL": "Support button link shown in /start.",
}


async def get_buttons(key=None, edit_mode=False):
    buttons = ButtonMaker()
    if key is None:
        for k in Config.get_all():
            buttons.data_button(k, f"botset editvar {k}")
        buttons.data_button("Close", "botset close", style=ButtonStyle.DANGER)
        msg = "⌬ <b><u>Config Variables</u></b>"
        return msg, buttons.build_menu(2)

    value = Config.get(key)
    if value == "" or value is None:
        value = "None"
    msg = f"<b>Variable:</b> <code>{key}</code>\n\n"
    msg += f"<b>Description:</b> {DEFAULT_DESP.get(key, 'No Description Provided')}\n\n"
    msg += f"<b>Current Value:</b> <code>{value}</code>\n\n"
    buttons.data_button("View Value", f"botset showvar {key}", position="header")
    buttons.data_button("Back", "botset back", position="footer")
    if key in BOOL_VARS:
        msg += "<i>Choose a valid value for the above Var</i>\n\n"
        buttons.data_button("True", f"botset boolvar {key} on")
        buttons.data_button("False", f"botset boolvar {key} off")
    else:
        if edit_mode:
            buttons.data_button("Stop Edit", f"botset editvar {key}")
        else:
            buttons.data_button(
                "Edit Value", f"botset editvar {key} edit", style=ButtonStyle.PRIMARY
            )
        if key not in PROTECTED_VARS:
            buttons.data_button("Reset", f"botset resetvar {key}")
    buttons.data_button(
        "Close", "botset close", position="footer", style=ButtonStyle.DANGER
    )
    if edit_mode and key in RESTART_VARS:
        msg += "\n<b>Note:</b> Restart required for this edit to take effect!\n\n"
    if edit_mode and key not in BOOL_VARS:
        msg += "<i>Send a valid value for the above Var.</i>\n┖ <b>Time Left :</b> <code>60 sec</code>"
    return msg, buttons.build_menu(2)


async def update_buttons(message, key=None, edit_mode=False):
    msg, button = await get_buttons(key, edit_mode)
    await edit_message(message, msg, button)


def apply_id_lists(key, value):
    if key == "AUTHORIZED_CHATS":
        auth_chats.clear()
        for id_ in str(value).split():
            chat_id, *thread_ids = id_.split("|")
            auth_chats[int(chat_id.strip())] = [int(x.strip()) for x in thread_ids]
    elif key == "SUDO_USERS":
        sudo_users.clear()
        for id_ in str(value).split():
            sudo_users.append(int(id_.strip()))


@new_task
async def edit_variable(_, message, pre_message, key):
    handler_dict[message.chat.id] = False
    value = message.text.strip()
    if value.lower() == "true":
        value = True
    elif value.lower() == "false":
        value = False
    elif key in ("AUTHORIZED_CHATS", "SUDO_USERS"):
        try:
            apply_id_lists(key, value)
        except ValueError:
            await send_message(message, f"Invalid value! Check the format of {key}.")
            return await update_buttons(pre_message)
    elif value.isdigit() and key != "TG_PROXY":
        value = int(value)
    Config.set(key, value)
    await update_buttons(pre_message, key)
    await delete_message(message)
    await database.update_config({key: Config.get(key)})


@new_task
async def toggle_bool_var(_, query, pre_message, key, value):
    handler_dict[query.message.chat.id] = False
    bool_value = value == "on"
    Config.set(key, bool_value)
    await update_buttons(pre_message, key)
    await database.update_config({key: bool_value})


@new_task
async def show_var_value(_, query, key):
    value = f"{Config.get(key)}"
    if value == "":
        value = "None"
    if len(value) > 200:
        await query.answer()
        with BytesIO(str.encode(value)) as out_file:
            out_file.name = f"{key}.txt"
            await send_file(query.message, out_file)
    else:
        await query.answer(value, show_alert=True)


async def event_handler(client, query, pfunc, rfunc):
    chat_id = query.message.chat.id
    handler_dict[chat_id] = True
    start_time = update_time = time()

    async def event_filter(_, __, event):
        user = event.from_user or event.sender_chat
        return bool(
            user.id == query.from_user.id and event.chat.id == chat_id and event.text
        )

    handler = client.add_handler(
        MessageHandler(pfunc, filters=create(event_filter)), group=-1
    )
    while handler_dict[chat_id]:
        await sleep(0.5)
        if time() - start_time > 60:
            handler_dict[chat_id] = False
            await rfunc()
        elif time() - update_time > 8 and handler_dict[chat_id]:
            update_time = time()
            msg = await client.get_messages(chat_id, query.message.id)
            text = msg.text.html.split("\n")
            text[-1] = (
                f"┖ <b>Time Left :</b> <code>{round(60 - (time() - start_time), 2)} sec</code>"
            )
            await edit_message(msg, "\n".join(text), msg.reply_markup)
    client.remove_handler(*handler)


@new_task
async def edit_bot_settings(client, query):
    data = query.data.split()
    message = query.message
    handler_dict[message.chat.id] = False
    if data[1] == "close":
        await query.answer()
        await delete_message(message.reply_to_message)
        await delete_message(message)
    elif data[1] == "back":
        await query.answer()
        await update_buttons(message)
    elif data[1] == "editvar":
        await query.answer()
        key = data[2]
        if len(data) > 3 and data[3] == "edit":
            await update_buttons(message, key, True)
            pfunc = partial(edit_variable, pre_message=message, key=key)
            rfunc = partial(update_buttons, message, key, False)
            await event_handler(client, query, pfunc, rfunc)
        else:
            await update_buttons(message, key)
    elif data[1] == "boolvar":
        await query.answer()
        await toggle_bool_var(client, query, message, data[2], data[3])
    elif data[1] == "showvar":
        await show_var_value(client, query, data[2])
    elif data[1] == "resetvar":
        await query.answer()
        key = data[2]
        if key in PROTECTED_VARS:
            return
        value = DEFAULT_CONFIG.get(key, "")
        if key in ("AUTHORIZED_CHATS", "SUDO_USERS"):
            apply_id_lists(key, "")
        Config.set(key, value)
        await update_buttons(message, key)
        await database.update_config({key: value})


@new_task
async def send_bot_settings(_, message):
    handler_dict[message.chat.id] = False
    msg, button = await get_buttons()
    await send_message(message, msg, button)
