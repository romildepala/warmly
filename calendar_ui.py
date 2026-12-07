"""Look and feel for the booking pages and the private calendar page.

A simple Calendly-style layout (inspired by 21st.dev booking-calendar
components): one white card, details on the left, a month calendar in the
middle, the free times for the chosen day on the right. Plain HTML/CSS and a
little JavaScript, so nothing needs building.
"""
import html
import json

ICON = {
    "clock": '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    "video": '<svg viewBox="0 0 24 24"><rect x="3" y="6" width="13" height="12" rx="2"/><path d="m16 10 5-3v10l-5-3"/></svg>',
    "globe": '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
    "cal": '<svg viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>',
    "back": '<svg viewBox="0 0 24 24"><path d="m15 6-6 6 6 6"/></svg>',
    "check": '<svg viewBox="0 0 24 24"><path d="m5 12 5 5 9-10"/></svg>',
    "left": '<svg viewBox="0 0 24 24"><path d="m15 6-6 6 6 6"/></svg>',
    "right": '<svg viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg>',
}

CSS = """
:root{--ink:#111111;--muted:#6B6B66;--line:#E5E5E1;--soft:#F1F1EE;--bg:#F6F6F4;--field:#DADAD5;
--accent:#0F7B5F;--accent-hover:#0A5C47;--accent-soft:#EEF5F1;--accent-soft2:#DDEDE5;--accent-ink:#0A5C47;
--note:#F1F7F4;--note-ink:#3D4A44;--sel:#111111;--ok:#0F7B5F;--font:Inter}
body.mvrx{--ink:#1a1a1a;--muted:#6B6B76;--line:#ECECF0;--soft:#F4F4F7;--bg:#FAFAFB;--field:#DCDCE3;
--accent:#5A29CE;--accent-hover:#4A1FB8;--accent-soft:#F4EFFE;--accent-soft2:#E8DEFC;--accent-ink:#4A1FB8;
--note:#F4EFFE;--note-ink:#3B1E8F;--sel:#5A29CE;--ok:#5A29CE;--font:'Plus Jakarta Sans'}
body.embed{background:transparent}
body.embed .shell{padding:0;min-height:0}
body.embed .card{box-shadow:none}
body.embed .foot{display:none}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 var(--font),Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
a{color:inherit}
.shell{min-height:100vh;display:flex;align-items:flex-start;justify-content:center;padding:48px 16px}
.card{background:#fff;border:1px solid var(--line);border-radius:20px;box-shadow:0 1px 2px rgba(17,17,17,.04),0 16px 40px rgba(17,17,17,.06);
display:flex;width:100%;max-width:1020px;min-height:560px;overflow:hidden}
.card.narrow{max-width:520px;min-height:0;flex-direction:column;padding:40px 36px;text-align:center;align-items:center}
.info{flex:0 0 300px;padding:32px 28px;border-right:1px solid var(--line);display:flex;flex-direction:column}
.main{flex:1;padding:32px 32px;min-width:0}
.avatar{width:44px;height:44px;border-radius:50%;background:var(--sel);color:#fff;display:grid;place-items:center;font-weight:600;font-size:18px}
.owner{color:var(--muted);font-weight:500;margin-top:14px}
h1{font-size:24px;line-height:1.2;margin:4px 0 20px;font-weight:600;letter-spacing:-.02em}
h2{font-size:17px;margin:0 0 20px;font-weight:600}
.meta{list-style:none;padding:0;margin:0 0 22px}
.meta li{display:flex;gap:10px;align-items:flex-start;color:#3D3D3A;font-size:14px;margin:12px 0}
.meta li svg{color:var(--muted)}
.meta li.when{color:var(--ink);font-weight:500}
.meta li.when svg{color:var(--accent)}
.keen{margin-top:auto;background:var(--note);border-radius:12px;padding:14px 16px;font-size:13px;line-height:1.5;color:var(--note-ink)}
.guests{margin-top:14px}.guests summary{cursor:pointer;font-size:14px;font-weight:600;color:var(--accent-ink,#0f6e56)}
.guests textarea{width:100%;box-sizing:border-box;border:1px solid var(--field);border-radius:10px;padding:10px 12px;font:inherit;font-size:15px;margin-top:6px}
.manage{margin-top:8px}.manage summary{cursor:pointer;font-size:13px;color:var(--muted)}.manage .acts{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}
.keen b{display:block;color:var(--accent-ink);font-weight:600;margin-bottom:4px}
svg{width:20px;height:20px;flex:0 0 20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.lens{display:flex;gap:8px;flex-wrap:wrap}
.pill{border:1px solid var(--field);border-radius:10px;padding:7px 14px;text-decoration:none;font-weight:500;font-size:14px}
.pill:hover{border-color:var(--ink)}
.pill.on{background:var(--sel);color:#fff;border-color:var(--sel)}
.pickwrap{display:flex;gap:28px}
.cal{flex:1;min-width:0;max-width:460px}
.calhead{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-bottom:16px;font-weight:600;font-size:17px}
.calhead span{order:-1}
.calhead .navs{display:flex;gap:6px}
.nav{border:1px solid var(--line);background:#fff;color:var(--ink);width:36px;height:36px;border-radius:10px;cursor:pointer;display:grid;place-items:center}
.nav svg{width:16px;height:16px;flex-basis:16px}
.nav:hover{border-color:var(--ink)}
.nav:disabled{color:#C9C9C4;border-color:var(--soft);cursor:default}
.grid{display:grid;grid-template-columns:repeat(7,1fr);gap:6px;text-align:center}
.dow{font-size:12px;font-weight:500;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;padding:4px 0}
.day{height:52px;width:100%;border-radius:12px;border:0;background:none;font:inherit;color:#B4B4AE;display:grid;place-items:center}
.day.open{background:var(--accent-soft);color:var(--accent-ink);font-weight:600;cursor:pointer}
.day.open:hover{background:var(--accent-soft2)}
.day.sel,.day.sel:hover{background:var(--sel);color:#fff}
.day.today{position:relative}
.day.today:after{content:"";position:absolute;bottom:6px;width:4px;height:4px;border-radius:50%;background:currentColor}
.tz{margin-top:22px;color:var(--muted);font-size:13px;display:flex;gap:8px;align-items:center}
.tz svg{width:16px;height:16px;flex-basis:16px}
.times{flex:0 0 220px;max-height:460px;overflow-y:auto;padding:0 4px 0 24px;border-left:1px solid var(--line)}
.times h3{font-size:15px;font-weight:600;margin:6px 0 16px}
.slot{display:flex;gap:8px;margin-bottom:10px}
.slot button,.slot a{flex:1;height:44px;border-radius:10px;font:inherit;font-weight:500;display:grid;place-items:center;text-decoration:none;cursor:pointer}
.slot button{border:1px solid var(--field);background:#fff;color:var(--ink);transition:border-color .1s}
.slot button:hover{border-color:var(--ink)}
.slot.sel button{background:#3D3D3A;border-color:#3D3D3A;color:#fff}
.slot a{display:none;background:var(--accent);color:#fff;font-weight:600}
.slot a:hover{background:var(--accent-hover)}
.slot.sel a{display:grid}
.empty{color:var(--muted);padding:40px 0}
.back{display:inline-flex;align-items:center;gap:6px;color:var(--accent);font-weight:500;font-size:14px;text-decoration:none;margin-bottom:18px}
.back svg{width:16px;height:16px;flex-basis:16px}
.back:hover{color:var(--accent-hover)}
form{max-width:440px}
label{display:block;font-weight:500;font-size:13px;color:#3D3D3A;margin:18px 0 6px}
input,select,textarea{width:100%;height:48px;border:1px solid var(--field);border-radius:12px;padding:0 12px;font:inherit;background:#fff;color:var(--ink)}
input:focus,select:focus{outline:2px solid var(--accent);outline-offset:-1px;border-color:transparent}
.seg{display:flex;gap:8px;flex-wrap:wrap}
.seg label{margin:0;flex:1;min-width:110px;border:1px solid var(--field);border-radius:10px;color:var(--ink);height:44px;display:flex;align-items:center;justify-content:center;gap:6px;font-weight:500;cursor:pointer}
.seg input{display:none}
.seg label:has(input:checked){border-color:var(--sel);background:var(--sel);color:#fff;font-weight:500}
.btn{display:inline-flex;align-items:center;justify-content:center;height:52px;padding:0 28px;margin-top:26px;border:0;border-radius:14px;background:var(--accent);color:#fff;font:inherit;font-weight:600;cursor:pointer;text-decoration:none}
.btn:hover{background:var(--accent-hover)}
.btn:disabled{opacity:.75;cursor:wait}
.spin{width:15px;height:15px;margin-right:10px;border:2px solid rgba(255,255,255,.45);border-top-color:#fff;border-radius:50%;animation:sp .7s linear infinite}
@keyframes sp{to{transform:rotate(360deg)}}
.note{color:var(--muted);font-size:13px;margin-top:14px}
.okmark{width:56px;height:56px;border-radius:50%;background:var(--accent-soft);color:var(--ok);display:grid;place-items:center;margin-bottom:16px}
.okmark svg{width:28px;height:28px;flex-basis:28px;stroke-width:2.4}
.summary{border:1px solid var(--line);border-radius:10px;padding:16px 18px;text-align:left;width:100%;margin:18px 0 6px}
.summary .meta{margin:0}
.summary b{color:var(--ink)}
.foot{color:var(--muted);font-size:12px;text-align:center;margin-top:20px}
/* private agenda */
.agenda{width:100%;max-width:760px}
.agenda .card{flex-direction:column;min-height:0;padding:28px 32px}
.legend{display:flex;gap:16px;flex-wrap:wrap;color:var(--muted);font-size:14px;margin:-8px 0 6px}
.dot{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
.dayhead{font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin:26px 0 8px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.ev{display:flex;gap:14px;padding:10px 0;align-items:baseline}
.ev .t{flex:0 0 110px;font-variant-numeric:tabular-nums;font-weight:600}
.ev .src{color:var(--muted);font-size:13px;margin-left:auto;white-space:nowrap}
.warn{color:#b42318;font-weight:600}
.links{margin-top:30px;border-top:1px solid var(--line);padding-top:18px}
.links a{color:var(--accent);font-weight:600;text-decoration:none}
.links div{margin:8px 0}
@media (max-width:860px){
 .card{flex-direction:column}
 .info{flex:none;border-right:0;border-bottom:1px solid var(--line);padding:22px 20px}
 .main{padding:22px 20px}
 .pickwrap{flex-direction:column}
 .cal{max-width:none}
 .times{flex:none;max-height:none;border-left:0;padding:0}
 .times{display:grid;grid-template-columns:1fr 1fr;column-gap:8px;align-content:start}
 .times h3,.times .slot.sel,.times>p{grid-column:1/-1}
 .day{height:42px}
 .shell{padding:16px 12px}
 .agenda .card{padding:22px 18px}
 .ev .t{flex-basis:92px}
}
"""

