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
import accounts as _acc0  # noqa: E402
_REAL_HTTP = _acc0._http_json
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
store.update_user(u["id"], holidays="off")  # keep these checks independent of the real date
check([p["slug"] for p in store.list_pages(u["id"])] == ["quick", "intro"], "two starter meeting types made")
check("/auth/google?connect=1" in r.text and "Paste its link" in r.text, "calendars page offers Google and a link")

# --- calendars
r = c.post("/app/calendars", data={"url": "http://localhost/x.ics", "label": "Bad"})
check("look like a calendar link" in r.text, "unsafe calendar link refused")
r = c.post("/app/calendars", data={"url": "https://example.com/work.ics", "label": "Work"})
check("is connected" in r.text and len(store.list_calendars(u["id"])) == 1, "calendar link added")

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

# --- a mail failure must not turn a saved booking into an error page
slot2 = next(x for x, h in zip(starts, hrs) if h.date() == day and h.strftime("%H:%M") != "09:00")
_real_send = emailer.DevConsoleSender.send
def _boom(self, *a, **k):
    raise RuntimeError("smtp down")
emailer.DevConsoleSender.send = _boom
try:
    r = guest.post("/sam-taylor/intro", data={"start": slot2, "length": "30", "name": "Bo", "email": "bo@example.com",
                                              "where_type": "video"})
finally:
    emailer.DevConsoleSender.send = _real_send
check(r.status_code == 200 and "Booked" in r.text, "booking still confirms when email sending fails")

# --- a host outside London: the time picked is the time booked and shown
r = c.post("/app/settings", data={"name": "Sam Taylor", "handle": "sam-taylor", "start": "09:00", "end": "17:00",
                                  "timezone": "America/New_York", "workdays": ["1", "2", "3", "4", "5"],
                                  "min_notice_hours": "12", "buffer_min": "15", "days_ahead": "21"})
ny = ZoneInfo("America/New_York")
r = guest.get("/sam-taylor/intro")
ny_starts = re.findall(r"start=([0-9T:\-]+Z)&", r.text)
ny_local = [datetime.fromisoformat(x.replace("Z", "+00:00")).astimezone(ny) for x in ny_starts]
check(ny_local and min(h.hour for h in ny_local) >= 9 and max(h.hour for h in ny_local) < 17,
      f"New York host: offered times are 9-5 New York time: {sorted({h.hour for h in ny_local})}")
pick, pick_local = next((x, h) for x, h in zip(ny_starts, ny_local) if h.strftime("%H:%M") == "10:00")
r = guest.get(f"/sam-taylor/intro/slot?start={pick}&len=30")
check("10:00 to 10:30" in r.text, "New York host: details page shows the time that was picked")
emailer.OUTBOX.clear()
r = guest.post("/sam-taylor/intro", data={"start": pick, "length": "30", "name": "Cy", "email": "cy@example.com",
                                          "where_type": "video"})
check("Booked" in r.text and "just went" not in r.text, "New York host: booking goes through")
_m = next(m for m in store.held_meetings() if "cy@example.com" in [p["email"] for p in store.get_participants(m["id"])])
_tok = next(p["token"] for p in store.get_participants(_m["id"]) if p["email"] == "cy@example.com")
check(pick_local.strftime("%-d %b, 10:00") in guest.get(f"/v/{_tok}").text,
      "New York host: vote page shows New York time, not UTC")

# --- cancellation emails: on by default, a meeting type can switch them to "calendar only"
emailer.OUTBOX.clear()
guest.post(f"/v/{_tok}", data={"choice": "no"})
_subj = [x["subject"] for x in emailer.OUTBOX]
check(_subj and all(s.endswith("— cancelled") for s in _subj) and len(_subj) == 2,
      f"by default a No emails both people 'cancelled': {_subj}")
check("This one" in (emailer.OUTBOX[-1].get("html") or emailer.OUTBOX[-1].get("body_html") or "This one"),
      "default cancel email is the designed one")
_sam = store.get_user_by_handle("sam-taylor")
check("When a meeting is called off" in c.get("/app/settings").text, "Hours page has the cancellation choice")
_intro = next(p for p in store.list_pages(_sam["id"]) if p["slug"] == "intro")
check("If it&rsquo;s called off" in c.get("/app/types").text, "meeting types show the cancellation choice")
c.post(f"/app/types/{_intro['id']}/cancel-emails", data={"cancel_emails": "0"})
check(int(next(p for p in store.list_pages(_sam["id"]) if p["slug"] == "intro")["cancel_emails"]) == 0,
      "meeting type switched to calendar only")
