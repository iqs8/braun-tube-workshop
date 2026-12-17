"""Get the Google refresh token. Run once, by hand, on your own machine:

    ./scripts/run_local.sh scripts/get_refresh_token.py

It prints a Google link. You open it, approve, and paste back the address of
the page you land on. It then prints the refresh token to put in .env.
"""

import os
import secrets
import sys
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REDIRECT_URI = "https://www.google.com"  # must match the OAuth client exactly
SCOPES = [
    "https://www.googleapis.com/auth/googlehealth.sleep.readonly",
    "https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly",
    "https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly",
]


def read_code(pasted: str, state: str) -> str:
    """The code from a pasted address, or from just the code itself."""
    pasted = pasted.strip()
    if "://" not in pasted:
        return unquote(pasted)
    query = parse_qs(urlsplit(pasted).query)
    if "error" in query:
        sys.exit(f"Google says: {query['error'][0]}. Nothing was approved; run this again.")
    if "code" not in query:
        sys.exit("There is no code in that address. Copy the whole address and run this again.")
    if query.get("state") != [state]:
        sys.exit("That address is from an earlier link. Run this again and use the new link.")
    return query["code"][0]


def main() -> None:
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    if not client_id or not client_secret:
        sys.exit("Fill in GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env first.")

    state = secrets.token_urlsafe(16)
    link = AUTH_URL + "?" + urlencode({
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })
    print("1. Open this link in your browser:\n")
    print(link)
    print("\n2. Approve all three permissions. You end up on google.com.")
    print("3. Copy the whole address from the address bar and paste it here.\n")
    code = read_code(input("Address: "), state)

    try:
        resp = requests.post(TOKEN_URL, timeout=30, data={
            "client_id": client_id,
            "client_secret": client_secret,
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "grant_type": "authorization_code",
        })
        body = resp.json()
    except (requests.RequestException, ValueError):
        sys.exit("Couldn't get a usable reply from Google. Check your connection and run this again.")
    if not resp.ok:
        reason = body.get("error_description") or body.get("error")
        sys.exit(f"Google refused the code: {reason}. Codes work once and expire fast; run this again.")

    missing = [s for s in SCOPES if s not in body.get("scope", "").split()]
    if missing:
        names = "\n".join(f"  {s}" for s in missing)
        sys.exit(f"These permissions weren't approved:\n{names}\nRun this again and tick every box.")
    if "refresh_token" not in body:
        sys.exit("Google sent no refresh token. Run this again.")

    print("\nDone. Put this line in .env, and don't share it with anyone:\n")
    print(f"GOOGLE_REFRESH_TOKEN={body['refresh_token']}")


if __name__ == "__main__":
    main()
