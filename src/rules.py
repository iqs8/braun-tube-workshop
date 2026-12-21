"""The two daily messages.

Plain functions: they take the Day records and the run's date, and return the
message to post. Both always post: the numbers are always shown, and the labels
next to them (vegged out, LOW, rough, mid...) say when something needs attention.
"""

from datetime import date, timedelta

from config import MAX_LOOKBACK_DAYS, Config
from formatting import clock, count, day_label, duration
from records import Day, Days


def activity_message(days: Days, today: date, cfg: Config) -> str:
    """Daily message 1: yesterday's calories, the 3-day average, and weigh-ins."""
    yesterday = today - timedelta(days=1)
    lines = [
        f"🔥 Yesterday: {_yesterday_calories(days[yesterday], cfg)}",
        f"📉 {cfg.cal_streak_days}-day avg: {_calorie_average(days, today, cfg)}",
    ]
    if days[yesterday].weight_kg is None:
        lines.append(f"⚖️ {_weigh_in_reminder(days, today)}")
    return _message("Activity check", today, lines)


def _yesterday_calories(day: Day, cfg: Config) -> str:
    if day.calories is None:
        if day.raw_calories is None:
            return "no activity data"
        # Under CAL_NO_DATA: resting burn only, so the watch wasn't worn or didn't sync.
        return f"{day.raw_calories:,} calories (no activity data, watch not worn?)"
    if day.calories < cfg.cal_floor:
        return f"{day.calories:,} calories (vegged out, under {cfg.cal_floor:,})"
    return f"{day.calories:,} calories (good)"


def _calorie_average(days: Days, today: date, cfg: Config) -> str:
    streak = [days[today - timedelta(days=i)].calories for i in range(1, cfg.cal_streak_days + 1)]
    if None in streak:  # every day must have data
        return "not enough data"
    # int() rounds down, so a LOW average never shows as the target itself.
    average = int(sum(streak) / len(streak))
    if average < cfg.cal_streak_avg:
        return f"{average:,} (LOW, under {cfg.cal_streak_avg:,})"
    return f"{average:,}"


def _weigh_in_reminder(days: Days, today: date) -> str:
    weighed = [d for d, day in days.items() if d < today and day.weight_kg is not None]
    if not weighed:
        return f"No body weight logged in {MAX_LOOKBACK_DAYS}+ days"
    last = max(weighed)
    return f"No body weight logged since {day_label(last)} ({count((today - last).days, 'day')})"


def sleep_message(days: Days, today: date, cfg: Config) -> str:
    """Daily message 2: last night's sleep, and the last few nights together."""
    window = [
        days[today - timedelta(days=i)].minutes_asleep
        for i in reversed(range(cfg.sleep_mid_window))  # oldest first
    ]
    lines = [
        f"😴 Last night: {_last_night(days[today], cfg)}",
        f"📉 {_sleep_window(window, cfg)}",
    ]
    return _message("Sleep check", today, lines)


def _last_night(day: Day, cfg: Config) -> str:
    minutes = day.minutes_asleep
    if minutes is None:
        return "no sleep data"
    if minutes < cfg.sleep_rough_min:
        label = f"rough, under {duration(cfg.sleep_rough_min)}"
    elif minutes < cfg.sleep_mid_min:
        label = f"mid, under {duration(cfg.sleep_mid_min)}"
    else:
        label = "good"
    parts = [f"{duration(minutes)} asleep ({label})"]
    if day.efficiency is not None:
        parts.append(f"efficiency {day.efficiency}")
    if day.bedtime is not None:
        parts.append(f"bed {clock(day.bedtime.hour * 60 + day.bedtime.minute)}")
    return " · ".join(parts)


def _sleep_window(window: list[int | None], cfg: Config) -> str:
    """"4-night avg 6h47m · 3 of 4 nights under 7h15m (...) · MID STREAK".

    A night with no data is left out of the average and counts as not short.
    """
    size = len(window)
    nights = [m for m in window if m is not None]
    if not nights:
        return f"{size}-night avg: no data"
    text = f"{size}-night avg {duration(sum(nights) / len(nights))}"
    if len(nights) < size:
        text += f" ({len(nights)} of {size} tracked)"

    short = [m for m in nights if m < cfg.sleep_mid_min]
    text += f" · {len(short)} of {size} nights under {duration(cfg.sleep_mid_min)}"
    if short:
        text += f" ({', '.join(duration(m) for m in short)})"
    if len(short) >= cfg.sleep_mid_count:
        text += " · MID STREAK"
    return text


def _message(title: str, today: date, lines: list[str]) -> str:
    return "\n".join([f"**{title}, {day_label(today)}**", *lines])
