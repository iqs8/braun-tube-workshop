"""Turn Google's data points into one simple record per date.

Everything after this file (the rules and the weekly report) works on these
Day records and never sees Google's format. All times are converted to the
configured time zone here.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from config import Config

LONG_WALK = "Long walk"
WALK_TYPE = "WALKING"
SLEEP_STAGES = ("LIGHT", "DEEP", "REM")


@dataclass(frozen=True)
class Workout:
    start: datetime
    label: str  # "Weights", "Treadmill" or "Long walk"
    minutes: float


@dataclass
class Day:
    """Everything known about one date. None means no data."""

    date: date
    # Sleep belongs to the date it ended (the morning you woke up).
    minutes_asleep: int | None = None
    efficiency: int | None = None  # 0-100
    bedtime: datetime | None = None
    session_start: datetime | None = None  # the device's own, less reliable, bedtime
    calories: int | None = None  # None when under CAL_NO_DATA (watch not worn)
    raw_calories: int | None = None  # the API's number, even when under CAL_NO_DATA
    weight_kg: float | None = None
    resting_hr: int | None = None
    workouts: list[Workout] = field(default_factory=list)


Days = dict[date, Day]


def empty_days(first: date, last: date) -> Days:
    """A blank record for every date from `first` to `last`, both included."""
    count = (last - first).days + 1
    return {d: Day(d) for d in (first + timedelta(days=i) for i in range(count))}


def _time(text: str, tz: ZoneInfo) -> datetime:
    """Google's UTC timestamp, in the configured time zone."""
    return datetime.fromisoformat(text).astimezone(tz)


def _minutes_between(start: datetime, end: datetime) -> float:
    # Through timestamps, so a clock change during the night doesn't add or lose an hour.
    return (end.timestamp() - start.timestamp()) / 60


def _date(value: dict) -> date:
    return date(value["year"], value["month"], value["day"])


def find_bedtime(stages: list[dict], min_stretch: int, max_wake: int, tz: ZoneInfo) -> datetime | None:
    """Start of the first real stretch of sleep, or None if there isn't one.

    A stretch needs `min_stretch` minutes of sleep. Being awake for more than
    `max_wake` minutes ends it, and the search starts over after that.
    """
    asleep = sorted(
        (_time(s["startTime"], tz), _time(s["endTime"], tz))
        for s in stages
        if s.get("type") in SLEEP_STAGES
    )
    stretch_start = previous_end = None
    slept = 0.0
    for start, end in asleep:
        if previous_end is None or _minutes_between(previous_end, start) > max_wake:
            stretch_start, slept = start, 0.0
        slept += _minutes_between(start, end)
        if slept >= min_stretch:
            return stretch_start
        previous_end = end
    return None


def add_sleep(days: Days, points: list[dict], cfg: Config) -> None:
    tz = ZoneInfo(cfg.timezone)
    for point in points:
        sleep = point.get("sleep", {})
        summary = sleep.get("summary", {})
        if not sleep.get("metadata", {}).get("mainSleep") or "minutesAsleep" not in summary:
            continue  # a nap, or a night Google hasn't finished processing
        day = days.get(_time(sleep["interval"]["endTime"], tz).date())
        minutes = int(summary["minutesAsleep"])
        if day is None or (day.minutes_asleep is not None and day.minutes_asleep >= minutes):
            continue
        day.minutes_asleep = minutes
        in_bed = int(summary.get("minutesInSleepPeriod", 0))
        day.efficiency = round(minutes / in_bed * 100) if in_bed else None
        day.session_start = _time(sleep["interval"]["startTime"], tz)
        day.bedtime = find_bedtime(
            sleep.get("stages", []), cfg.bedtime_min_stretch, cfg.bedtime_max_wake, tz
        ) or day.session_start


def add_calories(days: Days, points: list[dict], cfg: Config) -> None:
    """Days under CAL_NO_DATA keep `calories` None (the watch wasn't worn or didn't sync),
    but still keep the number in `raw_calories` so it can be shown."""
    for point in points:
        kcal = point.get("totalCalories", {}).get("kcalSum")
        day = days.get(_date(point["civilStartTime"]["date"]))
        if day is None or kcal is None:
            continue
        day.raw_calories = round(kcal)
        if day.raw_calories >= cfg.cal_no_data:
            day.calories = day.raw_calories


def add_weight(days: Days, points: list[dict], cfg: Config) -> None:
    """Keeps the earliest weigh-in of each day."""
    tz = ZoneInfo(cfg.timezone)
    samples = [p["weight"] for p in points if p.get("weight", {}).get("weightGrams")]
    for sample in sorted(samples, key=lambda w: _time(w["sampleTime"]["physicalTime"], tz)):
        day = days.get(_time(sample["sampleTime"]["physicalTime"], tz).date())
        if day is not None and day.weight_kg is None:
            day.weight_kg = sample["weightGrams"] / 1000


def add_resting_hr(days: Days, points: list[dict]) -> None:
    for point in points:
        reading = point.get("dailyRestingHeartRate", {})
        if "beatsPerMinute" not in reading:
            continue
        day = days.get(_date(reading["date"]))
        if day is not None:
            day.resting_hr = int(reading["beatsPerMinute"])


def add_workouts(days: Days, points: list[dict], cfg: Config) -> None:
    """Keeps weights, treadmill and long walks; ignores everything else."""
    tz = ZoneInfo(cfg.timezone)
    for point in points:
        exercise = point.get("exercise")
        if not exercise:
            continue
        start = _time(exercise["interval"]["startTime"], tz)
        if exercise.get("activeDuration"):
            minutes = float(exercise["activeDuration"].removesuffix("s")) / 60
        else:
            minutes = _minutes_between(start, _time(exercise["interval"]["endTime"], tz))

        kind = exercise.get("exerciseType", "")
        label = cfg.workout_types.get(kind)
        if label is None and kind == WALK_TYPE and minutes >= cfg.long_walk_min:
            label = LONG_WALK
        day = days.get(start.date())
        if label is not None and day is not None:
            day.workouts.append(Workout(start, label, minutes))
    for day in days.values():
        day.workouts.sort(key=lambda w: w.start)
