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
:root{--ink:#111827;--muted:#6b7280;--line:#e5e7eb;--soft:#f3f4f6;--bg:#f7f7f8;
--accent:#0b63f6;--accent-soft:#e8f0ff;--ok:#16a34a}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;-webkit-font-smoothing:antialiased}
a{color:inherit}
.shell{min-height:100vh;display:flex;align-items:flex-start;justify-content:center;padding:48px 16px}
.card{background:#fff;border:1px solid var(--line);border-radius:14px;box-shadow:0 1px 2px rgba(0,0,0,.04),0 12px 32px rgba(0,0,0,.06);
display:flex;width:100%;max-width:1020px;min-height:560px;overflow:hidden}
.card.narrow{max-width:520px;min-height:0;flex-direction:column;padding:40px 36px;text-align:center;align-items:center}
.info{flex:0 0 300px;padding:28px 28px;border-right:1px solid var(--line)}
.main{flex:1;padding:28px 32px;min-width:0}
.avatar{width:44px;height:44px;border-radius:50%;background:var(--ink);color:#fff;display:grid;place-items:center;font-weight:600;font-size:18px}
.owner{color:var(--muted);font-weight:500;margin-top:14px}
h1{font-size:24px;line-height:1.25;margin:4px 0 18px;font-weight:700;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 20px;font-weight:700}
.meta{list-style:none;padding:0;margin:0 0 22px}
.meta li{display:flex;gap:10px;align-items:flex-start;color:var(--muted);font-weight:500;margin:10px 0}
svg{width:20px;height:20px;flex:0 0 20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.lens{display:flex;gap:8px;flex-wrap:wrap}
.pill{border:1px solid var(--line);border-radius:999px;padding:6px 14px;text-decoration:none;font-weight:600;font-size:14px}
.pill:hover{border-color:var(--ink)}
.pill.on{background:var(--ink);color:#fff;border-color:var(--ink)}
.pickwrap{display:flex;gap:28px}
.cal{flex:1;min-width:0;max-width:420px}
.calhead{display:flex;align-items:center;justify-content:center;gap:18px;margin-bottom:14px;font-weight:600}
.nav{border:0;background:var(--accent-soft);color:var(--accent);width:34px;height:34px;border-radius:50%;cursor:pointer;display:grid;place-items:center}
.nav:disabled{background:transparent;color:#cbd5e1;cursor:default}
.grid{display:grid;grid-template-columns:repeat(7,1fr);gap:6px;text-align:center}
.dow{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;padding:4px 0}
.day{aspect-ratio:1;max-width:48px;width:100%;margin:auto;border-radius:50%;border:0;background:none;font:inherit;color:#9ca3af;display:grid;place-items:center}
.day.open{background:var(--accent-soft);color:var(--accent);font-weight:700;cursor:pointer}
.day.open:hover{background:#d6e4ff}
.day.sel{background:var(--accent);color:#fff}
.day.today{position:relative}
.day.today:after{content:"";position:absolute;bottom:6px;width:4px;height:4px;border-radius:50%;background:currentColor}
.tz{margin-top:22px;color:var(--muted);font-size:13px;display:flex;gap:8px;align-items:center}
.tz svg{width:16px;height:16px;flex-basis:16px}
.times{flex:0 0 220px;max-height:440px;overflow-y:auto;padding-right:4px}
.times h3{font-size:15px;font-weight:600;margin:6px 0 16px}
.slot{display:flex;gap:8px;margin-bottom:10px}
.slot button,.slot a{flex:1;height:48px;border-radius:8px;font:inherit;font-weight:700;display:grid;place-items:center;text-decoration:none;cursor:pointer}
.slot button{border:1px solid #b9cffb;background:#fff;color:var(--accent);transition:border-color .1s}
.slot button:hover{border:2px solid var(--accent)}
.slot.sel button{background:#4b5563;border-color:#4b5563;color:#fff}
.slot a{display:none;background:var(--accent);color:#fff}
.slot.sel a{display:grid}
.empty{color:var(--muted);padding:40px 0}
.back{display:inline-grid;place-items:center;width:40px;height:40px;border-radius:50%;border:1px solid var(--line);color:var(--accent);margin-bottom:18px}
.back:hover{background:var(--accent-soft)}
form{max-width:440px}
label{display:block;font-weight:600;font-size:14px;margin:18px 0 6px}
input,select,textarea{width:100%;height:44px;border:1px solid #d1d5db;border-radius:8px;padding:0 12px;font:inherit;background:#fff;color:var(--ink)}
input:focus,select:focus{outline:2px solid var(--accent);outline-offset:-1px;border-color:transparent}
.seg{display:flex;gap:8px;flex-wrap:wrap}
.seg label{margin:0;flex:1;min-width:110px;border:1px solid #d1d5db;border-radius:8px;height:44px;display:flex;align-items:center;justify-content:center;gap:6px;font-weight:500;cursor:pointer}
.seg input{display:none}
.seg label:has(input:checked){border-color:var(--accent);background:var(--accent-soft);color:var(--accent);font-weight:600}
.btn{display:inline-flex;align-items:center;justify-content:center;height:46px;padding:0 26px;margin-top:26px;border:0;border-radius:999px;background:var(--accent);color:#fff;font:inherit;font-weight:700;cursor:pointer;text-decoration:none}
.btn:hover{filter:brightness(.95)}
.note{color:var(--muted);font-size:13px;margin-top:14px}
.okmark{width:56px;height:56px;border-radius:50%;background:#dcfce7;color:var(--ok);display:grid;place-items:center;margin-bottom:16px}
.okmark svg{width:28px;height:28px;flex-basis:28px;stroke-width:2.4}
.summary{border:1px solid var(--line);border-radius:10px;padding:16px 18px;text-align:left;width:100%;margin:18px 0 6px}
.summary .meta{margin:0}
.summary b{color:var(--ink)}
.foot{color:#9ca3af;font-size:12px;text-align:center;margin-top:18px}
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
 .times{flex:none;max-height:none}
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
document.querySelectorAll('input[name=where_type]').forEach(r=>r.onchange=()=>{
 const v=document.querySelector('input[name=where_type]:checked').value;
 const box=document.getElementById('wherebox');box.style.display=v==='video'?'none':'block';
 document.getElementById('wherelabel').textContent=v==='place'?'Where should we meet?':'Phone number or details';
});
"""


def esc(s) -> str:
    return html.escape(str(s or ""))


def page(title: str, body: str, *, script: str = "") -> str:
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title>"
            "<link rel=preconnect href=https://fonts.googleapis.com>"
            "<link href='https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap' rel=stylesheet>"
            f"<style>{CSS}</style></head><body>{body}"
            + (f"<script>{script}</script>" if script else "")
            + "</body></html>")


def info_panel(owner: str, intro: str, length: int, zone: str, extra: str = "", lengths_html: str = "") -> str:
    initial = esc((owner or "?")[:1].upper())
    return (f"<aside class=info><div class=avatar>{initial}</div>"
            f"<div class=owner>{esc(owner)}{(' · ' + esc(intro)) if intro else ''}</div>"
            f"<h1>{length} minute meeting</h1>"
            "<ul class=meta>"
            f"<li>{ICON['clock']}{length} min</li>"
            f"<li>{ICON['video']}Video call, or a place you choose</li>"
            f"{extra}"
            f"<li>{ICON['globe']}{esc(zone)}</li>"
            "</ul>" + lengths_html + "</aside>")


def pick_page(*, slug: str, owner: str, intro: str, zone: str, lengths: list, length: int,
              slots_by_day: dict) -> str:
    lens = ""
    if len(lengths) > 1:
        lens = "<div class=lens>" + "".join(
            f"<a class='pill{' on' if L == length else ''}' href='/book/{esc(slug)}?len={L}'>{L} min</a>"
            for L in lengths) + "</div>"
    data = json.dumps(slots_by_day).replace("</", "<\\/")
    body = (
        "<div class=shell><div class=card>"
        + info_panel(owner, intro, length, zone, lengths_html=lens)
        + "<section class=main><h2>Select a date &amp; time</h2><div class=pickwrap>"
        "<div class=cal><div class=calhead>"
        f"<button class=nav id=prev aria-label='Previous month'>{ICON['left']}</button>"
        "<span id=month></span>"
        f"<button class=nav id=next aria-label='Next month'>{ICON['right']}</button></div>"
        "<div class=grid id=grid></div>"
        f"<div class=tz>{ICON['globe']}Times are in {esc(zone)}</div></div>"
        "<div class=times id=times></div></div></section></div></div>"
        f"<script type=application/json id=slots>{data}</script>")
    return page(f"Book {owner}", body, script=PICK_JS)


def form_page(*, slug: str, owner: str, intro: str, zone: str, length: int, start: str, when: str) -> str:
    extra = f"<li>{ICON['cal']}<b>{esc(when)}</b></li>"
    body = (
        "<div class=shell><div class=card>"
        + info_panel(owner, intro, length, zone, extra=extra)
        + f"<section class=main><a class=back href='/book/{esc(slug)}?len={length}' aria-label=Back>{ICON['back']}</a>"
        "<h2>Enter details</h2>"
        f"<form method=post action='/book/{esc(slug)}'>"
        f"<input type=hidden name=start value='{esc(start)}'><input type=hidden name=length value='{length}'>"
        "<label for=n>Name</label><input id=n name=name autocomplete=name required>"
        "<label for=e>Email</label><input id=e name=email type=email autocomplete=email required>"
        "<label for=t>What's it about?</label><input id=t name=title placeholder='Intro call' required>"
        "<label>Where</label><div class=seg>"
        "<label><input type=radio name=where_type value=video checked>Video call</label>"
        "<label><input type=radio name=where_type value=place>In person</label>"
        "<label><input type=radio name=where_type value=freetext>Phone / other</label></div>"
        "<div id=wherebox style='display:none'><label id=wherelabel for=w>Where should we meet?</label>"
        "<input id=w name=where_text></div>"
        "<button class=btn type=submit>Schedule meeting</button>"
        "<p class=note>It's booked straight away. You'll both get a calendar invite.</p>"
        "</form></section></div></div>")
    return page("Enter details", body, script=WHERE_JS)


def message_page(title: str, heading: str, text: str, *, ok: bool = False, summary: str = "",
                 link: str = "", link_text: str = "") -> str:
    mark = f"<div class=okmark>{ICON['check']}</div>" if ok else ""
    btn = f"<a class=btn href='{esc(link)}'>{esc(link_text)}</a>" if link else ""
    body = (f"<div class=shell><div class='card narrow'>{mark}<h1>{html.escape(heading, quote=False)}</h1>"
            f"<p style='color:var(--muted);margin:0'>{text}</p>{summary}{btn}</div></div>")
    return page(title, body)


def done_summary(*, title: str, owner: str, when: str, zone: str, where: str) -> str:
    return ("<div class=summary><ul class=meta>"
            f"<li>{ICON['cal']}<span><b>{esc(title)}</b> with {esc(owner)}</span></li>"
            f"<li>{ICON['clock']}{esc(when)}</li>"
            f"<li>{ICON['video']}{esc(where)}</li>"
            f"<li>{ICON['globe']}{esc(zone)}</li></ul></div>")


def agenda_page(*, days: int, legend: list, status_html: str, groups: list, links: list) -> str:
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
              + "".join(f"<div><a href='/book/{esc(s)}'>/book/{esc(s)}</a> "
                        f"<span style='color:var(--muted);font-size:14px'>invites go to {esc(e)}</span></div>"
                        for s, e in links) + "</div>")
    body = ("<div class=shell><div class=agenda><div class=card>"
            f"<h1>All my calendars</h1><div class=legend><span>Next {days} days</span>{leg}</div>"
            f"{status_html}" + ("".join(rows) or "<p class=empty>Nothing booked.</p>") + lk
            + "</div></div></div>")
    return page("All my calendars", body)
