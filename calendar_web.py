"""Web pages for the calendar merge, kept separate from app.py so they can be
added to any copy of Warmly with two lines at the end of app.py:

    import calendar_web
    calendar_web.register(app, globals())

Pages:
  /cal/<CALMERGE_FEED_TOKEN>.ics   private: every calendar merged, for Google Calendar
  /me/<CALMERGE_FEED_TOKEN>        private: every calendar merged, as a web page
  /book/<slug>                     public: free times only; one link per email

A booking is instant. Both people then get a calendar invite and a
"Still keen to meet?" email with Yes / Don't mind / No (Warmly's private vote).
"""
import hmac
import html
import inspect
import json
import os
import time as _time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Form
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from calmerge import core as calcore
from calmerge.model import Busy


def _token_ok(token: str) -> bool:
    expected = os.getenv("CALMERGE_FEED_TOKEN", "")
    return bool(expected) and hmac.compare_digest(token, expected)


def _config():
    if not Path(calcore.DEFAULT_CONFIG).exists():
        return None
    return calcore.load_config()


def register(app, ctx: dict):
    """ctx is app.py's globals(): uses render, store, gate, resolve_where,
    build_ics, SENDER, BASE_URL, ORGANIZER_EMAIL, apply_gate."""
    render = ctx["render"]
    store = ctx["store"]

    # ------------------------------------------------------------ helpers
    def all_busy():
        """Every calendar, plus Warmly meetings that are still on."""
        blocks = list(calcore.fresh_blocks())
        for m in store.held_meetings():
            blocks.append(Busy(datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc),
                               datetime.fromisoformat(m["end_at"]).replace(tzinfo=timezone.utc),
                               "Warmly", m["title"]))
        return blocks

    def booking_pages():
        cfg = _config()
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
        if not pages and defaults.get("owner_email"):
            pages["me"] = {**defaults, "slug": "me"}
        return pages, cfg["settings"]

    def closed():
        return render("Booking", "<h1>This booking link isn't open</h1>")

    def create_booking(*, booker_name, booker_email, owner_email, owner_name, title,
                       start_utc, minutes, where_type, where_text, zone):
        location, meet_url, maps_link = ctx["resolve_where"](where_type, where_text.strip())
        end_utc = start_utc + timedelta(minutes=minutes)
        kw = dict(title=title, start_at=start_utc.replace(tzinfo=None).isoformat(),
                  end_at=end_utc.replace(tzinfo=None).isoformat(), where_type=where_type,
                  location=location, meet_url=meet_url, maps_link=maps_link,
                  ics_uid=f"{uuid.uuid4().hex}@warmly", initiator_email=booker_email,
                  initiator_vote=None,  # nobody has voted yet; silence counts as yes
                  invitee_email=owner_email)
        params = inspect.signature(store.create_meeting).parameters
        if "initiator_name" in params:
            kw["initiator_name"] = booker_name
        if "notes" in params:
            kw["notes"] = ""
        mid = store.create_meeting(**kw)
        send_still_keen(mid, names={booker_email: owner_name, owner_email: booker_name}, zone=zone)
        return mid

    def send_still_keen(mid, *, names, zone):
        """Calendar invite + 'Still keen to meet?' to both people."""
        m = store.get_meeting(mid)
        parts = store.get_participants(mid)
        emails = [p["email"] for p in parts]
        start = datetime.fromisoformat(m["start_at"])
        end = datetime.fromisoformat(m["end_at"])
        when = start.replace(tzinfo=timezone.utc).astimezone(zone).strftime("%a %d %b, %H:%M")
        where = m["meet_url"] or m["location"] or ""
        sender = ctx["SENDER"]
        can_html = "body_html" in inspect.signature(sender.send).parameters
        for p in parts:
            other = names.get(p["email"], "them")
            base = f"{ctx['BASE_URL']}/v/{p['token']}"
            text = (f"{m['title']} with {other}\n{when} ({zone})\n{where}\n\n"
                    f"Still keen to meet?\n"
                    f"  Yes         {base}?choice=yes\n"
                    f"  Don't mind  {base}?choice=dont_mind\n"
                    f"  No          {base}?choice=no\n\n"
                    f"Private: {other} never sees your answer, only whether it's on.\n"
                    f"No reply counts as yes. If either of you says no, it quietly cancels for both.\n")
            ics = ctx["build_ics"](method="REQUEST", uid=m["ics_uid"], sequence=m["sequence"],
                                   start=start, end=end, summary=f"{m['title']} ({other})",
                                   location=where, description=text,
                                   organizer_email=ctx["ORGANIZER_EMAIL"], attendee_emails=emails)
            kwargs = dict(ics=ics, ics_method="REQUEST")
            if can_html:
                lnk = "color:#1D9E75;font-weight:600;text-decoration:none;margin-right:18px"
                kwargs["body_html"] = (
                    "<div style='font-family:system-ui,sans-serif;font-size:15px;line-height:1.6;color:#1d1d1b'>"
                    f"<p style='margin:0'><b>{html.escape(m['title'])}</b> with {html.escape(other)}</p>"
                    f"<p style='margin:0;color:#555'>{html.escape(when)}</p>"
                    f"<p style='margin:0 0 18px;color:#555'>{html.escape(where)}</p>"
                    "<p style='margin:0 0 8px'><b>Still keen to meet?</b></p>"
                    f"<p><a style='{lnk}' href='{html.escape(base)}?choice=yes'>Yes</a>"
                    f"<a style='{lnk}' href='{html.escape(base)}?choice=dont_mind'>Don&rsquo;t mind</a>"
                    f"<a style='{lnk}' href='{html.escape(base)}?choice=no'>No</a></p>"
                    f"<p style='color:#777;font-size:13px'>Private: {html.escape(other)} never sees your answer, "
                    "only whether it&rsquo;s on. No reply counts as yes. If either of you says no, "
                    "it quietly cancels for both.</p></div>")
            sender.send(p["email"], f"{m['title']} with {other}: still keen to meet?", text, **kwargs)

    def links_html():
        pages, _ = booking_pages()
        if not pages:
            return ""
        items = "".join(f"<li><a href='/book/{html.escape(sl)}'>/book/{html.escape(sl)}</a> "
                        f"<span class=muted>invites go to {html.escape(p['owner_email'])}</span></li>"
                        for sl, p in pages.items())
        return f"<h2 style='font-size:15px;margin:28px 0 6px'>My booking links</h2><ul>{items}</ul>"

    # ------------------------------------------------------------ private
    @app.get("/cal/{token}.ics")
    def merged_calendar(token: str):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        calcore.fresh_blocks()  # refreshes out/ if stale
        feed = calcore.OUT_DIR / "merged.ics"
        if not feed.exists():
            return Response("Calendar not built yet - run: python -m calmerge sync", status_code=503)
        return Response(feed.read_text(), media_type="text/calendar; charset=utf-8")

    @app.get("/me/{token}", response_class=HTMLResponse)
    def private_view(token: str, days: int = 14):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        cfg = _config() or {"settings": {}}
        zone = ZoneInfo(cfg["settings"].get("timezone", "Europe/London"))
        now = datetime.now(timezone.utc)
        blocks = sorted((b for b in all_busy() if b.end > now and b.start < now + timedelta(days=days)),
                        key=lambda b: b.start)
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
            rep = json.loads((calcore.OUT_DIR / "last_sync.json").read_text())
            bad = [c["name"] for c in rep["calendars"] if c["status"] == "error"]
            status = f"<p class=muted>Last updated {rep['synced_at'][:16].replace('T', ' ')} UTC"
            status += (f" · <b style='color:#B0306A'>couldn't read: {html.escape(', '.join(bad))}</b>"
                       if bad else "") + "</p>"
        except Exception:
            pass
        body = (f"<h1>All my calendars</h1><p class=muted>Next {days} days · {legend}</p>{status}"
                + ("".join(rows) or "<p>Nothing booked.</p>") + links_html())
        return render("All my calendars", body)

    # ------------------------------------------------------------ public booking
    @app.get("/book", response_class=HTMLResponse)
    def booking_root():
        # No list of pages: each link is shared on its own.
        pages, _ = booking_pages()
        if len(pages) == 1:
            return RedirectResponse(f"/book/{next(iter(pages))}", status_code=303)
        return closed()

    @app.get("/book/{slug}", response_class=HTMLResponse)
    def booking_page(slug: str, len: int = 0):
        pages, settings = booking_pages()
        booking = pages.get(slug)
        if not booking:
            return closed()
        lengths = booking.get("lengths", [30])
        length = len if len in lengths else lengths[0]
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        slots = calcore.bookable_slots(all_busy(), datetime.now(timezone.utc), booking, settings, length)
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
        pages, settings = booking_pages()
        booking = pages.get(slug)
        if not booking:
            return closed()
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        t = datetime.fromisoformat(start.replace("Z", "+00:00"))
        body = f"""<h1>{t.astimezone(zone):%A %d %B, %H:%M}</h1>
        <p class=muted>{len} minutes · with {html.escape(booking.get('owner_name', 'me'))}</p>
        <form method=post action="/book/{html.escape(slug)}">
          <input type=hidden name=start value="{html.escape(start)}"><input type=hidden name=length value="{len}">
          <label>Your name</label><input name=name required>
          <label>Your email</label><input name=email type=email required>
          <label>What's it about?</label><input name=title placeholder="Intro call" required>
          <label>Where</label>
          <select name=where_type><option value=video>Video (Google Meet)</option>
          <option value=place>A place</option><option value=freetext>Phone / other</option></select>
          <label>Place or details <span class=muted>(leave blank for video)</span></label>
          <input name=where_text>
          <button class=primary type=submit>Book it</button>
        </form>
        <p class=muted>It's booked straight away and you'll both get a calendar invite.</p>"""
        return render("Book", body)

    @app.post("/book/{slug}", response_class=HTMLResponse)
    def booking_submit(slug: str, start: str = Form(...), length: int = Form(30),
                       name: str = Form(...), email: str = Form(...), title: str = Form(...),
                       where_type: str = Form("video"), where_text: str = Form("")):
        pages, settings = booking_pages()
        booking = pages.get(slug)
        if not booking:
            return closed()
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        t = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone.utc)
        if length not in booking.get("lengths", [30]):
            return render("Booking", "<h1>That length isn't available</h1>")
        # re-check against fresh calendars: the time may have gone since the page loaded
        if t not in calcore.bookable_slots(all_busy(), datetime.now(timezone.utc), booking, settings, length):
            return render("Taken", f"<h1>Sorry, that time just went</h1>"
                                   f"<p><a href='/book/{html.escape(slug)}'>Pick another</a></p>")
        create_booking(booker_name=name.strip(), booker_email=email.strip(),
                       owner_email=booking["owner_email"], owner_name=booking.get("owner_name", "me"),
                       title=title.strip(), start_utc=t, minutes=length,
                       where_type=where_type, where_text=where_text, zone=zone)
        return render("Booked", f"""<h1>Booked</h1>
          <p>It's in. Check {html.escape(email)} for the calendar invite.</p>""")
