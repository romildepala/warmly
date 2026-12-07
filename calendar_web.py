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
import re
import os
import time as _time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

import calendar_ui as ui
import design
from calmerge import core as calcore
from calmerge.model import Busy


def _token_ok(token: str) -> bool:
    expected = os.getenv("CALMERGE_FEED_TOKEN", "")
    return bool(expected) and hmac.compare_digest(token, expected)


def _config():
    if not Path(calcore.DEFAULT_CONFIG).exists():
        return None
    return calcore.load_config()


EMAIL_RE = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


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

    def _sender_for(m):
        s = ctx["SENDER"]
        return s.for_meeting(m) if hasattr(s, "for_meeting") else s

    def create_booking(*, booker_name, booker_email, owner_email, owner_name, title,
                       start_utc, minutes, where_type, where_text, zone, cancel_emails=True,
                       guests=(), booking=None):
        booking = booking or {}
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
        if "tz" in params:
            kw["tz"] = str(zone)
        if "cancel_emails" in params:
            kw["cancel_emails"] = 1 if cancel_emails else 0
        if "guests" in params:
            # the "at least N say yes" rule only applies to groups (3+ people), and N can't be more
            # than the people actually invited, or the meeting could never go ahead
            people = 2 + len(guests)
            quorum = 0  # you and the booker decide; guests' answers go to the host as totals
            kw.update(guests=list(guests), keen_check=1 if booking.get("keen_check", True) else 0,
                      quorum=quorum, book_path=booking.get("book_path", ""),
                      nudges=booking.get("nudges", "24,2"), profile_id=booking.get("profile_id", ""))
        mid = store.create_meeting(**kw)
        more = (f" and {len(guests)} other" + ("s" if len(guests) > 1 else "")) if guests else ""
        names = {booker_email: owner_name + more, owner_email: booker_name + more}
        for g in guests:
            names[g] = f"{owner_name} and {booker_name}"
        send_still_keen(mid, names=names, zone=zone)
        return mid

    def send_still_keen(mid, *, names, zone, moved_from=""):
        """Calendar invite + 'Still keen to meet?' to both people."""
        m = store.get_meeting(mid)
        parts = [p for p in store.get_participants(mid) if not p.get("dropped")]
        emails = [p["email"] for p in parts]
        start = datetime.fromisoformat(m["start_at"])
        end = datetime.fromisoformat(m["end_at"])
        when = start.replace(tzinfo=timezone.utc).astimezone(zone).strftime("%a %d %b, %H:%M")
        where = m["meet_url"] or m["location"] or ""
        sender = _sender_for(m)
        organizer = (ctx["SENDER"].organizer_for(m) if hasattr(ctx["SENDER"], "organizer_for")
                     else ctx["ORGANIZER_EMAIL"])
        can_html = "body_html" in inspect.signature(sender.send).parameters
        keen = bool(int(m.get("keen_check", 1) if m.get("keen_check") is not None else 1))
        rule = ctx["group_rule_text"](m) if "group_rule_text" in ctx else ""
        for p in parts:
            other = names.get(p["email"], "them")
            base = f"{ctx['BASE_URL']}/v/{p['token']}"
            move_ok = p["role"] == "initiator" and bool(m.get("book_path"))
            if not keen:
                text = (f"{m['title']} with {other}\n{when} ({zone})\n{where}\n\n"
                        f"You're booked. Need to cancel? {base}?choice=no\n")
                ics = ctx["build_ics"](method="REQUEST", uid=m["ics_uid"], sequence=m["sequence"],
                                       start=start, end=end, summary=f"{m['title']} ({other})",
                                       location=where, description=text,
                                       organizer_email=organizer, attendee_emails=emails)
                kwargs = dict(ics=ics, ics_method="REQUEST")
                if can_html:
                    kwargs["body_html"] = design.email_html(
                        heading="You’re booked",
                        details=(f"{m['title']} with {other}", [f"{when} ({zone})", where]),
                        buttons=[("Need to cancel?", f"{base}?choice=no", "ghost")],
                        after="Calendar invite attached", preheader=f"{m['title']} with {other}, {when}")
                try:
                    sender.send(p["email"], f"Booked: {m['title']} with {other}", text, **kwargs)
                except Exception as e:  # noqa: BLE001
                    print(f"[email] booking email for meeting {mid} failed: {e!r}"[:300], flush=True)
                continue
            text = ((f"Moved from {moved_from}.\n" if moved_from else "")
                    + f"{m['title']} with {other}\n{when} ({zone})\n{where}\n\n"
                    f"Still keen to meet?\n"
                    f"  Yes         {base}?choice=yes\n"
                    f"  Don't mind  {base}?choice=dont_mind\n"
                    f"  No          {base}?choice=no\n\n"
                    f"Private: {other} never {'see' if ' and ' in other else 'sees'} your answer, only whether it's on.\n"
                    f"{rule}\n" + (f"\nNeed another time? {base}/reschedule\n" if move_ok else ""))
            ics = ctx["build_ics"](method="REQUEST", uid=m["ics_uid"], sequence=m["sequence"],
                                   start=start, end=end, summary=f"{m['title']} ({other})",
                                   location=where, description=text,
                                   organizer_email=organizer, attendee_emails=emails)
            kwargs = dict(ics=ics, ics_method="REQUEST")
            if can_html:
                lnk = "color:#1D9E75;font-weight:600;text-decoration:none;margin-right:18px"
                kwargs["body_html"] = design.email_html(
                    heading="Moved to a new time" if moved_from else "Still keen to meet?",
                    intro=(f"<s>{html.escape(moved_from)}</s> &rarr; <b style='color:#0f6e56'>{html.escape(when)}</b>. "
                           "Still keen at the new time?") if moved_from else "",
                    details=(f"{m['title']} with {other}", [f"{when} ({zone})", where]),
                    buttons=[("Yes", f"{base}?choice=yes", "primary"),
                             ("Don\u2019t mind", f"{base}?choice=dont_mind", "ghost"),
                             ("No", f"{base}?choice=no", "ghost")],
                    note=f"Your answer is private: {html.escape(other)} never {'see' if ' and ' in other else 'sees'} it, only whether it&rsquo;s on. "
                         + html.escape(rule) + (f" <a href='{base}/reschedule' style='color:#6b6b66'>Need another time?</a>"
                                                if move_ok else ""),
                    after="Calendar invite attached", preheader=f"{m['title']} with {other}, {when}")
            try:
                sender.send(p["email"], (f"Moved: {m['title']} with {other}, still keen?" if moved_from else
                                         f"{m['title']} with {other}: still keen to meet?"), text, **kwargs)
            except Exception as e:  # noqa: BLE001  a saved booking must never show an error page
                print(f"[email] still-keen to meeting {mid} failed: {e!r}"[:300], flush=True)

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
            groups=list(groups.items()), links=[(sl, p["owner_email"]) for sl, p in pages.items()],
            portal=f"/me/{token}/links"))

    # ------------------------------------------------------------ flood limits
    # Limits are counted from the database, so they survive restarts.
    LIM = {
        "new_per_email_day": int(os.getenv("LIMIT_NEW_PER_EMAIL_DAY", "5")),
        "new_site_day": int(os.getenv("LIMIT_NEW_SITE_DAY", "200")),
        "book_per_email_week": int(os.getenv("LIMIT_BOOK_PER_EMAIL_WEEK", "2")),
        "book_per_link_day": int(os.getenv("LIMIT_BOOK_PER_LINK_DAY", "10")),
        "book_per_ip_hour": int(os.getenv("LIMIT_BOOK_PER_IP_HOUR", "20")),
    }
    ip_hits = {}

    def _ago(**kw):
        return (datetime.utcnow() - timedelta(**kw)).isoformat()

    def _ip(request):
        fwd = request.headers.get("x-forwarded-for", "")
        return fwd.split(",")[0].strip() or (request.client.host if request.client else "?")

    def booking_blocked(request, email, owner_email):
        """Return a reason (str) if this booking should be refused, else ''."""
        now = _time.monotonic()
        ip = _ip(request)
        hits = [t for t in ip_hits.get(ip, []) if now - t < 3600]
        if len(hits) >= LIM["book_per_ip_hour"]:
            return "Too many bookings from this connection. Please try again in an hour."
        if store.count_created_since(_ago(days=7), email=email, role="initiator") >= LIM["book_per_email_week"]:
            return "This email already has bookings this week. Reply to your invite if you need another time."
        if store.count_created_since(_ago(days=1), email=owner_email, role="invitee") >= LIM["book_per_link_day"]:
            return "This calendar is fully booked for today. Please try again tomorrow."
        hits.append(now)
        ip_hits[ip] = hits
        return ""

    # ------------------------------------------------- "set up a meeting" (/new)
    # Nothing goes to the other person until the organiser confirms from their
    # own inbox, so the site can't be used to email strangers.
    render, gate = ctx["render"], ctx["gate"]

    def send_confirm(mid):
        m = store.get_meeting(mid)
        org = next(p for p in store.get_participants(mid) if p["role"] == "initiator")
        other = next(p for p in store.get_participants(mid) if p["role"] == "invitee")
        link = f"{ctx['BASE_URL']}/confirm/{org['token']}"
        when = datetime.fromisoformat(m["start_at"]).strftime("%a %d %b, %H:%M")
        text = (f"Please confirm your Schrödinger's Meeting.\n\n{m['title']}\n{when}\n"
                f"With: {other['email']}\n\nConfirm and send: {link}\n\n"
                "Nothing is sent to them until you confirm. If this wasn't you, ignore this email.\n")
        body_html = design.email_html(
            heading="Confirm your meeting",
            details=(m["title"], [when, f"With: {other['email']}"]),
            buttons=[("Confirm and send", link, "primary")],
            note="Nothing is sent to them until you confirm. If this wasn&rsquo;t you, ignore this email.")
        snd = _sender_for(m)
        kw = {"body_html": body_html} if "body_html" in inspect.signature(snd.send).parameters else {}
        snd.send(org["email"], f"Confirm: {m['title']}", text, **kw)

    create_route = None
    for r in list(app.router.routes):
        if getattr(r, "path", None) == "/meetings" and "POST" in getattr(r, "methods", set()):
            create_route = r.endpoint
            app.router.routes.remove(r)

    if create_route is not None:
        @app.post("/meetings", response_class=HTMLResponse)
        def create_with_confirm(request: Request,
                                ft: str = Form(""), website: str = Form(""),
                                initiator_name: str = Form(""), initiator_email: str = Form(...),
                                initiator_vote: str = Form("yes"),
                                invitee_email: str = Form(...), title: str = Form(...),
                                start: str = Form(...), end: str = Form(...),
                                where_type: str = Form("video"), where_text: str = Form(""),
                                place_id: str = Form(""), notes: str = Form("")):
            back = "<p><a href=\"/new\">Back</a></p>"
            if website:
                return render("Bad request", "<h1>Bad request</h1>" + back)
            if "_verify_form_token" in ctx and not ctx["_verify_form_token"](ft):
                return render("Session expired", "<h1>Session expired</h1><p class=muted>Please reload the form and try again.</p>" + back)
            if "_check_rate_limit" in ctx and not ctx["_check_rate_limit"](_ip(request)):
                return render("Slow down", "<h1>Too many requests</h1><p class=muted>Please wait a few minutes and try again.</p>" + back)
            if initiator_email.strip().lower() == invitee_email.strip().lower():
                return render("Check the emails", "<h1>Two different emails needed</h1>" + back)
            if store.count_created_since(_ago(days=1), email=initiator_email) >= LIM["new_per_email_day"]:
                return render("Daily limit", "<h1>That's the limit for today</h1><p class=muted>Each email can set up "
                              f"{LIM['new_per_email_day']} meetings a day. Please try again tomorrow.</p>" + back)
            if store.count_created_since(_ago(days=1)) >= LIM["new_site_day"]:
                return render("Busy", "<h1>We're very busy today</h1><p class=muted>Please try again tomorrow.</p>" + back)
            try:
                start_dt, end_dt = datetime.fromisoformat(start), datetime.fromisoformat(end)
            except ValueError:
                return render("Check the times", "<h1>Please pick a date and time</h1>" + back)
            if end_dt <= start_dt:
                return render("Check the times", "<h1>End must be after start</h1>" + back)
            location, meet_url, maps_link = ctx["resolve_where"](where_type, where_text.strip(), place_id.strip() or None)
            mid = store.create_meeting(
                title=title, start_at=start_dt.isoformat(), end_at=end_dt.isoformat(),
                where_type=where_type, location=location, meet_url=meet_url, maps_link=maps_link,
                ics_uid=f"{uuid.uuid4().hex}@warmly", initiator_name=initiator_name.strip(),
                initiator_email=initiator_email.strip(),
                initiator_vote=initiator_vote if initiator_vote in gate.VALID else "yes",
                invitee_email=invitee_email.strip(), notes=notes.strip())
            store.set_status(mid, "pending")
            send_confirm(mid)
            return render("Check your email", f"""<h1>Check your email</h1>
                <p>We've sent a link to <b>{html.escape(initiator_email.strip())}</b>.</p>
                <p class=muted>Click <b>Confirm and send</b> in that email and the invite goes to
                {html.escape(invitee_email.strip())}. Nothing is sent to them until you do.</p>""")

    @app.get("/confirm/{token}", response_class=HTMLResponse)
    def confirm_page(token: str):
        # GET never sends anything (email link scanners open links too).
        m, p = store.get_by_token(token)
        if not m or p["role"] != "initiator":
            return render("Not found", "<h1>Link not found</h1>")
        if m["status"] != "pending":
            return render("Already sent", f"<h1>Already sent</h1><p class=muted>{html.escape(m['title'])} "
                          f"has been confirmed. <a href='/v/{token}'>See your answer</a></p>")
        when = datetime.fromisoformat(m["start_at"]).strftime("%a %d %b, %H:%M")
        return render("Confirm", f"""<h1>{html.escape(m['title'])}</h1><p class=muted>{when}</p>
            <form method=post action="/confirm/{token}"><button class=primary type=submit>Confirm and send</button></form>""")

    @app.post("/confirm/{token}")
    def confirm_send(token: str):
        m, p = store.get_by_token(token)
        if not m or p["role"] != "initiator":
            return render("Not found", "<h1>Link not found</h1>")
        if m["status"] == "pending":
            store.set_status(m["id"], "held")
            ctx["send_invites"](m["id"])
            ctx["apply_gate"](m["id"])
            return render("Sent", "<h1>Sent</h1><p>The invite is on its way to both of you.</p>"
                          "<p class=muted>Each of you can tap Yes / Don't mind / No anytime before it starts.</p>"
                          "<p><a href=\"/new\">Set up another</a></p>")
        return RedirectResponse(f"/confirm/{token}", status_code=303)

    # ------------------------------------------------------------ public booking
    # Two kinds of public link share the same pages:
    #   /book/<slug>  the standing link for one calendar (lengths from calendars.toml)
    #   /b/<code>     a link made in the private portal: one fixed length and title,
    #                 optionally once-only or expiring.
    # Add ?embed=1 to show it inside another website, and ?theme=mvrx for MVRX colours.
    THEMES = {"mvrx"}

    def _look(booking, embed="", theme="", move=""):
        th = theme if theme in THEMES else booking.get("theme", "")
        mv = move if re.fullmatch(r"[A-Za-z0-9_\-]{10,64}", move or "") else ""
        return {"embed": embed == "1", "theme": th if th in THEMES else "", "move": mv}

    def move_target(look, booking, base):
        """The meeting being moved, when the booker came back from "pick another time"."""
        if not look.get("move"):
            return None, None
        m, p = store.get_by_token(look["move"])
        if (not m or p["role"] != "initiator" or m["status"] == "cancelled" or m.get("book_path") != base
                or datetime.fromisoformat(m["start_at"]) <= datetime.utcnow()):
            return None, None
        return m, p

    def resolve(kind, key):
        """Returns (booking, settings, base_url, link) or None if closed.
        kind: 'book' (Romil's standing links), 'link' (/b/<code>), 'user' ((handle, slug))."""
        if kind == "user":
            return ctx["resolve_user"](*key) if "resolve_user" in ctx else None
        pages, settings = booking_pages()
        if kind == "book":
            booking = pages.get(key)
            return (booking, settings, f"/book/{key}", None) if booking else None
        link = store.get_link(key) or store.get_link(key.lower())
        if not store.link_open(link):
            return None
        if link.get("user_id"):
            r = ctx["resolve_user_link"](link) if "resolve_user_link" in ctx else None
            return (*r[:2], f"/b/{link['code']}", link) if r else None
        if link["slug"] not in pages:
            return None
        booking = {**pages[link["slug"]], "lengths": [int(link["minutes"])],
                   "title": link["title"]}
        return booking, settings, f"/b/{key}", link

    def closed_page(look=None):
        return HTMLResponse(ui.message_page("Booking", "This booking link isn't open",
                                            "It may have been used already, or expired. "
                                            "Check the link you were sent.", look=look), status_code=404)

    def show_pick(kind, key, length, embed, theme, move=""):
        r = resolve(kind, key)
        if not r:
            return closed_page(_look({}, embed, theme))
        booking, settings, base, _ = r
        look = _look(booking, embed, theme, move)
        if look["move"] and not move_target(look, booking, base)[0]:
            look["move"] = ""
        q = ui.look_query(look)
        lengths = booking.get("lengths", [30])
        length = length if length in lengths else lengths[0]
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        slots = calcore.bookable_slots(booking.get("_busy", all_busy)(), datetime.now(timezone.utc),
                                       booking, settings, length)
        by_day = {}
        for t in slots:
            local = t.astimezone(zone)
            by_day.setdefault(local.strftime("%Y-%m-%d"), []).append(
                [local.strftime("%H:%M"),
                 f"{base}/slot?start={t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%MZ')}&len={length}{q}"])
        return HTMLResponse(ui.pick_page(
            base=base, owner=booking.get("owner_name", "me"), intro=booking.get("intro", ""),
            zone=str(zone), lengths=lengths, length=length, slots_by_day=by_day,
            title=booking.get("title", ""), look=look, keen_note=keen_note(booking)))

    def do_move(m, p, t, length, booking, zone, look):
        """The booker moves their own meeting to a new time: same meeting, same people,
        fresh "still keen?" for everyone. The host just sees the new time."""
        old_local = datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc).astimezone(zone)
        store.move_meeting(m["id"], t.replace(tzinfo=None).isoformat(),
                           (t + timedelta(minutes=length)).replace(tzinfo=None).isoformat())
        parts = [x for x in store.get_participants(m["id"]) if not x.get("dropped")]
        owner = booking.get("owner_name", "me")
        booker = m.get("initiator_name") or p["email"].split("@")[0]
        n_guests = sum(1 for x in parts if x["role"] == "guest")
        more = (f" and {n_guests} other" + ("s" if n_guests > 1 else "")) if n_guests else ""
        names = {}
        for x in parts:
            names[x["email"]] = {"initiator": owner + more, "invitee": booker + more}.get(x["role"], f"{owner} and {booker}")
        send_still_keen(m["id"], names=names, zone=zone, moved_from=f"{old_local:%a %d %b, %H:%M}")
        local = t.astimezone(zone)
        when = f"{local:%a %d %b %Y}, {local:%H:%M} to {local + timedelta(minutes=length):%H:%M}"
        return HTMLResponse(ui.message_page(
            "Moved", "Moved to a new time",
            f"<s>{old_local:%a %d %b, %H:%M}</s> &rarr; <b>{html.escape(when)}</b>. "
            "Everyone gets the updated invite and a fresh &ldquo;Still keen?&rdquo;.", ok=True, look=look))

    def keen_note(booking):
        """The rule shown on the booking pages ('' = normal booking, no keen step)."""
        if not booking.get("keen_check", True):
            return ""
        q = 0
        if q:
            return (f"<b>Goes ahead if {q} are keen</b>After booking, everyone answers privately. "
                    f"It happens if at least {q} are still in. Nobody sees who said what.")
        return None  # the standard two-person wording

    def show_form(kind, key, start, length, embed, theme, move=""):
        r = resolve(kind, key)
        if not r:
            return closed_page(_look({}, embed, theme))
        booking, settings, base, _ = r
        look = _look(booking, embed, theme, move)
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        try:
            t = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(zone)
        except ValueError:
            return closed_page(look)
        when = f"{t:%a %d %b %Y}, {t:%H:%M} to {t + timedelta(minutes=length):%H:%M}"
        mm, mp = move_target(look, booking, base)
        if mm:  # moving an existing meeting: no form, just confirm the new time
            old = datetime.fromisoformat(mm["start_at"]).replace(tzinfo=timezone.utc).astimezone(zone)
            confirm = (f"<form method=post action='{html.escape(base)}' style='margin-top:18px'>"
                       f"<input type=hidden name=start value='{html.escape(start)}'>"
                       f"<input type=hidden name=length value='{length}'>"
                       f"<input type=hidden name=name value='{html.escape(mm.get('initiator_name') or 'Guest')}'>"
                       f"<input type=hidden name=email value='{html.escape(mp['email'])}'>"
                       + ui.look_inputs(look) + "<button class=btn type=submit>Move it to this time</button></form>")
            return HTMLResponse(ui.message_page(
                "Move", "Move to this time?",
                f"<s>{old:%a %d %b, %H:%M}</s> &rarr; <b>{html.escape(when)}</b>",
                summary=confirm, link=f"{base}?{ui.look_query(look).lstrip('&')}", link_text="Pick another time",
                look=look))
        return HTMLResponse(ui.form_page(
            base=base, owner=booking.get("owner_name", "me"), intro=booking.get("intro", ""),
            zone=str(zone), length=length, start=start, when=when,
            title=booking.get("title", ""), look=look, keen_note=keen_note(booking),
            max_guests=int(booking.get("max_guests", 0) or 0)))

    def do_submit(kind, key, request, start, length, name, email, title, where_type, where_text,
                  embed, theme, guests="", move=""):
        r = resolve(kind, key)
        if not r:
            return closed_page(_look({}, embed, theme))
        booking, settings, base, link = r
        look = _look(booking, embed, theme, move)
        back = base + "?" + ui.look_query(look).lstrip("&")
        zone = ZoneInfo(settings.get("timezone", "Europe/London"))
        try:
            t = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return closed_page(look)
        if length not in booking.get("lengths", [30]):
            return HTMLResponse(ui.message_page("Booking", "That length isn't available",
                                                "Please pick another.", link=back, link_text="Back",
                                                look=look))
        why = booking_blocked(request, email, booking["owner_email"])
        if why:
            return HTMLResponse(ui.message_page("Booking", "Can't book right now", why,
                                                link=back, link_text="Back", look=look), status_code=429)
        # re-check against fresh calendars: the time may have gone since the page loaded
        if t not in calcore.bookable_slots(booking.get("_busy", all_busy)(), datetime.now(timezone.utc),
                                           booking, settings, length):
            return HTMLResponse(ui.message_page("Taken", "Sorry, that time just went",
                                                "Someone booked it a moment ago.",
                                                link=back, link_text="Pick another time", look=look))
        mm, mp = move_target(look, booking, base)
        if mm:
            return do_move(mm, mp, t, length, booking, zone, look)
        max_g = int(booking.get("max_guests", 0) or 0)
        guest_list = []
        for g in re.split(r"[\s,;]+", guests or ""):
            g = g.strip().lower()
            if g and g not in guest_list and g not in (email.strip().lower(), booking["owner_email"].lower()):
                guest_list.append(g)
        if guest_list and (len(guest_list) > max_g or not all(EMAIL_RE.match(g) for g in guest_list)):
            return HTMLResponse(ui.message_page(
                "Booking", "Check the guest emails",
                (f"You can add up to {max_g} guests, as email addresses." if max_g else "This meeting can't have guests."),
                link=back, link_text="Back", look=look), status_code=400)
        if link and link["mode"] == "once" and not store.use_link(link["code"]):
            return closed_page(look)
        owner = booking.get("owner_name", "me")
        title = (booking.get("title") or title).strip() or "Meeting"
        mid = create_booking(booker_name=name.strip(), booker_email=email.strip(),
                             owner_email=booking["owner_email"], owner_name=owner,
                             title=title, start_utc=t, minutes=length,
                             where_type=where_type, where_text=where_text, zone=zone,
                             cancel_emails=booking.get("cancel_emails", True),
                             guests=guest_list, booking=booking)
        m = store.get_meeting(mid)
        local = t.astimezone(zone)
        when = f"{local:%a %d %b %Y}, {local:%H:%M} to {local + timedelta(minutes=length):%H:%M}"
        summary = ui.done_summary(title=title, owner=owner, when=when, zone=str(zone),
                                  where=(m["meet_url"] or m["location"] or "Video call"))
        return HTMLResponse(ui.message_page(
            "Booked", "Booked",
            f"A calendar invite is on its way to {html.escape(email.strip())}.",
            ok=True, look=look,
            summary=summary + ("<p class=note>You'll also get a short <b>Still keen?</b> "
                               "email. Your answer stays private.</p>" if booking.get("keen_check", True) else "")
                    + (f"<p class=note>Your guests get the invite too: {html.escape(', '.join(guest_list))}.</p>"
                       if guest_list else "")))

    @app.get("/book", response_class=HTMLResponse)
    def booking_root():
        # No list of pages: each link is shared on its own.
        pages, _ = booking_pages()
        if len(pages) == 1:
            return RedirectResponse(f"/book/{next(iter(pages))}", status_code=303)
        return closed_page()

    @app.get("/book/{slug}", response_class=HTMLResponse)
    def booking_page(slug: str, len: int = 0, embed: str = "", theme: str = ""):
        return show_pick("book", slug, len, embed, theme)

    @app.get("/book/{slug}/slot", response_class=HTMLResponse)
    def booking_form(slug: str, start: str, len: int = 30, embed: str = "", theme: str = ""):
        return show_form("book", slug, start, len, embed, theme)

    @app.post("/book/{slug}", response_class=HTMLResponse)
    def booking_submit(request: Request, slug: str, start: str = Form(...), length: int = Form(30),
                       name: str = Form(...), email: str = Form(...), title: str = Form(""),
                       where_type: str = Form("video"), where_text: str = Form(""),
                       embed: str = Form(""), theme: str = Form(""), guests: str = Form("")):
        return do_submit("book", slug, request, start, length, name, email, title,
                         where_type, where_text, embed, theme, guests=guests[:2000])

    @app.get("/b/{code}", response_class=HTMLResponse)
    def link_page(code: str, len: int = 0, embed: str = "", theme: str = ""):
        return show_pick("link", code, len, embed, theme)

    @app.get("/b/{code}/slot", response_class=HTMLResponse)
    def link_form(code: str, start: str, len: int = 30, embed: str = "", theme: str = ""):
        return show_form("link", code, start, len, embed, theme)

    @app.post("/b/{code}", response_class=HTMLResponse)
    def link_submit(request: Request, code: str, start: str = Form(...), length: int = Form(30),
                    name: str = Form(...), email: str = Form(...), title: str = Form(""),
                    where_type: str = Form("video"), where_text: str = Form(""),
                    embed: str = Form(""), theme: str = Form(""), guests: str = Form("")):
        return do_submit("link", code, request, start, length, name, email, title,
                         where_type, where_text, embed, theme, guests=guests[:2000])

    # ------------------------------------------------------------ embed on other sites
    @app.get("/embed.js")
    def embed_js():
        return Response(ui.EMBED_LOADER, media_type="application/javascript",
                        headers={"Cache-Control": "public, max-age=300"})

    # ------------------------------------------------------------ private portal
    def portal_url(token):
        return f"/me/{token}/links"

    @app.get("/me/{token}/links", response_class=HTMLResponse)
    def portal(token: str, made: str = "", error: str = "", notice: str = ""):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        pages, settings = booking_pages()
        zone = ZoneInfo(settings.get("timezone", "Europe/London")) if settings else ZoneInfo("Europe/London")
        owners = {p["owner_email"].lower() for p in pages.values()}
        upcoming = []
        for m in store.upcoming_meetings():
            others = [x["email"] for x in m["people"] if x["email"].lower() not in owners]
            if len(others) == len(m["people"]):
                continue  # not one of Romil's calendars
            start = datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc).astimezone(zone)
            mins = int((datetime.fromisoformat(m["end_at"]) - datetime.fromisoformat(m["start_at"])).total_seconds() // 60)
            upcoming.append({"who": (m.get("initiator_name") or "").strip() or (others[0] if others else "Someone"),
                             "email": others[0] if others else "",
                             "title": m["title"], "when": f"{start:%a %d %b} · {start:%H:%M} · {mins} min",
                             "status": "Waiting to confirm" if m["status"] == "pending" else "On"})
        links = []
        for l in store.list_links():
            if l["mode"] == "once":
                state = "Used" if l["used_at"] else "Once only"
            elif l["mode"] == "days":
                state = ("Expired" if not store.link_open(l) else
                         "Until " + datetime.fromisoformat(l["expires_at"]).strftime("%d %b"))
            else:
                state = "Always on"
            links.append({**l, "state": state, "open": store.link_open(l)})
        return HTMLResponse(ui.portal_page(
            action=portal_url(token), base_url=ctx["BASE_URL"], pages=pages,
            links=links, upcoming=upcoming, made=made, error=error[:200],
            notice="Saved. New links will start from these settings." if notice == "defaults" else "",
            defaults=store.get_settings()))

    @app.post("/me/{token}/links")
    def portal_make(token: str, slug: str = Form(...), minutes: int = Form(30),
                    title: str = Form(""), mode: str = Form("always"), days: int = Form(7),
                    note: str = Form(""), name: str = Form(""), remember: str = Form("")):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        pages, _ = booking_pages()
        if slug not in pages or not (5 <= minutes <= 240) or mode not in ("always", "once", "days"):
            return RedirectResponse(portal_url(token), status_code=303)
        days = max(1, min(days, 90))
        if remember:
            store.save_settings({"slug": slug, "minutes": minutes, "title": title.strip()[:80],
                                 "mode": mode, "days": days})
        name = store.clean_link_name(name)
        if name:
            why = store.link_name_problem(name)
            if why:
                from urllib.parse import quote
                return RedirectResponse(f"{portal_url(token)}?error={quote(f'/b/{name}: {why}')}",
                                        status_code=303)
        code = store.create_link(slug=slug, minutes=minutes,
                                 title=title.strip()[:80] or f"{minutes} minute call",
                                 mode=mode, days=days, note=note.strip()[:200], name=name)
        return RedirectResponse(f"{portal_url(token)}?made={code}", status_code=303)

    @app.get("/me/{token}/links/check")
    def portal_check(token: str, name: str = ""):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        clean = store.clean_link_name(name)
        why = store.link_name_problem(clean) if clean else "Type a name"
        return {"name": clean, "ok": not why, "reason": why}

    @app.post("/me/{token}/defaults")
    def portal_defaults(token: str, slug: str = Form(...), minutes: int = Form(30),
                        title: str = Form(""), mode: str = Form("always"), days: int = Form(7)):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        pages, _ = booking_pages()
        if slug in pages and 5 <= minutes <= 240 and mode in ("always", "once", "days"):
            store.save_settings({"slug": slug, "minutes": minutes, "title": title.strip()[:80],
                                 "mode": mode, "days": max(1, min(days, 90))})
        return RedirectResponse(f"{portal_url(token)}?notice=defaults", status_code=303)

    @app.post("/me/{token}/links/{code}/off")
    def portal_off(token: str, code: str):
        if not _token_ok(token):
            return Response("Not found", status_code=404)
        store.turn_off_link(code)
        return RedirectResponse(portal_url(token), status_code=303)

    # ------------------------------------------------------------ other people's accounts
    ctx.update(create_booking=create_booking, show_pick=show_pick, show_form=show_form,
               do_submit=do_submit, closed_page=closed_page, client_ip=_ip)
    import accounts
    accounts.register(app, ctx)
