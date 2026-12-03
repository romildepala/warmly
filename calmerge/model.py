"""The one data type everything shares: a busy block."""
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Busy:
    start: datetime          # always timezone-aware, UTC
    end: datetime            # always timezone-aware, UTC
    source: str              # name of the calendar it came from, e.g. "Silvertree"
    title: str = ""          # real event title, only if the source shares it
    inferred: bool = False   # True when guessed from a Calendly page's gaps


def to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def merge_overlaps(blocks: list[Busy]) -> list[Busy]:
    """Join blocks from the SAME source that touch or overlap, so a calendar
    that reports 9-10 and 10-11 shows as one 9-11 block."""
    out: list[Busy] = []
    by_source: dict[str, list[Busy]] = {}
    for b in blocks:
        by_source.setdefault(b.source, []).append(b)
    for src, items in by_source.items():
        items.sort(key=lambda b: b.start)
        cur = None
        for b in items:
            if cur and b.start <= cur.end and not b.title and not cur.title:
                cur = Busy(cur.start, max(cur.end, b.end), src, "", cur.inferred and b.inferred)
            else:
                if cur:
                    out.append(cur)
                cur = b
        if cur:
            out.append(cur)
    out.sort(key=lambda b: (b.start, b.source))
    return out