PICK_JS = """
(function(){
const D=JSON.parse(document.getElementById('slots').textContent);
const days=Object.keys(D).sort();
const cal=document.getElementById('grid'),title=document.getElementById('month'),
 times=document.getElementById('times'),prev=document.getElementById('prev'),next=document.getElementById('next');
const pad=n=>String(n).padStart(2,'0');
const key=(y,m,d)=>y+'-'+pad(m+1)+'-'+pad(d);
const today=new Date();const todayKey=key(today.getFullYear(),today.getMonth(),today.getDate());
const want=new URLSearchParams(location.search).get('d');
let sel=days.includes(want)?want:days[0];
let y,m;
if(sel){y=+sel.slice(0,4);m=+sel.slice(5,7)-1}else{y=today.getFullYear();m=today.getMonth()}
const months=[...new Set(days.map(d=>d.slice(0,7)))];
const fmtMonth=new Intl.DateTimeFormat('en-GB',{month:'long',year:'numeric'});
const fmtDay=new Intl.DateTimeFormat('en-GB',{weekday:'long',day:'numeric',month:'long'});
function draw(){
 title.textContent=fmtMonth.format(new Date(y,m,1));
 const ym=y+'-'+pad(m+1);
 prev.disabled=!months.some(x=>x<ym);next.disabled=!months.some(x=>x>ym);
 let h='';['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].forEach(d=>h+='<div class=dow>'+d+'</div>');
 const first=(new Date(y,m,1).getDay()+6)%7, n=new Date(y,m+1,0).getDate();
 for(let i=0;i<first;i++)h+='<div></div>';
 for(let d=1;d<=n;d++){const k=key(y,m,d);const open=!!D[k];
  h+='<button type=button class="day'+(open?' open':'')+(k===sel?' sel':'')+(k===todayKey?' today':'')+'" '+(open?'data-k="'+k+'"':'disabled')+'>'+d+'</button>'}
 cal.innerHTML=h;
 cal.querySelectorAll('.day.open').forEach(b=>b.onclick=()=>{sel=b.dataset.k;draw();list()});
}
function list(){
 if(!sel){times.innerHTML='<p class=empty>No free times in the next couple of weeks.</p>';return}
 const [yy,mm,dd]=sel.split('-').map(Number);
 let h='<h3>'+fmtDay.format(new Date(yy,mm-1,dd))+'</h3>';
 D[sel].forEach(([t,href])=>h+='<div class=slot><button type=button>'+t+'</button><a href="'+href+'">Next</a></div>');
 times.innerHTML=h;
 times.querySelectorAll('.slot button').forEach(b=>b.onclick=()=>{
  times.querySelectorAll('.slot').forEach(s=>s.classList.remove('sel'));b.parentNode.classList.add('sel')});
}
prev.onclick=()=>{const ym=y+'-'+pad(m+1);const p=months.filter(x=>x<ym).pop();if(p){y=+p.slice(0,4);m=+p.slice(5)-1;draw()}};
next.onclick=()=>{const ym=y+'-'+pad(m+1);const p=months.find(x=>x>ym);if(p){y=+p.slice(0,4);m=+p.slice(5)-1;draw()}};
draw();list();
})();
"""