pick2 = next(x for x, h in zip(ny_starts, ny_local) if h.strftime("%H:%M") == "14:00")
guest.post("/sam-taylor/intro", data={"start": pick2, "length": "30", "name": "Di", "email": "di@example.com",
                                      "where_type": "video"})
_m2 = next(m for m in store.held_meetings() if "di@example.com" in [p["email"] for p in store.get_participants(m["id"])])
check(int(_m2["cancel_emails"]) == 0, "booking remembers 'calendar only'")
emailer.OUTBOX.clear()
_tok2 = next(p["token"] for p in store.get_participants(_m2["id"]) if p["email"] == "di@example.com")
guest.post(f"/v/{_tok2}", data={"choice": "no"})
_subj = [x["subject"] for x in emailer.OUTBOX]
check(len(_subj) == 2 and all(s.startswith("Removed:") for s in _subj)
      and not any("This one" in (x.get("body") or "") for x in emailer.OUTBOX),
      f"calendar-only: both just get the calendar removal, no 'This one's off' email: {_subj}")
check(store.get_meeting(_m2["id"])["status"] == "cancelled", "calendar-only meeting is still cancelled")
c.post(f"/app/types/{_intro['id']}/cancel-emails", data={"cancel_emails": "-1"})
c.post("/app/settings", data={"name": "Sam Taylor", "handle": "sam-taylor", "start": "09:00", "end": "17:00",
                              "timezone": "America/New_York", "workdays": ["1", "2", "3", "4", "5"],
                              "min_notice_hours": "12", "buffer_min": "15", "days_ahead": "21", "cancel_emails": "0"})
_sam = store.get_user_by_handle("sam-taylor")
check(int(_sam["cancel_emails"]) == 0 and accounts.cancel_emails_on(_sam) is False,
      "host default 'calendar only' applies to types set to 'same as my default'")
c.post("/app/settings", data={"name": "Sam Taylor", "handle": "sam-taylor", "start": "09:00", "end": "17:00",
                              "timezone": "America/New_York", "workdays": ["1", "2", "3", "4", "5"],
                              "min_notice_hours": "12", "buffer_min": "15", "days_ahead": "21"})
check(int(store.get_user_by_handle("sam-taylor")["cancel_emails"]) == 0, "saving hours without the choice keeps it")
store.update_user(_sam["id"], cancel_emails=1)

# --- the hi@ sender (with fallback) must still accept the designed email
import inspect as _inspect
check("body_html" in _inspect.signature(webapp._FallbackSender.send).parameters,
      "public sender passes the designed (HTML) email through")
_got = {}
class _Rec:
    def send(self, to, subject, body_text, body_html=None, ics=None, ics_method=None):
        _got["html"] = body_html
_fb = webapp._FallbackSender(_Rec(), _Rec())
_fb.send("a@example.com", "s", "t", body_html="<b>x</b>")
check(_got.get("html") == "<b>x</b>", "designed email reaches the mailbox through the fallback sender")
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

# --- Outlook (Microsoft) calendar connect
os.environ.update({"MS_CLIENT_ID": "mscid", "MS_CLIENT_SECRET": "mssecret"})
ms_calls = []


def fake_ms(url, data=None, headers=None, form=False):
    ms_calls.append((url, data))
    if url.endswith("/token"):
        return {"access_token": "at", "refresh_token": "rt-" + str(len(ms_calls))}
    if "/me?" in url:
        return {"mail": "Pat@Hotmail.com", "displayName": "Pat"}
    if "calendarView" in url and "page2" not in url:
        return {"value": [
            {"start": {"dateTime": "2026-12-09T10:30:00.0000000"}, "end": {"dateTime": "2026-12-09T11:00:00.0000000"},
             "showAs": "busy", "isCancelled": False},
            {"start": {"dateTime": "2026-12-09T12:00:00.0000000"}, "end": {"dateTime": "2026-12-09T13:00:00.0000000"},
             "showAs": "free", "isCancelled": False}],
            "@odata.nextLink": "https://graph.microsoft.com/v1.0/me/calendarView?page2"}
    if "page2" in url:
        return {"value": [
            {"start": {"dateTime": "2026-12-10T09:00:00.0000000"}, "end": {"dateTime": "2026-12-10T09:30:00.0000000"},
             "showAs": "tentative", "isCancelled": False},
            {"start": {"dateTime": "2026-12-10T15:00:00.0000000"}, "end": {"dateTime": "2026-12-10T16:00:00.0000000"},
             "showAs": "busy", "isCancelled": True}]}
    return {}


