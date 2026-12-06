"""Email sending behind a tiny interface so the backend is swappable.

  - DevConsoleSender: prints to stdout and captures to OUTBOX (default; no creds).
  - GmailSmtpSender:   real sending via Gmail SMTP + an app password.

To move to Resend / Brevo / SES later, write one more subclass with the same
.send() signature and switch which one app.py instantiates.
"""
import smtplib
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

OUTBOX: list[dict] = []  # dev-mode capture, handy for tests / inspection


class EmailSender:
    def send(self, to: str, subject: str, body_text: str,
             body_html: str | None = None,
             ics: str | None = None, ics_method: str | None = None,
             reply_to: str | None = None) -> None:
        raise NotImplementedError


class DevConsoleSender(EmailSender):
    def send(self, to, subject, body_text, body_html=None, ics=None, ics_method=None, reply_to=None):
        OUTBOX.append({
            "to": to, "subject": subject, "body": body_text, "html": body_html,
            "ics_method": ics_method, "has_ics": bool(ics), "reply_to": reply_to,
        })
        print("=" * 64)
        print(f"TO: {to}")
        print(f"SUBJECT: {subject}")
        print()
        print(body_text)
        if ics:
            print(f"\n[invite.ics attached - METHOD:{ics_method}]")
        print("=" * 64)


class GmailSmtpSender(EmailSender):
    """Send through Gmail. Use an App Password (Google Account > Security >
    App passwords), not your normal password."""

    def __init__(self, user: str, app_password: str, from_addr: str | None = None):
        # Google displays app passwords grouped as "xxxx xxxx xxxx xxxx"; SMTP
        # login rejects them unless the spaces are removed. Strip all whitespace
        # so a copy-paste with spaces still works.
        self.user = user.strip()
        self.app_password = "".join(app_password.split())
        # Authenticate as `user`, but send "from" this address. Gmail permits
        # sending as an alias of the authenticated account (e.g. a "scheduling@"
        # alias of the real mailbox) without extra setup.
        self.from_addr = (from_addr or user).strip()

    def send(self, to, subject, body_text, body_html=None, ics=None, ics_method=None, reply_to=None):
        msg = MIMEMultipart("mixed")
        msg["From"] = self.from_addr
        msg["To"] = to
        msg["Subject"] = subject
        if reply_to:
            msg["Reply-To"] = reply_to

        alt = MIMEMultipart("alternative")
        alt.attach(MIMEText(body_text, "plain", "utf-8"))
        if body_html:
            alt.attach(MIMEText(body_html, "html", "utf-8"))
        if ics:
            cal = MIMEText(ics, "calendar", "utf-8")
            cal.set_param("method", ics_method or "REQUEST")
            alt.attach(cal)
        msg.attach(alt)

        if ics:
            part = MIMEBase("application", "ics")
            part.set_payload(ics.encode("utf-8"))
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", 'attachment; filename="invite.ics"')
            msg.attach(part)

        with smtplib.SMTP("smtp.gmail.com", 587) as s:
            s.starttls()
            s.login(self.user, self.app_password)
            s.sendmail(self.from_addr, [to], msg.as_string())
