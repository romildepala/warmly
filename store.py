"""Storage. Two tables, isolated here so the backend is a contained change.

- If DATABASE_URL is set (e.g. Replit's built-in PostgreSQL), data lives in
  Postgres and survives restarts and republishing.
- Otherwise it uses a local SQLite file (warmly.db), handy for tests and
  running on a laptop.
"""
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime

DB_PATH = "warmly.db"


def _pg_url():
    return os.getenv("DATABASE_URL", "").strip()


def _is_pg():
    return bool(_pg_url())


class _Conn:
    """Tiny wrapper so the SQL below works on both SQLite and Postgres.
    Queries are written with '?' placeholders; rows come back as dicts."""

    def __init__(self):
        self.pg = _is_pg()
        if self.pg:
            import psycopg2
            import psycopg2.extras
            self.raw = psycopg2.connect(_pg_url())
            self._cursor = lambda: self.raw.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        else:
            self.raw = sqlite3.connect(DB_PATH)
            self.raw.row_factory = sqlite3.Row
            self.raw.execute("PRAGMA foreign_keys = ON")
            self._cursor = self.raw.cursor

    def execute(self, sql, params=()):
        if self.pg:
            sql = sql.replace("?", "%s")
        cur = self._cursor()
        cur.execute(sql, params)
        return cur

    def one(self, sql, params=()):
        row = self.execute(sql, params).fetchone()
        return dict(row) if row else None

    def all(self, sql, params=()):
        return [dict(r) for r in self.execute(sql, params).fetchall()]


@contextmanager
def _conn():
    c = _Conn()
    try:
        yield c
        c.raw.commit()
    except Exception:
        c.raw.rollback()
        raise
    finally:
        c.raw.close()


