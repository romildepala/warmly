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

import calendar_ui as ui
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
    store = ctx["store"]

    # ------------------------------------------------------------ helpers
    def all_busy():
        """Every calendar, plus Warmly meetings that are still on."""
        blocks = list(calcore.fresh_blocks())
        # A cancelled Warmly meeting can linger in the calendar copies for a
        # while (calendars refresh slowly), so drop those copies straight away.
        gone = set()
        for m in store.cancelled_meetings():
            gone.add((datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc),
                      datetime.fromisoformat(m["end_at"]).replace(tzinfo=timezone.utc),
                      m["title"].strip().lower()))
        if gone:
            blocks = [b for b in blocks
                      if not any(b.start == s and b.end == e and t and t in (b.title or "").lower()
                                 for s, e, t in gone)]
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
        return HTMLResponse(ui.message_page("Booking", "This booking link isn't open",
                                            "Check the link you were sent."), status_code=404)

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

    # ------------------------------------------------------------ front page
    # The explainer takes over "/", and the "set up a meeting" form moves to /new.
    old_home = None
    for r in list(app.router.routes):
        if getattr(r, "path", None) == "/" and "GET" in getattr(r, "methods", set()):
            old_home = r.endpoint
            app.router.routes.remove(r)
    if old_home is not None:
        app.add_api_route("/new", old_home, methods=["GET"], response_class=HTMLResponse)

    @app.get("/", response_class=HTMLResponse)
    def landing():
        return HTMLResponse(ui.landing_page())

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
        palette = ["#0b63f6", "#16a34a", "#ea580c", "#7c3aed", "#db2777", "#0891b2"]
        colour = {s: palette[i % len(palette)] for i, s in enumerate(sources)}
        groups = {}
        for b in blocks:
            s, e = b.start.astimezone(zone), b.end.astimezone(zone)
            groups.setdefault(s.strftime("%A %d %B"), []).append(
                (f"{s:%H:%M}–{e:%H:%M}", b.title or "Busy", b.source, colour[b.source], b.inferred))
        status = ""
        try:
            rep = json.loads((calcore.OUT_DIR / "last_sync.json").read_text())
            bad = [c["name"] for c in rep["calendars"] if c["status"] == "error"]
            status = (f"<p style='color:var(--muted);font-size:13px;margin:0'>Last updated "
                      f"{rep['synced_at'][:16].replace('T', ' ')} UTC")
            status += (f" · <span class=warn>couldn't read: {html.escape(', '.join(bad))}</span>"
                       if bad else "") + "</p>"
        except Exception:
            pass
        pages, _ = booking_pages()
        return HTMLResponse(ui.agenda_page(
            days=days, legend=[(s, colour[s]) for s in sources], status_html=status,
            groups=list(groups.items()), links=[(sl, p["owner_email"]) for sl, p in pages.items()]))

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
        by_day = {}
        for t in slots:
            local = t.astimezone(zone)
            by_day.setdefault(local.strftime("%Y-%m-%d"), []).append(
                [local.strftime("%H:%M"),
                 f"/book/{slug}/slot?start={t.strftime('%Y-%m-%dT%H:%MZ')}&len={length}"])
        return HTMLResponse(ui.pick_page(
            slug=slug, owner=booking.get("owner_name", "me"), intro=booking.get("intro", ""),
            zone=str(zone), lengths=lengths, length=length, slots_by_day=by_day))

    @app.get("/book/{slug}/slot", response_class=HTMLResponse)
    def booking_form(slug: str, start: str, len: int = 30):
        pages, settings = booking_pages()
        booking = pages.get(slug)
        if not booking:
            return closed()
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        try:
            t = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(zone)
        except ValueError:
            return closed()
        when = f"{t:%H:%M}–{t + timedelta(minutes=len):%H:%M}, {t:%A %d %B %Y}"
        return HTMLResponse(ui.form_page(
            slug=slug, owner=booking.get("owner_name", "me"), intro=booking.get("intro", ""),
            zone=str(zone), length=len, start=start, when=when))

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
        back = f"/book/{slug}"
        if length not in booking.get("lengths", [30]):
            return HTMLResponse(ui.message_page("Booking", "That length isn't available",
                                                "Please pick another.", link=back, link_text="Back"))
        # re-check against fresh calendars: the time may have gone since the page loaded
        if t not in calcore.bookable_slots(all_busy(), datetime.now(timezone.utc), booking, settings, length):
            return HTMLResponse(ui.message_page("Taken", "Sorry, that time just went",
                                                "Someone booked it a moment ago.",
                                                link=back, link_text="Pick another time"))
        owner = booking.get("owner_name", "me")
        mid = create_booking(booker_name=name.strip(), booker_email=email.strip(),
                             owner_email=booking["owner_email"], owner_name=owner,
                             title=title.strip(), start_utc=t, minutes=length,
                             where_type=where_type, where_text=where_text, zone=zone)
        m = store.get_meeting(mid)
        local = t.astimezone(zone)
        when = f"{local:%H:%M}–{local + timedelta(minutes=length):%H:%M}, {local:%A %d %B %Y}"
        summary = ui.done_summary(title=title.strip(), owner=owner, when=when, zone=str(zone),
                                  where=(m["meet_url"] or m["location"] or "Video call"))
        return HTMLResponse(ui.message_page(
            "Booked", "Booked",
            f"A calendar invite is on its way to {html.escape(email.strip())}.",
            ok=True, summary=summary + "<p class=note>You'll also get a short <b>Still keen to meet?</b> "
                                       "email. Your answer stays private.</p>"))