WHERE_JS = """
document.querySelector('form').addEventListener('submit',e=>{
 const b=document.getElementById('go'); if(b.disabled){e.preventDefault();return}
 b.disabled=true; b.innerHTML='<span class=spin></span>Booking\u2026';
});
window.addEventListener('pageshow',()=>{const b=document.getElementById('go');if(b){b.disabled=false;b.textContent='Schedule meeting'}});
document.querySelectorAll('input[name=where_type]').forEach(r=>r.onchange=()=>{
 const v=document.querySelector('input[name=where_type]:checked').value;
 const box=document.getElementById('wherebox');box.style.display=v==='video'?'none':'block';
 document.getElementById('wherelabel').textContent=v==='place'?'Where should we meet?':'Phone number or details';
});
"""


def esc(s) -> str:
    return html.escape(str(s or ""))


EMBED_JS = """
(function(){if(window.parent===window)return;let last=0;
function send(){const h=document.documentElement.scrollHeight;if(h!==last){last=h;
 parent.postMessage({schrodinger:'height',height:h},'*')}}
new ResizeObserver(send).observe(document.body);window.addEventListener('load',send);send();})();
"""

FOOT = "<div class=foot>Schr&ouml;dinger&rsquo;s Meeting &middot; a meeting that only happens if you both want it</div>"


def look_query(look) -> str:
    """Extra query string that keeps the theme / embed mode on the next page."""
    look = look or {}
    q = ""
    if look.get("embed"):
        q += "&embed=1"
    if look.get("theme"):
        q += "&theme=" + look["theme"]
    if look.get("move"):
        q += "&move=" + look["move"]
    return q


def look_inputs(look) -> str:
    look = look or {}
    out = ""
    if look.get("embed"):
        out += "<input type=hidden name=embed value=1>"
    if look.get("theme"):
        out += f"<input type=hidden name=theme value='{esc(look['theme'])}'>"
    if look.get("move"):
        out += f"<input type=hidden name=move value='{esc(look['move'])}'>"
    return out


def page(title: str, body: str, *, script: str = "", look=None) -> str:
    look = look or {}
    classes = " ".join(c for c in (look.get("theme", ""), "embed" if look.get("embed") else "") if c)
    font = ("family=Plus+Jakarta+Sans:wght@400;500;600;700" if look.get("theme") == "mvrx"
            else "family=Inter:wght@400;500;600;700")
    scripts = script + (EMBED_JS if look.get("embed") else "")
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title>"
            "<link rel=preconnect href=https://fonts.googleapis.com>"
            f"<link href='https://fonts.googleapis.com/css2?{font}&display=swap' rel=stylesheet>"
            f"<style>{CSS}</style></head><body class='{classes}'>{body}"
            + (f"<script>{scripts}</script>" if scripts else "")
            + "</body></html>")


KEEN_DEFAULT = ("<b>Only if you&rsquo;re both keen</b>After booking, you each answer privately. "
                "If either of you says no, it quietly cancels for both.")


def info_panel(owner: str, intro: str, length: int, zone: str, extra: str = "", lengths_html: str = "",
               title: str = "", keen_note=None) -> str:
    note = KEEN_DEFAULT if keen_note is None else keen_note
    initial = esc((owner or "?")[:1].upper())
    return (f"<aside class=info><div class=avatar>{initial}</div>"
            f"<div class=owner>{esc(owner)}{(' · ' + esc(intro)) if intro else ''}</div>"
            f"<h1>{esc(title) if title else f'{length} minute meeting'}</h1>"
            "<ul class=meta>"
            f"{extra}"
            f"<li>{ICON['clock']}{length} minutes</li>"
            f"<li>{ICON['video']}Video call, or a place you choose</li>"
            f"<li>{ICON['globe']}{esc(zone)}</li>"
            "</ul>" + lengths_html
            + (f"<div class=keen>{note}</div>" if note else "") + "</aside>")


def pick_page(*, base: str, owner: str, intro: str, zone: str, lengths: list, length: int,
              slots_by_day: dict, title: str = "", look=None, keen_note=None) -> str:
    q = look_query(look)
    lens = ""
    if len(lengths) > 1:
        lens = "<div class=lens>" + "".join(
            f"<a class='pill{' on' if L == length else ''}' href='{esc(base)}?len={L}{q}'>{L} min</a>"
            for L in lengths) + "</div>"
    data = json.dumps(slots_by_day).replace("</", "<\\/")
    body = (
        "<div class=shell><div style='width:100%;max-width:1040px'><div class=card>"
        + info_panel(owner, intro, length, zone, lengths_html=lens, title=title, keen_note=keen_note)
        + "<section class=main><div class=pickwrap>"
        "<div class=cal><div class=calhead><span id=month></span><div class=navs>"
        f"<button class=nav id=prev aria-label='Previous month'>{ICON['left']}</button>"
        f"<button class=nav id=next aria-label='Next month'>{ICON['right']}</button></div></div>"
        "<div class=grid id=grid></div>"
        f"<div class=tz>{ICON['globe']}Times are in {esc(zone)}</div></div>"
        "<div class=times id=times></div></div></section></div>" + FOOT + "</div></div>"
        f"<script type=application/json id=slots>{data}</script>")
    return page(f"Book {owner}", body, script=PICK_JS, look=look)


def form_page(*, base: str, owner: str, intro: str, zone: str, length: int, start: str, when: str,
              title: str = "", look=None, keen_note=None, max_guests: int = 0) -> str:
    q = look_query(look)
    extra = f"<li class=when>{ICON['cal']}{esc(when)}</li>"
    guests = ("<details class=guests><summary>+ Add guests</summary>"
              f"<label for=g>Their emails <span style='font-weight:400;color:var(--muted)'>(up to {max_guests}, "
              "separated by commas)</span></label>"
              "<textarea id=g name=guests rows=2 autocomplete=off placeholder='alex@example.com, sam@example.com'></textarea>"
              "</details>" if max_guests else "")
    about = (f"<input type=hidden name=title value='{esc(title)}'>" if title else
             "<label for=t>What's it about?</label><input id=t name=title placeholder='Intro call' required>")
    body = (
        "<div class=shell><div style='width:100%;max-width:1040px'><div class=card>"
        + info_panel(owner, intro, length, zone, extra=extra, title=title, keen_note=keen_note)
        + f"<section class=main><a class=back href='{esc(base)}?len={length}{q}'>{ICON['back']}Pick another time</a>"
        "<h2>Your details</h2>"
        f"<form method=post action='{esc(base)}'>"
        f"<input type=hidden name=start value='{esc(start)}'><input type=hidden name=length value='{length}'>"
        + look_inputs(look) +
        "<label for=n>Your name</label><input id=n name=name autocomplete=name required>"
        "<label for=e>Email</label><input id=e name=email type=email autocomplete=email required>"
        + about +
        "<label>Where</label><div class=seg>"
        "<label><input type=radio name=where_type value=video checked>Video call</label>"
        "<label><input type=radio name=where_type value=place>In person</label>"
        "<label><input type=radio name=where_type value=freetext>Phone / other</label></div>"
        "<div id=wherebox style='display:none'><label id=wherelabel for=w>Where should we meet?</label>"
        "<input id=w name=where_text></div>"
        + guests +
        "<button class=btn type=submit id=go>Schedule meeting</button>"
        + ("<p class=note>Everyone gets a calendar invite.</p>" if keen_note == "" else
           "<p class=note>Everyone gets a calendar invite and a private "
           "&ldquo;Still keen?&rdquo; link. Nobody sees anyone else&rsquo;s answer.</p>") +
        "</form></section></div>" + FOOT + "</div></div>")
    return page("Your details", body, script=WHERE_JS, look=look)


