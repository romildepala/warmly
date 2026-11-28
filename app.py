"""Warmly - 1:1 MVP.

Run:  uvicorn app:app --reload
Then open http://localhost:8000

Email defaults to dev console (printed + captured). To send for real, set
EMAIL_BACKEND=gmail with GMAIL_USER and GMAIL_APP_PASSWORD.
"""
import html
import os
import uuid
from datetime import datetime, timedelta

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import gate
import store
from emailer import DevConsoleSender, GmailSmtpSender
from ics import build_ics
from meet_maps import VIDEO, PLACE, FREETEXT, resolve_where

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")
ORGANIZER_EMAIL = os.getenv("ORGANIZER_EMAIL", "warmly@example.com")

if os.getenv("EMAIL_BACKEND") == "gmail":
    SENDER = GmailSmtpSender(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"])
else:
    SENDER = DevConsoleSender()

app = FastAPI()
store.init_db()

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
 body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:460px;margin:6vh auto;padding:0 20px;color:#1d1d1b;line-height:1.5}}
 h1{{font-size:20px;font-weight:600;margin:0 0 4px}} p{{margin:.4em 0}}
 .muted{{color:#777;font-size:14px}} label{{display:block;font-size:13px;color:#555;margin:14px 0 4px}}
 input,select{{width:100%;font-size:15px;padding:9px;border:1px solid #ccc;border-radius:8px;box-sizing:border-box}}
 .opts{{display:flex;gap:8px;margin:6px 0}}
 .opt{{flex:1;text-align:center;padding:11px 6px;border:1px solid #bbb;border-radius:8px;font-size:15px;background:#fff;cursor:pointer;text-decoration:none;color:#1d1d1b}}
 .opt.sel{{background:#E1F5EE;border-color:#1D9E75;color:#085041}}
 button.primary{{width:100%;margin-top:18px;padding:11px;border:none;border-radius:8px;background:#1d1d1b;color:#fff;font-size:15px;cursor:pointer}}
 form.inline{{flex:1;margin:0}} form.inline button{{width:100%;cursor:pointer}}
 .card{{border:1px solid #eee;border-radius:12px;padding:16px;margin-top:14px}}
</style>
{body}"""


def render(title, body):
    return HTMLResponse(PAGE.format(title=html.escape(title), body=body))


# ---------- intake ----------
@app.get("/", response_class=HTMLResponse)
def home():
    body = """
    <h1>Check if you should meet</h1>
    <p class=muted>We ask them privately and only tell you both the outcome.</p>
    <form method=post action="/meetings">
      <label>Your email</label><input name=initiator_email type=email required>
      <label>Your honest preference</label>
      <select name=initiator_vote>
        <option value=yes>Yes</option>
        <option value=dont_mind>Don't mind</option>
        <option value=no>No</option>
      </select>
      <label>Their email</label><input name=invitee_email type=email required>
      <label>What</label><input name=title placeholder="Coffee" required>
      <label>When</label><input name=start type=datetime-local required>
      <label>Length (minutes)</label><input name=duration type=number value=30 min=5>
      <label>Where</label>
      <select name=where_type>
        <option value=video>Video (Google Meet)</option>
        <option value=place>A place (Google Maps)</option>
        <option value=freetext>Type it myself (e.g. my house)</option>
      </select>
      <label>Place or note <span class=muted>(leave blank for video)</span></label>
      <input name=where_text placeholder="Blue Bottle, Mint St / my house">
      <button class=primary type=submit>Send to both</button>
    </form>"""
    return render("Warmly", body)


def new_meeting(*, initiator_email, initiator_vote, invitee_email, title, start_dt,
                duration, where_type, where_text):
    """Create a Warmly meeting, send both invites, and apply the gate."""
    end_dt = start_dt + timedelta(minutes=duration)
    location, meet_url, maps_link = resolve_where(where_type, where_text.strip())
    mid = store.create_meeting(
        title=title, start_at=start_dt.isoformat(), end_at=end_dt.isoformat(),
        where_type=where_type, location=location, meet_url=meet_url, maps_link=maps_link,
        ics_uid=f"{uuid.uuid4().hex}@warmly", initiator_email=initiator_email,
        initiator_vote=initiator_vote if initiator_vote in gate.VALID else "yes",
        invitee_email=invitee_email,
    )
    send_invites(mid)
    apply_gate(mid)  # in case the initiator already chose 'no'
    return mid


@app.post("/meetings", response_class=HTMLResponse)
def create(initiator_email: str = Form(...), initiator_vote: str = Form("yes"),
           invitee_email: str = Form(...), title: str = Form(...),
           start: str = Form(...), duration: int = Form(30),
           where_type: str = Form(VIDEO), where_text: str = Form("")):
    start_dt = datetime.fromisoformat(start)            # MVP: treated as UTC
    new_meeting(initiator_email=initiator_email, initiator_vote=initiator_vote,
                invitee_email=invitee_email, title=title, start_dt=start_dt,
                duration=duration, where_type=where_type, where_text=where_text)

    body = f"""<h1>Sent</h1>
    <p>Invites went to <b>{html.escape(initiator_email)}</b> and <b>{html.escape(invitee_email)}</b>.</p>
    <p class=muted>Each can tap Yes / Don't mind / No anytime before it starts. It cancels the moment it can't go ahead, and once cancelled it stays cancelled.</p>
    <p><a href="/">Set up another</a></p>"""
    return render("Sent", body)


# ---------- voting ----------
@app.get("/v/{token}", response_class=HTMLResponse)
def vote_page(token: str, choice: str = ""):
    # GET never writes - safe against email link scanners.
    m, p = store.get_by_token(token)
    if not m:
        return render("Not found", "<h1>Link not found</h1>")
    current = choice if choice in gate.VALID else (p["vote"] or "")
    when = datetime.fromisoformat(m["start_at"]).strftime("%a %d %b, %H:%M")
    where_bits = ""
    if m["meet_url"]:
        where_bits = f'<p class=muted>Video · {html.escape(m["meet_url"])}</p>'
    elif m["maps_link"]:
        where_bits = f'<p class=muted>{html.escape(m["location"] or "")} · <a href="{html.escape(m["maps_link"])}">map</a></p>'
    elif m["location"]:
        where_bits = f'<p class=muted>{html.escape(m["location"])}</p>'

    if m["status"] == "cancelled":
        return render("Cancelled", f"""<h1>{html.escape(m['title'])}</h1>
            <p class=muted>{when}</p>{where_bits}
            <div class=card><p>This one's off — you've got the time back.</p>
            <p class=muted>Cancelled meetings don't reopen. Start a new one to try again.</p></div>""")

    def opt(val, label):
        sel = " sel" if current == val else ""
        return f'<form class="inline" method=post action="/v/{token}"><input type=hidden name=choice value="{val}"><button class="opt{sel}">{label}</button></form>'

    body = f"""<h1>{html.escape(m['title'])}</h1>
    <p class=muted>{when}</p>{where_bits}
    <p>Are you up for it?</p>
    <div class=opts>{opt('yes','Yes')}{opt('dont_mind',"Don't mind")}{opt('no','No')}</div>
    <p class=muted>Private — they'll never see your answer, only whether it's on.
    You can change this anytime before it starts.</p>
    <div class=card><p class=muted>It's confirmed if at least one of you is keen and neither says no.
    No reply counts as yes. You'll get a nudge 1 day and 2 hours before.</p></div>"""
    return render(m["title"], body)


@app.post("/v/{token}")
def cast_vote(token: str, choice: str = Form(...)):
    m, p = store.get_by_token(token)
    if not m:
        return render("Not found", "<h1>Link not found</h1>")
    if m["status"] != "cancelled" and choice in gate.VALID:
        store.set_vote(p["id"], choice)
        apply_gate(m["id"])
    return RedirectResponse(f"/v/{token}?choice={choice}", status_code=303)


# ---------- engine ----------
def apply_gate(mid):
    m = store.get_meeting(mid)
    if m["status"] == "cancelled":
        return  # sticky: once cancelled, stays cancelled
    parts = store.get_participants(mid)
    if gate.evaluate([p["vote"] for p in parts]) == gate.CANCEL:
        store.set_status(mid, "cancelled", bump_sequence=True, mark_cancel_sent=True)
        send_cancel(mid)


def _invite_body(m, token):
    base = f"{BASE_URL}/v/{token}"
    where = m["meet_url"] or (m["maps_link"] and f"{m['location']} ({m['maps_link']})") or m["location"] or ""
    return (
        f"{m['title']}\n{datetime.fromisoformat(m['start_at']).strftime('%a %d %b, %H:%M')}\n"
        f"{where}\n\n"
        f"Up for it?\n"
        f"  Yes         {base}?choice=yes\n"
        f"  Don't mind  {base}?choice=dont_mind\n"
        f"  No          {base}?choice=no\n\n"
        f"Private — only the outcome is shared. What's this? {base}\n"
    )


def send_invites(mid):
    m = store.get_meeting(mid)
    parts = store.get_participants(mid)
    emails = [p["email"] for p in parts]
    for p in parts:
        ics = build_ics(method="REQUEST", uid=m["ics_uid"], sequence=m["sequence"],
                        start=datetime.fromisoformat(m["start_at"]),
                        end=datetime.fromisoformat(m["end_at"]),
                        summary=m["title"], location=m["location"] or "",
                        description=_invite_body(m, p["token"]),
                        organizer_email=ORGANIZER_EMAIL, attendee_emails=emails)
        SENDER.send(p["email"], f"{m['title']} — you in?", _invite_body(m, p["token"]),
                    ics=ics, ics_method="REQUEST")


def send_cancel(mid):
    m = store.get_meeting(mid)
    parts = store.get_participants(mid)
    emails = [p["email"] for p in parts]
    ics = build_ics(method="CANCEL", uid=m["ics_uid"], sequence=m["sequence"],
                    start=datetime.fromisoformat(m["start_at"]),
                    end=datetime.fromisoformat(m["end_at"]),
                    summary=m["title"], location=m["location"] or "",
                    description="Cancelled.", organizer_email=ORGANIZER_EMAIL,
                    attendee_emails=emails)
    # identical body to both - the blameless cancel
    body = f"{m['title']} — cancelled.\nThis one's off. You've got the time back."
    for p in parts:
        SENDER.send(p["email"], f"{m['title']} — cancelled", body, ics=ics, ics_method="CANCEL")


# ---------- reminders (run from cron) ----------
@app.post("/tasks/reminders")
def run_reminders():
    from reminders import sweep
    return {"sent": sweep(SENDER, BASE_URL)}


# ---------- merged calendar feed (calmerge) ----------
# Subscribe to BASE_URL/cal/<CALMERGE_FEED_TOKEN>.ics in Google Calendar
# ("Other calendars" > "+" > "From URL") to see every calendar in one place.
@app.get("/cal/{token}.ics")
def merged_calendar(token: str):
    import hmac
    import time as _time
    from pathlib import Path

    from fastapi.responses import Response

    from calmerge import core as calcore

    expected = os.getenv("CALMERGE_FEED_TOKEN", "")
    if not expected or not hmac.compare_digest(token, expected):
        return Response("Not found", status_code=404)
    feed = calcore.OUT_DIR / "merged.ics"
    max_age = int(os.getenv("CALMERGE_MAX_AGE_MIN", "30")) * 60
    stale = not feed.exists() or (_time.time() - feed.stat().st_mtime) > max_age
    if stale and Path(calcore.DEFAULT_CONFIG).exists():
        try:
            calcore.sync(calcore.load_config())
        except Exception as e:  # serve the last good copy if a refresh fails
            print(f"calmerge refresh failed: {e}")
    if not feed.exists():
        return Response("Calendar not built yet - run: python -m calmerge sync", status_code=503)
    return Response(feed.read_text(), media_type="text/calendar; charset=utf-8")


# ---------- the two calendar views ----------
#   /me/<CALMERGE_FEED_TOKEN>   private: every calendar merged, with details
#   /book                       public: only free slots, anyone can book one
def _cal_settings():
    from pathlib import Path
    from calmerge import core as calcore
    if not Path(calcore.DEFAULT_CONFIG).exists():
        return None
    return calcore.load_config()


def _all_busy():
    """Every calendar, plus Warmly meetings that are still on."""
    from datetime import timezone as tz
    from calmerge import core as calcore
    from calmerge.model import Busy
    blocks = list(calcore.fresh_blocks())
    for m in store.held_meetings():
        blocks.append(Busy(datetime.fromisoformat(m["start_at"]).replace(tzinfo=tz.utc),
                           datetime.fromisoformat(m["end_at"]).replace(tzinfo=tz.utc),
                           "Warmly", m["title"]))
    return blocks


@app.get("/me/{token}", response_class=HTMLResponse)
def private_view(token: str, days: int = 14):
    import hmac
    from datetime import timezone as tz
    from zoneinfo import ZoneInfo
    from fastapi.responses import Response
    expected = os.getenv("CALMERGE_FEED_TOKEN", "")
    if not expected or not hmac.compare_digest(token, expected):
        return Response("Not found", status_code=404)
    cfg = _cal_settings() or {"settings": {}}
    zone = ZoneInfo(cfg["settings"].get("timezone", "Europe/London"))
    now = datetime.now(tz.utc)
    blocks = [b for b in _all_busy() if b.end > now and b.start < now + timedelta(days=days)]
    blocks.sort(key=lambda b: b.start)
    sources = sorted({b.source for b in blocks})
    palette = ["#1D9E75", "#3B6FD8", "#C2571A", "#8A4FBF", "#B0306A", "#5C7A1E"]
    colour = {s: palette[i % len(palette)] for i, s in enumerate(sources)}
    rows, last_day = [], None
    for b in blocks:
        s, e = b.start.astimezone(zone), b.end.astimezone(zone)
        day = s.strftime("%A %d %B")
        if day != last_day:
            rows.append(f"<h2 style='font-size:15px;margin:22px 0 6px'>{day}</h2>")
            last_day = day
        guess = " <span class=muted>(guess)</span>" if b.inferred else ""
        rows.append(
            f"<div class=card style='margin-top:6px;padding:10px 12px;border-left:4px solid {colour[b.source]}'>"
            f"<b>{s:%H:%M}–{e:%H:%M}</b> {html.escape(b.title or 'Busy')}{guess}"
            f"<div class=muted>{html.escape(b.source)}</div></div>")
    legend = " ".join(f"<span style='color:{colour[s]}'>●</span> {html.escape(s)}" for s in sources)
    status = ""
    try:
        import json as _json
        from calmerge import core as calcore
        rep = _json.loads((calcore.OUT_DIR / "last_sync.json").read_text())
        bad = [c["name"] for c in rep["calendars"] if c["status"] == "error"]
        status = f"<p class=muted>Last updated {rep['synced_at'][:16].replace('T', ' ')} UTC"
        status += (f" · <b style='color:#B0306A'>couldn't read: {html.escape(', '.join(bad))}</b>" if bad else "") + "</p>"
    except Exception:
        pass
    body = (f"<h1>All my calendars</h1><p class=muted>Next {days} days · {legend}</p>{status}"
            + ("".join(rows) or "<p>Nothing booked.</p>")
            + "" + _booking_links_html())
    return render("All my calendars", body)


def _booking_links_html():
    pages, _ = _booking_pages()
    if not pages:
        return ""
    items = "".join(f"<li><a href='/book/{html.escape(sl)}'>/book/{html.escape(sl)}</a> "
                    f"<span class=muted>invites go to {html.escape(p['owner_email'])}</span></li>"
                    for sl, p in pages.items())
    return f"<h2 style='font-size:15px;margin:28px 0 6px'>My booking links</h2><ul>{items}</ul>"


def _booking_pages():
    """Booking pages from calendars.toml. Each [[booking_page]] gets its own link
    (/book/<slug>) and sends invites to its own email; settings not given on a
    page come from [booking]. Free time is always checked across ALL calendars."""
    cfg = _cal_settings()
    if not cfg:
        return {}, {}
    defaults = cfg.get("booking", {})
    if defaults.get("enabled", True) is False:
        return {}, cfg["settings"]
    pages = {}
    for pg in cfg.get("booking_page", []):
        merged = {**defaults, **pg}
        if merged.get("enabled", True) and merged.get("slug") and merged.get("owner_email"):
            pages[merged["slug"]] = merged
    if not pages and defaults.get("owner_email"):  # older single-page setup
        pages["me"] = {**defaults, "slug": "me"}
    return pages, cfg["settings"]


def _closed():
    return render("Booking", "<h1>This booking link isn't open</h1>")


@app.get("/book", response_class=HTMLResponse)
def booking_root():
    # Deliberately no list of pages: each link is shared on its own, so people
    # booking via one email never see the others.
    pages, _ = _booking_pages()
    if len(pages) == 1:
        return RedirectResponse(f"/book/{next(iter(pages))}", status_code=303)
    return _closed()


@app.get("/book/{slug}", response_class=HTMLResponse)
def booking_page(slug: str, len: int = 0):
    from datetime import timezone as tz
    from zoneinfo import ZoneInfo
    from calmerge import core as calcore
    pages, settings = _booking_pages()
    booking = pages.get(slug)
    if not booking:
        return _closed()
    lengths = booking.get("lengths", [30])
    length = len if len in lengths else lengths[0]
    zone = ZoneInfo(settings.get("timezone", "Europe/London"))
    slots = calcore.bookable_slots(_all_busy(), datetime.now(tz.utc), booking, settings, length)
    who = html.escape(booking.get("owner_name", "me"))
    intro = html.escape(booking.get("intro", ""))
    picker = " ".join(
        f"<a class='opt{' sel' if L == length else ''}' href='/book/{slug}?len={L}'>{L} min</a>"
        for L in lengths)
    days, out = {}, []
    for t in slots:
        days.setdefault(t.astimezone(zone).strftime("%A %d %B"), []).append(t)
    for day, ts in days.items():
        btns = "".join(
            f"<a class=opt style='flex:0 0 auto;padding:8px 12px' "
            f"href='/book/{slug}/slot?start={t.strftime('%Y-%m-%dT%H:%MZ')}&len={length}'>"
            f"{t.astimezone(zone):%H:%M}</a>" for t in ts)
        out.append(f"<h2 style='font-size:15px;margin:20px 0 6px'>{day}</h2>"
                   f"<div class=opts style='flex-wrap:wrap'>{btns}</div>")
    body = (f"<h1>Book time with {who}</h1>"
            + (f"<p>{intro}</p>" if intro else "")
            + f"<p class=muted>Times shown in {html.escape(str(zone))}.</p>"
            f"<div class=opts>{picker}</div>"
            + ("".join(out) or "<p>No free times in the next couple of weeks.</p>"))
    return render(f"Book {who}", body)


@app.get("/book/{slug}/slot", response_class=HTMLResponse)
def booking_form(slug: str, start: str, len: int = 30):
    from zoneinfo import ZoneInfo
    pages, settings = _booking_pages()
    booking = pages.get(slug)
    if not booking:
        return _closed()
    zone = ZoneInfo(settings.get("timezone", "Europe/London"))
    t = datetime.fromisoformat(start.replace("Z", "+00:00"))
    keen = ""
    if booking.get("ask_booker_keenness", True):
        keen = """<label>How keen are you? <span class=muted>(private)</span></label>
      <select name=vote><option value=yes>Keen</option>
      <option value=dont_mind>Happy either way</option></select>"""
    body = f"""<h1>{t.astimezone(zone):%A %d %B, %H:%M}</h1>
    <p class=muted>{len} minutes · with {html.escape(booking.get('owner_name', 'me'))}</p>
    <form method=post action="/book/{slug}">
      <input type=hidden name=start value="{html.escape(start)}"><input type=hidden name=length value="{len}">
      <label>Your name</label><input name=name required>
      <label>Your email</label><input name=email type=email required>
      <label>What's it about?</label><input name=title placeholder="Intro call" required>
      <label>Where</label>
      <select name=where_type><option value=video>Video (Google Meet)</option>
      <option value=place>A place</option><option value=freetext>Phone / other</option></select>
      <label>Place or details <span class=muted>(leave blank for video)</span></label>
      <input name=where_text>
      {keen}
      <button class=primary type=submit>Book it</button>
    </form>
    <p class=muted>You'll both get a calendar invite. Either of you can privately say
    you're not up for it, and it quietly cancels for both. Nobody sees who said what.</p>"""
    return render("Book", body)


@app.post("/book/{slug}", response_class=HTMLResponse)
def booking_submit(slug: str, start: str = Form(...), length: int = Form(30),
                   name: str = Form(...), email: str = Form(...), title: str = Form(...),
                   where_type: str = Form(VIDEO), where_text: str = Form(""),
                   vote: str = Form("yes")):
    from datetime import timezone as tz
    from calmerge import core as calcore
    pages, settings = _booking_pages()
    booking = pages.get(slug)
    if not booking:
        return _closed()
    t = datetime.fromisoformat(start.replace("Z", "+00:00"))
    if length not in booking.get("lengths", [30]):
        return render("Booking", "<h1>That length isn't available</h1>")
    # re-check against fresh calendars: the slot may have gone since the page loaded
    if t not in calcore.bookable_slots(_all_busy(), datetime.now(tz.utc), booking, settings, length):
        return render("Taken", f"<h1>Sorry, that time just went</h1><p><a href='/book/{slug}'>Pick another</a></p>")
    vote = vote if vote in ("yes", "dont_mind") else "yes"
    new_meeting(initiator_email=email, initiator_vote=vote,
                invitee_email=booking["owner_email"],
                title=f"{title} ({name})", start_dt=t.astimezone(tz.utc).replace(tzinfo=None),
                duration=length, where_type=where_type, where_text=where_text)
    return render("Booked", f"""<h1>Booked</h1>
      <p>Check {html.escape(email)} for the calendar invite.</p>
      <p class=muted>If either of you isn't up for it, it cancels quietly for both.</p>""")
