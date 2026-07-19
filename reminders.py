"""Reminder sweep. Run this every few minutes (cron -> POST /tasks/reminders).

Nudges only people who haven't voted, at the 24h and 2h marks. Silence still
counts as yes, so these are pure nudges, not deadlines.
"""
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
        when = start.strftime("%a %d %b, %H:%M")
        for p in store.get_participants(m["id"]):
            if p["vote"] is None:  # only nudge those who haven't answered
                base = f"{base_url}/v/{p['token']}"
                body = (f"{m['title']} — {when}\n\nStill up for it?\n"
                        f"  Yes {base}?choice=yes\n  Don't mind {base}?choice=dont_mind\n"
                        f"  No {base}?choice=no\n")
                sender.send(p["email"], f"Reminder: {m['title']}", body)
                sent += 1
        store.mark_reminded(m["id"], which)
    return sent
