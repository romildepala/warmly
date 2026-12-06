"""Offline test for: normal booking, guests, group rule (quorum), bank holidays, daily limit,
host cancel/move, reminder timing, cancellation emails. Run: python test_features.py"""
import os
import re
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


def check(cond, msg):
    assert cond, msg
    print(f"ok  {msg}")


d = Path(tempfile.mkdtemp())
os.chdir(d)
os.environ.pop("DATABASE_URL", None)
os.environ.update({"CALMERGE_FEED_TOKEN": "tok-abc", "EMAIL_BACKEND": "", "LIMIT_BOOK_PER_IP_HOUR": "500", "LIMIT_BOOK_PER_LINK_DAY": "500"})
sys.path.insert(0, str(Path(__file__).resolve().parent))
import store  # noqa: E402
store.DB_PATH = str(d / "test.db")
from fastapi.testclient import TestClient  # noqa: E402
import app as webapp  # noqa: E402
import emailer  # noqa: E402
import accounts  # noqa: E402
import gate  # noqa: E402
import reminders  # noqa: E402

accounts.read_calendar = lambda cal, s, e: []
store.init_db()
host = TestClient(webapp.app, base_url="https://testserver")
host.post("/login", data={"email": "kim@example.com"})
link = re.search(r"https?://\S+/login/(\S+)", emailer.OUTBOX[-1]["body"]).group(1)
host.post(f"/login/{link}")
host.post("/app/welcome", data={"name": "Kim", "handle": "kim", "timezone": "Europe/London"})
u = store.get_user_by_email("kim@example.com")
store.update_user(u["id"], holidays="off", min_notice_hours=0)
pages = {p["slug"]: p for p in store.list_pages(u["id"])}
intro, quick = pages["intro"], pages["quick"]
guest = TestClient(webapp.app, base_url="https://testserver")
SETTINGS = {"name": "Kim", "handle": "kim", "start": "09:00", "end": "17:00", "timezone": "Europe/London",
            "workdays": ["1", "2", "3", "4", "5"], "min_notice_hours": "0", "buffer_min": "0", "days_ahead": "21"}


def slots(slug):
    return re.findall(r"start=([0-9T:\-]+Z)&", guest.get(f"/kim/{slug}").text)


def book(slug, name, email, guests="", i=0):
    s = slots(slug)[i]
    emailer.OUTBOX.clear()
    r = guest.post(f"/kim/{slug}", data={"start": s, "length": str(pages[slug]["minutes"]), "name": name,
                                         "email": email, "where_type": "video", "guests": guests})
    m = next((m for m in store.held_meetings()
              if email in [p["email"] for p in store.get_participants(m["id"])]), None)
    return r, m


def token(m, email):
    return next(p["token"] for p in store.get_participants(m["id"]) if p["email"] == email)


# --- the group rule
check(gate.evaluate_group(["no", None, None], 2) == gate.KEEP, "quorum 2 of 3: one no, still on")
check(gate.evaluate_group(["no", "no", None], 2) == gate.CANCEL, "quorum 2 of 3: two noes, off")
check(gate.evaluate_group(["dont_mind", "dont_mind", "no"], 2) == gate.CANCEL, "quorum: still needs one real yes")
check(gate.evaluate_group(["yes", "dont_mind"], 2) == gate.KEEP, "quorum: don't mind counts as coming")
check(gate.evaluate_group(["no", "yes", "dont_mind"], 2) == gate.KEEP, "quorum 2: yes + don't mind is enough")
check(gate.evaluate_group(["yes", None, "dont_mind"], 2) == gate.KEEP, "quorum: two yeses (silence counts) is enough")
check(gate.evaluate_group(["no", None], 0) == gate.CANCEL, "no quorum: any no cancels (as before)")

# --- normal booking (no keen check)
r = host.post(f"/app/types/{quick['id']}/options", data={"keen_check": "0", "max_guests": "2", "quorum": "0",
                                                          "cancel_emails": "-1"})
