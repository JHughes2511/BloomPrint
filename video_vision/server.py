"""BloomPrint Video Vision MCP Server.

Exposes tools for extracting and analyzing video frames via Claude's vision API,
transcribing audio via Deepgram, and basketball-specific analysis via the
Basketball Intelligence Model (BIM).
"""

import base64
import os
import time
import pathlib
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import anthropic
import cv2
import numpy as np
from PIL import Image

# The MCP surface is OPTIONAL.
#
# This module is two things: the analysis itself, which the API calls directly,
# and a thin MCP server that exposes the same functions to an MCP client. Only
# the second needs the mcp package — but importing it at the top made the whole
# module unimportable when the installed mcp exposes a different Server API, and
# the coach saw "'Server' object has no attribute 'list_tools'" the moment they
# analyzed a film. The API must not be able to fail on a dependency it does not
# use, so the MCP pieces degrade to no-ops instead.
try:                                                   # pragma: no cover
    import mcp.server.stdio                            # noqa: F401
    import mcp.types as types
    from mcp.server import Server

    app = Server("video-vision")
    _MCP_ERROR: Exception | None = None
    if not hasattr(app, "list_tools") or not hasattr(app, "call_tool"):
        raise AttributeError("installed mcp Server has no list_tools/call_tool")
except Exception as _exc:                              # pragma: no cover
    _MCP_ERROR = _exc

    class _TextContent:
        """Stands in for mcp.types.TextContent — the analysis returns these."""

        def __init__(self, type: str = "text", text: str = "") -> None:
            self.type, self.text = type, text

    class _Types:
        TextContent = _TextContent
        Tool = dict

    types = _Types()                                   # type: ignore[assignment]

    class _NoServer:
        """Accepts the decorators and registers nothing."""

        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        def list_tools(self):
            return lambda fn: fn

        def call_tool(self):
            return lambda fn: fn

    app = _NoServer("video-vision")                    # type: ignore[assignment]

from .bim import build_prompt, OUTPUT_TYPES, COACH_WEIGHTS, COMPETITION_LEVELS
from api.ai_models import OPUS, text_of
from api import speech

_anthropic_client: anthropic.Anthropic | None = None


def _client() -> anthropic.Anthropic:
    global _anthropic_client
    if _anthropic_client is None:
        _anthropic_client = anthropic.Anthropic()
    return _anthropic_client


def _writing_hook(progress):
    """Turn a job's progress callback into the one `_long_answer` wants.

    Reported as a percentage, the same as the pre-scan — a word count is a
    number the coach has no yardstick for ("is 1,200 nearly done?").

    There is no true total to divide by: the report ends when it ends. The first
    attempt at this saturated from the very first word, which put 90% at 3,600
    words and then needed another 450 to reach 91 — so the number sat still for
    the whole tail of a long report and looked stuck. It climbs steadily to 90%
    across a full-length report instead, and only then eases off, so a report
    that runs long keeps moving rather than parking.

    The shape of this code is a wire format, and the app that reads it is a
    browser tab that may have been loaded before this deploy. A heartbeat was
    briefly appended here as a third field, and the already-loaded app — which
    only knew two — fell through to printing the raw "job:writing:90:28" at a
    coach. Anything added here has to be readable by the version already out
    there, so the percentage alone it stays: it moves at least every few
    seconds, which is the same liveness signal the heartbeat was for.
    """
    if not progress:
        return None

    FULL = 3000   # words in a full report; most finish around here
    TAIL = 300    # words per point beyond that — a tick every few seconds

    def report(words: int) -> None:
        if words <= FULL:
            pct = round(90 * words / FULL)
        else:
            # Past a full report we are guessing, so move at a fixed, visible
            # rate rather than an ever-slowing one. Holding at 99 for the last
            # of a very long report is a far smaller lie than sitting on 90 for
            # all of it.
            pct = min(99, 90 + (words - FULL) // TAIL)
        try:
            progress(1, 1, f"job:writing:{pct}")
        except Exception:
            pass

    return report


def _long_answer(messages: list[dict], max_tokens: int, on_words=None) -> str:
    """One long completion, streamed.

    A non-streaming request carries a ten-minute ceiling: the SDK abandons it at
    600s and silently retries twice, so a synthesis that ran long showed the
    same frozen progress label for half an hour and then failed — after paying
    for the work three times. Writing a full game report from thirty segments
    of notes is exactly the call that runs long. Streaming has no such ceiling.

    It also makes the phase visible. The old code sent "job:synthesizing" once
    and then said nothing for however long the report took, which is
    indistinguishable from a dead process — to the coach watching it, and to
    the client's stall detector, which gives up after 25 minutes of a progress
    label that has not changed. `on_words` is called as the text arrives, so
    the last phase of a long film reports itself like every other phase.
    """
    out: list[str] = []
    words = 0
    told = 0
    # A ceiling on SILENCE, not on the call: each read may wait this long, so a
    # report that legitimately takes half an hour is fine, while a connection
    # that dies mid-stream raises instead of holding the job open forever with
    # a progress bar that will never move again.
    with _client().messages.stream(model=OPUS, max_tokens=max_tokens, messages=messages,
                                   timeout=300.0) as stream:
        for chunk in stream.text_stream:
            out.append(chunk)
            if on_words is None:
                continue
            words += chunk.count(" ")
            # Every ~100 words, not every token: this writes a database row.
            if words - told >= 100:
                told = words
                try:
                    on_words(words)
                except Exception:
                    pass
    return "".join(out)




# A segment that fails gets another go before it is written off. A film's worth
# of segment calls runs for the best part of an hour, so a rate limit or a
# dropped connection somewhere in the middle is ordinary, not exceptional.
SEGMENT_TRIES = 3
SEGMENT_BACKOFF = 4.0   # seconds, doubled each retry

# The most model calls one film may ever cost, counting retries. A film is
# already bounded — TOTAL_CAP frames in chunks of CHUNK — but "bounded by the
# shape of the code" is not the same as "cannot run away", and the thing being
# spent here is the coach's money. Whatever goes wrong, a single analysis stops
# at a number that can be reasoned about instead of finding out afterwards.
MAX_CALLS_PER_FILM = 60


def _preflight() -> None:
    """One trivial call before any expensive one.

    A film analysis is twenty-odd Opus calls carrying forty images each. If the
    account cannot pay, or the key is wrong, every one of them is refused — and
    the coach finds out at the end, after the film has been read and the work
    queued. Asking first costs a single token and turns "it ran for ten minutes
    and failed" into "it stopped immediately, and here is why".

    Only a permanent problem stops the run. A rate limit or a blip here means
    nothing about the next twenty minutes, and the real work has its own
    retries.
    """
    try:
        _client().messages.create(model=OPUS, max_tokens=1,
                                  messages=[{"role": "user", "content": "ok"}])
    except Exception as exc:
        if _permanent(exc):
            raise RuntimeError(f"The film could not be analyzed: {exc}") from exc


def _permanent(exc: Exception) -> bool:
    """Is this a failure that trying again cannot fix?

    A rate limit or a dropped connection clears on its own; an exhausted
    credit balance, a bad key or a revoked permission does not. Treating them
    alike meant a billing problem was retried three times per segment across
    twenty segments — sixty doomed calls and minutes of backoff — before the
    coach was told the one thing they needed to know.
    """
    code = getattr(exc, "status_code", None)
    if code in (400, 401, 403, 404):
        return True
    text = str(exc).lower()
    return any(s in text for s in (
        "credit balance", "invalid_request_error", "authentication_error",
        "permission_error", "invalid x-api-key",
    ))

# How much of a film may go unwatched before the report stops being worth
# writing. Below this the report is honest about what it covers; above it, a
# confident summary of a game the model mostly did not see is worse than an
# error a coach can act on.
MAX_MISSING_FRACTION = 0.25

# The longest edge we keep on a sampled frame.
#
# Vision models downsample anything larger before they look at it, so a 4K
# frame costs memory and upload time to deliver detail that is thrown away.
# 1280 keeps a 16:9 frame just under a megapixel, which is inside that budget
# and still shows jersey numbers on a wide shot.
FRAME_MAX_EDGE = 1280

# JPEG quality for a sampled frame. 80 is visually indistinguishable from 85 on
# film stills and about 20% smaller across 800 of them.
FRAME_JPEG_QUALITY = 80


def _encode_frame(frame: np.ndarray) -> bytes:
    """A decoded frame as compressed JPEG bytes, downscaled to what the model uses.

    Extraction used to hand back raw BGR arrays and the whole sample was held
    until the report was written. A 1080p frame is 6 MB decoded and a full game
    samples 800 of them: about 5 GB, which the container does not have. The
    process was killed part-way through the segment loop, which is what a long
    film failing at 14% looks like from outside. The same frames as JPEG are
    roughly 100 KB each — the sample fits in a hundred megabytes and the upload
    for each segment shrinks with it.
    """
    h, w = frame.shape[:2]
    longest = max(h, w)
    if longest > FRAME_MAX_EDGE:
        scale = FRAME_MAX_EDGE / longest
        frame = cv2.resize(frame, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), FRAME_JPEG_QUALITY])
    if not ok:
        # Fall back to the Pillow path rather than lose the frame.
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
            img.save(tmp.name, format="JPEG", quality=FRAME_JPEG_QUALITY)
            tmp_path = tmp.name
        try:
            return pathlib.Path(tmp_path).read_bytes()
        finally:
            os.unlink(tmp_path)
    return buf.tobytes()


