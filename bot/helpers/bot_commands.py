from ..core.config_manager import Config

BOT_COMMANDS = {
    "Authorize": "[SUDO] Authorize a chat or user",
    "UnAuthorize": "[SUDO] Unauthorize a chat or user",
    "AddSudo": "[SUDO] Add sudo user",
    "RmSudo": "[SUDO] Remove sudo user",
    "BlackList": "[SUDO] Blacklist a user",
    "RmBlackList": "[SUDO] Remove a user from blacklist",
    "BotSet": "[SUDO] Bot Management Settings",
    "Broadcast": "[SUDO] Broadcast a message to all bot users",
    "Github": "[SUDO] GitHub repo and file manager",
    "Log": "[SUDO] Get Bot Logs for Internal Working",
    "Restart": "[SUDO] Reboot bot",
}


class BotCommands:
    StartCommand = "start"

    _static_commands = {
        "Restart": ["restart", "r"],
        "Log": "log",
        "Broadcast": ["broadcast", "bc"],
        "Authorize": ["authorize", "a"],
        "UnAuthorize": ["unauthorize", "ua"],
        "AddSudo": ["addsudo", "as"],
        "RmSudo": ["rmsudo", "rs"],
        "BlackList": ["blacklist", "bl"],
        "RmBlackList": ["rmblacklist", "rbl"],
        "BotSet": ["bsetting", "bs"],
        "Github": ["github", "gh"],
    }

    @classmethod
    def get_commands(cls):
        return {
            key: (list(value) if isinstance(value, list) else value)
            for key, value in cls._static_commands.items()
        }

    @classmethod
    def _build_command_vars(cls):
        for key, cmds in cls.get_commands().items():
            setattr(
                cls,
                f"{key}Command",
                (
                    [f"{cmd}{Config.CMD_SUFFIX}" for cmd in cmds]
                    if isinstance(cmds, list)
                    else f"{cmds}{Config.CMD_SUFFIX}"
                ),
            )

    @classmethod
    def refresh_commands(cls):
        cls._build_command_vars()


BotCommands._build_command_vars()