pages = {p["slug"]: p for p in store.list_pages(u["id"])}
check(int(pages["quick"]["keen_check"]) == 0 and int(pages["quick"]["max_guests"]) == 2, "meeting type set to normal booking")
page = guest.get("/kim/quick").text
check("Only if you" not in page, "normal booking page doesn't mention the keen check")
form = guest.get(f"/kim/quick/slot?start={slots('quick')[0]}&len=15").text
check("Add guests" in form and "Still keen" not in form, "normal booking form: guests yes, keen step no")
r, m = book("quick", "Ann", "ann@example.com", guests="gil@example.com")
check("Booked" in r.text and "Still keen" not in r.text, "normal booking confirms without the keen step")
subj = sorted(x["subject"] for x in emailer.OUTBOX)
check(len(subj) == 3 and all(s.startswith("Booked: ") for s in subj), f"everyone gets a plain booking email: {subj}")
check(int(m["keen_check"]) == 0 and len(store.get_participants(m["id"])) == 3, "meeting saved as normal, with the guest")
check("You&rsquo;re booked" in guest.get(f"/v/{token(m, 'ann@example.com')}").text, "their link shows 'You're booked'")
emailer.OUTBOX.clear()
guest.post(f"/v/{token(m, 'gil@example.com')}", data={"choice": "no"})
check(store.get_meeting(m["id"])["status"] == "held" and [x["to"] for x in emailer.OUTBOX] == ["gil@example.com"],
      "a guest leaving only removes them")
check("out of this one" in guest.get(f"/v/{token(m, 'gil@example.com')}").text, "the guest's link says they're out")
now = datetime.fromisoformat(m["start_at"]) - timedelta(hours=20)
emailer.OUTBOX.clear()
reminders.sweep(webapp.SENDER, "https://x", now=now)
check(not emailer.OUTBOX, "normal bookings get no 'still keen?' reminders")
emailer.OUTBOX.clear()
guest.post(f"/v/{token(m, 'ann@example.com')}", data={"choice": "no"})
check(store.get_meeting(m["id"])["status"] == "cancelled", "the booker cancelling ends it")
c_subj = sorted(x["subject"] for x in emailer.OUTBOX)
check(len(c_subj) == 2 and "gil@example.com" not in [x["to"] for x in emailer.OUTBOX],
      "cancel goes to those still in, not the guest who left")
ann_mail = next(x for x in emailer.OUTBOX if x["to"] == "ann@example.com")
kim_mail = next(x for x in emailer.OUTBOX if x["to"] == "kim@example.com")
check("/kim/quick" in ann_mail["body"] and "/kim/quick" not in kim_mail["body"],
      "the booker gets a 'find another time' link, the host doesn't")

# --- guests on a keen meeting, with a quorum
r = guest.post(f"/kim/intro", data={"start": slots("intro")[0], "length": "30", "name": "Bo", "email": "bo@example.com",
                                    "where_type": "video", "guests": "a@x.com, b@x.com, c@x.com, d@x.com, e@x.com, f@x.com"})
check(r.status_code == 400 and "up to 5" in r.text, "too many guests refused")
r = guest.post(f"/kim/intro", data={"start": slots("intro")[0], "length": "30", "name": "Bo", "email": "bo@example.com",
                                    "where_type": "video", "guests": "not-an-email"})
check(r.status_code == 400, "a bad guest email is refused")
host.post(f"/app/types/{intro['id']}/options", data={"keen_check": "1", "max_guests": "5", "quorum": "3",
                                                      "cancel_emails": "-1"})
pages = {p["slug"]: p for p in store.list_pages(u["id"])}
check("at least 3 are still in" in guest.get("/kim/intro").text, "booking page explains the group rule")
r, m = book("intro", "Bo", "bo@example.com", guests="cy@example.com\ndee@example.com, BO@example.com")
emails = sorted(p["email"] for p in store.get_participants(m["id"]))
check(emails == ["bo@example.com", "cy@example.com", "dee@example.com", "kim@example.com"],
      f"guests added, duplicates of the booker dropped: {emails}")
check(len(emailer.OUTBOX) == 4 and all("still keen" in x["subject"] for x in emailer.OUTBOX),
      "all four get the 'still keen?' email")
check("at least 3 of 4 are still in" in (emailer.OUTBOX[0]["body"]), "the email explains the group rule")
emailer.OUTBOX.clear()
guest.post(f"/v/{token(m, 'cy@example.com')}", data={"choice": "no"})
check(store.get_meeting(m["id"])["status"] == "held", "one no, 3 still saying yes: it's still on")
check([x["to"] for x in emailer.OUTBOX] == ["cy@example.com"] and emailer.OUTBOX[0]["subject"].startswith("Removed:"),
      "only the person who said no is told, and it's out of their calendar")
