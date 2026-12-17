"""One run: read Google Health data, check it, post to Discord if needed.

MODE picks what the run does:
  activity  yesterday's calories and weigh-ins; posts only if a rule fires
  sleep     last night's sleep; posts only if a rule fires
  weekly    the report for the last 7 days; always posts

Exit codes: 0 = finished (posted, or nothing to post), 1 = a step failed,
2 = missing or wrong settings. A non-zero exit marks the Kubernetes Job as failed.
"""

import logging
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import config
import records
from discord_webhook import DiscordError, Webhook
from formatting import duration
from health_api import HealthApi, HealthApiError, get_access_token
from redact import ScrubbingFormatter, add_secret
from rules import activity_alerts, alert_message, sleep_alerts
from weekly_report import weekly_report

log = logging.getLogger("main")


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(ScrubbingFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])


def fetch(api: HealthApi, today: date, cfg: config.Config) -> records.Days:
    """Fetch only what the mode needs, as one record per date.

    Google filters by the local time where the data was recorded, which can
    differ from the configured time zone when travelling. So sleep, workouts
    and weight are fetched with a spare day on each side, and records.py keeps
    only the dates that belong.
    """
    day = timedelta(days=1)
    two_weeks_ago = today - config.MAX_LOOKBACK_DAYS * day

    if cfg.mode == "sleep":
        first = today - min(cfg.sleep_mid_window, config.MAX_LOOKBACK_DAYS) * day
        days = records.empty_days(first, today)
        records.add_sleep(days, api.sleep(first - day, today + 2 * day), cfg)
        return days

    days = records.empty_days(two_weeks_ago, today - day)
    records.add_weight(days, api.weight(two_weeks_ago - day, today + day), cfg)

    if cfg.mode == "activity":
        first = today - min(cfg.cal_streak_days + 1, config.MAX_LOOKBACK_DAYS) * day
        records.add_calories(days, api.daily_calories(first, today), cfg)
        return days

    records.add_calories(days, api.daily_calories(two_weeks_ago, today), cfg)
    records.add_sleep(days, api.sleep(two_weeks_ago - day, today + day), cfg)
    records.add_workouts(days, api.exercise(two_weeks_ago - day, today + day), cfg)
    records.add_resting_hr(days, api.resting_heart_rate(two_weeks_ago, today))
    return days


def build_message(days: records.Days, today: date, cfg: config.Config) -> str | None:
    """The message to post, or None if nothing needs attention."""
    if cfg.mode == "weekly":
        return weekly_report(days, today, cfg)
    if cfg.mode == "activity":
        title, lines = "Activity check", activity_alerts(days, today, cfg)
    else:
        title, lines = "Sleep check", sleep_alerts(days, today, cfg)
    return alert_message(title, today, lines) if lines else None


def print_nights(days: records.Days) -> None:
    """With DUMP_RAW=1: what was worked out for each night, to compare with the Fitbit app."""
    print("--- nights as this program sees them ---", flush=True)
    for day in days.values():
        if day.minutes_asleep is not None:
            print(f"{day.date}: asleep {duration(day.minutes_asleep)}, "
                  f"bedtime {day.bedtime:%H:%M}, device's own start {day.session_start:%H:%M}, "
                  f"efficiency {day.efficiency}", flush=True)


def run(cfg: config.Config, hook: Webhook) -> None:
    step = "getting a Google access token"
    try:
        token = get_access_token(
            cfg.google_client_id, cfg.google_client_secret, cfg.google_refresh_token
        )
        today = datetime.now(ZoneInfo(cfg.timezone)).date()

        step = "fetching data from Google Health"
        days = fetch(HealthApi(token, dump_raw=cfg.dump_raw), today, cfg)
        if cfg.dump_raw and cfg.mode != "activity":
            print_nights(days)

        step = "building the message"
        message = build_message(days, today, cfg)

        step = "posting to Discord"
        if message is None:
            log.info("%s check for %s: nothing needs attention, nothing posted.", cfg.mode, today)
            return
        hook.message(message)
        log.info("%s message for %s %s.", cfg.mode, today, "printed" if cfg.dry_run else "posted")

    except DiscordError:
        # Discord itself is the problem, so don't try to post the error there.
        log.exception("Failed while %s", step)
        raise
    except Exception as e:
        log.exception("Failed while %s", step)
        # Our own errors are already written for a person; others need their type to make sense.
        text = str(e) if isinstance(e, HealthApiError) else f"{type(e).__name__}: {e}"
        report(hook, step, text)
        raise


def report(hook: Webhook, step: str, error: str) -> None:
    """Post an error. If that fails too, log it and carry on to the exit."""
    try:
        hook.error(step, error)
    except Exception:
        log.exception("Could not post the error to Discord either")


def main() -> int:
    setup_logging()
    webhook_url, dry_run = config.webhook_settings()
    add_secret(webhook_url)
    hook = Webhook(webhook_url, dry_run=dry_run)

    try:
        cfg = config.load()
    except config.ConfigError as e:
        log.error("Bad settings: %s", e)
        if webhook_url or dry_run:
            report(hook, "starting up", str(e))
        return 2
    add_secret(cfg.google_client_secret)
    add_secret(cfg.google_refresh_token)

    try:
        run(cfg, hook)
    except Exception:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
