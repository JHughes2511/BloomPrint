"""Player tendencies, counted from what the film logged.

The film analysis logs individual actions (video_vision/player_events.py);
this counts them. Everything said about a player here is a tally of logged
actions with the tally attached — "drives right 7 of 9" — so a coach can see
how much it rests on, and nothing is said about a player the film barely
showed: they are listed as seen too little rather than described from two
plays.

Who a player is: the team their uniform colour belongs to on that clip
(GameReportClip.uniforms), their jersey number, and — where a roster has that
number — their name.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from . import models

MIN_EVENTS = 3        # fewer logged actions than this and nothing is said about a player
MIN_PATTERN = 3       # the least a single statement ("drives right 3 of 4") rests on
LEAN = 0.6            # share that makes one option a tendency rather than a mix


def norm(name: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def _team_for(uniforms: dict | None, uniform: str) -> str | None:
    """The team a logged colour belongs to on this clip, or None if unsaid."""
    if not uniforms:
        return None
    u = (uniform or "").lower().strip()
    if u in uniforms:
        return uniforms[u]
    for colour, team in uniforms.items():
        if colour and (colour in u or u in colour):
            return team
    return None


def clip_events(db: Session, clips: list) -> list[dict]:
    """Every logged action on these clips whose team is known."""
    clips = [c for c in clips if c is not None and c.player_events
             and (c.uniforms or getattr(c, "segmented", False))]
    if not clips:
        return []
    by_id = {c.id: c for c in clips}
    # A film cut from several games: each clip of it has its own colours
    # (FilmSegment), settled by the analysis or the coach. Read here, so an
    # answer given after the analysis files its plays too.
    segs: dict[int, list] = {}
    seg_ids = [c.id for c in clips if getattr(c, "segmented", False)]
    if seg_ids:
        for g in db.query(models.FilmSegment).filter(models.FilmSegment.clip_id.in_(seg_ids)).all():
            if g.sure or g.answer == "answered":
                segs.setdefault(g.clip_id, []).append(g)
    out = []
    for e in (db.query(models.FilmPlayerEvent)
              .filter(models.FilmPlayerEvent.clip_id.in_(list(by_id)))
              .order_by(models.FilmPlayerEvent.clip_id, models.FilmPlayerEvent.t_sec).all()):
        if getattr(by_id[e.clip_id], "segmented", False):
            g = next((g for g in segs.get(e.clip_id, [])
                      if e.t_sec is not None and g.start - 0.5 <= e.t_sec <= g.end + 0.5), None)
            team = _team_for(g.colours, e.uniform) if g else None
            if team == "neither":
                team = None
        else:
            team = _team_for(by_id[e.clip_id].uniforms, e.uniform)
        if not team:
            continue
        out.append({"team": team, "no": e.jersey, "ev": e.ev, "t": e.t_sec,
                    "clip": e.clip_id, **(e.data or {})})
    return out


def _ts(t) -> str:
    return f"{t // 60:02d}:{t % 60:02d}" if isinstance(t, int) else ""


def _ex(evs: list[dict], n: int = 2) -> list[str]:
    """Film timestamps of the first few times it was seen, for the coach to check."""
    stamps = dict.fromkeys(_ts(e.get("t")) for e in evs if isinstance(e.get("t"), int))
    return list(stamps)[:n]


def _parts(counter: Counter) -> list[list]:
    return [[k, v] for k, v in counter.most_common() if v]


def _facts(evs: list[dict]) -> list[dict]:
    """What one player's logged actions add up to, as facts with their counts.

    Facts rather than sentences: the app writes them in the coach's language,
    and english() writes them for a report prompt. Each is {"k": what, ...its
    numbers, "ex": timestamps}.
    """
    by = defaultdict(list)
    for e in evs:
        by[e["ev"]].append(e)
    facts: list[dict] = []

    drives = by.get("drive", [])
    if len(drives) >= MIN_PATTERN:
        dirs = Counter(e.get("dir") for e in drives if e.get("dir"))
        n = sum(dirs.values())
        if n >= MIN_PATTERN:
            side, k = dirs.most_common(1)[0]
            if k / n >= LEAN:
                facts.append({"k": "driveDir", "dir": side, "count": k, "of": n,
                              "ex": _ex([e for e in drives if e.get("dir") == side])})
            else:
                facts.append({"k": "driveBoth", "right": dirs.get("R", 0), "left": dirs.get("L", 0)})
        ends = Counter(e.get("end") for e in drives if e.get("end"))
        if sum(ends.values()) >= MIN_PATTERN:
            facts.append({"k": "driveEnds", "parts": _parts(ends), "of": sum(ends.values())})
        # Direction and finish together: "going left: pull-up 4 of 5".
        for side in ("R", "L"):
            sub = [e for e in drives if e.get("dir") == side and e.get("end")]
            if len(sub) >= MIN_PATTERN:
                end, k = Counter(e["end"] for e in sub).most_common(1)[0]
                if k / len(sub) >= LEAN:
                    facts.append({"k": "goingDir", "dir": side, "end": end, "count": k, "of": len(sub)})
        rim = [e for e in drives if e.get("end") == "rim" and e.get("res") in ("made", "missed")]
        if len(rim) >= MIN_PATTERN:
            facts.append({"k": "rimFinish", "made": sum(e["res"] == "made" for e in rim), "of": len(rim),
                          **_unseen([e for e in drives if e.get("end") == "rim"])})

    shots = by.get("shot", [])
    if len(shots) >= MIN_PATTERN:
        how = Counter(e.get("how") for e in shots if e.get("how"))
        if sum(how.values()) >= MIN_PATTERN:
            facts.append({"k": "shotHow", "parts": _parts(how), "of": sum(how.values())})
        zones = Counter(e.get("zone") for e in shots if e.get("zone"))
        if zones:
            # Made of the shots whose result was seen; a shot whose result was
            # not seen is taken, never missed, and is counted on its own.
            parts = []
            for z, _k in zones.most_common(3):
                inz = [e for e in shots if e.get("zone") == z]
                known = [e for e in inz if e.get("res") in ("made", "missed")]
                part = [z, sum(1 for e in known if e["res"] == "made"), len(known)]
                if len(inz) > len(known):
                    part.append(len(inz) - len(known))
                parts.append(part)
            facts.append({"k": "shotZones", "parts": parts})
        all_threes = [e for e in shots if (e.get("zone") or "").endswith("3")]
        threes = [e for e in all_threes if e.get("res") in ("made", "missed")]
        if len(threes) >= MIN_PATTERN:
            facts.append({"k": "threes", "made": sum(e["res"] == "made" for e in threes), "of": len(threes),
                          **_unseen(all_threes)})

    pnr = by.get("pnr", [])
    handler = Counter(e.get("read") for e in pnr if e.get("role") == "handler" and e.get("read"))
    if sum(handler.values()) >= 2:
        facts.append({"k": "pnrHandler", "parts": _parts(handler), "of": sum(handler.values())})
    screener = Counter(e.get("act") for e in pnr if e.get("role") == "screener" and e.get("act"))
    if sum(screener.values()) >= 2:
        facts.append({"k": "pnrScreener", "parts": _parts(screener), "of": sum(screener.values())})

    post = by.get("post", [])
    if len(post) >= 2:
        facts.append({"k": "post", "count": len(post),
                      "shoulders": _parts(Counter(e.get("dir") for e in post if e.get("dir"))),
                      "parts": _parts(Counter(e.get("end") for e in post if e.get("end")))})

    # Running the floor, said the way a coach says it: when the player runs
    # and when not ("runs hard after turnovers, jogs back after makes"), not
    # as a count. The counts still decide it; they are just not the sentence.
    trans = [e for e in by.get("transition", []) if e.get("effort")]
    said_when = False
    for way in ("offense", "defense"):
        for after in ("turnover", "steal", "rebound", "miss", "made"):
            sub = [e for e in trans if e.get("way") == way and e.get("after") == after]
            if len(sub) < 2:
                continue
            sprint = sum(e["effort"] == "sprint" for e in sub) / len(sub)
            if sprint >= 0.7 or sprint <= 1 - LEAN:
                facts.append({"k": "runAfter", "way": way, "after": after,
                              "effort": "sprint" if sprint >= 0.7 else "jog"})
                said_when = True
    if not said_when and len(trans) >= 2:
        sprint = sum(e["effort"] == "sprint" for e in trans) / len(trans)
        facts.append({"k": "runHard" if sprint >= 0.7 else "runJog" if sprint <= 1 - LEAN else "runSometimes"})
    back = [e for e in trans if e.get("way") == "defense" and e.get("match") in ("yes", "no")]
    if len(back) >= 2:
        miss = sum(e["match"] == "no" for e in back) / len(back)
        if miss >= LEAN:
            facts.append({"k": "transMatch", "match": "no"})
        elif miss <= 1 - 0.7:
            facts.append({"k": "transMatch", "match": "yes"})

    off = by.get("off_ball", [])
    acts = Counter(e.get("act") for e in off if e.get("act"))
    cuts = [e for e in off if e.get("act") == "cut"]
    if len(cuts) >= 2:
        facts.append({"k": "cuts", "count": len(cuts),
                      "scored": sum(1 for e in cuts if e.get("res") == "scored"),
                      "open": sum(1 for e in cuts if e.get("res") == "open"), "ex": _ex(cuts)})
    moving = acts.get("cut", 0) + acts.get("relocate", 0) + acts.get("screen", 0)
    if acts.get("stand", 0) >= 2:
        facts.append({"k": "stagnantOff", "count": acts["stand"], "moving": moving,
                      "ex": _ex([e for e in off if e.get("act") == "stand"])})
    elif moving >= MIN_PATTERN:
        facts.append({"k": "movesWell", "count": moving})

    d = Counter(e.get("act") for e in by.get("defense", []) if e.get("act"))
    dparts = [[a, k] for a, k in d.most_common() if a != "ball_watch" and k >= 2]
    if dparts:
        facts.append({"k": "defense", "parts": dparts})
    if d.get("ball_watch", 0) >= 2:
        facts.append({"k": "stagnantDef", "count": d["ball_watch"],
                      "ex": _ex([e for e in by.get("defense", []) if e.get("act") == "ball_watch"])})
    return facts


# English, for report prompts. The app has its own copy of these in every
# language (teamGrade.tend.* and teamGrade.tendWord.*).
WORDS = {
    "rim": "all the way to the rim", "pull_up": "pull-up", "floater": "floater", "kick": "kicks out",
    "stopped": "stopped", "catch": "catch-and-shoot", "dribble": "off the dribble", "paint": "paint",
    "mid": "mid-range", "corner3": "corner 3", "wing3": "wing 3", "top3": "top 3",
    "use": "uses the screen", "reject": "rejects it", "split": "splits it", "pass": "passes out",
    "shoot": "shoots off it", "roll": "rolls", "pop": "pops", "slip": "slips",
    "shot": "shoots", "turnover": "turns it over",
    "pressure": "pressures the ball", "gamble": "gambles for steals", "late_closeout": "late closeouts",
    "good_closeout": "good closeouts", "help": "helps", "beaten": "beaten off the dribble",
    "foul": "fouls", "steal": "steals", "block": "blocks",
}
ZONE_WORDS = {**WORDS, "rim": "at the rim"}
AFTER_WORDS = {"turnover": "a turnover", "steal": "a steal", "rebound": "a defensive rebound",
               "miss": "a missed shot", "made": "a made basket"}


def _join(parts, words=WORDS) -> str:
    return ", ".join(f"{words.get(w, w)} {c}" for w, c in parts)


def _unseen(evs: list[dict]) -> dict:
    """How many of these were taken with the result not seen, if any."""
    n = sum(1 for e in evs if not e.get("res"))
    return {"unseen": n} if n else {}


def _unseen_words(f: dict) -> str:
    n = f.get("unseen") or 0
    return f" (+{n} more, result not seen)" if n else ""


def english(f: dict) -> str:
    """One fact as a line of a report prompt."""
    k = f["k"]
    side = lambda d: "right" if d == "R" else "left"  # noqa: E731
    ex = f" (e.g. {', '.join(f['ex'])})" if f.get("ex") else ""
    if k == "driveDir":
        return f"Drives {side(f['dir'])} {f['count']} of {f['of']}{ex}"
    if k == "driveBoth":
        return f"Drives both ways (right {f['right']}, left {f['left']})"
    if k == "driveEnds":
        return f"Drives end: {_join(f['parts'])} of {f['of']}"
    if k == "goingDir":
        return f"Going {side(f['dir'])}: {WORDS[f['end']]} {f['count']} of {f['of']}"
    if k == "rimFinish" and f.get("unseen"):
        return english({**f, "unseen": 0}) + _unseen_words(f)
    if k == "rimFinish":
        return f"Finishing at the rim: {f['made']} of {f['of']}"
    if k == "shotHow":
        return f"Shots: {_join(f['parts'])} of {f['of']}"
    if k == "shotZones":
        def zone(p):
            z, m, a = p[0], p[1], p[2]
            unseen = p[3] if len(p) > 3 else 0
            seen = f"{m}/{a}" if a else ""
            more = f"{unseen} result not seen" if unseen else ""
            return f"{ZONE_WORDS[z]} " + (f"{seen} (+{more})" if seen and more else seen or f"({more})")
        return "Shoots from: " + ", ".join(zone(p) for p in f["parts"])
    if k == "threes":
        return f"Threes: {f['made']} of {f['of']}" + _unseen_words(f)
    if k == "pnrHandler":
        return f"Ball screens as the handler: {_join(f['parts'])} of {f['of']}"
    if k == "pnrScreener":
        return f"Ball screens as the screener: {_join(f['parts'])} of {f['of']}"
    if k == "post":
        sh = ", ".join(f"{side(d)} shoulder {c}" for d, c in f["shoulders"])
        return f"Post-ups ({f['count']}): " + "; ".join(x for x in (
            f"turns over the {sh}" if sh else "", _join(f["parts"])) if x)
    if k == "runHard":
        return "Runs the floor hard"
    if k == "runJog":
        return "Does not run the floor"
    if k == "runSometimes":
        return "Runs the floor some of the time"
    if k == "runAfter":
        after = AFTER_WORDS[f["after"]]
        if f["way"] == "offense":
            return (f"Runs the floor hard after {after}" if f["effort"] == "sprint"
                    else f"Does not run the floor after {after}")
        return (f"Gets back hard on defense after {after}" if f["effort"] == "sprint"
                else f"Does not get back on defense after {after}")
    if k == "transMatch":
        return ("Does not match up in transition defense" if f["match"] == "no"
                else "Matches up in transition defense")
    if k == "cuts":
        return (f"Cuts: {f['count']}" + (f", scored {f['scored']}" if f["scored"] else "")
                + (f", got open {f['open']}" if f["open"] else "") + ex)
    if k == "stagnantOff":
        return (f"Stagnant on offense: standing and watching {f['count']} times"
                + (f" (moving without the ball {f['moving']})" if f["moving"] else "") + ex)
    if k == "movesWell":
        return f"Moves well without the ball ({f['count']} cuts, relocations and screens)"
    if k == "defense":
        return "Defense: " + _join(f["parts"])
    if k == "stagnantDef":
        return f"Stagnant on defense: loses their player watching the ball {f['count']} times{ex}"
    return ""


def tendencies(events: list[dict], rosters: dict[str, dict[str, str]] | None = None) -> list[dict]:
    """Per player: who, how much the film showed, and what it adds up to.

    `rosters` is {team name: {jersey: player name}}; teams are matched loosely
    ("SEED Academy" / "seed academy").
    """
    names = {norm(t): r for t, r in (rosters or {}).items()}
    grouped: dict[tuple, list] = defaultdict(list)
    for e in events:
        grouped[(e["team"], e["no"])].append(e)
    out = []
    for (team, no), evs in grouped.items():
        facts = _facts(evs) if len(evs) >= MIN_EVENTS else []
        out.append({"team": team, "jersey": no, "name": names.get(norm(team), {}).get(no),
                    "events": len(evs), "facts": facts, "lines": [english(f) for f in facts]})
    out.sort(key=lambda p: (norm(p["team"]), -p["events"]))
    return out


def render(players: list[dict], heading: str = "PLAYER TENDENCIES FROM FILM") -> str:
    """The block a report prompt is given."""
    shown = [p for p in players if p["lines"]]
    if not shown:
        return ""
    out = [f"\n\n{heading} (counted from individual actions logged in the film — each "
           "figure is how many times it was seen; film timestamps in brackets):"]
    for team in dict.fromkeys(p["team"] for p in players):
        team_players = [p for p in shown if p["team"] == team]
        thin = [p for p in players if p["team"] == team and not p["lines"]]
        if not team_players and not thin:
            continue
        out.append(f"\n{team}:")
        for p in team_players:
            who = f"#{p['jersey']}" + (f" {p['name']}" if p["name"] else "")
            out.append(f"  {who} ({p['events']} actions seen): " + "; ".join(p["lines"]))
        if thin:
            out.append("  Seen too little to call: "
                       + ", ".join(f"#{p['jersey']}" + (f" {p['name']}" if p["name"] else "") for p in thin))
    return "\n".join(out)


REPORT_DIRECTIVE = (
    "\n\nInclude a PLAYER TENDENCIES section: for each key player on both teams, what they "
    "like to do — which way they go, whether they pull up or get all the way to the rim, "
    "where they shoot from, how they use ball screens, whether they run the floor, move "
    "without the ball, cut, or go stagnant on offense or defense — using ONLY the counts in "
    "PLAYER TENDENCIES FROM FILM above, and quoting them (e.g. 'drives right 7 of 9'). Name "
    "a player by jersey and name. Say what it means for the game plan (how to guard the player, "
    "or how the player can be used). Never describe a tendency the counts do not show; a player "
    "listed as seen too little is said to be so."
)


def player_block(events: list[dict], name: str, jersey: str, several_films: bool = False,
                 already_theirs: bool = False) -> str:
    """A player report's tendencies: one player, counted from their film.

    The log was asked for this player only, but anything logged for someone
    else is dropped rather than trusted. Across several films a timestamp
    points nowhere, so none are given.
    """
    # A highlight tape's events were matched to the player clip by clip
    # (video_vision/identify.py), under whichever number they wore there.
    mine = list(events) if already_theirs else [e for e in events if str(e.get("no")) == str(jersey)]
    who = (f"#{jersey} {name}" if jersey else name).strip()
    facts = _facts(mine) if len(mine) >= MIN_EVENTS else []
    if several_films:
        for f in facts:
            f.pop("ex", None)
    if not facts:
        return (f"\n\nPLAYER TENDENCIES FROM FILM: the film showed too little of {who} to count "
                f"tendencies ({len(mine)} actions logged).\n\nInclude a PLAYER TENDENCIES section that "
                "says the film showed too little of this player to call tendencies — do not "
                "describe any.")
    lines = "\n".join(f"  - {english(f)}" for f in facts)
    return (f"\n\nPLAYER TENDENCIES FROM FILM — {who} ({len(mine)} actions logged; each figure is "
            f"how many times it was seen):\n{lines}\n\nInclude a PLAYER TENDENCIES section: what "
            "this player likes to do — which way they go, whether they pull up or get all the way "
            "to the rim, where they shoot from, how they use ball screens, whether and when they "
            "run the floor, move without the ball, cut, or go stagnant on offense or defense — "
            "using ONLY these counts and quoting them (except running the floor, which is said "
            "without a count). Say what each means for coaching or guarding this player. Never "
            "describe a tendency these counts do not show.")


# ── Rosters: jersey -> name for the teams on screen ──────────────────────────

def _team_roster(db: Session, team_id: int | None) -> dict[str, str]:
    if not team_id:
        return {}
    return {str(p.jersey_number).strip().lstrip("#"): p.name
            for p in db.query(models.Player).filter_by(team_id=team_id).all()
            if p.jersey_number and str(p.jersey_number).strip()}


def _opponent_roster(db: Session, coach_id: int, opponent: str) -> dict[str, str]:
    out = {}
    for p in db.query(models.OpponentPlayer).filter_by(coach_id=coach_id).all():
        if norm(p.opponent_name) == norm(opponent) and p.jersey_number:
            out[str(p.jersey_number).strip().lstrip("#")] = p.player_name
    # A team the coach built in Roster under that name counts too.
    for t in db.query(models.Team).filter_by(coach_id=coach_id).all():
        if norm(t.name) == norm(opponent):
            out = {**_team_roster(db, t.id), **out}
    return out


def for_game(db: Session, game: models.GameSession, clips: list | None = None) -> list[dict]:
    """Tendencies from the films of this tracked game (all linked ones, or `clips`)."""
    if clips is None:
        clips = db.query(models.GameReportClip).filter_by(game_id=game.id).all()
    events = clip_events(db, clips)
    if not events:
        return []
    team = db.get(models.Team, game.team_id) if game.team_id else None
    rosters = {game.opponent_name: _opponent_roster(db, game.coach_id, game.opponent_name)}
    if team:
        rosters[team.name] = _team_roster(db, team.id)
    return tendencies(events, rosters)


def for_packet(db: Session, gr: models.GameReport) -> list[dict]:
    """Tendencies from every film in a film packet."""
    events = clip_events(db, list(gr.clips))
    if not events:
        return []
    rosters = {}
    for team in (gr.my_team, gr.opponent_team):
        if team:
            rosters[team.name] = _team_roster(db, team.id)
    for t in {e["team"] for e in events}:
        if norm(t) not in {norm(k) for k in rosters}:
            rosters[t] = _opponent_roster(db, gr.coach_id, t)
    return tendencies(events, rosters)


def for_opponent(db: Session, coach_id: int, opponent: str) -> list[dict]:
    """One team's players across every film this coach has of them."""
    clips = (db.query(models.GameReportClip)
             .join(models.GameReport, models.GameReport.id == models.GameReportClip.game_report_id)
             .filter(models.GameReport.coach_id == coach_id,
                     models.GameReportClip.player_events.is_(True)).all())
    events = [e for e in clip_events(db, clips) if norm(e["team"]) == norm(opponent)]
    if not events:
        return []
    players = tendencies(events, {opponent: _opponent_roster(db, coach_id, opponent)})
    # Across several games a film timestamp points nowhere: which game's 12:34?
    for p in players:
        for f in p["facts"]:
            f.pop("ex", None)
        p["lines"] = [english(f) for f in p["facts"]]
    games = defaultdict(set)
    for e in events:
        games[e["no"]].add(e["clip"])
    for p in players:
        p["films"] = len(games[p["jersey"]])
    return players
