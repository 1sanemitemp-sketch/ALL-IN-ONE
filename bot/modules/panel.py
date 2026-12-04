"""Owner panel: stats, users, channels, ban/mute controls and broadcast."""
import asyncio
import logging
import time

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import Forbidden, RetryAfter, TelegramError
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, filters

from bot import config
from bot.database import db
from bot.utils.helpers import (
    FOREVER,
    display_name,
    esc,
    fmt_ts,
    fmt_until,
    mute_until,
    parse_duration,
    safe_edit,
    user_link,
    user_status,
)

log = logging.getLogger(__name__)

PAGE = 8
FILTER_TITLES = {"all": "👥 All Users", "banned": "🚫 Banned Users", "muted": "🔇 Muted Users"}
MUTE_OPTIONS = [
    ("15 min", 900),
    ("1 hour", 3600),
    ("6 hours", 21600),
    ("1 day", 86400),
    ("7 days", 604800),
    ("30 days", 2592000),
    ("Permanent", FOREVER),
]


def _is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id == config.OWNER_ID)


# ------------------------------------------------------------------ views
async def panel_view():
    s = await db.stats()
    text = (
        "🛠 <b>Owner Panel</b>\n\n"
        f"👥 Users: <b>{s['users']}</b>  (active 24h: {s['active_24h']}, new 24h: {s['new_24h']})\n"
        f"🚫 Banned: <b>{s['banned']}</b>   🔇 Muted: <b>{s['muted']}</b>\n"
        f"📢 Channels: <b>{s['channels']}</b>  (swap active: {s['swap_active']})\n"
        f"💾 Database: <b>{esc(db.backend)}</b>\n\n"
        "Choose an option:"
    )
    markup = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📊 Stats", callback_data="pn_stats"), InlineKeyboardButton("👥 Users", callback_data="pn_l:all:0")],
            [InlineKeyboardButton("📢 Channels", callback_data="pn_cl:0"), InlineKeyboardButton("🚫 Banned", callback_data="pn_l:banned:0")],
            [InlineKeyboardButton("🔇 Muted", callback_data="pn_l:muted:0"), InlineKeyboardButton("🔍 Find User", callback_data="pn_find")],
            [InlineKeyboardButton("📣 Broadcast", callback_data="pn_bc")],
            [InlineKeyboardButton("✖️ Close", callback_data="pn_close")],
        ]
    )
    return text, markup


async def stats_text():
    s = await db.stats()
    return (
        "📊 <b>Bot Statistics</b>\n\n"
        f"👥 Total users: <b>{s['users']}</b>\n"
        f"🟢 Active (24h): <b>{s['active_24h']}</b>\n"
        f"🆕 New (24h): <b>{s['new_24h']}</b>\n"
        f"🚫 Banned: <b>{s['banned']}</b>\n"
        f"🔇 Muted: <b>{s['muted']}</b>\n"
        f"⛔ Blocked the bot: <b>{s['blocked']}</b>\n"
        f"📢 Channels: <b>{s['channels']}</b>\n"
        f"✏️ Channels with active swap rules: <b>{s['swap_active']}</b>\n"
        f"💾 Database: <b>{esc(db.backend)}</b>"
    )


async def list_view(flt: str, page: int):
    total = await db.count_users(flt)
    pages = max(1, -(-total // PAGE))
    page = min(max(page, 0), pages - 1)
    users = await db.list_users(flt, page * PAGE, PAGE)

    rows = []
    for u in users:
        icon = "🚫" if u["banned"] else ("🔇" if u["muted_until"] > time.time() else "👤")
        label = f"{icon} {display_name(u)[:22]} · {u['user_id']}"
        rows.append([InlineKeyboardButton(label, callback_data=f"pn_u:{u['user_id']}:{flt}:{page}")])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"pn_l:{flt}:{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{pages}", callback_data="pn_noop"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"pn_l:{flt}:{page + 1}"))
    rows.append(nav)
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="pn")])

    text = f"{FILTER_TITLES[flt]} — <b>{total}</b> total"
    if not users:
        text += "\n\n<i>Nothing here yet.</i>"
    return text, InlineKeyboardMarkup(rows)