SCHEMA = [
    """CREATE TABLE IF NOT EXISTS meetings (
        id            TEXT PRIMARY KEY,
        ics_uid       TEXT NOT NULL,
        sequence      INTEGER NOT NULL DEFAULT 0,
        title         TEXT NOT NULL,
        start_at      TEXT NOT NULL,
        end_at        TEXT NOT NULL,
        where_type    TEXT NOT NULL,
        location      TEXT,
        meet_url      TEXT,
        maps_link     TEXT,
        status        TEXT NOT NULL DEFAULT 'held',
        cancel_sent_at TEXT,
        reminded_24h  INTEGER NOT NULL DEFAULT 0,
        reminded_2h   INTEGER NOT NULL DEFAULT 0,
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS participants (
        id            TEXT PRIMARY KEY,
        meeting_id    TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
        email         TEXT NOT NULL,
        role          TEXT NOT NULL,
        vote          TEXT,
        token         TEXT NOT NULL UNIQUE,
        last_voted_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS booking_links (
        code          TEXT PRIMARY KEY,
        slug          TEXT NOT NULL,
        minutes       INTEGER NOT NULL,
        title         TEXT NOT NULL,
        mode          TEXT NOT NULL DEFAULT 'always',
        expires_at    TEXT,
        used_at       TEXT,
        note          TEXT NOT NULL DEFAULT '',
        active        INTEGER NOT NULL DEFAULT 1,
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS users (
        id            TEXT PRIMARY KEY,
        email         TEXT NOT NULL UNIQUE,
        name          TEXT NOT NULL DEFAULT '',
        handle        TEXT UNIQUE,
        timezone      TEXT NOT NULL DEFAULT 'Europe/London',
        hours         TEXT NOT NULL DEFAULT '09:00-17:00',
        workdays      TEXT NOT NULL DEFAULT '1,2,3,4,5',
        min_notice_hours INTEGER NOT NULL DEFAULT 12,
        buffer_min    INTEGER NOT NULL DEFAULT 15,
        days_ahead    INTEGER NOT NULL DEFAULT 21,
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS login_codes (
        token         TEXT PRIMARY KEY,
        email         TEXT NOT NULL,
        expires_at    TEXT NOT NULL,
        used_at       TEXT,
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token         TEXT PRIMARY KEY,
        user_id       TEXT NOT NULL,
        expires_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS user_calendars (
        id            TEXT PRIMARY KEY,
        user_id       TEXT NOT NULL,
        kind          TEXT NOT NULL,
        label         TEXT NOT NULL DEFAULT '',
        url           TEXT NOT NULL DEFAULT '',
        refresh_token TEXT NOT NULL DEFAULT '',
        last_error    TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS user_pages (
        id            TEXT PRIMARY KEY,
        user_id       TEXT NOT NULL,
        slug          TEXT NOT NULL,
        title         TEXT NOT NULL,
        minutes       INTEGER NOT NULL,
        active        INTEGER NOT NULL DEFAULT 1,
        created_at    TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS profiles (
        id                 TEXT PRIMARY KEY,
        user_id            TEXT NOT NULL,
        handle             TEXT NOT NULL UNIQUE,
        name               TEXT NOT NULL DEFAULT '',
        email              TEXT NOT NULL,
        email_confirmed_at TEXT,
        active             INTEGER NOT NULL DEFAULT 1,
        created_at         TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS profile_confirm_codes (
        token       TEXT PRIMARY KEY,
        profile_id  TEXT NOT NULL,
        email       TEXT NOT NULL,
        expires_at  TEXT NOT NULL,
        used_at     TEXT,
        created_at  TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS portal_settings (
        key           TEXT PRIMARY KEY,
        value         TEXT NOT NULL
    )""",
]
# columns added after the first version
MIGRATIONS = [
    ("meetings", "initiator_name", "TEXT NOT NULL DEFAULT ''"),
    ("meetings", "notes", "TEXT NOT NULL DEFAULT ''"),
    ("booking_links", "user_id", "TEXT"),
    # host time zone for booked meetings (start_at is stored as UTC); blank = show as stored
    ("meetings", "tz", "TEXT NOT NULL DEFAULT ''"),
    # cancellation emails: 1 = send the "This one's off" email, 0 = only quietly take it out of calendars
    ("users", "cancel_emails", "INTEGER NOT NULL DEFAULT 1"),
    ("user_pages", "cancel_emails", "INTEGER NOT NULL DEFAULT -1"),  # -1 = use the host's default
    ("meetings", "cancel_emails", "INTEGER NOT NULL DEFAULT 1"),
    # keen_check 0 = normal booking (no "still keen?" step); quorum 0 = everyone must be in,
    # N = goes ahead while at least N people are in (a No just drops that person)
    ("user_pages", "keen_check", "INTEGER NOT NULL DEFAULT 1"),
    ("user_pages", "max_guests", "INTEGER NOT NULL DEFAULT 5"),
    ("user_pages", "quorum", "INTEGER NOT NULL DEFAULT 0"),
    ("meetings", "keen_check", "INTEGER NOT NULL DEFAULT 1"),
    ("meetings", "quorum", "INTEGER NOT NULL DEFAULT 0"),
    ("meetings", "book_path", "TEXT NOT NULL DEFAULT ''"),
    ("meetings", "nudges", "TEXT NOT NULL DEFAULT '24,2'"),
    ("participants", "dropped", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "nudges", "TEXT NOT NULL DEFAULT '24,2'"),
    ("users", "daily_max", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "holidays", "TEXT NOT NULL DEFAULT 'auto'"),
    ("user_pages", "profile_id", "TEXT NOT NULL DEFAULT ''"),
    ("meetings", "profile_id", "TEXT NOT NULL DEFAULT ''"),
    ("booking_links", "profile_id", "TEXT NOT NULL DEFAULT ''"),
]


def init_db():
    with _conn() as c:
        for stmt in SCHEMA:
            c.execute(stmt)
        for table, col, decl in MIGRATIONS:
            if c.pg:
                c.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {decl}")
            else:
                cols = [r["name"] for r in c.all(f"PRAGMA table_info({table})")]
                if col not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")


def reset_db():
    """Purge all meetings and participants, invalidating every voting link."""
    with _conn() as c:
        c.execute("DELETE FROM participants")
        c.execute("DELETE FROM meetings")
    import sys
    print("[security] reset_db: all meetings and participant tokens purged.", file=sys.stderr)
    init_db()


