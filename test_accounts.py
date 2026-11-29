"""Offline test for accounts (other people using the tool). Run: python test_accounts.py
Throwaway SQLite database, dev email backend, calendars faked."""
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def check(cond, msg):
    assert cond, msg
    print(f"ok  {msg}")


d = Path(tempfile.mkdtemp())
os.chdir(d)
os.environ.pop("DATABASE_URL", None)
os.environ.update({"CALMERGE_FEED_TOKEN": "tok-abc", "EMAIL_BACKEND": "", "LIMIT_BOOK_PER_IP_HOUR": "50",
                   "GOOGLE_CLIENT_ID": "cid", "GOOGLE_CLIENT_SECRET": "csecret"})
sys.path.insert(0, str(Path(__file__).resolve().parent))
import store  # noqa: E402
store.DB_PATH = str(d / "test.db")
from fastapi.testclient import TestClient  # noqa: E402
import app as webapp  # noqa: E402
import emailer  # noqa: E402
import accounts  # noqa: E402
from calmerge.model import Busy  # noqa: E402
store.init_db()
c = TestClient(webapp.app, base_url="https://testserver")

# A busy block on the next weekday, 10:00-12:00 London
lon = ZoneInfo("Europe/London")
day = (datetime.now(lon) + timedelta(days=2)).date()
while day.isoweekday() > 5:
    day += timedelta(days=1)
busy_start = datetime(day.year, day.month, day.day, 10, tzinfo=lon)
fake = [Busy(busy_start.astimezone(timezone.utc), (busy_start + timedelta(hours=2)).astimezone(timezone.utc), "Work", "Secret")]
accounts.read_calendar = lambda cal, s, e: list(fake)

# --- sign in with an emailed link
check(c.get("/app", follow_redirects=False).headers["location"] == "/login", "portal needs sign-in")
emailer.OUTBOX.clear()
r = c.post("/login", data={"email": "Sam@Example.com"})
check("Check your email" in r.text, "sign-in link sent")
link = re.search(r"https?://\S+/login/(\S+)", emailer.OUTBOX[-1]["body"]).group(1)
check(emailer.OUTBOX[-1]["to"] == "sam@example.com", "sign-in email goes to the person")
check("Continue" in c.get(f"/login/{link}").text and store.get_user_by_email("sam@example.com") is None,
      "opening the link doesn't sign in on its own (safe from email scanners)")
r = c.post(f"/login/{link}", follow_redirects=False)
check(r.status_code == 303 and "sm_session" in r.cookies, "pressing Continue signs in")
check(c.post(f"/login/{link}", follow_redirects=False).headers["location"].startswith("/login?error"), "a link works only once")
check(c.get("/app", follow_redirects=False).headers["location"] == "/app/welcome", "new people go to welcome first")

# --- welcome: name, link, time zone
check(c.get("/app/handle-check?name=book").json()["ok"] is False, "reserved names refused")
r = c.post("/app/welcome", data={"name": "Sam Taylor", "handle": "Sam Taylor", "timezone": "Europe/London"})
u = store.get_user_by_email("sam@example.com")
check(u["handle"] == "sam-taylor" and u["name"] == "Sam Taylor", "welcome saves name and link")
check([p["slug"] for p in store.list_pages(u["id"])] == ["quick", "intro"], "two starter meeting types made")
check("Connect Google Calendar" in r.text and "Add a calendar link" in r.text, "calendars page offers Google and a link")

# --- calendars
r = c.post("/app/calendars", data={"url": "http://localhost/x.ics", "label": "Bad"})
check("look like a calendar link" in r.text, "unsafe calendar link refused")
r = c.post("/app/calendars", data={"url": "https://example.com/work.ics", "label": "Work"})
check("Added" in r.text and len(store.list_calendars(u["id"])) == 1, "calendar link added")

# --- public pages
r = c.get("/sam-taylor")
check("Intro call" in r.text and "Quick chat" in r.text and "sam@example.com" not in r.text, "public page lists meeting types, no email")
r = c.get("/sam-taylor/intro")
check(r.status_code == 200 and "Secret" not in r.text, "booking page works and hides event names")
starts = re.findall(r"start=([0-9T:\-]+Z)&", r.text)
hrs = [datetime.fromisoformat(x.replace("Z", "+00:00")).astimezone(lon) for x in starts]
on_day = [h.strftime("%H:%M") for h in hrs if h.date() == day]
check(on_day and "10:00" not in on_day and "11:00" not in on_day, f"busy time from their calendar is blocked: {on_day[:8]}")
check("09:00" in on_day, "free time offered")
check(c.get("/sam-taylor/nope").status_code == 404 and c.get("/nobody-here").status_code == 404, "unknown pages 404")
check(c.get("/book/x").status_code == 404 and "isn't open" in c.get("/book/x").text, "Romil's /book routes still win")