async def user_view(uid: int, flt: str = "all", page: int = 0):
    user = await db.get_user(uid)
    back = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=f"pn_l:{flt}:{page}")]])
    if not user:
        return "❌ User not found.", back

    channels = await db.channels_of(uid)
    username = f"@{esc(user['username'])}" if user.get("username") else "-"
    lines = [
        "👤 <b>User Details</b>\n",
        f"<b>Name:</b> {user_link(uid, display_name(user))}",
        f"<b>Username:</b> {username}",
        f"<b>ID:</b> <code>{uid}</code>",
        f"<b>Status:</b> {user_status(user)}",
    ]
    if user.get("banned") and user.get("ban_reason"):
        lines.append(f"<b>Ban reason:</b> {esc(user['ban_reason'])}")
    lines += [
        f"<b>Joined:</b> {fmt_ts(user['joined'])}",
        f"<b>Last seen:</b> {fmt_ts(user['last_seen'])}",
        f"<b>Blocked the bot:</b> {'Yes' if user.get('blocked') else 'No'}",
        f"<b>Channels:</b> {len(channels)}",
    ]
    for ch in channels[:10]:
        lines.append(f"   • {esc(ch['title'])} (<code>{ch['chat_id']}</code>)")

    ctx = f"{flt}:{page}"
    rows = []
    if uid != config.OWNER_ID:
        banned = user.get("banned")
        muted = user.get("muted_until", 0) > time.time()
        rows.append(
            [
                InlineKeyboardButton("✅ Unban" if banned else "🚫 Ban", callback_data=f"pn_{'unban' if banned else 'ban'}:{uid}:{ctx}"),
                InlineKeyboardButton("🔊 Unmute" if muted else "🔇 Mute", callback_data=f"pn_{'unmute' if muted else 'mute'}:{uid}:{ctx}"),
            ]
        )
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data=f"pn_l:{flt}:{page}")])
    return "\n".join(lines), InlineKeyboardMarkup(rows)


async def channels_view(page: int):
    total = await db.count_channels()
    pages = max(1, -(-total // PAGE))
    page = min(max(page, 0), pages - 1)
    channels = await db.list_channels(page * PAGE, PAGE)

    rows = [
        [InlineKeyboardButton(f"📢 {ch['title'][:28]} · {ch['owner_id']}", callback_data=f"pn_c:{ch['chat_id']}:{page}")]
        for ch in channels
    ]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"pn_cl:{page - 1}"))
    nav.append(InlineKeyboardButton(f"{page + 1}/{pages}", callback_data="pn_noop"))
    if page < pages - 1:
        nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"pn_cl:{page + 1}"))
    rows.append(nav)
    rows.append([InlineKeyboardButton("⬅️ Back", callback_data="pn")])
    text = f"📢 <b>Channels</b> — <b>{total}</b> total\n<i>Button format: title · owner ID</i>"
    if not channels:
        text += "\n\n<i>No channels connected yet.</i>"
    return text, InlineKeyboardMarkup(rows)


async def channel_detail_view(chat_id: int, page: int):
    channel = await db.get_channel(chat_id)
    back = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data=f"pn_cl:{page}")]])
    if not channel:
        return "❌ Channel not found.", back
    owner = await db.get_user(channel["owner_id"])
    owner_name = display_name(owner) if owner else None
    text = (
        "📢 <b>Channel Details</b>\n\n"
        f"<b>Title:</b> {esc(channel['title'])}\n"
        f"<b>ID:</b> <code>{chat_id}</code>\n"
        f"<b>Owner:</b> {user_link(channel['owner_id'], owner_name)} (<code>{channel['owner_id']}</code>)\n"
        f"<b>Swap rules:</b> {len(channel.get('swap_rules', []))}\n"
        f"<b>Swap status:</b> {'Enabled' if channel.get('swap_enabled') else 'Paused'}\n"
        f"<b>Connected:</b> {fmt_ts(channel['added'])}"
    )
    markup = InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("👤 Owner Info", callback_data=f"pn_u:{channel['owner_id']}:all:0")],
            [InlineKeyboardButton("🚪 Leave & Remove", callback_data=f"pn_cdel:{chat_id}:{page}")],
            [InlineKeyboardButton("⬅️ Back", callback_data=f"pn_cl:{page}")],
        ]
    )
    return text, markup


# ---------------------------------------------------------------- actions
async def _notify(bot, uid: int, text: str) -> None:
    try:
        await bot.send_message(uid, text, parse_mode=ParseMode.HTML)
    except TelegramError:
        pass


