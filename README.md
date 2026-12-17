# braun-tube-workshop

A small homelab service that watches my Fitbit data and tells me on Discord when my sleep or activity slips. It's named after Mr Braun's TV shop in Steins;Gate, and he's the one posting.

Each run reads my data from the [Google Health API](https://developers.google.com/health), checks it against fixed rules, and posts one message if something needs my attention. Once a week it posts a report whatever happened. If a step fails, the error is posted to the same channel.

It's a run-once container: it checks, posts and exits, and it stores nothing. On my homelab it runs as three Kubernetes CronJobs on k3s, deployed by Argo CD; they live in my [homelab repo](https://github.com/iqs8/homelab). All three run the same image with a different `MODE`:

| `MODE` | When | What it posts |
| --- | --- | --- |
| `activity` | Daily, 6:00 | Yesterday's calories too low, a so-so 3-day streak, no data, or no weigh-in |
| `sleep` | Daily, 14:00 | A rough night, a "mid" sleep streak, or no data |
| `weekly` | Mondays, 6:00 | Always: sleep, bedtime, calories, workouts, weight and resting heart rate for the last 7 days |

## Layout

| Path | What it is |
| --- | --- |
| `src/main.py` | Runs the steps in order and reports errors |
| `src/config.py` | Reads and checks the settings |
| `src/health_api.py` | Gets an access token and reads data from Google |
| `src/records.py` | Turns Google's data into one simple record per date |
| `src/rules.py` | The daily alert rules |
| `src/weekly_report.py` | The weekly report |
| `src/formatting.py` | How dates, durations and times are written |
| `src/discord_webhook.py` | Posts messages and errors |
| `src/redact.py` | Keeps secrets out of logs and error messages |
| `scripts/get_refresh_token.py` | Run once by hand to get the Google refresh token |
| `scripts/run_local.sh` | Runs the app locally with settings from `.env` |
| `tests/test_rules.py` | Checks the rules on made-up data |
| `Dockerfile` | How the image is built |
| `.github/workflows/build.yml` | Builds and pushes the image when a version tag is pushed |

## Settings

All settings are environment variables. These are required:

| Variable | Meaning |
| --- | --- |
| `MODE` | `activity`, `sleep` or `weekly` |
| `GOOGLE_CLIENT_ID` | OAuth client ID |
| `GOOGLE_CLIENT_SECRET` | OAuth client secret |
| `GOOGLE_REFRESH_TOKEN` | Printed by `scripts/get_refresh_token.py` |
| `DISCORD_WEBHOOK_URL` | Webhook of the channel to post in. Not needed with `DRY_RUN=1` |

Every threshold (hours of sleep, calories, streak lengths, which workouts count) can be changed too. They're listed with their defaults in [`.env.example`](.env.example).

For testing, `DRY_RUN=1` prints the message instead of posting it, and `DUMP_RAW=1` also prints Google's raw sleep and exercise data.

## Run it locally

Needs Python 3.12 and a Google Cloud OAuth client with the Google Health API enabled ([Google's setup guide](https://developers.google.com/health/setup)).

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # fill in the client ID and secret

# once: get the refresh token and put it in .env
./scripts/run_local.sh scripts/get_refresh_token.py

DRY_RUN=1 MODE=sleep ./scripts/run_local.sh
```

Anything set on the command line wins over `.env`, for example `SLEEP_MID_MIN=420`. To run the tests: `.venv/bin/python -m unittest discover tests`.

## Run it on Kubernetes (how it runs on my homelab)

The image is published to `ghcr.io/iqs8/braun-tube-workshop` (public) whenever a version tag (`v*`) is pushed.

1. Create the namespace and the Secret. Secrets are created by hand and never committed:
   ```sh
   kubectl create namespace braun-tube-workshop
   kubectl -n braun-tube-workshop create secret generic braun-tube-workshop-secrets \
     --from-literal=GOOGLE_CLIENT_ID='...' \
     --from-literal=GOOGLE_CLIENT_SECRET='...' \
     --from-literal=GOOGLE_REFRESH_TOKEN='...' \
     --from-literal=DISCORD_WEBHOOK_URL='https://discord.com/api/webhooks/...'
   ```
2. Add the three CronJobs and the settings ConfigMap. Mine are in `braun-tube-workshop/` in the [homelab repo](https://github.com/iqs8/homelab). To change a threshold, edit the ConfigMap there; no new image is needed.
3. Run one now instead of waiting for the schedule, and read the output:
   ```sh
   kubectl -n braun-tube-workshop create job --from=cronjob/braun-tube-workshop-sleep test-1
   kubectl -n braun-tube-workshop logs -f job/test-1
   kubectl -n braun-tube-workshop delete job test-1
   ```

To release a new version: push the change, tag it (`git tag v0.1.1 && git push origin v0.1.1`), then bump the image tag in all three CronJobs.

If it posts "Google token expired or revoked", run `scripts/get_refresh_token.py` again and replace the token in the Secret:

```sh
kubectl -n braun-tube-workshop patch secret braun-tube-workshop-secrets \
  --type merge -p '{"stringData":{"GOOGLE_REFRESH_TOKEN":"..."}}'
```
