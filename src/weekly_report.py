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
        "-# eff = sleep efficiency (time asleep ÷ time in bed)",
        *_sleep_section(week, previous, cfg),
        *_activity_section(week, previous, cfg),
        f"⚖️ Body weight: {_weight(week, previous, cfg)}",
        f"❤️ Resting HR: {_resting_hr(week, previous)}",
    ])


def _known(values: Iterable) -> list:
    return [v for v in values if v is not None]


def _average(values: list) -> float | None:
    return sum(values) / len(values) if values else None


def _or_dash(value, fmt) -> str:
    return "—" if value is None else fmt(value)


def _code_block(rows: list[str]) -> list[str]:
    """Discord shows a code block in a fixed-width font, so the columns line up."""
    return ["```", *rows, "```"]


def _tracked(values: list, word: str) -> str:
    """"6/7 nights tracked"."""
    return f"{len(values)}/7 {word}s tracked"


# Sleep: one row per night (by wake date), then the week's average.

def _minutes_after_noon(bedtime: datetime) -> int:
    """Counting from noon puts 11:50pm just before 12:10am, so averages work."""
    return (bedtime.hour * 60 + bedtime.minute - NOON) % (24 * 60)


def _bed(minutes_after_noon: float) -> str:
    return clock(round(minutes_after_noon) + NOON)


def _sleep_averages(days: list[Day]) -> tuple[float | None, float | None, float | None]:
    """Average time asleep, efficiency and bedtime (minutes after noon) over the nights with data."""
    return (
        _average(_known(d.minutes_asleep for d in days)),
        _average(_known(d.efficiency for d in days)),
        _average([_minutes_after_noon(b) for b in _known(d.bedtime for d in days)]),
    )


def _sleep_row(label: str, asleep, efficiency, bedtime) -> str:
    """"Mon  6h52m  eff 90  bed 12:41am", padded so the columns line up."""
    return (f"{label}  {_or_dash(asleep, duration):>6}"
            f"  eff {_or_dash(efficiency, '{:.0f}'.format):>3}"
            f"  bed {_or_dash(bedtime, _bed):>7}")


def _sleep_section(week: list[Day], previous: list[Day], cfg: Config) -> list[str]:
    nights = _known(d.minutes_asleep for d in week)
    if not nights:
        return [f"😴 Sleep: {NO_DATA}"]
    rows = []
    for day in week:
        if day.minutes_asleep is None:
            rows.append(f"{day.date:%a}  {NO_DATA}")
        else:
            bedtime = day.bedtime and _minutes_after_noon(day.bedtime)
            rows.append(_sleep_row(f"{day.date:%a}", day.minutes_asleep, day.efficiency, bedtime))
    rows.append(_sleep_row("avg", *_sleep_averages(week)))

    prev_asleep, prev_eff, prev_bed = _sleep_averages(previous)
    short = sum(m < cfg.sleep_mid_min for m in nights)
    summary = (f"prev avg {_or_dash(prev_asleep, duration)} · eff {_or_dash(prev_eff, '{:.0f}'.format)}"
               f" · bed {_or_dash(prev_bed, _bed)} · {count(short, 'night')} under "
               f"{duration(cfg.sleep_mid_min)} · {_tracked(nights, 'night')}")
    return ["😴 Sleep", *_code_block(rows), summary]


# Activity: one row per day with calories and every counted workout, then the week's average.

def _activity_row(day: Day) -> str:
    """"Fri  3,210  Weights 58m · Treadmill 30m"."""
    workouts = [f"{w.label} {duration(w.minutes)}" for w in day.workouts]
    if day.calories is not None:
        calories = f"{day.calories:,}"
    else:
        calories = _or_dash(day.raw_calories, "{:,}".format)
        workouts.insert(0, NO_DATA)  # under CAL_NO_DATA, or missing
    return f"{day.date:%a}  {calories:>5}  {' · '.join(workouts) or '—'}"


def _activity_section(week: list[Day], previous: list[Day], cfg: Config) -> list[str]:
    rows = [_activity_row(day) for day in week]
    totals = _known(d.calories for d in week)
    rows.append(f"avg  {_or_dash(_average(totals), '{:,.0f}'.format):>5}/day")

    prev = _average(_known(d.calories for d in previous))
    low = sum(c < cfg.cal_floor for c in totals)
    summary = (f"prev avg {_or_dash(prev, '{:,.0f}'.format)} · {count(low, 'day')} under "
               f"{cfg.cal_floor:,} · {_tracked(totals, 'day')}")
    return ["🔥 Activity", *_code_block(rows), summary, f"🏋️ Workouts: {_workout_totals(week, cfg)}"]


def _workout_totals(week: list[Day], cfg: Config) -> str:
    """"3 weights · 2 treadmill · 1 long walk", or "none"."""
    totals = Counter(w.label for day in week for w in day.workouts)
    # dict.fromkeys drops repeated labels but keeps their order.
    labels = dict.fromkeys([*cfg.workout_types.values(), LONG_WALK])
    return " · ".join(f"{totals[label]} {label.lower()}" for label in labels if totals[label]) or "none"


# Body weight and resting heart rate: one line each.

def _prev(average: float | None, fmt) -> str:
    return f"prev avg {_or_dash(average, fmt)}"


def _resting_hr(week: list[Day], previous: list[Day]) -> str:
    readings = _known(d.resting_hr for d in week)
    if not readings:
        return NO_DATA
    prev = _average(_known(d.resting_hr for d in previous))
    return f"avg {_average(readings):.0f} ({_prev(prev, '{:.0f}'.format)}) · {_tracked(readings, 'day')}"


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
