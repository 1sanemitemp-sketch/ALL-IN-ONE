"""Pure text swapping engine that keeps message entities (formatting) intact.

Telegram entity offsets/lengths are measured in UTF-16 code units, so every
position here is calculated in UTF-16 units as well.
"""
import re
from typing import Dict, List, Sequence, Tuple

Span = Tuple[int, int]  # (offset, length)


def _u16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _map_pos(pos: int, reps: Sequence[Tuple[int, int, int]], is_end: bool) -> int:
    """Map a position of the old text to the new text."""
    shift = 0
    for start, end, new_len in reps:
        if pos >= end:
            shift += new_len - (end - start)
        elif pos > start:  # position is inside a replaced piece
            return start + shift + (new_len if is_end else 0)
        else:
            break
    return pos + shift


def swap_text(text: str, spans: Sequence[Span], rules: Sequence[Dict[str, str]]) -> Tuple[str, List[Span]]:
    """Apply swap rules in ONE pass (no chaining) and re-map entity spans.

    rules: [{"old": "720p", "new": "1080p"}, ...]
    spans: [(offset, length), ...] in UTF-16 units
    """
    pairs = {r["old"]: r["new"] for r in rules if r.get("old")}
    if not pairs or not text:
        return text, list(spans)

    pattern = re.compile("|".join(re.escape(k) for k in sorted(pairs, key=len, reverse=True)))

    reps: List[Tuple[int, int, int]] = []
    pieces: List[str] = []
    last = 0
    for match in pattern.finditer(text):
        new = pairs[match.group(0)]
        start = _u16(text[: match.start()])
        end = start + _u16(match.group(0))
        reps.append((start, end, _u16(new)))
        pieces.append(text[last : match.start()])
        pieces.append(new)
        last = match.end()

    if not reps:
        return text, list(spans)

    pieces.append(text[last:])
    new_text = "".join(pieces)

    new_spans: List[Span] = []
    for offset, length in spans:
        new_start = _map_pos(offset, reps, False)
        new_end = _map_pos(offset + length, reps, True)
        new_spans.append((new_start, new_end - new_start))
    return new_text, new_spans
