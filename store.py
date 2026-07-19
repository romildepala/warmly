"""SQLite storage. Two tables, isolated here so a future move to Postgres is
a contained change (swap the connection + a few SQL dialect bits)."""
import secrets
import sqlite3
import uuid
from datetime import datetime

DB_PATH = "warmly.db"


def _conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


def init_db():
    with _conn() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS meetings (
                id            TEXT PRIMARY KEY,
                ics_uid       TEXT NOT NULL,
                sequence      INTEGER NOT NULL DEFAULT 0,
                title         TEXT NOT NULL,
                start_at      TEXT NOT NULL,
                end_at        TEXT NOT NULL,
                where_type    TEXT NOT NULL,      -- video | place | freetext
                location      TEXT,               -- what goes in the .ics LOCATION
                meet_url      TEXT,
                maps_link     TEXT,
                status        TEXT NOT NULL DEFAULT 'held',  -- held | cancelled
                cancel_sent_at TEXT,
                reminded_24h  INTEGER NOT NULL DEFAULT 0,
                reminded_2h   INTEGER NOT NULL DEFAULT 0,
                created_at    TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS participants (
                id            TEXT PRIMARY KEY,
                meeting_id    TEXT NOT NULL REFERENCES meetings(id) ON DELETE CASCADE,
                email         TEXT NOT NULL,
                role          TEXT NOT NULL,       -- initiator | invitee
                vote          TEXT,                -- yes | dont_mind | no | NULL(=silence=yes)
                token         TEXT NOT NULL UNIQUE,
                last_voted_at TEXT
            );
            """
        )


def create_meeting(*, title, start_at, end_at, where_type, location, meet_url,
                   maps_link, ics_uid, initiator_email, initiator_vote, invitee_email):
    mid = uuid.uuid4().hex
    now = datetime.utcnow().isoformat()
    with _conn() as c:
        c.execute(
            """INSERT INTO meetings (id, ics_uid, sequence, title, start_at, end_at,
               where_type, location, meet_url, maps_link, status, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?, 'held', ?)""",
            (mid, ics_uid, 0, title, start_at, end_at, where_type, location,
             meet_url, maps_link, now),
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
        row = c.execute("SELECT * FROM meetings WHERE id=?", (mid,)).fetchone()
        return dict(row) if row else None


def get_participants(mid):
    with _conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM participants WHERE meeting_id=? ORDER BY role DESC", (mid,))]


def get_by_token(token):
    with _conn() as c:
        p = c.execute("SELECT * FROM participants WHERE token=?", (token,)).fetchone()
        if not p:
            return None, None
        m = c.execute("SELECT * FROM meetings WHERE id=?", (p["meeting_id"],)).fetchone()
        return dict(m), dict(p)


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


def mark_reminded(mid, which):
    col = "reminded_24h" if which == "24h" else "reminded_2h"
    with _conn() as c:
        c.execute(f"UPDATE meetings SET {col}=1 WHERE id=?", (mid,))


def held_meetings():
    with _conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM meetings WHERE status='held'")]