async def do_ban(bot, uid: int, reason: str = ""):
    if uid == config.OWNER_ID:
        return None
    if not await db.get_user(uid):
        await db.upsert_user(uid, "Unknown", None)
    await db.update_user(uid, banned=True, ban_reason=reason)
    text = "🚫 <b>You have been banned from using this bot.</b>"
    if reason:
        text += f"\n<b>Reason:</b> {esc(reason)}"
    await _notify(bot, uid, text)
    return await db.get_user(uid)


async def do_unban(bot, uid: int):
    if not await db.get_user(uid):
        return None
    await db.update_user(uid, banned=False, ban_reason="")
    await _notify(bot, uid, "✅ <b>You have been unbanned.</b> You can use the bot again.")
    return await db.get_user(uid)


async def do_mute(bot, uid: int, seconds: int):
    if uid == config.OWNER_ID:
        return None
    if not await db.get_user(uid):
        await db.upsert_user(uid, "Unknown", None)
    until = mute_until(seconds)
    await db.update_user(uid, muted_until=until)
    await _notify(bot, uid, f"🔇 <b>You have been muted</b> {fmt_until(until)}.")
    return await db.get_user(uid)


async def do_unmute(bot, uid: int):
    if not await db.get_user(uid):
        return None
    await db.update_user(uid, muted_until=0)
    await _notify(bot, uid, "🔊 <b>You have been unmuted.</b> You can use the bot again.")
    return await db.get_user(uid)


async def resolve_target(arg: str):
    arg = (arg or "").strip()
    if not arg:
        return None
    if arg.startswith("@"):
        return await db.find_user_by_username(arg)
    if arg.lstrip("-").isdigit():
        return await db.get_user(int(arg))
    return await db.find_user_by_username(arg)


async def _resolve_id(arg: str):
    """Like resolve_target but a plain numeric ID is accepted even for unknown users."""
    arg = (arg or "").strip()
    if arg.isdigit():
        return int(arg)
    user = await resolve_target(arg)
    return user["user_id"] if user else None


# --------------------------------------------------------------- commands
async def panel_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    context.user_data.pop("await", None)
    text, markup = await panel_view()
    await update.message.reply_html(text, reply_markup=markup)


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if _is_owner(update):
        await update.message.reply_html(await stats_text())


async def user_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    if not context.args:
        await update.message.reply_html("Usage: <code>/user &lt;id|@username&gt;</code>")
        return
    user = await resolve_target(context.args[0])
    if not user:
        await update.message.reply_text("❌ User not found.")
        return
    text, markup = await user_view(user["user_id"])
    await update.message.reply_html(text, reply_markup=markup)


async def ban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    if not context.args:
        await update.message.reply_html("Usage: <code>/ban &lt;id|@username&gt; [reason]</code>")
        return
    uid = await _resolve_id(context.args[0])
    if uid is None:
        await update.message.reply_text("❌ User not found.")
        return
    reason = " ".join(context.args[1:])
    user = await do_ban(context.bot, uid, reason)
    if not user:
        await update.message.reply_text("❌ You cannot ban the owner.")
        return
    await update.message.reply_html(f"🚫 Banned {user_link(uid, display_name(user))} (<code>{uid}</code>).")


async def unban_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    if not context.args:
        await update.message.reply_html("Usage: <code>/unban &lt;id|@username&gt;</code>")
        return
    uid = await _resolve_id(context.args[0])
    user = await do_unban(context.bot, uid) if uid is not None else None
    if not user:
        await update.message.reply_text("❌ User not found.")
        return
    await update.message.reply_html(f"✅ Unbanned {user_link(uid, display_name(user))} (<code>{uid}</code>).")


async def mute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    usage = "Usage: <code>/mute &lt;id|@username&gt; &lt;duration&gt;</code>\nDuration examples: <code>30m</code>, <code>1h</code>, <code>2d</code>, <code>1w</code>, <code>perm</code>"
    if len(context.args) < 2:
        await update.message.reply_html(usage)
        return
    seconds = parse_duration(context.args[1])
    if seconds is None:
        await update.message.reply_html("❌ Invalid duration.\n" + usage)
        return
    uid = await _resolve_id(context.args[0])
    user = await do_mute(context.bot, uid, seconds) if uid is not None else None
    if not user:
        await update.message.reply_text("❌ User not found (or you tried to mute the owner).")
        return
    await update.message.reply_html(
        f"🔇 Muted {user_link(uid, display_name(user))} (<code>{uid}</code>) {fmt_until(user['muted_until'])}."
    )


