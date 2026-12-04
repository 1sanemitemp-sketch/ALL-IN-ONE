"""Bot command menu. Commands are registered automatically on startup."""
import logging

from telegram import BotCommand, BotCommandScopeChat, BotCommandScopeDefault
from telegram.error import TelegramError

from bot import config

log = logging.getLogger(__name__)

USER_COMMANDS = [
    BotCommand("start", "Open the main menu"),
    BotCommand("help", "How to use this bot"),
    BotCommand("cancel", "Cancel the current action"),
]

OWNER_COMMANDS = USER_COMMANDS + [
    BotCommand("panel", "Open the owner panel"),
    BotCommand("stats", "Show bot statistics"),
    BotCommand("user", "Show user info: /user <id|@username>"),
    BotCommand("ban", "Ban a user: /ban <id|@username> [reason]"),
    BotCommand("unban", "Unban a user: /unban <id|@username>"),
    BotCommand("mute", "Mute a user: /mute <id|@username> <1h|1d|perm>"),
    BotCommand("unmute", "Unmute a user: /unmute <id|@username>"),
    BotCommand("broadcast", "Reply to a message with /broadcast"),
]


async def setup_commands(bot) -> None:
    await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeDefault())
    await setup_owner_commands(bot)


async def setup_owner_commands(bot) -> None:
    """Owner commands need the owner to have started the bot at least once."""
    try:
        await bot.set_my_commands(OWNER_COMMANDS, scope=BotCommandScopeChat(chat_id=config.OWNER_ID))
    except TelegramError as exc:
        log.warning("Owner commands not set yet (owner must send /start once): %s", exc)
