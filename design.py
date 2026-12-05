"""Shared look for every page and email (from the Paper designs, Dec 2026).

Pages: `brand()` (the black "S" tile + name), `DS_CSS` (tokens, cards, buttons,
fields, vote buttons, top bar) and `simple_page()` for single-card pages
(vote, cancelled, expired, 404 ...).

Emails: `email_html()` builds a table-based email that matches the designs:
wordmark, white card, a details box, one or three buttons, small print, footer.
"""
import html

INK, MUTED, LINE, FIELD, BG = "#111111", "#6B6B66", "#E5E5E1", "#DADAD5", "#F6F6F4"
ACCENT, ACCENT_SOFT = "#0F7B5F", "#EEF5F1"
FONT = "Inter,ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif"

LOCK = ("<svg viewBox='0 0 24 24' aria-hidden='true'><rect x='5' y='11' width='14' height='10' rx='2'/>"
        "<path d='M8 11V7a4 4 0 0 1 8 0v4'/></svg>")
CHECK = "<svg viewBox='0 0 24 24' aria-hidden='true'><path d='m5 12 5 5 9-10'/></svg>"


def esc(s) -> str:
    return html.escape(str(s or ""))


def brand(href="/", small=False) -> str:
    cls = "brand sm" if small else "brand"
    tag = f"a class='{cls}' href='{href}'" if href else f"div class='{cls}'"
    end = "a" if href else "div"
    return f"<{tag}><span class=logo>S</span><span>Schr&ouml;dinger&rsquo;s Meeting</span></{end}>"


DS_CSS = """
:root{--ink:#111111;--muted:#6B6B66;--line:#E5E5E1;--field:#DADAD5;--bg:#F6F6F4;--soft:#F1F1EE;
--accent:#0F7B5F;--accent-hover:#0A5C47;--accent-soft:#EEF5F1;--accent-ink:#0A5C47;
--shadow:0 1px 2px rgba(17,17,17,.04),0 16px 40px rgba(17,17,17,.06)}
.brand{display:inline-flex;align-items:center;gap:12px;font-weight:600;font-size:16px;letter-spacing:-.02em;color:var(--ink);text-decoration:none}
.brand .logo{width:32px;height:32px;border-radius:9px;background:var(--ink);color:#fff;display:grid;place-items:center;font-size:16px;letter-spacing:0}
.brand.sm .logo{width:28px;height:28px;border-radius:8px;font-size:14px}
.ds-center{min-height:100vh;display:flex;flex-direction:column;align-items:center;gap:32px;padding:88px 16px 64px;box-sizing:border-box}
.ds-card{background:#fff;border:1px solid var(--line);border-radius:20px;box-shadow:var(--shadow);padding:40px;width:100%;max-width:480px;box-sizing:border-box}
.ds-card.wide{max-width:560px}
.ds-card.mid{text-align:center}
.ds-card h1{font-size:30px;line-height:1.2;letter-spacing:-.03em;font-weight:600;margin:0 0 8px}
.ds-card .lede{color:var(--muted);font-size:16px;line-height:1.5;margin:0}
.ds-eyebrow{color:var(--accent);font-size:14px;font-weight:500;margin:0 0 8px}
.ds-small{color:var(--muted);font-size:13px;line-height:1.5;text-align:center;max-width:480px;margin:0}
.ds-small a{color:inherit}
.ds-btn{display:flex;align-items:center;justify-content:center;gap:10px;width:100%;height:52px;border-radius:14px;border:0;background:var(--accent);color:#fff;font:inherit;font-size:16px;font-weight:600;text-decoration:none;cursor:pointer;box-sizing:border-box}
.ds-btn:hover{background:var(--accent-hover)}
.ds-btn.ghost{background:#fff;color:var(--ink);border:1px solid var(--field)}
.ds-btn.ghost:hover{border-color:var(--ink);background:#fff}
.ds-btn.dark{background:var(--ink)}
.ds-vote{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:28px 0 0}
.ds-vote form{margin:0}
.ds-vote button{width:100%;height:68px;border-radius:14px;border:1px solid var(--field);background:#fff;color:var(--ink);font:inherit;font-size:17px;font-weight:600;cursor:pointer}
.ds-vote button:hover{border-color:var(--ink)}
.ds-vote button.sel{background:var(--accent);border-color:var(--accent);color:#fff}
.ds-vote button.sel.no{background:var(--ink);border-color:var(--ink)}
.ds-private{display:inline-flex;align-items:center;gap:10px;background:var(--bg);border-radius:12px;padding:10px 16px;color:var(--muted);font-size:14px;margin-top:24px;text-align:left}
.ds-private svg,.ds-banner svg,.ds-mark svg{width:16px;height:16px;flex:0 0 16px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
.ds-banner{display:flex;align-items:center;gap:12px;background:var(--ink);color:#fff;border-radius:14px;padding:14px 18px;font-size:15px;margin:0 0 20px;text-align:left}
.ds-banner .tick{width:24px;height:24px;border-radius:50%;background:var(--accent);display:grid;place-items:center;flex:0 0 24px}
.ds-banner .tick svg{stroke-width:3;width:13px;height:13px;flex-basis:13px}
.ds-hint{background:#F6F1E6;color:#7A5A12;border-radius:12px;padding:12px 16px;margin:0 0 16px;font-size:14px}
.ds-mark{width:56px;height:56px;border-radius:50%;background:var(--accent-soft);color:var(--accent);display:grid;place-items:center;margin:0 auto 20px}
.ds-mark svg{width:26px;height:26px;flex-basis:26px;stroke-width:2.4}
.ds-mark.grey{background:var(--soft);color:var(--muted)}
.ds-details{background:var(--bg);border-radius:14px;padding:18px 20px;margin:24px 0 0;text-align:left}
.ds-details b{display:block;font-size:16px;margin-bottom:4px}
.ds-details div{color:var(--muted);font-size:15px;line-height:1.6}
.ds-more{margin-top:24px;text-align:left}
.ds-more summary{cursor:pointer;color:var(--muted);font-size:14px}
.ds-more div{font-size:14px;line-height:1.7;color:#3D3D3A}
@media (max-width:560px){.ds-center{padding:48px 16px 40px;gap:24px}.ds-card{padding:28px 22px}.ds-card h1{font-size:26px}
 .ds-vote{grid-template-columns:1fr}.ds-vote button{height:56px}}
"""


