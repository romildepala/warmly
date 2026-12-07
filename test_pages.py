"""Several booking pages on one account. Every rule is checked on brand-new accounts.
Run: python test_pages.py  (spec: design/paper/H-pages/SPEC.md on branch paper-export)"""
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

d = Path(tempfile.mkdtemp())
os.chdir(d)
os.environ.pop("DATABASE_URL", None)
os.environ.update({"CALMERGE_FEED_TOKEN": "tok-abc", "EMAIL_BACKEND": "", "LIMIT_BOOK_PER_IP_HOUR": "500",
                   "LIMIT_BOOK_PER_LINK_DAY": "500", "LIMIT_BOOK_PER_EMAIL_WEEK": "500"})
sys.path.insert(0, str(Path(__file__).resolve().parent))
import store  # noqa: E402
store.DB_PATH = str(d / "test.db")
from fastapi.testclient import TestClient  # noqa: E402
import app as webapp  # noqa: E402
import emailer  # noqa: E402
import accounts  # noqa: E402

accounts.read_calendar = lambda cal, s, e: []
store.init_db()


def check(cond, msg):
    assert cond, msg
    print("ok ", msg)


def sign_up(email, name, handle):
    c = TestClient(webapp.app, base_url="https://testserver")
    emailer.OUTBOX.clear()
    c.post("/login", data={"email": email})
    tok = re.search(r"https?://\S+/login/(\S+)", emailer.OUTBOX[-1]["body"]).group(1)
    c.post(f"/login/{tok}")
    c.post("/app/welcome", data={"name": name, "handle": handle, "timezone": "Europe/London"})
    u = store.get_user_by_email(email)
    store.update_user(u["id"], holidays="off", min_notice_hours=0, buffer_min=0)
    return c, u


def confirm_link():
    return re.search(r"https?://\S+(/pages/confirm/\S+)", emailer.OUTBOX[-1]["body"]).group(1)


public = TestClient(webapp.app, base_url="https://testserver")


def slots(path):
    return re.findall(r"start=([0-9T:\-]+Z)&", public.get(path).text)


# --- two brand-new accounts
ann, ann_u = sign_up("ann@example.com", "Ann Lee", "annlee")
bob, bob_u = sign_up("bob@example.com", "Bob Ray", "bobray")

# 5. existing accounts keep working: one account = one page, same link and types
r = ann.get("/app/pages")
check(r.status_code == 200 and "Your pages" in r.text and "annlee" in r.text, "/app/pages lists your existing link")
check("Intro call" in public.get("/annlee").text, "your first page and its types are unchanged")

# 4. one namespace for links
for bad, why in (("annlee", "your own link"), ("bobray", "another account's link"), ("app", "a reserved name"),
                 ("pages", "the pages route")):
    r = ann.post("/app/pages/new", data={"name": "X", "handle": bad, "email": "x@harbour.io"})
    check("Not live yet" not in r.text and ("taken" in r.text or "can't use" in r.text or "can&#x27;t use" in r.text
                                            or "use that link" in r.text), f"refused: {why}")
check(ann.get("/app/handle-check?page=1&name=annlee").json()["ok"] is False, "the live check says your own link is taken")
check(ann.get("/app/handle-check?name=annlee").json()["ok"] is True, "but keeping it on the first page is fine")
r = ann.post("/app/pages/new", data={"name": "X", "handle": "harbour", "email": "not-an-email"})
check("Check the email" in r.text and not store.profile_handle_taken("harbour"), "a bad email is refused")

# 1. a new page needs a confirmed email
emailer.OUTBOX.clear()
r = ann.post("/app/pages/new", data={"name": "Harbour Labs", "handle": "harbour", "email": "ann@harbour.io"})
check("Not live yet" in r.text and "ann@harbour.io" in r.text, "a new page says 'Not live yet'")
check(emailer.OUTBOX and emailer.OUTBOX[-1]["to"] == "ann@harbour.io", "the confirm email goes to the page's email")
pub = public.get("/harbour").text
check("isn&rsquo;t taking bookings yet" in pub or "isn’t taking bookings yet" in pub, "its public link isn't taking bookings")
check(not slots("/harbour/intro"), "and offers no times")
r = bob.post("/app/pages/new", data={"name": "Y", "handle": "harbour", "email": "b@b.io"})
check("taken" in r.text, "nobody else can take that link, even before it's live")
link = confirm_link()
r = public.get(link)
check("Confirm" in r.text and not accounts.is_live(store.get_profile_by_handle("harbour")),
      "opening the link only asks for a press (mail scanners can't confirm)")
