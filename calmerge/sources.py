"""Readers. Each reader takes one calendar's settings and returns Busy blocks
between `start` and `end` (UTC).

  ics            - any private iCal link (Google "secret address", Outlook
                   "publish calendar" ICS link, iCloud public link) or a local .ics file
  calendly_api   - official Calendly API, exact busy times of a Calendly account
                   (covers every calendar that Calendly account is connected to)
  calendly_page  - a public Calendly booking link; busy is GUESSED from the gaps
                   between bookable slots inside your working hours
"""
import json
import os
import urllib.parse
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .model import Busy, to_utc

UA = "calmerge/1.0 (+https://github.com/romildepala/warmly)"
TIMEOUT = 30


def _get(url: str, headers: dict | None = None) -> bytes:
    if url.startswith("webcal://"):
        url = "https://" + url[len("webcal://"):]
    req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read()


def _secret(cfg: dict, key: str) -> str | None:
    """Values can be written directly, or as "env:NAME" to read from an
    environment variable / .env so secret links aren't stored in the file."""
    v = cfg.get(key)
    if isinstance(v, str) and v.startswith("env:"):
        return os.getenv(v[4:])
    return v


# ---------------------------------------------------------------- ics
def read_ics(cfg: dict, start: datetime, end: datetime) -> list[Busy]:
    import icalendar
    import recurring_ical_events

    where = _secret(cfg, "url") or cfg.get("file")
    if not where:
        raise ValueError(f"[{cfg['name']}] needs a url or file")
    raw = open(where, "rb").read() if cfg.get("file") and not cfg.get("url") else _get(where)
    cal = icalendar.Calendar.from_ical(raw)
    share_titles = cfg.get("show_titles", False)
    out = []
    for ev in recurring_ical_events.of(cal).between(start, end):
        if str(ev.get("TRANSP", "OPAQUE")).upper() == "TRANSPARENT":
            continue  # marked "free" in the calendar
        if str(ev.get("STATUS", "")).upper() == "CANCELLED":
            continue
        s, e = ev.decoded("DTSTART"), ev.decoded("DTEND") if ev.get("DTEND") else None
        if not isinstance(s, datetime):  # all-day event
            if not cfg.get("include_all_day", False):
                continue
            tz = ZoneInfo(cfg.get("timezone", "Europe/London"))
            s = datetime.combine(s, time.min, tz)
            e = datetime.combine(e or (s.date() + timedelta(days=1)), time.min, tz)
        if e is None:
            e = s + ev.decoded("DURATION") if ev.get("DURATION") else s + timedelta(minutes=30)
        title = str(ev.get("SUMMARY", "")) if share_titles else ""
        out.append(Busy(to_utc(s), to_utc(e), cfg["name"], title))
    return out


# ---------------------------------------------------------------- calendly (official API)
CALENDLY_API = "https://api.calendly.com"


def read_calendly_api(cfg: dict, start: datetime, end: datetime) -> list[Busy]:
    token = _secret(cfg, "token")
    if not token:
        raise ValueError(f"[{cfg['name']}] needs a Calendly personal access token")
    h = {"Authorization": f"Bearer {token}"}
    me = json.loads(_get(f"{CALENDLY_API}/users/me", h))["resource"]["uri"]
    out, cur = [], start
    while cur < end:  # the API allows at most 7 days per request
        chunk_end = min(cur + timedelta(days=7), end)
        q = urllib.parse.urlencode({
            "user": me,
            "start_time": cur.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end_time": chunk_end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        })
        data = json.loads(_get(f"{CALENDLY_API}/user_busy_times?{q}", h))
        for b in data.get("collection", []):
            out.append(Busy(
                to_utc(datetime.fromisoformat(b["start_time"].replace("Z", "+00:00"))),
                to_utc(datetime.fromisoformat(b["end_time"].replace("Z", "+00:00"))),
                cfg["name"],
            ))
        cur = chunk_end
    return out


# ---------------------------------------------------------------- calendly (public page, inferred)
def _parse_calendly_link(link: str) -> tuple[str, str]:
    path = urllib.parse.urlparse(link).path.strip("/").split("/")
    if len(path) < 2:
        raise ValueError(f"Calendly link should look like calendly.com/<name>/<event>: {link}")
    return path[0], path[1]


def free_slots_from_calendly_page(link: str, start: datetime, end: datetime):
    """Return (slot_minutes, [slot start datetimes]) from a public booking page.

    Uses the same public JSON the Calendly booking page loads in a browser.
    It is not an official API, so if Calendly changes it this reader is the
    only thing that needs fixing.
    """
    profile, event = _parse_calendly_link(link)
    base = "https://calendly.com/api/booking"
    q = urllib.parse.urlencode({"event_type_slug": event, "profile_slug": profile})
    et = json.loads(_get(f"{base}/event_types/lookup?{q}"))
    minutes = int(et.get("duration") or 30)
    q = urllib.parse.urlencode({
        "timezone": "UTC", "diagnostics": "false",
        "range_start": start.date().isoformat(), "range_end": end.date().isoformat(),
    })
    data = json.loads(_get(f"{base}/event_types/{et['uuid']}/calendar/range?{q}"))
    slots = []
    for day in data.get("days", []):
        for spot in day.get("spots", []):
            if spot.get("status", "available") == "available":
                slots.append(to_utc(datetime.fromisoformat(spot["start_time"].replace("Z", "+00:00"))))
    return minutes, slots


def busy_from_free_slots(name, minutes, slots, start, end, work_start, work_end, tzname, workdays):
    """Everything inside working hours that is NOT a bookable slot = busy."""
    tz = ZoneInfo(tzname)
    free = sorted((s, s + timedelta(minutes=minutes)) for s in slots)
    out = []
    d: date = start.astimezone(tz).date()
    while datetime.combine(d, time.min, tz) < end:
        if d.isoweekday() in workdays:
            ws = to_utc(datetime.combine(d, work_start, tz))
            we = to_utc(datetime.combine(d, work_end, tz))
            ws, we = max(ws, start), min(we, end)
            cursor = ws
            for fs, fe in free:
                if fe <= cursor or fs >= we:
                    continue
                if fs > cursor:
                    out.append(Busy(cursor, fs, name, "", inferred=True))
                cursor = max(cursor, fe)
            if cursor < we:
                out.append(Busy(cursor, we, name, "", inferred=True))
        d += timedelta(days=1)
    return out


def read_calendly_page(cfg: dict, start: datetime, end: datetime) -> list[Busy]:
    link = _secret(cfg, "url")
    hours = cfg.get("working_hours", "09:00-18:00").split("-")
    minutes, slots = free_slots_from_calendly_page(link, start, end)
    return busy_from_free_slots(
        cfg["name"], minutes, slots, start, end,
        time.fromisoformat(hours[0]), time.fromisoformat(hours[1]),
        cfg.get("timezone", "Europe/London"), set(cfg.get("workdays", [1, 2, 3, 4, 5])),
    )


READERS = {
    "ics": read_ics,
    "calendly_api": read_calendly_api,
    "calendly_page": read_calendly_page,
}


def read(cfg: dict, start: datetime, end: datetime) -> list[Busy]:
    kind = cfg.get("type")
    if kind not in READERS:
        raise ValueError(f"[{cfg.get('name')}] unknown type {kind!r}; use one of {sorted(READERS)}")
    return READERS[kind](cfg, start.astimezone(timezone.utc), end.astimezone(timezone.utc))
