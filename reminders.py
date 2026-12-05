"""Reminder sweep. Run this every few minutes (cron -> POST /tasks/reminders).

Nudges only people who haven't voted, at the 24h and 2h marks. Silence still
counts as yes, so these are pure nudges, not deadlines.
"""
import html as html_mod
from datetime import datetime, timedelta

import design
import store


def _vote_buttons(base):
    return [("Yes", f"{base}?choice=yes", "primary"), ("Don\u2019t mind", f"{base}?choice=dont_mind", "ghost"),
            ("No", f"{base}?choice=no", "ghost")]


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
                    body_html = design.email_html(
                        heading="Still keen? It\u2019s tomorrow",
                        intro="We haven&rsquo;t heard from you yet. Your answer stays private.",
                        details=(title, [when]), buttons=_vote_buttons(base),
                        note="No reply counts as yes. If either of you says no, it quietly cancels for both.")
                else:  # 2h
                    subject = f"{title} \u2014 in 2 hours"
                    body_text = (
                        f"{title} \u2014 today at {time_only}\n\n"
                        f"Last chance to weigh in. Your answer stays private.\n"
                        f"  Yes         {base}?choice=yes\n"
                        f"  Don\u2019t mind  {base}?choice=dont_mind\n"
                        f"  No          {base}?choice=no\n"
                    )
                    body_html = design.email_html(
                        heading="Last chance to weigh in",
                        intro="It starts in 2 hours. Your answer stays private.",
                        details=(title, [f"Today, {time_only}"]), buttons=_vote_buttons(base),
                        note="No reply counts as yes.")

                snd.send(p["email"], subject, body_text, body_html=body_html)
                sent += 1
    return sent