r = public.post(link)
check("is live" in r.text and accounts.is_live(store.get_profile_by_handle("harbour")), "pressing it puts the page live")
check("expired" in public.post(link).text, "the link works once")

# 7. meeting types belong to one page
ann.get("/app/use/harbour")
t = ann.get("/app/types").text
check("Meeting types on Harbour Labs" in t and "/harbour/intro" in t and "/annlee/" not in t,
      "after switching, meeting types show only page 2's")
ann.post("/app/types", data={"title": "Design review", "slug": "review", "minutes": "45"})
check("Design review" in public.get("/harbour").text, "a type added there shows on page 2")
check("Design review" not in public.get("/annlee").text, "and not on page 1")
check(public.get("/annlee/review").status_code in (404, 200) and not slots("/annlee/review"),
      "page 2's slug under page 1's link isn't bookable")
ann.get("/app/use/annlee")
check("/annlee/intro" in ann.get("/app/types").text and "Design review" not in ann.get("/app/types").text,
      "switching back shows page 1's types")
check(bob.get("/app/use/harbour", follow_redirects=False).headers.get("set-cookie") is None,
      "you can't switch to someone else's page")

# 3. pages never reveal each other
p1, p2 = public.get("/annlee").text, public.get("/harbour").text
check("Harbour" not in p1 and "harbour" not in p1, "page 1 doesn't mention page 2")
check("Ann Lee" not in p2 and "annlee" not in p2 and "ann@example.com" not in p2, "page 2 doesn't mention page 1")

# 2. every calendar is busy on every page / 6. invites use the page's name and email
s2 = slots("/harbour/intro")
s1_before = slots("/annlee/intro")
check(s2 and s2[0] in s1_before, "the same time starts open on both pages")
emailer.OUTBOX.clear()
r = public.post("/harbour/intro", data={"start": s2[0], "length": "30", "name": "Cara", "email": "cara@client.com",
                                        "where_type": "video"})
check("Booked" in r.text, "booking on page 2 works")
m = next(m for m in store.held_meetings() if "cara@client.com" in [p["email"] for p in store.get_participants(m["id"])])
host = next(p for p in store.get_participants(m["id"]) if p["role"] == "invitee")
check(host["email"] == "ann@harbour.io", "the host invite goes to page 2's email")
check(m["profile_id"] == store.get_profile_by_handle("harbour")["id"] and m["book_path"] == "/harbour/intro",
      "the meeting remembers its page")
cara = [x for x in emailer.OUTBOX if x["to"] == "cara@client.com"]
check(cara and "Harbour Labs" in cara[0]["subject"] and all("Ann Lee" not in (x["body"] + x["subject"])
                                                             and "annlee" not in x["body"] and "ann@example.com" not in x["body"]
                                                             for x in cara),
      "the booker's invite shows page 2's name and never page 1's")
check(all(x.get("reply_to") == "ann@harbour.io" for x in cara),
      "replies to the booker's emails go to page 2's email")
check(all(not x.get("reply_to") for x in emailer.OUTBOX if x["to"] == "ann@harbour.io"),
      "the host's own copy has no reply-to")
accounts._busy_cache.clear()
check(s2[0] not in slots("/annlee/intro"), "a booking on page 2 takes that time off page 1")
check(s2[0] not in slots("/harbour/intro"), "and off page 2")
vote = public.get(f"/v/{next(p['token'] for p in store.get_participants(m['id']) if p['email'] == 'cara@client.com')}").text
check("annlee" not in vote and "Ann Lee" not in vote, "the vote page doesn't reveal page 1")