def message_page(title: str, heading: str, text: str, *, ok: bool = False, summary: str = "",
                 link: str = "", link_text: str = "", look=None) -> str:
    mark = f"<div class=okmark>{ICON['check']}</div>" if ok else ""
    btn = f"<a class=btn href='{esc(link)}'>{esc(link_text)}</a>" if link else ""
    body = (f"<div class=shell><div class='card narrow'>{mark}<h1>{html.escape(heading, quote=False)}</h1>"
            f"<p style='color:var(--muted);margin:0'>{text}</p>{summary}{btn}</div></div>")
    return page(title, body, look=look)


def done_summary(*, title: str, owner: str, when: str, zone: str, where: str) -> str:
    return ("<div class=summary><ul class=meta>"
            f"<li>{ICON['cal']}<span><b>{esc(title)}</b> with {esc(owner)}</span></li>"
            f"<li>{ICON['clock']}{esc(when)}</li>"
            f"<li>{ICON['video']}{esc(where)}</li>"
            f"<li>{ICON['globe']}{esc(zone)}</li></ul></div>")


def agenda_page(*, days: int, legend: list, status_html: str, groups: list, links: list, portal: str = "") -> str:
    """legend: [(name, colour)]; groups: [(day_label, [(times, title, source, colour, guess)])];
    links: [(slug, email)]"""
    leg = "".join(f"<span><i class=dot style='background:{c}'></i>{esc(n)}</span>" for n, c in legend)
    rows = []
    for day, evs in groups:
        rows.append(f"<div class=dayhead>{esc(day)}</div>")
        for t, title, src, c, guess in evs:
            rows.append(f"<div class=ev><span class=t>{esc(t)}</span>"
                        f"<span><i class=dot style='background:{c}'></i>{esc(title)}"
                        f"{' <span class=src>(guess)</span>' if guess else ''}</span>"
                        f"<span class=src>{esc(src)}</span></div>")
    lk = ""
    if links:
        lk = ("<div class=links><h2 style='font-size:15px;margin:0 0 6px'>My booking links</h2>"
              + (f"<div><a href='{esc(portal)}'>Make a link with a chosen length &rarr;</a></div>" if portal else "")
              + "".join(f"<div><a href='/book/{esc(s)}'>/book/{esc(s)}</a> "
                        f"<span style='color:var(--muted);font-size:14px'>invites go to {esc(e)}</span></div>"
                        for s, e in links) + "</div>")
    body = ("<div class=shell><div class=agenda><div class=card>"
            f"<h1>All my calendars</h1><div class=legend><span>Next {days} days</span>{leg}</div>"
            f"{status_html}" + ("".join(rows) or "<p class=empty>Nothing booked.</p>") + lk
            + "</div></div></div>")
    return page("All my calendars", body)


LANDING_CSS = """
.land{max-width:1040px;margin:0 auto;padding:0 20px}
.top{display:flex;align-items:center;justify-content:space-between;padding:22px 0}
.brand{font-weight:700;letter-spacing:-.01em;display:flex;gap:10px;align-items:center;text-decoration:none}
.brand i{width:28px;height:28px;border-radius:8px;background:var(--ink);color:#fff;display:grid;place-items:center;font-style:normal;font-size:15px}
.hero{text-align:center;padding:72px 0 56px}
.hero .eyebrow{display:inline-block;font-size:13px;font-weight:600;color:var(--accent);background:var(--accent-soft);border-radius:999px;padding:5px 12px;margin-bottom:22px}
.hero h1{font-size:clamp(34px,6vw,58px);line-height:1.05;letter-spacing:-.03em;margin:0 auto 18px;max-width:760px}
.hero p{font-size:19px;color:var(--muted);max-width:600px;margin:0 auto 30px}
.cta{display:flex;gap:12px;justify-content:center;flex-wrap:wrap}
.btn.ghost{background:#fff;color:var(--ink);border:1px solid var(--line)}
.btn.ghost:hover{filter:none;border-color:var(--ink)}
.cta .btn{margin-top:0}
.demo{max-width:440px;margin:56px auto 0;background:#fff;border:1px solid var(--line);border-radius:16px;
box-shadow:0 12px 40px rgba(0,0,0,.07);padding:22px;text-align:left}
.demo .q{font-weight:700;margin-bottom:4px}
.demo .w{color:var(--muted);font-size:14px;margin-bottom:16px}
.demo .row{display:flex;gap:8px}
.demo .row span{flex:1;height:44px;border:1px solid var(--line);border-radius:10px;display:grid;place-items:center;font-weight:600}
.demo .row span.on{border-color:var(--accent);background:var(--accent-soft);color:var(--accent)}
.demo .fine{color:var(--muted);font-size:12px;margin-top:12px}
section.block{padding:64px 0;border-top:1px solid var(--line)}
section.block h2{font-size:30px;letter-spacing:-.02em;margin:0 0 10px;text-align:center}
section.block .sub{color:var(--muted);text-align:center;max-width:560px;margin:0 auto 40px}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:18px}
.step{background:#fff;border:1px solid var(--line);border-radius:14px;padding:24px}
.step b.n{display:grid;place-items:center;width:30px;height:30px;border-radius:50%;background:var(--ink);color:#fff;font-size:14px;margin-bottom:14px}
.step h3{margin:0 0 6px;font-size:17px}
.step p{margin:0;color:var(--muted)}
.rules{display:grid;grid-template-columns:repeat(2,1fr);gap:14px;max-width:820px;margin:0 auto}
.rule{display:flex;gap:14px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:18px 20px}
.rule .tag{flex:0 0 auto;font-size:12px;font-weight:700;border-radius:999px;padding:4px 10px;height:fit-content}
.tag.on{background:#dcfce7;color:#15803d}.tag.off{background:#fee2e2;color:#b91c1c}
.rule p{margin:0;color:var(--muted)}.rule b{color:var(--ink)}
.faq{max-width:720px;margin:0 auto}
.faq details{background:#fff;border:1px solid var(--line);border-radius:12px;padding:16px 20px;margin-bottom:10px}
.faq summary{font-weight:600;cursor:pointer}
.faq details p{color:var(--muted);margin:10px 0 0}
.final{text-align:center;padding:72px 0 40px}
.final h2{font-size:30px;letter-spacing:-.02em;margin:0 0 20px}
footer{color:#9ca3af;font-size:13px;text-align:center;padding:30px 0 40px}
@media (max-width:600px){.top .topget{display:none}}
@media (max-width:760px){.steps,.rules{grid-template-columns:1fr}.hero{padding:40px 0 36px}.hero p{font-size:17px}}
"""