def _frame_to_base64(frame) -> str:
    """Base64 for the API. Accepts an already-encoded frame or a raw array."""
    data = frame if isinstance(frame, (bytes, bytearray)) else _encode_frame(frame)
    return base64.standard_b64encode(data).decode("utf-8")


def _extract_frames(
    video_path: str,
    interval_seconds: float = 1.0,
    max_frames: int = 16,
) -> list[tuple[float, bytes]]:
    """Return (timestamp_seconds, frame) pairs sampled from the video."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps

    step = max(interval_seconds, duration / max_frames) if duration > 0 else interval_seconds
    timestamps: list[float] = []
    t = 0.0
    while t <= duration and len(timestamps) < max_frames:
        timestamps.append(t)
        t += step

    results: list[tuple[float, bytes]] = []
    for ts in timestamps:
        cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
        ret, frame = cap.read()
        if ret:
            results.append((ts, _encode_frame(frame)))

    cap.release()
    return results


def _extract_frames_interval(
    video_path: str,
    interval_seconds: float,
    total_cap: int,
) -> list[tuple[float, bytes]]:
    """Sample one frame every `interval_seconds` across the WHOLE video (so
    coverage is proportional to length), capped at `total_cap` frames."""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total_frames / fps if fps else 0.0
    if duration <= 0:
        cap.release()
        return _extract_frames(video_path, interval_seconds, min(total_cap, 20))

    n = int(duration / max(interval_seconds, 0.5)) + 1
    if n > total_cap:                       # too many — widen the interval to fit
        interval_seconds = duration / total_cap
        n = total_cap
    results: list[tuple[float, bytes]] = []
    t = 0.0
    while t <= duration and len(results) < total_cap:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ret, frame = cap.read()
        if ret:
            results.append((t, _encode_frame(frame)))
        t += interval_seconds
    cap.release()
    return results


# ── Adaptive, motion-aware sampling ───────────────────────────────────────────
# Sample densely during action and sparsely during dead time, scaling the frame
# budget to the film's length. A cheap local pre-scan scores per-timestamp motion
# (and scene cuts); the budget is spent where the basketball is.

def _frame_budget(duration: float) -> int:
    """Frames to spend on a film, scaled by length with a sane max. Short clips
    get near-1fps; full games are capped and rely on motion-gating.

    A full game used to get 800. It was not buying what it looked like it was
    buying: paired with the old fifteen-second floor below, 721 of those 800
    frames on a three-hour film were a flat grid laid over the whole broadcast —
    halftime, timeouts, huddles, the crowd — leaving seventy-nine for the motion
    pre-scan to actually spend on basketball. Widening the floor frees most of
    the budget for action, so a smaller budget now buys roughly three times the
    action coverage of the larger one, at a little over half the cost.
    """
    if duration <= 0:
        return 60
    if duration <= 120:          # short clip / single possession → near-exhaustive
        return min(int(duration) + 12, 160)
    if duration <= 900:          # up to 15 min → dense on action
        return min(int(duration * 0.55), 460)
    if duration <= 3600:         # up to an hour → the floor is a modest share
        return 800
    # Past an hour the floor widens (below) and the budget tapers with it,
    # meeting 500 at around two hours. Tapered rather than stepped so a film a
    # minute over the hour is not sampled less densely than one a minute under.
    return max(500, int(800 - (duration - 3600) * 0.1))


def _floor_interval(duration: float) -> float:
    """Guaranteed baseline: at least one frame every N seconds even in dead time.

    The floor exists to prove nothing was happening, not to watch — anything
    with real motion is pulled in by the pass that follows regardless of this
    interval. So it widens with the film: on a three-hour game a frame every
    forty seconds confirms the dead stretches while leaving the budget to the
    play. At fifteen seconds it consumed nearly the whole budget by itself.
    """
    if duration <= 120:
        return 4.0
    if duration <= 3600:
        return 8.0 if duration <= 900 else 15.0
    return 40.0


def _motion_profile(video_path: str, on_progress=None) -> tuple[float, list[tuple[float, float]]]:
    """Cheap pass: return (duration, [(timestamp, motion_score)]). Motion score is
    the mean abs frame-to-frame difference on a tiny grayscale thumbnail.

    "Cheap" is relative to analysing the film, not to nothing: every step is a
    seek and a decode, so the count is what matters. A three-hour film at a
    two-second step is 5,400 of them, which is minutes of work on a small
    container with no sign of life for the coach watching — see on_progress.
    """
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open video: {video_path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration = total / fps if fps else 0.0
    if duration <= 0:
        cap.release()
        return 0.0, []
    # Coarser scan for longer film so the scan itself stays fast. Beyond an hour
    # the step widens again: past that length the pre-scan, not the analysis,
    # becomes the longest part of the job, and the sampling it feeds is picking
    # a few hundred frames out of hours — a four-second grid is ample for that.
    scan_step = (
        0.5 if duration <= 300
        else 1.0 if duration <= 1800
        else 2.0 if duration <= 3600
        else 4.0
    )
    scores: list[tuple[float, float]] = []
    prev = None
    t = 0.0
    last_pct = -1
    while t <= duration:
        if on_progress:
            pct = int(t / duration * 100)
            # Only on change: this loop runs thousands of times and each report
            # is a database write.
            if pct != last_pct:
                last_pct = pct
                try:
                    on_progress(pct)
                except Exception:
                    pass
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ret, frame = cap.read()
        if not ret:
            t += scan_step
            continue
        small = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (48, 48))
        score = 0.0 if prev is None else float(np.mean(cv2.absdiff(small, prev)))
        scores.append((round(t, 2), score))
        prev = small
        t += scan_step
    cap.release()
    return duration, scores


def _endgame_timestamps(duration: float) -> list[float]:
    """The closing stretch, sampled densely and never dropped.

    Two things are being bought. The obvious one is the final scoreboard: it
    has to be in the sample for anyone to read it. The second is the run of
    play that produces it — a three at the buzzer is a handful of frames, and
    the difference between an 80-71 and an 83-71 is exactly that handful.

    Short clips get a shorter window because their whole tail is already dense;
    a full game gets two minutes at three-second steps, which is forty frames
    out of a budget of several hundred.
    """
    if duration <= 0:
        return []
    if duration <= 60:
        window, step = min(duration, 15.0), 1.0
    elif duration <= 900:
        window, step = 60.0, 2.0
    else:
        window, step = 120.0, 3.0
    start = max(0.0, duration - window)
    out: list[float] = []
    t = start
    while t <= duration:
        out.append(round(t, 1))
        t += step
    # The very last readable moment, exactly. Stepping from `start` can stop
    # short of the end, and the end is the point.
    out.append(round(max(0.0, duration - 0.2), 1))
    return out


def _select_adaptive_timestamps(duration: float, scores: list[tuple[float, float]], budget: int) -> list[float]:
    """Pick which timestamps to actually analyze: a baseline floor across the
    whole film, then the highest-motion moments until the budget is spent.

    THE END OF THE FILM IS NOT THE CHEAPEST THING TO GIVE UP

    This used to finish with `sorted(chosen)[:budget]`. Sorted by timestamp —
    so whenever the floor plus the scene cuts came to more than the budget, the
    frames it dropped were the last ones, and the film stopped being watched
    part-way through. On a busy game that was the fourth quarter: at a scene-cut
    rate of one frame in ten the sample ended at 83% of the film, at one in five
    around 72%, and nothing downstream could tell. Every segment still reported
    in, and the report was written as though the whole game had been seen.

    Budget is enforced here by rank instead — the frames that do not fit are the
    least eventful ones, wherever in the film they fall — and the floor is
    widened rather than clipped if it alone would not fit. Coverage of the whole
    film is now a property of the function, not something that holds as long as
    the numbers happen to work out.
    """
    if not scores:
        return []
    floor_int = _floor_interval(duration)
    # A floor that cannot fit inside the budget is spread thinner, never cut
    # short: the guarantee it exists to make is about the whole film.
    if duration > 0 and (duration // floor_int) + 1 > budget:
        floor_int = duration / max(budget - 1, 1)

    chosen: set[float] = set()
    t = 0.0
    while t <= duration:                     # guaranteed baseline coverage
        chosen.add(round(t, 1))
        t += floor_int

    # The closing stretch, densely, whatever the motion says.
    #
    # The final score lives on the scoreboard, and the scoreboard is only worth
    # reading if the LAST state of it was actually looked at. Motion-gating is
    # exactly wrong here: the end of a game is a made basket and then a lot of
    # standing around, so the frames that carry the final number score low and
    # lose to a scramble in the second quarter. A missed basket at the buzzer is
    # how a report comes back with the wrong score while the number was on
    # screen the whole time.
    chosen.update(_endgame_timestamps(duration))

    # Scene cuts and motion bursts are simply the top of this ranking, so they
    # come first without needing a threshold of their own — and, unlike a
    # threshold, a ranking cannot overrun the budget however busy the film is.
    for ts, _s in sorted(scores, key=lambda x: (-x[1], x[0])):
        if len(chosen) >= budget:
            break
        chosen.add(round(ts, 1))
    return sorted(chosen)


def _extract_frames_adaptive(video_path: str, budget_cap: int | None = None,
                             on_progress=None, profile=None,
                             on_profile=None) -> list[tuple[float, bytes]]:
    """Motion-aware frame extraction: pre-scan for motion, then grab full-res
    frames at the selected timestamps.

    `profile` is a pre-scan from an earlier attempt. The scan is thousands of
    seeks and by far the longest part of a long film — and it produces a few
    hundred numbers. Keeping those meant a server restart at 99% did not throw
    away the hour it took to read the film.
    """
    if profile and profile.get("scores"):
        duration = float(profile.get("duration") or 0.0)
        scores = [(float(t), float(v)) for t, v in profile["scores"]]
    else:
        duration, scores = _motion_profile(video_path, on_progress=on_progress)
        if on_profile and duration > 0 and scores:
            try:
                on_profile({"duration": duration, "scores": [[t, v] for t, v in scores]})
            except Exception:
                pass
    if duration <= 0 or not scores:
        return _extract_frames_interval(video_path, 4.0, budget_cap or 200)
    budget = _frame_budget(duration)
    if budget_cap:
        budget = min(budget, budget_cap)
    stamps = _select_adaptive_timestamps(duration, scores, budget)
    return _frames_at(video_path, stamps)


def _frames_at(video_path: str, stamps: list[float], draw=None) -> list[tuple[float, bytes]]:
    """Frames at these times. `draw(frame, t) -> frame` marks them first (the
    tracked player)."""
    cap = cv2.VideoCapture(video_path)
    out: list[tuple[float, bytes]] = []
    for ts in stamps:
        cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
        ret, frame = cap.read()
        if ret:
            if draw is not None:
                try:
                    frame = draw(frame, ts)
                except Exception:
                    pass
            out.append((ts, _encode_frame(frame)))
    cap.release()
    return out


def _clip_scan(video_path: str, on_progress=None, profile=None, on_profile=None, on_frame=None):
    """Short player film, read by clip (see clip_plan): (profile, clips), or
    None when the film is too long for it or could not be scanned, in which
    case it is sampled as game film. `on_frame` sees every frame of the read
    (the tracker); with it, a kept profile is not enough and the film is read."""
    from . import clip_plan
    if profile and profile.get("scores") and "cuts" in profile and "replays" in profile and not on_frame:
        prof = profile
    else:
        # Too long to be read by clip: leave the film to the game sampler,
        # without having read every frame of it first.
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        frames_n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        cap.release()
        if fps <= 0 or frames_n / fps > clip_plan.MAX_SECONDS:
            return None
        prof = clip_plan.scan(video_path, on_progress=on_progress, on_frame=on_frame)
        if on_profile and prof.get("duration", 0) > 0 and prof.get("scores"):
            try:
                on_profile(prof)
            except Exception:
                pass
    duration = float(prof.get("duration") or 0.0)
    if duration <= 0 or not prof.get("scores") or duration > clip_plan.MAX_SECONDS:
        return None
    clips = clip_plan.bounds(prof)
    return (prof, clips) if clips else None


def _clip_extract(video_path: str, clips, budget_cap: int | None = None, draw=None):
    from . import clip_plan
    budget = min(clip_plan.BUDGET, budget_cap or clip_plan.BUDGET)
    return _frames_at(video_path, clip_plan.stamps_for(clips, budget), draw=draw)


def _clip_frames(video_path: str, budget_cap: int | None = None, on_progress=None,
                 profile=None, on_profile=None):
    """(frames, clips) for short player film read by clip, or None."""
    got = _clip_scan(video_path, on_progress, profile, on_profile)
    if not got:
        return None
    frames = _clip_extract(video_path, got[1], budget_cap)
    return (frames, got[1]) if frames else None


# How much film audio is worth transcribing before we skip it even when speech
# is present. The old 10-minute cap was a CPU-Whisper limit — a full game took
# longer to transcribe than to watch. Deepgram runs far faster than real time,
# so a whole game's audio is now affordable and a coach's second-half comments
# stop being invisible to the analysis. The local fallback keeps the old cap,
# because on that path the old reason still holds.
AUDIO_MAX_SECONDS = 3600 if speech.deepgram_enabled() else 600


def _audio_is_useful(video_path: str) -> bool:
    """Gauge, as part of the pre-scan, whether the film has speech worth
    transcribing: probe the first 90s — reject near-silence, then confirm the
    probe yields real words (commentary/coaching), not just crowd noise."""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        probe = tmp.name
    try:
        res = subprocess.run(
            ["ffmpeg", "-y", "-t", "90", "-i", video_path,
             "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1", probe],
            capture_output=True, text=True,
        )
        if res.returncode != 0 or not Path(probe).exists() or Path(probe).stat().st_size < 4000:
            return False
        # Energy gate — skip near-silent tracks cheaply.
        try:
            import wave
            with wave.open(probe, "rb") as w:
                frames = w.readframes(w.getnframes())
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
            if samples.size == 0:
                return False
            rms = float(np.sqrt(np.mean(samples ** 2)))
            if rms < 250:            # essentially silence / faint hum
                return False
        except Exception:
            pass
        # Confirm it's actually speech by transcribing the short probe.
        try:
            out = speech.transcribe_file(probe, keyterms=speech.BASKETBALL_TERMS, timeout=90.0)
            return len((out.get("text") or "").split()) >= 15
        except Exception:
            return False
    finally:
        if Path(probe).exists():
            os.unlink(probe)


def _extract_audio(video_path: str, out_path: str) -> bool:
    """Extract audio track from video to a WAV file using ffmpeg. Returns False if no audio."""
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-i", video_path,
            "-vn", "-acodec", "pcm_s16le", "-ar", "16000", "-ac", "1",
            out_path,
        ],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and Path(out_path).exists() and Path(out_path).stat().st_size > 0


def _transcribe(video_path: str, model_name: str = "") -> dict[str, Any]:
    """Extract the audio track, then transcribe it. Returns Whisper's result shape.

    `model_name` is accepted and ignored — it was a Whisper size ("tiny".."large")
    and the tool schema still exposes it, so callers that pass one keep working.
    """
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        audio_path = tmp.name
    try:
        if not _extract_audio(video_path, audio_path):
            return {"text": "", "segments": [], "language": "unknown"}
        return speech.transcribe_file(audio_path, keyterms=speech.BASKETBALL_TERMS)
    finally:
        if Path(audio_path).exists():
            os.unlink(audio_path)


def _format_segments(segments: list[dict]) -> str:
    lines = []
    for seg in segments:
        start = seg.get("start", 0.0)
        end = seg.get("end", 0.0)
        text = seg.get("text", "").strip()
        lines.append(f"  [{start:.1f}s → {end:.1f}s] {text}")
    return "\n".join(lines)


@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="extract_frames",
            description=(
                "Extract frames from a local video file at regular intervals. "
                "Returns metadata about each extracted frame (timestamp, index)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "video_path": {
                        "type": "string",
                        "description": "Absolute path to the video file.",
                    },
                    "interval_seconds": {
                        "type": "number",
                        "description": "Seconds between sampled frames (default 1.0).",
                        "default": 1.0,
                    },
                    "max_frames": {
                        "type": "integer",
                        "description": "Maximum number of frames to extract (default 16, max 64).",
                        "default": 16,
                    },
                },
                "required": ["video_path"],
            },
        ),
        types.Tool(
            name="analyze_frame",
            description=(
                "Analyze a single frame from a video at a specific timestamp using Claude's vision API."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "video_path": {
                        "type": "string",
                        "description": "Absolute path to the video file.",
                    },
                    "timestamp_seconds": {
                        "type": "number",
                        "description": "Timestamp (in seconds) of the frame to analyze.",
                    },
                    "prompt": {
                        "type": "string",
                        "description": "Question or instruction for Claude about this frame.",
                        "default": "Describe what you see in this frame.",
                    },
                },
                "required": ["video_path", "timestamp_seconds"],
            },
        ),
        types.Tool(
            name="analyze_video",
            description=(
                "Analyze an entire video by sampling frames and optionally transcribing audio, "
                "then asking Claude a question about the combined content."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "video_path": {
                        "type": "string",
                        "description": "Absolute path to the video file.",
                    },
                    "prompt": {
                        "type": "string",
                        "description": "Question or instruction for Claude about the video.",
                        "default": "Describe what happens in this video.",
                    },
                    "interval_seconds": {
                        "type": "number",
                        "description": "Seconds between sampled frames (default 2.0).",
                        "default": 2.0,
                    },
                    "max_frames": {
                        "type": "integer",
                        "description": "Maximum frames to sample (default 8, max 20).",
                        "default": 8,
                    },
                    "include_audio": {
                        "type": "boolean",
                        "description": "Transcribe audio and include it as context (default true).",
                        "default": True,
                    },
                    "whisper_model": {
                        "type": "string",
                        "description": "Deprecated and ignored — transcription no longer uses a local model size.",
                        "default": "base",
                    },
                },
                "required": ["video_path"],
            },
        ),
        types.Tool(
            name="transcribe_audio",
            description=(
                "Transcribe the audio track of a video file. "
                "Returns the full transcript with per-segment timestamps."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "video_path": {
                        "type": "string",
                        "description": "Absolute path to the video file.",
                    },
                    "model": {
                        "type": "string",
                        "description": "Deprecated and ignored — transcription no longer uses a local model size.",
                        "default": "base",
                    },
                    "language": {
                        "type": "string",
                        "description": "ISO language code hint (e.g. 'en', 'fr'). Omit for auto-detection.",
                    },
                },
                "required": ["video_path"],
            },
        ),
        types.Tool(
            name="analyze_basketball_video",
            description=(
                "Analyze a basketball video using the Basketball Intelligence Model (BIM). "
                "Produces one of 8 structured output types: film_breakdown, player_eval, "
                "scouting_report, coaching_report, training_program, recruitment_profile, "
                "position_analysis, or game_analysis. Frames are sampled and optionally "
                "transcribed before being sent to Claude with the BIM prompt."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "video_path": {
                        "type": "string",
                        "description": "Absolute path to the video file.",
                    },
                    "output_type": {
                        "type": "string",
                        "enum": OUTPUT_TYPES,
                        "description": (
                            "Report type to generate. One of: "
                            + ", ".join(OUTPUT_TYPES)
                        ),
                    },
                    "program_name": {
                        "type": "string",
                        "description": "Name of the program using the model (e.g. 'SEED Academy').",
                        "default": "SEED Academy",
                    },
                    "competition_level": {
                        "type": "string",
                        "description": (
                            "Level of play in the footage. One of: "
                            + ", ".join(COMPETITION_LEVELS)
                        ),
                        "default": "16U AAU",
                    },
                    "coach_weight": {
                        "type": "integer",
                        "description": (
                            "Authority weight of the requesting coach (1–100). "
                            "Approximate values — NBA: 98, D1 head: 75, HS/elite AAU: 45, youth: 25."
                        ),
                        "default": 45,
                    },
                    "player_name": {
                        "type": "string",
                        "description": "Player name to focus on (optional — omit for team/full-game analysis).",
                    },
                    "focus_prompt": {
                        "type": "string",
                        "description": "Optional additional question or coaching focus to append to the BIM prompt.",
                    },
                    "interval_seconds": {
                        "type": "number",
                        "description": "Seconds between sampled frames (default 2.0).",
                        "default": 2.0,
                    },
                    "max_frames": {
                        "type": "integer",
                        "description": "Maximum frames to sample (default 10, max 20).",
                        "default": 10,
                    },
                    "include_audio": {
                        "type": "boolean",
                        "description": "Transcribe audio and include as context (default true).",
                        "default": True,
                    },
                    "whisper_model": {
                        "type": "string",
                        "description": "Deprecated and ignored — transcription no longer uses a local model size.",
                        "default": "base",
                    },
                },
                "required": ["video_path", "output_type"],
            },
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> list[types.TextContent]:
    if name == "extract_frames":
        return await _handle_extract_frames(arguments)
    if name == "analyze_frame":
        return await _handle_analyze_frame(arguments)
    if name == "analyze_video":
        return await _handle_analyze_video(arguments)
    if name == "transcribe_audio":
        return await _handle_transcribe_audio(arguments)
    if name == "analyze_basketball_video":
        return await _handle_analyze_basketball_video(arguments)
    raise ValueError(f"Unknown tool: {name}")


async def _handle_extract_frames(args: dict[str, Any]) -> list[types.TextContent]:
    video_path = args["video_path"]
    interval = float(args.get("interval_seconds", 1.0))
    max_frames = min(int(args.get("max_frames", 16)), 64)

    if not Path(video_path).exists():
        return [types.TextContent(type="text", text=f"Error: file not found: {video_path}")]

    frames = _extract_frames(video_path, interval, max_frames)
    lines = [f"Extracted {len(frames)} frames from {video_path}:", ""]
    for i, (ts, _) in enumerate(frames):
        lines.append(f"  Frame {i}: {ts:.2f}s")

    return [types.TextContent(type="text", text="\n".join(lines))]


async def _handle_analyze_frame(args: dict[str, Any]) -> list[types.TextContent]:
    video_path = args["video_path"]
    ts = float(args["timestamp_seconds"])
    prompt = args.get("prompt", "Describe what you see in this frame.")

    if not Path(video_path).exists():
        return [types.TextContent(type="text", text=f"Error: file not found: {video_path}")]

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return [types.TextContent(type="text", text=f"Error: cannot open video: {video_path}")]

    cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
    ret, frame = cap.read()
    cap.release()

    if not ret:
        return [types.TextContent(type="text", text=f"Error: could not read frame at {ts}s")]

    img_b64 = _frame_to_base64(frame)
    response = _client().messages.create(
        model=OPUS,
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/jpeg", "data": img_b64},
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    )
    answer = text_of(response)
    return [types.TextContent(type="text", text=f"[Frame at {ts:.2f}s]\n{answer}")]


async def _handle_transcribe_audio(args: dict[str, Any]) -> list[types.TextContent]:
    video_path = args["video_path"]
    language = args.get("language")

    if not Path(video_path).exists():
        return [types.TextContent(type="text", text=f"Error: file not found: {video_path}")]

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        audio_path = tmp.name
    try:
        if not _extract_audio(video_path, audio_path):
            return [types.TextContent(type="text", text="Error: no audio track found or ffmpeg unavailable.")]
        result = speech.transcribe_file(
            audio_path, language=language, keyterms=speech.BASKETBALL_TERMS
        )
    except speech.SpeechUnavailable as e:
        return [types.TextContent(type="text", text=f"Error: {e}")]
    finally:
        if Path(audio_path).exists():
            os.unlink(audio_path)

    transcript = result.get("text", "").strip()
    segments = result.get("segments", [])
    detected_lang = result.get("language", "unknown")

    lines = [
        f"Transcription of: {video_path}",
        f"Detected language: {detected_lang}",
        f"{'─' * 60}",
        "",
        transcript,
        "",
        "Segments:",
        _format_segments(segments),
    ]
    return [types.TextContent(type="text", text="\n".join(lines))]


async def _handle_analyze_video(args: dict[str, Any]) -> list[types.TextContent]:
    video_path = args["video_path"]
    prompt = args.get("prompt", "Describe what happens in this video.")
    interval = float(args.get("interval_seconds", 2.0))
    max_frames = min(int(args.get("max_frames", 8)), 20)
    include_audio = bool(args.get("include_audio", True))

    if not Path(video_path).exists():
        return [types.TextContent(type="text", text=f"Error: file not found: {video_path}")]

    frames = _extract_frames(video_path, interval, max_frames)
    if not frames:
        return [types.TextContent(type="text", text="Error: no frames could be extracted.")]

    transcript_text = ""
    if include_audio:
        try:
            result = _transcribe(video_path)
            transcript_text = result.get("text", "").strip()
        except Exception:
            transcript_text = ""

    content: list[dict] = []

    if transcript_text:
        content.append({
            "type": "text",
            "text": f"Audio transcript:\n{transcript_text}\n\nVideo frames:",
        })

    for ts, frame in frames:
        content.append({"type": "text", "text": f"[Frame at {ts:.2f}s]"})
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": _frame_to_base64(frame),
            },
        })

    content.append({"type": "text", "text": prompt})

    response = _client().messages.create(
        model=OPUS,
        max_tokens=8192,
        messages=[{"role": "user", "content": content}],
    )
    answer = text_of(response)

    audio_note = " + audio transcript" if transcript_text else ""
    header = f"Video analysis ({len(frames)} frames{audio_note}): {video_path}\n{'─' * 60}\n"
    return [types.TextContent(type="text", text=header + answer)]


async def _handle_analyze_basketball_video(args: dict[str, Any]) -> list[types.TextContent]:
    # Accept one video ("video_path") OR several ("video_paths"); multiple films
    # are combined into a single frame set so ONE report covers all of them.
    video_paths = args.get("video_paths") or ([args.get("video_path")] if args.get("video_path") else [])
    video_paths = [p for p in video_paths if p and Path(p).exists()]
    video_path = video_paths[0] if video_paths else args.get("video_path")
    output_type = args["output_type"]
    program = args.get("program_name", "SEED Academy")
    level = args.get("competition_level", "16U AAU")
    coach_weight = int(args.get("coach_weight", 45))
    player_name = args.get("player_name", "")
    focus_prompt = args.get("focus_prompt", "")
    # What this film is of, and what the report is therefore for. Absent on a
    # player eval, where the subject is the player named above; supplied by the
    # game packet, which is the only place that knows whether the two teams on
    # screen are the coach's own, an opponent, or two teams they are about to
    # play. See bim.matchup_directive.
    report_subject = (args.get("report_subject") or "").strip()
    report_context = args.get("report_context", "")
    segment_note = args.get("report_segment_note", "")
    interval = float(args.get("interval_seconds", 2.0))
    max_frames = min(int(args.get("max_frames", 10)), 20)
    include_audio = bool(args.get("include_audio", True))
    # Log individual players' actions as well as the report's notes (game film
    # only). `uniforms` is {colour: team name} when the coach said who wore what.
    want_events = bool(args.get("player_events"))
    uniforms = args.get("uniforms") or None
    colour_words = args.get("colour_words") or None
    # A player report follows one player: {"uni": colour, "no": jersey}. Only
    # they are logged, and `_tendencies_block(events) -> str` turns the log into
    # counts the report is written from.
    focus = args.get("focus_player") or None
    tendencies_block = args.get("_tendencies_block")
    from .player_events import directive as _events_directive, split as _split_events, \
        events_only_prompt as _events_only_prompt, settle_followed as _pe_settle
    player_events: list[dict] = []

    if not video_paths:
        return [types.TextContent(type="text", text=f"Error: file not found: {video_path}")]

    try:
        bim_prompt = build_prompt(output_type, program, level, coach_weight, player_name)
    except ValueError as e:
        return [types.TextContent(type="text", text=f"Error: {e}")]

    # Who the film is of comes before the coach's own focus notes: it decides
    # what the report is, where the focus only colours it.
    if report_context:
        bim_prompt += report_context

    # Player evals request a tailored ADDITIONAL FOCUS output section; clip
    # analyses just get the focus as plain context.
    if args.get("additional_focus"):
        from .bim import additional_focus_directive
        bim_prompt += additional_focus_directive(focus_prompt)
    elif focus_prompt:
        bim_prompt += f"\n\nADDITIONAL FOCUS:\n{focus_prompt}"

    # Interval sampling: one frame every `interval` seconds across the WHOLE film
    # so a 6-min and a 60-min clip get the same per-minute coverage. For long
    # films we analyze in chunks (map) and synthesize one report (reduce).
    CHUNK = 40
    TOTAL_CAP = 900          # absolute safety ceiling across all films
    progress = args.get("_progress")   # optional callable(done, total, label)
    # Segments finished by an earlier attempt, and the hook that records each
    # one as it lands. A film analysis is twenty Opus calls over twenty minutes,
    # and the process running it can be replaced by a deploy at any point; with
    # these the next attempt pays only for what is left instead of starting the
    # film again. Sampling is deterministic for a given file, so segment i means
    # the same frames on every run.
    resume_notes: dict = args.get("_resume_notes") or {}
    on_segment = args.get("_on_segment")   # optional callable(index, text)
    # Progress labels are stable machine codes ("job:scanning", "job:segment:i:n",
    # "job:synthesizing"), not prose — the client renders them in the coach's
    # language. Changing a code without updating jobProgressLabel() in the app
    # will surface the raw code to the user.
    # Motion-aware sampling: dense on action, sparse on dead time, budget scaled
    # by each film's length. Split the absolute ceiling across multiple films.
    per_cap = max(60, TOTAL_CAP // max(len(video_paths), 1))
    # Before the film is read and the segments are queued — not after.
    _preflight()
    if progress:
        try:
            progress(0, 1, "job:scanning")
        except Exception:
            pass
    # A pre-scan kept from an earlier attempt, and the hook that saves a new
    # one. Keyed by position, because sampling is deterministic per file.
    resume_profiles: dict = args.get("_resume_profiles") or {}
    on_profile = args.get("_on_profile")

    frames = []
    film_frames: list[list] = []
    profiles: dict[int, dict] = {}
    # Player film is short and often cut together from clips: sampled and read
    # clip by clip instead (video_vision/clip_plan.py). Per film, the clips, or
    # None where the film is long enough to be game film.
    by_clip = bool(args.get("clip_segments"))
    film_clips: list[list | None] = []
    # The player followed through each clip and marked on every frame
    # (tracking.py): player film with the coach's colour and number.
    from . import tracking as _tk
    trackers: dict[int, Any] = {}
    use_tracking = by_clip and bool(args.get("focus_player")) and _tk.available()
    track_note: dict = {}
    tracked_clips: set = set()
    film_replays: dict[int, list] = {}      # film -> [[first, again, share]] (clip_plan.replays)
    for i, p in enumerate(video_paths):
        # A long film spends minutes here before the first segment. Reporting
        # the scan's own percentage is what tells the coach it is working, and
        # what tells the app the job is alive rather than wedged.
        def _scan_progress(pct: int, _p=p):
            if progress:
                try:
                    progress(0, 1, f"job:scanning:{pct}")
                except Exception:
                    pass

        def _save_profile(prof, _i=i):
            profiles[_i] = prof
            if on_profile:
                try:
                    on_profile(_i, prof)
                except Exception:
                    pass

        kept_profile = resume_profiles.get(i) or resume_profiles.get(str(i))
        if kept_profile:
            profiles[i] = kept_profile
        clipped = None
        if by_clip:
            tr = _tk.Tracker(args["focus_player"]) if use_tracking else None
            clipped = _clip_scan(p, on_progress=_scan_progress, profile=kept_profile,
                                 on_profile=_save_profile, on_frame=tr.on_frame if tr else None)
            if clipped and tr is not None:
                trackers[i] = tr
            if clipped:
                film_replays[i] = clipped[0].get("replays") or []
        if clipped:
            # Pulled once the player has been found in every film (below), so
            # the frames can carry the marker.
            got, clips_here = [], clipped[1]
        else:
            got, clips_here = _extract_frames_adaptive(
                p, budget_cap=per_cap, on_progress=_scan_progress,
                profile=kept_profile or profiles.get(i), on_profile=_save_profile,
            ), None
        film_frames.append(got)
        film_clips.append(clips_here)
        frames += got

    if trackers:
        if progress:
            try:
                progress(0, 1, "job:tracking")
            except Exception:
                pass
        offsets_n = [sum(len(film_clips[k] or []) for k in range(f)) for f in range(len(video_paths))]

        def _ask_model(content):
            r = _client().messages.create(model=OPUS, max_tokens=1500,
                                          messages=[{"role": "user", "content": content}])
            return text_of(r)
        try:
            track_note = _tk.run(trackers, video_paths, film_clips, _ask_model, args.get("_ask_tap"),
                                 clip_numbers=lambda f, ci: offsets_n[f] + ci + 1,
                                 known_refs=args.get("_player_refs"), on_refs=args.get("_on_player_refs"))
        except Exception:
            track_note = {}
        tracked_clips = {offsets_n[f] + ci + 1 for f, tr in trackers.items() for ci in tr.anchored}
    for i, p in enumerate(video_paths):
        if film_clips[i] and not film_frames[i]:
            tr = trackers.get(i)
            film_frames[i] = _clip_extract(p, film_clips[i], per_cap, draw=tr.draw if tr else None)
    frames = [f for ff in film_frames for f in ff]

    # ── A highlight tape: who is the player in each clip ──
    # Asked for by a player report (`identify`: what is known about the player).
    # Only a tape cut together from many clips is read this way; a continuous
    # game keeps the one colour + number the coach gave (`focus`).
    who = args.get("identify") or None
    on_clips = args.get("_on_clips")
    id_clips: list[dict] = []
    identity_mode = False
    if who:
        from .identify import clip_bounds, is_highlight_tape, identify as _identify
        per_film = []
        for i, p in enumerate(video_paths):
            prof = profiles.get(i)
            if not prof:
                try:
                    d, sc = _motion_profile(p)
                    prof = {"duration": d, "scores": [[t, v] for t, v in sc]}
                except Exception:
                    prof = {"duration": 0.0, "scores": []}
            dur = float(prof.get("duration") or 0.0)
            # The same clips the film was sampled by, when it was read by clip.
            if i < len(film_clips) and film_clips[i]:
                per_film.append((dur, list(film_clips[i])))
            else:
                from .clip_plan import bounds as _bounds
                per_film.append((dur, _bounds(prof)))
        # Player film with the coach's colour and number is followed by them,
        # however it is cut: that is what the coach gave, and it holds. Reading
        # the clips as a tape of other games (and setting the number aside) is
        # for film without them.
        identity_mode = (not (by_clip and focus)) and any(is_highlight_tape(d, c) for d, c in per_film)
        if identity_mode and focus:
            # The coach's number is a hint here, not the rule: on a tape the
            # colour changes from clip to clip.
            nums = list(who.get("numbers") or [])
            if focus.get("no") and focus["no"] not in nums:
                who = {**who, "numbers": [focus["no"]] + nums}
            focus = None
        if identity_mode:
            # Several films are read as one tape played back to back, so every
            # moment has one time: clip k of film 2 does not collide with film 1.
            offsets, acc = [], 0.0
            for d, _c in per_film:
                offsets.append(acc)
                acc += float(int(d) + 1)
            if len(video_paths) > 1:
                frames = [(ts + offsets[i], fr) for i, ff in enumerate(film_frames) for ts, fr in ff]
                if len(frames) > TOTAL_CAP:
                    step = len(frames) / TOTAL_CAP
                    frames = [frames[int(i * step)] for i in range(TOTAL_CAP)]
            for i, p in enumerate(video_paths):
                if progress:
                    try:
                        progress(0, 1, "job:identifying")
                    except Exception:
                        pass
                for c in _identify(p, per_film[i][1], who, _client(), OPUS):
                    c["start"] += offsets[i]
                    c["end"] += offsets[i]
                    c["film"] = i
                    id_clips.append(c)
            for n, c in enumerate(id_clips, start=1):
                c["clip"] = n
                c["final"] = c["present"] if c["present"] != "unsure" else None
            if on_clips:
                # Saves the clips, shows the unsure ones to the coach and waits
                # a while for answers; returns them with "final" settled.
                try:
                    id_clips = on_clips(id_clips) or id_clips
                except Exception:
                    pass
            for c in id_clips:
                if c.get("final") not in ("yes", "no"):
                    c["final"] = "left_out"
            want_events = True
            # Counted from the clips that are the player; the report is told
            # how many were used and how many were left out, and says so.
            tendencies_block = args.get("_tendencies_block_identified") or tendencies_block
    # Segments of whole clips, on the same timeline as `frames` (several films
    # on a tape are played back to back, see above). Not when the sample had to
    # be thinned to fit: then the frames are no longer what the clips were cut
    # from, and the film is read in plain chunks.
    seg_plan: list[dict] | None = None
    total_clips = 0
    if any(film_clips) and sum(len(f) for f in film_frames) <= TOTAL_CAP:
        from . import clip_plan as _cp
        offs = offsets if (identity_mode and len(video_paths) > 1) else [0.0] * len(video_paths)
        seg_plan = _cp.segments(
            [([(ts + offs[k], fr) for ts, fr in ff],
              [(s + offs[k], e + offs[k]) for s, e in cl] if cl else None)
             for k, (ff, cl) in enumerate(zip(film_frames, film_clips))],
            CHUNK)
        total_clips = sum(len(cl) for cl in film_clips if cl)
    # Clips that show another clip's footage again: one play, read once. The
    # label says so and nothing is logged from the second showing.
    replay_of: dict[int, int] = {}
    if seg_plan:
        _n0 = 0
        for _k, _cl in enumerate(film_clips):
            if not _cl:
                continue
            for _a, _b, _sh in film_replays.get(_k, []):
                replay_of[_n0 + _b + 1] = _n0 + _a + 1
            _n0 += len(_cl)
        if replay_of:
            import re as _re
            for sg in seg_plan:
                for k, lab in list(sg["marks"].items()):
                    m = _re.match(r"CLIP (\d+) ", lab)
                    if m and int(m.group(1)) in replay_of:
                        sg["marks"][k] = (lab + f" · the same play as CLIP {replay_of[int(m.group(1))]}, "
                                          "shown again: log nothing from it (a different tag on it is a second stat of that "
                                          "one play, not a second play)")
    # Tags burned in by whoever cut the film (tags.py): a second witness, read
    # once per clip. Each clip's label carries its tag.
    film_tags: dict[int, dict] = {}
    if seg_plan and by_clip:
        from . import tags as _tags
        from api.ai_models import SONNET as _SONNET

        def _ask_tags(content):
            r = _client().messages.create(model=_SONNET, max_tokens=2500,
                                          messages=[{"role": "user", "content": content}])
            return text_of(r)
        try:
            film_tags = _tags.read(video_paths, film_clips, _ask_tags)
        except Exception:
            film_tags = {}
        if film_tags:
            import re as _re
            for sg in seg_plan:
                for k, lab in list(sg["marks"].items()):
                    m = _re.match(r"CLIP (\d+) ", lab)
                    if m and int(m.group(1)) in film_tags:
                        sg["marks"][k] = lab + _tags.label(film_tags[int(m.group(1))])
    if len(frames) > TOTAL_CAP:
        # Thin evenly rather than slice. `frames[:TOTAL_CAP]` kept the earliest
        # ones, and with several films concatenated that meant the last films
        # were never looked at at all — the same way the sampler used to drop
        # the end of a single film. Every film keeps its share instead.
        step = len(frames) / TOTAL_CAP
        frames = [frames[int(i * step)] for i in range(TOTAL_CAP)]
    if not frames:
        return [types.TextContent(type="text", text="Error: no frames could be extracted.")]

    transcript_text = ""
    # Audio: gauge whether it's worth transcribing (part of the pre-scan). Only
    # for a single film whose audio is short enough to be worth transcribing.
    duration_guess = frames[-1][0] if frames else 0.0
    want_audio = include_audio
    if args.get("audio_auto") and len(video_paths) == 1:
        want_audio = duration_guess <= AUDIO_MAX_SECONDS and _audio_is_useful(video_path)
    if want_audio and len(video_paths) == 1:
        try:
            result = _transcribe(video_path)
            transcript_text = result.get("text", "").strip()
        except Exception:
            transcript_text = ""

    def _fmt_ts(ts: float) -> str:
        ts = max(int(round(ts)), 0)
        return f"{ts // 60:02d}:{ts % 60:02d}"

    def _frames_content(fr, marks=None):
        marks = marks or {}
        c = [{"type": "text", "text": (
            "\nVIDEO FRAMES (each is labeled with its film timestamp [MM:SS]). "
            "When you reference a specific moment, play, or action, cite the film "
            "timestamp like (12:34). NEVER write 'Frame' followed by a number "
            "(e.g. 'Frame 60', 'Frame 132') and never use raw seconds or a 'KEY "
            "FRAMES LOGGED' list — frame numbers mean nothing to a coach. If a "
            "scoreboard/game clock and score are visible in the frame, you may cite "
            "those instead (e.g. 'Q3 4:12, 45-40')."
        )}]
        for k, (ts, frame) in enumerate(fr):
            if k in marks:
                c.append({"type": "text", "text": f"── {marks[k]} ──"})
            c.append({"type": "text", "text": f"[{_fmt_ts(ts)}]"})
            c.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _frame_to_base64(frame)}})
        return c

    def _check_shots(evs: list[dict]) -> list[dict]:
        """A second, closer look at each of the player's shots (shot_check.py).

        Only on film read by clip, and only where a time points at one film:
        several films are on one timeline only when read as a tape."""
        from . import shot_check as _sc
        if not (by_clip and want_events and evs):
            return evs
        multi = len(video_paths) > 1
        if multi and not identity_mode:
            return evs
        offs = offsets if multi else [0.0]
        durs = [float((profiles.get(k) or {}).get("duration") or 0.0) for k in range(len(video_paths))]
        mine = [k for k, e in enumerate(evs) if _sc.is_shot(e)
                and (not focus or str(e.get("no")) == str(focus.get("no")))][:_sc.MAX_SHOTS]
        jobs = []
        for k in mine:
            t = float(evs[k]["t"])
            f = max([j for j in range(len(offs)) if offs[j] <= t + 1e-6] or [0])
            lt = t - offs[f]
            cl = _sc.pick_clip(lt, film_clips[f])
            stamps = _sc.window(lt, cl, durs[f])
            if stamps:
                jobs.append((k, f, stamps))
        for b in range(0, len(jobs), _sc.BATCH):
            batch = jobs[b:b + _sc.BATCH]
            content: list[dict] = [{"type": "text", "text": _sc.prompt(len(batch))}]
            for n, (k, f, stamps) in enumerate(batch, 1):
                e = evs[k]
                who = " ".join(x for x in (e.get("uni") or "", f"#{e['no']}" if e.get("no") else "") if x)
                content.append({"type": "text", "text":
                                f"SHOT {n}: the player in {who or 'the uniform named'}, logged at "
                                f"({_fmt_ts(e['t'])})"})
                for ts, fr in _frames_at(video_paths[f], stamps,
                                         draw=trackers[f].draw if f in trackers else None):
                    content.append({"type": "text", "text": f"[{_fmt_ts(ts + offs[f])}]"})
                    content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                                "data": _frame_to_base64(fr)}})
            try:
                r = _client().messages.create(model=OPUS, max_tokens=600,
                                              messages=[{"role": "user", "content": content}])
                got = _sc.parse(text_of(r))
            except Exception:
                got = {}
            for n, (k, _f, _s) in enumerate(batch, 1):
                evs[k] = _sc.apply(evs[k], got.get(n))
        return evs

    # On clip film, one player: the number read once in a clip carries for the
    # rest of it (player_events.follow_rule), and each action is tagged with
    # its clip so that can be checked.
    follow = bool(seg_plan and focus)
    # What the report may say about scoring (scoring_note.py), on the same film.
    found_clips: set = set()

    def _scoring(evs: list[dict]) -> str:
        if not (follow and want_events):
            return ""
        from .scoring_note import note as _note
        from . import tags as _tags
        who = f"{focus['uni']} #{focus['no']}" + (f" ({player_name})" if player_name else "")
        if found_clips is None:
            # The events call failed: nothing to count, but the tags still stand.
            return (_tags.note(film_tags, focus["no"], who, replay_of) if film_tags else "") + _box_note([], who)
        return (_note(evs, total_clips - len(replay_of), found_clips, who,
                      tagged_made=_tags.made(film_tags, focus["no"], replay_of) if film_tags else None)
                + (_tags.note(film_tags, focus["no"], who, replay_of) if film_tags else "")
                + (_replay_note() if replay_of and not film_tags else "")
                + _box_note(evs, who))

    def _box_note(evs: list[dict], who: str) -> str:
        box = args.get("box_score")
        if not box:
            return ""
        from . import box_check as _bc, tags as _tags
        try:
            return _bc.note(box, _tags.counts(film_tags, focus["no"], replay_of) if film_tags else None,
                            _bc.film_counts(evs), who)
        except Exception:
            return ""

    def _replay_note() -> str:
        return ("\nREPLAYS: " + ", ".join(f"clip {b} shows the same play as clip {a}"
                                          for b, a in sorted(replay_of.items()))
                + ". Each is one play: count it once.")

    def _tag_clips(evs: list[dict], sg: dict) -> list[dict]:
        from .shot_check import pick_clip as _pick
        nums = {(a, b): n for n, a, b in sg.get("clips") or []}
        for e in evs:
            c = _pick(e["t"], list(nums)) if e.get("t") is not None else None
            e["_clip"] = nums.get(c) if c else None
        return evs

    # One read of the whole film when it fits: with clips, labelled the same way.
    one_marks: dict = {}
    one_note = ""
    if seg_plan and len(seg_plan) == 1 and len(seg_plan[0]["frames"]) == len(frames):
        from .clip_plan import segment_note as _clip_note
        frames = seg_plan[0]["frames"]
        one_marks = seg_plan[0]["marks"]
        one_note = _clip_note(seg_plan[0], total_clips)

    _identity_note = ""
    if identity_mode:
        from .identify import identity_note as _id_note
        _identity_note = _id_note(player_name or "the player", id_clips) + " "
        used = sum(1 for c in id_clips if c.get("final") == "yes")
        left = sum(1 for c in id_clips if c.get("final") == "left_out")
        bim_prompt += ("\n\n" + _identity_note.strip()
                       + f"\nHIGHLIGHT TAPE: {len(id_clips)} clips; {player_name or 'the player'} was identified in {used}. "
                       + (f"{left} clip(s) could not be confirmed as them and were left out — say so in one line near the top. "
                          if left else "")
                       + "Write only about what the player does in their clips.")

    # ── Single pass (short clips) ──
    if len(frames) <= CHUNK:
        if want_events:
            # One pass has no segment notes to carry the log, so it is asked
            # for on its own — first, so a report written from the counts has
            # them. A failure here costs the tendencies, not the report.
            try:
                r = _client().messages.create(
                    model=OPUS, max_tokens=4000,
                    messages=[{"role": "user", "content":
                               [{"type": "text", "text": _events_only_prompt(uniforms, colour_words, focus, follow, marked=bool(trackers)) + one_note}]
                               + _frames_content(frames, one_marks)}])
                player_events = _split_events(text_of(r))[1]
                if follow and one_note:
                    from .scoring_note import found_in as _found
                    player_events = [e for e in _tag_clips(player_events, seg_plan[0])
                                     if e.get("_clip") not in replay_of]
                    found_clips = (_found(player_events) | tracked_clips) - set(replay_of)
                    player_events = _pe_settle(player_events, tracked_clips)
            except Exception:
                player_events = []
                found_clips = None      # not looked for, so nothing to say about it
        if identity_mode:
            from .identify import keep_events as _keep
            player_events = _keep(player_events, id_clips)
        player_events = _check_shots(player_events)
        prompt = (bim_prompt + one_note + (tendencies_block(player_events) if want_events and tendencies_block else "")
                  + _scoring(player_events))
        content: list[dict] = [{"type": "text", "text": prompt}]
        if transcript_text:
            content.append({"type": "text", "text": f"\nAUDIO TRANSCRIPT FROM VIDEO:\n{transcript_text}\n"})
        content += _frames_content(frames, one_marks)
        answer = _long_answer([{"role": "user", "content": content}], 16000, _writing_hook(progress))
    else:
        # ── Multi-pass: map each chunk to observations, then synthesize ──
        # Whole clips when the film was read by clip; otherwise every CHUNK frames.
        if seg_plan:
            from .clip_plan import segment_note as _clip_note
            plan = seg_plan
        else:
            plan = [{"frames": frames[i:i + CHUNK], "clips": [], "fresh_from": None, "marks": {}}
                    for i in range(0, len(frames), CHUNK)]
        chunks = [sg["frames"] for sg in plan]
        seg_notes = []
        failed_segments = 0
        calls_made = 0
        for i, ch in enumerate(chunks, 1):
            if progress:
                try:
                    progress(i, len(chunks), f"job:segment:{i}:{len(chunks)}")
                except Exception:
                    pass
            t0, t1 = ch[0][0], ch[-1][0]
            done_already = resume_notes.get(i) or resume_notes.get(str(i))
            if done_already:
                seg_notes.append(done_already)
                continue
            seg_prompt = (
                f"You are analyzing SEGMENT {i} of {len(chunks)} of game film ({_fmt_ts(t0)}–{_fmt_ts(t1)}) for a "
                f"{output_type.replace('_', ' ')}. From the frames, note the key basketball observations: what "
                f"actions/sets are run, tendencies, notable plays, and visible strengths/weaknesses for "
                f"{report_subject or player_name or 'the team'}. "
                # The segments are where the film is actually watched; the
                # synthesis only reads their notes. Telling it at the end that
                # both teams mattered cannot recover observations no segment
                # ever took, so who the film is of has to be said here too.
                + (f"{segment_note} " if segment_note else "")
                + (_identity_note if identity_mode else "")
                + (_clip_note(plan[i - 1], total_clips) + " " if seg_plan else "") +
                "Cite specific moments by their film timestamp [MM:SS] (e.g. (12:34)), never frame numbers or raw seconds. "
                "Be concise and specific — these notes will be synthesized into one full report. Do NOT grade yet."
                + (_events_directive(uniforms, colour_words, focus, follow, marked=bool(trackers)) if want_events else "")
            )
            seg_content = [{"type": "text", "text": seg_prompt}] + _frames_content(ch, plan[i - 1]["marks"])
            note = None
            last_error = None
            # A three-hour film is twenty-odd of these calls over the best part
            # of an hour, so a transient failure somewhere in the middle is
            # likely rather than exceptional. One used to cost the segment
            # outright: the minutes of film it covered were replaced by the text
            # "(analysis unavailable)" and the report was written as though that
            # stretch of the game had been watched. Retry the segment instead —
            # it is minutes of film, and re-asking costs seconds.
            for attempt in range(SEGMENT_TRIES):
                if calls_made >= MAX_CALLS_PER_FILM:
                    raise RuntimeError(
                        f"Stopped after {calls_made} attempts on this film — further "
                        "tries would keep costing without getting anywhere. "
                        f"Last error: {last_error}"
                    )
                try:
                    calls_made += 1
                    # The event log needs room of its own beside the notes.
                    r = _client().messages.create(model=OPUS, max_tokens=5000 if want_events else 2000,
                                                  messages=[{"role": "user", "content": seg_content}])
                    note = f"SEGMENT {i} ({t0:.0f}s–{t1:.0f}s):\n{text_of(r)}"
                    break
                except Exception as exc:
                    last_error = exc
                    if _permanent(exc):
                        break        # retrying cannot help
                    if attempt + 1 < SEGMENT_TRIES:
                        time.sleep(SEGMENT_BACKOFF * (2 ** attempt))
            if note is not None:
                seg_notes.append(note)
                if on_segment:
                    # Persisted before the next call is made, so whatever kills
                    # the process cannot take this segment with it.
                    try:
                        on_segment(i, note)
                    except Exception:
                        pass
            else:
                seg_notes.append(f"SEGMENT {i}: (analysis unavailable: {last_error})")
                failed_segments += 1
                # Nothing about the next segment will go differently. Stop here
                # and say why, rather than working through the rest of the film
                # to arrive at the same answer twenty segments later.
                if _permanent(last_error):
                    raise RuntimeError(
                        f"The film could not be analyzed: {last_error}"
                    ) from last_error
        # A report synthesized from holes reads exactly like one synthesized from
        # film. If enough of the game could not be watched, the honest outcome is
        # an error the coach can retry — the job's own resume machinery will pick
        # it up and the segments that DID succeed are already saved, so trying
        # again is cheap. Handing back a confident report on a game the model
        # mostly did not see is the one outcome with no way to notice.
        if failed_segments and failed_segments >= max(1, round(len(chunks) * MAX_MISSING_FRACTION)):
            raise RuntimeError(
                f"{failed_segments} of {len(chunks)} film segments could not be analyzed, "
                f"so the report would have covered only part of the game. "
                f"Last error: {seg_notes[-1] if seg_notes else 'unknown'}"
            )
        if progress:
            try:
                progress(len(chunks), len(chunks), "job:synthesizing")
            except Exception:
                pass
        if want_events:
            # The log leaves the notes here: it is counted in code, and the
            # synthesis would only read a wall of JSON. Saved notes (and so a
            # resumed film) still carry it, which is how it survives a restart.
            cleaned = []
            for si, n in enumerate(seg_notes):
                body, evs = _split_events(n)
                # Frames carried over from the piece before are context only:
                # what happened in them was logged there.
                fresh = plan[si]["fresh_from"] if si < len(plan) else None
                if fresh is not None:
                    evs = [e for e in evs if e.get("t") is None or e["t"] >= fresh - 0.5]
                cleaned.append(body)
                if follow and seg_plan and si < len(plan):
                    evs = _tag_clips(evs, plan[si])
                player_events += evs
            seg_notes = cleaned
        if follow:
            from .scoring_note import found_in as _found
            player_events = [e for e in player_events if e.get("_clip") not in replay_of]
            found_clips = (_found(player_events) | tracked_clips) - set(replay_of)
            player_events = _pe_settle(player_events, tracked_clips)
        if identity_mode:
            from .identify import keep_events as _keep
            player_events = _keep(player_events, id_clips)
        player_events = _check_shots(player_events)
        synth = bim_prompt
        if want_events and tendencies_block:
            synth += tendencies_block(player_events)
        synth += _scoring(player_events)
        synth += "\n\nOBSERVATIONS FROM ACROSS THE FULL FILM (synthesize these into the complete report):\n\n"
        if transcript_text:
            synth += f"AUDIO TRANSCRIPT:\n{transcript_text[:2000]}\n\n"
        synth += "\n\n".join(seg_notes)
        answer = _long_answer([{"role": "user", "content": synth}], 16000, _writing_hook(progress))

    # Titled by what the report is OF, not by whose program the model belongs
    # to. On an opponent-vs-opponent packet those are different things, and the
    # title said "Angola" on a report the coach had asked to cover two teams.
    header = f"BIM {output_type.upper().replace('_', ' ')} — {report_subject or program} | {level}\n\n"
    out = [types.TextContent(type="text", text=header + answer)]
    if want_events:
        import json as _json
        out.append(types.TextContent(type="text", text=EVENTS_PREFIX + _json.dumps(player_events)))
    if identity_mode:
        import json as _json
        out.append(types.TextContent(type="text", text=CLIPS_PREFIX + _json.dumps(
            [{k: v for k, v in c.items() if k != "frame"} for c in id_clips])))
    return out


# The second text a game-film analysis returns: its player-by-player log.
EVENTS_PREFIX = "PLAYER_EVENTS_JSON:"
# And, for a highlight tape, who was in which clip (video_vision/identify.py).
CLIPS_PREFIX = "IDENTITY_CLIPS_JSON:"



def main() -> None:
    import asyncio

    if _MCP_ERROR is not None:
        raise SystemExit(
            f"The MCP server cannot start with the installed mcp package: {_MCP_ERROR}. "
            "Film analysis inside BloomPrint does not use it and is unaffected."
        )
    import mcp.server.stdio

    asyncio.run(mcp.server.stdio.run(app))


if __name__ == "__main__":
    main()