def page_html(title: str, body: str, *, css: str = "", script: str = "") -> str:
    return ("<!doctype html><html lang=en><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title>"
            "<link rel=preconnect href=https://fonts.googleapis.com>"
            "<link href='https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap' rel=stylesheet>"
            "<style>*{box-sizing:border-box}html,body{margin:0;background:#F6F6F4;color:#111111;"
            f"font:15px/1.5 {FONT};-webkit-font-smoothing:antialiased}}a{{color:#0F7B5F}}"
            f"{DS_CSS}{css}</style></head><body>{body}"
            + (f"<script>{script}</script>" if script else "") + "</body></html>")


def simple_page(title: str, card_inner: str, *, under: str = "", centered=True, wide=False, script="") -> str:
    """Logo on top, one white card, a line of small print under it."""
    cls = "ds-card" + (" mid" if centered else "") + (" wide" if wide else "")
    body = (f"<main class=ds-center>{brand()}<div class='{cls}'>{card_inner}</div>"
            + (f"<p class=ds-small>{under}</p>" if under else "") + "</main>")
    return page_html(title, body, script=script)


# ---------------------------------------------------------------- emails
def _btn(label, href, kind="primary"):
    styles = {
        "primary": f"background:{ACCENT};color:#ffffff;border:1px solid {ACCENT}",
        "ghost": f"background:#ffffff;color:{INK};border:1px solid {FIELD}",
        "dark": f"background:{INK};color:#ffffff;border:1px solid {INK}",
    }[kind]
    return (f"<a href='{esc(href)}' style='display:block;{styles};border-radius:12px;padding:14px 10px;"
            f"text-align:center;font-weight:600;font-size:16px;text-decoration:none;font-family:{FONT}'>{esc(label)}</a>")


