"""Tags burned into player film: a reference, read once per clip.

Film cut on Hudl and the like often carries, in a corner of every clip, what
the clip is ("3pt make", "OREB", "Turnover"), who it is ("#32 B. Seale") and
the score. Whoever cut the film wrote those, so they are not the truth, but
they are a second witness:

  each clip's label in the analysis carries its tag, so the model knows what
  to look for in it;

  the report gets the tagged stat line for the player, to check its own counts
  against, with clips tagged for someone else and replayed plays named;

  a tagged make stops the report saying the player did not score.

Film without tags reads exactly as before: the one call finds nothing and
nothing is added.
"""
from __future__ import annotations

import base64
import json
import re
from collections import Counter

import cv2

STRIP = 0.075          # top share of the frame: tag and scoreboard sit there
WIDTH = 1280
PER_CALL = 20

# The tag words, normalised. Order matters: "3pt make" before "make".
EVENTS = [
    ("3pt_make", r"\b3\s*-?\s*p(?:t|oint)?s?\s*(?:make|made|fg)\b"),
    ("3pt_miss", r"\b3\s*-?\s*p(?:t|oint)?s?\s*miss"),
    ("2pt_make", r"\b2\s*-?\s*p(?:t|oint)?s?\s*(?:make|made|fg)\b"),
    ("2pt_miss", r"\b2\s*-?\s*p(?:t|oint)?s?\s*miss"),
    ("ft_make", r"\b(?:ft|free\s*throw)s?\s*(?:make|made)\b"),
    ("ft_miss", r"\b(?:ft|free\s*throw)s?\s*miss"),
    ("oreb", r"\bo\s*-?\s*reb|offensive\s+rebound"),
    ("dreb", r"\bd\s*-?\s*reb|defensive\s+rebound"),
    ("ast", r"\bast\b|assist"),
    ("stl", r"\bstl\b|steal"),
    ("blk", r"\bblk\b|block"),
    ("tov", r"\btov\b|turnover"),
    ("foul", r"\bfoul"),
    ("deflection", r"deflect"),
    ("charge", r"charge"),
]
WORDS = {
    "3pt_make": "3PT made", "3pt_miss": "3PT missed", "2pt_make": "2PT made", "2pt_miss": "2PT missed",
    "ft_make": "FT made", "ft_miss": "FT missed", "oreb": "offensive rebound", "dreb": "defensive rebound",
    "ast": "assist", "stl": "steal", "blk": "block", "tov": "turnover", "foul": "foul",
    "deflection": "deflection", "charge": "charge taken",
}


def event_of(text: str | None) -> str | None:
    t = (text or "").lower()
    for key, rx in EVENTS:
        if re.search(rx, t):
            return key
    return None


