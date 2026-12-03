from asyncio import gather
from importlib import import_module
from os import environ, getenv

from .. import LOGGER, auth_chats, bot_loop, sudo_users, user_data, var_list
from ..helpers.bot_utils import cmd_exec
from ..helpers.db_handler import database
from .config_manager import Config
from .tg_client import TgClient, db_partition_id


async def load_settings():
    if not Config.DATABASE_URL:
        return
    await database.connect()
    if database.db is not None:
        if TgClient.PARTITION:
            PART = str(TgClient.PARTITION)
        else:
            BOT_ID = Config.BOT_TOKEN.split(":", 1)[0]
            PART = db_partition_id(BOT_ID)
            TgClient.PARTITION = PART
        deploy_filter = {"_id": PART}
        try:
            settings = import_module("config")
            config_file = {
                key: value.strip() if isinstance(value, str) else value
                for key, value in vars(settings).items()
                if not key.startswith("__")
            }
        except ModuleNotFoundError:
            config_file = {}
        config_file.update(
            {
                key: value.strip() if isinstance(value, str) else value
                for key, value in environ.items()
                if key in var_list
            }
        )

        old_config = await database.db.settings.deployConfig.find_one(
            deploy_filter, {"_id": 0}
        )

        config_dict, user_exists = await gather(
            database.db.settings.config.find_one(deploy_filter, {"_id": 0}),
            database.db.users[PART].find_one(),
        )

        if old_config is None:
            await database.db.settings.deployConfig.replace_one(
                deploy_filter, config_file, upsert=True
            )
            config_dict = config_dict or {}
            for k, v in config_file.items():
                if v is not None:
                    config_dict.setdefault(k, v)
        elif old_config != config_file:
            LOGGER.info(
                "Updating.. Deploy Config changed, merging new config.py values"
            )
            config_dict = config_dict or {}
            for k, v in config_file.items():
                if k not in old_config or old_config.get(k) != v:
                    if v is not None:
                        config_dict[k] = v
            await database.db.settings.deployConfig.replace_one(
                deploy_filter, config_file, upsert=True
            )
        else:
            LOGGER.info("Updating.. Saved Config imported from MongoDB")
            config_dict = config_dict or {}

        if config_dict:
            Config.load_dict(config_dict)

        if user_exists:
            async for row in database.db.users[PART].find({}):
                uid = row.pop("_id")
                user_data[uid] = row
            LOGGER.info("Users Data has been imported from MongoDB")

async def save_settings():
    if database.db is None:
        return
    if TgClient.PARTITION:
        PART = str(TgClient.PARTITION)
    else:
        PART = db_partition_id(TgClient.ID)
        TgClient.PARTITION = PART
    await database.db.settings.config.update_one(
        {"_id": PART}, {"$set": Config.get_all()}, upsert=True
    )


async def update_variables():
    if Config.AUTHORIZED_CHATS:
        for id_ in Config.AUTHORIZED_CHATS.split():
            chat_id, *thread_ids = id_.split("|")
            chat_id = int(chat_id.strip())
            auth_chats[chat_id] = [int(x.strip()) for x in thread_ids]

    if Config.SUDO_USERS:
        for id_ in Config.SUDO_USERS.split():
            sudo_users.append(int(id_.strip()))


async def load_configurations():
    PORT = getenv("PORT", "") or "8080"
    bot_loop.create_task(
        cmd_exec(
            f"gunicorn -k uvicorn.workers.UvicornWorker -w 1 web.wserver:app --bind 0.0.0.0:{PORT}",
            shell=True,
        )
    )

    from ..helpers.tunnel_monitor import apply_tunnel_url_once

    await apply_tunnel_url_once()