def landing_page() -> str:
    body = f"""<style>{LANDING_CSS}</style><div class=land>
<header class=top><a class=brand href="/"><i>S</i>Schr&ouml;dinger&rsquo;s Meeting</a>
<span style="display:flex;gap:8px"><a class="btn ghost" style="height:40px;margin:0;padding:0 18px;white-space:nowrap" href="/login">Sign in</a>
<a class="btn topget" style="height:40px;margin:0;padding:0 18px;white-space:nowrap" href="/login">Get your booking page</a></span></header>

<section class=hero>
 <span class=eyebrow>Both on and off, until you each decide</span>
 <h1>Meetings that only happen if you both actually want them</h1>
 <p>Each of you answers privately. If one of you isn&rsquo;t up for it, it quietly cancels for both, and nobody finds out who said no.</p>
 <div class=cta><a class=btn href="/login">Get your own booking page</a><a class="btn ghost" href="/new">Set up one meeting</a></div>
 <div class=demo>
  <div class=q>Coffee with Sam: still keen to meet?</div>
  <div class=w>Tue 1 Dec, 10:00 &middot; Google Meet</div>
  <div class=row><span class=on>Yes</span><span>Don&rsquo;t mind</span><span>No</span></div>
  <div class=fine>Private. Sam never sees your answer, only whether it&rsquo;s on.</div>
 </div>
</section>

<section class=block id=how>
 <h2>How it works</h2>
 <p class=sub>Like the famous cat in the box, the meeting is both on and off until you each look.</p>
 <div class=steps>
  <div class=step><b class=n>1</b><h3>Set a time</h3><p>Suggest a meeting, or someone books a slot on your booking link. You both get a normal calendar invite.</p></div>
  <div class=step><b class=n>2</b><h3>Answer privately</h3><p>You each get one question: <b>still keen to meet?</b> Tap Yes, Don&rsquo;t mind, or No. Nobody sees the other&rsquo;s answer.</p></div>
  <div class=step><b class=n>3</b><h3>It goes ahead, or quietly doesn&rsquo;t</h3><p>If it&rsquo;s off, you both get the same short &ldquo;cancelled&rdquo; note and the invite disappears. No awkward emails.</p></div>
 </div>
</section>

<section class=block>
 <h2>The rules</h2>
 <p class=sub>Simple enough to explain in one breath.</p>
 <div class=rules>
  <div class=rule><span class="tag on">ON</span><p><b>At least one of you says Yes</b> and nobody says No.</p></div>
  <div class=rule><span class="tag off">OFF</span><p><b>Anyone says No.</b> One honest no is enough.</p></div>
  <div class=rule><span class="tag off">OFF</span><p><b>You both say Don&rsquo;t mind.</b> A meeting nobody wants isn&rsquo;t worth having.</p></div>
  <div class=rule><span class="tag on">ON</span><p><b>No reply counts as Yes.</b> You only need to act if you&rsquo;re not keen.</p></div>
 </div>
</section>

<section class=block>
 <h2>Questions</h2>
 <div class=faq style="margin-top:30px">
  <details><summary>Can the other person tell it was me who said no?</summary><p>No. Whoever said no, you both get exactly the same cancellation message.</p></details>
  <details><summary>Can I change my answer?</summary><p>Yes, any time before the meeting starts. But once it&rsquo;s cancelled it stays cancelled. You can always set up a new one.</p></details>
  <details><summary>What if I forget to answer?</summary><p>Silence counts as Yes, so nothing gets cancelled by accident. We send a gentle nudge a day before and two hours before.</p></details>
  <details><summary>Do I need an account?</summary><p>Not to answer an invite or book someone. To get your own booking page, sign in with your email or Google and connect your calendar. We only ever see when you&rsquo;re busy, never what your events are.</p></details>
 </div>
</section>

<section class=final><h2>Only meet when it&rsquo;s mutual.</h2><a class=btn href="/login">Get your own booking page</a></section>
<footer>Schr&ouml;dinger&rsquo;s Meeting &middot; <a href="/privacy">Privacy</a> &middot; <a href="/terms">Terms</a></footer>
</div>"""
    return page("Schrödinger’s Meeting", body)


# ---------------------------------------------------------------- embed
# Paste on any website:
#   <script src="https://schrodingersmeeting.com/embed.js" data-link="/book/mvrx" data-theme="mvrx"></script>
EMBED_LOADER = """(function(){
var s=document.currentScript;if(!s)return;
var origin=new URL(s.src).origin;
var u=new URL(s.getAttribute('data-link')||'/book',origin);
u.searchParams.set('embed','1');
var th=s.getAttribute('data-theme');if(th)u.searchParams.set('theme',th);
var f=document.createElement('iframe');
f.src=u.href;f.title='Book a time';
f.style.cssText='width:100%;border:0;display:block;min-height:640px;background:transparent;color-scheme:light';
s.parentNode.insertBefore(f,s);
window.addEventListener('message',function(e){
 if(e.origin!==origin||e.source!==f.contentWindow)return;
 var d=e.data;if(d&&d.schrodinger==='height'){f.style.minHeight='0';f.style.height=d.height+'px';}
});
})();
"""


def embed_code(base_url: str, path: str, theme: str = "") -> str:
    t = f' data-theme="{theme}"' if theme else ""
    return f'<script src="{base_url}/embed.js" data-link="{path}"{t}></script>'


