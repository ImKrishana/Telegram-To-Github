# ruff: noqa: F403, F405

from pyrogram.filters import command, regex
from pyrogram.handlers import CallbackQueryHandler, MessageHandler
from pyrogram.types import BotCommand, BotCommandScopeChat

from .. import LOGGER, sudo_users, user_data
from ..core.config_manager import Config
from ..helpers.bot_commands import BOT_COMMANDS, BotCommands
from ..helpers.filters import CustomFilters
from ..modules import *
from .tg_client import TgClient


async def add_handlers():
    TgClient.bot.add_handler(
        MessageHandler(
            github_cmd,
            filters=command(BotCommands.GithubCommand, case_sensitive=True)
            & CustomFilters.sudo
        )
    )
    TgClient.bot.add_handler(
        CallbackQueryHandler(
            github_cb,
            filters=regex("^gh ") & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            authorize,
            filters=command(BotCommands.AuthorizeCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            unauthorize,
            filters=command(BotCommands.UnAuthorizeCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            add_sudo,
            filters=command(BotCommands.AddSudoCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            remove_sudo,
            filters=command(BotCommands.RmSudoCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            add_blacklist,
            filters=command(BotCommands.BlackListCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            remove_blacklist,
            filters=command(BotCommands.RmBlackListCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            black_listed,
            filters=regex(r"^/") & CustomFilters.authorized & CustomFilters.blacklisted,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            restart_bot,
            filters=command(BotCommands.RestartCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        CallbackQueryHandler(
            confirm_restart,
            filters=regex("^botrestart") & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            start,
            filters=command(BotCommands.StartCommand, case_sensitive=True),
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            log,
            filters=command(BotCommands.LogCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            send_bot_settings,
            filters=command(BotCommands.BotSetCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        CallbackQueryHandler(
            edit_bot_settings,
            filters=regex("^botset") & CustomFilters.sudo,
        )
    )
    TgClient.bot.add_handler(
        CallbackQueryHandler(
            log_cb,
            filters=regex("^log"),
        )
    )
    TgClient.bot.add_handler(
        MessageHandler(
            broadcast,
            filters=command(BotCommands.BroadcastCommand, case_sensitive=True)
            & CustomFilters.sudo,
        )
    )

    if Config.SET_COMMANDS:
        await set_menu_commands()


async def set_menu_commands():
    public = [BotCommand(BotCommands.StartCommand, "Start the bot")]
    admin = [
        BotCommand(
            cmds[0] if isinstance(cmds, list) else cmds,
            description,
        )
        for cmd, description in BOT_COMMANDS.items()
        for cmds in [getattr(BotCommands, f"{cmd}Command", None)]
        if cmds is not None
    ]

    await TgClient.bot.set_bot_commands(public)

    admins = {Config.OWNER_ID, *sudo_users}
    admins.update(
        uid for uid, data in user_data.items() if data.get("SUDO")
    )

    for uid in admins:
        try:
            await TgClient.bot.set_bot_commands(
                public + admin,
                scope=BotCommandScopeChat(chat_id=uid),
            )
        except Exception as e:
            LOGGER.warning(f"set_menu_commands: {uid}: {e}")
