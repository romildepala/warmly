"""Accounts: other people can sign in and use Schrödinger's Meeting with their own
calendars. Added by calendar_web.register(), so app.py needs no change.

  /login                    sign in with an emailed link (or Google, when set up)
  /auth/google[/callback]   "Sign in with Google" + "Connect Google Calendar"
                            (needs GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)
  /app                      your private portal: links, meeting types, calendars, hours
  /<handle>                 your public page, listing your meeting types
  /<handle>/<slug>          book one meeting type
  /privacy, /terms

Calendars are only read for busy/free times. Romil's original setup
(calendars.toml, /book/<slug>, /me/<token>) is untouched.
"""
import html
import json
import os
import re
import secrets
import time as _time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, available_timezones

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

import calendar_ui as ui
import design
import store
from calmerge.model import Busy

COOKIE = "sm_session"
RESERVED = {
    "book", "b", "me", "v", "cal", "confirm", "new", "meetings", "login", "logout", "auth", "app",
    "privacy", "terms", "tasks", "embed.js", "static", "api", "admin", "help", "about", "pricing",
    "signup", "settings", "u", "hi", "www", "mail", "support", "favicon.ico", "robots.txt",
    "schrodinger", "schrodingers-meeting", "onlyifkeen", "team", "blog", "docs", "status", "pages",
}
GOOGLE_SCOPES = "openid email profile https://www.googleapis.com/auth/calendar.freebusy"
COMMON_ZONES = ["Europe/London", "Europe/Dublin", "Europe/Lisbon", "Europe/Paris", "Europe/Berlin",
                "Europe/Madrid", "Europe/Amsterdam", "Europe/Stockholm", "Europe/Athens",
                "Africa/Johannesburg", "Asia/Dubai", "Asia/Kolkata", "Asia/Singapore", "Asia/Hong_Kong",
                "Asia/Tokyo", "Australia/Sydney", "Pacific/Auckland", "America/New_York",
                "America/Chicago", "America/Denver", "America/Los_Angeles", "America/Toronto",
                "America/Sao_Paulo", "America/Mexico_City", "UTC"]
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
esc = ui.esc


MS_SCOPES = "openid email profile offline_access User.Read Calendars.Read"
MS_AUTH = "https://login.microsoftonline.com/common/oauth2/v2.0"


def microsoft_ready():
    return bool(os.getenv("MS_CLIENT_ID") and os.getenv("MS_CLIENT_SECRET"))


def google_ready():
    return bool(os.getenv("GOOGLE_CLIENT_ID") and os.getenv("GOOGLE_CLIENT_SECRET"))