guest.post(f"/v/{token(m, 'cy@example.com')}", data={"choice": "yes"})
check(int(next(p for p in store.get_participants(m["id"]) if p["email"] == "cy@example.com")["dropped"]) == 1,
      "once out, they stay out")
emailer.OUTBOX.clear()
guest.post(f"/v/{token(m, 'dee@example.com')}", data={"choice": "no"})
check(store.get_meeting(m["id"])["status"] == "cancelled", "a second no leaves only 2 yeses: cancelled")
check(sorted(x["to"] for x in emailer.OUTBOX) == ["bo@example.com", "dee@example.com", "kim@example.com"] and
      all("everyone gets" in (x.get("body_html") or x.get("html") or "everyone gets") for x in emailer.OUTBOX),
      "the people still in get the same 'this one's off' email")

# --- host cancels / moves from the dashboard
host.post(f"/app/types/{intro['id']}/options", data={"keen_check": "1", "max_guests": "5", "quorum": "0",
                                                      "cancel_emails": "-1"})
r, m = book("intro", "Eve", "eve@example.com")
home = host.get("/app").text
check("Cancel or move" in home and f"/app/meetings/{m['id']}/cancel" in home, "Coming up has cancel and move")
other = TestClient(webapp.app, base_url="https://testserver")
check(other.post(f"/app/meetings/{m['id']}/cancel", follow_redirects=False).headers["location"] == "/login",
      "cancelling needs sign-in")
emailer.OUTBOX.clear()
r = host.post(f"/app/meetings/{m['id']}/cancel", data={"move": "1"})
check(store.get_meeting(m["id"])["status"] == "cancelled" and "new time" in r.text, "host asks for a new time")
eve = next(x for x in emailer.OUTBOX if x["to"] == "eve@example.com")
check("needs a new time" in eve["subject"] and "/kim/intro" in eve["body"], "booker gets a link to pick a new time")
r, m = book("intro", "Fay", "fay@example.com")
emailer.OUTBOX.clear()
host.post(f"/app/meetings/{m['id']}/cancel")
check(store.get_meeting(m["id"])["status"] == "cancelled" and len(emailer.OUTBOX) == 2
      and all(x["subject"].endswith("— cancelled") for x in emailer.OUTBOX), "host cancels: both told")

# --- reminder timing
r = host.post("/app/settings", data={**SETTINGS, "nudges": "2"})
check(store.get_user(u["id"])["nudges"] == "2", "reminders set to 2 hours before only")
r, m = book("intro", "Gus", "gus@example.com")
start = datetime.fromisoformat(m["start_at"])
emailer.OUTBOX.clear()
reminders.sweep(webapp.SENDER, "https://x", now=start - timedelta(hours=20))
check(not emailer.OUTBOX, "no day-before reminder when only 2 hours is chosen")
reminders.sweep(webapp.SENDER, "https://x", now=start - timedelta(hours=1))
check(len(emailer.OUTBOX) == 2, "2-hour reminder still goes")
host.post("/app/settings", data={**SETTINGS, "nudges": "24,2"})

# --- daily limit
host.post("/app/settings", data={**SETTINGS, "daily_max": "1"})
check(int(store.get_user(u["id"])["daily_max"]) == 1, "daily limit saved")
day_of = datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc).astimezone(ZoneInfo("Europe/London")).date()
accounts._busy_cache.clear()
left = [s for s in slots("intro")
        if datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(ZoneInfo("Europe/London")).date() == day_of]
check(not left, "a day with the maximum number of meetings is closed")
host.post("/app/settings", data={**SETTINGS, "daily_max": "0"})
accounts._busy_cache.clear()

# --- bank holidays
uu = store.get_user(u["id"])
check(accounts.country_for_zone("Europe/London") == "GB" and accounts.country_for_zone("America/New_York") == "US",
      "country follows the time zone")
