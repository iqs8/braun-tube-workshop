"""Checks on the rules, bedtime detection and weekly averages, using made-up data.

Run from the repo folder: .venv/bin/python -m unittest discover tests
"""

import sys
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from config import Config
from records import empty_days, find_bedtime
from rules import activity_message, sleep_message
from weekly_report import weekly_report

CFG = Config()
TZ = ZoneInfo("America/Toronto")
TODAY = date(2026, 12, 15)  # a Tuesday


def ago(n):
    return TODAY - timedelta(days=n)


def make_days(field, values):
    """Records for the last 14 days and today. `values` maps "days ago" to a value."""
    days = empty_days(ago(14), TODAY)
    for n, value in values.items():
        setattr(days[ago(n)], field, value)
    return days


def stage(kind, start, end):
    """A sleep stage. Times are minutes after midnight UTC."""
    base = datetime(2026, 12, 15, tzinfo=ZoneInfo("UTC"))
    return {
        "type": kind,
        "startTime": (base + timedelta(minutes=start)).isoformat(),
        "endTime": (base + timedelta(minutes=end)).isoformat(),
    }


class ActivityRules(unittest.TestCase):
    def lines(self, calories, weights={1: 80.0}, raw={}):
        days = make_days("calories", calories)
        for n, kg in weights.items():
            days[ago(n)].weight_kg = kg
        for n, kcal in raw.items():
            days[ago(n)].raw_calories = kcal
        return activity_message(days, TODAY, CFG).splitlines()[1:]  # without the title

    # Values exactly on the limits show the numbers with no warning.
    def test_on_the_limit_is_fine(self):
        self.assertEqual(self.lines({1: 2800, 2: 3250, 3: 3250}), [
            "🔥 Yesterday: 2,800 calories (good)",
            "📉 3-day avg: 3,100",
        ])

    # A low day and a low 3-day average are each labelled.
    def test_low_day_and_streak(self):
        self.assertEqual(self.lines({1: 2612, 2: 3000, 3: 3000}), [
            "🔥 Yesterday: 2,612 calories (vegged out, under 2,800)",
            "📉 3-day avg: 2,870 (LOW, under 3,100)",
        ])

    # A day without data says so (with the raw number when there is one) and blocks the average.
    def test_missing_day(self):
        self.assertEqual(self.lines({2: 2900, 3: 2900}), [
            "🔥 Yesterday: no activity data",
            "📉 3-day avg: not enough data",
        ])
        self.assertEqual(self.lines({2: 2900, 3: 2900}, raw={1: 1754})[0],
                         "🔥 Yesterday: 1,754 calories (no activity data, watch not worn?)")

    # The weigh-in line only shows when yesterday has no weigh-in, counting days from the last one.
    def test_weigh_in_reminder(self):
        fine = {1: 3200, 2: 3200, 3: 3200}
        self.assertEqual(self.lines(fine, {2: 80.0, 5: 81.0})[2],
                         "⚖️ No body weight logged since Sun Dec 13 (2 days)")
        self.assertEqual(self.lines(fine, {})[2], "⚖️ No body weight logged in 14+ days")


class SleepRules(unittest.TestCase):
    def lines(self, sleep):
        return sleep_message(make_days("minutes_asleep", sleep), TODAY, CFG).splitlines()[1:]

    # Nights exactly on the 6h and 7h15m limits aren't rough or short.
    def test_on_the_limit_is_fine(self):
        self.assertEqual(self.lines({0: 435, 1: 360, 2: 435, 3: 435}), [
            "😴 Last night: 7h15m asleep (good)",
            "📉 4-night avg 6h56m · 1 of 4 nights under 7h15m (6h00m)",
        ])

    # A rough night plus three short nights out of four, listed oldest first.
    def test_rough_night_and_streak(self):
        self.assertEqual(self.lines({0: 341, 1: 424, 2: 480, 3: 412}), [
            "😴 Last night: 5h41m asleep (rough, under 6h00m)",
            "📉 4-night avg 6h54m · 3 of 4 nights under 7h15m (6h52m, 7h04m, 5h41m) · MID STREAK",
        ])

    # An untracked night is left out of the average and doesn't count as short.
    def test_untracked_night_counts_as_fine(self):
        self.assertEqual(self.lines({0: 400, 1: 400, 2: 480})[1],
                         "📉 4-night avg 7h07m (3 of 4 tracked) · 2 of 4 nights under 7h15m (6h40m, 6h40m)")

    # A missing last night is reported.
    def test_no_sleep_data(self):
        self.assertEqual(self.lines({1: 480})[0], "😴 Last night: no sleep data")


class Bedtime(unittest.TestCase):
    def bedtime(self, *stages):
        found = find_bedtime(list(stages), CFG.bedtime_min_stretch, CFG.bedtime_max_wake, TZ)
        return found and f"{found:%H:%M}"

    # Light sleep before a long early wake-up is skipped. 05:00 UTC is midnight in Toronto.
    def test_early_pee_break(self):
        self.assertEqual(self.bedtime(
            stage("LIGHT", 300, 320), stage("AWAKE", 320, 335), stage("LIGHT", 335, 400),
        ), "00:35")

    # A wake-up of exactly 10 minutes doesn't break the stretch.
    def test_short_wake_is_allowed(self):
        self.assertEqual(self.bedtime(
            stage("LIGHT", 300, 320), stage("AWAKE", 320, 330), stage("DEEP", 330, 355),
        ), "00:00")

    # With no stretch long enough there is no answer (the caller uses the session start).
    def test_no_long_stretch(self):
        self.assertIsNone(self.bedtime(stage("LIGHT", 300, 340)))


class WeeklyReport(unittest.TestCase):
    # Bedtimes on both sides of midnight average to midnight, not to noon.
    def test_bedtime_average_crosses_midnight(self):
        days = make_days("minutes_asleep", {1: 480, 2: 480})
        days[ago(1)].bedtime = datetime(2026, 12, 13, 23, 30, tzinfo=TZ)
        days[ago(2)].bedtime = datetime(2026, 12, 13, 0, 30, tzinfo=TZ)
        self.assertIn("avg   8h00m  eff   —  bed 12:00am", weekly_report(days, TODAY, CFG))

    # The week is the 7 days before today, and today itself is left out.
    def test_week_boundaries(self):
        days = make_days("calories", {0: 9000, 1: 3000, 7: 2000, 8: 2500, 14: 2700})
        report = weekly_report(days, TODAY, CFG)
        self.assertIn("avg  2,500/day", report)
        self.assertIn("prev avg 2,600 · 1 day under 2,800 · 2/7 days tracked", report)

    # With fewer than 3 weigh-ins in either week, no change figure is shown.
    def test_weight_change_needs_enough_data(self):
        enough = make_days("weight_kg", {1: 80, 2: 80, 3: 80, 8: 81, 9: 81, 10: 81})
        self.assertIn("avg 176.4 lb (prev avg 178.6, −2.2) · 3/7 days logged",
                      weekly_report(enough, TODAY, CFG))
        few = make_days("weight_kg", {1: 80, 2: 80, 3: 80, 8: 81})
        self.assertIn("avg 176.4 lb (low data) (prev avg 178.6) · 3/7 days logged",
                      weekly_report(few, TODAY, CFG))


if __name__ == "__main__":
    unittest.main()
