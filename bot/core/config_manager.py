from importlib import import_module
from os import getenv


class Config:
    GITHUB_PAT = ""
    AUTHORIZED_CHATS = ""
    BOT_TOKEN = ""
    BASE_URL = ""
    OWNER_ID = 0
    DATABASE_URL = ""
    SUDO_USERS = ""
    TELEGRAM_API = 0
    TELEGRAM_HASH = ""
    TG_PROXY = None
    SET_COMMANDS = True
    TIMEZONE = "Asia/Kolkata"
    UPSTREAM_REPO = ""
    UPSTREAM_BRANCH = "main"
    CMD_SUFFIX = ""
    REPO_URL = ""
    SUPPORT_URL = ""
    UPTIMEROBOT_API_KEY = ""
    UPTIMEROBOT_MONITOR_NAME = "TheZake"

    @classmethod
    def get(cls, key):
        return getattr(cls, key) if hasattr(cls, key) else None

    @classmethod
    def set(cls, key, value):
        if hasattr(cls, key):
            value = cls._convert_env_type(key, value)
            setattr(cls, key, value)
        else:
            raise KeyError(f"{key} is not a valid configuration key.")

    @classmethod
    def get_all(cls):
        return {
            key: getattr(cls, key)
            for key in cls.__dict__.keys()
            if not key.startswith("__") and not callable(getattr(cls, key))
        }

    @classmethod
    def load(cls):
        cls.load_config()
        cls.load_env()
        cls._validate()

    @classmethod
    def _validate(cls):
        for key in ["BOT_TOKEN", "OWNER_ID", "TELEGRAM_API", "TELEGRAM_HASH"]:
            value = getattr(cls, key)
            if isinstance(value, str):
                value = value.strip()
            if not value:
                raise ValueError(f"{key} variable is missing!")

    @classmethod
    def load_config(cls):
        try:
            settings = import_module("config")
        except ModuleNotFoundError:
            return
        for attr in dir(settings):
            if hasattr(cls, attr):
                value = getattr(settings, attr)
                if value is None or value == "":
                    continue
                if isinstance(value, str):
                    value = value.strip()
                setattr(cls, attr, value)

    @classmethod
    def load_env(cls):
        for key in cls.get_all():
            env_value = getenv(key)
            if env_value is not None:
                cls.set(key, env_value)

    @classmethod
    def _convert_env_type(cls, key, value):
        original_value = getattr(cls, key, None)
        if original_value is None:
            return value
        elif isinstance(original_value, bool):
            if isinstance(value, bool):
                return value
            return str(value).lower() in ("true", "1", "yes")
        elif isinstance(original_value, int):
            if isinstance(value, int):
                return value
            try:
                return int(value)
            except (ValueError, TypeError):
                return original_value
        return value

    @classmethod
    def load_dict(cls, config_dict):
        for key, value in config_dict.items():
            if hasattr(cls, key):
                setattr(cls, key, cls._convert_env_type(key, value))
        cls._validate()


DEFAULT_CONFIG = Config.get_all()
