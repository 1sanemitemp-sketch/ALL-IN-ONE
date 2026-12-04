"""Entry point: python -m bot.main"""
import logging

from telegram import Update
from telegram.ext import Application, ApplicationBuilder, ContextTypes

from bot import config
from bot.commands import setup_commands
from bot.database import db
from bot.modules import register_all

logging.basicConfig(format="%(asctime)s | %(levelname)s | %(name)s | %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")


async def post_init(app: Application) -> None:
    await db.init()
    me = await app.bot.get_me()
    log.info("Started as @%s (owner: %s, database: %s)", me.username, config.OWNER_ID, db.backend)
    await setup_commands(app.bot)
    try:
        await app.bot.set_my_short_description(f"{config.BOT_NAME} - tools for your Telegram channels.")
    except Exception as exc:  # cosmetic only
        log.debug("Could not set short description: %s", exc)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Unhandled error while processing an update", exc_info=context.error)


def main() -> None:
    app = (
        ApplicationBuilder()
        .token(config.BOT_TOKEN)
        .concurrent_updates(True)
        .connection_pool_size(64)  # many parallel edits when a channel gets bulk posts
        .pool_timeout(30.0)
        .connect_timeout(20.0)
        .read_timeout(30.0)
        .write_timeout(30.0)
        .post_init(post_init)
        .build()
    )
    register_all(app)
    app.add_error_handler(on_error)
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)


if __name__ == "__main__":
    main()