def create_meeting(*, title, start_at, end_at, where_type, location, meet_url,
                   maps_link, ics_uid, initiator_email, initiator_vote, invitee_email,
                   initiator_name="", notes="", tz="", cancel_emails=1, guests=(),
                   keen_check=1, quorum=0, book_path="", nudges="24,2", profile_id=""):
    mid = uuid.uuid4().hex
    now = datetime.utcnow().isoformat()
    with _conn() as c:
        c.execute(
            """INSERT INTO meetings (id, ics_uid, sequence, title, start_at, end_at,
               where_type, location, meet_url, maps_link, initiator_name, notes, tz, cancel_emails,
               keen_check, quorum, book_path, nudges, profile_id, status, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, 'held', ?)""",
            (mid, ics_uid, 0, title, start_at, end_at, where_type, location,
             meet_url, maps_link, initiator_name, notes, tz or "", 1 if cancel_emails else 0,
             1 if keen_check else 0, int(quorum or 0), book_path or "", nudges or "", profile_id or "", now),
        )
        for email, role, vote in (
            (initiator_email, "initiator", initiator_vote),
            (invitee_email, "invitee", None),
            *[(g, "guest", None) for g in guests],
        ):
            c.execute(
                """INSERT INTO participants (id, meeting_id, email, role, vote, token)
                   VALUES (?,?,?,?,?,?)""",
                (uuid.uuid4().hex, mid, email, role, vote, secrets.token_urlsafe(24)),
            )
    return mid


def get_meeting(mid):
    with _conn() as c:
        return c.one("SELECT * FROM meetings WHERE id=?", (mid,))


def get_participants(mid):
    with _conn() as c:
        return c.all("SELECT * FROM participants WHERE meeting_id=? ORDER BY role DESC", (mid,))


def get_by_token(token):
    with _conn() as c:
        p = c.one("SELECT * FROM participants WHERE token=?", (token,))
        if not p:
            return None, None
        m = c.one("SELECT * FROM meetings WHERE id=?", (p["meeting_id"],))
        return m, p


def set_vote(participant_id, vote):
    with _conn() as c:
        c.execute("UPDATE participants SET vote=?, last_voted_at=? WHERE id=?",
                  (vote, datetime.utcnow().isoformat(), participant_id))


def set_status(mid, status, *, bump_sequence=False, mark_cancel_sent=False):
    with _conn() as c:
        if bump_sequence:
            c.execute("UPDATE meetings SET sequence = sequence + 1 WHERE id=?", (mid,))
        c.execute("UPDATE meetings SET status=? WHERE id=?", (status, mid))
        if mark_cancel_sent:
            c.execute("UPDATE meetings SET cancel_sent_at=? WHERE id=?",
                      (datetime.utcnow().isoformat(), mid))


def claim_reminder(mid, which):
    """Atomically claim a reminder slot. Returns True only for the caller that
    flips the flag from 0->1, so overlapping sweeps can't double-send."""
    col = "reminded_24h" if which == "24h" else "reminded_2h"
    with _conn() as c:
        cur = c.execute(f"UPDATE meetings SET {col}=1 WHERE id=? AND {col}=0", (mid,))
        return cur.rowcount == 1


def held_meetings():
    with _conn() as c:
        return c.all("SELECT * FROM meetings WHERE status='held'")


def cancelled_meetings():
    with _conn() as c:
        return c.all("SELECT * FROM meetings WHERE status='cancelled'")


def mark_reminded(mid, which):
    """Older name used by the GitHub copy of reminders.py."""
    claim_reminder(mid, which)


def count_created_since(since_iso, email=None, role="initiator"):
    """How many meetings were created since `since_iso` (optionally only those
    where `email` is the participant with `role`). Used for flood limits."""
    with _conn() as c:
        if email:
            row = c.one("""SELECT COUNT(*) AS n FROM meetings m JOIN participants p
                           ON p.meeting_id = m.id AND p.role = ?
                           WHERE m.created_at >= ? AND LOWER(p.email) = ?""",
                        (role, since_iso, email.strip().lower()))
        else:
            row = c.one("SELECT COUNT(*) AS n FROM meetings WHERE created_at >= ?", (since_iso,))
        return int(row["n"]) if row else 0


# ---------- booking links made in the private portal ----------
LINK_NAME_RE = __import__("re").compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
RESERVED_NAMES = {"slot", "admin", "api", "book", "embed", "me", "new", "static"}


