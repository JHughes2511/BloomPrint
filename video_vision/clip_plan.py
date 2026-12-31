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

import cv2
import numpy as np

# Films up to this long are read clip by clip; longer ones are game film.
MAX_SECONDS = 600
# Frames per film. Two a second on a three-minute tape of short clips.
BUDGET = 400
# Kept off each cut: the scan that finds cuts steps half a second at a time.
EDGE = 0.3
# Frames of the previous piece carried into the next when a clip is split.
OVERLAP = 4


# A cut is a jump between two back-to-back frames, against the frames around it,
# that does not go away when the two are lined up.
#
# The motion pre-scan compares frames half a second apart, and on phone film
# from the stands that is mostly the camera panning after the ball: on one
# three-minute film its typical difference was 16, so the cut bar (five times
# that) sat at 80 and not one of some twenty edits reached it. Between two
# adjacent frames a pan is a small change and an edit is a jump.
#
# A hand-held camera also jerks, and a jerk is a jump between adjacent frames
# too. But after a jerk the picture is the same scene moved over: shifted back
# into line, the difference all but goes. On that film every jerk fell to 8.9
# or less once aligned and every edit stayed at 10.3 or more, and the colour mix
# of the frame (which a jerk barely changes) settles the close ones.
CUT_RATIO = 6.0          # times the median difference within half a second either side
CUT_MIN = 15.0           # and at least this, so a near-still shot is not chopped up
ALIGNED_SURE = 12.0      # still this different when lined up: a cut
ALIGNED_MAYBE = 9.5      # this different, and the colour mix changed too: a cut
HIST_MAYBE = 0.17
MIN_CLIP = 1.5           # seconds; a shorter piece joins the one before


def _aligned_diff(a: np.ndarray, b: np.ndarray, mx: int = 16, my: int = 6) -> float:
    """Smallest mean difference between two frames over small shifts."""
    h, w = a.shape
    best = float("inf")
    for dy in range(-my, my + 1):
        for dx in range(-mx, mx + 1):
            A = a[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)]
            B = b[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
            best = min(best, float(np.mean(np.abs(A - B))))
    return best


def _is_cut(prev_bgr: np.ndarray, cur_bgr: np.ndarray) -> bool:
    """A jump that survives lining the two frames up (see above)."""
    def g(x):
        return cv2.GaussianBlur(cv2.cvtColor(x, cv2.COLOR_BGR2GRAY), (5, 5), 0).astype(np.float32)

    def hist(x):
        hsv = cv2.cvtColor(x, cv2.COLOR_BGR2HSV)
        h = cv2.calcHist([hsv], [0, 1], None, [30, 32], [0, 180, 0, 256])
        cv2.normalize(h, h)
        return h

    al = _aligned_diff(g(prev_bgr), g(cur_bgr))
    if al >= ALIGNED_SURE:
        return True
    if al >= ALIGNED_MAYBE:
        return cv2.compareHist(hist(prev_bgr), hist(cur_bgr), cv2.HISTCMP_BHATTACHARYYA) >= HIST_MAYBE
    return False


def scan(video_path: str, on_progress=None, on_frame=None) -> dict:
    """One pass through every frame of a short film: its length, the motion
    profile the samplers use (a score every half second), and the cuts.

    Read straight through, not seeking: every frame has to be looked at, and a
    straight read is the cheap way to do that. Times are each frame's own
    timestamp, not its number over the frame rate: phone film has a variable
    frame rate, and on one three-minute film counting frames put an edit at
    10.6s that was really at 12.5s.

    `on_frame(t, frame)` sees every frame on the way past (the player tracker
    finds people this way, without reading the film a second time).
    """
    from collections import deque
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    k = max(int(round(fps * 0.5)), 3)
    # The last 2k+2 frames: (time, adjacent difference, small colour frame).
    buf: deque = deque(maxlen=2 * k + 2)
    adj_all: list[float] = []
    scores: list[list[float]] = []
    cuts: list[float] = []
    prev = None
    last_sample = None
    next_sample = 0.0
    i = 0
    last_pct = -1
    t = 0.0

    def decide(j_in_buf: int):
        # Frame j is judged once k frames after it have been read.
        tj, dj, fj = buf[j_in_buf]
        if dj < CUT_MIN or j_in_buf == 0:
            return
        around = [x[1] for n, x in enumerate(buf) if n != j_in_buf and n > 0]
        base = float(np.median(around)) if around else 0.0
        if dj < CUT_RATIO * max(base, 0.5):
            return
        if cuts and tj - cuts[-1] < MIN_CLIP:
            return
        if _is_cut(buf[j_in_buf - 1][2], fj):
            cuts.append(round(tj, 2))

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            ms = cap.get(cv2.CAP_PROP_POS_MSEC)
            t = ms / 1000.0 if ms and ms > 0 else i / fps
            if on_frame:
                on_frame(t, frame)
            col = cv2.resize(frame, (128, 72), interpolation=cv2.INTER_AREA)
            small = cv2.cvtColor(cv2.resize(col, (64, 36), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
            d = 0.0 if prev is None else float(np.mean(cv2.absdiff(small, prev)))
            prev = small
            adj_all.append(d)
            buf.append((t, d, col))
            if len(buf) == buf.maxlen:
                decide(k + 1)
            if t + 1e-9 >= next_sample:
                s48 = cv2.resize(small, (48, 48))
                scores.append([round(t, 2), 0.0 if last_sample is None
                               else float(np.mean(cv2.absdiff(s48, last_sample)))])
                last_sample = s48
                next_sample = t + 0.5
            i += 1
            if on_progress and total:
                pct = int(i * 100 / total)
                if pct != last_pct:
                    last_pct = pct
                    try:
                        on_progress(min(pct, 100))
                    except Exception:
                        pass
        # The last k frames never had k frames after them.
        for n in range(max(k + 2, 1), len(buf)):
            decide(n)
    finally:
        cap.release()
    duration = t if i else 0.0
    return {"duration": duration, "scores": scores, "cuts": cuts}


def bounds(profile: dict) -> list[tuple[float, float]]:
    """The clips of a film as (start, end), from a scan (with "cuts") or, for a
    profile from the older half-second pre-scan, from its motion scores."""
    duration = float(profile.get("duration") or 0.0)
    if duration <= 0:
        return []
    if "cuts" not in profile:
        from .identify import clip_bounds
        return clip_bounds(duration, [(float(t), float(v)) for t, v in profile.get("scores") or []])
    edges = [0.0] + [float(c) for c in profile["cuts"] if MIN_CLIP <= float(c) <= duration - MIN_CLIP]
    edges.append(duration)
    return [(round(edges[n], 2), round(edges[n + 1], 2)) for n in range(len(edges) - 1)]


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