PORTAL_CSS = """
.portal{width:100%;max-width:1120px}
.ptop{display:flex;justify-content:space-between;align-items:flex-end;margin-bottom:24px;gap:16px;flex-wrap:wrap}
.ptop h1{margin:0;font-size:40px;letter-spacing:-.03em}
.steps{display:flex;gap:8px;margin:0 0 24px}.steps span{flex:1;height:4px;border-radius:99px;background:var(--line)}.steps span.on{background:var(--accent)}
.acard h1{font-size:30px;letter-spacing:-.03em;margin:0 0 8px}
.acard .lede{color:var(--muted);font-size:16px;margin:0}
.calsplit{display:flex;flex-wrap:wrap;gap:48px;align-items:flex-start;max-width:1040px;margin:0 auto}
.calpitch{flex:1 1 380px;display:flex;flex-direction:column;gap:20px;padding-top:12px}
.calpitch h1{font-size:44px;line-height:1.08;letter-spacing:-.03em;margin:0}
.calpitch p{margin:0;font-size:17px;color:var(--muted);max-width:420px}
.chip{display:inline-flex;align-self:flex-start;align-items:center;gap:8px;font-size:13px;font-weight:600;color:var(--accent-ink);background:var(--accent-soft);padding:6px 12px;border-radius:99px}
.chip .dot,.tagp .dot{width:7px;height:7px;border-radius:50%;background:var(--accent);display:inline-block}
.tagp .dot{width:6px;height:6px;margin-right:6px;vertical-align:1px}
.tagp.bad{background:#FDECEA;color:#B42318}
.daydemo{background:#fff;border:1px solid var(--line);border-radius:16px;padding:18px;max-width:420px}
.daydemo .dh{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);font-weight:500;margin-bottom:10px}
.daydemo .dg{display:grid;grid-template-columns:72px minmax(0,1fr);gap:8px;align-items:center;font-size:12px;color:#3D3D3A}
.daydemo .bar{position:relative;height:14px;background:var(--bg);border-radius:4px}
.daydemo .bar i{position:absolute;top:0;bottom:0;border-radius:4px}
.daydemo .bar i.b{background:#3D6FD8}.daydemo .bar i.o{background:#E08A2E}
.daydemo .bar.free{background:var(--ink)}.daydemo .bar.free i{background:var(--accent);border-radius:0}
.daydemo .fr{font-weight:600;color:var(--ink)}
.calbox{flex:1 1 420px;display:flex;flex-direction:column;gap:14px;box-shadow:0 1px 2px rgba(17,17,17,.04),0 12px 32px rgba(17,17,17,.06)}
.calbox h2{margin:0 0 4px;font-size:20px}
.cbtn{display:flex;align-items:center;gap:14px;min-height:64px;padding:0 18px;border:1px solid var(--field);border-radius:14px;text-decoration:none;color:var(--ink)}
.cbtn:hover{border-color:var(--ink)}
.cbtn .tx{flex:1;display:flex;flex-direction:column;gap:2px;font-size:15px}
.cbtn .tx span{font-size:13px;color:var(--muted)}
.cbtn .chev{color:var(--muted);width:18px;height:18px;flex-basis:18px}
.ic{width:36px;height:36px;border-radius:10px;display:grid;place-items:center;flex:0 0 36px}
.ic svg{width:20px;height:20px;flex-basis:20px}
.ic.g{background:#EAF1FD;color:#3D6FD8}.ic.o{background:#E6F2FA;color:#1F6FA8}.ic.l{background:var(--soft);color:var(--muted)}
.icsbox{border-top:1px solid var(--line);padding-top:14px}
.icsbox summary{font-size:14px;color:var(--muted);cursor:pointer}
.pnote{display:flex;gap:10px;align-items:flex-start;font-size:13px;color:var(--muted);background:var(--bg);border-radius:12px;padding:12px 14px;margin-top:4px}
.pnote svg{width:16px;height:16px;flex-basis:16px;color:var(--accent);margin-top:2px}
.calwrap{max-width:680px;margin:0 auto;display:flex;flex-direction:column;gap:20px}
.calwrap h1.big{font-size:34px;letter-spacing:-.03em;margin:8px 0 0}
.calwrap .ds-banner{margin:0}
.calwrap .btn{align-self:flex-start;margin-top:0}
.calwrap .icsbox{border:0;padding:0}
.callist{padding:8px 24px}
.calrow{display:flex;flex-wrap:wrap;align-items:center;gap:14px;padding:18px 0;border-top:1px solid var(--line)}
.calrow:first-child{border-top:0}
.calrow .tx{flex:1 1 220px;display:flex;flex-direction:column;gap:2px}
.calrow .tx span{font-size:13px;color:var(--muted)}
.calrow .err{color:#B42318;font-size:13px}
.addrow{display:flex;gap:10px;flex-wrap:wrap}
.addpill{display:inline-flex;align-items:center;height:44px;padding:0 16px;border:1px dashed #BDBDB6;border-radius:99px;text-decoration:none;font-size:14px;font-weight:500;color:var(--ink);background:#fff}
.addpill:hover{border-color:var(--ink)}
h2.sect{font-size:20px;font-weight:600;letter-spacing:-.01em;margin:8px 0 16px}
.ptop p{margin:4px 0 0;color:var(--muted);font-size:14px}
.pcols{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:28px;align-items:start}
.panel{background:#fff;border:1px solid var(--line);border-radius:20px;padding:28px;max-width:none;min-width:0;box-shadow:0 1px 2px rgba(17,17,17,.04)}
.side{min-width:0}
.panel h2{margin:0 0 4px}
.panel label.t{display:block;font-weight:600;font-size:13px;color:#3D3D3A;margin:22px 0 8px}
.chips{display:flex;gap:8px;flex-wrap:wrap}
.chips label{margin:0;cursor:pointer;position:relative}
.chips input[type=radio]{position:absolute;opacity:0;pointer-events:none;width:1px;height:1px;left:0;top:0}
.chips span{display:inline-flex;align-items:center;height:40px;padding:0 16px;border:1px solid var(--field);border-radius:10px;font-size:14px;font-weight:500;color:var(--ink)}
.chips input:checked+span{background:var(--sel);border-color:var(--sel);color:#fff}
.chips input:focus-visible+span{outline:2px solid var(--accent);outline-offset:2px}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.two label.t{margin-top:22px}
.days{width:70px;display:inline-block;height:40px;margin-left:8px}
.made{border:2px solid var(--accent);background:var(--accent-soft);border-radius:16px;padding:18px 20px;margin-bottom:20px}
.made b{color:var(--accent-ink)}
.copyrow{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}
.copyrow code{flex:1;min-width:220px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:11px 12px;font-size:13px;overflow-x:auto;white-space:nowrap}
.sbtn{height:42px;padding:0 16px;border-radius:10px;border:1px solid var(--field);background:#fff;font:inherit;font-size:14px;font-weight:500;cursor:pointer;color:var(--ink)}
.sbtn:hover{border-color:var(--ink)}
a.sbtn{display:inline-flex;align-items:center;justify-content:center;text-decoration:none}
.sbtn.go{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.side h3{font-size:15px;margin:0 0 12px;font-weight:600}
.side h3+.item,.side .item+.item{margin-top:10px}
.item{background:#fff;border:1px solid var(--line);border-radius:16px;padding:16px 18px}
.item .row{display:flex;justify-content:space-between;align-items:center;gap:10px}
.item .who{font-weight:600;font-size:14px}
.item .sub{color:var(--muted);font-size:13px;margin-top:4px}
.item .acts{display:flex;gap:6px;margin-top:10px;flex-wrap:wrap}
.item .acts .sbtn{height:32px;padding:0 10px;font-size:13px}
.item.dim{opacity:.55}
.tagp{font-size:12px;font-weight:600;padding:3px 9px;border-radius:999px;background:var(--soft);color:#3D3D3A;white-space:nowrap}
.tagp.on{background:var(--accent-soft);color:var(--accent-ink)}
.tagp.wait{background:#F6F1E6;color:#7A5A12}
.side section{margin-bottom:28px}
.lname{display:flex;align-items:center;border:1px solid var(--field);border-radius:10px;overflow:hidden;background:#fff}
.lname span{padding:0 4px 0 12px;color:var(--muted);font-size:14px;white-space:nowrap}
.lname input{border:0;height:42px;padding:0 12px 0 0;min-width:0}
.lname input:focus{outline:none}
.lname:focus-within{outline:2px solid var(--accent);outline-offset:-1px}
.lnmsg{font-size:13px;margin-top:6px;min-height:18px}
.lnmsg.ok{color:var(--accent-ink)}.lnmsg.bad{color:#B42318}
.rem{display:flex !important;align-items:center;gap:8px;font-weight:400 !important;font-size:14px !important;margin:22px 0 0 !important;cursor:pointer}
.rem input{width:16px;height:16px;margin:0}
.formbtns{display:flex;gap:10px;flex-wrap:wrap;align-items:center}
.btn.ghostbtn{background:#fff;color:var(--ink);border:1px solid var(--field)}
.btn.ghostbtn:hover{background:#fff;border-color:var(--ink)}
.perr,.pok{border-radius:12px;padding:12px 16px;margin-bottom:16px;font-size:14px;font-weight:500}
.perr{background:#FDECEA;color:#B42318}.pok{background:var(--accent-soft);color:var(--accent-ink)}
@media (max-width:900px){.pcols{grid-template-columns:1fr}.two{grid-template-columns:1fr}}
"""

