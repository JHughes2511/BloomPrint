"""Short player film, read clip by clip.

A player eval is usually a few minutes of film, often several clips cut
together. The game-film sampler is wrong for that: it spends a third of a
three-minute film on the last minute (to read a final scoreboard a clip does
not have), picks the rest by motion (which on cut film is mostly the cuts), and
then splits the frames every forty, wherever that lands, so a shot can be in
one segment and its result in the next.

Here each clip is sampled on its own, evenly and densely, and segments are
whole clips. A clip too long for one segment is split with a few frames carried
over, so the start of a play is never only in the segment before.
"""

# Films up to this long are read clip by clip; longer ones are game film.
MAX_SECONDS = 600
# Frames per film. Two a second on a three-minute tape of short clips.
BUDGET = 400
# Kept off each cut: the scan that finds cuts steps half a second at a time.
EDGE = 0.3
# Frames of the previous piece carried into the next when a clip is split.
OVERLAP = 4


def _rate(length: float) -> float:
    """Frames a second for a clip of this length."""
    if length <= 30:
        return 2.0
    if length <= 90:
        return 1.5
    return 1.0


def stamps_for(clips: list[tuple[float, float]], budget: int = BUDGET) -> list[float]:
    """Timestamps across every clip, spaced evenly inside each one."""
    if not clips:
        return []
    want = [max(2, int(round(max(e - s - 2 * EDGE, 0) * _rate(e - s))) + 1) for s, e in clips]
    total = sum(want)
    scale = min(1.0, budget / total) if total else 1.0
    out: list[float] = []
    for (s, e), n in zip(clips, want):
        n = max(2, int(n * scale))
        a, b = s + EDGE, e - EDGE
        if b <= a:
            out.append(round((s + e) / 2, 2))
            continue
        step = (b - a) / (n - 1)
        out += [round(a + k * step, 2) for k in range(n)]
    if len(out) > budget:              # many tiny clips: two each is still too many
        step = len(out) / budget
        out = [out[int(k * step)] for k in range(budget)]
    return out


def _fmt(ts: float) -> str:
    ts = max(int(round(ts)), 0)
    return f"{ts // 60:02d}:{ts % 60:02d}"


def segments(films: list[tuple[list, list[tuple[float, float]] | None]], chunk: int,
             overlap: int = OVERLAP) -> list[dict]:
    """The segments to read, in order.

    `films` is one (frames, clips) per film, already on the shared timeline:
    frames are (ts, jpeg) and clips (start, end), or None for a film that was
    sampled as game film (it is cut every `chunk` frames, as before). Clips are
    numbered across all films.

    Each segment is {"frames", "clips": [(n, start, end)], "fresh_from", "marks"}:
    `fresh_from` is where its own frames start when the first few were carried
    over from the piece before (None otherwise), and `marks` is {frame index:
    label} for the first frame of each clip.
    """
    out: list[dict] = []
    n = 0
    for frames, clips in films:
        if not frames:
            continue
        if not clips:
            for k in range(0, len(frames), chunk):
                out.append({"frames": frames[k:k + chunk], "clips": [], "fresh_from": None, "marks": {}})
            continue
        # Each frame to its clip. Sampled inside the clip, so the bounds are clear.
        per_clip: list[tuple[int, float, float, list]] = []
        for s, e in clips:
            n += 1
            last = (s, e) == clips[-1]
            mine = [f for f in frames if s <= f[0] < e or (last and f[0] == e)]
            if mine:
                per_clip.append((n, s, e, mine))
        cur: dict = {"frames": [], "clips": [], "fresh_from": None, "marks": {}}

        def flush():
            if cur["frames"]:
                out.append(dict(cur))
            cur.update(frames=[], clips=[], fresh_from=None, marks={})

        for num, s, e, mine in per_clip:
            label = f"CLIP {num} ({_fmt(s)}–{_fmt(e)})"
            if len(mine) > chunk:
                flush()
                k = 0                      # first frame this piece is the first to see
                while k < len(mine):
                    start = max(k - overlap, 0) if k else 0
                    end = start + chunk
                    out.append({"frames": mine[start:end], "clips": [(num, s, e)],
                                "fresh_from": mine[k][0] if k else None,
                                "marks": {0: label + (" continued" if k else "")}})
                    k = end
                continue
            if len(cur["frames"]) + len(mine) > chunk:
                flush()
            cur["marks"] = {**cur["marks"], len(cur["frames"]): label}
            cur["frames"] = cur["frames"] + mine
            cur["clips"] = cur["clips"] + [(num, s, e)]
        flush()
    return out


def segment_note(seg: dict, total_clips: int) -> str:
    """What a segment is told about the clips in it."""
    clips = seg.get("clips") or []
    if not clips:
        return ""
    nums = [c[0] for c in clips]
    which = f"clip {nums[0]}" if len(nums) == 1 else f"clips {nums[0]}–{nums[-1]}"
    txt = (f" This film is {total_clips} clip(s) cut together, and this segment is {which}. "
           "A label like CLIP 3 marks where a clip starts. A cut is not continuous play: never "
           "join the end of one clip to the start of the next, and read each clip as its own "
           "possession or sequence.")
    if seg.get("fresh_from") is not None:
        txt += (f" The first frames, before ({_fmt(seg['fresh_from'])}), were read by the segment "
                "before; they are here only so you can see how the play started. Log nothing "
                f"from before ({_fmt(seg['fresh_from'])}).")
    return txt
