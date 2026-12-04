"""Routes private messages to whichever feature is waiting for user input."""
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

from bot.modules import caption_swap, panel


async def on_private_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    state = context.user_data.get("await")
    if not state:
        if update.message and update.message.text:
            await update.message.reply_text("Send /start to open the menu or /help for the guide.")
        return

    kind = state.get("type", "")
    if kind.startswith("swap_"):
        await caption_swap.handle_input(update, context, state)
    elif kind.startswith("panel_"):
        await panel.handle_input(update, context, state)
    else:
        context.user_data.pop("await", None)


def register(app) -> None:
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & ~filters.COMMAND, on_private_message))