# the host sees every page's meetings on Home, and can cancel them
home = ann.get("/app").text
check("Cara" in home and "Page: Harbour Labs" in home, "Home lists meetings from every page, labelled")
bob.post(f"/app/meetings/{m['id']}/cancel")
check(store.get_meeting(m["id"])["status"] == "held", "another account can't cancel it")
ann.post(f"/app/meetings/{m['id']}/cancel")
check(store.get_meeting(m["id"])["status"] == "cancelled", "the host can cancel one booked on page 2")

# private links made on page 2 book page 2
ann.get("/app/use/harbour")
ann.post("/app/links", data={"minutes": "30", "title": "Catch-up", "mode": "always", "name": "harbour-catchup"})
lk = public.get("/b/harbour-catchup").text
check("Harbour Labs" in lk and "Ann Lee" not in lk, "a private link made on page 2 books as page 2")

# changing a page's email only takes over once confirmed
pid = store.get_profile_by_handle("harbour")["id"]
emailer.OUTBOX.clear()
ann.post(f"/app/pages/{pid}/edit", data={"name": "Harbour Labs", "email": "team@harbour.io"})
prof = store.get_profile(pid)
check(prof["email"] == "ann@harbour.io" and accounts.is_live(prof), "a new email doesn't take over yet; the page stays live")
public.post(confirm_link())
check(store.get_profile(pid)["email"] == "team@harbour.io", "it takes over once confirmed")

# resend is limited
for _ in range(4):
    ann.post(f"/app/pages/{pid}/resend")
check("3 emails this hour" in ann.post(f"/app/pages/{pid}/resend", follow_redirects=True).text,
      "at most 3 confirm emails per page per hour")

# your sign-in email needs no confirm
r = ann.post("/app/pages/new", data={"name": "Ann Coaching", "handle": "ann-coach", "email": "ann@example.com"})
check(accounts.is_live(store.get_profile_by_handle("ann-coach")), "using your sign-in email goes live straight away")

# removing a page: link stops, booked meetings carry on, link stays reserved
s = slots("/ann-coach/intro")
public.post("/ann-coach/intro", data={"start": s[0], "length": "30", "name": "Dev", "email": "dev@x.com", "where_type": "video"})
md = next(m for m in store.held_meetings() if "dev@x.com" in [p["email"] for p in store.get_participants(m["id"])])
coach = store.get_profile_by_handle("ann-coach")["id"]
ann.post(f"/app/pages/{coach}/remove")
check(public.get("/ann-coach").status_code == 404 and not slots("/ann-coach/intro"), "a removed page stops taking bookings")
check(store.get_meeting(md["id"])["status"] == "held", "meetings already booked on it carry on")
check(bob.post("/app/pages/new", data={"name": "Z", "handle": "ann-coach", "email": "z@z.io"}).text.count("taken") > 0,
      "its link can't be taken by someone else")

# at most 10 pages per account
for i in range(12):
    bob.post("/app/pages/new", data={"name": f"P{i}", "handle": f"bob-page-{i}", "email": f"p{i}@bob.io"})
check(len(store.list_profiles(bob_u["id"])) == store.MAX_PROFILES, "at most 10 extra pages per account")

# another account's pages are untouched by all of the above
check("Harbour" not in bob.get("/app/pages").text and "annlee" not in bob.get("/app").text,
      "accounts never see each other's pages")

home = ann.get("/app").text
check(all(h in home for h in ("/annlee", "/harbour", "/annlee/intro", "/harbour/review", "Add a booking page")),
      "Home shows every page's link and its own meeting types together")
check("/ann-coach" not in home, "removed pages aren't listed")
check("Your meeting types" not in home and home.count("Website code") >= 3,
      "Home doesn't repeat one page's types in a side box; each type has its website code")

fav = public.get("/favicon.ico")
check(fav.status_code == 200 and "svg" in fav.headers["content-type"], "the site has an icon (no 404 on /favicon.ico)")

print("\nALL PAGE CHECKS PASSED")
