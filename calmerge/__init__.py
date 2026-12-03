"""calmerge - merge several calendars into one "busy" calendar.

Plain-English summary:
  * You list your calendars in `calendars.toml` (copy `calendars.example.toml`).
  * Each calendar is read one of three ways:
      - "ics"            a private calendar link (Google / Outlook / iCloud give you one)
      - "calendly_api"   your Calendly account's busy times (exact, needs a Calendly token)
      - "calendly_page"  a public Calendly booking page; busy = the gaps in its free slots
                         inside working hours (a best guess, for client accounts you
                         can't link directly)
  * `python -m calmerge sync` reads them all and writes `out/merged.ics`.
  * The Warmly web app serves that file at a secret link you subscribe to in
    Google Calendar, so every calendar shows up in one place.

Everything here is a plain function with no web server, so a person, a cron job
or an AI agent (e.g. the Alex@mvrxlabs.com agent) can run it the same way.
"""
from .model import Busy  # noqa: F401
