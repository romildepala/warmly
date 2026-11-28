"""Load the config, read every calendar, write the merged calendar, find free time."""
import json
import os
import tomllib
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import sources
from .model import Busy, merge_overlaps

DEFAULT_CONFIG = os.getenv("CALMERGE_CONFIG", "calendars.toml")
OUT_DIR = Path(os.getenv("CALMERGE_OUT", "out"))


def load_config(path: str = DEFAULT_CONFIG) -> dict:
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    cfg.setdefault("settings", {})
    cfg.setdefault("calendar", [])
    names = [c.get("name") for c in cfg["calendar"]]
    if len(set(names)) != len(names) or None in names:
        raise ValueError("every [[calendar]] needs a unique name")
    return cfg


def collect(cfg: dict, now: datetime | None = None):
    """Read every enabled calendar. One broken calendar never stops the rest:
    its error is recorded in the report instead."""
    s = cfg["settings"]
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=int(s.get("days_back", 1)))
    end = now + timedelta(days=int(s.get("days_ahead", 30)))
    blocks, report = [], []
    for c in cfg["calendar"]:
        if c.get("enabled", True) is False:
            report.append({"name": c["name"], "status": "skipped"})
            continue
        c = {"timezone": s.get("timezone", "Europe/London"),
             "working_hours": s.get("working_hours", "09:00-18:00"), **c}
        try:
            got = sources.read(c, start, end)
            blocks += got
            report.append({"name": c["name"], "type": c["type"], "status": "ok", "busy_blocks": len(got)})
        except Exception as e:  # noqa: BLE001 - report and carry on
            report.append({"name": c["name"], "type": c.get("type"), "status": "error", "error": str(e)[:300]})
    return merge_overlaps(blocks), report, start, end


def _ics_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def to_ics(blocks: list[Busy], cal_name: str = "All my calendars") -> str:
    def fmt(dt):
        return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    stamp = fmt(datetime.now(timezone.utc))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//warmly//calmerge//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", f"X-WR-CALNAME:{_ics_escape(cal_name)}",
             "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for b in blocks:
        label = b.title or "Busy"
        summary = f"{label} ({b.source}){' ~' if b.inferred else ''}"
        uid = uuid.uuid5(uuid.NAMESPACE_URL, f"{b.source}|{b.start.isoformat()}|{b.end.isoformat()}")
        lines += ["BEGIN:VEVENT", f"UID:{uid}@calmerge", f"DTSTAMP:{stamp}",
                  f"DTSTART:{fmt(b.start)}", f"DTEND:{fmt(b.end)}",
                  f"SUMMARY:{_ics_escape(summary)}", "TRANSP:OPAQUE",
                  "CLASS:PRIVATE", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def sync(cfg: dict, out_dir: Path = OUT_DIR, now: datetime | None = None) -> dict:
    blocks, report, start, end = collect(cfg, now)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "merged.ics").write_text(
        to_ics(blocks, cfg["settings"].get("calendar_name", "All my calendars")))
    (out_dir / "busy.json").write_text(json.dumps(
        [{"start": b.start.isoformat(), "end": b.end.isoformat(), "source": b.source,
          "title": b.title, "inferred": b.inferred} for b in blocks], indent=1))
    result = {"synced_at": datetime.now(timezone.utc).isoformat(), "from": start.isoformat(),
              "to": end.isoformat(), "total_busy_blocks": len(blocks), "calendars": report}
    (out_dir / "last_sync.json").write_text(json.dumps(result, indent=1))
    return result


def free_slots(blocks: list[Busy], day_from: datetime, days: int, tzname: str,
               working_hours: str = "09:00-18:00", min_minutes: int = 30,
               workdays=(1, 2, 3, 4, 5)):
    """Gaps of at least `min_minutes` in working hours across ALL calendars."""
    tz = ZoneInfo(tzname)
    ws_t, we_t = (time.fromisoformat(x) for x in working_hours.split("-"))
    busy = sorted((b.start, b.end) for b in blocks)
    out = []
    d = day_from.astimezone(tz).date()
    for _ in range(days):
        if d.isoweekday() in workdays:
            cursor = max(datetime.combine(d, ws_t, tz), day_from)
            we = datetime.combine(d, we_t, tz)
            for bs, be in busy:
                if be <= cursor or bs >= we:
                    continue
                if (bs - cursor) >= timedelta(minutes=min_minutes):
                    out.append((cursor, bs))
                cursor = max(cursor, be)
            if we - cursor >= timedelta(minutes=min_minutes):
                out.append((cursor, we))
        d += timedelta(days=1)
    return out


def is_free(blocks: list[Busy], start: datetime, end: datetime) -> bool:
    """For Warmly: is this slot clear on every calendar?"""
    return not any(b.start < end and b.end > start for b in blocks)


def load_busy_json(out_dir: Path = OUT_DIR) -> list[Busy]:
    p = out_dir / "busy.json"
    if not p.exists():
        return []
    return [Busy(datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"]),
                 b["source"], b.get("title", ""), b.get("inferred", False))
            for b in json.loads(p.read_text())]


def fresh_blocks(config_path: str | None = None, max_age_min: int | None = None) -> list[Busy]:
    """Busy blocks from the last sync, re-syncing first if that copy is old."""
    import time as _time
    config_path = config_path or DEFAULT_CONFIG
    max_age = (max_age_min if max_age_min is not None
               else int(os.getenv("CALMERGE_MAX_AGE_MIN", "30"))) * 60
    feed = OUT_DIR / "busy.json"
    stale = not feed.exists() or (_time.time() - feed.stat().st_mtime) > max_age
    if stale and Path(config_path).exists():
        try:
            sync(load_config(config_path), OUT_DIR)
        except Exception as e:  # keep serving the last good copy
            print(f"calmerge refresh failed: {e}")
    return load_busy_json(OUT_DIR)


def bookable_slots(blocks: list[Busy], now: datetime, booking: dict, settings: dict,
                   length_min: int):
    """Start times someone else may book: inside working hours, clear on every
    calendar (plus a buffer either side), at least `min_notice_hours` away."""
    step = timedelta(minutes=int(booking.get("slot_step_min", 30)))
    buf = timedelta(minutes=int(booking.get("buffer_min", 0)))
    length = timedelta(minutes=length_min)
    earliest = now + timedelta(hours=float(booking.get("min_notice_hours", 12)))
    padded = [Busy(b.start - buf, b.end + buf, b.source) for b in blocks]
    gaps = free_slots(padded, earliest, int(booking.get("days_ahead", 14)),
                      settings.get("timezone", "Europe/London"),
                      booking.get("hours", settings.get("working_hours", "09:00-18:00")),
                      length_min, tuple(booking.get("workdays", settings.get("workdays", [1, 2, 3, 4, 5]))))
    out = []
    for gs, ge in gaps:
        # line slot starts up with the step (e.g. :00 and :30)
        t = gs.replace(second=0, microsecond=0)
        mins = step.seconds // 60
        if t.minute % mins:
            t += timedelta(minutes=mins - t.minute % mins)
        while t + length <= ge:
            out.append(t)
            t += step
    return out
