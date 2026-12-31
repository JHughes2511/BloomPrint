"""Did it go in: a second look at every shot the player took.

The first read sees a shot at the frames it was given, two a second at best.
The ball is through the net in less than a second, so the frame that shows the
result is often not among them, and a make is logged as a miss or not at all.

Here each logged shot (and each drive that ended in a shot) goes back to the
film: frames every quarter second from just before it to a couple of seconds
after, inside its own clip, and the model is asked only whether it went in.
Made or missed replaces what the first read said. "Can't tell" never turns
into a miss: a miss from the first read is dropped to "taken, result not seen",
and a make it saw is kept.
"""

import json
import re

# From just before the logged moment (it may be the release or the landing)
# to well after it: the ball at the rim, the net, and who has it next.
BEFORE = 1.0
AFTER = 2.5
STEP = 0.25
# Shots in one call, and the most checked on one film.
BATCH = 3
MAX_SHOTS = 60

SHOT_ENDS = ("rim", "pull_up", "floater")


def is_shot(e: dict) -> bool:
    """A shot the player took: a shot, or a drive that ended in one."""
    if e.get("t") is None:
        return False
    if e.get("ev") == "shot":
        return True
    return e.get("ev") == "drive" and e.get("end") in SHOT_ENDS


def pick_clip(t: float, clips: list[tuple[float, float]] | None) -> tuple[float, float] | None:
    """The clip a logged time is in. Times are logged to the second, so the
    moment is anywhere in the half second either side: the clip that holds
    most of that second, the later one on a tie (a shot logged at a cut is
    the first thing in the new clip, not the last in the old)."""
    best, most = None, 0.0
    for a, b in clips or []:
        o = min(b, t + 0.5) - max(a, t - 0.5)
        if o > 0 and o >= most:
            best, most = (a, b), o
    return best


def window(t: float, clip: tuple[float, float] | None, duration: float) -> list[float]:
    """The timestamps to look at for a shot at `t`, kept inside its clip: the
    next clip is different film, and its first frame says nothing about this
    shot."""
    if duration <= 0:
        duration = float("inf")
    lo, hi = (clip if clip else (0.0, duration))
    lo, hi = max(lo, 0.0) + 0.1, min(hi, duration) - 0.1
    a, b = max(t - BEFORE, lo), min(t + AFTER, hi)
    out, x = [], a
    while x <= b + 1e-6:
        out.append(round(x, 2))
        x += STEP
    return out


def prompt(n: int) -> str:
    return (
        "Each SHOT below is a few seconds of basketball film, a frame every quarter second, from "
        "just before a shot by the player it names to just after it. For each one, did the shot go "
        "in? Look at "
        "the ball at the rim and through the net, the net moving, and what happens next (the other "
        "team taking it out of bounds after a make, a rebound after a miss). Say \"made\" or "
        "\"missed\" only when the frames show it; otherwise \"unclear\". If there is no shot by "
        "this player in a clip, say \"no_shot\".\n"
        'Reply with only JSON: {"shots": [{"n": 1, "res": "made|missed|unclear|no_shot"}, ...]} '
        f"with one entry for each of the {n} shots."
    )


def parse(text: str) -> dict[int, str]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except (ValueError, TypeError):
        return {}
    out: dict[int, str] = {}
    for s in data.get("shots") or []:
        try:
            n = int(s.get("n"))
        except (TypeError, ValueError, AttributeError):
            continue
        res = str(s.get("res") or "").strip().lower()
        if res in ("made", "missed", "unclear", "no_shot"):
            out[n] = res
    return out


def apply(e: dict, res: str | None) -> dict:
    """The event with its result settled by the second look. No answer (the
    call failed) leaves it as the first read logged it."""
    if res is None:
        return e
    e = dict(e)
    if res == "made":
        e["res"] = "made"
    elif res == "missed":
        # A drive fouled on the way up keeps the foul: the miss is why.
        if not (e.get("ev") == "drive" and e.get("res") == "foul"):
            e["res"] = "missed"
    elif res in ("unclear", "no_shot"):
        # Not seen this time. A miss from the sparser first read is dropped:
        # taken, result not seen, never a miss. A make it saw is kept.
        if e.get("res") == "missed":
            e.pop("res", None)
    e["checked"] = res
    return e
