from asyncio import create_subprocess_exec, create_subprocess_shell, gather, to_thread
from asyncio.subprocess import PIPE
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from shutil import rmtree

from aiofiles.os import makedirs as aiomakedirs
from aiofiles.os import path as aiopath
from aiofiles.os import remove
from pyrogram.enums import ChatAction
from pyrogram.errors import ChannelInvalid, PeerIdInvalid, RPCError, UserNotParticipant

from .. import DOWNLOAD_DIR, LOGGER, bot_loop, user_data
from ..core.tg_client import TgClient
from .message_utils import ButtonMaker

THREAD_POOL = ThreadPoolExecutor(max_workers=1000)


def update_user_ldata(id_, key, value):
    user_data.setdefault(id_, {})
    user_data[id_][key] = value


async def cmd_exec(cmd, shell=False):
    if shell:
        proc = await create_subprocess_shell(cmd, stdout=PIPE, stderr=PIPE)
    else:
        proc = await create_subprocess_exec(*cmd, stdout=PIPE, stderr=PIPE)
    stdout, stderr = await proc.communicate()
    try:
        stdout = stdout.decode().strip()
    except Exception:
        stdout = "Unable to decode the response!"
    try:
        stderr = stderr.decode().strip()
    except Exception:
        stderr = "Unable to decode the error!"
    return stdout, stderr, proc.returncode


def new_task(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        task = bot_loop.create_task(func(*args, **kwargs))
        return task

    return wrapper


async def chat_info(channel_id):
    channel_id = str(channel_id).strip()
    if channel_id.startswith("-100"):
        channel_id = int(channel_id)
    elif channel_id.startswith("@"):
        channel_id = channel_id.replace("@", "")
    else:
        return None
    try:
        return await TgClient.bot.get_chat(channel_id)
    except (PeerIdInvalid, ChannelInvalid) as e:
        LOGGER.error(f"{e.NAME}: {e.MESSAGE} for {channel_id}")
        return None


async def forcesub(message, ids, button=None):
    join_button = {}
    _msg = ""

    async def _check_channel(channel_id):
        chat = await chat_info(channel_id)
        if chat is None:
            return None
        try:
            await chat.get_member(message.from_user.id)
            return None
        except UserNotParticipant:
            if username := chat.username:
                invite_link = f"https://t.me/{username}"
            else:
                invite_link = chat.invite_link
            return (chat.title, invite_link)
        except RPCError as e:
            LOGGER.error(f"{e.NAME}: {e.MESSAGE} for {channel_id}")
        except Exception as e:
            LOGGER.error(f"{e} for {channel_id}")
        return None

    results = await gather(*[_check_channel(cid) for cid in ids.split()])
    for result in results:
        if result:
            title, link = result
            join_button[title] = link

    if join_button:
        if button is None:
            button = ButtonMaker()
        _msg = "┠ Channel(s) pending to be joined, Join Now!"
        for key, value in join_button.items():
            button.url_button(f"Join {key}", value, "footer")
    return _msg, button


async def user_info(user_id):
    try:
        return await TgClient.bot.get_users(user_id)
    except Exception:
        return ""


async def check_botpm(message, button=None):
    try:
        await TgClient.bot.send_chat_action(message.from_user.id, ChatAction.TYPING)
        return None, button
    except Exception:
        if button is None:
            button = ButtonMaker()
        _msg = "┠ <i>Bot isn't Started in PM or Inbox (Private)</i>"
        button.url_button(
            "Start Bot Now", f"https://t.me/{TgClient.BNAME}?start=start", "header"
        )
        return _msg, button


async def clean_target(opath):
    if await aiopath.exists(opath):
        LOGGER.info(f"Cleaning Target: {opath}")
        try:
            if await aiopath.isdir(opath):
                await to_thread(rmtree, opath, ignore_errors=True)
            else:
                await remove(opath)
        except Exception as e:
            LOGGER.error(str(e))


async def clean_download(opath):
    if await aiopath.exists(opath):
        LOGGER.info(f"Cleaning Download: {opath}")
        try:
            await to_thread(rmtree, opath, ignore_errors=True)
        except Exception as e:
            LOGGER.error(str(e))


async def clean_all():
    LOGGER.info("Cleaning Download Directory")
    await to_thread(rmtree, DOWNLOAD_DIR, ignore_errors=True)
    await aiomakedirs(DOWNLOAD_DIR, exist_ok=True)