async def unmute_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    if not context.args:
        await update.message.reply_html("Usage: <code>/unmute &lt;id|@username&gt;</code>")
        return
    uid = await _resolve_id(context.args[0])
    user = await do_unmute(context.bot, uid) if uid is not None else None
    if not user:
        await update.message.reply_text("❌ User not found.")
        return
    await update.message.reply_html(f"🔊 Unmuted {user_link(uid, display_name(user))} (<code>{uid}</code>).")


# -------------------------------------------------------------- broadcast
async def _prepare_broadcast(update: Update, context: ContextTypes.DEFAULT_TYPE, source) -> None:
    total = len(await db.broadcast_ids())
    context.user_data["bc"] = {"chat_id": source.chat_id, "message_id": source.message_id}
    markup = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ Send", callback_data="pn_bcok"),
                InlineKeyboardButton("❌ Cancel", callback_data="pn_bcno"),
            ]
        ]
    )
    await context.bot.send_message(
        source.chat_id,
        f"📣 Send this message to <b>{total}</b> user(s)?",
        parse_mode=ParseMode.HTML,
        reply_markup=markup,
        reply_to_message_id=source.message_id,
    )


async def broadcast_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_owner(update):
        return
    source = update.message.reply_to_message
    if not source:
        await update.message.reply_html(
            "Reply to the message you want to broadcast with <code>/broadcast</code>, "
            "or use <b>/panel → Broadcast</b>."
        )
        return
    await _prepare_broadcast(update, context, source)


async def _run_broadcast(bot, owner_chat: int, src_chat: int, src_msg: int, status) -> None:
    ids = await db.broadcast_ids()
    sent = blocked = failed = 0
    total = len(ids)
    for index, uid in enumerate(ids, 1):
        try:
            await bot.copy_message(uid, src_chat, src_msg)
            sent += 1
        except RetryAfter as exc:
            await asyncio.sleep(exc.retry_after + 1)
            try:
                await bot.copy_message(uid, src_chat, src_msg)
                sent += 1
            except TelegramError:
                failed += 1
        except Forbidden:
            blocked += 1
            await db.update_user(uid, blocked=True)
        except TelegramError:
            failed += 1
        await asyncio.sleep(0.05)
        if index % 25 == 0:
            try:
                await status.edit_text(f"📣 Broadcasting... {index}/{total}")
            except TelegramError:
                pass
    try:
        await status.edit_text(
            "✅ <b>Broadcast finished</b>\n\n"
            f"👥 Total: <b>{total}</b>\n📨 Sent: <b>{sent}</b>\n"
            f"⛔ Blocked: <b>{blocked}</b>\n⚠️ Failed: <b>{failed}</b>",
            parse_mode=ParseMode.HTML,
        )
    except TelegramError:
        pass


# -------------------------------------------------------- text input hook
async def handle_input(update: Update, context: ContextTypes.DEFAULT_TYPE, state: dict) -> None:
    message = update.message
    if not _is_owner(update):
        context.user_data.pop("await", None)
        return

    if state["type"] == "panel_find":
        if not message.text:
            await message.reply_text("Please send a user ID or @username.")
            return
        user = await resolve_target(message.text.strip())
        if not user:
            await message.reply_text("❌ User not found. Try another ID or @username, or send /cancel.")
            return
        context.user_data.pop("await", None)
        text, markup = await user_view(user["user_id"])
        await message.reply_html(text, reply_markup=markup)

    elif state["type"] == "panel_bc":
        context.user_data.pop("await", None)
        await _prepare_broadcast(update, context, message)


