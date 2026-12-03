"""Warmly - 1:1 MVP.

Run:  uvicorn app:app --reload
Then open http://localhost:8000

Email defaults to dev console (printed + captured). To send for real, set
EMAIL_BACKEND=gmail with GMAIL_USER and GMAIL_APP_PASSWORD.
"""
import hashlib
import hmac
import html
import os
import secrets
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import gate
import store
from emailer import DevConsoleSender, GmailSmtpSender
from ics import build_ics
from meet_maps import VIDEO, PLACE, FREETEXT, resolve_where

BASE_URL = (
    os.getenv("BASE_URL")
    or (f"https://{os.environ['REPLIT_DEV_DOMAIN']}" if os.getenv("REPLIT_DEV_DOMAIN") else None)
    or "http://localhost:8000"
)
ORGANIZER_EMAIL = os.getenv("ORGANIZER_EMAIL", "warmly@example.com")
# Browser key for Google Maps Places Autocomplete (safe to expose; restrict by
# HTTP referrer in Google Cloud). Empty = plain text box, no autocomplete.
MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")

# How often the background scheduler checks for due reminders (seconds).
REMINDER_INTERVAL = int(os.getenv("REMINDER_INTERVAL_SECONDS", "300"))

# Secret token required to call POST /tasks/reminders (prevents public abuse).
# Set REMINDERS_SECRET in env. If unset, endpoint is disabled.
REMINDERS_SECRET = os.getenv("REMINDERS_SECRET", "")

# Naïve in-process rate limit for POST /meetings: max N submissions per window.
# Defaults are intentionally tight (3 per 5 min per IP) to limit email relay abuse.
_rl_lock = threading.Lock()
_rl_window: dict[str, list] = {}   # ip -> [timestamps]
RATE_LIMIT_MAX = int(os.getenv("RATE_LIMIT_MAX", "3"))        # requests
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "300")) # seconds


def _check_rate_limit(ip: str) -> bool:
    """Return True if request is allowed, False if rate-limited."""
    now = time.monotonic()
    with _rl_lock:
        hits = [t for t in _rl_window.get(ip, []) if now - t < RATE_LIMIT_WINDOW]
        if len(hits) >= RATE_LIMIT_MAX:
            return False
        hits.append(now)
        _rl_window[ip] = hits
    return True


# Signed form token — prevents scripted POST /meetings requests that bypass the
# browser form entirely. The GET / handler embeds a short-lived HMAC token; the
# POST handler verifies it before touching the database or sending any email.
# FORM_SECRET: set in env for stability across restarts; falls back to a random
# per-process value (tokens from a previous process become invalid, which is fine).
FORM_SECRET: bytes = os.getenv("FORM_SECRET", "").encode() or secrets.token_bytes(32)
FORM_TOKEN_TTL = 3600  # seconds a token stays valid


def _make_form_token() -> str:
    """Return a time-stamped HMAC token to embed in the meeting creation form."""
    ts = hex(int(time.time()))[2:]
    sig = hmac.new(FORM_SECRET, ts.encode(), hashlib.sha256).hexdigest()
    return f"{ts}.{sig}"


