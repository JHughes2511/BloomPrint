"""Following one player through a clip once their number has been read.

Asking the model to "keep following the player" does not work on its own: it
sees stills half a second apart and has nothing to go on when the number is
turned away. So the following is done here, in code, on every tenth of a
second of film:

1. Everyone on screen is found with a small person detector (NanoDet-Plus,
   from the OpenCV model zoo, Apache-2.0: models/LICENSE-nanodet), during the
   same straight read of the film that finds the cuts.
2. In a few frames of each clip the people are drawn with numbered boxes and
   the model is asked which box is the player, only where it can read the
   jersey number. Those are the anchors.
3. From each anchor the player is followed forwards and backwards to the ends
   of the clip, frame to frame, by where they are, which way they are moving,
   how big they are and the colour of their jersey. Lost for more than a
   moment (a crowd, a screen), they stay lost until the next anchor; nothing
   is guessed in between, and nothing crosses a cut.
4. Every frame the report is written from has the player marked: a ring at
   their feet and their number over their head. Where they are not marked,
   they were not tracked there.
"""
from __future__ import annotations

import base64
import json
import math
import re
from pathlib import Path

import cv2
import numpy as np

MODEL = Path(__file__).parent / "models" / "nanodet_plus_m_416.onnx"
SIZE = 416
REG = 7
MEAN = np.array([103.53, 116.28, 123.675], np.float32)
STD = np.array([57.375, 57.12, 58.395], np.float32)

STEP = 0.1               # seconds between detections
MIN_SCORE = 0.35
MAX_MISS = 8             # steps a track may go unmatched before it is lost
APP_MAX = 0.55           # jersey colour difference (Bhattacharyya) beyond which it is someone else
ANCHORS_PER_CLIP = (2, 5)
CLIPS_PER_CALL = 6
MARK = (0, 230, 255)     # BGR: amber, unlike either team or the floor


# ── Detection ──────────────────────────────────────────────────────────────

_net = None
_anchors_cache: dict[int, tuple[np.ndarray, float]] = {}


def available() -> bool:
    return MODEL.exists()


def _model():
    global _net
    if _net is None:
        _net = cv2.dnn.readNet(str(MODEL))
    return _net


def _grid(n: int):
    if n not in _anchors_cache:
        side = int(round(n ** 0.5))
        stride = SIZE / side
        xv, yv = np.meshgrid(np.arange(side) * stride, np.arange(side) * stride)
        _anchors_cache[n] = (np.column_stack([xv.ravel() + 0.5 * (stride - 1),
                                              yv.ravel() + 0.5 * (stride - 1)]), stride)
    return _anchors_cache[n]


