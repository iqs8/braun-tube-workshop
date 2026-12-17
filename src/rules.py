"""The daily alert rules.

Plain functions: they take the Day records and the run's date, and return the
lines to post. An empty list means nothing needs attention.
"""

from datetime import date, timedelta

from config import MAX_LOOKBACK_DAYS, Config
from formatting import count, day_label, duration
from records import Days


def activity_alerts(days: Days, today: date, cfg: Config) -> list[str]:
    """Daily alert 1: yesterday's calories, the calorie streak, and weigh-ins."""
    lines = []
    yesterday = today - timedelta(days=1)

    calories = days[yesterday].calories
    if calories is None:
        lines.append("No activity data for yesterday.")
    elif calories < cfg.cal_floor:
        lines.append(f"Yesterday: {calories:,} calories, under your {cfg.cal_floor:,} floor.")

    streak = [days[today - timedelta(days=i)].calories for i in range(1, cfg.cal_streak_days + 1)]
    if None not in streak:  # every day in the streak must have data
        average = sum(streak) / len(streak)
        if average < cfg.cal_streak_avg:
            # int() rounds down, so the number shown is always under the target.
            lines.append(
                f"So-so activity: averaging {int(average):,} calories over the last "
                f"{count(len(streak), 'day')}, under {cfg.cal_streak_avg:,}."
            )

    if days[yesterday].weight_kg is None:
        lines.append(_weigh_in_reminder(days, today))
    return lines


def _weigh_in_reminder(days: Days, today: date) -> str:
    weighed = [d for d, day in days.items() if d < today and day.weight_kg is not None]
    if not weighed:
        return f"No body weight logged in {MAX_LOOKBACK_DAYS}+ days."
    last = max(weighed)
    return f"No body weight logged since {day_label(last)} ({count((today - last).days, 'day')})."


def sleep_alerts(days: Days, today: date, cfg: Config) -> list[str]:
    """Daily alert 2: last night's sleep and the mid sleep streak."""
    lines = []

    last_night = days[today].minutes_asleep
    if last_night is None:
        lines.append("No sleep data for last night.")
    elif last_night < cfg.sleep_rough_min:
        lines.append(f"Rough night: {duration(last_night)} asleep last night.")

    # Oldest first. A night with no data counts as fine.
    window = [
        days[today - timedelta(days=i)].minutes_asleep
        for i in reversed(range(cfg.sleep_mid_window))
    ]
    short = [m for m in window if m is not None and m < cfg.sleep_mid_min]
    if len(short) >= cfg.sleep_mid_count:
        lines.append(
            f"Sleep has been under {duration(cfg.sleep_mid_min)} on {len(short)} of the last "
            f"{count(cfg.sleep_mid_window, 'night')} ({', '.join(duration(m) for m in short)})."
        )
    return lines


def alert_message(title: str, today: date, lines: list[str]) -> str:
    """One Discord message holding every alert that fired."""
    return "\n".join([f"**{title}, {day_label(today)}**"] + [f"- {line}" for line in lines])
