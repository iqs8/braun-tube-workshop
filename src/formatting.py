"""How dates, durations and times are written in messages."""

from datetime import date


def day_label(d: date) -> str:
    return f"{d:%a} {d:%b} {d.day}"  # e.g. "Tue Dec 15"


def duration(minutes: float) -> str:
    """418 -> "6h58m", 35 -> "35m"."""
    hours, mins = divmod(round(minutes), 60)
    return f"{hours}h{mins:02d}m" if hours else f"{mins}m"


def clock(minutes_after_midnight: int) -> str:
    """41 -> "12:41am"."""
    hours, mins = divmod(minutes_after_midnight % (24 * 60), 60)
    return f"{hours % 12 or 12}:{mins:02d}{'am' if hours < 12 else 'pm'}"


def count(n: int, word: str) -> str:
    """"1 night", "3 nights"."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"
