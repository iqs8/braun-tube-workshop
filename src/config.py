"""Settings, read from environment variables.

In the cluster, secrets come from a Kubernetes Secret and the other settings
from a ConfigMap. When running locally, they all come from a .env file.
Nothing secret lives in the code or the image.
"""

import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

MODES = ("activity", "sleep", "weekly")
MAX_LOOKBACK_DAYS = 14  # Google's limit for one daily-calories request

DEFAULT_WORKOUT_TYPES = (
    "WEIGHTS=Weights,WEIGHTLIFTING=Weights,WEIGHT_MACHINES=Weights,"
    "STRENGTH_TRAINING=Weights,TREADMILL=Treadmill,TREADMILL_WALK=Treadmill"
)


class ConfigError(Exception):
    pass


def parse_workout_types(text: str) -> dict[str, str]:
    """Turn "WEIGHTS=Weights,TREADMILL=Treadmill" into a dict."""
    types = {}
    for item in text.split(","):
        if not item.strip():
            continue
        name, _, label = item.partition("=")
        if not name.strip() or not label.strip():
            raise ConfigError(f"WORKOUT_TYPES has an entry that isn't TYPE=Label: {item.strip()!r}")
        types[name.strip().upper()] = label.strip()
    return types


@dataclass(frozen=True)
class Config:
    mode: str = ""
    # repr=False keeps the secrets out of any printed Config.
    google_client_id: str = field(default="", repr=False)
    google_client_secret: str = field(default="", repr=False)
    google_refresh_token: str = field(default="", repr=False)
    discord_webhook_url: str = field(default="", repr=False)

    timezone: str = "America/Toronto"
    weight_unit: str = "lb"

    sleep_rough_min: int = 360
    sleep_mid_min: int = 435
    sleep_mid_count: int = 3
    sleep_mid_window: int = 4
    bedtime_min_stretch: int = 45
    bedtime_max_wake: int = 10

    cal_no_data: int = 1850
    cal_floor: int = 2800
    cal_streak_avg: int = 3100
    cal_streak_days: int = 3

    long_walk_min: int = 40
    workout_types: dict[str, str] = field(
        default_factory=lambda: parse_workout_types(DEFAULT_WORKOUT_TYPES)
    )

    dry_run: bool = False
    dump_raw: bool = False


def _get(name: str, default: str = "") -> str:
    """A setting's value. Empty counts as not set."""
    return os.environ.get(name, "").strip() or default


def _int(name: str, default: int) -> int:
    text = _get(name, str(default))
    try:
        value = int(text)
    except ValueError:
        raise ConfigError(f"{name} must be a whole number, got {text!r}")
    if value < 0:
        raise ConfigError(f"{name} can't be negative, got {value}")
    return value


def _flag(name: str) -> bool:
    return _get(name).lower() in ("1", "true", "yes")


def webhook_settings() -> tuple[str, bool]:
    """(webhook URL, dry run). Read on their own so a bad setting can still be reported."""
    return _get("DISCORD_WEBHOOK_URL"), _flag("DRY_RUN")


def load() -> Config:
    """Read and check every setting. Raises ConfigError if something is wrong."""
    webhook_url, dry_run = webhook_settings()
    cfg = Config(
        mode=_get("MODE").lower(),
        google_client_id=_get("GOOGLE_CLIENT_ID"),
        google_client_secret=_get("GOOGLE_CLIENT_SECRET"),
        google_refresh_token=_get("GOOGLE_REFRESH_TOKEN"),
        discord_webhook_url=webhook_url,
        timezone=_get("TIMEZONE", Config.timezone),
        weight_unit=_get("WEIGHT_UNIT", Config.weight_unit).lower(),
        sleep_rough_min=_int("SLEEP_ROUGH_MIN", Config.sleep_rough_min),
        sleep_mid_min=_int("SLEEP_MID_MIN", Config.sleep_mid_min),
        sleep_mid_count=_int("SLEEP_MID_COUNT", Config.sleep_mid_count),
        sleep_mid_window=_int("SLEEP_MID_WINDOW", Config.sleep_mid_window),
        bedtime_min_stretch=_int("BEDTIME_MIN_STRETCH", Config.bedtime_min_stretch),
        bedtime_max_wake=_int("BEDTIME_MAX_WAKE", Config.bedtime_max_wake),
        cal_no_data=_int("CAL_NO_DATA", Config.cal_no_data),
        cal_floor=_int("CAL_FLOOR", Config.cal_floor),
        cal_streak_avg=_int("CAL_STREAK_AVG", Config.cal_streak_avg),
        cal_streak_days=_int("CAL_STREAK_DAYS", Config.cal_streak_days),
        long_walk_min=_int("LONG_WALK_MIN", Config.long_walk_min),
        workout_types=parse_workout_types(_get("WORKOUT_TYPES", DEFAULT_WORKOUT_TYPES)),
        dry_run=dry_run,
        dump_raw=_flag("DUMP_RAW"),
    )
    _check(cfg)
    return cfg


def _check(cfg: Config) -> None:
    missing = [
        name
        for name, value in (
            ("MODE", cfg.mode),
            ("GOOGLE_CLIENT_ID", cfg.google_client_id),
            ("GOOGLE_CLIENT_SECRET", cfg.google_client_secret),
            ("GOOGLE_REFRESH_TOKEN", cfg.google_refresh_token),
            ("DISCORD_WEBHOOK_URL", cfg.discord_webhook_url or cfg.dry_run),
        )
        if not value
    ]
    if missing:
        raise ConfigError(f"Missing settings: {', '.join(missing)}")
    if cfg.mode not in MODES:
        raise ConfigError(f"MODE must be one of {', '.join(MODES)}, got {cfg.mode!r}")
    if cfg.weight_unit not in ("lb", "kg"):
        raise ConfigError(f"WEIGHT_UNIT must be lb or kg, got {cfg.weight_unit!r}")
    try:
        ZoneInfo(cfg.timezone)
    except (KeyError, ValueError, OSError):
        raise ConfigError(f"TIMEZONE is not a known time zone: {cfg.timezone!r}")
    for name, days in (
        ("SLEEP_MID_WINDOW", cfg.sleep_mid_window),
        ("CAL_STREAK_DAYS", cfg.cal_streak_days),
    ):
        if not 1 <= days <= MAX_LOOKBACK_DAYS:
            raise ConfigError(f"{name} must be between 1 and {MAX_LOOKBACK_DAYS}, got {days}")
    if not 1 <= cfg.sleep_mid_count <= cfg.sleep_mid_window:
        raise ConfigError("SLEEP_MID_COUNT must be between 1 and SLEEP_MID_WINDOW")