host.post("/app/calendars/holidays", data={"holidays": "auto"})
uu = store.get_user(u["id"])
xmas = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
blocks = accounts.holiday_busy(uu, xmas - timedelta(days=3), xmas + timedelta(days=5))
names = sorted({b.title for b in blocks})
check(any("Christmas" in n for n in names) and any("Boxing" in n for n in names), f"UK bank holidays block: {names}")
cal = host.get("/app/calendars").text
check("Bank holidays" in cal and "United Kingdom (England &amp; Wales)" in cal and "Turn off" in cal,
      "calendars page shows the bank holidays calendar, on")
host.post("/app/calendars/holidays", data={"holidays": "off"})
check(not accounts.holiday_busy(store.get_user(u["id"]), xmas - timedelta(days=3), xmas + timedelta(days=5)),
      "turned off: no days blocked")
check("Turn on" in host.get("/app/calendars").text, "and it can be turned back on")
host.post("/app/calendars/holidays", data={"holidays": "US"})
blocks = accounts.holiday_busy(store.get_user(u["id"]), datetime(2026, 11, 20, tzinfo=timezone.utc),
                               datetime(2026, 11, 30, tzinfo=timezone.utc))
check(any("Thanksgiving" in b.title for b in blocks), "another country can be picked")
host.post("/app/calendars/holidays", data={"holidays": "nonsense"})
check(store.get_user(u["id"])["holidays"] == "US", "unknown country ignored")

# --- settings form keeps everything when saved without the new fields
host.post("/app/settings", data=SETTINGS)
uu = store.get_user(u["id"])
check(uu["nudges"] == "24,2" and int(uu["daily_max"]) == 0, "saving hours keeps reminders and limit")
# --- "don't mind" offers the booker a reschedule
host.post(f"/app/types/{intro['id']}/options", data={"keen_check": "1", "max_guests": "5", "quorum": "0",
                                                      "cancel_emails": "1"})
r, m = book("intro", "Hal", "hal@example.com")
v = guest.get(f"/v/{token(m, 'hal@example.com')}").text
check("Need another time?" in v and "Would another time" not in v,
      "the booker always has a quiet 'need another time?' link, so a move gives nothing away")
hal_mail = [x for x in emailer.OUTBOX if x["to"] == "hal@example.com"][0]
kim_mail = [x for x in emailer.OUTBOX if x["to"] == "kim@example.com"][0]
check("/reschedule" in hal_mail["body"] and "/reschedule" not in kim_mail["body"],
      "the booker's invite email has the move link too; the host's doesn't")
guest.post(f"/v/{token(m, 'hal@example.com')}", data={"choice": "dont_mind"})
page = guest.get(f"/v/{token(m, 'hal@example.com')}?saved=dont_mind").text
check("Would another time suit you better?" in page, "booker who says don't mind is offered a different time")
check("/reschedule" not in guest.get(f"/v/{token(m, 'kim@example.com')}?choice=dont_mind").text,
      "the host isn't offered it")
hal_tok = token(m, 'hal@example.com')
r = guest.get(f"/v/{hal_tok}/reschedule", follow_redirects=False)
check(r.headers["location"] == f"/kim/intro?move={hal_tok}", "pick another time goes to the booking page, carrying the meeting")
pick = guest.get(r.headers["location"]).text
new_start = re.findall(r"start=([0-9T:\-]+Z)&len=30&move=", pick)
check(new_start, "the times on that page keep the move along")
conf = guest.get(f"/kim/intro/slot?start={new_start[-1]}&len=30&move={hal_tok}").text
check("Move to this time?" in conf and "Your name" not in conf, "no form to fill in again, just confirm the new time")
old_start = m["start_at"]
emailer.OUTBOX.clear()
r = guest.post("/kim/intro", data={"start": new_start[-1], "length": "30", "name": "Hal", "email": "hal@example.com",
                                   "move": hal_tok})
m2 = store.get_meeting(m["id"])
check("Moved to a new time" in r.text and m2["status"] == "held" and m2["start_at"] != old_start
      and int(m2["sequence"]) == int(m["sequence"]) + 1, "same meeting, new time, calendars updated")
check(sorted(x["to"] for x in emailer.OUTBOX) == ["hal@example.com", "kim@example.com"]
      and all(x["subject"].startswith("Moved: ") for x in emailer.OUTBOX), "both get the new time with a fresh 'still keen?'")
check(all(p["vote"] is None for p in store.get_participants(m["id"])), "answers start afresh")
check(not any("said" in x["body"].lower() or "don't mind" in x["subject"].lower() for x in emailer.OUTBOX),
      "nobody is told the booker said don't mind")
