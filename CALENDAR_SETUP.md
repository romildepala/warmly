# Merging all your calendars into one

This is the "see everything in one place" part of Warmly. It reads all your
calendars (personal, MVRX, and client ones like Silvertree or Nordic) and
builds **one combined calendar**. You add that combined calendar to Google
Calendar once, and from then on every busy slot from every account shows up
there.

It never changes, accepts or cancels anything in your calendars. It only reads.

## How it gets each calendar

| Your situation | What to use | How exact |
|---|---|---|
| A Google or Outlook account you control | **Private calendar link** (`ics`) | Exact |
| A client account that won't let you share a link, but you have a Calendly connected to it | **Calendly token** (`calendly_api`) | Exact |
| Only a Calendly booking page | **Calendly page** (`calendly_page`) | A guess: any time in working hours that isn't bookable is treated as busy. These show with a `~` |

### Getting a private calendar link

- **Google**: open Google Calendar on a computer, Settings (gear), click the
  calendar on the left, scroll to **"Secret address in iCal format"**, copy it.
  (Workspace accounts sometimes hide this; the admin can switch it on, or use Calendly instead.)
- **Outlook / Microsoft 365**: Outlook on the web, Settings, Calendar,
  **Shared calendars**, **Publish a calendar**, choose "Can view when I'm busy",
  Publish, copy the **ICS** link. (Many client companies block this; if so, use Calendly.)
- **Calendly token**: Calendly, Integrations, **API & Webhooks**, generate a
  Personal access token. This covers every calendar that Calendly account checks.

Treat these links like passwords: anyone with one can see when you're busy.

## One-time setup

1. Copy `calendars.example.toml` to `calendars.toml` and list your calendars.
2. Copy `.env.example` to `.env`. Put the private links in it (e.g.
   `ICS_PERSONAL=https://...`) and set `CALMERGE_FEED_TOKEN` to a long random
   text (`python -c "import secrets; print(secrets.token_urlsafe(32))"`).
3. Install: `pip install -r requirements.txt`
4. Test: `python -m calmerge check` says OK or ERROR for each calendar.
5. Build: `python -m calmerge sync` writes `out/merged.ics`.
6. See your free time across everything: `python -m calmerge free --days 7`

## The two views

When the app is running online:

- **Your private view**: `BASE_URL/me/<your secret token>`. Every calendar in
  one list, colour-coded, with real meeting names. Only people with the link
  can open it, so keep it to yourself.
- **Your booking links**: one per email, e.g. `BASE_URL/book/mvrx`,
  `BASE_URL/book/magic`, `BASE_URL/book/romil`. Share the one that matches how
  the person knows you. Each link sends the invite to its own email, but checks
  free time across *every* calendar, so nobody can book over a meeting in
  another account. People see only free times, never what you're doing, and a
  link never mentions your other emails. Defaults live under `[booking]`, and
  each `[[booking_page]]` can change hours, lengths and so on for its link.

A booking is instant and becomes a normal Warmly meeting: you both get a
calendar invite and a "Still keen to meet?" email with a private
Yes / Don't mind / No (people who haven't answered get the same nudge a day
and 2 hours before). If either of you says No, it quietly
cancels for both and the time reopens on every booking link. Booked meetings
are also treated as busy, so nobody can double-book you.

## Seeing it in Google Calendar

The app (`uvicorn app:app`) serves the combined calendar at a secret link:
`python -m calmerge link` prints it. In Google Calendar on a computer:
**Other calendars, "+", From URL**, paste the link. Done.

For Google to reach that link, the app has to be running somewhere online
(e.g. Replit or Railway), not just on your laptop.

Google refreshes subscribed calendars on its own schedule, usually every few
hours, so a brand-new client meeting can take a while to appear. `calmerge free`
is always up to date. (A faster "write busy blocks straight into your Google
Calendar" option can be added later; it needs a one-time Google sign-in.)

## No-hosting option

If you don't want anything online: run `python -m calmerge sync` and import
`out/merged.ics` into Google Calendar (Settings, Import). This is a one-off
snapshot, so you'd repeat it to refresh.
