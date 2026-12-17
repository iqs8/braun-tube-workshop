"""Read data from the Google Health API (v4).

This file only talks to Google. It returns the data points as Google sends
them; records.py turns them into something the rules can use.
"""

import json
import logging
import time
from datetime import date

import requests

from redact import add_secret, scrub

log = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
BASE_URL = "https://health.googleapis.com/v4/users/me/dataTypes"
TIMEOUT_SECONDS = 30
MAX_TRIES = 3
SESSION_PAGE_SIZE = 25  # Google's maximum for sleep and exercise
DUMPED_TYPES = ("sleep", "exercise")  # what DUMP_RAW=1 prints

TOKEN_EXPIRED = "Google token expired or revoked: re-run the token script."


class HealthApiError(Exception):
    pass


class TokenExpiredError(HealthApiError):
    pass


def _send(method: str, url: str, **kwargs) -> requests.Response:
    """Send one request. Retries network errors, rate limits and 5xx.

    Every call in this file only reads data, so repeating one is harmless.
    """
    for attempt in range(1, MAX_TRIES + 1):
        last_try = attempt == MAX_TRIES
        try:
            resp = requests.request(method, url, timeout=TIMEOUT_SECONDS, **kwargs)
        except (requests.ConnectionError, requests.Timeout) as e:
            if last_try:
                raise HealthApiError(scrub(f"Couldn't reach Google: {e}")) from None
            log.warning("Couldn't reach Google, retrying: %s", e)
        else:
            if last_try or (resp.status_code != 429 and resp.status_code < 500):
                return resp
            log.warning("Google returned %s, retrying", resp.status_code)
        time.sleep(3 * attempt)
    raise AssertionError("unreachable")


def _json(resp: requests.Response) -> dict:
    try:
        body = resp.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def get_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    """Trade the long-lived refresh token for an access token (lasts about an hour)."""
    resp = _send("POST", TOKEN_URL, data={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    })
    body = _json(resp)
    if body.get("error") == "invalid_grant":
        raise TokenExpiredError(TOKEN_EXPIRED)
    token = body.get("access_token")
    if not resp.ok or not token:
        reason = body.get("error_description") or body.get("error") or "no details given"
        raise HealthApiError(f"Google refused the token request ({resp.status_code}): {reason}")
    add_secret(token)
    return token


class HealthApi:
    def __init__(self, access_token: str, dump_raw: bool = False):
        self._headers = {"Authorization": f"Bearer {access_token}"}
        self._dump_raw = dump_raw

    def sleep(self, start: date, end: date) -> list[dict]:
        """Sleep sessions that ended from `start` up to, not including, `end`."""
        return self._points("sleep", ":reconcile", "sleep.interval.civil_end_time",
                            start, end, SESSION_PAGE_SIZE)

    def exercise(self, start: date, end: date) -> list[dict]:
        return self._points("exercise", ":reconcile", "exercise.interval.civil_start_time",
                            start, end, SESSION_PAGE_SIZE)

    def weight(self, start: date, end: date) -> list[dict]:
        return self._points("weight", "", "weight.sample_time.civil_time", start, end)

    def resting_heart_rate(self, start: date, end: date) -> list[dict]:
        return self._points("daily-resting-heart-rate", ":reconcile",
                            "daily_resting_heart_rate.date", start, end)

    def daily_calories(self, start: date, end: date) -> list[dict]:
        """One total per day, from `start` up to, not including, `end`. At most 14 days."""
        body = {
            "range": {"start": {"date": _date_json(start)}, "end": {"date": _date_json(end)}},
            "windowSizeDays": 1,
        }
        url = f"{BASE_URL}/total-calories/dataPoints:dailyRollUp"
        points = []
        while True:
            page = self._read("total-calories", "POST", url, json=body)
            points += page.get("rollupDataPoints", [])
            if not page.get("nextPageToken"):
                return points
            body = {**body, "pageToken": page["nextPageToken"]}

    def _points(self, data_type: str, method: str, time_field: str,
                start: date, end: date, page_size: int | None = None) -> list[dict]:
        params = {"filter": f'{time_field} >= "{start}" AND {time_field} < "{end}"'}
        if page_size:
            params["pageSize"] = page_size
        url = f"{BASE_URL}/{data_type}/dataPoints{method}"
        points = []
        while True:
            page = self._read(data_type, "GET", url, params=params)
            points += page.get("dataPoints", [])
            if not page.get("nextPageToken"):
                return points
            params = {**params, "pageToken": page["nextPageToken"]}

    def _read(self, data_type: str, method: str, url: str, **kwargs) -> dict:
        resp = _send(method, url, headers=self._headers, **kwargs)
        if not resp.ok:
            error = _json(resp).get("error")
            reason = error.get("message") if isinstance(error, dict) else resp.text
            raise HealthApiError(scrub(
                f"Google returned {resp.status_code} for {data_type}: {str(reason)[:500]}"
            ))
        try:
            page = resp.json()
        except ValueError:
            raise HealthApiError(f"Google's reply for {data_type} wasn't valid JSON.") from None
        if self._dump_raw and data_type in DUMPED_TYPES:
            print(f"--- raw {data_type} response ---", flush=True)
            print(scrub(json.dumps(page, ensure_ascii=False, indent=2)), flush=True)
        return page


def _date_json(d: date) -> dict:
    return {"year": d.year, "month": d.month, "day": d.day}
