# Warmly — 1:1 MVP

Kills the "politeness trap": a meeting only survives if at least one person is
keen and neither objects — and nobody learns who said what.

## What's built (milestone 1, 1:1 only)

- Intake form: your email, your vote, their email, what / when / where.
- Three "where" modes: **video** (Google Meet link), **a place** (Google Maps),
  or **free text** (e.g. "my house").
- The meeting *is* a calendar invite (`.ics`) sent from one organiser account to
  both people — holds the slot, needs no calendar permissions.
- An anonymous vote layer (Yes / Don't mind / No) — separate from the invite's
  own RSVP, so the keen person never sees the other was lukewarm.
- **Live gate**: re-evaluated on every vote. Cancels the instant it can't go
  ahead. Silence and mild interest both count as Yes; any No cancels.
- **Sticky cancel**: once cancelled it stays cancelled — flipping a vote back
  does not reinstate it. Start a new meeting to try again.
- **Scanner-safe voting**: the emailed link only *renders* (GET); the vote is
  written by a button press (POST), so corporate link-scanners can't vote for you.
- **Reminders**: nudges at ~24h and ~2h, only to people who haven't voted.

## Calendar merge (new)

`calmerge/` combines all your calendars (personal, work, client accounts via a
private link or Calendly) into one calendar you subscribe to in Google
Calendar, and finds free time across all of them. Plain-English setup:
[CALENDAR_SETUP.md](CALENDAR_SETUP.md). Commands for an operator agent:
[AGENT_RUNBOOK.md](AGENT_RUNBOOK.md).

```bash
python -m calmerge check    # is every calendar readable?
python -m calmerge sync     # build out/merged.ics
python -m calmerge free     # free time across everything
python test_calmerge.py     # offline test
python test_booking.py      # offline test of /me and /book
```

Two views: `/me/<token>` (private, everything) and `/book/<slug>` (public, one link per
email, free slots only; bookings become Warmly meetings).

```bash
```

## Run

```bash
pip install -r requirements.txt
uvicorn app:app --reload
# open http://localhost:8000
```

Email defaults to a dev console backend — invites and cancellations print to your
terminal (and are captured in `emailer.OUTBOX`). No accounts or credentials needed
to try the whole flow locally.

```bash
python smoke_test.py   # exercises gate, create, cancel, sticky, reminders
```

## Going live

Set the env vars in `.env.example`, then:

- **Email → Gmail**: `EMAIL_BACKEND=gmail` plus `GMAIL_USER` and a Gmail
  **App Password**. Same account you'll use for Meet/Maps. (Caps: ~500/day free,
  ~2,000/day Workspace.) To use Resend/Brevo/SES instead, add one subclass of
  `EmailSender` in `emailer.py` with the same `.send()` signature and instantiate it.
- **Meet links**: in `meet_maps.mint_meet_link()`, replace the dev placeholder with
  a call to the Meet REST API — `POST https://meet.googleapis.com/v2/spaces` (body
  `{}`) returns a space whose `meetingUri` is the link. Authorise the one organiser
  account once via OAuth; set the space `accessType` to open so anyone can join.
- **Maps autocomplete** (optional polish): the "place" field currently takes typed
  text and builds a keyless directions link. Add Google Places Autocomplete on the
  form (needs a Maps API key) to capture a real `place_id` — `store` and
  `meet_maps.maps_url` already accept one.

## Files

| File | Role |
|---|---|
| `app.py` | Routes, HTML pages, invite/cancel composition, the engine |
| `gate.py` | The pure keep/cancel decision |
| `ics.py` | `.ics` REQUEST / CANCEL builder |
| `emailer.py` | Swappable email backends (dev console, Gmail SMTP) |
| `meet_maps.py` | Meet link minting + keyless Maps URLs |
| `store.py` | SQLite storage (two tables) |
| `reminders.py` | 24h / 2h nudge sweep |
| `calmerge/` | Calendar merge: readers, merged .ics, free-time search |

## Known simplifications (fine for MVP)

- Times are treated as UTC; add proper timezone handling before real use.
- `.ics` lines aren't folded at 75 octets — tolerated by major clients, but worth
  adding for strict ones.
- Reminders run when you POST `/tasks/reminders`; in production call that from cron
  every few minutes.
- Reinstatement-after-rebook is intentionally not built (sticky cancel) — rebooking
  is just creating a new meeting.
