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
    """CREATE TABLE IF NOT EXISTS portal_settings (
        key           TEXT PRIMARY KEY,
        value         TEXT NOT NULL
    )""",
]
# columns added after the first version
MIGRATIONS = [
    ("meetings", "initiator_name", "TEXT NOT NULL DEFAULT ''"),
    ("meetings", "notes", "TEXT NOT NULL DEFAULT ''"),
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
                   initiator_name="", notes=""):
    mid = uuid.uuid4().hex
    now = datetime.utcnow().isoformat()
    with _conn() as c:
        c.execute(
            """INSERT INTO meetings (id, ics_uid, sequence, title, start_at, end_at,
               where_type, location, meet_url, maps_link, initiator_name, notes, status, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?, 'held', ?)""",
            (mid, ics_uid, 0, title, start_at, end_at, where_type, location,
             meet_url, maps_link, initiator_name, notes, now),
        )
        for email, role, vote in (
            (initiator_email, "initiator", initiator_vote),
            (invitee_email, "invitee", None),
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


def create_link(*, slug, minutes, title, mode="always", days=7, note="", name=""):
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
                     note, active, created_at) VALUES (?,?,?,?,?,?,?,1,?)""",
                  (code, slug, int(minutes), title, mode, expires, note, now.isoformat()))
    return code


def get_link(code):
    with _conn() as c:
        return c.one("SELECT * FROM booking_links WHERE code=?", (code,))


def list_links():
    with _conn() as c:
        return c.all("SELECT * FROM booking_links WHERE active=1 ORDER BY created_at DESC")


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


def get_settings():
    with _conn() as c:
        return {r["key"]: r["value"] for r in c.all("SELECT key, value FROM portal_settings")}


def save_settings(values):
    with _conn() as c:
        for k, v in values.items():
            c.execute("DELETE FROM portal_settings WHERE key=?", (k,))
            c.execute("INSERT INTO portal_settings (key, value) VALUES (?,?)", (k, str(v)))
