"""Offline test for the two views (/me private, /book public). Run: python test_booking.py
Uses a fake calendar file, a throwaway database and the dev email backend."""
import os
import re
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


def check(cond, msg):
    assert cond, msg
    print(f"ok  {msg}")


d = Path(tempfile.mkdtemp())
os.chdir(d)
os.environ.update({"CALMERGE_FEED_TOKEN": "tok-abc", "CALMERGE_MAX_AGE_MIN": "0",
                   "EMAIL_BACKEND": "", "LIMIT_BOOK_PER_IP_HOUR": "50"})

# A busy block tomorrow 10:00-12:00 London, called "Secret board meeting"
tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date()
while tomorrow.isoweekday() > 5:
    tomorrow += timedelta(days=1)
day = tomorrow.strftime("%Y%m%d")
(d / "work.ics").write_text(f"""BEGIN:VCALENDAR
VERSION:2.0
BEGIN:VEVENT
UID:w1
DTSTART;TZID=Europe/London:{day}T100000
DTEND;TZID=Europe/London:{day}T120000
SUMMARY:Secret board meeting
END:VEVENT
END:VCALENDAR
""")
(d / "calendars.toml").write_text(f"""
[settings]
timezone = "Europe/London"
days_ahead = 14
[booking]
enabled = true
owner_name = "Romil"
lengths = [30, 60]
hours = "09:00-17:00"
min_notice_hours = 0
days_ahead = 7
buffer_min = 15
[[booking_page]]
slug = "work"
owner_email = "owner@example.com"
[[booking_page]]
slug = "magic"
owner_email = "magic@example.com"
hours = "14:00-17:00"
[[calendar]]
name = "MVRX"
type = "ics"
file = "{d / 'work.ics'}"
show_titles = true
""")

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import store
store.DB_PATH = str(d / "test.db")
from fastapi.testclient import TestClient
import app as webapp
import emailer
from calmerge import core
core.OUT_DIR = d / "out"
core.DEFAULT_CONFIG = str(d / "calendars.toml")
store.init_db()
c = TestClient(webapp.app)

# Private view
check(c.get("/me/wrong").status_code == 404, "private view refuses a wrong link")
r = c.get("/me/tok-abc")
check(r.status_code == 200 and "Secret board meeting" in r.text, "private view shows real titles")

# Public view
check("/book/work" in r.text and "/book/magic" in r.text, "private view lists my booking links")
check("magic@example.com" not in c.get("/book/work").text, "a booking link doesn't reveal other emails")
check("/book/work" not in c.get("/book").text, "/book on its own doesn't list the links")
check(c.get("/book/nope").text.count("isn't open") == 1, "unknown link is closed")
r = c.get("/book/work?len=30")
check(r.status_code == 200 and "Secret board meeting" not in r.text, "booking page hides titles")
_f = c.get("/book/work/slot?start=2030-01-01T09:00Z&len=30").text
check("initiator_vote" not in _f and "name=vote" not in _f, "booking form doesn't ask how keen")
starts = re.findall(r"start=([0-9T:\-]+Z)&amp;len=30|start=([0-9T:\-]+Z)&len=30", r.text)
starts = [a or b for a, b in starts]
tomorrow_starts = [s for s in starts if s.startswith(tomorrow.isoformat())]
# London is UTC in winter, UTC+1 in summer; compare in London time
from zoneinfo import ZoneInfo
lon = ZoneInfo("Europe/London")
hrs = [datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(lon).strftime("%H:%M")
       for s in tomorrow_starts]
check("10:00" not in hrs and "11:30" not in hrs, f"busy time not offered: {hrs[:12]}")
check("09:30" not in hrs, "15-min buffer before a meeting respected (09:30-10:00 hidden)")
check("09:00" in hrs and "12:30" in hrs, "free times around it are offered")

# Book one
slot = next(s for s, h in zip(tomorrow_starts, hrs) if h == "09:00")
emailer.OUTBOX.clear()
r = c.post("/book/work", data={"start": slot, "length": "30", "name": "Ada", "email": "ada@example.com",
                          "title": "Intro", "where_type": "video"})
check("Booked" in r.text, "booking succeeds")
to = sorted(m["to"] for m in emailer.OUTBOX)
check(to == ["ada@example.com", "owner@example.com"], f"invites to both people: {to}")
subj = {m["to"]: m["subject"] for m in emailer.OUTBOX}
check(all("still keen to meet?" in v for v in subj.values()), f"emails ask 'still keen to meet?': {subj}")
check("with Ada" in subj["owner@example.com"] and "with Romil" in subj["ada@example.com"],
      "each person's email names the other person")
body = [m["body"] for m in emailer.OUTBOX if m["to"] == "owner@example.com"][0]
check("choice=yes" in body and "choice=dont_mind" in body and "choice=no" in body, "email has the 3 options")
check(all(p["vote"] is None for p in store.get_participants(store.held_meetings()[0]["id"])),
      "nobody is marked as voted yet")

# Slot now gone, and double-booking refused
r = c.get("/book/work?len=30")
check(slot not in r.text, "booked time disappears from the booking page")
check(slot not in c.get("/book/magic?len=30").text, "a time booked on one link is gone from the others")
r = c.post("/book/work", data={"start": slot, "length": "30", "name": "Bob", "email": "bob@example.com",
                          "title": "Hi", "where_type": "video"})
check("just went" in r.text, "the same time can't be booked twice")

# Owner says no -> Warmly cancels -> the slot reopens
owner = [p for p in store.get_participants(store.held_meetings()[0]["id"]) if p["role"] == "invitee"][0]
c.post(f"/v/{owner['token']}", data={"choice": "no"})
check(not store.held_meetings(), "owner's private 'no' cancels it")
check(slot in c.get("/book/work?len=30").text, "cancelled time is bookable again")

