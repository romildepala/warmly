"""The decision gate. A pure function: given everyone's votes, keep or cancel.

Rules (1:1 today, but written for any number of participants):
  - silence (no vote yet) counts as YES
  - "don't mind" is the only way to signal genuine indifference
  - any NO cancels
  - otherwise keep if at least one YES, else (everyone "don't mind") cancel
"""
from typing import Iterable, Optional

YES = "yes"
DONT_MIND = "dont_mind"
NO = "no"
VALID = {YES, DONT_MIND, NO}

KEEP = "keep"
CANCEL = "cancel"


def effective(vote: Optional[str]) -> str:
    """Map a raw vote to its effective value. Anything not a real vote = silence = YES."""
    return vote if vote in VALID else YES


def evaluate(votes: Iterable[Optional[str]]) -> str:
    eff = [effective(v) for v in votes]
    if NO in eff:
        return CANCEL          # someone objected
    if YES in eff:
        return KEEP            # someone keen, nobody objected
    return CANCEL              # everyone merely "don't mind"


def evaluate_group(votes: Iterable[Optional[str]], quorum: int = 0) -> str:
    """quorum 0: the classic rule above (any No cancels).
    quorum N: goes ahead while at least N people are still in (yes, don't mind, or no reply)
    and at least one of them is a real yes, the same as the classic rule.
    "Don't mind" counts as coming; only a No takes someone out."""
    eff = [effective(v) for v in votes]
    if not quorum:
        return evaluate(eff)
    still_in = [v for v in eff if v != NO]
    return KEEP if len(still_in) >= quorum and YES in still_in else CANCEL