def _http_json(url, data=None, headers=None, form=False):
    body = None
    hdrs = dict(headers or {})
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            hdrs["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        # keep the provider's own reason (e.g. Graph "ErrorAccessDenied", "invalid_grant")
        detail = ""
        try:
            j = json.loads(e.read() or b"{}")
            err = j.get("error")
            if isinstance(err, dict):
                detail = f"{err.get('code', '')}: {err.get('message', '')}"
            elif err:
                detail = f"{err}: {(j.get('error_description') or '').splitlines()[0] if j.get('error_description') else ''}"
        except Exception:
            pass
        raise CalendarHTTPError(e.code, detail) from None


class CalendarHTTPError(Exception):
    def __init__(self, status, detail=""):
        self.status, self.detail = status, detail
        super().__init__(f"HTTP {status} {detail}".strip())


def friendly_calendar_error(kind, err):
    """Plain-language reason shown on the calendars page."""
    e = (err or "").lower().replace("http error ", "http ")
    name = {"google": "Google", "microsoft": "Outlook"}.get(kind)
    if name and any(k in e for k in ("http 401", "http 403", "invalid_grant", "consent", "accessdenied", "interaction_required")):
        return f"{name} needs reconnecting. Remove it, then connect it again."
    if name:
        return f"We couldn't reach {name} just now. We'll keep trying."
    if "http 404" in e or "http 410" in e:
        return "That calendar link no longer works. Check the link is still shared."
    return "We couldn't read this calendar link just now. We'll keep trying."


# ---------------------------------------------------------------- busy times
_busy_cache = {}  # user id -> (monotonic time, [Busy])
BUSY_TTL = int(os.getenv("USER_BUSY_TTL_SEC", "300"))


def google_access_token(refresh_token):
    tok = _http_json("https://oauth2.googleapis.com/token", {
        "client_id": os.getenv("GOOGLE_CLIENT_ID", ""), "client_secret": os.getenv("GOOGLE_CLIENT_SECRET", ""),
        "refresh_token": refresh_token, "grant_type": "refresh_token"}, form=True)
    return tok["access_token"]


def google_busy(cal, start, end):
    access = google_access_token(cal["refresh_token"])
    res = _http_json("https://www.googleapis.com/calendar/v3/freeBusy",
                     {"timeMin": start.isoformat().replace("+00:00", "Z"),
                      "timeMax": end.isoformat().replace("+00:00", "Z"), "items": [{"id": "primary"}]},
                     headers={"Authorization": f"Bearer {access}"})
    out = []
    for c in res.get("calendars", {}).values():
        for b in c.get("busy", []):
            out.append(Busy(datetime.fromisoformat(b["start"].replace("Z", "+00:00")),
                            datetime.fromisoformat(b["end"].replace("Z", "+00:00")), cal["label"] or "Google"))
    return out


def microsoft_access_token(cal):
    tok = _http_json(f"{MS_AUTH}/token", {
        "client_id": os.getenv("MS_CLIENT_ID", ""), "client_secret": os.getenv("MS_CLIENT_SECRET", ""),
        "refresh_token": cal["refresh_token"], "grant_type": "refresh_token", "scope": MS_SCOPES}, form=True)
    if tok.get("refresh_token") and tok["refresh_token"] != cal["refresh_token"] and cal["id"]:
        store.set_calendar_token(cal["id"], tok["refresh_token"])
    return tok["access_token"]


def _ms_time(d):
    # Graph returns e.g. "2026-12-09T10:30:00.0000000" in the zone we ask for (UTC)
    return datetime.fromisoformat(d["dateTime"][:19]).replace(tzinfo=timezone.utc)


def microsoft_busy(cal, start, end):
    access = microsoft_access_token(cal)
    q = urllib.parse.urlencode({
        "startDateTime": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endDateTime": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "$select": "start,end,showAs,isCancelled", "$top": "200"})
    url = "https://graph.microsoft.com/v1.0/me/calendarView?" + q
    hdrs = {"Authorization": f"Bearer {access}", "Prefer": 'outlook.timezone="UTC"'}
    out = []
    for _ in range(20):  # follow pages, capped
        res = _http_json(url, headers=hdrs)
        for ev in res.get("value", []):
            if ev.get("isCancelled") or ev.get("showAs") in ("free", "workingElsewhere"):
                continue
            out.append(Busy(_ms_time(ev["start"]), _ms_time(ev["end"]), cal["label"] or "Outlook"))
        url = res.get("@odata.nextLink")
        if not url:
            break
    return out


def read_calendar(cal, start, end):
    if cal["kind"] == "google":
        return google_busy(cal, start, end)
    if cal["kind"] == "microsoft":
        return microsoft_busy(cal, start, end)
    from calmerge import sources
    return sources.read_ics({"name": cal["label"] or "Calendar", "url": cal["url"]}, start, end)


# ---------------------------------------------------------------- bank holidays
HOLIDAY_COUNTRIES = {
    "GB": "United Kingdom (England & Wales)", "GB-SCT": "United Kingdom (Scotland)", "GB-NIR": "United Kingdom (Northern Ireland)",
    "IE": "Ireland", "US": "United States", "CA": "Canada", "AU": "Australia", "NZ": "New Zealand", "IN": "India",
    "SG": "Singapore", "AE": "United Arab Emirates", "ZA": "South Africa", "FR": "France", "DE": "Germany", "ES": "Spain",
    "IT": "Italy", "NL": "Netherlands", "BE": "Belgium", "PT": "Portugal", "CH": "Switzerland", "AT": "Austria",
    "SE": "Sweden", "NO": "Norway", "DK": "Denmark", "FI": "Finland", "PL": "Poland", "JP": "Japan", "BR": "Brazil",
    "MX": "Mexico", "HK": "Hong Kong",
}
_holiday_cache = {}  # (code, year) -> (monotonic time, {date: name})


def country_for_zone(zone):
    """Best guess at a country from a time zone, using the system zone table."""
    if zone in ("Europe/London",):
        return "GB"
    try:
        for line in open("/usr/share/zoneinfo/zone.tab", encoding="utf-8"):
            if line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 3 and parts[2].strip() == zone:
                return parts[0] if parts[0] in HOLIDAY_COUNTRIES else ""
    except OSError:
        pass
    return {"America/New_York": "US", "America/Chicago": "US", "America/Denver": "US", "America/Los_Angeles": "US",
            "Europe/Dublin": "IE", "Europe/Paris": "FR", "Europe/Berlin": "DE", "Europe/Madrid": "ES",
            "Asia/Kolkata": "IN", "Australia/Sydney": "AU", "Asia/Singapore": "SG", "Asia/Dubai": "AE"}.get(zone, "")


def holiday_code(user):
    """'' when off, else a code from HOLIDAY_COUNTRIES. 'auto' (the default) follows the time zone."""
    v = (user.get("holidays") if hasattr(user, "get") else None) or "auto"
    if v == "off":
        return ""
    if v == "auto":
        return country_for_zone(user["timezone"] or "Europe/London")
    return v if v in HOLIDAY_COUNTRIES else ""


def holidays_for(code, year):
    hit = _holiday_cache.get((code, year))
    if hit and _time.monotonic() - hit[0] < 86400:
        return hit[1]
    country, _, sub = code.partition("-")
    days = {}
    try:
        import holidays as _hol  # offline list, many countries
        if country == "GB":
            sub = sub or "ENG"
        h = _hol.country_holidays(country, subdiv=sub or None, years=year)
        days = {d: n for d, n in h.items()}
    except Exception:
        try:  # fallback: public holiday service
            rows = _http_json(f"https://date.nager.at/api/v3/PublicHolidays/{year}/{country}")
            want = f"GB-{sub or 'ENG'}" if country == "GB" else ""
            for r in rows:
                if r.get("global", True) or (want and want in (r.get("counties") or [])):
                    days[datetime.fromisoformat(r["date"]).date()] = r.get("localName") or r.get("name", "Holiday")
        except Exception as e:  # noqa: BLE001
            print(f"[holidays] couldn't load {code} {year}: {e}"[:200], flush=True)
            return {}
    _holiday_cache[(code, year)] = (_time.monotonic(), days)
    return days


def holiday_busy(user, start, end):
    code = holiday_code(user)
    if not code:
        return []
    zone = ZoneInfo(user["timezone"] or "Europe/London")
    out = []
    for year in range(start.year, end.year + 1):
        for d, name in holidays_for(code, year).items():
            s = datetime(d.year, d.month, d.day, tzinfo=zone)
            if s.astimezone(timezone.utc) < end and (s + timedelta(days=1)).astimezone(timezone.utc) > start:
                out.append(Busy(s.astimezone(timezone.utc), (s + timedelta(days=1)).astimezone(timezone.utc),
                                "Bank holiday", name))
    return out


def holiday_row(user, icon=""):
    code = holiday_code(user)
    cur = (user.get("holidays") or "auto")
    auto = country_for_zone(user["timezone"] or "Europe/London")
    opts = ([("auto", f"Automatic ({HOLIDAY_COUNTRIES[auto]})" if auto else "Automatic (none for your time zone)")]
            + sorted(HOLIDAY_COUNTRIES.items(), key=lambda kv: kv[1]))
    select = ("<select name=holidays aria-label='Which country'>" + "".join(
        f"<option value='{k}'{' selected' if k == cur else ''}>{html.escape(v)}</option>" for k, v in opts) + "</select>")
    status = ("<span class='tagp on'><span class=dot></span>Blocking</span>" if code
              else "<span class=tagp>Off</span>")
    toggle = ("<form method=post action='/app/calendars/holidays' style='margin:0'><input type=hidden name=holidays value=off>"
              "<button class=sbtn>Turn off</button></form>" if code else
              "<form method=post action='/app/calendars/holidays' style='margin:0'><input type=hidden name=holidays value=auto>"
              "<button class=sbtn>Turn on</button></form>")
    name = HOLIDAY_COUNTRIES.get(code, "") if code else "Not blocking any days"
    if code:
        today = datetime.now(ZoneInfo(user["timezone"] or "Europe/London")).date()
        upcoming = sorted(d for y in (today.year, today.year + 1) for d in holidays_for(code, y) if d >= today)[:2]
        if upcoming:
            name += " · Next: " + ", ".join(f"{d:%a} {d.day} {d:%b}" for d in upcoming)
        if cur == "auto":
            name += " · added from your time zone"
    return ("<div class=calrow><span class='ic l'>" + icon + "</span>"
            f"<div class=tx><b>Bank holidays</b><span>{html.escape(name)}</span>"
            "<details class=hol><summary>Change country</summary>"
            f"<form method=post action='/app/calendars/holidays' class=holform>{select}<button class=sbtn>Save</button></form>"
            "</details></div>" + status + toggle + "</div>"
            "<style>.hol summary{cursor:pointer;font-size:12px;color:var(--muted);margin-top:2px}"
            ".holform{display:flex;gap:6px;margin-top:6px}.holform select{height:34px;font-size:13px;max-width:260px}</style>")


def full_days(user, meetings):
    """Whole-day blocks for days that already have the user's daily maximum of meetings."""
    cap = int(user.get("daily_max") or 0) if hasattr(user, "get") else 0
    if cap <= 0:
        return []
    zone = ZoneInfo(user["timezone"] or "Europe/London")
    per_day = {}
    for m in meetings:
        d = datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc).astimezone(zone).date()
        per_day[d] = per_day.get(d, 0) + 1
    out = []
    for d, n in per_day.items():
        if n >= cap:
            s = datetime(d.year, d.month, d.day, tzinfo=zone)
            out.append(Busy(s.astimezone(timezone.utc), (s + timedelta(days=1)).astimezone(timezone.utc),
                            "Daily limit"))
    return out


def user_busy(user, fresh=False):
    hit = _busy_cache.get(user["id"])
    if hit and not fresh and _time.monotonic() - hit[0] < BUSY_TTL:
        blocks = list(hit[1])
    else:
        now = datetime.now(timezone.utc)
        start, end = now - timedelta(days=1), now + timedelta(days=int(user["days_ahead"] or 21) + 2)
        blocks = []
        for cal in store.list_calendars(user["id"]):
            try:
                blocks += read_calendar(cal, start, end)
                if cal["last_error"]:
                    store.set_calendar_error(cal["id"], "")
            except Exception as e:  # one broken calendar shouldn't break the page
                store.set_calendar_error(cal["id"], (f"{type(e).__name__}: {e}")[:500])
        blocks += holiday_busy(user, start, end)
        _busy_cache[user["id"]] = (_time.monotonic(), blocks)
        blocks = list(blocks)
    held = store.held_meetings_for(account_emails(user))
    blocks += full_days(user, held)
    for m in held:
        blocks.append(Busy(datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc),
                           datetime.fromisoformat(m["end_at"]).replace(tzinfo=timezone.utc),
                           "Schrödinger's Meeting", m["title"]))
    return blocks


def cancel_emails_on(user, page=None):
    """Does this booking send the "This one's off" email? A meeting type can override the host's default."""
    v = int(page["cancel_emails"]) if page is not None and "cancel_emails" in page.keys() else -1
    if v in (0, 1):
        return bool(v)
    return bool(int(user["cancel_emails"])) if "cancel_emails" in user.keys() else True


CANCEL_LABELS = {1: "Email you both", 0: "Just take it out of your calendars"}


def cancel_choice_chips(current, *, with_default=False, name="cancel_emails"):
    opts = ([(-1, "Same as my default")] if with_default else []) + list(CANCEL_LABELS.items())
    return "<div class=chips>" + "".join(
        f"<label><input type=radio name={name} value={v}{' checked' if v == current else ''}><span>{esc(t)}</span></label>"
        for v, t in opts) + "</div>"


def booking_for(user, *, minutes, title, page=None, profile=None):
    """The settings calcore.bookable_slots needs, for one booking page of one account."""
    prof = profile or first_profile(user)
    workdays = [int(x) for x in (user["workdays"] or "1,2,3,4,5").split(",") if x.strip().isdigit()]
    return {
        "owner_email": prof["email"], "owner_name": prof["name"] or prof["email"].split("@")[0],
        "profile_id": prof["id"],
        "intro": "", "lengths": [int(minutes)], "title": title, "hours": user["hours"] or "09:00-17:00",
        "workdays": workdays or [1, 2, 3, 4, 5], "min_notice_hours": int(user["min_notice_hours"]),
        "buffer_min": int(user["buffer_min"]), "days_ahead": int(user["days_ahead"]),
        "slot_step_min": 15 if int(minutes) < 30 else 30,
        "_busy": lambda: user_busy(user),
        "cancel_emails": cancel_emails_on(user, page),
        "keen_check": bool(int(page["keen_check"])) if page is not None and page.get("keen_check") is not None else True,
        "max_guests": int(page["max_guests"]) if page is not None and page.get("max_guests") is not None else 5,
        "quorum": int(page["quorum"]) if page is not None and page.get("quorum") is not None else 0,
        "book_path": f"/{prof['handle']}/{page['slug']}" if page is not None else "",
        "nudges": user.get("nudges") if user.get("nudges") is not None else "24,2",
    }, {"timezone": user["timezone"] or "Europe/London"}


# ---------------------------------------------------------------- booking pages
# An account can run several booking pages ("profiles" in code), e.g. personal and one per company.
# The account itself is always the first page (id ''), so accounts made before pages existed
# keep their link and meeting types unchanged. Every page shares the account's calendars and hours.
PAGE_COOKIE = "wpage"


def first_profile(user):
    return {"id": "", "user_id": user["id"], "handle": user["handle"] or "",
            "name": (user["name"] or user["email"].split("@")[0]).strip(), "email": user["email"],
            "email_confirmed_at": "signed-in", "active": 1, "first": True}


def profiles_of(user):
    return [first_profile(user)] + store.list_profiles(user["id"])


def account_emails(user):
    """Every address this account's pages invite as host: their meetings block every page."""
    seen = []
    for p in profiles_of(user):
        e = (p["email"] or "").strip().lower()
        if e and e not in seen:
            seen.append(e)
    return seen


def is_live(prof):
    return bool(prof and prof.get("email_confirmed_at"))


def resolve_handle(handle):
    """(user, page) for a public link, or (None, None)."""
    h = (handle or "").strip().lower()
    if not h or h in RESERVED:
        return None, None
    u = store.get_user_by_handle(h)
    if u:
        return u, first_profile(u)
    prof = store.get_profile_by_handle(h)
    if prof:
        u = store.get_user(prof["user_id"])
        if u and u["handle"]:
            return u, {**prof, "first": False}
    return None, None


# ---------------------------------------------------------------- small helpers
def handle_problem(handle, me=None):
    """me: the account whose own first-page link this is (so keeping your link isn't 'taken').
    A new page passes me=None: every existing link, your own included, is taken."""
    if not store.LINK_NAME_RE.match(handle or ""):
        return "Use 3 to 40 letters, numbers or dashes"
    if handle in RESERVED:
        return "That one's reserved"
    other = store.get_user_by_handle(handle)
    if other and (not me or other["id"] != me["id"]):
        return "Already taken"
    if store.profile_handle_taken(handle):
        return "Already taken"
    return ""


def valid_zone(z):
    try:
        ZoneInfo(z)
        return True
    except Exception:
        return False


def zone_options(selected):
    zones = COMMON_ZONES if selected in COMMON_ZONES else [selected] + COMMON_ZONES
    return "".join(f"<option{' selected' if z == selected else ''}>{esc(z)}</option>" for z in zones)


def register(app, ctx):
    base_url = lambda: ctx["BASE_URL"]  # noqa: E731
    ip_hits = {}

    def sender():
        s = ctx["SENDER"]
        return getattr(s, "public", None) or s

    def current_user(request):
        return store.session_user(request.cookies.get(COOKIE))

    def is_https(request):
        return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https" \
            or base_url().startswith("https")

    def signed_in(request, user, to="/app"):
        r = RedirectResponse(to, status_code=303)
        r.set_cookie(COOKIE, store.make_session(user["id"]), max_age=30 * 86400, httponly=True,
                     secure=is_https(request), samesite="lax")
        return r

    def need_user(request):
        u = current_user(request)
        if not u:
            return None, RedirectResponse("/login", status_code=303)
        if not u["handle"] and request.url.path != "/app/welcome":
            return u, RedirectResponse("/app/welcome", status_code=303)
        return u, None

    def current_profile(request, user):
        """The page being edited in the app (switched with /app/use/<link>); the first page by default."""
        want = request.cookies.get(PAGE_COOKIE, "")
        for p in profiles_of(user):
            if p["id"] == want:
                return p
        return first_profile(user)

    def limited(request, key, n, per_sec=3600):
        now = _time.monotonic()
        k = (key, ctx["client_ip"](request))
        hits = [t for t in ip_hits.get(k, []) if now - t < per_sec]
        if len(hits) >= n:
            return True
        ip_hits[k] = hits + [now]
        return False

    def card(title, inner, *, narrow=True, script="", under=""):
        width = "max-width:480px" if narrow else "max-width:760px"
        body = (f"<style>{ui.PORTAL_CSS}{ui.APP_CSS}{design.DS_CSS}</style><main class=ds-center>{design.brand()}"
                f"<div class='ds-card acard' style='{width}'>{inner}</div>"
                + (f"<p class=ds-small>{under}</p>" if under else "") + "</main>")
        return HTMLResponse(ui.page(title, body, script=script))

    def page_switcher(user, cur):
        profs = profiles_of(user)
        items = "".join(
            f"<a href='/app/use/{esc(p['handle'])}' class='{'on' if p['id'] == cur['id'] else ''}'>"
            f"<b>{esc(p['name'])}</b><span>/{esc(p['handle'])}{'' if is_live(p) else ' · not live yet'}</span></a>"
            for p in profs if p["handle"])
        return ("<details class=pgsw><summary><span class=pgdot></span>"
                f"<span class=pgnm>{esc(cur['name'])}</span><svg viewBox='0 0 24 24' aria-hidden='true'><path d='m6 9 6 6 6-6'/></svg></summary>"
                f"<div class=menu><div class=em>Your pages</div>{items}"
                "<a href='/app/pages' class=pgall>Manage pages</a><a href='/app/pages/new' class=pgall>+ Add a page</a></div></details>"
                "<style>.pgsw{position:relative;margin-right:8px}.pgsw summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:8px;"
                "border:1px solid var(--line);border-radius:999px;padding:6px 12px;font-size:14px;font-weight:600;background:#fff}"
                ".pgsw summary::-webkit-details-marker{display:none}.pgsw summary svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:2}"
                ".pgdot{width:8px;height:8px;border-radius:50%;background:var(--accent)}"
                ".pgsw .menu{position:absolute;left:0;top:calc(100% + 6px);z-index:20;background:#fff;border:1px solid var(--line);border-radius:14px;"
                "padding:8px;min-width:240px;box-shadow:0 12px 30px rgba(0,0,0,.08);display:grid;gap:2px}"
                ".pgsw .menu a{display:grid;padding:8px 10px;border-radius:10px;text-decoration:none;font-size:14px}"
                ".pgsw .menu a span{color:var(--muted);font-size:12px}.pgsw .menu a.on,.pgsw .menu a:hover{background:var(--soft)}"
                ".pgsw .menu .em{font-size:12px;color:var(--muted);padding:4px 10px}.pgsw .menu .pgall{color:var(--accent-ink);font-weight:600}</style>")

    def nav_html(user, active, cur=None):
        tabs = [("/app", "Home"), ("/app/types", "Meeting types"), ("/app/calendars", "Calendars"),
                ("/app/settings", "Hours"), ("/app/pages", "Pages")]
        cur = cur or first_profile(user)
        name = (user["name"] or user["email"].split("@")[0]).strip()
        nav = ("<header class=topbar>" + design.brand("/app") + page_switcher(user, cur) +
               "<nav class=pillnav>" + "".join(f"<a class='{'on' if href == active else ''}' href='{href}'>{label}</a>"
                                               for href, label in tabs) + "</nav>"
               # phone: keep the open tab in view, and drop the edge fade once scrolled to the end
               "<script>(function(){var n=document.currentScript.previousElementSibling,o=n.querySelector('.on');"
               "if(o&&n.scrollWidth>n.clientWidth)n.scrollLeft=Math.max(0,o.offsetLeft-n.clientWidth/2+o.offsetWidth/2);"
               "function f(){n.classList.toggle('end',n.scrollLeft+n.clientWidth>=n.scrollWidth-2)}"
               "n.addEventListener('scroll',f,{passive:true});f()})()</script>"
               f"<details class=acct><summary><span class=av>{esc(name[:1].upper())}</span>"
               f"<span class=nm>{esc(name)}</span><svg viewBox='0 0 24 24' aria-hidden='true'><path d='m6 9 6 6 6-6'/></svg></summary>"
               f"<div class=menu><div class=em>{esc(user['email'])}</div>"
               f"<a href='/{esc(cur['handle'])}' target=_blank>Your booking page</a>"
               "<a href='/app#links'>Private links</a>"
               "<form method=post action='/logout'><button>Sign out</button></form></div></details></header>")
        if not store.list_calendars(user["id"]) and active != "/app/calendars":
            nav += ("<div class=warnbox>No calendar connected yet, so every time in your hours looks free. "
                    "<a href='/app/calendars'>Connect a calendar &rarr;</a></div>")
        return nav

    def app_page(user, active, title, inner, *, script="", notice="", error="", cur=None):
        nav = nav_html(user, active, cur)
        top = ""
        msg = (f"<div class=perr>{esc(error)}</div>" if error else "") + (f"<div class=pok>{esc(notice)}</div>" if notice else "")
        body = (f"<style>{ui.PORTAL_CSS}{ui.APP_CSS}{design.DS_CSS}</style><div class=shell><div class=portal>{nav}{top}{msg}"
                + (f"<div class=ptop><div><h1>{esc(title)}</h1></div></div>" if title else "") + f"{inner}{ui.FOOT}</div></div>")
        return HTMLResponse(ui.page(title, body, script=ui.PORTAL_JS + script))

    def greeting(user, zone):
        h = datetime.now(zone).hour
        part = "morning" if 4 <= h < 12 else ("afternoon" if h < 18 else "evening")
        first = (user["name"] or "").split(" ")[0]
        return f"Good {part}, {first}" if first else f"Good {part}"

    def publink(prof):
        url = f"{base_url()}/{prof['handle']}"
        live = is_live(prof)
        return (f"<div class=publink><div><div class=lbl>{esc(prof['name'])} &middot; booking link"
                + ("" if live else " <span class=tagp>Not live yet</span>")
                + f"</div><div class=url>{esc(url.split('://')[-1])}</div></div>"
                f"<span class=grow></span><a class=sbtn href='/{esc(prof['handle'])}' target=_blank>Open</a>"
                f"<button type=button class='sbtn go' data-copy='{esc(url)}'>Copy link</button></div>")

    def all_pages_block(user):
        """Home: every booking page at once, each with its link and its own meeting types."""
        cards = []
        for prof in profiles_of(user):
            if not prof["handle"]:
                continue
            url = f"{base_url()}/{prof['handle']}"
            live = is_live(prof)
            types = "".join(
                f"<div class=hp-type><span><b>{esc(t['title'])}</b> · {t['minutes']} min"
                f"<i>/{esc(prof['handle'])}/{esc(t['slug'])}</i></span>"
                f"<span class=hp-acts><button type=button class=sbtn data-copy='{esc(url + '/' + t['slug'])}'>Copy</button>"
                f"<button type=button class=sbtn data-copy='{esc(ui.embed_code(base_url(), '/' + prof['handle'] + '/' + t['slug']))}'>"
                "Website code</button></span></div>"
                for t in store.list_pages(user["id"], profile_id=prof["id"]))
            state = "" if live else (f"<div class=hp-wait>Not live yet: press the confirm link we emailed to "
                                     f"{esc(prof['email'])}, or <a href='/app/pages'>resend it</a>.</div>")
            cards.append(
                f"<div class=hp-card><div class=hp-top><div><div class=lbl>{esc(prof['name'])} "
                f"<span class=hp-em>· invites go to {esc(prof['email'])}</span></div>"
                f"<div class=url>{esc(url.split('://')[-1])}</div></div><span class=grow></span>"
                f"<a class=sbtn href='/{esc(prof['handle'])}' target=_blank>Open</a>"
                f"<button type=button class='sbtn go' data-copy='{esc(url)}'>Copy link</button></div>{state}"
                f"<div class=hp-types>{types or '<p class=note>No meeting types yet.</p>'}"
                f"<a class=hp-edit href='/app/use/{esc(prof['handle'])}?next=/app/types'>Edit meeting types</a></div></div>")
        return ("<div class=hp>" + "".join(cards)
                + "<a class=hp-add href='/app/pages/new'>+ Add a booking page</a></div>"
                "<style>.hp{display:grid;gap:14px;margin-bottom:32px}"
                ".hp-card{background:#fff;border:1px solid var(--line);border-radius:20px;padding:20px 24px}"
                ".hp-top{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.hp-top .grow{flex:1}"
                ".hp-card .lbl{color:var(--muted);font-size:14px}.hp-em{font-size:13px}"
                ".hp-card .url{font-size:20px;font-weight:600;letter-spacing:-.01em;overflow-wrap:anywhere}"
                ".hp-wait{margin-top:10px;font-size:14px;background:var(--note);color:var(--note-ink);border-radius:10px;padding:8px 12px}"
                ".hp-types{margin-top:14px;border-top:1px solid var(--line);padding-top:6px;display:grid}"
                ".hp-type{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 0;font-size:14px}"
                ".hp-acts{display:flex;gap:6px;flex-shrink:0}.hp-type .sbtn{height:34px;padding:0 12px;font-size:13px}"
                "@media (max-width:600px){.hp-type{flex-direction:column;align-items:flex-start}}"
                ".hp-type>span:first-child{min-width:0;overflow-wrap:anywhere}"
                ".hp-type i{display:block;font-style:normal;color:var(--muted);font-size:12px}"
                ".hp-edit{font-size:13px;color:var(--accent-ink);font-weight:600;margin-top:6px}"
                ".hp-add{justify-self:start;font-weight:600;color:var(--accent-ink);text-decoration:none;"
                "border:1px dashed var(--field);border-radius:14px;padding:12px 18px}</style>")

    # ------------------------------------------------------------ public pages: privacy/terms
    # Google Search Console ownership files (proves we own the site, needed for
    # Google sign-in branding). Extra names can be added via GOOGLE_SITE_FILES.
    site_files = {"googlea11364baadeafab1.html"} | {
        f.strip() for f in os.getenv("GOOGLE_SITE_FILES", "").split(",") if f.strip()}

    @app.get("/{fname}.html")
    def google_site_file(fname: str):
        name = fname + ".html"
        if name not in site_files:
            return Response("Not found", status_code=404, media_type="text/plain")
        return Response(f"google-site-verification: {name}", media_type="text/html")

    FAVICON = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='14' fill='#111'/>"
               "<text x='32' y='45' font-family='Inter,Arial,sans-serif' font-size='38' font-weight='700' "
               "text-anchor='middle' fill='#fff'>S</text></svg>")

    @app.get("/favicon.ico")
    @app.get("/favicon.svg")
    def favicon():
        return Response(FAVICON, media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=86400"})

    @app.get("/privacy", response_class=HTMLResponse)
    def privacy():
        return card("Privacy", ui_privacy(), narrow=False)

    @app.get("/terms", response_class=HTMLResponse)
    def terms():
        return card("Terms", ui_terms(), narrow=False)

    # ------------------------------------------------------------ sign in
    def google_button(label, href="/auth/google"):
        if not google_ready():
            return ""
        return (f"<a class=gbtn href='{href}'><svg viewBox='0 0 24 24'><path fill='#4285F4' d='M22.5 12.2c0-.8-.1-1.5-.2-2.2H12v4.2h5.9a5 5 0 0 1-2.2 3.3v2.7h3.5c2.1-1.9 3.3-4.7 3.3-8z'/>"
                "<path fill='#34A853' d='M12 23c3 0 5.5-1 7.2-2.7l-3.5-2.7c-1 .7-2.2 1-3.7 1-2.9 0-5.3-1.9-6.2-4.5H2.2v2.8A11 11 0 0 0 12 23z'/>"
                "<path fill='#FBBC05' d='M5.8 14.1a6.6 6.6 0 0 1 0-4.2V7.1H2.2a11 11 0 0 0 0 9.8z'/>"
                "<path fill='#EA4335' d='M12 5.4c1.6 0 3.1.6 4.2 1.7l3.1-3.1A11 11 0 0 0 2.2 7.1l3.6 2.8C6.7 7.3 9.1 5.4 12 5.4z'/></svg>"
                f"{esc(label)}</a>")

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, error: str = ""):
        if current_user(request):
            return RedirectResponse("/app", status_code=303)
        g = google_button("Continue with Google")
        inner = ("<h1>Get your booking page</h1><p class=lede>Sign in or create an account. "
                 "Free, and no password to remember.</p><div style='height:20px'></div>"
                 + (f"<div class=perr>{esc(error)}</div>" if error else "")
                 + (g + "<div class=or>or</div>" if g else "")
                 + "<form method=post action='/login' style='max-width:none'>"
                 "<label for=e>Your email</label><input id=e name=email type=email autocomplete=email required>"
                 "<input name=website style='display:none' tabindex=-1 autocomplete=off>"
                 "<button class=btn type=submit style='width:100%'>Email me a sign-in link</button></form>")
        return card("Sign in", inner, under="By signing in you agree to the <a href='/terms'>terms</a> and "
                                            "<a href='/privacy'>privacy policy</a>.")

    @app.post("/login", response_class=HTMLResponse)
    def login_send(request: Request, email: str = Form(...), website: str = Form("")):
        email = email.strip().lower()
        if website or not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
            return login_page(request, error="Please check the email address.")
        since = (datetime.utcnow() - timedelta(hours=1)).isoformat()
        if limited(request, "login", 10) or store.count_login_codes_since(email, since) >= 5:
            return login_page(request, error="Too many sign-in emails. Please wait an hour and try again.")
        token = store.make_login_code(email)
        link = f"{base_url()}/login/{token}"
        text = (f"Here's your sign-in link for Schrödinger's Meeting:\n\n{link}\n\n"
                "It works once and expires in 30 minutes. If you didn't ask for this, ignore this email.\n")
        body_html = design.email_html(
            heading="Sign in to Schr\u00f6dinger\u2019s Meeting",
            intro="Press the button to sign in. No password needed.",
            buttons=[("Sign in", link, "primary")],
            note="The link works once and expires in 30 minutes. If you didn&rsquo;t ask for this, ignore this email.")
        snd = sender()
        import inspect
        kw = {"body_html": body_html} if "body_html" in inspect.signature(snd.send).parameters else {}
        snd.send(email, "Your sign-in link", text, **kw)
        return card("Check your email",
                    "<div style='text-align:center'><div class=ds-mark><svg viewBox='0 0 24 24' aria-hidden='true'>"
                    "<rect x='3' y='5' width='18' height='14' rx='2'/><path d='m3 7 9 6 9-6'/></svg></div>"
                    f"<h1>Check your email</h1><p class=lede>We sent a sign-in link to <b style='color:var(--ink)'>{esc(email)}</b>.</p></div>",
                    under="It expires in 30 minutes. Check spam if it doesn&rsquo;t arrive. "
                          "<a href='/login'>Use a different email</a>")

    @app.get("/login/{token}", response_class=HTMLResponse)
    def login_confirm(token: str):
        # GET never signs in (email scanners open links); the button does.
        row = store.peek_login_code(token)
        if not row:
            return card("Link expired",
                        f"<div style='text-align:center'><div class='ds-mark grey'>{design.LOCK}</div>"
                        "<h1>That link has expired</h1><p class=lede>Sign-in links work once, for 30 minutes.</p></div>"
                        "<a class=btn href='/login' style='width:100%'>Get a new link</a>")
        return card("Sign in", f"<h1>Sign in</h1><p class=lede>as <b style='color:var(--ink)'>{esc(row['email'])}</b></p>"
                    f"<form method=post action='/login/{esc(token)}' style='max-width:none'>"
                    "<button class=btn type=submit style='width:100%'>Continue</button></form>",
                    under="Not you? Just close this page.")

    @app.post("/login/{token}")
    def login_finish(request: Request, token: str):
        email = store.use_login_code(token)
        if not email:
            return RedirectResponse("/login?error=That+link+has+expired.+Get+a+new+one+below.", status_code=303)
        user, _ = store.get_or_create_user(email)
        return signed_in(request, user)

    @app.post("/logout")
    def logout(request: Request):
        store.end_session(request.cookies.get(COOKIE))
        r = RedirectResponse("/", status_code=303)
        r.delete_cookie(COOKIE)
        return r

    # ------------------------------------------------------------ Google
    def redirect_uri(request):
        host = request.headers.get("host", "")
        allowed = {urllib.parse.urlparse(base_url()).netloc, "schrodingersmeeting.com", "onlyifkeen.com"}
        if host in allowed:
            return f"https://{host}/auth/google/callback"
        return f"{base_url()}/auth/google/callback"

    @app.get("/auth/google")
    def google_start(request: Request, connect: str = ""):
        if not google_ready():
            return RedirectResponse("/login", status_code=303)
        state = secrets.token_urlsafe(16)
        q = urllib.parse.urlencode({
            "client_id": os.getenv("GOOGLE_CLIENT_ID"), "redirect_uri": redirect_uri(request),
            "response_type": "code", "scope": GOOGLE_SCOPES, "access_type": "offline",
            "prompt": "consent", "include_granted_scopes": "true", "state": state})
        r = RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + q, status_code=303)
        r.set_cookie("sm_oauth", f"{state}:{'1' if connect else '0'}", max_age=1800, httponly=True,
                     secure=is_https(request), samesite="lax")
        return r

    @app.get("/auth/google/callback")
    def google_back(request: Request, code: str = "", state: str = "", error: str = ""):
        saved = (request.cookies.get("sm_oauth") or ":").split(":")
        if error or not code or not state or state != saved[0]:
            return RedirectResponse("/login?error=Google+sign-in+didn't+finish.+Please+try+again.", status_code=303)
        try:
            tok = _http_json("https://oauth2.googleapis.com/token", {
                "code": code, "client_id": os.getenv("GOOGLE_CLIENT_ID"),
                "client_secret": os.getenv("GOOGLE_CLIENT_SECRET"), "redirect_uri": redirect_uri(request),
                "grant_type": "authorization_code"}, form=True)
            info = _http_json("https://openidconnect.googleapis.com/v1/userinfo",
                              headers={"Authorization": f"Bearer {tok['access_token']}"})
        except Exception as e:
            print(f"[auth] google exchange failed: {e}")
            return RedirectResponse("/login?error=Google+sign-in+failed.+Please+try+again.", status_code=303)
        if not info.get("email") or not info.get("email_verified", False):
            return RedirectResponse("/login?error=Your+Google+email+isn't+verified.", status_code=303)
        me = current_user(request)
        if not (me and saved[1:] == ["1"]):
            me, _ = store.get_or_create_user(info["email"], info.get("name", ""))
            if not me["name"] and info.get("name"):
                store.update_user(me["id"], name=info["name"][:80])
        granted = tok.get("scope", "")
        if tok.get("refresh_token") and "calendar" in granted:
            store.add_calendar(me["id"], kind="google", label=info["email"].lower(),
                               refresh_token=tok["refresh_token"])
            _busy_cache.pop(me["id"], None)
        dest = "/app/calendars?notice=connected" if saved[1:] == ["1"] else "/app"
        if saved[1:] == ["1"] and "calendar" not in granted:
            dest = ("/app/calendars?error=Google+didn%27t+share+your+calendar.+Try+again+and+tick+the+"
                    "box+that+lets+us+see+when+you%27re+busy.")
        r = signed_in(request, me, dest)
        r.delete_cookie("sm_oauth")
        return r

    # ------------------------------------------------------------ Microsoft (Outlook calendar)
    # Connect-only: Outlook is never a way to sign in, because Microsoft doesn't
    # promise the email it gives us is verified. You must already be signed in.
    def ms_redirect_uri(request):
        return redirect_uri(request).replace("/auth/google/callback", "/auth/microsoft/callback")

    @app.get("/auth/microsoft")
    def microsoft_start(request: Request):
        if not current_user(request):
            return RedirectResponse("/login", status_code=303)
        if not microsoft_ready():
            return RedirectResponse("/app/calendars?error=Outlook+isn't+set+up+yet.", status_code=303)
        state = secrets.token_urlsafe(16)
        q = urllib.parse.urlencode({
            "client_id": os.getenv("MS_CLIENT_ID"), "redirect_uri": ms_redirect_uri(request),
            "response_type": "code", "response_mode": "query", "scope": MS_SCOPES,
            "prompt": "select_account", "state": state})
        r = RedirectResponse(f"{MS_AUTH}/authorize?" + q, status_code=303)
        r.set_cookie("sm_ms_oauth", state, max_age=1800, httponly=True, secure=is_https(request), samesite="lax")
        return r

    @app.get("/auth/microsoft/callback")
    def microsoft_back(request: Request, code: str = "", state: str = "", error: str = ""):
        me = current_user(request)
        if not me:
            return RedirectResponse("/login", status_code=303)
        if error or not code or not state or state != request.cookies.get("sm_ms_oauth"):
            return RedirectResponse("/app/calendars?error=Outlook+didn't+finish+connecting.+Please+try+again.",
                                    status_code=303)
        try:
            tok = _http_json(f"{MS_AUTH}/token", {
                "code": code, "client_id": os.getenv("MS_CLIENT_ID"),
                "client_secret": os.getenv("MS_CLIENT_SECRET"), "redirect_uri": ms_redirect_uri(request),
                "grant_type": "authorization_code", "scope": MS_SCOPES}, form=True)
            info = _http_json("https://graph.microsoft.com/v1.0/me?$select=mail,userPrincipalName,displayName",
                              headers={"Authorization": f"Bearer {tok['access_token']}"})
        except Exception as e:
            print(f"[auth] microsoft exchange failed: {e}"[:300])
            return RedirectResponse("/app/calendars?error=Outlook+connection+failed.+Please+try+again.",
                                    status_code=303)
        if not tok.get("refresh_token"):
            return RedirectResponse("/app/calendars?error=Outlook+didn't+give+lasting+access.+Please+try+again.",
                                    status_code=303)
        label = (info.get("mail") or info.get("userPrincipalName") or "Outlook").lower()[:80]
        store.add_calendar(me["id"], kind="microsoft", label=label, refresh_token=tok["refresh_token"])
        _busy_cache.pop(me["id"], None)
        r = RedirectResponse("/app/calendars?notice=connected", status_code=303)
        r.delete_cookie("sm_ms_oauth")
        return r

    # ------------------------------------------------------------ first-time setup
    @app.get("/app/welcome", response_class=HTMLResponse)
    def welcome(request: Request, error: str = ""):
        u = current_user(request)
        if not u:
            return RedirectResponse("/login", status_code=303)
        suggestion = store.clean_link_name(u["name"] or u["email"].split("@")[0])[:30]
        if handle_problem(suggestion, u):
            suggestion = ""
        inner = ("<div class=steps><span class=on></span><span></span></div>"
                 "<p class=ds-eyebrow>Step 1 of 2</p><h1>Welcome</h1><p class=lede>Two quick things and your booking page is ready.</p>"
                 + (f"<div class=perr>{esc(error)}</div>" if error else "")
                 + "<form method=post action='/app/welcome' style='max-width:none'>"
                 f"<label for=n>Your name</label><input id=n name=name required maxlength=80 value='{esc(u['name'])}'>"
                 "<label for=h>Your link</label>"
                 f"<div class=lname><span>{esc(base_url().split('://')[-1])}/</span>"
                 f"<input id=ln name=handle required maxlength=40 value='{esc(suggestion)}' autocomplete=off></div>"
                 "<div id=lnmsg class=lnmsg></div>"
                 "<label for=tz>Your time zone</label>"
                 f"<select id=tz name=timezone>{zone_options(u['timezone'])}</select>"
                 "<button class=btn type=submit style='width:100%'>Create my page</button></form>")
        script = ("const CHECK='/app/handle-check';" + ui.NAME_JS.replace("'\u2713 /b/'+d.name+' is free'", "'\u2713 '+location.host+'/'+d.name+' is free'")
                  .replace("('/b/'+d.name+': ')", "(d.name+': ')")
                  + "(function(){const t=Intl.DateTimeFormat().resolvedOptions().timeZone,s=document.getElementById('tz');"
                    "if(t&&!document.querySelector('#tz option:checked').dataset.user){if(![...s.options].some(o=>o.value===t))"
                    "{const o=document.createElement('option');o.textContent=t;s.prepend(o)}s.value=t}"
                    "document.getElementById('ln').dispatchEvent(new Event('input'))})();")
        return card("Welcome", inner, script=script)

    @app.get("/app/handle-check")
    def handle_check(request: Request, name: str = "", page: str = ""):
        u = current_user(request)
        if not u:
            return JSONResponse({"ok": False, "reason": "Sign in first", "name": ""}, status_code=401)
        clean = store.clean_link_name(name)
        why = handle_problem(clean, None if page else u) if clean else "Type a name"
        return {"name": clean, "ok": not why, "reason": why}

    @app.post("/app/welcome")
    def welcome_save(request: Request, name: str = Form(...), handle: str = Form(...),
                     timezone_: str = Form("Europe/London", alias="timezone")):
        u = current_user(request)
        if not u:
            return RedirectResponse("/login", status_code=303)
        handle = store.clean_link_name(handle)
        why = handle_problem(handle, u)
        if why:
            return welcome(request, error=f"{handle or 'That link'}: {why}")
        store.update_user(u["id"], name=name.strip()[:80], handle=handle,
                          timezone=timezone_ if valid_zone(timezone_) else "Europe/London")
        if not store.list_pages(u["id"], active_only=False):
            store.add_page(u["id"], slug="intro", title="Intro call", minutes=30)
            store.add_page(u["id"], slug="quick", title="Quick chat", minutes=15)
        return RedirectResponse("/app/calendars?notice=welcome", status_code=303)

    # ------------------------------------------------------------ portal: links
    def user_pages_map(u, cur):
        return {p["slug"]: {"owner_email": cur["email"], "lengths": [p["minutes"]], "label": p["title"]}
                for p in store.list_pages(u["id"], profile_id=cur["id"])}

    @app.get("/app", response_class=HTMLResponse)
    def app_home(request: Request, made: str = "", error: str = "", notice: str = ""):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        zone = ZoneInfo(u["timezone"] or "Europe/London")
        cur = current_profile(request, u)
        mine = account_emails(u)
        page_names = {p["id"]: p["name"] for p in profiles_of(u)}
        upcoming = []
        for m in store.upcoming_for(mine):
            other = next((x["email"] for x in m["people"] if x["email"].lower() not in mine), "")
            start = datetime.fromisoformat(m["start_at"]).replace(tzinfo=timezone.utc).astimezone(zone)
            mins = int((datetime.fromisoformat(m["end_at"]) - datetime.fromisoformat(m["start_at"])).total_seconds() // 60)
            who = (m.get("initiator_name") or "").strip() if other else ""
            n_people = len(m["people"])
            if n_people > 2:
                who = f"{who or other or 'Someone'} + {n_people - 2}"
            gv = [x.get("vote") for x in m["people"] if x.get("role") == "guest"]
            guests = ""
            if len(gv) == 1:
                guests = "Your guest can’t make it" if gv[0] == "no" else "Your guest is still coming"
            elif gv:
                bits = [f"{sum(v == 'yes' for v in gv)} yes", f"{sum(v == 'dont_mind' for v in gv)} don’t mind"]
                if any(v == "no" for v in gv):
                    bits.append(f"{sum(v == 'no' for v in gv)} can’t make it")
                if any(v not in ("yes", "dont_mind", "no") for v in gv):
                    bits.append(f"{sum(v not in ('yes', 'dont_mind', 'no') for v in gv)} no reply yet")
                guests = "Guests: " + " · ".join(bits)
            if len(page_names) > 1 and (m.get("profile_id") or "") in page_names:
                guests = (guests + " · " if guests else "") + "Page: " + page_names[m.get("profile_id") or ""]
            upcoming.append({"id": m["id"], "who": who or other or "Someone", "title": m["title"], "guests": guests,
                             "when": f"{start:%a %d %b} · {start:%H:%M} · {mins} min",
                             "status": "Waiting to confirm" if m["status"] == "pending" else "On"})
        links = []
        for l in [l for l in store.list_links(u["id"]) if (l.get("profile_id") or "") == cur["id"]]:
            if l["mode"] == "once":
                state = "Used" if l["used_at"] else "Once only"
            elif l["mode"] == "days":
                state = ("Expired" if not store.link_open(l) else
                         "Until " + datetime.fromisoformat(l["expires_at"]).strftime("%d %b"))
            else:
                state = "Always on"
            links.append({**l, "state": state, "open": store.link_open(l)})
        pages = {"me": {"owner_email": cur["email"], "lengths": [30]}}
        html_ = ui.portal_page(
            action="/app/links", base_url=base_url(), pages=pages, links=links, upcoming=upcoming,
            made=made, error=error[:200], notice={"defaults": "Saved. New links will start from these settings.",
                                                  "cancelled": "Cancelled. Everyone's been told and it's out of the calendars.",
                                                  "moved": "Done. They've been sent a link to pick a new time."}.get(notice, ""),
            manage_upcoming=True,
            defaults=store.get_settings(f"u:{u['id']}:"), page_path=lambda sl: f"/{cur['handle']}/{sl}",
            standing_pages=user_pages_map(u, cur), standing_title="",
            heading=greeting(u, zone), nav=nav_html(u, "/app", cur), after_heading=all_pages_block(u), subtitle="")
        return HTMLResponse(html_)

    @app.post("/app/links")
    def app_make_link(request: Request, slug: str = Form("me"), minutes: int = Form(30),
                      title: str = Form(""), mode: str = Form("always"), days: int = Form(7),
                      note: str = Form(""), name: str = Form(""), remember: str = Form("")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        if not (5 <= minutes <= 240) or mode not in ("always", "once", "days"):
            return RedirectResponse("/app", status_code=303)
        days = max(1, min(days, 90))
        if remember:
            store.save_settings({"minutes": minutes, "title": title.strip()[:80], "mode": mode, "days": days},
                                prefix=f"u:{u['id']}:")
        name = store.clean_link_name(name)
        if name:
            why = store.link_name_problem(name)
            if why:
                return RedirectResponse("/app?error=" + urllib.parse.quote(f"/b/{name}: {why}"), status_code=303)
        if len(store.list_links(u["id"])) >= 200:
            return RedirectResponse("/app?error=" + urllib.parse.quote("That's 200 links. Remove some first."), status_code=303)
        code = store.create_link(slug="me", minutes=minutes, title=title.strip()[:80] or f"{minutes} minute call",
                                 mode=mode, days=days, note=note.strip()[:200], name=name, user_id=u["id"],
                                 profile_id=current_profile(request, u)["id"])
        return RedirectResponse(f"/app?made={code}", status_code=303)

    @app.get("/app/links/check")
    def app_link_check(request: Request, name: str = ""):
        if not current_user(request):
            return JSONResponse({"ok": False, "reason": "Sign in first", "name": ""}, status_code=401)
        clean = store.clean_link_name(name)
        why = store.link_name_problem(clean) if clean else "Type a name"
        return {"name": clean, "ok": not why, "reason": why}

    @app.post("/app/links/{code}/off")
    def app_link_off(request: Request, code: str):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        l = store.get_link(code)
        if l and l.get("user_id") == u["id"]:
            store.turn_off_link(code)
        return RedirectResponse("/app", status_code=303)

    @app.post("/app/defaults")
    def app_defaults(request: Request, minutes: int = Form(30), title: str = Form(""),
                     mode: str = Form("always"), days: int = Form(7)):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        if 5 <= minutes <= 240 and mode in ("always", "once", "days"):
            store.save_settings({"minutes": minutes, "title": title.strip()[:80], "mode": mode,
                                 "days": max(1, min(days, 90))}, prefix=f"u:{u['id']}:")
        return RedirectResponse("/app?notice=defaults", status_code=303)

    # ------------------------------------------------------------ portal: meeting types
    @app.get("/app/types", response_class=HTMLResponse)
    def app_types(request: Request, error: str = ""):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        cur = current_profile(request, u)
        rows = []
        for p in store.list_pages(u["id"], profile_id=cur["id"]):
            path = f"/{cur['handle']}/{p['slug']}"
            url = base_url() + path
            pv = int(p["cancel_emails"]) if p.get("cancel_emails") is not None else -1
            keen = int(p["keen_check"]) if p.get("keen_check") is not None else 1
            mg = int(p["max_guests"]) if p.get("max_guests") is not None else 5
            qv = int(p["quorum"]) if p.get("quorum") is not None else 0

            def sel(name, options, cur, pid=p["id"]):
                return (f"<select name={name} id={name}{esc(pid)}>" + "".join(
                    f"<option value={v}{' selected' if v == cur else ''}>{esc(t)}</option>" for v, t in options)
                    + "</select>")
            ce_opts = [(1, "On: email everyone it’s off"), (0, "Off: just take it out of calendars")]
            pv = 1 if cancel_emails_on(u, p) else 0
            summary = ("Only if keen" if keen else "Normal booking") + (
                (" · email if it’s off" if pv else " · no email if it’s off") if keen else "") + (
                f" · up to {mg} guest{'s' if mg != 1 else ''}" if mg else " · no guests") + (
                f" · goes ahead with {qv}+ people" if keen and qv else "")
            ce_form = (f"<details class=opts><summary>{esc(summary)}</summary>"
                       f"<form method=post action='/app/types/{esc(p['id'])}/options' class='optform{' normal' if not keen else ''}'>"
                       f"<label for=keen_check{esc(p['id'])}>How it books</label>"
                       + sel("keen_check", [(1, "Only if you’re both keen (default)"),
                                            (0, "Normal booking: booked means booked")], keen).replace(
                           "<select ", "<select onchange=\"this.form.classList.toggle('normal',this.value=='0')\" ", 1)
                       + f"<label for=max_guests{esc(p['id'])}>Guests the booker can add</label>"
                       + sel("max_guests", [(0, "None")] + [(n, f"Up to {n}") for n in (1, 2, 3, 5, 10)], mg)
                       + "<div class=keenonly>"
                       + "<p class=note>You and the booker decide. Guests answer too, and you see how many "
                         "are keen as totals.</p>"
                       + f"<label for=cancel_emails{esc(p['id'])}>Email everyone when it&rsquo;s off</label>"
                       + sel("cancel_emails", ce_opts, pv) + "</div>"
                       + "<p class='note normalnote'>Normal booking: these only apply to the keen check.</p>"
                       + "<button class=sbtn>Save</button></form></details>")
            rows.append(f"<div class=listrow><div><b>{esc(p['title'])}</b> · {p['minutes']} min"
                        f"<div class=sub>{esc(path)}</div>{ce_form}</div><div class=acts style='display:flex;gap:6px'>"
                        f"<button type=button class=sbtn data-copy='{esc(url)}'>Copy link</button>"
                        f"<button type=button class=sbtn data-copy='{esc(ui.embed_code(base_url(), path))}'>Website code</button>"
                        f"<form method=post action='/app/types/{esc(p['id'])}/off' style='margin:0'><button class=sbtn>Remove</button></form>"
                        "</div></div>")
        lens = "".join(f"<label><input type=radio name=minutes value={m}{' checked' if m == 30 else ''}><span>{m} min</span></label>"
                       for m in (15, 20, 30, 45, 60, 90))
        inner = (publink(cur)
                 + f"<div class=panel><h2>Meeting types on {esc(cur['name'])}</h2><p class=note style='margin-top:0'>Each one has its own link "
                   "and shows only on this page. People pick one and book a time.</p>"
                 + ("".join(rows) or "<p class=note>None yet.</p>") + "</div>"
                 "<form class=panel method=post action='/app/types' style='max-width:none'><h2>Add a meeting type</h2>"
                 "<div class=two><div><label class=t for=tt>Name</label><input id=tt name=title required maxlength=60 placeholder='Coffee chat'></div>"
                 "<div><label class=t for=sl>Link ending <span style='font-weight:400;color:var(--muted)'>(optional)</span></label>"
                 f"<div class=lname><span>/{esc(cur['handle'])}/</span><input id=sl name=slug maxlength=40 placeholder='coffee'></div></div></div>"
                 f"<label class=t>Length</label><div class=chips>{lens}</div>"
                 "<label class=t>How it works</label><div class=chips>"
                 "<label><input type=radio name=keen_check value=1 checked><span>Only if keen</span></label>"
                 "<label><input type=radio name=keen_check value=0><span>Normal booking</span></label></div>"
                 "<p class=note style='margin:6px 0 0'>Only if keen: after booking, everyone privately says if they&rsquo;re "
                 "still keen. Normal booking: it just goes in the calendar, like any booking page.</p>"
                 "<label class=t>If it&rsquo;s called off</label>" + cancel_choice_chips(-1, with_default=True)
                 + "<button class=btn type=submit>Add</button></form>"
                 "<style>.opts{margin-top:8px}.opts summary{cursor:pointer;font-size:13px;color:var(--muted)}"
                 ".optform{display:grid;gap:6px;margin-top:10px;max-width:420px}.optform label{font-size:13px;font-weight:600;margin:4px 0 0}"
                 ".optform select{height:38px;padding:0 10px;font-size:14px}.optform .sbtn{justify-self:start;margin-top:6px}"
                 ".keenonly{display:grid;gap:6px}.optform.normal .keenonly{opacity:.45;pointer-events:none}"
                 ".normalnote{display:none;margin:0}.optform.normal .normalnote{display:block}</style>")
        return app_page(u, "/app/types", "Meeting types", inner, error=error, cur=cur)

    @app.post("/app/types")
    def app_types_add(request: Request, title: str = Form(...), slug: str = Form(""), minutes: int = Form(30),
                      cancel_emails: int = Form(-1), keen_check: int = Form(1)):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        cur = current_profile(request, u)
        slug = store.clean_link_name(slug or title)[:40]
        if not (5 <= minutes <= 240):
            return app_types(request, error="Pick a length.")
        if not store.LINK_NAME_RE.match(slug) or slug == "slot":
            return app_types(request, error="The link ending needs 3 to 40 letters, numbers or dashes.")
        if store.get_page(u["id"], slug, profile_id=cur["id"]):
            return app_types(request, error=f"You already have /{cur['handle']}/{slug}.")
        if len(store.list_pages(u["id"], profile_id=cur["id"])) >= 20:
            return app_types(request, error="That's 20 meeting types. Remove one first.")
        store.add_page(u["id"], slug=slug, title=title.strip()[:60], minutes=minutes,
                       cancel_emails=cancel_emails if cancel_emails in (-1, 0, 1) else -1,
                       keen_check=0 if keen_check == 0 else 1, profile_id=cur["id"])
        return RedirectResponse("/app/types", status_code=303)

    @app.post("/app/types/{pid}/options")
    def app_types_options(request: Request, pid: str, keen_check: int = Form(1), max_guests: int = Form(5),
                          quorum: int = Form(0), cancel_emails: int = Form(-1)):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        store.update_page(u["id"], pid, keen_check=0 if keen_check == 0 else 1,
                          max_guests=max(0, min(max_guests, 10)), quorum=0,
                          cancel_emails=cancel_emails if cancel_emails in (-1, 0, 1) else -1)
        return RedirectResponse("/app/types?notice=saved", status_code=303)

    @app.post("/app/types/{pid}/cancel-emails")
    def app_types_cancel_emails(request: Request, pid: str, cancel_emails: int = Form(-1)):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        if cancel_emails in (-1, 0, 1):
            store.set_page_cancel_emails(u["id"], pid, cancel_emails)
        return RedirectResponse("/app/types", status_code=303)

    @app.post("/app/types/{pid}/off")
    def app_types_off(request: Request, pid: str):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        store.remove_page(u["id"], pid)
        return RedirectResponse("/app/types", status_code=303)

    # ------------------------------------------------------------ portal: calendars
    CAL_ICON = ("<svg viewBox='0 0 24 24' aria-hidden='true'><rect x='3' y='5' width='18' height='16' rx='2'/>"
                "<path d='M3 10h18M8 3v4M16 3v4'/></svg>")
    LINK_ICON = ("<svg viewBox='0 0 24 24' aria-hidden='true'><path d='M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1'/>"
                 "<path d='M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1'/></svg>")
    CHEV = "<svg class=chev viewBox='0 0 24 24' aria-hidden='true'><path d='m9 6 6 6-6 6'/></svg>"

    def connect_buttons():
        out = ""
        if google_ready():
            out += (f"<a class=cbtn href='/auth/google?connect=1'><span class='ic g'>{CAL_ICON}</span>"
                    f"<span class=tx><b>Google Calendar</b><span>Gmail and Google Workspace</span></span>{CHEV}</a>")
        if microsoft_ready():
            out += (f"<a class=cbtn href='/auth/microsoft'><span class='ic o'>{CAL_ICON}</span>"
                    f"<span class=tx><b>Outlook Calendar</b><span>Outlook, Hotmail and Microsoft 365</span></span>{CHEV}</a>")
        return out

    def ics_form(open_=False):
        return ("<details class=icsbox" + (" open" if open_ else "") + "><summary>Apple, Fastmail or another calendar? Paste its link</summary>"
                "<form method=post action='/app/calendars' style='max-width:none'>"
                "<div class=two><div><label class=t for=u>Calendar address</label>"
                "<input id=u name=url required placeholder='https://.../calendar.ics'></div>"
                "<div><label class=t for=lb>Name</label><input id=lb name=label maxlength=60 placeholder='Work'></div></div>"
                "<ul class=note style='margin:12px 0 0;padding-left:18px'>"
                "<li><b>iCloud:</b> Calendar app &rarr; share the calendar &rarr; Public Calendar &rarr; copy link.</li>"
                "<li><b>Google:</b> Settings &rarr; your calendar &rarr; &ldquo;Secret address in iCal format&rdquo;.</li>"
                "<li><b>Outlook:</b> Settings &rarr; Calendar &rarr; Shared calendars &rarr; Publish &rarr; copy the ICS link.</li></ul>"
                "<button class=btn type=submit>Add calendar</button></form></details>")

    PRIVACY_NOTE = (f"<div class=pnote>{design.LOCK}<span>We only see when you&rsquo;re busy or free. "
                    "Never meeting names, guests or notes.</span></div>")

    # ------------------------------------------------------------ portal: calendars
    @app.get("/app/calendars", response_class=HTMLResponse)
    def app_calendars(request: Request, notice: str = "", error: str = ""):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        cals = store.list_calendars(u["id"])
        msg = (f"<div class=perr>{esc(error)}</div>" if error else "")
        if notice in ("connected", "added"):
            last = cals[-1] if cals else None
            what = {"google": "Google Calendar", "microsoft": "Outlook"}.get(last["kind"], "Your calendar") if last else "Your calendar"
            msg += (f"<div class=ds-banner><span class=tick>{design.CHECK}</span>"
                    f"<span>{what} is connected. Your booking page now checks it too.</span></div>")
        if not cals:
            lead = ("Step 2 of 2 \u00b7 takes 10 seconds" if notice == "welcome" else "Takes 10 seconds")
            inner = ("<div class=calsplit><section class=calpitch>"
                     f"<div class=chip><span class=dot></span>{lead}</div>"
                     "<h1>Bring all your calendars into one.</h1>"
                     "<p>Connect once. People only see times when you&rsquo;re free in every calendar, "
                     "so double bookings stop happening.</p>"
                     "<div class=daydemo><div class=dh><span>Tuesday</span><span>9:00 to 17:00</span></div>"
                     "<div class=dg><span>Work</span><div class=bar><i style='left:10%;width:22%' class=b></i><i style='left:60%;width:12%' class=b></i></div>"
                     "<span>Personal</span><div class=bar><i style='left:40%;width:14%' class=o></i></div>"
                     "<span class=fr>You&rsquo;re free</span><div class='bar free'><i style='left:0;width:10%'></i><i style='left:32%;width:8%'></i>"
                     "<i style='left:54%;width:6%'></i><i style='left:72%;width:28%'></i></div></div></div></section>"
                     "<section class='panel calbox'><h2>Connect a calendar</h2>"
                     + connect_buttons() + ics_form()
                     + "<div class=callist style='margin-top:18px'>" + holiday_row(u, CAL_ICON) + "</div>"
                     + PRIVACY_NOTE + "</section></div>")
            return app_page(u, "/app/calendars", "", f"{msg}{inner}", error="", cur=current_profile(request, u))
        rows = []
        for c in cals:
            kind = {"google": "Google Calendar", "microsoft": "Outlook"}.get(c["kind"], "Calendar link")
            ic = {"google": "g", "microsoft": "o"}.get(c["kind"], "l")
            icon = CAL_ICON if c["kind"] in ("google", "microsoft") else LINK_ICON
            ok = not c["last_error"]
            status = ("<span class='tagp on'><span class=dot></span>Connected</span>" if ok
                      else "<span class='tagp bad'>Can&rsquo;t read it</span>")
            sub = esc(c["label"] or "") if c["kind"] != "ics" or not c["label"] else esc(c["label"])
            err = (f"<div class=err title='{esc(c['last_error'][:300])}'>{esc(friendly_calendar_error(c['kind'], c['last_error']))}</div>"
                   if c["last_error"] else "")
            rows.append(f"<div class=calrow><span class='ic {ic}'>{icon}</span>"
                        + (f"<div class=tx><b>{esc(c['label'])}</b><span>{esc(kind)}</span>{err}</div>{status}"
                           if c["kind"] == "ics" and c["label"] else
                           f"<div class=tx><b>{esc(kind)}</b><span>{sub}</span>{err}</div>{status}")
                        + f"<form method=post action='/app/calendars/{esc(c['id'])}/off' style='margin:0'>"
                        "<button class=sbtn>Remove</button></form></div>")
        adds = ""
        if google_ready():
            adds += "<a class=addpill href='/auth/google?connect=1'>+ Google</a>"
        if microsoft_ready():
            adds += "<a class=addpill href='/auth/microsoft'>+ Outlook</a>"
        adds += "<a class=addpill href='#' onclick=\"document.querySelector('.icsbox').open=true;return false\">+ Calendar link</a>"
        inner = (f"<div class=calwrap>{msg}<h1 class=big>Your calendars</h1>"
                 f"<div class='panel callist'>{''.join(rows)}{holiday_row(u, CAL_ICON)}</div>"
                 f"<div class=addrow>{adds}</div>{ics_form()}"
                 f"<a class=btn href='/{esc(u['handle'])}' target=_blank>See my booking page</a>{PRIVACY_NOTE}</div>")
        return app_page(u, "/app/calendars", "", inner, cur=current_profile(request, u))

    @app.post("/app/calendars/holidays")
    def app_holidays(request: Request, holidays: str = Form("auto")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        if holidays in ("auto", "off") or holidays in HOLIDAY_COUNTRIES:
            store.update_user(u["id"], holidays=holidays)
            _busy_cache.pop(u["id"], None)
        return RedirectResponse("/app/calendars", status_code=303)

    @app.post("/app/meetings/{mid}/cancel")
    def app_meeting_cancel(request: Request, mid: str, move: str = Form("")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        m = store.get_meeting(mid)
        mine = m and any(p["email"].lower() in account_emails(u) and p["role"] == "invitee"
                         for p in store.get_participants(mid))
        if mine and ctx["cancel_meeting"](mid, by_host=True, move=move == "1"):
            _busy_cache.pop(u["id"], None)
            note = "moved" if move == "1" else "cancelled"
            return RedirectResponse(f"/app?notice={note}", status_code=303)
        return RedirectResponse("/app", status_code=303)

    @app.post("/app/calendars")
    def app_calendars_add(request: Request, url: str = Form(...), label: str = Form("")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        url = url.strip()
        if url.startswith("webcal://"):
            url = "https://" + url[len("webcal://"):]
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or not parsed.netloc or re.match(r"^(localhost|127\.|10\.|192\.168\.|169\.254\.|\[)", parsed.netloc):
            return app_calendars(request, error="That doesn't look like a calendar link. It should start with https://")
        if len(store.list_calendars(u["id"])) >= 10:
            return app_calendars(request, error="That's 10 calendars. Disconnect one first.")
        now = datetime.now(timezone.utc)
        try:
            read_calendar({"kind": "ics", "label": label or "Calendar", "url": url}, now, now + timedelta(days=7))
        except Exception:
            return app_calendars(request, error="We couldn't read that link. Check it's the private iCal (.ics) address.")
        store.add_calendar(u["id"], kind="ics", label=label.strip()[:60] or parsed.netloc, url=url)
        _busy_cache.pop(u["id"], None)
        return RedirectResponse("/app/calendars?notice=added", status_code=303)

    @app.post("/app/calendars/{cid}/off")
    def app_calendars_off(request: Request, cid: str):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        store.remove_calendar(u["id"], cid)
        _busy_cache.pop(u["id"], None)
        return RedirectResponse("/app/calendars", status_code=303)

    # ------------------------------------------------------------ portal: hours & profile
    @app.get("/app/settings", response_class=HTMLResponse)
    def app_settings(request: Request, notice: str = "", error: str = ""):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        start, _, end = (u["hours"] or "09:00-17:00").partition("-")
        on = {int(x) for x in (u["workdays"] or "").split(",") if x.strip().isdigit()}
        days = "".join(f"<label><input type=checkbox name=workdays value={i}{' checked' if i in on else ''}><span>{d}</span></label>"
                       for i, d in enumerate(DAYS, 1))
        inner = ("<form class=panel method=post action='/app/settings' style='max-width:none'>"
                 "<h2>Your first page</h2><p class=note style='margin-top:0'>Other pages are under "
                 "<a href='/app/pages'>Pages</a>. Hours, calendars and reminders below apply to all your pages.</p><div class=two>"
                 f"<div><label class=t for=n>Your name</label><input id=n name=name required maxlength=80 value='{esc(u['name'])}'></div>"
                 f"<div><label class=t for=ln>Your link</label><div class=lname><span>{esc(base_url().split('://')[-1])}/</span>"
                 f"<input id=ln name=handle required maxlength=40 value='{esc(u['handle'])}' autocomplete=off></div>"
                 "<div id=lnmsg class=lnmsg></div></div></div>"
                 "<h2 style='margin-top:28px'>When people can book you</h2>"
                 f"<label class=t>Days</label><div class=days7>{days}</div>"
                 "<div class=two>"
                 f"<div><label class=t for=hs>From</label><input id=hs name=start type=time value='{esc(start)}'></div>"
                 f"<div><label class=t for=he>Until</label><input id=he name=end type=time value='{esc(end)}'></div></div>"
                 f"<label class=t for=tz>Time zone</label><select id=tz name=timezone>{zone_options(u['timezone'])}</select>"
                 "<div class=two>"
                 f"<div><label class=t for=mn>Minimum notice (hours)</label><input id=mn name=min_notice_hours type=number min=0 max=336 value={int(u['min_notice_hours'])}></div>"
                 f"<div><label class=t for=bf>Gap between meetings (minutes)</label><input id=bf name=buffer_min type=number min=0 max=120 value={int(u['buffer_min'])}></div></div>"
                 f"<label class=t for=da>How far ahead people can book (days)</label><input id=da name=days_ahead type=number min=1 max=90 value={int(u['days_ahead'])}>"
                 f"<label class=t for=dm>Most meetings in a day <span style='font-weight:400;color:var(--muted)'>(0 = no limit)</span></label>"
                 f"<input id=dm name=daily_max type=number min=0 max=20 value={int(u.get('daily_max') or 0)}>"
                 "<h2 style='margin-top:28px'>&ldquo;Still keen?&rdquo; reminders</h2>"
                 "<p class=note style='margin-top:0'>Sent only to people who haven&rsquo;t answered yet.</p>"
                 + "<div class=chips>" + "".join(
                     f"<label><input type=radio name=nudges value='{v}'{' checked' if (u.get('nudges') if u.get('nudges') is not None else '24,2') == v else ''}><span>{t}</span></label>"
                     for v, t in (("24,2", "A day before and 2 hours before"), ("24", "A day before"),
                                  ("2", "2 hours before"), ("", "No reminders"))) + "</div>"
                 "<h2 style='margin-top:28px'>When a meeting is called off</h2>"
                 + cancel_choice_chips(int(u["cancel_emails"]) if "cancel_emails" in u.keys() else 1)
                 + "<p class=note>Either way, it comes out of both calendars. Calendar apps may still show a small "
                   "&ldquo;event removed&rdquo; note. You can change this for each meeting type too.</p>"
                 "<button class=btn type=submit>Save</button></form>")
        script = "const CHECK='/app/handle-check';" + ui.NAME_JS.replace("'\u2713 /b/'+d.name+' is free'", "'\u2713 '+location.host+'/'+d.name+' is free'").replace("('/b/'+d.name+': ')", "(d.name+': ')")
        return app_page(u, "/app/settings", "Hours & profile", inner, script=script, cur=current_profile(request, u),
                        notice="Saved." if notice == "saved" else "", error=error)

    @app.post("/app/settings")
    def app_settings_save(request: Request, name: str = Form(...), handle: str = Form(...),
                          start: str = Form("09:00"), end: str = Form("17:00"),
                          timezone_: str = Form("Europe/London", alias="timezone"),
                          workdays: list[str] = Form([]), min_notice_hours: int = Form(12),
                          buffer_min: int = Form(15), days_ahead: int = Form(21), cancel_emails: str = Form(""),
                          nudges: str = Form("-"), daily_max: str = Form("")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        handle = store.clean_link_name(handle)
        why = handle_problem(handle, u)
        if why:
            return app_settings(request, error=f"{handle or 'That link'}: {why}")
        if not (re.match(r"^\d\d:\d\d$", start) and re.match(r"^\d\d:\d\d$", end) and start < end):
            return app_settings(request, error="Check your hours: 'until' must be after 'from'.")
        days = sorted({int(d) for d in workdays if d.isdigit() and 1 <= int(d) <= 7})
        if not days:
            return app_settings(request, error="Pick at least one day.")
        store.update_user(u["id"], name=name.strip()[:80], handle=handle, hours=f"{start}-{end}",
                          timezone=timezone_ if valid_zone(timezone_) else u["timezone"],
                          workdays=",".join(map(str, days)), min_notice_hours=max(0, min(min_notice_hours, 336)),
                          buffer_min=max(0, min(buffer_min, 120)), days_ahead=max(1, min(days_ahead, 90)))
        if cancel_emails in ("0", "1"):
            store.update_user(u["id"], cancel_emails=int(cancel_emails))
        if nudges in ("24,2", "24", "2", ""):
            store.update_user(u["id"], nudges=nudges)
        if daily_max.strip().isdigit():
            store.update_user(u["id"], daily_max=max(0, min(int(daily_max), 20)))
        return RedirectResponse("/app/settings?notice=saved", status_code=303)

    # ------------------------------------------------------------ portal: several booking pages
    EMAIL_OK = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]{2,}$")

    def send_page_confirm(u, prof, email):
        token = store.make_profile_code(prof["id"], email)
        link = f"{base_url()}/pages/confirm/{token}"
        host = base_url().split("://")[-1]
        who = (u["name"] or "Someone").strip()
        text = (f"{who} wants to use {email} for the booking page {host}/{prof['handle']} "
                f"({prof['name']}).\n\nConfirm it: {link}\n\nIf this wasn't you, ignore this email "
                "and the page stays off. The link works for 24 hours.\n")
        body_html = design.email_html(
            heading="Confirm this email",
            intro=(f"{esc(who)} wants to use <b>{esc(email)}</b> for the booking page "
                   f"<b>{esc(host)}/{esc(prof['handle'])}</b> ({esc(prof['name'])}). Invites for meetings "
                   "booked on it will come to this address."),
            buttons=[("Confirm", link, "primary")],
            note="If this wasn&rsquo;t you, ignore this email and the page stays off. The link works for 24 hours.")
        try:
            sender().send(email, f"Confirm {email} for {prof['name']}", text, body_html=body_html)
        except Exception as e:  # noqa: BLE001
            print(f"[email] page confirm failed: {e!r}"[:300], flush=True)

    def own_profile(u, pid):
        prof = store.get_profile(pid)
        return prof if prof and prof["user_id"] == u["id"] and prof["active"] else None

    @app.get("/app/use/{handle}")
    def app_use(request: Request, handle: str, next: str = ""):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        prof = None
        for p in profiles_of(u):
            if p["handle"] == handle.lower():
                prof = p
        back = next if re.fullmatch(r"/app(/[a-z]+)?", next or "") else ""
        if not back:
            ref = urllib.parse.urlparse(request.headers.get("referer", "")).path
            back = ref if re.fullmatch(r"/app(/(types|calendars|settings|pages))?", ref or "") else "/app/types"
        r = RedirectResponse(back, status_code=303)
        if prof:
            r.set_cookie(PAGE_COOKIE, prof["id"], max_age=365 * 86400, httponly=True,
                         secure=is_https(request), samesite="lax")
        return r

    @app.get("/app/pages", response_class=HTMLResponse)
    def app_pages(request: Request, notice: str = "", error: str = ""):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        cur = current_profile(request, u)
        rows = []
        for p in profiles_of(u):
            url = f"{base_url()}/{p['handle']}"
            live = is_live(p)
            n_types = len(store.list_pages(u["id"], profile_id=p["id"]))
            acts = (f"<button type=button class=sbtn data-copy='{esc(url)}'>Copy link</button>"
                    f"<a class=sbtn href='/app/use/{esc(p['handle'])}?next=/app/types'>Meeting types</a>")
            extra = ""
            if not p.get("first"):
                if not live:
                    acts += (f"<form method=post action='/app/pages/{esc(p['id'])}/resend' style='margin:0'>"
                             "<button class=sbtn>Resend</button></form>")
                extra = (f"<details class=opts><summary>Edit or remove</summary>"
                         f"<form method=post action='/app/pages/{esc(p['id'])}/edit' class=optform>"
                         f"<label for=pn{esc(p['id'])}>Name</label><input id=pn{esc(p['id'])} name=name maxlength=80 value='{esc(p['name'])}'>"
                         f"<label for=pe{esc(p['id'])}>Invites go to</label><input id=pe{esc(p['id'])} name=email type=email maxlength=200 value='{esc(p['email'])}'>"
                         "<p class=note style='margin:0'>A new email only takes over once it&rsquo;s confirmed.</p>"
                         "<button class=sbtn>Save</button></form>"
                         f"<form method=post action='/app/pages/{esc(p['id'])}/remove' style='margin-top:10px'>"
                         "<button class=sbtn>Remove this page</button></form>"
                         "<p class=note style='margin:4px 0 0'>Its link stops taking bookings. Meetings already booked carry on.</p></details>")
            state = ("<span class='tagp on'>Live</span>" if live else "<span class='tagp wait'>Not live yet</span>")
            rows.append(f"<div class=listrow><div><b>{esc(p['name'])}</b> {state}"
                        f"<div class=sub>{esc(url.split('://')[-1])} · invites go to {esc(p['email'])}"
                        f" · {n_types} meeting type{'' if n_types == 1 else 's'}</div>"
                        + ("" if live else f"<div class=sub>We sent a confirm link to {esc(p['email'])}. "
                                           "The page goes live when it&rsquo;s pressed.</div>")
                        + f"{extra}</div><div class=acts style='display:flex;gap:6px;flex-wrap:wrap'>{acts}</div></div>")
        inner = ("<div class=panel><p class=note style='margin-top:0'>Each page has its own link, name, "
                 "invite email and meeting types, for example one per company. All your calendars count as busy on every "
                 "page, so you can&rsquo;t be double-booked. People on one page never see your other pages.</p>"
                 + "".join(rows) +
                 (f"<a class=btn href='/app/pages/new' style='margin-top:14px;display:inline-flex;align-items:center;justify-content:center'>Add a page</a>"
                  if len(profiles_of(u)) < store.MAX_PROFILES + 1 else
                  "<p class=note>That&rsquo;s the most pages for one account.</p>")
                 + "</div><style>.opts{margin-top:8px}.opts summary{cursor:pointer;font-size:13px;color:var(--muted)}"
                 ".optform{display:grid;gap:6px;margin-top:10px;max-width:420px}.optform label{font-size:13px;font-weight:600;margin:4px 0 0}"
                 ".optform .sbtn{justify-self:start;margin-top:6px}</style>")
        msg = {"sent": "Sent. Press the link in that inbox to put the page live.",
               "removed": "Removed. Its link no longer takes bookings.", "saved": "Saved.",
               "check": "We sent a confirm link to the new email. The old one keeps working until it's pressed."}.get(notice, "")
        return app_page(u, "/app/pages", "Your pages", inner, notice=msg, error=error, cur=cur)

    def new_page_form(u, error="", name="", handle="", email=""):
        host = base_url().split("://")[-1]
        inner = ("<h1>Add a page</h1><p class=lede>A separate booking page, for example for a company. "
                 "It uses your calendars and hours, and has its own link, name and meeting types.</p>"
                 + (f"<div class=perr>{esc(error)}</div>" if error else "")
                 + "<form method=post action='/app/pages/new' style='max-width:none'>"
                 f"<label for=n>Page name</label><input id=n name=name required maxlength=80 value='{esc(name)}' placeholder='Harbour Labs'>"
                 "<label for=ln>Link</label>"
                 f"<div class=lname><span>{esc(host)}/</span><input id=ln name=handle required maxlength=40 value='{esc(handle)}' autocomplete=off></div>"
                 "<div id=lnmsg class=lnmsg></div>"
                 f"<label for=e>Invites go to</label><input id=e name=email type=email required maxlength=200 value='{esc(email)}' placeholder='you@company.com'>"
                 "<p class=note>We&rsquo;ll email this address a link to confirm it. The page goes live once it&rsquo;s pressed.</p>"
                 "<button class=btn type=submit style='width:100%'>Create page</button></form>"
                 "<p class=note style='margin-top:14px'><a href='/app/pages'>Back to your pages</a></p>")
        script = ("const CHECK='/app/handle-check?page=1';" + ui.NAME_JS
                  .replace("'✓ /b/'+d.name+' is free'", "'✓ '+location.host+'/'+d.name+' is free'")
                  .replace("('/b/'+d.name+': ')", "(d.name+': ')")
                  .replace("CHECK+'?name='", "CHECK+'&name='"))
        return card("Add a page", inner, script=script)

    @app.get("/app/pages/new", response_class=HTMLResponse)
    def app_pages_new(request: Request):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        return new_page_form(u)

    @app.post("/app/pages/new", response_class=HTMLResponse)
    def app_pages_create(request: Request, name: str = Form(""), handle: str = Form(""), email: str = Form("")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        name, email = name.strip()[:80], email.strip().lower()[:200]
        clean = store.clean_link_name(handle)
        why = handle_problem(clean, None)
        if not name:
            return new_page_form(u, "Give the page a name.", name, handle, email)
        if why:
            msg = ("That link is taken" if why == "Already taken" else
                   "You can't use that link" if why == "That one's reserved" else why)
            return new_page_form(u, f"{clean or handle or 'That link'}: {msg}", name, handle, email)
        if not EMAIL_OK.match(email):
            return new_page_form(u, "Check the email address.", name, handle, email)
        if len(store.list_profiles(u["id"])) >= store.MAX_PROFILES:
            return new_page_form(u, "That's the most pages for one account.", name, handle, email)
        if limited(request, "newpage", 20):
            return new_page_form(u, "Too many new pages from here. Try again in an hour.", name, handle, email)
        pid = store.add_profile(u["id"], handle=clean, name=name, email=email)
        store.add_page(u["id"], slug="intro", title="Intro call", minutes=30, profile_id=pid)
        store.add_page(u["id"], slug="quick", title="Quick chat", minutes=15, profile_id=pid)
        prof = store.get_profile(pid)
        if email == u["email"]:
            # the address you signed in with is already proven
            store.update_profile(u["id"], pid, email_confirmed_at=datetime.utcnow().isoformat())
            r = RedirectResponse("/app/pages?notice=saved", status_code=303)
        else:
            send_page_confirm(u, prof, email)
            inner = (f"<h1 style='overflow-wrap:anywhere'>Check {esc(email)}</h1><p class=lede>We sent a confirm link to <b>{esc(email)}</b>. "
                     f"<b>{esc(base_url().split('://')[-1])}/{esc(clean)}</b> is <b>Not live yet</b>: "
                     "it goes live once the link is pressed.</p>"
                     "<p class=note>Nothing arrived? Check spam, or press Resend on your pages list.</p>"
                     "<div style='margin-top:18px'><a class=btn href='/app/pages'>Go to your pages</a></div>")
            r = card("Check your email", inner)
        r.set_cookie(PAGE_COOKIE, pid, max_age=365 * 86400, httponly=True, secure=is_https(request), samesite="lax")
        _busy_cache.pop(u["id"], None)
        return r

    @app.post("/app/pages/{pid}/resend")
    def app_pages_resend(request: Request, pid: str):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        prof = own_profile(u, pid)
        if not prof:
            return RedirectResponse("/app/pages", status_code=303)
        since = (datetime.utcnow() - timedelta(hours=1)).isoformat()
        if store.count_profile_codes_since(pid, since) >= 3:
            return RedirectResponse("/app/pages?error=" + urllib.parse.quote(
                "That's 3 emails this hour. Try again later."), status_code=303)
        send_page_confirm(u, prof, prof["email"])
        return RedirectResponse("/app/pages?notice=sent", status_code=303)

    @app.post("/app/pages/{pid}/edit")
    def app_pages_edit(request: Request, pid: str, name: str = Form(""), email: str = Form("")):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        prof = own_profile(u, pid)
        if not prof:
            return RedirectResponse("/app/pages", status_code=303)
        if name.strip():
            store.update_profile(u["id"], pid, name=name.strip()[:80])
        email = email.strip().lower()[:200]
        if email and email != prof["email"]:
            if not EMAIL_OK.match(email):
                return RedirectResponse("/app/pages?error=Check+the+email+address.", status_code=303)
            if email == u["email"]:
                store.update_profile(u["id"], pid, email=email, email_confirmed_at=datetime.utcnow().isoformat())
            else:
                since = (datetime.utcnow() - timedelta(hours=1)).isoformat()
                if store.count_profile_codes_since(pid, since) >= 3:
                    return RedirectResponse("/app/pages?error=" + urllib.parse.quote(
                        "That's 3 emails this hour. Try again later."), status_code=303)
                if not is_live(prof):  # not live yet: just switch which address gets confirmed
                    store.update_profile(u["id"], pid, email=email)
                send_page_confirm(u, prof, email)
                _busy_cache.pop(u["id"], None)
                return RedirectResponse("/app/pages?notice=check", status_code=303)
        _busy_cache.pop(u["id"], None)
        return RedirectResponse("/app/pages?notice=saved", status_code=303)

    @app.post("/app/pages/{pid}/remove")
    def app_pages_remove(request: Request, pid: str):
        u, redirect = need_user(request)
        if redirect:
            return redirect
        if own_profile(u, pid):
            store.remove_profile(u["id"], pid)
        r = RedirectResponse("/app/pages?notice=removed", status_code=303)
        if request.cookies.get(PAGE_COOKIE) == pid:
            r.delete_cookie(PAGE_COOKIE)
        return r

    @app.get("/pages/confirm/{token}", response_class=HTMLResponse)
    def page_confirm(token: str):
        # never confirm on GET: mail scanners open links
        row = store.peek_profile_code(token)
        prof = store.get_profile(row["profile_id"]) if row else None
        if not row or not prof or not prof["active"]:
            return card("Link expired", "<h1>That link has expired</h1><p class=lede>Ask for a new one from "
                        "the Pages screen (press Resend).</p>")
        host = base_url().split("://")[-1]
        inner = (f"<h1>Confirm this email</h1><p class=lede>Use <b>{esc(row['email'])}</b> for the booking page "
                 f"<b>{esc(host)}/{esc(prof['handle'])}</b> ({esc(prof['name'])})? Invites for meetings booked on it "
                 "will come here.</p>"
                 f"<form method=post action='/pages/confirm/{esc(token)}' style='max-width:none'>"
                 "<button class=btn type=submit style='width:100%'>Confirm</button></form>")
        return card("Confirm this email", inner)

    @app.post("/pages/confirm/{token}", response_class=HTMLResponse)
    def page_confirm_finish(token: str):
        prof = store.use_profile_code(token)
        if not prof:
            return card("Link expired", "<h1>That link has expired</h1><p class=lede>Ask for a new one from "
                        "the Pages screen (press Resend).</p>")
        _busy_cache.pop(prof["user_id"], None)
        host = base_url().split("://")[-1]
        return card("Page is live", f"<h1>{esc(host)}/{esc(prof['handle'])} is live</h1>"
                    f"<p class=lede>Invites for meetings booked on it will go to <b>{esc(prof['email'])}</b>.</p>"
                    f"<div style='margin-top:18px'><a class=btn href='/{esc(prof['handle'])}'>See the page</a></div>")

    # ------------------------------------------------------------ public booking for users
    def resolve_user(handle, slug):
        u, prof = resolve_handle(handle)
        if not u or not is_live(prof):
            return None
        p = store.get_page(u["id"], slug, profile_id=prof["id"])  # only this page's own types
        if not p:
            return None
        booking, settings = booking_for(u, minutes=p["minutes"], title=p["title"], page=p, profile=prof)
        return booking, settings, f"/{prof['handle']}/{p['slug']}", None

    def resolve_user_link(link):
        u = store.get_user(link["user_id"])
        if not u or not u["handle"]:
            return None
        prof = first_profile(u)
        if link.get("profile_id"):
            prof = store.get_profile(link["profile_id"])
            if not prof or prof["user_id"] != u["id"] or not prof["active"] or not is_live(prof):
                return None
        return booking_for(u, minutes=link["minutes"], title=link["title"], profile=prof)

    ctx.update(resolve_user=resolve_user, resolve_user_link=resolve_user_link)

    @app.get("/{handle}", response_class=HTMLResponse)
    def profile(handle: str, embed: str = ""):
        u, prof = resolve_handle(handle)
        if not u:
            inner = ("<h1>We can&rsquo;t find that page</h1>"
                     "<p class=lede>The link may be mistyped, or the booking page has moved. "
                     "Check the link you were sent.</p>"
                     "<div style='margin-top:28px'><a class='ds-btn ghost' href='/'>Go to the home page</a></div>")
            return HTMLResponse(design.simple_page("Not found", inner), status_code=404)
        look = {"embed": embed == "1", "theme": ""}
        q = ui.look_query(look)
        name = prof["name"] or prof["handle"]
        if not is_live(prof):
            inner = (f"<h1>{esc(name)}</h1><p class=lede>This page isn&rsquo;t taking bookings yet. "
                     "Check back soon, or ask for another link.</p>")
            return HTMLResponse(design.simple_page(f"Book {name}", inner))
        items = "".join(
            f"<a class=typecard href='/{esc(prof['handle'])}/{esc(p['slug'])}{('?' + q.lstrip('&')) if q else ''}'>"
            f"<b>{esc(p['title'])}</b><span>{p['minutes']} min</span></a>"
            for p in store.list_pages(u["id"], profile_id=prof["id"]))
        body = ("<style>.typecard{display:flex;justify-content:space-between;align-items:center;border:1px solid var(--line);"
                "border-radius:14px;padding:18px 20px;text-decoration:none;margin-top:10px;background:#fff}"
                ".typecard:hover{border-color:var(--ink)}.typecard span{color:var(--muted);font-size:14px}</style>"
                "<div class=shell><div style='width:100%;max-width:560px'><div class='card narrow' style='text-align:left;align-items:stretch;max-width:none'>"
                f"<div class=avatar>{esc(name[:1].upper())}</div><div class=owner>{esc(name)}</div>"
                "<h1>Book a time</h1>"
                + (items or "<p class=note>No meeting types yet.</p>")
                + "<div class=keen style='margin-top:22px'><b>Only if you&rsquo;re both keen</b>After booking, you each answer "
                  "privately. If either of you says no, it quietly cancels for both.</div></div>" + ui.FOOT + "</div></div>")
        return HTMLResponse(ui.page(f"Book {name}", body, look=look))

    @app.get("/{handle}/{slug}", response_class=HTMLResponse)
    def user_pick(handle: str, slug: str, len: int = 0, embed: str = "", theme: str = "", move: str = ""):
        if handle.lower() in RESERVED:
            return ctx["closed_page"]()
        return ctx["show_pick"]("user", (handle.lower(), slug.lower()), len, embed, theme, move=move)

    @app.get("/{handle}/{slug}/slot", response_class=HTMLResponse)
    def user_form(handle: str, slug: str, start: str, len: int = 30, embed: str = "", theme: str = "", move: str = ""):
        if handle.lower() in RESERVED:
            return ctx["closed_page"]()
        return ctx["show_form"]("user", (handle.lower(), slug.lower()), start, len, embed, theme, move=move)

    @app.post("/{handle}/{slug}", response_class=HTMLResponse)
    def user_submit(request: Request, handle: str, slug: str, start: str = Form(...), length: int = Form(30),
                    name: str = Form(...), email: str = Form(...), title: str = Form(""),
                    where_type: str = Form("video"), where_text: str = Form(""),
                    embed: str = Form(""), theme: str = Form(""), guests: str = Form(""), move: str = Form("")):
        if handle.lower() in RESERVED:
            return ctx["closed_page"]()
        r = ctx["do_submit"]("user", (handle.lower(), slug.lower()), request, start, length, name, email,
                             title, where_type, where_text, embed, theme, guests=guests[:2000], move=move[:80])
        u, _ = resolve_handle(handle)
        if u:
            _busy_cache.pop(u["id"], None)
        return r


# ---------------------------------------------------------------- policy pages
def ui_privacy():
    return """<div class=prose><h1>Privacy</h1><p class=note>Last updated 29 November 2026</p>
<p>Schr&ouml;dinger&rsquo;s Meeting (schrodingersmeeting.com and onlyifkeen.com) is run by MVRX Labs. This page explains what we keep and why, in plain words.</p>
<h2>What we keep</h2><ul>
<li><b>Your account:</b> your email address, your name, your link and your booking settings.</li>
<li><b>Your calendars:</b> if you connect Google Calendar or Outlook Calendar, we keep a token that lets us ask Google or Microsoft when you are <b>busy or free</b>. For Outlook, Microsoft only offers a permission called &ldquo;read your calendars&rdquo;, but we only ask it for the start and end time of each event and whether it marks you busy. We never fetch or keep the names, guests or details of your events. If you paste a calendar link instead, we keep that link and read it only to find your busy times.</li>
<li><b>Meetings booked through us:</b> the time, the title, where it is, the names and emails of everyone in it (including any guests the booker adds), and each person&rsquo;s private answer to &ldquo;still keen?&rdquo;.</li></ul>
<h2>What we do with it</h2><ul>
<li>Show people the times you are free, without showing what you are doing at other times.</li>
<li>Send calendar invites, &ldquo;still keen?&rdquo; emails, reminders and cancellations.</li>
<li>Stop abuse (for example, limits on how many bookings one email can make).</li></ul>
<p>We don&rsquo;t sell your data, show ads, or share it with anyone except the services that run the site (hosting on Replit, email through Google Workspace).</p>
<h2>Each person&rsquo;s answer is private</h2><p>Nobody, including the other person, can see how you answered. They only see whether the meeting is on or off.</p>
<h2>Google user data</h2><p>Our use of information received from Google APIs follows the Google API Services User Data Policy, including the Limited Use requirements. We only request permission to see your free/busy times and your basic profile (name and email), and we use them only to run your booking page.</p>
<h2>Deleting your data</h2><p>You can disconnect any calendar at any time from your Calendars page, or remove access in your Google or Microsoft account settings. To delete your account and everything linked to it, email hi@schrodingersmeeting.com and we&rsquo;ll do it within 30 days.</p>
<h2>Contact</h2><p>hi@schrodingersmeeting.com</p></div>"""


def ui_terms():
    return """<div class=prose><h1>Terms</h1><p class=note>Last updated 29 November 2026</p>
<p>By using Schr&ouml;dinger&rsquo;s Meeting you agree to these terms.</p><ul>
<li>It&rsquo;s a free service, provided as it is, with no guarantee it will always be available or error-free. Please keep your own calendar as the record of what you&rsquo;ve agreed to.</li>
<li>Only connect calendars and use email addresses that are yours to use.</li>
<li>Don&rsquo;t use it to spam people, harass anyone, or book meetings people haven&rsquo;t asked for. We may remove accounts or links that are misused.</li>
<li>Meetings cancel when either person says no. That is how the service works, and we aren&rsquo;t responsible for meetings that do or don&rsquo;t happen.</li>
<li>We may change these terms. If we make a big change we&rsquo;ll say so on the site.</li></ul>
<p>Questions: hi@schrodingersmeeting.com</p></div>"""