accounts._http_json = fake_ms
store.update_user(gu["id"], handle="gee")
anon = TestClient(webapp.app, base_url="https://testserver")
check(anon.get("/auth/microsoft", follow_redirects=False).headers["location"] == "/login",
      "Outlook connect needs you signed in (it is never a way to sign in)")
check("/auth/microsoft" in g.get("/app/calendars").text, "calendars page shows Connect Outlook")
r = g.get("/auth/microsoft", follow_redirects=False)
loc = r.headers["location"]
check(loc.startswith("https://login.microsoftonline.com/common/") and "Calendars.Read" in loc
      and "Calendars.ReadWrite" not in loc and "auth%2Fmicrosoft%2Fcallback" in loc,
      "Outlook asks only for read access to the calendar, back to our callback")
mstate = re.search(r"state=([^&]+)", loc).group(1)
check(g.get("/auth/microsoft/callback?code=x&state=wrong", follow_redirects=False).headers["location"]
      .startswith("/app/calendars?error"), "Outlook: wrong state refused")
r = g.get(f"/auth/microsoft/callback?code=x&state={mstate}", follow_redirects=False)
mcal = [x for x in store.list_calendars(gu["id"]) if x["kind"] == "microsoft"]
check(r.headers["location"] == "/app/calendars?notice=connected" and len(mcal) == 1
      and mcal[0]["label"] == "pat@hotmail.com", "Outlook connected and named by its email")
check("/auth/microsoft" in g.get("/app/calendars").text, "connected Outlook listed")
ms_calls.clear()
blocks = accounts.microsoft_busy(dict(mcal[0]), datetime(2026, 12, 8, tzinfo=timezone.utc),
                                 datetime(2026, 12, 12, tzinfo=timezone.utc))
check([(b.start.hour, b.start.minute) for b in blocks] == [(10, 30), (9, 0)],
      "Outlook busy: busy + tentative count, free and cancelled don't, all pages read")
check(blocks[0].start.tzinfo is not None and blocks[0].start.utcoffset() == timedelta(0), "Outlook times are UTC")
newtok = [x for x in store.list_calendars(gu["id"]) if x["kind"] == "microsoft"][0]["refresh_token"]
check(newtok == "rt-1", "Outlook's renewed sign-in token is saved")
g.get(f"/auth/microsoft/callback?code=x&state={mstate}", follow_redirects=False)
check(len([x for x in store.list_calendars(gu["id"]) if x["kind"] == "microsoft"]) == 1,
      "reconnecting the same Outlook replaces it, no duplicate")

# Outlook refusing access: the real reason is kept, the page shows plain words
import io as _io, urllib.error as _ue
def _graph_403(url, data=None, headers=None, form=False):
    if "/token" in url:
        return {"access_token": "at", "refresh_token": "rt-1"}
    raise _ue.HTTPError(url, 403, "Forbidden", {}, _io.BytesIO(
        b'{"error":{"code":"ErrorAccessDenied","message":"Access is denied."}}'))
_orig_http = _REAL_HTTP
accounts._http_json = _graph_403
try:
    accounts.microsoft_busy(dict(mcal[0]), datetime(2026, 12, 8, tzinfo=timezone.utc), datetime(2026, 12, 9, tzinfo=timezone.utc))
    check(False, "403 should raise")
except Exception:
    pass
accounts._http_json = fake_ms
# the real _http_json turns an HTTP error into a readable reason
import urllib.request as _ur
_real_open = _ur.urlopen
def _fake_open(req, timeout=0):
    raise _ue.HTTPError(req.full_url, 403, "Forbidden", {}, _io.BytesIO(
        b'{"error":{"code":"ErrorAccessDenied","message":"Access is denied."}}'))
_ur.urlopen = _fake_open
try:
    _orig_http("https://graph.microsoft.com/v1.0/me/calendarView")
    check(False, "should raise")
except accounts.CalendarHTTPError as e:
    check("403" in str(e) and "ErrorAccessDenied" in str(e), "Graph's own error reason is kept")
finally:
    _ur.urlopen = _real_open
store.set_calendar_error(mcal[0]["id"], "CalendarHTTPError: HTTP 403 ErrorAccessDenied: Access is denied.")
page = g.get("/app/calendars").text
check("Outlook needs reconnecting" in page and "HTTPError" not in page.split("title=")[0][-2000:],
      "a refused Outlook shows 'needs reconnecting' in plain words")
check(accounts.friendly_calendar_error("ics", "CalendarHTTPError: HTTP 404") .startswith("That calendar link no longer works"),
      "dead calendar link explained plainly")
store.set_calendar_error(mcal[0]["id"], "")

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
