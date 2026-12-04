"""/start, /help, /cancel and the home screen."""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

from bot import config
from bot.commands import setup_owner_commands
from bot.database import db
from bot.utils.helpers import esc, safe_edit

HELP_TEXT = (
    "📖 <b>Help & Guide</b>\n\n"
    "<b>1️⃣ Connect your channel</b>\n"
    "Add me to your channel as an <b>admin</b> and enable <b>all permissions</b> "
    "(especially <i>Edit messages</i>). The channel will appear automatically in /start.\n\n"
    "<b>2️⃣ Caption Swap</b>\n"
    "/start → tap your channel → <b>Caption Swap</b> → <b>Set</b>, then send your rules, "
    "one per line, in <code>old:new</code> format:\n"
    "<code>720p:1080p\nHD:FHD</code>\n"
    "Every new post in your channel is edited automatically. All formatting "
    "(bold, italic, links, spoilers, emojis...) stays exactly the same.\n\n"
    "<b>3️⃣ Content types</b>\n"
    "Choose what gets edited: video, photo, document, audio, GIF, text posts or all of them.\n\n"
    "<b>💡 Tips</b>\n"
    "• Rules are case-sensitive: <code>720p</code> and <code>720P</code> are different.\n"
    "• Only the first <code>:</code> splits a rule into old and new text.\n"
    "• Use <b>Add</b> to append rules without removing the existing ones.\n"
    "• You can pause or resume a channel at any time.\n\n"
    "<b>⌨️ Commands</b>\n"
    "/start - Open the main menu\n"
    "/help - Show this guide\n"
    "/cancel - Cancel the current action\n\n"
    "Need more help? Tap <b>Contact Owner</b> below."
)


async def home_view(user):
    channels = await db.channels_of(user.id)
    text = (
        f"👋 Hello <b>{esc(user.first_name)}</b>, welcome to <b>{esc(config.BOT_NAME)}</b>!\n\n"
        "I'm an all-in-one toolkit for your Telegram channels.\n\n"
        "✨ <b>Features</b>\n"
        "• ✏️ <b>Caption Swap</b> – automatically replace words in your channel captions "
        "(for example 720p → 1080p) without touching the formatting.\n"
        "• 🚀 More tools are coming soon!\n\n"
    )
    if channels:
        text += "📢 <b>Your channels</b> – tap one to manage it:"
    else:
        text += (
            "📢 You haven't connected a channel yet.\n"
            "Add me as an <b>admin</b> (with all permissions) to your channel and it will show up here.\n\n"
        )
    text += "\n💬 To contact the owner, tap the button below."

    rows = [[InlineKeyboardButton(f"📢 {ch['title'][:40]}", callback_data=f"ch:{ch['chat_id']}")] for ch in channels[:30]]
    if user.id == config.OWNER_ID:
        rows.append([InlineKeyboardButton("🛠 Owner Panel", callback_data="pn")])
    rows.append([InlineKeyboardButton("💬 Contact Owner", url=config.CONTACT_URL)])
    rows.append([InlineKeyboardButton("ℹ️ Help", callback_data="help")])
    return text, InlineKeyboardMarkup(rows)


def help_markup():
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("💬 Contact Owner", url=config.CONTACT_URL)],
            [InlineKeyboardButton("⬅️ Back", callback_data="home")],
        ]
    )


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    context.user_data.pop("await", None)
    if user.id == config.OWNER_ID:
        await setup_owner_commands(context.bot)
    text, markup = await home_view(user)
    await update.message.reply_html(text, reply_markup=markup)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_html(HELP_TEXT, reply_markup=help_markup())


async def cancel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    had_state = bool(context.user_data.pop("await", None)) or bool(context.user_data.pop("bc", None))
    await update.message.reply_text("❌ Action cancelled." if had_state else "Nothing to cancel.")


async def nav_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    context.user_data.pop("await", None)
    if query.data == "home":
        text, markup = await home_view(query.from_user)
        await safe_edit(query, text, markup)
    else:
        await safe_edit(query, HELP_TEXT, help_markup())


def register(app) -> None:
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", start_cmd, filters=private))
    app.add_handler(CommandHandler("help", help_cmd, filters=private))
    app.add_handler(CommandHandler("cancel", cancel_cmd, filters=private))
    app.add_handler(CallbackQueryHandler(nav_callback, pattern=r"^(home|help)$"))
