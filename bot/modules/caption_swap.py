"""Caption Swap: auto-replace text in channel captions / posts, keeping all formatting."""
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, MessageEntity, Update
from telegram.constants import ChatType
from telegram.error import BadRequest, RetryAfter, TelegramError
from telegram.ext import CallbackQueryHandler, ContextTypes, MessageHandler, filters

from bot.database import db
from bot.database.models import ALL_KINDS
from bot.utils.helpers import esc, get_manageable, safe_edit
from bot.utils.text_swap import swap_text

log = logging.getLogger(__name__)

MAX_RULES = 50
KIND_LABELS = {
    "video": "🎬 Video",
    "photo": "🖼 Photo",
    "document": "📄 Document",
    "audio": "🎵 Audio",
    "animation": "🎞 GIF",
    "text": "📝 Text posts",
}


# ---------------------------------------------------------------- helpers
def detect_kind(msg):
    if msg.animation:
        return "animation"
    if msg.video:
        return "video"
    if msg.photo:
        return "photo"
    if msg.audio or msg.voice:
        return "audio"
    if msg.document:
        return "document"
    if msg.text:
        return "text"
    return None


def parse_rules(raw: str):
    """Parse lines like 'old:new'. Returns (rules, errors)."""
    rules, errors = {}, []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        if ":" not in line:
            errors.append(line)
            continue
        old, new = line.split(":", 1)
        old, new = old.strip(), new.strip()
        if not old:
            errors.append(line)
            continue
        rules[old] = new
    return [{"old": k, "new": v} for k, v in rules.items()], errors


def _rebuild_entities(old_entities, spans):
    result = []
    for entity, (offset, length) in zip(old_entities, spans):
        if length <= 0:
            continue
        result.append(
            MessageEntity(
                type=entity.type,
                offset=offset,
                length=length,
                url=entity.url,
                user=entity.user,
                language=entity.language,
                custom_emoji_id=entity.custom_emoji_id,
            )
        )
    return result


def _types_label(types):
    if set(types) >= set(ALL_KINDS):
        return "All"
    return ", ".join(KIND_LABELS[k] for k in ALL_KINDS if k in types) or "None"


def menu_view(channel):
    rules = channel.get("swap_rules", [])
    status = "✅ Enabled" if channel.get("swap_enabled") else "⏸ Paused"
    if rules:
        rules_text = "\n".join(
            f"{i}. <code>{esc(r['old'])}</code> → <code>{esc(r['new'])}</code>" for i, r in enumerate(rules, 1)
        )
    else:
        rules_text = "<i>No rules yet. Tap “Set” to add some.</i>"
    text = (
        f"✏️ <b>Caption Swap</b>\n📢 {esc(channel['title'])}\n\n"
        f"<b>Status:</b> {status}\n"
        f"<b>Content:</b> {esc(_types_label(channel.get('types', ALL_KINDS)))}\n\n"
        f"<b>Rules</b> ({len(rules)}):\n{rules_text}"
    )
    cid = channel["chat_id"]
    toggle = "⏸ Pause" if channel.get("swap_enabled") else "▶️ Resume"
    markup = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("⚙️ Set", callback_data=f"cs_set:{cid}"),
                InlineKeyboardButton("➕ Add", callback_data=f"cs_add:{cid}"),
            ],
            [
                InlineKeyboardButton("🎯 Content Types", callback_data=f"cs_types:{cid}"),
                InlineKeyboardButton(toggle, callback_data=f"cs_toggle:{cid}"),
            ],
            [InlineKeyboardButton("🗑 Clear Rules", callback_data=f"cs_clear:{cid}")],
            [InlineKeyboardButton("⬅️ Back", callback_data=f"ch:{cid}")],
        ]
    )
    return text, markup


def types_view(channel):
    types = channel.get("types", ALL_KINDS)
    cid = channel["chat_id"]
    buttons = [
        InlineKeyboardButton(
            ("✅ " if k in types else "❌ ") + KIND_LABELS[k].split(" ", 1)[1],
            callback_data=f"cs_type:{cid}:{k}",
        )
        for k in ALL_KINDS
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton("✅ Select All", callback_data=f"cs_typeall:{cid}")])
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data=f"cs:{cid}")])
    text = (
        "🎯 <b>Content Types</b>\n\n"
        "Choose which posts Caption Swap should edit. Tap a type to turn it on or off.\n\n"
        "• Video, Photo, Document, Audio, GIF → their captions\n"
        "• Text posts → posts that contain only text"
    )
    return text, InlineKeyboardMarkup(rows)