def clean_link_name(name):
    import re
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9-]+", "-", (name or "").strip().lower())).strip("-")


def link_name_problem(name):
    """'' if the name can be used for a new link, else a short reason."""
    if not LINK_NAME_RE.match(name or ""):
        return "Use 3 to 40 letters, numbers or dashes"
    if name in RESERVED_NAMES:
        return "That name is reserved"
    with _conn() as c:
        row = c.one("SELECT active FROM booking_links WHERE code=?", (name,))
    if row and row["active"]:
        return "Already taken"
    return ""


def create_link(*, slug, minutes, title, mode="always", days=7, note="", name="", user_id=None, profile_id=""):
    """mode: 'always', 'once' (closes after one booking) or 'days' (expires).
    name: optional custom link name (checked with link_name_problem first)."""
    from datetime import timedelta
    code = name or secrets.token_urlsafe(6).replace("-", "x").replace("_", "y").lower()
    if name:
        with _conn() as c:  # a removed link's name can be reused
            c.execute("DELETE FROM booking_links WHERE code=? AND active=0", (name,))
    now = datetime.utcnow()
    expires = (now + timedelta(days=int(days))).isoformat() if mode == "days" else None
    with _conn() as c:
        c.execute("""INSERT INTO booking_links (code, slug, minutes, title, mode, expires_at,
                     note, active, created_at, user_id, profile_id) VALUES (?,?,?,?,?,?,?,1,?,?,?)""",
                  (code, slug, int(minutes), title, mode, expires, note, now.isoformat(), user_id, profile_id or ""))
    return code


def get_link(code):
    with _conn() as c:
        return c.one("SELECT * FROM booking_links WHERE code=?", (code,))


def list_links(user_id=None):
    """Romil's own links (user_id None) or one signed-in user's links."""
    with _conn() as c:
        if user_id:
            return c.all("SELECT * FROM booking_links WHERE active=1 AND user_id=? ORDER BY created_at DESC",
                         (user_id,))
        return c.all("SELECT * FROM booking_links WHERE active=1 AND user_id IS NULL ORDER BY created_at DESC")


def link_open(link):
    if not link or not link["active"]:
        return False
    if link["mode"] == "once" and link["used_at"]:
        return False
    if link["expires_at"] and link["expires_at"] < datetime.utcnow().isoformat():
        return False
    return True


def use_link(code):
    """Mark a once-only link used. True only for the first caller."""
    with _conn() as c:
        cur = c.execute("UPDATE booking_links SET used_at=? WHERE code=? AND used_at IS NULL",
                        (datetime.utcnow().isoformat(), code))
        return cur.rowcount == 1


def turn_off_link(code):
    with _conn() as c:
        c.execute("UPDATE booking_links SET active=0 WHERE code=?", (code,))


def upcoming_meetings(limit=20):
    now = datetime.utcnow().isoformat()
    with _conn() as c:
        ms = c.all("""SELECT * FROM meetings WHERE status IN ('held','pending') AND end_at >= ?
                      ORDER BY start_at LIMIT ?""", (now, limit))
        for m in ms:
            m["people"] = c.all("SELECT email, role, vote FROM participants WHERE meeting_id=?",
                                (m["id"],))
        return ms


def get_settings(prefix=""):
    """prefix '' = Romil's own portal; 'u:<id>:' = a signed-in user's."""
    with _conn() as c:
        rows = c.all("SELECT key, value FROM portal_settings")
    if prefix:
        return {r["key"][len(prefix):]: r["value"] for r in rows if r["key"].startswith(prefix)}
    return {r["key"]: r["value"] for r in rows if not r["key"].startswith("u:")}


def save_settings(values, prefix=""):
    with _conn() as c:
        for k, v in values.items():
            c.execute("DELETE FROM portal_settings WHERE key=?", (prefix + k,))
            c.execute("INSERT INTO portal_settings (key, value) VALUES (?,?)", (prefix + k, str(v)))


# ---------- accounts (other people using the tool) ----------
def _now():
    return datetime.utcnow().isoformat()


def get_user(uid):
    with _conn() as c:
        return c.one("SELECT * FROM users WHERE id=?", (uid,))