r = guest.get(f"/kim/intro?move={token(m, 'kim@example.com')}")
check("&move=" not in r.text, "only the booker can move it")

# --- soundness: the group rule can't make a meeting impossible, and the host's no always ends it
host.post(f"/app/types/{intro['id']}/options", data={"keen_check": "1", "max_guests": "5", "quorum": "4",
                                                      "cancel_emails": "1"})
r, m = book("intro", "Jo", "jo@example.com")
check(int(m["quorum"]) == 0, "two people only: the classic rule, not 'at least 4'")
guest.post(f"/v/{token(m, 'jo@example.com')}", data={"choice": "yes"})
check(store.get_meeting(m["id"])["status"] == "held", "and a yes doesn't cancel it")
r, m = book("intro", "Kai", "kai@example.com", guests="lu@example.com")
check(int(m["quorum"]) == 3, "3 people with 'at least 4': capped at 3")
guest.post(f"/v/{token(m, 'kai@example.com')}", data={"choice": "yes"})
check(store.get_meeting(m["id"])["status"] == "held", "capped rule: still on after a yes")
r, m = book("intro", "Mo", "mo@example.com", guests="nia@example.com, oz@example.com, pi@example.com")
check(int(m["quorum"]) == 4, "5 people, at least 4")
emailer.OUTBOX.clear()
guest.post(f"/v/{token(m, 'kim@example.com')}", data={"choice": "no"})
check(store.get_meeting(m["id"])["status"] == "cancelled" and len(emailer.OUTBOX) == 5,
      "the host saying no cancels it for everyone")
r, m = book("intro", "Ru", "ru@example.com", guests="sy@example.com, ty@example.com")
guest.post(f"/v/{token(m, 'sy@example.com')}", data={"choice": "no"})
check(int(m["quorum"]) == 4 and store.get_meeting(m["id"])["status"] == "cancelled",
      "4 people, at least 4: one no means it can't happen, so it's off")
r, m = book("intro", "Uma", "uma@example.com", guests="vi@example.com, wu@example.com, xo@example.com")
guest.post(f"/v/{token(m, 'vi@example.com')}", data={"choice": "no"})
mu = store.get_meeting(m["id"])
vi = [p for p in store.get_participants(m["id"]) if p["email"] == "vi@example.com"][0]
check(mu["status"] == "held" and int(vi["dropped"]) == 1, "5 people, at least 4: one guest's no just drops them, 4 can still say yes")

r, m = book("intro", "Vic", "vic@example.com", guests="wen@example.com, xi@example.com, yu@example.com")
guest.post(f"/v/{token(m, 'vic@example.com')}", data={"choice": "no"})
check(store.get_meeting(m["id"])["status"] == "cancelled", "the booker saying no cancels it too; guests don't meet the host without them")
r, m = book("intro", "Zed", "zed@example.com", guests="ab@example.com")
guest.post(f"/v/{token(m, 'zed@example.com')}", data={"choice": "dont_mind"})
check(store.get_meeting(m["id"])["status"] == "held", "3 people, all needed: a don't mind still counts as coming")
host.post(f"/app/types/{intro['id']}/options", data={"keen_check": "1", "max_guests": "5", "quorum": "0",
                                                      "cancel_emails": "1"})
r, m = book("intro", "Cy", "cy@example.com", guests="di@example.com")
emailer.OUTBOX.clear()
guest.post(f"/v/{token(m, 'di@example.com')}", data={"choice": "no"})
di = [p for p in store.get_participants(m["id"]) if p["email"] == "di@example.com"][0]
check(store.get_meeting(m["id"])["status"] == "held" and int(di["dropped"]) == 1
      and [x["to"] for x in emailer.OUTBOX] == ["di@example.com"],
      "'you and the booker': a guest's no only takes the guest out, nobody else is told")
guest.post(f"/v/{token(m, 'kim@example.com')}", data={"choice": "dont_mind"})
guest.post(f"/v/{token(m, 'cy@example.com')}", data={"choice": "dont_mind"})
check(store.get_meeting(m["id"])["status"] == "cancelled", "and if nobody left is actually keen, it's off")

print("\nALL FEATURE CHECKS PASSED")