def email_html(*, heading: str, details=None, intro: str = "", buttons=None, note: str = "",
               after: str = "", preheader: str = "") -> str:
    """details: (title, [lines]) shown in a grey box. buttons: [(label, href, kind)].
    One button spans the width; three sit side by side (the Yes / Don't mind / No row).
    intro, note and after are trusted HTML (callers escape their own values)."""
    det = ""
    if details:
        t, lines = details
        det = (f"<tr><td style='padding:24px 0 0'><table role=presentation width='100%' cellpadding=0 cellspacing=0 "
               f"style='background:{BG};border-radius:14px'><tr><td style='padding:18px 20px;font-family:{FONT}'>"
               f"<div style='font-size:17px;font-weight:600;color:{INK};margin:0 0 4px'>{esc(t)}</div>"
               + "".join(f"<div style='font-size:15px;line-height:1.6;color:{MUTED}'>{esc(x)}</div>" for x in lines if x)
               + "</td></tr></table></td></tr>")
    btn = ""
    if buttons:
        if len(buttons) == 1:
            btn = f"<tr><td style='padding:24px 0 0'>{_btn(*buttons[0])}</td></tr>"
        else:
            cells = "".join(
                f"<td width='{100 // len(buttons)}%' style='padding:0 {4 if i < len(buttons) - 1 else 0}px 0 {4 if i else 0}px'>{_btn(*b)}</td>"
                for i, b in enumerate(buttons))
            btn = (f"<tr><td style='padding:24px 0 0'><table role=presentation width='100%' cellpadding=0 cellspacing=0>"
                   f"<tr>{cells}</tr></table></td></tr>")
    intro_row = (f"<tr><td style='padding:12px 0 0;font-family:{FONT};font-size:16px;line-height:1.6;color:{MUTED}'>{intro}</td></tr>"
                 if intro else "")
    note_row = (f"<tr><td style='padding:20px 0 0;font-family:{FONT};font-size:14px;line-height:1.6;color:{MUTED}'>{note}</td></tr>"
                if note else "")
    after_row = (f"<tr><td style='padding:16px 4px 0;font-family:{FONT};font-size:14px;color:{MUTED}'>{after}</td></tr>"
                 if after else "")
    pre = (f"<div style='display:none;max-height:0;overflow:hidden;opacity:0'>{esc(preheader)}</div>" if preheader else "")
    return (
        f"<div style='margin:0;padding:0;background:{BG}'>{pre}"
        f"<table role=presentation width='100%' cellpadding=0 cellspacing=0 style='background:{BG}'><tr><td align=center style='padding:28px 12px'>"
        f"<table role=presentation width='100%' cellpadding=0 cellspacing=0 style='max-width:560px'>"
        # wordmark
        f"<tr><td style='padding:0 4px 18px'><table role=presentation cellpadding=0 cellspacing=0><tr>"
        f"<td style='width:28px;height:28px;background:{INK};border-radius:8px;color:#ffffff;font-family:{FONT};"
        f"font-weight:600;font-size:14px;text-align:center;vertical-align:middle'>S</td>"
        f"<td style='padding-left:10px;font-family:{FONT};font-weight:600;font-size:16px;color:{INK}'>Schr&ouml;dinger&rsquo;s Meeting</td>"
        f"</tr></table></td></tr>"
        # card
        f"<tr><td style='background:#ffffff;border:1px solid {LINE};border-radius:20px;padding:32px 28px'>"
        f"<table role=presentation width='100%' cellpadding=0 cellspacing=0>"
        f"<tr><td style='font-family:{FONT};font-size:26px;line-height:1.2;font-weight:600;letter-spacing:-0.02em;color:{INK}'>{esc(heading)}</td></tr>"
        f"{intro_row}{det}{btn}{note_row}</table></td></tr>"
        f"{after_row}"
        f"<tr><td style='padding:18px 4px 0;font-family:{FONT};font-size:13px;color:{MUTED}'>"
        f"Schr&ouml;dinger&rsquo;s Meeting &middot; a meeting that only happens if you both want it</td></tr>"
        f"</table></td></tr></table></div>")