NAME_JS = """
(function(){const i=document.getElementById('ln'),m=document.getElementById('lnmsg');let t;
i.addEventListener('input',()=>{clearTimeout(t);const v=i.value.trim();
 if(!v){m.textContent='';m.className='lnmsg';return}
 t=setTimeout(()=>fetch(CHECK+'?name='+encodeURIComponent(v)).then(r=>r.json()).then(d=>{
  if(i.value.trim()!==v)return;
  m.className='lnmsg '+(d.ok?'ok':'bad');
  m.textContent=d.ok?('\u2713 /b/'+d.name+' is free'):(d.name?('/b/'+d.name+': '):'')+d.reason;
 }),300)});})();
"""

APP_CSS = """
.topbar{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;margin:-8px 0 40px}
.pillnav{display:flex;gap:4px;background:#fff;border:1px solid var(--line);border-radius:999px;padding:4px;flex-wrap:wrap}
.pillnav a{padding:8px 16px;border-radius:999px;text-decoration:none;font-size:14px;font-weight:500;color:var(--muted)}
.pillnav a:hover{color:var(--ink)}
.pillnav a.on{background:var(--ink);color:#fff}
.acct{position:relative}
.acct summary{list-style:none;display:flex;align-items:center;gap:10px;cursor:pointer;font-weight:500;font-size:15px}
.acct summary::-webkit-details-marker{display:none}
.acct summary svg{width:16px;height:16px;flex-basis:16px;color:var(--muted)}
.acct .av{width:32px;height:32px;border-radius:50%;background:var(--ink);color:#fff;display:grid;place-items:center;font-size:14px;font-weight:600}
.acct .menu{position:absolute;right:0;top:calc(100% + 8px);background:#fff;border:1px solid var(--line);border-radius:14px;
box-shadow:0 12px 32px rgba(17,17,17,.1);padding:8px;min-width:220px;z-index:20}
.acct .menu .em{color:var(--muted);font-size:13px;padding:8px 12px}
.acct .menu a,.acct .menu button{display:block;width:100%;text-align:left;padding:8px 12px;border-radius:8px;border:0;background:none;
font:inherit;font-size:14px;color:var(--ink);text-decoration:none;cursor:pointer}
.acct .menu a:hover,.acct .menu button:hover{background:var(--soft)}
.acct .menu form{margin:0}
@media (max-width:720px){.acct .nm{display:none}.topbar{margin-bottom:28px}.pillnav{order:3;width:100%;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;justify-content:flex-start}
.pillnav::-webkit-scrollbar{display:none}
.pillnav:not(.end){-webkit-mask-image:linear-gradient(90deg,#000 85%,transparent);mask-image:linear-gradient(90deg,#000 85%,transparent)}.pillnav a{white-space:nowrap;padding:8px 12px;flex-shrink:0}}
.appnav{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin-bottom:28px;padding-bottom:16px;border-bottom:1px solid var(--line)}
.appnav .brand{font-weight:600;margin-right:14px;text-decoration:none}
.appnav a.tab{padding:8px 12px;border-radius:10px;text-decoration:none;font-size:14px;font-weight:500;color:#3D3D3A}
.appnav a.tab:hover{background:var(--soft)}
.appnav a.tab.on{background:var(--soft);color:var(--ink);font-weight:600}
.appnav .grow{flex:1}
.appnav form{margin:0}
.appnav .who{font-size:13px;color:var(--muted);margin-right:6px}
.publink{display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:#fff;border:1px solid var(--line);border-radius:20px;padding:20px 24px;margin-bottom:32px;box-shadow:0 1px 2px rgba(17,17,17,.04)}
.publink .lbl{color:var(--muted);font-size:14px}
.publink .url{font-size:20px;font-weight:600;letter-spacing:-.01em;overflow-wrap:anywhere;min-width:0}
.publink .sbtn{height:44px;padding:0 18px;border-radius:12px;display:inline-flex;align-items:center;text-decoration:none;font-size:15px}
.publink .grow{flex:1}
.warnbox{background:#F6F1E6;color:#7A5A12;border-radius:14px;padding:14px 18px;margin-bottom:24px;font-size:14px}
.warnbox a{color:inherit;font-weight:600}
.panel+.panel{margin-top:20px}
.panel .row2{display:flex;gap:12px;align-items:flex-end;flex-wrap:wrap}
.panel .row2>div{flex:1;min-width:160px}
.listrow{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 0;border-top:1px solid var(--line)}
.listrow:first-of-type{border-top:0}
.listrow .sub{color:var(--muted);font-size:13px;overflow-wrap:anywhere}
.listrow>div:first-child{min-width:0}
@media (max-width:600px){.listrow{flex-direction:column;align-items:stretch}.listrow .acts{flex-wrap:wrap}}
.listrow .err{color:#B42318;font-size:13px}
.gbtn{display:flex;align-items:center;justify-content:center;gap:10px;height:52px;padding:0 18px;border:1px solid var(--field);border-radius:14px;background:#fff;color:var(--ink);font:inherit;font-weight:600;text-decoration:none;cursor:pointer}
.gbtn:hover{border-color:var(--ink)}
.gbtn svg{width:18px;height:18px;flex-basis:18px}
.days7{display:flex;gap:6px;flex-wrap:wrap}
.days7 label{margin:0;position:relative;cursor:pointer}
.days7 input{position:absolute;opacity:0;width:1px;height:1px}
.days7 span{display:inline-flex;align-items:center;justify-content:center;width:52px;height:40px;border:1px solid var(--field);border-radius:10px;font-size:14px;font-weight:500}
.days7 input:checked+span{background:var(--sel);border-color:var(--sel);color:#fff}
.or{display:flex;align-items:center;gap:12px;color:var(--muted);font-size:13px;margin:22px 0}
.or:before,.or:after{content:"";flex:1;height:1px;background:var(--line)}
.prose{max-width:720px}
.prose h2{margin-top:28px}
.prose p,.prose li{color:#3D3D3A}
"""

PORTAL_JS = """
document.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>{
 navigator.clipboard.writeText(b.dataset.copy).then(()=>{const t=b.textContent;b.textContent='Copied';setTimeout(()=>b.textContent=t,1400)})});
"""