# --------------------------------------------------------------- callbacks
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    parts = query.data.split(":")
    action, chat_id = parts[0], int(parts[1])

    channel = await get_manageable(query.from_user.id, chat_id)
    if not channel:
        await query.answer("Channel not found or access denied.", show_alert=True)
        return
    await query.answer()

    if action == "cs":
        context.user_data.pop("await", None)
        text, markup = menu_view(channel)
        await safe_edit(query, text, markup)

    elif action in ("cs_set", "cs_add"):
        context.user_data["await"] = {"type": "swap_set" if action == "cs_set" else "swap_add", "chat_id": chat_id}
        mode = "replace all current rules" if action == "cs_set" else "add to the current rules"
        text = (
            f"⚙️ <b>{'Set' if action == 'cs_set' else 'Add'} swap rules</b>\n\n"
            f"Send your rules now (they will {mode}).\n"
            "Format: <code>old:new</code> – one rule per line.\n\n"
            "<b>Example</b>\n<code>720p:1080p\nHD:FHD</code>\n\n"
            "Send /cancel or tap Back to abort."
        )
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=f"cs:{chat_id}")]])
        await safe_edit(query, text, markup)

    elif action == "cs_toggle":
        channel["swap_enabled"] = not channel.get("swap_enabled", True)
        await db.update_channel(chat_id, swap_enabled=channel["swap_enabled"])
        text, markup = menu_view(channel)
        await safe_edit(query, text, markup)

    elif action == "cs_clear":
        text = "🗑 <b>Clear all rules?</b>\nThis cannot be undone."
        markup = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Yes, clear", callback_data=f"cs_clearok:{chat_id}"),
                    InlineKeyboardButton("❌ No", callback_data=f"cs:{chat_id}"),
                ]
            ]
        )
        await safe_edit(query, text, markup)

    elif action == "cs_clearok":
        channel["swap_rules"] = []
        await db.update_channel(chat_id, swap_rules=[])
        text, markup = menu_view(channel)
        await safe_edit(query, text, markup)

    elif action == "cs_types":
        text, markup = types_view(channel)
        await safe_edit(query, text, markup)

    elif action == "cs_type":
        kind = parts[2]
        if kind in ALL_KINDS:
            types = list(channel.get("types", ALL_KINDS))
            if kind in types:
                types.remove(kind)
            else:
                types.append(kind)
            channel["types"] = types
            await db.update_channel(chat_id, types=types)
        text, markup = types_view(channel)
        await safe_edit(query, text, markup)

    elif action == "cs_typeall":
        channel["types"] = list(ALL_KINDS)
        await db.update_channel(chat_id, types=channel["types"])
        text, markup = types_view(channel)
        await safe_edit(query, text, markup)


# ------------------------------------------------------- user text input
async def handle_input(update: Update, context: ContextTypes.DEFAULT_TYPE, state: dict) -> None:
    message = update.message
    chat_id = state["chat_id"]
    channel = await get_manageable(message.from_user.id, chat_id)
    if not channel:
        context.user_data.pop("await", None)
        await message.reply_text("Channel not found or access denied.")
        return

    if not message.text:
        await message.reply_text("Please send text in the format old:new (example: 720p:1080p).")
        return

    new_rules, errors = parse_rules(message.text)
    if not new_rules:
        await message.reply_html(
            "⚠️ I couldn't find a valid rule.\nUse the format <code>old:new</code>, one per line.\n"
            "Example: <code>720p:1080p</code>\n\nSend /cancel to abort."
        )
        return

    if state["type"] == "swap_add":
        merged = {r["old"]: r["new"] for r in channel.get("swap_rules", [])}
        merged.update({r["old"]: r["new"] for r in new_rules})
        final = [{"old": k, "new": v} for k, v in merged.items()]
    else:
        final = new_rules

    final = final[:MAX_RULES]
    channel["swap_rules"] = final
    channel["swap_enabled"] = True
    await db.update_channel(chat_id, swap_rules=final, swap_enabled=True)
    context.user_data.pop("await", None)

    note = f"✅ Saved <b>{len(new_rules)}</b> rule(s)."
    if len(final) >= MAX_RULES:
        note += f" (limit: {MAX_RULES} rules)"
    if errors:
        skipped = "\n".join(f"• <code>{esc(e)}</code>" for e in errors[:5])
        note += f"\n\n⚠️ Skipped invalid line(s):\n{skipped}"
    await message.reply_html(note)

    text, markup = menu_view(channel)
    await message.reply_html(text, reply_markup=markup)


# ------------------------------------------------------ channel post hook
async def on_channel_post(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.channel_post
    if not msg or msg.chat.type != ChatType.CHANNEL:
        return

    channel = await db.get_channel(msg.chat_id)
    if not channel or not channel.get("swap_enabled") or not channel.get("swap_rules"):
        return

    owner = await db.get_user(channel["owner_id"])
    if owner and owner.get("banned"):
        return

    kind = detect_kind(msg)
    if kind is None or kind not in channel.get("types", ALL_KINDS):
        return

    rules = channel["swap_rules"]
    if kind == "text":
        old_text, old_entities = msg.text, msg.entities or ()
    else:
        old_text, old_entities = msg.caption, msg.caption_entities or ()
    if not old_text:
        return

    spans = [(e.offset, e.length) for e in old_entities]
    new_text, new_spans = swap_text(old_text, spans, rules)
    if new_text == old_text:
        return
    new_entities = _rebuild_entities(old_entities, new_spans) or None

    async def do_edit():
        if kind == "text":
            if not new_text.strip():
                return
            await context.bot.edit_message_text(
                text=new_text,
                chat_id=msg.chat_id,
                message_id=msg.message_id,
                entities=new_entities,
                link_preview_options=msg.link_preview_options,
                reply_markup=msg.reply_markup,
            )
        else:
            kwargs = dict(
                chat_id=msg.chat_id,
                message_id=msg.message_id,
                caption=new_text,
                caption_entities=new_entities,
                reply_markup=msg.reply_markup,
            )
            if getattr(msg, "show_caption_above_media", None):
                kwargs["show_caption_above_media"] = True
            await context.bot.edit_message_caption(**kwargs)

    try:
        try:
            await do_edit()
        except RetryAfter as exc:
            import asyncio

            await asyncio.sleep(exc.retry_after + 1)
            await do_edit()
        log.info("Caption swapped in %s (message %s)", msg.chat.title, msg.message_id)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            log.warning("Could not edit message %s in %s: %s", msg.message_id, msg.chat_id, exc)
    except TelegramError as exc:
        log.warning("Edit failed in %s: %s", msg.chat_id, exc)


def register(app) -> None:
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^cs(_\w+)?:-?\d+"))
    app.add_handler(MessageHandler(filters.UpdateType.CHANNEL_POST, on_channel_post))