def _verify_form_token(token: str) -> bool:
    """Return True only if the token is well-formed, unmodified, and not expired."""
    try:
        ts_hex, sig = token.split(".", 1)
        if time.time() - int(ts_hex, 16) > FORM_TOKEN_TTL:
            return False
        expected = hmac.new(FORM_SECRET, ts_hex.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False

if os.getenv("EMAIL_BACKEND") == "gmail":
    SENDER = GmailSmtpSender(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"],
                             from_addr=ORGANIZER_EMAIL)
else:
    SENDER = DevConsoleSender()

# --- who sends: Romil's own meetings vs everyone else's ----------------------
OWNER_EMAILS = {e.strip().lower() for e in os.getenv(
    "OWNER_EMAILS",
    "romil@mvrxlabs.com,romil@magicromil.com,romilpd@hotmail.com,"
    "romilpdepala@gmail.com,romildepala@gmail.com").split(",") if e.strip()}
PUBLIC_FROM = os.getenv("PUBLIC_FROM", "hi@schrodingersmeeting.com").strip()


class _RoutingSender:
    """Default .send() goes out as the owner (scheduling@). for_meeting(m)
    picks the public sender for meetings that don't involve the owner."""

    def __init__(self, owner, public):
        self.owner, self.public = owner, public

    def send(self, to, subject, body_text, body_html=None, ics=None, ics_method=None):
        return self.owner.send(to, subject, body_text, body_html=body_html,
                               ics=ics, ics_method=ics_method)

    def is_owner_meeting(self, m):
        return any((p["email"] or "").strip().lower() in OWNER_EMAILS
                   for p in store.get_participants(m["id"]))

    def for_meeting(self, m):
        if self.public is None or self.is_owner_meeting(m):
            return self.owner
        return self.public

    def organizer_for(self, m):
        return ORGANIZER_EMAIL if self.for_meeting(m) is self.owner else PUBLIC_FROM


_public_sender = None
if (os.getenv("EMAIL_BACKEND") == "gmail" and os.getenv("PUBLIC_GMAIL_USER")
        and os.getenv("PUBLIC_GMAIL_APP_PASSWORD")):
    _public_sender = GmailSmtpSender(os.environ["PUBLIC_GMAIL_USER"],
                                     os.environ["PUBLIC_GMAIL_APP_PASSWORD"],
                                     from_addr=PUBLIC_FROM)


class _FallbackSender:
    """Try the public (hi@) mailbox; if Gmail refuses it (for example a wrong
    app password), send from the owner mailbox instead so nothing is lost."""

    def __init__(self, first, backup):
        self.first, self.backup = first, backup

    def send(self, *a, **kw):
        try:
            return self.first.send(*a, **kw)
        except Exception as e:  # noqa: BLE001
            print(f"[email] public sender failed, using owner sender: {e!r}"[:300], flush=True)
            return self.backup.send(*a, **kw)


if _public_sender is not None:
    _public_sender = _FallbackSender(_public_sender, SENDER)
SENDER = _RoutingSender(SENDER, _public_sender)


@asynccontextmanager
async def lifespan(app):
    from reminders import sweep

    stop = threading.Event()

    def loop():
        while True:
            try:
                n = sweep(SENDER, BASE_URL)
                if n:
                    print(f"[reminders] sent {n} nudge(s)")
            except Exception as exc:  # never let a sweep crash the thread
                print(f"[reminders] sweep error: {exc}")
            if stop.wait(REMINDER_INTERVAL):  # immediate first sweep, then every interval
                break

    t = threading.Thread(target=loop, daemon=True)
    t.start()
    print(f"[reminders] background sweep every {REMINDER_INTERVAL}s")
    yield
    stop.set()


app = FastAPI(lifespan=lifespan)

# Safety guard: refuse to start if the runtime database is tracked by git.
# If warmly.db is committed, every participant's bearer token (and all meeting
# PII) is exposed to anyone who can read the repository. The .gitignore already
# excludes it; this check is a belt-and-suspenders defence against accidental
# `git add` of the database file in the future.
def _assert_db_not_git_tracked() -> None:
    import subprocess
    try:
        result = subprocess.run(
            ["git", "ls-files", "--error-unmatch", store.DB_PATH],
            capture_output=True, timeout=5,
        )
        if result.returncode == 0:
            raise RuntimeError(
                f"SECURITY: {store.DB_PATH!r} is tracked by git. "
                "This exposes live participant tokens and meeting PII to anyone "
                "who can read the repository. Remove it from git tracking with "
                "`git rm --cached warmly.db` and verify .gitignore excludes *.db, "
                "then restart. Do NOT proceed with a tracked database."
            )
    except FileNotFoundError:
        pass  # git not available (e.g. inside some containers) — skip check


_assert_db_not_git_tracked()
store.init_db()

PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>{title}</title>
<link rel=preconnect href=https://fonts.googleapis.com>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap" rel=stylesheet>
<style>
 html{{background:#F6F6F4}}
 body{{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:460px;margin:6vh auto;padding:0 20px;color:#111111;line-height:1.5;-webkit-font-smoothing:antialiased}}
 h1{{font-size:26px;font-weight:600;letter-spacing:-.02em;line-height:1.2;margin:0 0 6px}} p{{margin:.4em 0}}
 a{{color:#0F7B5F}} a:hover{{color:#0A5C47}}
 .muted{{color:#6B6B66;font-size:14px}} label{{display:block;font-size:13px;font-weight:500;color:#3D3D3A;margin:16px 0 6px}}
 input,select,textarea{{width:100%;font:inherit;font-size:15px;padding:10px 12px;border:1px solid #DADAD5;border-radius:10px;box-sizing:border-box;background:#fff}}
 .opts{{display:flex;gap:8px;margin:10px 0 6px}}
 .opt{{flex:1;text-align:center;padding:14px 6px;border:1px solid #DADAD5;border-radius:12px;font:inherit;font-size:15px;font-weight:500;background:#fff;cursor:pointer;text-decoration:none;color:#111111}}
 .opt:hover{{border-color:#111111}}
 .opt.sel{{background:#EEF5F1;border:2px solid #0F7B5F;color:#0A5C47;font-weight:600}}
 button.primary{{width:100%;margin-top:20px;padding:13px;border:none;border-radius:12px;background:#0F7B5F;color:#fff;font:inherit;font-size:15px;font-weight:600;cursor:pointer}}
 button.primary:hover{{background:#0A5C47}}
 form.inline{{flex:1;margin:0}} form.inline button{{width:100%;cursor:pointer}}
 .card{{background:#fff;border:1px solid #E5E5E1;border-radius:14px;padding:16px 18px;margin-top:14px}}
 .saved{{background:#111111;color:#fff;border-radius:12px;padding:12px 16px;margin:14px 0 4px;font-size:15px}}
 .hint{{background:#F6F1E6;color:#7A5A12;border-radius:12px;padding:12px 16px;margin:14px 0 4px;font-size:15px}}
 details summary{{color:#6B6B66}}
</style>
{body}"""


def render(title, body):
    return HTMLResponse(PAGE.format(title=html.escape(title), body=body))


# ---------- intake ----------
@app.get("/", response_class=HTMLResponse)
def home():
    maps_script = ""
    if MAPS_API_KEY:
        key = html.escape(MAPS_API_KEY)
        maps_script = (
            "<script>"
            "async function warmlyMaps(){"
            "const {PlaceAutocompleteElement}=await google.maps.importLibrary('places');"
            "const sel=document.querySelector('[name=where_type]');"
            "const txt=document.getElementById('where_text');"
            "const pid=document.getElementById('place_id');"
            "const box=document.getElementById('pac-container');"
            "const pac=new PlaceAutocompleteElement();"
            "box.appendChild(pac);"
            "pac.addEventListener('gmp-placeselect',async function(e){"
            "  const pl=e.place;"
            "  await pl.fetchFields({fields:['displayName','formattedAddress','id']});"
            "  txt.value=pl.formattedAddress||pl.displayName||'';"
            "  pid.value=pl.id||'';"
            "});"
            "function syncMode(){"
            "  const v=sel.value;"
            "  box.style.display=(v==='place')?'block':'none';"
            "  txt.style.display=(v==='freetext')?'block':'none';"
            "  if(v!=='place'){pid.value='';}"
            "}"
            "sel.addEventListener('change',syncMode);"
            "syncMode();}"
            "</script>"
            f'<script async src="https://maps.googleapis.com/maps/api/js?key={key}&loading=async&libraries=places&callback=warmlyMaps"></script>'
        )
    dp_css = (
        "<style>"
        ".dp-wrap{position:relative}"
        ".dp-trigger{width:100%;font-size:15px;padding:9px 12px;border:1px solid #ccc;border-radius:8px;"
        "box-sizing:border-box;background:#fff;cursor:pointer;text-align:left;"
        "display:flex;justify-content:space-between;align-items:center;font-family:inherit}"
        ".dp-trigger.dp-empty{color:#aaa}"
        ".dp-popup{position:absolute;left:0;top:calc(100% + 4px);z-index:200;background:#fff;"
        "border:1px solid #e0e0e0;border-radius:12px;box-shadow:0 8px 28px rgba(0,0,0,.14);"
        "padding:16px;width:288px}"
        ".dp-nav{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}"
        ".dp-nav button{background:none;border:none;cursor:pointer;font-size:20px;line-height:1;"
        "color:#555;width:32px;height:32px;border-radius:6px;display:flex;align-items:center;justify-content:center}"
        ".dp-nav button:hover{background:#f0f0f0}"
        ".dp-nav span{font-weight:600;font-size:14px}"
        ".dp-wdays{display:grid;grid-template-columns:repeat(7,1fr);margin-bottom:2px}"
        ".dp-wdays span{text-align:center;font-size:11px;color:#aaa;padding:3px 0}"
        ".dp-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:2px}"
        ".dp-cell{background:none;border:none;cursor:pointer;font-size:13px;padding:0;width:36px;height:36px;"
        "border-radius:7px;color:#1d1d1b;display:flex;align-items:center;justify-content:center;position:relative}"
        ".dp-cell:hover:not(.dp-empty):not(.dp-sel){background:#f3f3f3}"
        ".dp-cell.dp-sel{background:#1d1d1b;color:#fff}"
        ".dp-cell.dp-today:not(.dp-sel)::after{content:'';position:absolute;bottom:3px;left:50%;"
        "transform:translateX(-50%);width:3px;height:3px;border-radius:50%;background:#1D9E75}"
        ".dp-cell.dp-empty{cursor:default;pointer-events:none}"
        ".dp-hint{font-size:11px;color:#888;text-align:center;margin:0 0 8px;height:16px}"
        ".dp-cell.dp-range:not(.dp-sel){background:#e8f4ef;color:#1d1d1b}"
        ".dp-times{display:flex;gap:10px;margin-top:12px;padding-top:12px;border-top:1px solid #f0f0f0}"
        ".dp-times>div{flex:1;display:flex;flex-direction:column;gap:4px}"
        ".dp-times label{font-size:11px;color:#888;text-transform:uppercase;letter-spacing:.04em}"
        ".dp-times input{font-size:14px;padding:7px 8px;border:1px solid #ccc;border-radius:7px;"
        "width:100%;box-sizing:border-box;font-family:inherit}"
        ".dp-done{width:100%;margin-top:12px;padding:8px;border:none;border-radius:8px;"
        "background:#1d1d1b;color:#fff;font-size:14px;cursor:pointer;font-family:inherit}"
        ".dp-done:hover{background:#333}"
        "</style>"
    )

    dp_html = (
        "<div class=dp-wrap>"
        "<button type=button id=dp-btn class='dp-trigger dp-empty' onclick='dpToggle()'>"
        "<span id=dp-disp>Select to start</span>"
        "<svg width='15' height='15' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' "
        "stroke-linecap='round' stroke-linejoin='round'>"
        "<rect x='3' y='4' width='18' height='18' rx='2' />"
        "<line x1='16' y1='2' x2='16' y2='6' />"
        "<line x1='8' y1='2' x2='8' y2='6' />"
        "<line x1='3' y1='10' x2='21' y2='10' />"
        "</svg></button>"
        "<div class=dp-popup id=dp-pop style='display:none'>"
        "<div class=dp-nav>"
        "<button type=button onclick='dpMove(-1)'>&#8249;</button>"
        "<span id=dp-hd></span>"
        "<button type=button onclick='dpMove(1)'>&#8250;</button>"
        "</div>"
        "<div id=dp-hint class=dp-hint></div>"
        "<div class=dp-wdays><span>Mo</span><span>Tu</span><span>We</span>"
        "<span>Th</span><span>Fr</span><span>Sa</span><span>Su</span></div>"
        "<div class=dp-grid id=dp-grid></div>"
        "<div class=dp-times>"
        "<div><label>Start time</label>"
        "<input type=time id=dp-ts value='09:00' oninput='dpSync()'></div>"
        "<div><label>End time</label>"
        "<input type=time id=dp-te value='10:00' oninput='dpSync()'></div>"
        "</div>"
        "<button type=button class=dp-done onclick='dpDone()'>Done</button>"
        "</div></div>"
        "<input type=hidden name=start id=dp-s>"
        "<input type=hidden name=end id=dp-e>"
    )

    dp_js = (
        "<script>"
        "var _Y,_M,_Y1,_M1,_D1,_Y2,_M2,_D2,_pick=1;"
        "var _MN=['January','February','March','April','May','June','July','August','September','October','November','December'];"
        "var _MS=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];"
        "function dpCmp(y1,m1,d1,y2,m2,d2){if(y1!==y2)return y1<y2?-1:1;if(m1!==m2)return m1<m2?-1:1;if(d1!==d2)return d1<d2?-1:1;return 0;}"
        "function dpToggle(){var p=document.getElementById('dp-pop');"
        "if(p.style.display==='none'){if(!_Y){var n=new Date();_Y=n.getFullYear();_M=n.getMonth();}"
        "dpRender();p.style.display='block';}else{p.style.display='none';}}"
        "function dpMove(v){_M+=v;if(_M<0){_M=11;_Y--;}if(_M>11){_M=0;_Y++;}dpRender();}"
        "function dpRender(){"
        "document.getElementById('dp-hd').textContent=_MN[_M]+' '+_Y;"
        "document.getElementById('dp-hint').textContent=(_pick===1?'Select start date':'Now select end date');"
        "var g=document.getElementById('dp-grid');g.innerHTML='';"
        "var dow=(new Date(_Y,_M,1).getDay()+6)%7;"
        "var days=new Date(_Y,_M+1,0).getDate();"
        "var tn=new Date();"
        "for(var i=0;i<dow;i++){var b=document.createElement('button');b.type='button';"
        "b.className='dp-cell dp-empty';g.appendChild(b);}"
        "for(var d=1;d<=days;d++){"
        "var b=document.createElement('button');b.type='button';b.className='dp-cell';b.textContent=d;"
        "if(d===tn.getDate()&&_M===tn.getMonth()&&_Y===tn.getFullYear())b.classList.add('dp-today');"
        "if((d===_D1&&_M===_M1&&_Y===_Y1)||(d===_D2&&_M===_M2&&_Y===_Y2))b.classList.add('dp-sel');"
        "if(_D1&&_D2&&dpCmp(_Y,_M,d,_Y1,_M1,_D1)>0&&dpCmp(_Y,_M,d,_Y2,_M2,_D2)<0)b.classList.add('dp-range');"
        "(function(dd){b.addEventListener('click',function(e){e.stopPropagation();dpClick(dd);});})(d);"
        "g.appendChild(b);}}"
        "function dpClick(d){"
        "if(_pick===1){_D1=d;_M1=_M;_Y1=_Y;_D2=null;_M2=null;_Y2=null;_pick=2;dpRender();}"
        "else{_D2=d;_M2=_M;_Y2=_Y;"
        "if(dpCmp(_Y2,_M2,_D2,_Y1,_M1,_D1)<0){"
        "var ty=_Y1,tm=_M1,td=_D1;_Y1=_Y2;_M1=_M2;_D1=_D2;_Y2=ty;_M2=tm;_D2=td;}"
        "_pick=1;dpRender();dpSync();}}"
        "function dpSync(){if(!_D1)return;"
        "var ts=document.getElementById('dp-ts').value||'09:00';"
        "var te=document.getElementById('dp-te').value||'10:00';"
        "var d1=_Y1+'-'+String(_M1+1).padStart(2,'0')+'-'+String(_D1).padStart(2,'0');"
        "var d2=_D2?(_Y2+'-'+String(_M2+1).padStart(2,'0')+'-'+String(_D2).padStart(2,'0')):d1;"
        "document.getElementById('dp-s').value=d1+'T'+ts;"
        "document.getElementById('dp-e').value=d2+'T'+te;"
        "var btn=document.getElementById('dp-btn');"
        "btn.classList.remove('dp-empty');btn.style.borderColor='';"
        "var disp;"
        "if(!_D2||(_D1===_D2&&_M1===_M2&&_Y1===_Y2)){"
        "disp=_D1+' '+_MS[_M1]+' '+_Y1+', '+ts+' – '+te;"
        "}else if(_Y1===_Y2){"
        "disp=_D1+' '+_MS[_M1]+' – '+_D2+' '+_MS[_M2]+' '+_Y2+', '+ts+' – '+te;"
        "}else{"
        "disp=_D1+' '+_MS[_M1]+' '+_Y1+', '+ts+' – '+_D2+' '+_MS[_M2]+' '+_Y2+', '+te;}"
        "document.getElementById('dp-disp').textContent=disp;}"
        "function dpDone(){if(_pick===2&&_D1){_D2=_D1;_M2=_M1;_Y2=_Y1;_pick=1;}dpSync();document.getElementById('dp-pop').style.display='none';}"
        "document.addEventListener('click',function(e){"
        "var w=document.querySelector('.dp-wrap');"
        "if(w&&!w.contains(e.target))document.getElementById('dp-pop').style.display='none';});"
        "document.querySelector('form').addEventListener('submit',function(e){"
        "if(!document.getElementById('dp-s').value){"
        "e.preventDefault();"
        "var btn=document.getElementById('dp-btn');btn.style.borderColor='#dc3545';"
        "document.getElementById('dp-disp').textContent='Please pick a date and time';"
        "document.getElementById('dp-disp').style.color='#dc3545';"
        "if(!_Y){var n=new Date();_Y=n.getFullYear();_M=n.getMonth();}"
        "dpRender();document.getElementById('dp-pop').style.display='block';}});"
        "</script>"
    )

    body = dp_css + """
    <h1>Schr&#246;dinger&#8217;s Meeting</h1>
    <p class=muted>A meeting that only happens if you both actually want it.</p>
    <div style="background:#f5f5f3;border-radius:8px;padding:12px 16px;margin-bottom:24px;font-size:13px;color:#555;line-height:1.6">
      Each of you privately taps <b>Yes</b>, <b>Don&#8217;t mind</b>, or <b>No</b>. It stays on if at least one of you is keen and neither says No &#8212; and cancels the moment that&#8217;s not true. No reply counts as Yes, so you don&#8217;t both have to act. Nobody sees how the other voted, only whether it&#8217;s on.
    </div>
    <form method=post action="/meetings">
      <input type=hidden name=ft value=\"""" + _make_form_token() + """\">
      <input type=text name=website value="" style="display:none" tabindex="-1" autocomplete="off" aria-hidden="true">
      <label>Your name</label><input name=initiator_name type=text required placeholder="Alex">
      <label>Your email</label><input name=initiator_email type=email required>
      <label>Your honest preference</label>
      <select name=initiator_vote>
        <option value=yes>Yes</option>
        <option value=dont_mind>Don't mind</option>
        <option value=no>No</option>
      </select>
      <label>Their email</label><input name=invitee_email type=email required>
      <label>Subject</label><input name=title placeholder="Coffee" required>
      <label>Date &amp; time</label>""" + dp_html + """
      <label>Where</label>
      <select name=where_type required>
        <option value="" disabled selected>Select to start</option>
        <option value=video>Video (Google Meet) — link will be sent</option>
        <option value=place>A place (Google Maps)</option>
        <option value=freetext>Type it myself (e.g. my house)</option>
      </select>
      <div id=where-section>
        <label id=where-label>Search for a place</label>
        <div id=pac-container style="display:none"></div>
        <input name=where_text id=where_text autocomplete=off placeholder="e.g. my house, Blue Bottle">
        <input type=hidden name=place_id id=place_id>
      </div>
      <label>Notes <span class=muted style="font-weight:400">(optional)</span></label>
      <textarea name=notes rows=3 placeholder="Anything you want them to know before they vote…" style="resize:vertical"></textarea>
      <button class=primary type=submit>Send to both</button>
    </form>""" + dp_js + """<script>
(function(){
  var sel=document.querySelector('[name=where_type]');
  var sec=document.getElementById('where-section');
  var lbl=document.getElementById('where-label');
  var txt=document.getElementById('where_text');
  function upd(){
    var v=sel.value;
    sec.style.display=(v===''||v==='video')?'none':'block';
    if(lbl){lbl.textContent=v==='place'?'Search for a place':'Add a note';}
    if(txt){txt.placeholder=v==='place'?'e.g. Blue Bottle, Mint St':'e.g. my house, rooftop';}
  }
  sel.addEventListener('change',upd);
  upd();
})();
</script>""" + maps_script
    return render("Schrödinger’s Meeting", body)


@app.post("/meetings", response_class=HTMLResponse)
def create(request: Request,
           ft: str = Form(""), website: str = Form(""),
           initiator_name: str = Form(""), initiator_email: str = Form(...),
           initiator_vote: str = Form("yes"),
           invitee_email: str = Form(...), title: str = Form(...),
           start: str = Form(...), end: str = Form(...),
           where_type: str = Form(VIDEO), where_text: str = Form(""),
           place_id: str = Form(""), notes: str = Form("")):
    ip = request.client.host if request.client else "unknown"
    # Honeypot: bots often fill hidden fields; real browsers leave it empty.
    if website:
        return render("Bad request", "<h1>Bad request</h1><p><a href=\"/\">Back</a></p>")
    # Form token: must originate from a real page load, not a scripted direct POST.
    if not _verify_form_token(ft):
        return render("Session expired",
                      "<h1>Session expired</h1><p class=muted>Please reload the form and try again.</p><p><a href=\"/\">Back</a></p>")
    if not _check_rate_limit(ip):
        return render("Slow down",
                      "<h1>Too many requests</h1><p class=muted>Please wait a moment before trying again.</p><p><a href=\"/\">Back</a></p>")
    start_dt = datetime.fromisoformat(start)            # MVP: treated as UTC
    end_dt = datetime.fromisoformat(end)
    if end_dt <= start_dt:
        return render("Check the times",
                      "<h1>End must be after start</h1><p class=muted>The end time needs to be after the start time.</p><p><a href=\"/\">Back</a></p>")
    location, meet_url, maps_link = resolve_where(where_type, where_text.strip(), place_id.strip() or None)

    mid = store.create_meeting(
        title=title, start_at=start_dt.isoformat(), end_at=end_dt.isoformat(),
        where_type=where_type, location=location, meet_url=meet_url, maps_link=maps_link,
        ics_uid=f"{uuid.uuid4().hex}@warmly", initiator_name=initiator_name.strip(),
        initiator_email=initiator_email,
        initiator_vote=initiator_vote if initiator_vote in gate.VALID else "yes",
        invitee_email=invitee_email, notes=notes.strip(),
    )
    send_invites(mid)
    apply_gate(mid)  # in case the initiator already chose 'no'

    body = f"""<h1>Sent</h1>
    <p>Invites went to <b>{html.escape(initiator_email)}</b> and <b>{html.escape(invitee_email)}</b>.</p>
    <p class=muted>Each can tap Yes / Don't mind / No anytime before it starts. It cancels the moment it can't go ahead, and once cancelled it stays cancelled.</p>
    <p><a href="/">Set up another</a></p>"""
    return render("Sent", body)


# ---------- voting ----------
@app.get("/v/{token}", response_class=HTMLResponse)
def vote_page(token: str, choice: str = "", saved: str = ""):
    # GET never writes - safe against email link scanners.
    m, p = store.get_by_token(token)
    if not m:
        return render("Not found", "<h1>Link not found</h1>")
    current = saved if saved in gate.VALID else (choice if choice in gate.VALID else (p["vote"] or ""))
    _labels = {"yes": "Yes", "dont_mind": "Don’t mind", "no": "No"}
    if saved in gate.VALID and p["vote"] == saved:
        banner = (f'<div class=saved>&#10003; Saved. Your answer: <b>{_labels[saved]}</b>. '
                  'You can change it anytime before it starts.</div>')
    elif choice in gate.VALID and p["vote"] != choice:
        banner = f'<div class=hint>Tap <b>{_labels[choice]}</b> below to confirm your answer.</div>'
    else:
        banner = ""
    when = datetime.fromisoformat(m["start_at"]).strftime("%a %d %b, %H:%M")
    where_bits = ""
    if m["meet_url"]:
        where_bits = f'<p class=muted>Video · {html.escape(m["meet_url"])}</p>'
    elif m["maps_link"]:
        where_bits = f'<p class=muted>{html.escape(m["location"] or "")} · <a href="{html.escape(m["maps_link"])}">map</a></p>'
    elif m["location"]:
        where_bits = f'<p class=muted>{html.escape(m["location"])}</p>'

    meeting_started = datetime.fromisoformat(m["start_at"]) <= datetime.now()

    if m["status"] == "cancelled":
        return render("Cancelled", f"""<h1>{html.escape(m['title'])}</h1>
            <p class=muted>{when}</p>{where_bits}
            <div class=card><p>This one's off — you've got the time back.</p>
            <p class=muted>Cancelled meetings don't reopen. Start a new one to try again.</p></div>""")

    if meeting_started:
        return render(m["title"], f"""<h1>{html.escape(m['title'])}</h1>
            <p class=muted>{when}</p>{where_bits}
            <div class=card><p>This meeting has already started &#8212; voting is now closed.</p>
            <p class=muted>Answers could only be changed before the meeting began.</p></div>""")

    def opt(val, label):
        sel = " sel" if current == val else ""
        return f'<form class="inline" method=post action="/v/{token}"><input type=hidden name=choice value="{val}"><button class="opt{sel}">{label}</button></form>'

    body = f"""<h1>{html.escape(m['title'])}</h1>
    <p class=muted>{when}</p>{where_bits}
    {banner}<div class=opts>{opt('yes','Yes')}{opt('dont_mind',"Don't mind")}{opt('no','No')}</div>
    <p class=muted style="font-size:13px;margin-top:4px">Yes = keen &nbsp;&middot;&nbsp; Don&#8217;t mind = fine either way &nbsp;&middot;&nbsp; No = cancel it</p>
    <p class=muted>Your answer stays private &#8212; they&#8217;ll never see it, only whether it&#8217;s on.
    You can change this anytime before it starts.</p>
    <div class=card><p class=muted>It&#8217;s confirmed if at least one of you is keen and no one says No. No reply counts as Yes. You can change your answer anytime before it starts &#8212; but once a meeting is cancelled, it stays cancelled. You&#8217;ll get a nudge a day and two hours before.</p></div>
    <details style="margin-top:24px"><summary style="cursor:pointer;color:#999;font-size:13px">How a Schr&#246;dinger&#8217;s Meeting works</summary>
    <div class=card style="margin-top:8px;font-size:14px;line-height:1.7">
      <p>Ever gone to a meeting or a date you didn&#8217;t really want &#8212; because cancelling felt rude &#8212; only to find out afterwards the other person felt exactly the same? This stops that.</p>
      <p><strong>You both answer privately.</strong> Each person gets this same question and picks one:</p>
      <ul style="margin:0 0 12px;padding-left:20px">
        <li>Yes &#8212; you&#8217;re keen.</li>
        <li>Don&#8217;t mind &#8212; you&#8217;re fine either way, genuinely indifferent.</li>
        <li>No &#8212; you&#8217;d rather not; this cancels it.</li>
      </ul>
      <p><strong>What decides it.</strong> The meeting stays on if at least one of you is keen and neither says No. It&#8217;s cancelled if anyone says No, or if you both only &#8220;don&#8217;t mind&#8221; &#8212; because then it&#8217;s a meeting nobody actually wanted.</p>
      <p><strong>Doing nothing keeps it on.</strong> No reply counts as Yes, so it&#8217;s never cancelled just because someone forgot to answer. You only need to act if you&#8217;re not keen.</p>
      <p><strong>Nobody sees how anyone voted</strong> &#8212; only whether it&#8217;s on or off. If it&#8217;s cancelled, the message looks identical to both of you, so no one can tell who opted out. That&#8217;s the point: you can be honest without anyone losing face.</p>
      <p><strong>You&#8217;re in control.</strong> Change your answer anytime before it starts. Once a meeting is cancelled it stays cancelled &#8212; just set up a new one to try again. We&#8217;ll nudge you a day and two hours before if you haven&#8217;t answered.</p>
    </div></details>"""
    return render(m["title"], body)


@app.post("/v/{token}")
def cast_vote(token: str, choice: str = Form(...)):
    m, p = store.get_by_token(token)
    if not m:
        return render("Not found", "<h1>Link not found</h1>")
    meeting_started = datetime.fromisoformat(m["start_at"]) <= datetime.now()
    if m["status"] != "cancelled" and not meeting_started and choice in gate.VALID:
        store.set_vote(p["id"], choice)
        apply_gate(m["id"])
    return RedirectResponse(f"/v/{token}?saved={choice}", status_code=303)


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
    """Plain-text fallback (shown in clients that can't render HTML)."""
    base = f"{BASE_URL}/v/{token}"
    organizer = m.get("initiator_name") or "Someone"
    where = m["meet_url"] or (m["maps_link"] and f"{m['location']} ({m['maps_link']})") or m["location"] or ""
    when = datetime.fromisoformat(m["start_at"]).strftime("%a %d %b, %H:%M")
    notes_block = f"{m.get('notes')}\n\n" if m.get("notes") else ""
    return (
        f"{organizer} suggested {m['title']}.\n\n"
        f"This is a Schrödinger's Meeting: you each answer privately, and it only\n"
        f"goes ahead if you're both genuinely up for it — so neither of you ends up\n"
        f"sitting through something you didn't want just to be polite.\n\n"
        f"{m['title']}\n{when}\n{where}\n\n"
        + notes_block +
        f"Your honest answer (the other person never sees it):\n"
        f"  Yes         keen                {base}?choice=yes\n"
        f"  Don't mind  fine either way     {base}?choice=dont_mind\n"
        f"  No          cancel it           {base}?choice=no\n\n"
        f"It stays on if at least one of you is keen and no one says No.\n"
        f"No reply counts as Yes. You can change your answer until it starts.\n\n"
        f"How this works → {base}\n"
    )


def _invite_body_html(m, token):
    """HTML email body with linked vote options and descriptions."""
    base = f"{BASE_URL}/v/{token}"
    title = html.escape(m["title"])
    when = datetime.fromisoformat(m["start_at"]).strftime("%a %d %b, %H:%M")

    if m["meet_url"]:
        meet = html.escape(m["meet_url"])
        where_html = f'<a href="{meet}" style="color:#1D9E75">{meet}</a>'
    elif m["maps_link"]:
        loc = html.escape(m["location"] or "")
        link = html.escape(m["maps_link"])
        where_html = f'<a href="{link}" style="color:#1D9E75">{loc}</a>'
    else:
        where_html = html.escape(m["location"] or "")

    yes = html.escape(f"{base}?choice=yes")
    dm  = html.escape(f"{base}?choice=dont_mind")
    no  = html.escape(f"{base}?choice=no")
    b   = html.escape(base)
    lnk = "color:#1D9E75;font-weight:600;text-decoration:none"
    muted = "color:#777;font-size:13px"

    organizer = html.escape(m.get("initiator_name") or "Someone")
    raw_notes = m.get("notes") or ""
    notes_html = f'<p style="margin:0 0 20px;color:#444;border-left:3px solid #e0e0e0;padding-left:12px">{html.escape(raw_notes)}</p>' if raw_notes else ""
    return f"""<div style="font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:480px;color:#1d1d1b;font-size:15px;line-height:1.6">
<p style="margin:0 0 6px">{organizer} suggested <strong>{title}</strong>.</p>
<p style="margin:0 0 20px;color:#555;font-size:14px">This is a Schr&ouml;dinger&rsquo;s Meeting: you each answer privately, and it only goes ahead if you&rsquo;re both genuinely up for it &mdash; so neither of you ends up sitting through something you didn&rsquo;t want just to be polite.</p>
<p style="margin:0 0 2px"><strong>{title}</strong></p>
<p style="margin:0 0 2px;color:#555">{when}</p>
<p style="margin:0 0 20px;color:#555">{where_html}</p>
{notes_html}<p style="margin:0 0 10px"><strong>Your honest answer</strong> <span style="color:#777;font-size:13px">(the other person never sees it)</span></p>
<table cellpadding="0" cellspacing="0" border="0" style="margin:0 0 20px">
  <tr>
    <td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{yes}" style="{lnk}">Yes</a></td>
    <td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap;vertical-align:top">keen</td>
    <td style="color:#aaa;font-size:13px;vertical-align:top">{yes}</td>
  </tr>
  <tr>
    <td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{dm}" style="{lnk}">Don&rsquo;t mind</a></td>
    <td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap;vertical-align:top">fine either way</td>
    <td style="color:#aaa;font-size:13px;vertical-align:top">{dm}</td>
  </tr>
  <tr>
    <td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{no}" style="{lnk}">No</a></td>
    <td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap;vertical-align:top">cancel it</td>
    <td style="color:#aaa;font-size:13px;vertical-align:top">{no}</td>
  </tr>
</table>
<p style="{muted}">It stays on if at least one of you is keen and no one says No. No reply counts as Yes. You can change your answer until it starts. <a href="{b}" style="color:#aaa">How this works &rarr;</a></p>
</div>"""


def send_invites(mid):
    m = store.get_meeting(mid)
    snd, org = SENDER.for_meeting(m), SENDER.organizer_for(m)
    parts = store.get_participants(mid)
    emails = [p["email"] for p in parts]
    for p in parts:
        ics = build_ics(method="REQUEST", uid=m["ics_uid"], sequence=m["sequence"],
                        start=datetime.fromisoformat(m["start_at"]),
                        end=datetime.fromisoformat(m["end_at"]),
                        summary=m["title"], location=m["location"] or "",
                        description=_invite_body(m, p["token"]),
                        organizer_email=org, attendee_emails=emails)
        snd.send(p["email"], f"{m['title']} — only if you’re both up for it",
                    _invite_body(m, p["token"]),
                    body_html=_invite_body_html(m, p["token"]),
                    ics=ics, ics_method="REQUEST")


def send_cancel(mid):
    m = store.get_meeting(mid)
    snd, org = SENDER.for_meeting(m), SENDER.organizer_for(m)
    parts = store.get_participants(mid)
    emails = [p["email"] for p in parts]
    ics = build_ics(method="CANCEL", uid=m["ics_uid"], sequence=m["sequence"],
                    start=datetime.fromisoformat(m["start_at"]),
                    end=datetime.fromisoformat(m["end_at"]),
                    summary=m["title"], location=m["location"] or "",
                    description="Cancelled.", organizer_email=org,
                    attendee_emails=emails)
    # identical body to both - the blameless cancel
    body = f"{m['title']} — cancelled.\nThis one's off. You've got the time back."
    for p in parts:
        snd.send(p["email"], f"{m['title']} — cancelled", body, ics=ics, ics_method="CANCEL")


# ---------- reminders (run from cron) ----------
@app.post("/tasks/reminders")
def run_reminders(request: Request):
    from fastapi.responses import JSONResponse
    from reminders import sweep
    if not REMINDERS_SECRET:
        return JSONResponse({"error": "reminders endpoint disabled (REMINDERS_SECRET not set)"}, status_code=403)
    auth = request.headers.get("Authorization", "")
    if auth != f"Bearer {REMINDERS_SECRET}":
        return JSONResponse({"error": "unauthorized"}, status_code=403)
    return {"sent": sweep(SENDER, BASE_URL)}


# calendar merge + booking links (see calendar_web.py)
import calendar_web  # noqa: E402
calendar_web.register(app, globals())