# -------------------------------------------------------------- callbacks
async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query.from_user.id != config.OWNER_ID:
        await query.answer("Owner only.", show_alert=True)
        return

    parts = query.data.split(":")
    action = parts[0]

    if action == "pn_noop":
        await query.answer()
        return

    if action == "pn_close":
        await query.answer()
        try:
            await query.message.delete()
        except TelegramError:
            pass
        return

    if action == "pn":
        await query.answer()
        context.user_data.pop("await", None)
        text, markup = await panel_view()
        await safe_edit(query, text, markup)

    elif action == "pn_stats":
        await query.answer()
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="pn")]])
        await safe_edit(query, await stats_text(), markup)

    elif action == "pn_l":
        await query.answer()
        text, markup = await list_view(parts[1], int(parts[2]))
        await safe_edit(query, text, markup)

    elif action == "pn_u":
        await query.answer()
        text, markup = await user_view(int(parts[1]), parts[2], int(parts[3]))
        await safe_edit(query, text, markup)

    elif action in ("pn_ban", "pn_unban", "pn_unmute"):
        uid, flt, page = int(parts[1]), parts[2], int(parts[3])
        if action == "pn_ban":
            result = await do_ban(context.bot, uid)
            notice = "🚫 User banned"
        elif action == "pn_unban":
            result = await do_unban(context.bot, uid)
            notice = "✅ User unbanned"
        else:
            result = await do_unmute(context.bot, uid)
            notice = "🔊 User unmuted"
        await query.answer(notice if result else "Action not possible.")
        text, markup = await user_view(uid, flt, page)
        await safe_edit(query, text, markup)

    elif action == "pn_mute":
        await query.answer()
        uid, flt, page = int(parts[1]), parts[2], int(parts[3])
        rows, row = [], []
        for label, secs in MUTE_OPTIONS:
            row.append(InlineKeyboardButton(label, callback_data=f"pn_mt:{uid}:{secs}:{flt}:{page}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        rows.append([InlineKeyboardButton("⬅️ Back", callback_data=f"pn_u:{uid}:{flt}:{page}")])
        await safe_edit(query, "🔇 <b>Mute duration</b>\nHow long should this user be muted?", InlineKeyboardMarkup(rows))

    elif action == "pn_mt":
        uid, secs, flt, page = int(parts[1]), int(parts[2]), parts[3], int(parts[4])
        result = await do_mute(context.bot, uid, secs)
        await query.answer("🔇 User muted" if result else "Action not possible.")
        text, markup = await user_view(uid, flt, page)
        await safe_edit(query, text, markup)

    elif action == "pn_cl":
        await query.answer()
        text, markup = await channels_view(int(parts[1]))
        await safe_edit(query, text, markup)

    elif action == "pn_c":
        await query.answer()
        text, markup = await channel_detail_view(int(parts[1]), int(parts[2]))
        await safe_edit(query, text, markup)

    elif action == "pn_cdel":
        await query.answer()
        chat_id, page = int(parts[1]), int(parts[2])
        markup = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Yes", callback_data=f"pn_cdelok:{chat_id}:{page}"),
                    InlineKeyboardButton("❌ No", callback_data=f"pn_c:{chat_id}:{page}"),
                ]
            ]
        )
        await safe_edit(query, "🚪 <b>Leave this channel and remove it?</b>", markup)

    elif action == "pn_cdelok":
        chat_id, page = int(parts[1]), int(parts[2])
        try:
            await context.bot.leave_chat(chat_id)
        except TelegramError as exc:
            log.warning("leave_chat failed for %s: %s", chat_id, exc)
        await db.delete_channel(chat_id)
        await query.answer("Channel removed.")
        text, markup = await channels_view(page)
        await safe_edit(query, text, markup)

    elif action == "pn_find":
        await query.answer()
        context.user_data["await"] = {"type": "panel_find"}
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="pn")]])
        await safe_edit(query, "🔍 <b>Find user</b>\n\nSend a user ID or @username.\nSend /cancel to abort.", markup)

    elif action == "pn_bc":
        await query.answer()
        context.user_data["await"] = {"type": "panel_bc"}
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back", callback_data="pn")]])
        await safe_edit(
            query,
            "📣 <b>Broadcast</b>\n\nSend the message you want to broadcast (text, photo, video, file... anything).\n"
            "Send /cancel to abort.",
            markup,
        )

    elif action == "pn_bcok":
        data = context.user_data.pop("bc", None)
        if not data:
            await query.answer("Nothing to send.", show_alert=True)
            return
        await query.answer("Broadcast started.")
        await safe_edit(query, "📣 Broadcasting... 0%")
        context.application.create_task(
            _run_broadcast(context.bot, query.message.chat_id, data["chat_id"], data["message_id"], query.message)
        )

    elif action == "pn_bcno":
        context.user_data.pop("bc", None)
        await query.answer("Cancelled.")
        await safe_edit(query, "❌ Broadcast cancelled.")

    else:
        await query.answer()


def register(app) -> None:
    private = filters.ChatType.PRIVATE
    for name, callback in (
        ("panel", panel_cmd),
        ("stats", stats_cmd),
        ("user", user_cmd),
        ("ban", ban_cmd),
        ("unban", unban_cmd),
        ("mute", mute_cmd),
        ("unmute", unmute_cmd),
        ("broadcast", broadcast_cmd),
    ):
        app.add_handler(CommandHandler(name, callback, filters=private))
    app.add_handler(CallbackQueryHandler(on_callback, pattern=r"^pn"))
