"""Offline test for the calendar merge. Run:  python test_calmerge.py
Uses two fake calendar files and a fake Calendly page - nothing goes online."""
import json
import os
import tempfile
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from unittest import mock

from calmerge import core, sources
from calmerge.model import Busy

NOW = datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc)  # Tue 1 Dec 2026, 07:00 London

ICS_A = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:a1
DTSTART:20261201T100000Z
DTEND:20261201T110000Z
SUMMARY:Board call
END:VEVENT
BEGIN:VEVENT
UID:a2
DTSTART:20261201T130000Z
DTEND:20261201T133000Z
SUMMARY:Lunch (free)
TRANSP:TRANSPARENT
END:VEVENT
BEGIN:VEVENT
UID:a3
DTSTART:20261202T090000Z
DTEND:20261202T093000Z
RRULE:FREQ=DAILY;COUNT=3
SUMMARY:Standup
END:VEVENT
END:VCALENDAR
"""

ICS_B = """BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:b1
DTSTART;TZID=Europe/London:20261201T103000
DTEND;TZID=Europe/London:20261201T120000
SUMMARY:Client workshop
END:VEVENT
BEGIN:VEVENT
UID:b2
DTSTART;VALUE=DATE:20261203
DTEND;VALUE=DATE:20261204
SUMMARY:Holiday
END:VEVENT
END:VCALENDAR
"""


def check(cond, msg):
    assert cond, msg
    print(f"ok  {msg}")


with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    (d / "a.ics").write_text(ICS_A)
    (d / "b.ics").write_text(ICS_B)
    cfg_text = f"""
[settings]
timezone = "Europe/London"
working_hours = "09:00-18:00"
days_ahead = 7
[[calendar]]
name = "Personal"
type = "ics"
file = "{d / 'a.ics'}"
show_titles = true
[[calendar]]
name = "Silvertree"
type = "ics"
file = "{d / 'b.ics'}"
[[calendar]]
name = "Nordic"
type = "calendly_page"
url = "https://calendly.com/someone/30min"
[[calendar]]
name = "Broken"
type = "ics"
file = "{d / 'missing.ics'}"
"""
    (d / "calendars.toml").write_text(cfg_text)
    cfg = core.load_config(str(d / "calendars.toml"))

    # Fake Calendly: on Tue 1 Dec only 14:00-16:00 is bookable (4 x 30 min);
    # no slots at all on other days.
    fake_slots = [datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc) + timedelta(minutes=30 * i)
                  for i in range(4)]
    with mock.patch.object(sources, "free_slots_from_calendly_page",
                           return_value=(30, fake_slots)):
        res = core.sync(cfg, out_dir=d / "out", now=NOW)
        blocks, *_ = core.collect(cfg, now=NOW)

    by = {c["name"]: c for c in res["calendars"]}
    check(by["Personal"]["status"] == "ok", "personal calendar read")
    check(by["Silvertree"]["status"] == "ok", "client calendar read")
    check(by["Broken"]["status"] == "error", "a broken calendar is reported, not fatal")

    personal = [b for b in blocks if b.source == "Personal"]
    check(not any("Lunch" in b.title for b in personal), "'free' events are ignored")
    check(sum("Standup" in b.title for b in personal) == 3, "repeating events expand")
    check(any(b.title == "Board call" for b in personal), "titles shown when allowed")
    silver = [b for b in blocks if b.source == "Silvertree"]
    check(all(b.title == "" for b in silver), "titles hidden by default")
    check(any(b.start == datetime(2026, 12, 1, 10, 30, tzinfo=timezone.utc) for b in silver),
          "time zones handled (London 10:30 in winter = 10:30 UTC)")
    check(len(silver) == 1, "all-day events skipped unless asked")

    nordic = [b for b in blocks if b.source == "Nordic" and b.start.date() == NOW.date()]
    spans = [(b.start.time(), b.end.time()) for b in nordic]
    check(spans == [(time(9), time(14)), (time(16), time(18))],
          f"Calendly gaps turned into busy time: {spans}")

    ics = (d / "out" / "merged.ics").read_text()
    check("Busy (Silvertree)" in ics and "Board call (Personal)" in ics, "merged.ics written")
    check("~" in ics, "guessed blocks are marked with ~")
    check(json.loads((d / "out" / "last_sync.json").read_text())["total_busy_blocks"] == len(blocks),
          "sync report written")

    free = core.free_slots(blocks, NOW, 1, "Europe/London")
    check([(a.hour, b.hour) for a, b in free] == [(14, 16)],
          f"with Nordic included, only 14:00-16:00 is free on Tue: {free}")
    no_nordic = [b for b in blocks if b.source != "Nordic"]
    free = core.free_slots(no_nordic, NOW, 1, "Europe/London")
    check(free[0][0].hour == 9 and free[0][1].hour == 10, "first free slot 09:00-10:00")
    check(core.is_free(no_nordic, datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc),
                       datetime(2026, 12, 1, 15, 30, tzinfo=timezone.utc)), "is_free yes")
    check(not core.is_free(no_nordic, datetime(2026, 12, 1, 10, 45, tzinfo=timezone.utc),
                           datetime(2026, 12, 1, 11, 15, tzinfo=timezone.utc)), "is_free no")

    # The web link: wrong token -> 404, right token -> the calendar
    os.environ["CALMERGE_FEED_TOKEN"] = "secret-token-123"
    os.environ["CALMERGE_MAX_AGE_MIN"] = "9999"
    core.OUT_DIR = d / "out"
    os.chdir(d)
    from fastapi.testclient import TestClient
    import app as webapp
    c = TestClient(webapp.app)
    check(c.get("/cal/wrong.ics").status_code == 404, "wrong link refused")
    r = c.get("/cal/secret-token-123.ics")
    check(r.status_code == 200 and "BEGIN:VCALENDAR" in r.text, "right link serves the calendar")

print("\nALL CALENDAR CHECKS PASSED")