def get_user_by_email(email):
    with _conn() as c:
        return c.one("SELECT * FROM users WHERE email=?", ((email or "").strip().lower(),))


def get_user_by_handle(handle):
    with _conn() as c:
        return c.one("SELECT * FROM users WHERE handle=?", ((handle or "").strip().lower(),))


def get_or_create_user(email, name=""):
    email = email.strip().lower()
    u = get_user_by_email(email)
    if u:
        return u, False
    uid = uuid.uuid4().hex
    with _conn() as c:
        c.execute("INSERT INTO users (id, email, name, created_at) VALUES (?,?,?,?)",
                  (uid, email, name.strip(), _now()))
    return get_user(uid), True


USER_FIELDS = {"name", "handle", "timezone", "hours", "workdays", "min_notice_hours",
               "buffer_min", "days_ahead", "cancel_emails", "nudges", "daily_max", "holidays"}


def update_user(uid, **fields):
    fields = {k: v for k, v in fields.items() if k in USER_FIELDS}
    if not fields:
        return
    with _conn() as c:
        c.execute(f"UPDATE users SET {', '.join(k + '=?' for k in fields)} WHERE id=?",
                  (*fields.values(), uid))


def make_login_code(email, minutes=30):
    from datetime import timedelta
    token = secrets.token_urlsafe(24)
    now = datetime.utcnow()
    with _conn() as c:
        c.execute("INSERT INTO login_codes (token, email, expires_at, created_at) VALUES (?,?,?,?)",
                  (token, email.strip().lower(), (now + timedelta(minutes=minutes)).isoformat(),
                   now.isoformat()))
    return token


def count_login_codes_since(email, since_iso):
    with _conn() as c:
        row = c.one("SELECT COUNT(*) AS n FROM login_codes WHERE email=? AND created_at >= ?",
                    (email.strip().lower(), since_iso))
        return int(row["n"]) if row else 0


def peek_login_code(token):
    with _conn() as c:
        row = c.one("SELECT * FROM login_codes WHERE token=?", (token,))
    if not row or row["used_at"] or row["expires_at"] < _now():
        return None
    return row


def use_login_code(token):
    """Returns the email once; None if unknown, used or expired."""
    row = peek_login_code(token)
    if not row:
        return None
    with _conn() as c:
        cur = c.execute("UPDATE login_codes SET used_at=? WHERE token=? AND used_at IS NULL",
                        (_now(), token))
        return row["email"] if cur.rowcount == 1 else None


def make_session(uid, days=30):
    from datetime import timedelta
    token = secrets.token_urlsafe(32)
    with _conn() as c:
        c.execute("INSERT INTO sessions (token, user_id, expires_at) VALUES (?,?,?)",
                  (token, uid, (datetime.utcnow() + timedelta(days=days)).isoformat()))
    return token


def session_user(token):
    if not token:
        return None
    with _conn() as c:
        s = c.one("SELECT * FROM sessions WHERE token=?", (token,))
        if not s or s["expires_at"] < _now():
            return None
        return c.one("SELECT * FROM users WHERE id=?", (s["user_id"],))


def end_session(token):
    with _conn() as c:
        c.execute("DELETE FROM sessions WHERE token=?", (token or "",))


def add_calendar(uid, *, kind, label="", url="", refresh_token=""):
    cid = uuid.uuid4().hex
    with _conn() as c:
        if kind in ("google", "microsoft"):  # one connection per account: replace the old one
            c.execute("DELETE FROM user_calendars WHERE user_id=? AND kind=? AND label=?",
                      (uid, kind, label))
        c.execute("""INSERT INTO user_calendars (id, user_id, kind, label, url, refresh_token, created_at)
                     VALUES (?,?,?,?,?,?,?)""", (cid, uid, kind, label, url, refresh_token, _now()))
    return cid


def list_calendars(uid):
    with _conn() as c:
        return c.all("SELECT * FROM user_calendars WHERE user_id=? ORDER BY created_at", (uid,))


def remove_calendar(uid, cid):
    with _conn() as c:
        c.execute("DELETE FROM user_calendars WHERE id=? AND user_id=?", (cid, uid))