def portal_page(*, action: str, base_url: str, pages: dict, links: list, upcoming: list, made: str,
                manage_upcoming: bool = False,
                error: str = "", notice: str = "", defaults=None, page_path=None, nav: str = "",
                standing_title: str = "Your standing links", extra_side: str = "",
                standing_pages=None, heading: str = "Your booking links", after_heading: str = "",
                subtitle: str = "Private to you. Make a link with the length you want, or copy the code for a website.") -> str:
    """pages: {slug: {owner_email, lengths, label?}}. page_path(slug) gives each page's public path."""
    page_path = page_path or (lambda sl: f"/book/{sl}")
    d = defaults or {}
    d_min = int(d.get("minutes") or 30)
    d_slug = d.get("slug") or ""
    d_mode = d.get("mode") or "always"
    d_days = int(d.get("days") or 7)
    d_title = d.get("title") or ""
    def theme_for(slug):
        pg = pages.get(slug, {})
        if pg.get("theme"):
            return pg["theme"]
        return "mvrx" if "mvrxlabs.com" in (pg.get("owner_email") or "").lower() else ""

    cal_opts = "".join(f"<option value='{esc(sl)}'{' selected' if sl == d_slug else ''}>{esc(pg['owner_email'])}</option>"
                       for sl, pg in pages.items())
    if len(pages) == 1:
        cal_field = f"<input type=hidden name=slug value='{esc(next(iter(pages)))}'>"
    else:
        cal_field = ("<div><label class=t for=cal>Which calendar it goes in</label>"
                     f"<select id=cal name=slug>{cal_opts}</select></div>")
    choices = sorted({15, 20, 30, 45, 60, 90, d_min})
    lens = "".join(f"<label><input type=radio name=minutes value={m}{' checked' if m == d_min else ''}>"
                   f"<span>{m} min</span></label>" for m in choices)
    def mode(v, label):
        return (f"<label><input type=radio name=mode value={v}{' checked' if v == d_mode else ''}>"
                f"<span>{label}</span></label>")
    modes = (mode("always", "Always") + mode("once", "Once only") + mode("days", "For a few days")
             + f"<input class=days type=number name=days value={d_days} min=1 max=90 aria-label='How many days'>")
    made_html = ""
    for l in links:
        if l["code"] == made:
            url = f"{base_url}/b/{l['code']}"
            code = embed_code(base_url, f"/b/{l['code']}", theme_for(l["slug"]))
            made_html = (f"<div class=made><b>Your link is ready.</b> {esc(l['title'])} · {l['minutes']} min · {esc(l['state'])}"
                         f"<div class=copyrow><code>{esc(url)}</code>"
                         f"<button type=button class='sbtn go' data-copy='{esc(url)}'>Copy link</button>"
                         f"<button type=button class=sbtn data-copy='{esc(code)}'>Copy website code</button></div></div>")
    form = (f"<form class=panel method=post action='{esc(action)}'>"
            "<h2>Make a booking link</h2><p class=note style='margin:0'>Choose how long they can book, then send the link.</p>"
            f"<label class=t>How long can they book?</label><div class=chips>{lens}</div>"
            f"<div class=two>{cal_field}"
            "<div><label class=t for=nm>Name they see</label>"
            f"<input id=nm name=title placeholder='Intro call' maxlength=80 value='{esc(d_title)}'></div></div>"
            "<label class=t for=ln>Link name <span style='font-weight:400;color:var(--muted)'>(optional, leave blank for a random one)</span></label>"
            f"<div class=lname><span>{esc(base_url.split('://')[-1])}/b/</span>"
            "<input id=ln name=name maxlength=40 placeholder='coffee-with-sam' autocomplete=off></div>"
            "<div id=lnmsg class=lnmsg></div>"
            f"<label class=t>Link works</label><div class=chips>{modes}</div>"
            "<label class=t for=nt>Private note to yourself <span style='font-weight:400;color:var(--muted)'>(they never see it)</span></label>"
            "<input id=nt name=note placeholder='e.g. Met at the founders dinner' maxlength=200>"
            "<label class=rem><input type=checkbox name=remember value=1> Also save these as my defaults</label>"
            "<div class=formbtns><button class=btn type=submit>Make link</button>"
            f"<button class='btn ghostbtn' type=submit formaction='{esc(action.rsplit('/links', 1)[0])}/defaults' formnovalidate>"
            "Just save as defaults</button></div></form>")

    std = []
    for sl, pg in (pages if standing_pages is None else standing_pages).items():
        path = page_path(sl)
        url = f"{base_url}{path}"
        code = embed_code(base_url, path, theme_for(sl))
        std.append(f"<div class=item><div class=row><span class=who>{esc(pg.get('label') or path)}</span>"
                   f"<span class='tagp on'>Always on</span></div>"
                   f"<div class=sub>{esc(path if pg.get('label') else pg['owner_email'])} · "
                   f"{', '.join(str(x) for x in pg.get('lengths', [30]))} min</div>"
                   f"<div class=acts><button type=button class=sbtn data-copy='{esc(url)}'>Copy link</button>"
                   f"<button type=button class=sbtn data-copy='{esc(code)}'>Copy website code</button></div></div>")
    mine = []
    for l in links:
        url = f"{base_url}/b/{l['code']}"
        code = embed_code(base_url, f"/b/{l['code']}", theme_for(l["slug"]))
        cal = "" if len(pages) == 1 else pages.get(l["slug"], {}).get("owner_email", l["slug"])
        note = f" · {esc(l['note'])}" if l["note"] else ""
        acts = (f"<button type=button class=sbtn data-copy='{esc(url)}'>Copy link</button>"
                f"<button type=button class=sbtn data-copy='{esc(code)}'>Website code</button>") if l["open"] else ""
        mine.append(f"<div class='item{'' if l['open'] else ' dim'}'><div class=row>"
                    f"<span class=who>{esc(l['title'])} · {l['minutes']} min</span>"
                    f"<span class='tagp{' on' if l['open'] else ''}'>{esc(l['state'])}</span></div>"
                    f"<div class=sub>/b/{esc(l['code'])}{(' · ' + esc(cal)) if cal else ''}{note}</div><div class=acts>{acts}"
                    f"<form method=post action='{esc(action)}/{esc(l['code'])}/off' style='margin:0'>"
                    "<button class=sbtn>Remove</button></form></div></div>")
    up = []
    for m in upcoming:
        cls = "wait" if m["status"] != "On" else "on"
        acts = ""
        if manage_upcoming and m.get("id"):
            acts = ("<details class=manage><summary>Cancel or move</summary><div class=acts>"
                    f"<form method=post action='/app/meetings/{esc(m['id'])}/cancel' style='margin:0'>"
                    "<input type=hidden name=move value=1><button class=sbtn>Ask for a new time</button></form>"
                    f"<form method=post action='/app/meetings/{esc(m['id'])}/cancel' style='margin:0'>"
                    "<button class=sbtn>Cancel it</button></form></div></details>")
        up.append(f"<div class=item><div class=row><span class=who>{esc(m['who'])}</span>"
                  f"<span class='tagp {cls}'>{esc(m['status'])}</span></div>"
                  f"<div class=sub>{esc(m['title'])}<br>{esc(m['when'])}"
                  + (f"<br>{esc(m['guests'])}" if m.get("guests") else "") + f"</div>{acts}</div>")
    side = ("<div class=side>"
            "<section><h3>Coming up</h3>" + ("".join(up) or "<p class=note>Nothing booked yet.</p>") + "</section>"
            "<section><h3>Links you've made</h3>" + ("".join(mine) or "<p class=note>None yet.</p>") + "</section>"
            + ((f"<section><h3>{esc(standing_title)}</h3>" + ("".join(std) or "<p class=note>None yet.</p>")
                + "</section>") if standing_title else "") + extra_side + "</div>")
    import design
    body = (f"<style>{PORTAL_CSS}{APP_CSS}{design.DS_CSS}</style><div class=shell><div class=portal>{nav}"
            f"<div class=ptop><div><h1>{esc(heading)}</h1>"
            + (f"<p>{esc(subtitle)}</p>" if subtitle else "") + "</div></div>" + after_heading
            + "<h2 id=links class=sect>Private links</h2>"
            + (f"<div class=perr>{esc(error)}</div>" if error else "")
            + (f"<div class=pok>{esc(notice)}</div>" if notice else "")
            + f"{made_html}<div class=pcols>{form}{side}</div>{FOOT}</div></div>")
    js = PORTAL_JS + "const CHECK=" + json.dumps(action + "/check") + ";" + NAME_JS
    return page("Your booking links", body, script=js)
