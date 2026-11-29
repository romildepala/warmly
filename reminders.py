"""Reminder sweep. Run this every few minutes (cron -> POST /tasks/reminders).

Nudges only people who haven't voted, at the 24h and 2h marks. Silence still
counts as yes, so these are pure nudges, not deadlines.
"""
import html as html_mod
from datetime import datetime, timedelta

import store


def sweep(sender, base_url, now=None) -> int:
    now = now or datetime.utcnow()
    sent = 0
    for m in store.held_meetings():
        start = datetime.fromisoformat(m["start_at"])
        hrs = (start - now).total_seconds() / 3600
        which = None
        if 0 < hrs <= 2 and not m["reminded_2h"]:
            which = "2h"
        elif 2 < hrs <= 24 and not m["reminded_24h"]:
            which = "24h"
        if not which:
            continue
        # Claim before sending so overlapping sweeps / a restart mid-sweep
        # can't fire the same nudge twice (at-most-once).
        if not store.claim_reminder(m["id"], which):
            continue
        when = start.strftime("%a %d %b, %H:%M")
        time_only = start.strftime("%H:%M")
        title = m["title"]
        lnk = "color:#1D9E75;font-weight:600;text-decoration:none"

        snd = sender.for_meeting(m) if hasattr(sender, "for_meeting") else sender
        for p in store.get_participants(m["id"]):
            if p["vote"] is None:  # only nudge those who haven't answered
                base = f"{base_url}/v/{p['token']}"
                yes = html_mod.escape(f"{base}?choice=yes")
                dm  = html_mod.escape(f"{base}?choice=dont_mind")
                no  = html_mod.escape(f"{base}?choice=no")
                esc_title = html_mod.escape(title)

                if which == "24h":
                    subject = f"{title} \u2014 tomorrow"
                    body_text = (
                        f"{title} \u2014 {when}\n\n"
                        f"A Schr\u00f6dinger\u2019s Meeting: it only happens if you\u2019re both up for it, and\n"
                        f"we haven\u2019t heard from you yet. Your answer stays private.\n"
                        f"  Yes         {base}?choice=yes\n"
                        f"  Don\u2019t mind  {base}?choice=dont_mind\n"
                        f"  No          {base}?choice=no\n\n"
                        f"No reply counts as Yes.\n"
                    )
                    body_html = (
                        f'<div style="font-family:system-ui,-apple-system,sans-serif;max-width:480px;color:#1d1d1b;font-size:15px;line-height:1.6">'
                        f'<p style="margin:0 0 4px"><strong>{esc_title}</strong> &mdash; {html_mod.escape(when)}</p>'
                        f'<p style="margin:0 0 20px;color:#555;font-size:14px">A Schr&ouml;dinger&rsquo;s Meeting: it only happens if you&rsquo;re both up for it, and we haven&rsquo;t heard from you yet. Your answer stays private.</p>'
                        f'<table cellpadding="0" cellspacing="0" border="0" style="margin:0 0 20px">'
                        f'<tr><td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{yes}" style="{lnk}">Yes</a></td>'
                        f'<td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap">keen</td>'
                        f'<td style="color:#aaa;font-size:13px">{yes}</td></tr>'
                        f'<tr><td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{dm}" style="{lnk}">Don&rsquo;t mind</a></td>'
                        f'<td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap">fine either way</td>'
                        f'<td style="color:#aaa;font-size:13px">{dm}</td></tr>'
                        f'<tr><td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{no}" style="{lnk}">No</a></td>'
                        f'<td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap">cancel it</td>'
                        f'<td style="color:#aaa;font-size:13px">{no}</td></tr>'
                        f'</table>'
                        f'<p style="color:#777;font-size:13px">No reply counts as Yes.</p>'
                        f'</div>'
                    )
                else:  # 2h
                    subject = f"{title} \u2014 in 2 hours"
                    body_text = (
                        f"{title} \u2014 today at {time_only}\n\n"
                        f"Last chance to weigh in. Your answer stays private.\n"
                        f"  Yes         {base}?choice=yes\n"
                        f"  Don\u2019t mind  {base}?choice=dont_mind\n"
                        f"  No          {base}?choice=no\n"
                    )
                    body_html = (
                        f'<div style="font-family:system-ui,-apple-system,sans-serif;max-width:480px;color:#1d1d1b;font-size:15px;line-height:1.6">'
                        f'<p style="margin:0 0 4px"><strong>{esc_title}</strong> &mdash; today at {html_mod.escape(time_only)}</p>'
                        f'<p style="margin:0 0 20px;color:#555;font-size:14px">Last chance to weigh in. Your answer stays private.</p>'
                        f'<table cellpadding="0" cellspacing="0" border="0" style="margin:0 0 20px">'
                        f'<tr><td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{yes}" style="{lnk}">Yes</a></td>'
                        f'<td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap">keen</td>'
                        f'<td style="color:#aaa;font-size:13px">{yes}</td></tr>'
                        f'<tr><td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{dm}" style="{lnk}">Don&rsquo;t mind</a></td>'
                        f'<td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap">fine either way</td>'
                        f'<td style="color:#aaa;font-size:13px">{dm}</td></tr>'
                        f'<tr><td style="padding:4px 16px 4px 0;white-space:nowrap;vertical-align:top"><a href="{no}" style="{lnk}">No</a></td>'
                        f'<td style="padding:4px 16px 4px 0;color:#555;white-space:nowrap">cancel it</td>'
                        f'<td style="color:#aaa;font-size:13px">{no}</td></tr>'
                        f'</table>'
                        f'</div>'
                    )

                snd.send(p["email"], subject, body_text, body_html=body_html)
                sent += 1
    return sent