def set_calendar_token(cid, refresh_token):
    """Microsoft hands out a new refresh token on each use; keep the latest."""
    with _conn() as c:
        c.execute("UPDATE user_calendars SET refresh_token=? WHERE id=?", (refresh_token, cid))


def set_calendar_error(cid, err):
    with _conn() as c:
        c.execute("UPDATE user_calendars SET last_error=? WHERE id=?", ((err or "")[:300], cid))


PAGE_FIELDS = {"cancel_emails", "keen_check", "max_guests", "quorum"}


def add_page(uid, *, slug, title, minutes, cancel_emails=-1, keen_check=1, max_guests=5, quorum=0,
             profile_id=""):
    pid = uuid.uuid4().hex
    with _conn() as c:
        c.execute("""INSERT INTO user_pages (id, user_id, slug, title, minutes, active, cancel_emails,
                     keen_check, max_guests, quorum, profile_id, created_at)
                     VALUES (?,?,?,?,?,1,?,?,?,?,?,?)""",
                  (pid, uid, slug, title, int(minutes), int(cancel_emails), int(keen_check),
                   int(max_guests), int(quorum), profile_id or "", _now()))
    return pid


def update_page(uid, pid, **fields):
    fields = {k: int(v) for k, v in fields.items() if k in PAGE_FIELDS}
    if not fields:
        return
    with _conn() as c:
        c.execute(f"UPDATE user_pages SET {', '.join(k + '=?' for k in fields)} WHERE id=? AND user_id=?",
                  (*fields.values(), pid, uid))


def set_page_cancel_emails(uid, pid, value):
    update_page(uid, pid, cancel_emails=value)


def move_meeting(mid, start_at, end_at):
    """New time for the same meeting: calendars update (sequence + 1) and everyone answers afresh."""
    with _conn() as c:
        c.execute("""UPDATE meetings SET start_at=?, end_at=?, sequence=sequence+1, reminded_24h=0, reminded_2h=0
                     WHERE id=?""", (start_at, end_at, mid))
        c.execute("UPDATE participants SET vote=NULL, last_voted_at=NULL WHERE meeting_id=? AND dropped=0", (mid,))


def set_dropped(participant_id):
    with _conn() as c:
        c.execute("UPDATE participants SET dropped=1 WHERE id=?", (participant_id,))


def list_pages(uid, active_only=True, profile_id=""):
    """Meeting types of one booking page ('' = the account's first page)."""
    with _conn() as c:
        q = "SELECT * FROM user_pages WHERE user_id=? AND profile_id=?" + (" AND active=1" if active_only else "")
        return c.all(q + " ORDER BY minutes, created_at", (uid, profile_id or ""))


def get_page(uid, slug, profile_id=""):
    with _conn() as c:
        return c.one("SELECT * FROM user_pages WHERE user_id=? AND slug=? AND profile_id=? AND active=1",
                     (uid, slug, profile_id or ""))


# ---- booking pages ("profiles" in code). The account itself is the first page (id '').
MAX_PROFILES = 10


def handle_in_use(handle):
    h = (handle or "").strip().lower()
    with _conn() as c:
        return bool(c.one("SELECT id FROM users WHERE handle=?", (h,))
                    or c.one("SELECT id FROM profiles WHERE handle=?", (h,)))


def profile_handle_taken(handle):
    """Any page (even a removed one) holds its link name for good, so an old link never points somewhere new."""
    with _conn() as c:
        return bool(c.one("SELECT id FROM profiles WHERE handle=?", ((handle or "").strip().lower(),)))


def add_profile(uid, *, handle, name, email):
    pid = uuid.uuid4().hex
    with _conn() as c:
        c.execute("""INSERT INTO profiles (id, user_id, handle, name, email, active, created_at)
                     VALUES (?,?,?,?,?,1,?)""",
                  (pid, uid, handle.strip().lower(), name.strip()[:80], email.strip().lower(), _now()))
    return pid


def get_profile(pid):
    with _conn() as c:
        return c.one("SELECT * FROM profiles WHERE id=?", (pid,))


def get_profile_by_handle(handle):
    with _conn() as c:
        return c.one("SELECT * FROM profiles WHERE handle=? AND active=1", ((handle or "").strip().lower(),))


def list_profiles(uid):
    with _conn() as c:
        return c.all("SELECT * FROM profiles WHERE user_id=? AND active=1 ORDER BY created_at", (uid,))