def strips(video_path: str, clips) -> list[bytes | None]:
    """The top strip of each clip, a little way in (tags fade in)."""
    out: list[bytes | None] = []
    cap = cv2.VideoCapture(video_path)
    try:
        for s, e in clips:
            cap.set(cv2.CAP_PROP_POS_MSEC, (s + min(0.8, (e - s) / 2)) * 1000)
            ok, f = cap.read()
            if not ok:
                out.append(None)
                continue
            h, w = f.shape[:2]
            c = f[: max(int(h * STRIP), 24)]
            if w != WIDTH:
                c = cv2.resize(c, (WIDTH, int(c.shape[0] * WIDTH / w)), interpolation=cv2.INTER_CUBIC)
            ok, buf = cv2.imencode(".jpg", c, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
            out.append(buf.tobytes() if ok else None)
    finally:
        cap.release()
    return out


PROMPT = (
    "Each image below is the top strip of one clip of basketball film. Some film has text burned "
    "in there by whoever cut it: usually a tag naming the play and the player (e.g. \"3pt make  "
    "#32 B. Seale\", \"OREB #4 J. Smith\", \"Turnover\") and often a scoreboard with the two "
    "scores. Copy what is written; do not guess at text you cannot read.\n"
    "Reply with only JSON: {\"strips\": [{\"s\": 1, \"tag\": \"3pt make\", \"no\": \"32\", "
    "\"name\": \"B. Seale\", \"score\": \"14-9\"}, ...]} with one entry per strip. \"tag\" is the "
    "play words only (null if there is no tag), \"no\" and \"name\" the player in the tag (null if "
    "none), \"score\" the scoreboard as it reads left to right (null if none)."
)


def parse(text: str) -> dict[int, dict]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except Exception:
        return {}
    out: dict[int, dict] = {}
    for r in data.get("strips") or []:
        try:
            k = int(r.get("s"))
        except Exception:
            continue
        no = re.sub(r"\D", "", str(r.get("no") or "")) or None
        tag = (r.get("tag") or "").strip() or None
        out[k] = {"tag": tag, "event": event_of(tag), "no": no,
                  "name": (r.get("name") or "").strip() or None,
                  "score": (r.get("score") or "").strip() or None}
    return out


def read(paths: list[str], film_clips: list, ask) -> dict[int, dict]:
    """{clip number (across films, as the segments number them): tag}. Only
    clips with something written are kept. `ask(content) -> str`."""
    items: list[tuple[int, bytes]] = []
    n = 0
    for p, clips in zip(paths, film_clips):
        if not clips:
            continue
        for k, img in enumerate(strips(p, clips)):
            if img:
                items.append((n + k + 1, img))
        n += len(clips)
    out: dict[int, dict] = {}
    for b in range(0, len(items), PER_CALL):
        batch = items[b:b + PER_CALL]
        content: list[dict] = [{"type": "text", "text": PROMPT}]
        for i, (_num, img) in enumerate(batch, 1):
            content.append({"type": "text", "text": f"STRIP {i}"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": base64.standard_b64encode(img).decode()}})
        try:
            got = parse(ask(content))
        except Exception:
            got = {}
        for i, (num, _img) in enumerate(batch, 1):
            r = got.get(i)
            if r and (r["tag"] or r["no"] or r["score"]):
                out[num] = r
        # No tag anywhere in the first batch: this film has none.
        if b == 0 and not any(r.get("tag") for r in out.values()):
            return out
    return out


def theirs(tag: dict, no: str) -> bool | None:
    """Whether a tag is the player's: True, False (someone else's number), or
    None (no number on it)."""
    if not tag.get("no"):
        return None
    return tag["no"].lstrip("0") == str(no).lstrip("0")


def label(tag: dict | None) -> str:
    """Added to a clip's label in the analysis."""
    if not tag or not (tag.get("tag") or tag.get("no")):
        return ""
    who = " ".join(x for x in (f"#{tag['no']}" if tag.get("no") else "", tag.get("name") or "") if x)
    txt = " ".join(x for x in (tag.get("tag") or "", who) if x)
    return f' · tagged on the film: "{txt}"' + (f", score {tag['score']}" if tag.get("score") else "")


def plays(tags: dict[int, dict], replay_of: dict[int, int] | None = None) -> dict[int, list[int]]:
    """{first clip: [it and the clips that show its footage again]}: one play
    each. `replay_of` is {clip shown again: first clip} from the picture
    (clip_plan.replays), never from the tags: two clips tagged alike with the
    same score can be two plays, and one play is often tagged twice over
    (an offensive foul: "Foul" and "Turnover")."""
    replay_of = replay_of or {}
    out: dict[int, list[int]] = {}
    for n in sorted(tags):
        out.setdefault(replay_of.get(n, n), []).append(n)
    return out


def made(tags: dict[int, dict], no: str, replay_of: dict[int, int] | None = None) -> list[int]:
    """Clips tagged as a make by the player (or, on film whose tags name no
    one, any tagged make), a replayed make once."""
    numbered = any(t.get("no") for t in tags.values())
    replay_of = replay_of or {}
    return [n for n, t in sorted(tags.items())
            if t.get("event") in ("3pt_make", "2pt_make", "ft_make")
            and (theirs(t, no) if numbered else True)
            and not (n in replay_of and tags.get(replay_of[n], {}).get("event") == t.get("event"))]


def counts(tags: dict[int, dict], no: str, replay_of: dict[int, int] | None = None) -> Counter:
    """The player's tagged stats, each play's stat once (see note)."""
    tagged = {n: t for n, t in tags.items() if t.get("tag")}
    numbered = any(t.get("no") for t in tagged.values())
    mine = {n: t for n, t in tagged.items() if theirs(t, no) or (not numbered)}
    ev: Counter = Counter()
    for _first, group in plays(mine, replay_of).items():
        for e in {mine[n]["event"] for n in group if mine[n].get("event")}:
            ev[e] += 1
    return ev


def note(tags: dict[int, dict], no: str, who: str, replay_of: dict[int, int] | None = None) -> str:
    """The block for the report: what the tags say, and how to use it."""
    tagged = {n: t for n, t in tags.items() if t.get("tag")}
    if not tagged:
        return ""
    numbered = any(t.get("no") for t in tagged.values())
    mine = {n: t for n, t in tagged.items() if theirs(t, no) or (not numbered)}
    other = {n: t for n, t in tagged.items() if theirs(t, no) is False}
    # One play counts each of its stats once: a replay tagged the same as the
    # first showing adds nothing; tagged differently ("Foul" then "Turnover")
    # it is a second stat of the same play, and both count.
    ev = counts(tags, no, replay_of)

    def pair(m, x):
        a, b = ev.get(m, 0), ev.get(x, 0)
        return f"{a}/{a + b}" if a + b else ""
    parts = []
    for name, m, x in (("3PT", "3pt_make", "3pt_miss"), ("2PT", "2pt_make", "2pt_miss"), ("FT", "ft_make", "ft_miss")):
        s = pair(m, x)
        if s:
            parts.append(f"{name} {s}")
    pts = 3 * ev.get("3pt_make", 0) + 2 * ev.get("2pt_make", 0) + ev.get("ft_make", 0)
    if pts:
        parts.append(f"{pts} point(s) from tagged makes")
    for k in ("oreb", "dreb", "ast", "stl", "blk", "deflection", "charge", "tov", "foul"):
        if ev.get(k):
            parts.append(f"{WORDS[k]} {ev[k]}")
    untagged_words = sorted({t["tag"] for t in mine.values() if not t.get("event")})

    lines = [
        f"\n\nTAGS ON THE FILM: {len(tagged)} clip(s) carry a tag written by whoever cut the film"
        + (f"; {len(mine)} name {who}" if numbered else "") + ". The tags are a reference, not the "
        "truth: use them to check your own counts and to know what each clip is meant to show.",
    ]
    if parts:
        lines.append(f"TAGGED STAT LINE FOR {who}: " + ", ".join(parts) + ".")
    if untagged_words:
        lines.append("Other tags: " + ", ".join(f'"{w}"' for w in untagged_words) + ".")
    if other:
        lines.append("Clips tagged for another player: " + ", ".join(
            f"clip {n} ({t.get('tag')} #{t.get('no')}{' ' + t['name'] if t.get('name') else ''})"
            for n, t in sorted(other.items())) + ". The tagged play there is not theirs.")
    same = {f: g for f, g in plays(tagged, replay_of).items() if len(g) > 1}
    if same:
        lines.append("The same play shown more than once (the same footage, checked frame by frame): "
                     + "; ".join(
                         f"clips {', '.join(str(n) for n in g)} (tagged "
                         + " / ".join(f'\"{tagged[n].get("tag")}\"' for n in g) + ")"
                         for g in same.values())
                     + ". Count each play once. A play tagged two ways is one play with both stats "
                     "(a foul and a turnover on one play is usually an offensive foul: one turnover "
                     "and one foul), never two of the same stat.")
    lines.append(
        "Where what you saw and the tags agree, report it plainly. Where they differ, say so in one "
        "line (e.g. tagged as a make, the result could not be seen). Never drop a tagged stat "
        "without saying why. Add what the film shows that the tags do not (shot types, how they "
        "got open, defense, effort): that is what the film adds to the stat line.")
    return "\n".join(lines)