# --- book Sam
slot = next(x for x, h in zip(starts, hrs) if h.date() == day and h.strftime("%H:%M") == "09:00")
emailer.OUTBOX.clear()
guest = TestClient(webapp.app, base_url="https://testserver")
r = guest.post("/sam-taylor/intro", data={"start": slot, "length": "30", "name": "Ada", "email": "ada@example.com",
                                          "where_type": "video"})
check("Booked" in r.text, "someone books Sam")
check(sorted(m["to"] for m in emailer.OUTBOX) == ["ada@example.com", "sam@example.com"], "invites go to the booker and Sam")
check(any("Intro call with Sam Taylor" in m["subject"] for m in emailer.OUTBOX), "invite names Sam and the meeting type")
check(slot not in guest.get("/sam-taylor/intro").text, "booked time disappears")
check("Ada" in c.get("/app").text, "Sam's portal shows the meeting")

# --- Sam's own links
r = c.post("/app/links", data={"minutes": "45", "title": "Deep dive", "mode": "once", "name": "sam-deep"},
           follow_redirects=False)
check(r.headers["location"] == "/app?made=sam-deep", "Sam makes a custom link")
r = guest.get("/b/sam-deep")
check("Deep dive" in r.text and "len=45" in r.text, "Sam's link shows their own meeting")
check("/b/sam-deep" in c.get("/app").text, "link listed in Sam's portal")
check("sam-deep" not in c.get("/me/tok-abc/links").text, "Sam's links don't show in Romil's portal")

# --- another person can't touch Sam's stuff
emailer.OUTBOX.clear()
other = TestClient(webapp.app, base_url="https://testserver")
other.post("/login", data={"email": "bo@example.com"})
tok = re.search(r"/login/(\S+)", emailer.OUTBOX[-1]["body"]).group(1)
other.post(f"/login/{tok}")
other.post("/app/welcome", data={"name": "Bo", "handle": "sam-taylor", "timezone": "Europe/London"})
check(store.get_user_by_email("bo@example.com")["handle"] is None, "can't take someone else's link")
other.post("/app/welcome", data={"name": "Bo", "handle": "bo", "timezone": "Europe/London"})
other.post("/app/links/sam-deep/off")
check(store.link_open(store.get_link("sam-deep")), "can't remove someone else's link")
cid = store.list_calendars(u["id"])[0]["id"]
other.post(f"/app/calendars/{cid}/off")
check(len(store.list_calendars(u["id"])) == 1, "can't disconnect someone else's calendar")

# --- settings
r = c.post("/app/settings", data={"name": "Sam T", "handle": "sam-taylor", "start": "13:00", "end": "17:00",
                                   "timezone": "Europe/London", "workdays": ["1", "2"], "min_notice_hours": "0",
                                   "buffer_min": "0", "days_ahead": "14"})
check("Saved." in r.text and store.get_user(u["id"])["hours"] == "13:00-17:00", "hours saved")
accounts._busy_cache.clear()
hrs = [datetime.fromisoformat(x.replace("Z", "+00:00")).astimezone(lon)
       for x in re.findall(r"start=([0-9T:\-]+Z)&", guest.get("/sam-taylor/intro").text)]
check(hrs and all(h.hour >= 13 and h.isoweekday() in (1, 2) for h in hrs), "new hours and days respected")

# --- Google sign-in (Google's side faked)
calls = []


def fake_http(url, data=None, headers=None, form=False):
    calls.append(url)
    if "token" in url:
        return {"access_token": "at", "refresh_token": "rt", "scope": accounts.GOOGLE_SCOPES}
    if "userinfo" in url:
        return {"email": "Gee@Gmail.com", "email_verified": True, "name": "Gee"}
    return {}


accounts._http_json = fake_http
g = TestClient(webapp.app, base_url="https://testserver")
r = g.get("/auth/google", follow_redirects=False)
check(r.headers["location"].startswith("https://accounts.google.com/") and "calendar.freebusy" in r.headers["location"],
      "Google sign-in asks only for free/busy")
state = re.search(r"state=([^&]+)", r.headers["location"]).group(1)
check(g.get("/auth/google/callback?code=x&state=wrong", follow_redirects=False).headers["location"].startswith("/login?error"),
      "wrong state refused")
r = g.get(f"/auth/google/callback?code=x&state={state}", follow_redirects=False)
gu = store.get_user_by_email("gee@gmail.com")
check(gu and r.headers["location"] == "/app", "Google creates the account and signs in")
check([x["kind"] for x in store.list_calendars(gu["id"])] == ["google"], "Google calendar connected at sign-up")

# --- pages
check("Google API Services User Data Policy" in c.get("/privacy").text and c.get("/terms").status_code == 200,
      "privacy and terms pages")
check("/login" in c.get("/").text, "home page has sign-in")
c.post("/logout")
check(c.get("/app", follow_redirects=False).headers["location"] == "/login", "sign out works")

r = c.get("/googlea11364baadeafab1.html")
check(r.status_code == 200 and r.text == "google-site-verification: googlea11364baadeafab1.html", "Google site file served")
check(c.get("/googlenope.html").status_code == 404, "other .html names 404")

print("\nALL ACCOUNT CHECKS PASSED")