def people(frame: np.ndarray) -> np.ndarray:
    """People in a frame as rows of (x1, y1, x2, y2, score), in frame pixels.

    The outputs are matched by shape, not by position: OpenCV 4 and 5 return
    them in different orders."""
    h, w = frame.shape[:2]
    s = SIZE / max(h, w)
    nh, nw = int(h * s), int(w * s)
    pad = np.zeros((SIZE, SIZE, 3), np.uint8)
    pad[:nh, :nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
    net = _model()
    net.setInput(cv2.dnn.blobFromImage((pad.astype(np.float32) - MEAN) / STD))
    outs = net.forward(net.getUnconnectedOutLayersNames())
    cls = {o.shape[1]: o[0] for o in outs if o.shape[-1] == 80}
    reg = {o.shape[1]: o[0] for o in outs if o.shape[-1] == 4 * (REG + 1)}
    boxes, scores = [], []
    for n, c in cls.items():
        if n not in reg:
            continue
        grid, stride = _grid(n)
        p = reg[n].reshape(-1, REG + 1)
        e = np.exp(p - p.max(1, keepdims=True))
        e /= e.sum(1, keepdims=True)
        d = (e @ np.arange(REG + 1)).reshape(-1, 4) * stride
        sc = c[:, 0]                                  # COCO class 0: person
        k = sc >= MIN_SCORE
        g, d = grid[k], d[k]
        boxes.append(np.column_stack([g[:, 0] - d[:, 0], g[:, 1] - d[:, 1],
                                      g[:, 0] + d[:, 2], g[:, 1] + d[:, 3]]) / s)
        scores.append(sc[k])
    if not boxes or not sum(len(b) for b in boxes):
        return np.zeros((0, 5), np.float32)
    b = np.concatenate(boxes)
    sc = np.concatenate(scores)
    wh = b.copy()
    wh[:, 2:] -= wh[:, :2]
    keep = np.array(cv2.dnn.NMSBoxes(wh.tolist(), sc.tolist(), MIN_SCORE, 0.45)).flatten()
    out = np.column_stack([b[keep], sc[keep]]).astype(np.float32)
    # People on the floor, not the heads of the crowd along the bottom edge or
    # specks in the stands.
    bh = out[:, 3] - out[:, 1]
    ok = (bh >= 0.06 * h) & (out[:, 1] < 0.78 * h)
    return out[ok]


def jersey(frame: np.ndarray, box) -> np.ndarray:
    """Colour of the torso: the middle of the box, below the head, above the legs."""
    x1, y1, x2, y2 = [float(v) for v in box[:4]]
    bw, bh = x2 - x1, y2 - y1
    a = frame[max(int(y1 + 0.18 * bh), 0):max(int(y1 + 0.55 * bh), 1),
              max(int(x1 + 0.2 * bw), 0):max(int(x2 - 0.2 * bw), 1)]
    if a.size == 0:
        return np.zeros((16 * 8, 1), np.float32)
    hsv = cv2.cvtColor(a, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [16, 8], [0, 180, 0, 256])
    cv2.normalize(hist, hist)
    return hist


def _apart(h1, h2) -> float:
    return float(cv2.compareHist(h1, h2, cv2.HISTCMP_BHATTACHARYYA))


# ── The tracker ────────────────────────────────────────────────────────────

class Tracker:
    """One per film. Fed every frame of the straight read (`on_frame`), told
    the clips and asked for anchors (`anchor`), it can then say where the
    player is at any moment (`box_at`) and draw them (`draw`)."""

    def __init__(self, focus: dict):
        self.focus = focus
        self.dets: dict[float, list[tuple]] = {}      # t -> [(box, jersey)]
        self.times: list[float] = []
        self._next = 0.0
        self.clips: list[tuple[float, float]] = []
        self.anchors: dict[int, list[tuple[float, int]]] = {}   # clip index -> [(t, det index)]
        self.track: dict[float, np.ndarray] = {}
        self.anchored: set[int] = set()
        self.size = (0, 0)                            # (w, h) of the film's frames
        self.taps: dict[int, list[tuple[float, int]]] = {}       # the coach's: clip index -> [(t, det index)]

    # 1. During the read
    def on_frame(self, t: float, frame: np.ndarray) -> None:
        if t + 1e-9 < self._next:
            return
        self._next = t + STEP
        self.size = (frame.shape[1], frame.shape[0])
        try:
            found = people(frame)
        except Exception:
            found = np.zeros((0, 5), np.float32)
        t = round(t, 3)
        self.dets[t] = [(b, jersey(frame, b)) for b in found]
        self.times.append(t)

    # 2. Anchors
    def anchor_times(self, clips: list[tuple[float, float]]) -> list[tuple[int, float]]:
        """A few moments in each clip to ask about, where people were found."""
        self.clips = list(clips)
        out = []
        for ci, (s, e) in enumerate(clips):
            ts = [t for t in self.times if s + 0.2 <= t <= e - 0.2 and self.dets.get(t)]
            if not ts:
                continue
            n = min(max(int(math.ceil((e - s) / 4.0)), ANCHORS_PER_CLIP[0]), ANCHORS_PER_CLIP[1])
            picks = sorted({ts[min(int((k + 0.5) * len(ts) / n), len(ts) - 1)] for k in range(n)})
            out += [(ci, t) for t in picks]
        return out

    def labelled(self, frame: np.ndarray, t: float) -> bytes:
        """The frame with everyone found boxed and numbered, as JPEG."""
        img = frame.copy()
        h = img.shape[0]
        th = max(2, int(h / 300))
        for k, (b, _j) in enumerate(self.dets.get(t, []), start=1):
            x1, y1, x2, y2 = [int(v) for v in b[:4]]
            cv2.rectangle(img, (x1, y1), (x2, y2), (0, 255, 0), th)
            label = str(k)
            fs = max(0.6, h / 900)
            (tw, tht), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, th)
            cv2.rectangle(img, (x1, max(y1 - tht - 8, 0)), (x1 + tw + 6, y1), (0, 255, 0), -1)
            cv2.putText(img, label, (x1 + 3, max(y1 - 5, tht)), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), th)
        hh, ww = img.shape[:2]
        if max(hh, ww) > 1280:
            s = 1280 / max(hh, ww)
            img = cv2.resize(img, (int(ww * s), int(hh * s)), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        return buf.tobytes() if ok else b""

    def set_anchors(self, picks: dict[tuple[int, float], int]) -> None:
        """{(clip index, t): box number (1-based)} for the frames where the
        model read the number."""
        self.anchors = {ci: list(v) for ci, v in self.taps.items()}
        for (ci, t), k in picks.items():
            if 1 <= k <= len(self.dets.get(t, [])):
                self.anchors.setdefault(ci, []).append((t, k - 1))
        self.anchored = set(self.anchors)
        self._build()

    def add_tap(self, ci: int, t: float, k: int) -> None:
        """The coach picked box k (0-based) at t: the surest anchor there is."""
        if 0 <= k < len(self.dets.get(t, [])):
            self.taps.setdefault(ci, []).append((t, k))
            self.anchors.setdefault(ci, []).append((t, k))
            self.anchored.add(ci)
            self._build()

    def boxes_norm(self, t: float) -> list[list[float]]:
        """Everyone found at t, as [x1, y1, x2, y2] in 0..1 of the frame."""
        w, h = self.size
        if not w or not h:
            return []
        return [[round(float(b[0]) / w, 4), round(float(b[1]) / h, 4),
                 round(float(b[2]) / w, 4), round(float(b[3]) / h, 4)] for b, _j in self.dets.get(t, [])]

    def busiest(self, ci: int) -> float | None:
        """The moment in a clip with the most people found: the frame to ask about."""
        if ci >= len(self.clips):
            return None
        s, e = self.clips[ci]
        ts = [t for t in self.times if s + 0.3 <= t <= e - 0.3 and self.dets.get(t)]
        if not ts:
            return None
        mid = (s + e) / 2
        return max(ts, key=lambda t: (min(len(self.dets[t]), 10), -abs(t - mid)))

    # 3. Following
    def _follow(self, times: list[float], start_box, ref) -> dict[float, np.ndarray]:
        out: dict[float, np.ndarray] = {}
        last = np.asarray(start_box[:4], np.float32)
        vel = np.zeros(2, np.float32)
        miss = 0
        for t in times:
            h = max(last[3] - last[1], 1.0)
            cx, cy = (last[0] + last[2]) / 2 + vel[0] * (miss + 1), (last[1] + last[3]) / 2 + vel[1] * (miss + 1)
            best, best_cost, best_j = None, 1e9, None
            for b, j in self.dets.get(t, []):
                bh = max(b[3] - b[1], 1.0)
                dist = math.hypot((b[0] + b[2]) / 2 - cx, (b[1] + b[3]) / 2 - cy) / h
                if dist > 0.9 + 0.35 * miss:
                    continue
                size = abs(math.log(bh / h))
                if size > 0.45:
                    continue
                app = _apart(j, ref)
                if app > APP_MAX:
                    continue
                cost = dist + 1.6 * app + size
                if cost < best_cost:
                    best, best_cost, best_j = b, cost, j
            if best is None:
                miss += 1
                if miss > MAX_MISS:
                    break
                continue
            nb = np.asarray(best[:4], np.float32)
            step = np.array([(nb[0] + nb[2] - last[0] - last[2]) / 2,
                             (nb[1] + nb[3] - last[1] - last[3]) / 2], np.float32) / (miss + 1)
            vel = 0.6 * vel + 0.4 * step
            last, miss = nb, 0
            out[t] = nb
            if best_cost < 0.6:                      # sure of it: let the look adapt (light, angle)
                ref = cv2.addWeighted(ref, 0.85, best_j, 0.15, 0)
        return out

    def _build(self) -> None:
        self.track = {}
        for ci, anchors in self.anchors.items():
            s, e = self.clips[ci]
            ts = [t for t in self.times if s <= t <= e]
            # Each moment from the anchor nearest in time that reached it.
            got: dict[float, tuple[float, np.ndarray]] = {}
            for ta, k in anchors:
                b, j = self.dets[ta][k]
                seg = {ta: np.asarray(b[:4], np.float32)}
                seg.update(self._follow([t for t in ts if t > ta], b, j))
                seg.update(self._follow([t for t in reversed(ts) if t < ta], b, j))
                for t, box in seg.items():
                    if t not in got or abs(t - ta) < got[t][0]:
                        got[t] = (abs(t - ta), box)
            for t, (_d, box) in got.items():
                self.track[t] = box
        self._sorted = sorted(self.track)

    # 4. Where, and marking
    def box_at(self, t: float, tol: float = 0.12):
        if not self.track:
            return None
        import bisect
        ks = self._sorted
        i = bisect.bisect_left(ks, t)
        cands = [ks[j] for j in (i - 1, i) if 0 <= j < len(ks)]
        # Never across a cut: the nearest tracked moment must be in t's clip.
        clip = next(((s, e) for s, e in self.clips if s <= t <= e), None)
        best = None
        for k in cands:
            if abs(k - t) <= tol and (clip is None or clip[0] <= k <= clip[1]):
                if best is None or abs(k - t) < abs(best - t):
                    best = k
        if best is None:
            # Between two tracked moments a tenth of a second apart: in between.
            if len(cands) == 2 and cands[1] - cands[0] <= 2.5 * STEP and cands[0] <= t <= cands[1] \
                    and (clip is None or clip[0] <= cands[0] and cands[1] <= clip[1]):
                a, b = self.track[cands[0]], self.track[cands[1]]
                w = (t - cands[0]) / max(cands[1] - cands[0], 1e-6)
                return a * (1 - w) + b * w
            return None
        return self.track[best]

    def snap(self, frame: np.ndarray, t: float):
        """The player's box in this very frame: the person found in it that
        overlaps where the track says they are. None when no one does (a pan
        between two tracked moments, say): better no marker than one on the
        floor or on someone else."""
        b = self.box_at(t)
        if b is None:
            return None
        try:
            found = people(frame)
        except Exception:
            return None
        best, best_iou = None, 0.35
        for d in found:
            ix1, iy1 = max(b[0], d[0]), max(b[1], d[1])
            ix2, iy2 = min(b[2], d[2]), min(b[3], d[3])
            inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
            union = (b[2] - b[0]) * (b[3] - b[1]) + (d[2] - d[0]) * (d[3] - d[1]) - inter
            iou = inter / union if union > 0 else 0.0
            if iou > best_iou:
                best, best_iou = d[:4], iou
        return best

    def draw(self, frame: np.ndarray, t: float) -> np.ndarray:
        b = self.snap(frame, t)
        if b is None:
            return frame
        img = frame.copy()
        x1, y1, x2, y2 = [int(v) for v in b]
        h = img.shape[0]
        th = max(2, int(h / 250))
        cx, bw = (x1 + x2) // 2, max(x2 - x1, 10)
        cv2.ellipse(img, (cx, y2), (int(bw * 0.7), max(int(bw * 0.22), 4)), 0, 0, 360, MARK, th)
        label = f"#{self.focus.get('no')}"
        fs = max(0.6, h / 1000)
        (tw, tht), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, th)
        top = max(y1 - 10, tht + 6)
        cv2.rectangle(img, (cx - tw // 2 - 4, top - tht - 6), (cx + tw // 2 + 4, top + 2), MARK, -1)
        cv2.putText(img, label, (cx - tw // 2, top - 2), cv2.FONT_HERSHEY_SIMPLEX, fs, (0, 0, 0), th)
        return img

    def tracked_share(self, clip_index: int) -> float:
        s, e = self.clips[clip_index]
        ts = [t for t in self.times if s <= t <= e]
        return sum(1 for t in ts if t in self.track) / len(ts) if ts else 0.0


# ── Frames, for the coach and for the model ────────────────────────────────

def read_frames(video_path: str, times) -> dict[float, np.ndarray]:
    out: dict[float, np.ndarray] = {}
    cap = cv2.VideoCapture(video_path)
    try:
        for t in sorted(set(times)):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, f = cap.read()
            if ok:
                out[t] = f
    finally:
        cap.release()
    return out


def jpeg(frame: np.ndarray, max_edge: int = 1280, quality: int = 82) -> bytes:
    h, w = frame.shape[:2]
    if max(h, w) > max_edge:
        s = max_edge / max(h, w)
        frame = cv2.resize(frame, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else b""


def crop(frame: np.ndarray, box) -> bytes:
    """The player cut out of the full-size frame, for reference."""
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = [int(v) for v in box[:4]]
    bw, bh = x2 - x1, y2 - y1
    x1, x2 = max(0, x1 - bw // 5), min(w, x2 + bw // 5)
    y1, y2 = max(0, y1 - bh // 10), min(h, y2 + bh // 20)
    c = frame[y1:y2, x1:x2]
    if c.size == 0:
        return b""
    if c.shape[0] < 320:
        s = 320 / c.shape[0]
        c = cv2.resize(c, (int(c.shape[1] * s), 320), interpolation=cv2.INTER_CUBIC)
    return jpeg(c, max_edge=640, quality=88)


# ── Asking which box is the player ─────────────────────────────────────────

def anchor_prompt(focus: dict, refs: int = 0) -> str:
    if refs:
        return (
            f"Find ONE basketball player: {focus['uni']} #{focus['no']}. The first {refs} image(s) are "
            "REFERENCES: that player, picked out by their coach. In each FRAME after them every person "
            "found is drawn with a green numbered box. For each frame, say which box is the SAME player "
            "as the references. Match what does not change from clip to clip: jersey colour and number "
            "(where readable), build and height, hair, shoes and socks, sleeves, bands and other gear. "
            "Skin colour and faces are not used. Teammates wear the same jersey, so the jersey alone is "
            "not enough: answer only when the rest matches too. If they are not in the frame, the box "
            "covers two people, or you are not sure, answer null. A wrong box puts someone else's game "
            "on this player, so when in doubt, null.\n"
            'Reply with only JSON: {"frames": [{"f": 1, "box": 3}, {"f": 2, "box": null}, ...]} with one '
            "entry for every frame."
        )
    return (
        f"Find ONE basketball player: the one in {focus['uni']} with jersey number {focus['no']}. In "
        "each frame below every person found is drawn with a green numbered box. For each frame, say "
        f"which box is {focus['uni']} #{focus['no']}, but ONLY if you can actually read the number "
        f"{focus['no']} on their jersey in that frame. If the number is not readable, or they are not "
        "in the frame, or the box covers two people, answer null. A wrong box puts someone else's "
        "game on this player, so when in doubt, null.\n"
        'Reply with only JSON: {"frames": [{"f": 1, "box": 3}, {"f": 2, "box": null}, ...]} with one '
        "entry for every frame."
    )


def parse_anchors(text: str) -> dict[int, int]:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except (ValueError, TypeError):
        return {}
    out: dict[int, int] = {}
    for fr in data.get("frames") or []:
        try:
            f = int(fr.get("f"))
            b = fr.get("box")
            if b is None:
                continue
            out[f] = int(b)
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def find_anchors(tracker: Tracker, video_path: str, clips, ask, refs: list[bytes] | None = None) -> list[int]:
    """Ask the model, a few clips at a time, which box is the player, then
    follow them. `ask(content) -> str` is one model call. `refs` are crops of
    the player the coach picked. Returns the clips still without an anchor
    that had people in them: the ones to ask the coach about."""
    refs = [r for r in (refs or []) if r][:3]
    want = [(ci, t) for ci, t in tracker.anchor_times(clips) if ci not in tracker.taps]
    if not want:
        tracker.set_anchors({})
        return [ci for ci in range(len(clips)) if ci not in tracker.anchored and tracker.busiest(ci) is not None]
    frames: dict[float, np.ndarray] = {}
    cap = cv2.VideoCapture(video_path)
    try:
        for _ci, t in want:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, f = cap.read()
            if ok:
                frames[t] = f
    finally:
        cap.release()
    picks: dict[tuple[int, float], int] = {}
    by_clip: dict[int, list[float]] = {}
    for ci, t in want:
        if t in frames:
            by_clip.setdefault(ci, []).append(t)
    order = sorted(by_clip)
    for b in range(0, len(order), CLIPS_PER_CALL):
        content: list[dict] = [{"type": "text", "text": anchor_prompt(tracker.focus, len(refs))}]
        for r in refs:
            content.append({"type": "text", "text": "REFERENCE"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                        "data": base64.standard_b64encode(r).decode()}})
        index: dict[int, tuple[int, float]] = {}
        n = 0
        for ci in order[b:b + CLIPS_PER_CALL]:
            for t in by_clip[ci]:
                n += 1
                index[n] = (ci, t)
                content.append({"type": "text", "text": f"FRAME {n}"})
                content.append({"type": "image", "source": {
                    "type": "base64", "media_type": "image/jpeg",
                    "data": base64.standard_b64encode(tracker.labelled(frames[t], t)).decode()}})
        try:
            got = parse_anchors(ask(content))
        except Exception:
            got = {}
        for f, box in got.items():
            if f in index:
                picks[index[f]] = box
    tracker.set_anchors(picks)
    return [ci for ci in range(len(clips)) if ci not in tracker.anchored and tracker.busiest(ci) is not None]


# ── The whole of it, across the films of one report ────────────────────────

FIRST_ASK = 4            # frames shown to the coach first: one each from the first clips
SECOND_ASK = 8           # clips asked about again, at most


def _requests(trackers, paths, picks):
    """[(film, clip index, t)] as what the coach is shown."""
    out = []
    for f, ci, t in picks:
        fr = read_frames(paths[f], [t]).get(t)
        if fr is None:
            continue
        out.append({"film": f, "clip_index": ci, "t": t, "image": jpeg(fr),
                    "boxes": trackers[f].boxes_norm(t), "_frame": fr})
    return out


def run(trackers: dict, paths: list[str], film_clips: list, ask_model, ask_coach=None,
        clip_numbers=None, known_refs: list[bytes] | None = None, on_refs=None) -> dict:
    """Find the player in every clip of every tracked film.

    `ask_model(content) -> str` is one model call. `ask_coach(round, requests)
    -> {request index: box number (1-based) or None}` shows the coach frames
    and waits for their taps (None when there is no one to ask).
    `clip_numbers(film, clip index) -> int` is how clips are numbered for the
    coach. `known_refs` are pictures of the player from earlier films (the
    coach's past taps and confirmations): with them the coach is not asked
    first, only about clips the model could not settle. `on_refs(crops)` gets
    the new taps' crops, to remember for next time.
    Returns what happened, for the report and the logs.
    """
    num = clip_numbers or (lambda f, ci: ci + 1)
    known = [r for r in (known_refs or []) if r][-3:]
    refs: list[bytes] = []
    asked = tapped = 0

    def ask(round_no, picks):
        nonlocal asked, tapped
        reqs = _requests(trackers, paths, picks)
        if not reqs or not ask_coach:
            return
        asked += len(reqs)
        shown = [{k: v for k, v in r.items() if k != "_frame"} | {"clip": num(r["film"], r["clip_index"])}
                 for r in reqs]
        try:
            got = ask_coach(round_no, shown) or {}
        except Exception:
            got = {}
        for i, r in enumerate(reqs):
            k = got.get(i)
            if not k:
                continue
            tr = trackers[r["film"]]
            if 1 <= int(k) <= len(tr.dets.get(r["t"], [])):
                tapped += 1
                tr.add_tap(r["clip_index"], r["t"], int(k) - 1)
                b, _j = tr.dets[r["t"]][int(k) - 1]
                c = crop(r["_frame"], b)
                if c:
                    refs.append(c)

    # 1. The coach picks the player out, once, in one of the first clips
    #    (not when the app already knows how they look).
    first = []
    for f in sorted(trackers):
        tr = trackers[f]
        tr.clips = list(film_clips[f] or [])
        for ci in range(len(tr.clips)):
            if len(first) >= FIRST_ASK:
                break
            t = tr.busiest(ci)
            if t is not None:
                first.append((f, ci, t))
    if ask_coach and first and not known:
        ask(1, first)

    # 2. The model finds them in the rest, from those references (or, with no
    #    tap, from a readable number alone).
    unresolved = []
    use = (refs + known)[:3]
    for f in sorted(trackers):
        left = find_anchors(trackers[f], paths[f], film_clips[f] or [], ask_model, use)
        unresolved += [(f, ci) for ci in left]

    # 3. Clips it could not settle go back to the coach, once.
    if ask_coach and (refs or known) and unresolved:
        picks = []
        for f, ci in unresolved[:SECOND_ASK]:
            t = trackers[f].busiest(ci)
            if t is not None:
                picks.append((f, ci, t))
        ask(2, picks)

    if on_refs and refs:
        try:
            on_refs(refs[:2])
        except Exception:
            pass
    clips_total = sum(len(film_clips[f] or []) for f in trackers)
    found = sum(len(trackers[f].anchored) for f in trackers)
    return {"asked": asked, "tapped": tapped, "clips": clips_total, "found": found, "knew": bool(known)}
