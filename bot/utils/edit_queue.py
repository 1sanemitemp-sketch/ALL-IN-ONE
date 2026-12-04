"""Reliable bulk editing.

When many posts arrive at once, edits run in parallel (fast) but under a limit.
If Telegram answers with a flood-wait, the whole chat is paused for that time and
every pending edit is retried afterwards, so no post is skipped.
"""
import asyncio
import logging

from telegram.error import BadRequest, NetworkError, RetryAfter, TelegramError

log = logging.getLogger(__name__)

PER_CHAT_LIMIT = 6   # parallel edits per channel
GLOBAL_LIMIT = 24    # parallel edits across all channels
MAX_ATTEMPTS = 12

_global_sem = None
_chat_sems = {}
_pause_until = {}


def _get_global_sem():
    global _global_sem
    if _global_sem is None:
        _global_sem = asyncio.Semaphore(GLOBAL_LIMIT)
    return _global_sem


def _get_chat_sem(chat_id):
    sem = _chat_sems.get(chat_id)
    if sem is None:
        sem = _chat_sems[chat_id] = asyncio.Semaphore(PER_CHAT_LIMIT)
    return sem


def _seconds(value) -> float:
    return value.total_seconds() if hasattr(value, "total_seconds") else float(value)


async def run_edit(chat_id: int, do_edit, label: str = "") -> bool:
    """Run `do_edit()` (an async callable) with flood-wait handling and retries."""
    loop = asyncio.get_running_loop()
    async with _get_chat_sem(chat_id):  # semaphores are FIFO: posts keep their order
        async with _get_global_sem():
            for attempt in range(1, MAX_ATTEMPTS + 1):
                wait = _pause_until.get(chat_id, 0) - loop.time()
                if wait > 0:
                    await asyncio.sleep(wait)
                try:
                    await do_edit()
                    return True
                except RetryAfter as exc:
                    delay = _seconds(exc.retry_after) + 0.5
                    _pause_until[chat_id] = max(_pause_until.get(chat_id, 0), loop.time() + delay)
                    log.warning("Flood wait %.0fs in %s (%s), retrying (%d/%d)", delay, chat_id, label, attempt, MAX_ATTEMPTS)
                except BadRequest as exc:  # BadRequest is a NetworkError subclass: keep this first
                    if "not modified" not in str(exc).lower():
                        log.warning("Cannot edit %s in %s: %s", label, chat_id, exc)
                    return False
                except NetworkError as exc:  # includes timeouts
                    log.warning("Network problem editing %s in %s (%s), retrying (%d/%d)", label, chat_id, exc, attempt, MAX_ATTEMPTS)
                    await asyncio.sleep(min(1.5 * attempt, 10))
                except TelegramError as exc:
                    log.warning("Edit failed for %s in %s: %s", label, chat_id, exc)
                    return False
            log.error("Gave up editing %s in %s after %d attempts", label, chat_id, MAX_ATTEMPTS)
            return False