# The magic link uses its own hours and sends to its own email
r = c.get("/book/magic?len=30")
m_starts = re.findall(r"start=([0-9T:\-]+Z)&", r.text)
m_hrs = {datetime.fromisoformat(x.replace("Z", "+00:00")).astimezone(lon).hour for x in m_starts}
check(m_hrs and min(m_hrs) >= 14, f"per-link hours respected: {sorted(m_hrs)}")
emailer.OUTBOX.clear()
c.post("/book/magic", data={"start": m_starts[0], "length": "30", "name": "Cy", "email": "cy@example.com",
                            "title": "Show", "where_type": "video"})
check(sorted(m["to"] for m in emailer.OUTBOX) == ["cy@example.com", "magic@example.com"],
      "magic link invites go to the magic email")

# Flood limits: the same email can only book twice a week
r = c.get("/book/work?len=30")
starts = re.findall(r"start=([0-9T:\-]+Z)&", r.text)
for s_ in (starts[0], starts[4]):  # spaced apart, so a buffer between meetings can't block the second
    c.post("/book/work", data={"start": s_, "length": "30", "name": "Fl", "email": "flood@example.com",
                               "title": "x", "where_type": "video"})
r = c.post("/book/work", data={"start": starts[8], "length": "30", "name": "Fl", "email": "Flood@example.com",
                               "title": "x", "where_type": "video"})
check(r.status_code == 429 and "this week" in r.text, "third booking from the same email is refused")

# Portal: make a once-only 45 minute link
check(c.get("/me/wrong/links").status_code == 404, "portal refuses a wrong link")
r = c.post("/me/tok-abc/links", data={"slug": "work", "minutes": "45", "title": "Deep dive",
                                      "mode": "once", "note": "secret note"}, follow_redirects=False)
code = r.headers["location"].split("made=")[1]
r = c.get(f"/me/tok-abc/links?made={code}")
check("Your link is ready" in r.text and f"/b/{code}" in r.text and "embed.js" in r.text, "portal makes a link with website code")
r = c.get(f"/b/{code}")
check("Deep dive" in r.text and "45 minutes" in r.text and "secret note" not in r.text, "link page shows its title and length, not the note")
check("len=45" in r.text and "len=30" not in r.text, "link only offers its own length")
l_starts = re.findall(r"start=([0-9T:\-]+Z)&", r.text)
r = c.get(f"/b/{code}?embed=1&theme=mvrx")
check("class='mvrx embed'" in r.text and "embed=1&theme=mvrx" in r.text.replace("&amp;", "&"), "embed mode and MVRX theme carry through")
emailer.OUTBOX.clear()
r = c.post(f"/b/{code}", data={"start": l_starts[0], "length": "45", "name": "Di", "email": "di@example.com",
                               "where_type": "video", "embed": "1", "theme": "mvrx"})
check("Booked" in r.text and "mvrx" in r.text, "booking through a made link works (inside the embed)")
check(any("Deep dive" in m["subject"] for m in emailer.OUTBOX), "invite uses the link's title")
check("isn't open" in c.get(f"/b/{code}").text, "once-only link closes after one booking")
check("Di" in c.get("/me/tok-abc/links").text, "portal lists the upcoming meeting")
c.post(f"/me/tok-abc/links/{code}/off")
check(f"/b/{code}" not in c.get("/me/tok-abc/links").text, "a link can be removed")
check("parent.postMessage" not in c.get("/book/work").text, "normal page has no embed script")
check("iframe" in c.get("/embed.js").text, "embed script is served")

# Custom link names and saved defaults
check(c.get("/me/tok-abc/links/check?name=Coffee with Sam").json() == {"name": "coffee-with-sam", "ok": True, "reason": ""}, "name check cleans and accepts a free name")
r = c.post("/me/tok-abc/links", data={"slug": "work", "minutes": "20", "title": "Coffee", "mode": "always",
                                      "name": "Coffee with Sam"}, follow_redirects=False)
check(r.headers["location"].endswith("made=coffee-with-sam"), "custom link name is used")
check("Coffee" in c.get("/b/coffee-with-sam").text and "len=20" in c.get("/b/Coffee-With-Sam").text, "custom link opens (any capitals)")
check(c.get("/me/tok-abc/links/check?name=coffee-with-sam").json()["reason"] == "Already taken", "a taken name is refused")
r = c.post("/me/tok-abc/links", data={"slug": "work", "minutes": "20", "name": "coffee-with-sam"})
check("Already taken" in r.text, "making a link with a taken name shows why")
check(not c.get("/me/tok-abc/links/check?name=ab").json()["ok"], "too-short name refused")
c.post("/me/tok-abc/links/coffee-with-sam/off")
check(c.get("/me/tok-abc/links/check?name=coffee-with-sam").json()["ok"], "a removed link's name is free again")
r = c.post("/me/tok-abc/defaults", data={"slug": "magic", "minutes": "45", "title": "Quick hello", "mode": "once", "days": "3"})
check("Saved." in r.text and "value=45 checked" in r.text and "value='magic' selected" in r.text
      and "value=once checked" in r.text and "Quick hello" in r.text, "defaults are saved and pre-filled")
c.post("/me/tok-abc/links", data={"slug": "work", "minutes": "60", "mode": "always", "remember": "1"})
check("value=60 checked" in c.get("/me/tok-abc/links").text, "'also save as defaults' works")

print("\nALL BOOKING CHECKS PASSED")