def update_profile(uid, pid, **fields):
    fields = {k: v for k, v in fields.items() if k in {"name", "email", "email_confirmed_at"}}
    if fields:
        with _conn() as c:
            c.execute(f"UPDATE profiles SET {', '.join(k + '=?' for k in fields)} WHERE id=? AND user_id=?",
                      (*fields.values(), pid, uid))


def remove_profile(uid, pid):
    """The link stops taking bookings (and frees nothing: the link name stays reserved to this account)."""
    with _conn() as c:
        c.execute("UPDATE profiles SET active=0 WHERE id=? AND user_id=?", (pid, uid))


def make_profile_code(pid, email, hours=24):
    """A new link replaces any earlier unused one, so only the latest address can be confirmed."""
    from datetime import timedelta
    token = secrets.token_urlsafe(24)
    now = datetime.utcnow()
    with _conn() as c:
        c.execute("UPDATE profile_confirm_codes SET used_at=? WHERE profile_id=? AND used_at IS NULL",
                  (now.isoformat(), pid))
        c.execute("""INSERT INTO profile_confirm_codes (token, profile_id, email, expires_at, created_at)
                     VALUES (?,?,?,?,?)""",
                  (token, pid, email.strip().lower(), (now + timedelta(hours=hours)).isoformat(), now.isoformat()))
    return token


def count_profile_codes_since(pid, since_iso):
    with _conn() as c:
        row = c.one("SELECT COUNT(*) AS n FROM profile_confirm_codes WHERE profile_id=? AND created_at >= ?",
                    (pid, since_iso))
        return int(row["n"]) if row else 0


def peek_profile_code(token):
    with _conn() as c:
        row = c.one("SELECT * FROM profile_confirm_codes WHERE token=?", (token,))
    if not row or row["used_at"] or row["expires_at"] < _now():
        return None
    return row


def use_profile_code(token):
    """Confirms the page's email once. Returns the profile, or None (unknown, used, expired, or the
    page's email changed since the link was sent)."""
    row = peek_profile_code(token)
    if not row:
        return None
    with _conn() as c:
        cur = c.execute("UPDATE profile_confirm_codes SET used_at=? WHERE token=? AND used_at IS NULL",
                        (_now(), token))
        if cur.rowcount != 1:
            return None
        prof = c.one("SELECT * FROM profiles WHERE id=? AND active=1", (row["profile_id"],))
        if not prof:
            return None
        # the address in the link becomes the page's email (a change of email only takes effect here)
        c.execute("UPDATE profiles SET email=?, email_confirmed_at=? WHERE id=?", (row["email"], _now(), prof["id"]))
        return c.one("SELECT * FROM profiles WHERE id=?", (prof["id"],))


def remove_page(uid, pid):
    with _conn() as c:
        c.execute("UPDATE user_pages SET active=0 WHERE id=? AND user_id=?", (pid, uid))


def held_meetings_for(email):
    """email may be one address or a list (every page's email on an account). Each meeting once."""
    emails = [e.strip().lower() for e in ([email] if isinstance(email, str) else email) if e]
    if not emails:
        return []
    with _conn() as c:
        return c.all(f"""SELECT m.* FROM meetings m WHERE m.status IN ('held','pending') AND m.id IN
                        (SELECT meeting_id FROM participants WHERE LOWER(email) IN ({','.join('?' * len(emails))}))""",
                     tuple(emails))


def upcoming_for(email, limit=20):
    emails = [e.strip().lower() for e in ([email] if isinstance(email, str) else email) if e]
    if not emails:
        return []
    now = datetime.utcnow().isoformat()
    with _conn() as c:
        ms = c.all(f"""SELECT m.* FROM meetings m WHERE m.status IN ('held','pending') AND m.end_at >= ?
                      AND m.id IN (SELECT meeting_id FROM participants WHERE LOWER(email) IN ({','.join('?' * len(emails))}))
                      ORDER BY m.start_at LIMIT ?""", (now, *emails, limit))
        for m in ms:
            m["people"] = c.all("SELECT email, role, vote FROM participants WHERE meeting_id=?",
                                (m["id"],))
        return ms
