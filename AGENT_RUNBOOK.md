# Runbook for an operator agent (e.g. the Alex@mvrxlabs.com agent)

Everything below is plain commands run from the repo folder. Nothing depends
on Romil's personal logins or browser sessions; all access comes from
`calendars.toml` + `.env`, which the operator holds.

## Setup on a fresh machine

```bash
git clone https://github.com/romildepala/warmly && cd warmly
pip install -r requirements.txt
cp .env.example .env                    # then fill in values Romil provides
cp calendars.example.toml calendars.toml  # then list calendars
python -m calmerge check                # exit code 0 = all calendars OK
```

## Routine jobs

| Goal | Command | Notes |
|---|---|---|
| Refresh merged calendar | `python -m calmerge sync --json` | Run every 15-30 min (cron). Exit 2 = at least one calendar failed; the rest still synced |
| Find free time across all calendars | `python -m calmerge free --days 7 --min 30 --json` | JSON list of `{start, end}` in ISO time |
| Health check | `python -m calmerge check --json` | Per-calendar `ok` / `error` with the reason |
| Subscribe link | `python -m calmerge link` | Give this to Romil only; it's private |
| Run the web app | `python main.py` (port from `PORT`, default 8080) | Serves Warmly + `/cal/<token>.ics` |
| Warmly reminder sweep | `curl -X POST $BASE_URL/tasks/reminders` | Every few minutes |
| Private all-calendars page | `BASE_URL/me/<CALMERGE_FEED_TOKEN>` | Romil only |
| Public booking links | `BASE_URL/book/<slug>` (one per `[[booking_page]]`) | Safe to share; never shows event names or other emails |
| Tests | `python test_calmerge.py && python test_booking.py && python smoke_test.py` | Offline, send nothing |

Output files land in `out/`: `merged.ics`, `busy.json`, `last_sync.json`
(the last report, handy for checking status without re-running).

## Fixing common errors

- `HTTP Error 404/401` on an `ics` calendar: the private link was reset or
  revoked. Ask Romil for a new one; update `.env`.
- `calendly_api` 401: token expired. Ask Romil to make a new Calendly token.
- `calendly_page` errors: Calendly changed its public page format. Only
  `free_slots_from_calendly_page()` in `calmerge/sources.py` needs updating.

## Rules (ask Romil first)

- Never add, connect or remove a calendar account without Romil's OK.
- Never send Warmly invites or cancel a real meeting without Romil's OK.
- Never commit `calendars.toml`, `.env`, `out/` or `warmly.db` (they are git-ignored).
