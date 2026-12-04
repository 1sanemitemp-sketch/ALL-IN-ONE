"""Channel registration (bot added/removed as admin) and the channel menu."""
import logging

from telegram import ChatMember, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType
from telegram.error import TelegramError
from telegram.ext import CallbackQueryHandler, ChatMemberHandler, ContextTypes

from bot.database import db
from bot.utils.helpers import esc, get_manageable, safe_edit

log = logging.getLogger(__name__)


async def _notify(bot, user_id, text, markup=None) -> None:
    try:
        await bot.send_message(user_id, text, parse_mode="HTML", reply_markup=markup)
    except TelegramError:
        pass  # user never started the bot or blocked it


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    event = update.my_chat_member
    chat, old, new = event.chat, event.old_chat_member, event.new_chat_member

    # Private chat: remember whether the user blocked the bot.
    if chat.type == ChatType.PRIVATE:
        blocked = new.status == ChatMember.BANNED
        await db.update_user(chat.id, blocked=blocked)
        return

    if chat.type != ChatType.CHANNEL:
        return

    if new.status == ChatMember.ADMINISTRATOR:
        by = event.from_user
        if by.is_bot:
            return
        existing = await db.get_channel(chat.id)
        was_admin = old.status == ChatMember.ADMINISTRATOR
        channel = await db.upsert_channel(
            chat.id, chat.title, chat.username, by.id, set_owner=(existing is None or not was_admin)
        )
        can_edit = getattr(new, "can_edit_messages", None)
        if can_edit is False:
            await _notify(
                context.bot,
                channel["owner_id"],
                f"⚠️ I'm admin in <b>{esc(chat.title)}</b>, but I don't have the <b>Edit messages</b> "
                "permission. Please enable all permissions so Caption Swap can work.",
            )
        elif existing is None or not was_admin:
            markup = InlineKeyboardMarkup(
                [[InlineKeyboardButton("⚙️ Manage channel", callback_data=f"ch:{chat.id}")]]
            )
            await _notify(
                context.bot,
                channel["owner_id"],
                f"✅ <b>{esc(chat.title)}</b> is now connected!\nTap below to manage it.",
                markup,
            )
        log.info("Channel connected: %s (%s)", chat.title, chat.id)

    elif new.status in (ChatMember.LEFT, ChatMember.BANNED, ChatMember.MEMBER, ChatMember.RESTRICTED):
        channel = await db.get_channel(chat.id)
        if channel:
            await db.delete_channel(chat.id)
            await _notify(
                context.bot,
                channel["owner_id"],
                f"ℹ️ I was removed from <b>{esc(channel['title'])}</b>, so the channel was disconnected.",
            )
            log.info("Channel removed: %s (%s)", chat.title, chat.id)


async def channel_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    chat_id = int(query.data.split(":")[1])
    channel = await get_manageable(query.from_user.id, chat_id)
    if not channel:
        await query.answer("Channel not found or access denied.", show_alert=True)
        return
    await query.answer()
    context.user_data.pop("await", None)

    username = f"\nUsername: @{esc(channel['username'])}" if channel.get("username") else ""
    text = (
        f"📢 <b>{esc(channel['title'])}</b>{username}\n"
        f"ID: <code>{channel['chat_id']}</code>\n\n"
        "Choose a tool:"
    )
    markup = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✏️ Caption Swap", callback_data=f"cs:{chat_id}")],
            [InlineKeyboardButton("⬅️ Back", callback_data="home")],
        ]
    )
    await safe_edit(query, text, markup)


def register(app) -> None:
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(channel_menu, pattern=r"^ch:-?\d+$"))
