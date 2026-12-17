"""The weekly report: the 7 days before the run, compared with the 7 before that.

Plain functions over Day records, like rules.py.
"""

from collections import Counter
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from config import Config
from formatting import clock, count, day_label, duration
from records import LONG_WALK, Day, Days

LB_PER_KG = 2.2046226218
NOON = 12 * 60
MIN_WEIGHTS = 3  # fewer than this in a week and the average isn't worth comparing
NO_DATA = "no data"


def weekly_report(days: Days, today: date, cfg: Config) -> str:
    week = [days[today - timedelta(days=i)] for i in range(7, 0, -1)]
    previous = [days[today - timedelta(days=i)] for i in range(14, 7, -1)]
    return "\n".join([
        f"**Last 7 days: {day_label(week[0].date)} – {day_label(week[-1].date)}**",
        f"😴 Sleep: {_sleep(week, previous, cfg)}",
        f"📊 Sleep efficiency: {_efficiency(week, previous)}",
        f"🛏️ Bedtime: {_bedtime(week, previous)}",
        f"🔥 Calories: {_calories(week, previous, cfg)}",
        "🏋️ Workouts:",
        *_workouts(week, cfg),
        f"⚖️ Body weight: {_weight(week, previous, cfg)}",
        f"❤️ Resting HR: {_resting_hr(week, previous)}",
    ])


def _known(values: Iterable) -> list:
    return [v for v in values if v is not None]


def _average(values: list) -> float | None:
    return sum(values) / len(values) if values else None


def _prev(average: float | None, fmt) -> str:
    return f"prev avg {'—' if average is None else fmt(average)}"


def _sleep(week: list[Day], previous: list[Day], cfg: Config) -> str:
    nights = _known(d.minutes_asleep for d in week)
    if not nights:
        return NO_DATA
    prev = _average(_known(d.minutes_asleep for d in previous))
    short = sum(m < cfg.sleep_mid_min for m in nights)
    return (f"avg {duration(_average(nights))} ({_prev(prev, duration)}) · "
            f"{count(short, 'night')} under {duration(cfg.sleep_mid_min)} · {_tracked(nights, 'night')}")


def _tracked(values: list, word: str) -> str:
    """"6/7 nights tracked"."""
    return f"{len(values)}/7 {word}s tracked"


def _efficiency(week: list[Day], previous: list[Day]) -> str:
    return _plain_average([d.efficiency for d in week], [d.efficiency for d in previous])


def _resting_hr(week: list[Day], previous: list[Day]) -> str:
    text = _plain_average([d.resting_hr for d in week], [d.resting_hr for d in previous])
    readings = _known(d.resting_hr for d in week)
    return f"{text} · {_tracked(readings, 'day')}" if readings else text


def _plain_average(week: list, previous: list) -> str:
    average = _average(_known(week))
    if average is None:
        return NO_DATA
    return f"avg {average:.0f} ({_prev(_average(_known(previous)), '{:.0f}'.format)})"


def _minutes_after_noon(bedtime: datetime) -> int:
    """Counting from noon puts 11:50pm just before 12:10am, so averages work."""
    return (bedtime.hour * 60 + bedtime.minute - NOON) % (24 * 60)


def _bedtime(week: list[Day], previous: list[Day]) -> str:
    def fmt(minutes_after_noon: float) -> str:
        return clock(round(minutes_after_noon) + NOON)

    times = [_minutes_after_noon(b) for b in _known(d.bedtime for d in week)]
    if not times:
        return NO_DATA
    prev = _average([_minutes_after_noon(b) for b in _known(d.bedtime for d in previous)])
    return (f"avg {fmt(_average(times))} ({_prev(prev, fmt)}) · "
            f"range {fmt(min(times))}–{fmt(max(times))}")


def _calories(week: list[Day], previous: list[Day], cfg: Config) -> str:
    totals = _known(d.calories for d in week)
    if not totals:
        return NO_DATA
    prev = _average(_known(d.calories for d in previous))
    low = sum(c < cfg.cal_floor for c in totals)
    return (f"avg {_average(totals):,.0f}/day ({_prev(prev, '{:,.0f}'.format)}) · "
            f"{count(low, 'day')} under {cfg.cal_floor:,} · {_tracked(totals, 'day')}")


def _workouts(week: list[Day], cfg: Config) -> list[str]:
    lines = []
    for day in week:
        done = " · ".join(f"{w.label} {duration(w.minutes)}" for w in day.workouts)
        lines.append(f"  {day.date:%a} — {done or '—'}")
    totals = Counter(w.label for day in week for w in day.workouts)
    # dict.fromkeys drops repeated labels but keeps their order.
    labels = dict.fromkeys([*cfg.workout_types.values(), LONG_WALK])
    summary = " · ".join(f"{totals[label]} {label.lower()}" for label in labels if totals[label])
    lines.append(f"  {summary or 'none'}")
    return lines


def _weight(week: list[Day], previous: list[Day], cfg: Config) -> str:
    scale = LB_PER_KG if cfg.weight_unit == "lb" else 1.0
    weights = [kg * scale for kg in _known(d.weight_kg for d in week)]
    prev_weights = [kg * scale for kg in _known(d.weight_kg for d in previous)]
    if not weights:
        return NO_DATA
    average = round(_average(weights), 1)
    prev = round(_average(prev_weights), 1) if prev_weights else None

    text = f"avg {average:.1f} {cfg.weight_unit}"
    prev_text = _prev(prev, "{:.1f}".format)
    if min(len(weights), len(prev_weights)) < MIN_WEIGHTS:
        text += f" (low data) ({prev_text})"
    else:
        text += f" ({prev_text}, {_change(average - prev)})"
    return f"{text} · {len(weights)}/7 days logged"


def _change(difference: float) -> str:
    size = f"{abs(difference):.1f}"
    if size == "0.0":
        return "no change"
    return f"{'+' if difference > 0 else '−'}{size}"
