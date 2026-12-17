"""Post messages to a Discord channel through a webhook.

The name (Mr Braun) and avatar are set on the webhook in Discord, so nothing
here sends a username or avatar.
"""

import logging
import time

import requests

from redact import scrub

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 15
MAX_TRIES = 3
MAX_WAIT_SECONDS = 60
MAX_MESSAGE_CHARS = 2000  # Discord's limit
ERROR_COLOR = 0xD83C3E


class DiscordError(Exception):
    """Discord didn't accept the message."""


class Webhook:
    def __init__(self, url: str, dry_run: bool = False):
        self.url = url
        self.dry_run = dry_run

    def message(self, text: str) -> None:
        if self.dry_run:
            print(text, flush=True)
            return
        self._post({"content": text[:MAX_MESSAGE_CHARS]})

    def error(self, step: str, error: str) -> None:
        title = f"braun-tube-workshop failed while {step}"
        error = scrub(error)
        if self.dry_run:
            print(f"{title}\n{error}", flush=True)
            return
        self._post({"embeds": [{
            "title": title[:256],
            "description": f"```\n{error[:3900]}\n```",
            "color": ERROR_COLOR,
            "footer": {"text": "Check the Job's logs for the full traceback."},
        }]})

    def _post(self, payload: dict) -> None:
        # Never let text in a message ping @everyone or a role.
        payload["allowed_mentions"] = {"parse": []}

        # Only a rate limit is retried: Discord definitely didn't post that one.
        # After a timeout or a 5xx it might have, and a retry could post twice.
        for _ in range(MAX_TRIES):
            try:
                resp = requests.post(self.url, json=payload, timeout=TIMEOUT_SECONDS)
            except requests.RequestException as e:
                raise DiscordError(scrub(f"Couldn't reach Discord: {e}")) from None
            if resp.status_code == 429:
                wait = _retry_after(resp)
                log.warning("Discord rate limit, waiting %.1fs", wait)
                time.sleep(wait)
                continue
            if not resp.ok:
                raise DiscordError(scrub(f"Discord returned {resp.status_code}: {resp.text[:300]}"))
            return
        raise DiscordError(f"Discord kept rate limiting the webhook; gave up after {MAX_TRIES} tries.")


def _retry_after(resp: requests.Response) -> float:
    """Seconds Discord asks us to wait."""
    try:
        wait = float(resp.json()["retry_after"])
    except (ValueError, KeyError, TypeError):
        wait = 2.0
    return min(wait, MAX_WAIT_SECONDS) + 0.5
