"""Command line. Run from the repo folder:

  python -m calmerge check            test every calendar, say which work
  python -m calmerge sync             read all calendars, write out/merged.ics
  python -m calmerge free [--days 7]  list free time across every calendar
  python -m calmerge link             print the subscribe link for Google Calendar

Add --config path/to/calendars.toml to use a different file.
Every command prints JSON with --json, so an agent can read the result.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import core


def _load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    for line in open(path):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main(argv=None):
    _load_dotenv()
    ap = argparse.ArgumentParser(prog="python -m calmerge")
    ap.add_argument("command", choices=["check", "sync", "free", "link"])
    ap.add_argument("--config", default=core.DEFAULT_CONFIG)
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--min", type=int, default=30, help="shortest free gap, minutes")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.command == "link":
        base, tok = os.getenv("BASE_URL", "http://localhost:8000"), os.getenv("CALMERGE_FEED_TOKEN")
        if not tok:
            print("Set CALMERGE_FEED_TOKEN in .env first (any long random text).")
            return 1
        print(f"{base}/cal/{tok}.ics")
        return 0

    cfg = core.load_config(a.config)
    s = cfg["settings"]

    if a.command == "sync":
        res = core.sync(cfg)
        print(json.dumps(res, indent=1) if a.json else _human_report(res))
        return 0 if all(c["status"] != "error" for c in res["calendars"]) else 2

    blocks, report, *_ = core.collect(cfg)
    if a.command == "check":
        print(json.dumps(report, indent=1) if a.json else _human_report({"calendars": report}))
        return 0 if all(c["status"] != "error" for c in report) else 2

    tzname = s.get("timezone", "Europe/London")
    slots = core.free_slots(blocks, datetime.now(timezone.utc), a.days, tzname,
                            s.get("working_hours", "09:00-18:00"), a.min,
                            tuple(s.get("workdays", [1, 2, 3, 4, 5])))
    if a.json:
        print(json.dumps([{"start": x.isoformat(), "end": y.isoformat()} for x, y in slots], indent=1))
    else:
        tz = ZoneInfo(tzname)
        for x, y in slots:
            print(f"{x.astimezone(tz):%a %d %b  %H:%M} - {y.astimezone(tz):%H:%M}")
    return 0


def _human_report(res):
    lines = []
    for c in res["calendars"]:
        if c["status"] == "ok":
            lines.append(f"  OK     {c['name']:<20} {c['busy_blocks']} busy blocks")
        elif c["status"] == "skipped":
            lines.append(f"  SKIP   {c['name']}")
        else:
            lines.append(f"  ERROR  {c['name']:<20} {c['error']}")
    if "total_busy_blocks" in res:
        lines.append(f"Wrote out/merged.ics with {res['total_busy_blocks']} busy blocks.")
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
