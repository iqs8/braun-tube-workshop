"""Keep secrets out of logs and Discord messages.

Errors from the requests library can include the URL that failed, and the
Discord webhook URL is itself a secret. Every log line and error message goes
through scrub() first.
"""

import logging
import re
from urllib.parse import quote, urlsplit

HIDDEN = "[hidden]"
MIN_SECRET_LENGTH = 6  # don't blank out tiny strings such as "..."

# Connection errors show only the path of the URL, so match that on its own too.
_WEBHOOK = re.compile(r"(?:https?://[^\s/'\"]+)?/api/(?:v\d+/)?webhooks/[^\s'\")]+")

_secrets: set[str] = set()


def add_secret(value: str) -> None:
    """Remember a value that must never be shown."""
    if len(value) < MIN_SECRET_LENGTH:
        return
    _secrets.update((value, quote(value, safe="")))
    if "://" in value:
        path = urlsplit(value).path
        if len(path) >= MIN_SECRET_LENGTH:
            _secrets.add(path)


def scrub(text: str) -> str:
    # Longest first, so a secret that contains another is hidden whole.
    for secret in sorted(_secrets, key=len, reverse=True):
        text = text.replace(secret, HIDDEN)
    return _WEBHOOK.sub(HIDDEN, text)


class ScrubbingFormatter(logging.Formatter):
    """Scrubs the finished log line, including any traceback in it."""

    def format(self, record: logging.LogRecord) -> str:
        return scrub(super().format(record))
