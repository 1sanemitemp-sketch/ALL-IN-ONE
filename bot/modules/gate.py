"""Runs before every handler: registers users and blocks banned / muted ones."""
import time

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes, TypeHandler

from bot import config
from bot.database import db
from bot.utils.helpers import esc, fmt_until


async def _deny(update: Update, html_text: str, alert_text: str) -> None:
    try:
        if update.callback_query:
            await update.callback_query.answer(alert_text, show_alert=True)
        elif update.effective_message:
            await update.effective_message.reply_html(html_text)
    except TelegramError:
        pass


async def gate(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.my_chat_member or update.chat_member:
        return
    chat, user = update.effective_chat, update.effective_user
    if not chat or not user or user.is_bot or chat.type != "private":
        return

    doc, _ = await db.upsert_user(user.id, user.full_name, user.username)
    if user.id == config.OWNER_ID:
        return

    if doc.get("banned"):
        reason = doc.get("ban_reason") or ""
        text = "🚫 <b>You are banned from using this bot.</b>"
        if reason:
            text += f"\n<b>Reason:</b> {esc(reason)}"
        await _deny(update, text, "You are banned from using this bot.")
        raise ApplicationHandlerStop

    if doc.get("muted_until", 0) > time.time():
        until = fmt_until(doc["muted_until"])
        await _deny(update, f"🔇 <b>You are muted</b> {until}.", f"You are muted {until}.")
        raise ApplicationHandlerStop


def register(app) -> None:
    app.add_handler(TypeHandler(Update, gate), group=-1)
