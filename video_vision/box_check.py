"""Film against the box score: what matches, what is missing, what film adds.

A player eval can carry the box score of the game(s) the coach picked. The
film is usually part of that game (a highlight cut, a few possessions), so
the box score showing more than the film is expected and says nothing. The
other way round is the finding: the film showing more of a stat than the box
score has is a stat the box score may be missing. And the film sees what no
box score tracks (where shots come from, how the player gets them, effort and
habits on defense), which is what it adds to the stat line.

Film counts come from two witnesses, kept apart: the film's own tags (tags.py,
written by whoever cut it) and what the analysis itself saw the player do
(player_events.py). Neither is the truth alone; the report is told which is
which.
"""
from __future__ import annotations

from collections import Counter

THREE_ZONES = {"corner3", "wing3", "top3"}

# (label, box made/count stat, box missed stat or None, tag made, tag missed)
ROWS = [
    ("3PT", "3 FG Made", "3 FG Missed", "3pt_make", "3pt_miss"),
    ("2PT", "2 FG Made", "2 FG Missed", "2pt_make", "2pt_miss"),
    ("FT", "FT Made", "FT Missed", "ft_make", "ft_miss"),
    ("Offensive rebounds", "Off. Reb", None, "oreb", None),
    ("Defensive rebounds", "Def. Reb", None, "dreb", None),
    ("Assists", "Assists", None, "ast", None),
    ("Steals", "Steal", None, "stl", None),
    ("Blocks", "Blocked Shot", None, "blk", None),
    ("Deflections", "Deflection", None, "deflection", None),
    ("Charges taken", "Charge", None, "charge", None),
    ("Turnovers", "Turnover", None, "tov", None),
    ("Fouls", "Foul Against", None, "foul", None),
]


def film_counts(events: list[dict]) -> Counter:
    """What the analysis saw the player do, in the tag words."""
    c: Counter = Counter()
    for e in events:
        ev, res = e.get("ev"), e.get("res")
        if ev == "shot" and res in ("made", "missed"):
            three = e.get("zone") in THREE_ZONES
            c[("3pt_" if three else "2pt_") + ("make" if res == "made" else "miss")] += 1
        elif ev == "drive":
            if res in ("made", "missed") and e.get("end") in ("rim", "pull_up", "floater"):
                c["2pt_" + ("make" if res == "made" else "miss")] += 1
            elif res == "turnover":
                c["tov"] += 1
        elif ev == "post" and e.get("end") == "turnover":
            c["tov"] += 1
        elif ev == "defense":
            act = e.get("act")
            if act in ("steal", "block", "foul"):
                c[{"steal": "stl", "block": "blk", "foul": "foul"}[act]] += 1
    return c


# What the analysis logs that it cannot see reliably enough to count: left
# out of the film column rather than shown as a zero.
NOT_LOGGED = {"oreb", "dreb", "ast", "deflection", "charge", "ft_make", "ft_miss"}


def _fmt(made, missed):
    if missed is None:
        return str(made)
    return f"{made}/{made + missed}"


def note(box: dict, tag_c: Counter | None, film_c: Counter, who: str) -> str:
    counts = box.get("counts") or {}
    if not counts:
        return ""
    g = lambda k: int(counts.get(k, 0) or 0)
    tag_c = tag_c or Counter()
    have_tags = bool(tag_c)
    lines = [
        f"\n\nBOX SCORE CHECK ({box.get('label') or 'the games picked'}): the box score against the film, "
        "stat by stat. Columns: box score | "
        + ("tagged on the film | " if have_tags else "") + "seen in the analysis."
    ]
    more_on_film = []
    untracked = []
    tracked = set(box.get("tracked") or [r[1] for r in ROWS])
    for label, bm, bx, tm, tx in ROWS:
        b = _fmt(g(bm), g(bx) if bx else None) if bm in tracked else "not tracked"
        t = _fmt(tag_c.get(tm, 0), tag_c.get(tx, 0) if tx else None)
        f = "not counted" if tm in NOT_LOGGED else _fmt(film_c.get(tm, 0), film_c.get(tx, 0) if tx else None)
        if not (g(bm) or (bx and g(bx)) or tag_c.get(tm) or (tx and tag_c.get(tx))
                or (tm not in NOT_LOGGED and (film_c.get(tm) or (tx and film_c.get(tx))))):
            continue
        lines.append(f"- {label}: {b} | " + (f"{t} | " if have_tags else "") + f)
        # Made (or the count) and attempts compared apart. The film's number is
        # the larger of its two witnesses: either one seeing it is the film showing it.
        fv = max(tag_c.get(tm, 0), 0 if tm in NOT_LOGGED else film_c.get(tm, 0))
        if bm not in tracked:
            if fv:
                untracked.append(f"{label} {fv}")
            continue
        if fv > g(bm):
            more_on_film.append(f"{label}{' made' if bx else ''}: film {fv}, box score {g(bm)}")
        if bx:
            fa = max(tag_c.get(tm, 0) + tag_c.get(tx, 0),
                     0 if tm in NOT_LOGGED else film_c.get(tm, 0) + film_c.get(tx, 0))
            ba = g(bm) + g(bx)
            if fa > ba:
                more_on_film.append(f"{label} attempts: film {fa}, box score {ba}")
    box_pts = 3 * g("3 FG Made") + 2 * g("2 FG Made") + g("FT Made")
    lines.append(f"- Points: box score {box_pts}" + (
        f" | tagged {3 * tag_c.get('3pt_make', 0) + 2 * tag_c.get('2pt_make', 0) + tag_c.get('ft_make', 0)}"
        if have_tags else ""))
    if box.get("games", 1) > 1:
        lines.append(f"The box score covers {box['games']} games; the film may be from only one of them.")
    lines.append(
        "The film is usually part of the game, so the box score having more is expected: do not call "
        "that a gap. Use the box score for the totals in the report.")
    if more_on_film:
        lines.append(
            "POSSIBLY MISSING FROM THE BOX SCORE (the film shows more than it has): "
            + "; ".join(more_on_film) + ". List these under a short 'Box score check' heading, with "
            "the clip(s) where the film shows them, so the coach can correct the box score. Say it is "
            "what the film shows, not a correction already made.")
    else:
        lines.append("Nothing on the film is missing from the box score: say so in one line under 'Box score check'.")
    if untracked:
        lines.append("ON THE FILM BUT NOT TRACKED BY THIS BOX SCORE: " + ", ".join(untracked)
                     + ". Add these to the stat line from the film, saying the box score does not track them.")
    lines.append(
        "Then, under the same heading, add what the film shows that the box score does not track: "
        "where the shots came from and how (catch or dribble, drives left or right), the turnovers' "
        "cause, effort in transition, and habits on defense. Only what the film showed; never "
        "invent a number.")
    return "\n".join(lines)
