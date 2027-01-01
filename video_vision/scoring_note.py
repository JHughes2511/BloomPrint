"""What a player report may say about scoring, given what the film showed.

A report that says a player did not score is a claim about the whole film. It
is only true when the player was found in every clip and every shot they took
was seen to miss. Anything less is "could not confirm", and the report has to
say so and why, instead of turning what was not seen into a zero.
"""

from .shot_check import is_shot


def found_in(events: list[dict]) -> set:
    """Clips where the player's number was read (a "seen" marker or an action
    marked read), from events tagged with "_clip". With no marks at all, any
    clip the player was logged in."""
    marked = any(e.get("ev") == "seen" or e.get("id") for e in events)
    return {e["_clip"] for e in events if e.get("_clip") is not None
            and (not marked or e.get("ev") == "seen" or e.get("id") in ("read", "marked"))}


def counts(events: list[dict]) -> dict:
    shots = [e for e in events if is_shot(e)]
    return {
        "shots": len(shots),
        "made": sum(1 for e in shots if e.get("res") == "made"),
        "missed": sum(1 for e in shots if e.get("res") == "missed"),
        "fouled": sum(1 for e in shots if e.get("res") == "foul"),
        "unseen": sum(1 for e in shots if not e.get("res")),
    }


def note(events: list[dict], total_clips: int, found: set, who: str,
         tagged_made: list[int] | None = None) -> str:
    """The block added to the report prompt. `tagged_made` are clips the
    film's own tags call a make by the player (tags.py)."""
    c = counts(events)
    nfound = len(found)
    missing = max(total_clips - nfound, 0)
    lines = [
        f"\n\nFILM COVERAGE: this film is {total_clips} clip(s); {who} was found (number read) in "
        f"{nfound} of them" + (f", and could not be found in {missing}" if missing else "") + ".",
        f"SHOTS BY {who} IN THE CLIPS WHERE THEY WERE FOUND: {c['shots']} taken — {c['made']} made, "
        f"{c['missed']} missed" + (f", {c['fouled']} fouled" if c["fouled"] else "")
        + (f", {c['unseen']} with the result not seen" if c["unseen"] else "") + ".",
        "Say in one line near the top how many clips the film had and in how many the player was "
        "found" + (", and that the rest are not in this report" if missing else "") + ".",
    ]
    if tagged_made and c["made"] < len(tagged_made):
        lines.append(
            f"SCORING: the film's tags call {len(tagged_made)} clip(s) a make by {who} (clip(s) "
            + ", ".join(str(n) for n in tagged_made) + f"); the film reading confirmed {c['made']}. "
            f"Do NOT write that {who} did not score. Report the tagged makes, and say which could "
            "not be confirmed on the film.")
    elif c["made"]:
        lines.append(f"SCORING: {who} made {c['made']} shot(s) on this film. Say so with that number.")
    elif c["shots"] == 0:
        lines.append(
            f"SCORING: no shot by {who} was seen. Do NOT write that they did not score or had no "
            "made baskets: say no shot attempts were seen in the clips where they were found"
            + (" and that they could not be found in every clip" if missing else "") + ".")
    elif missing or c["unseen"] or c["fouled"]:
        why = []
        if c["fouled"]:
            why.append(f"they were fouled on {c['fouled']} shot(s), and free throws are not counted here")
        if c["unseen"]:
            why.append(f"the result of {c['unseen']} shot(s) could not be seen")
        if missing:
            why.append(f"they could not be found in {missing} clip(s)")
        lines.append(
            f"SCORING: no make was confirmed, but {' and '.join(why)}. Do NOT write that {who} did "
            "not score or had no made baskets: say their scoring could not be confirmed from this "
            "film, and why.")
    else:
        lines.append(
            f"SCORING: {who} was found in every clip and all {c['missed']} shot(s) they took were "
            "seen to miss. You may say they did not make a shot on this film; say how many they took "
            "and that free throws are not counted.")
    lines.append("Never state or imply a scoring total these counts do not show.")
    return "\n".join(lines)
