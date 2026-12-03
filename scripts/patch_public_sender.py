"""One-off patch for the Replit copy of app.py + reminders.py.

Meetings that involve one of Romil's own addresses keep sending from
scheduling@mvrxlabs.com. Everyone else's meetings send from
hi@schrodingersmeeting.com, through a second Gmail account (Alex), once these
Secrets exist: PUBLIC_GMAIL_USER, PUBLIC_GMAIL_APP_PASSWORD (optional
PUBLIC_FROM, OWNER_EMAILS). Until then everything keeps using the old sender.

Run from the app folder:  python scripts/patch_public_sender.py
"""
import pathlib
import sys

ROUTER = '''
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
SENDER = _RoutingSender(SENDER, _public_sender)
'''


def patch_app(p):
    s = p.read_text()
    if "_RoutingSender" in s:
        print("app.py already patched")
        return
    anchor = "    SENDER = DevConsoleSender()\n"
    assert s.count(anchor) == 1, "SENDER anchor"
    s = s.replace(anchor, anchor + ROUTER, 1)

    a, b = s.index("def send_invites(mid):"), s.index("# ---------- reminders")
    seg = s[a:b]
    for fn in ("def send_invites(mid):\n    m = store.get_meeting(mid)\n",
               "def send_cancel(mid):\n    m = store.get_meeting(mid)\n"):
        assert seg.count(fn) == 1, fn
        seg = seg.replace(fn, fn + "    snd, org = SENDER.for_meeting(m), SENDER.organizer_for(m)\n")
    assert seg.count("organizer_email=ORGANIZER_EMAIL") == 2, "organizer"
    assert seg.count("SENDER.send(") == 2, "send calls"
    seg = seg.replace("organizer_email=ORGANIZER_EMAIL", "organizer_email=org")
    seg = seg.replace("SENDER.send(", "snd.send(")
    s = s[:a] + seg + s[b:]
    p.write_text(s)
    print("app.py patched")


def patch_reminders(p):
    s = p.read_text()
    if "for_meeting" in s:
        print("reminders.py already patched")
        return
    loop = '        for p in store.get_participants(m["id"]):\n'
    assert s.count(loop) == 1, "reminder loop"
    s = s.replace(loop, '        snd = sender.for_meeting(m) if hasattr(sender, "for_meeting") else sender\n' + loop)
    assert s.count("sender.send(p[") == 1, "reminder send"
    s = s.replace("sender.send(p[", "snd.send(p[")
    p.write_text(s)
    print("reminders.py patched")


if __name__ == "__main__":
    root = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    patch_app(root / "app.py")
    patch_reminders(root / "reminders.py")
