"""Why does each annotated public witness lose pixels? Offline diagnosis, aggregates only.

Runs the same replay as validate_progressive.py (same arguments) and attributes every
damaged public witness of every published frame to one cause, plus OCR scheduling
counters. Never prints text, only categories, states and counts.
"""
from collections import Counter, defaultdict
import sys

import numpy as np

sys.path[:0] = ["tools", "src"]
import streamguard.live.coverage as C  # noqa: E402
import streamguard.live.engine as E  # noqa: E402
from streamguard.core.geometry import Rect  # noqa: E402
import validate_progressive as V  # noqa: E402
from visual_truth import regions, retained  # noqa: E402

CLIP = sys.argv[sys.argv.index("--truth") + 1]
motion_of = {}
causes, per_witness, states_seen = Counter(), defaultdict(Counter), Counter()
shapes = defaultdict(Counter)
timeline = defaultdict(list)
analyzers = []

_base = C.base


def base(frame, decision, kind, events=None, compensate=True, motion_result=None, out_motion=None):
    kept = [] if out_motion is None else out_motion
    result = _base(frame, decision, kind, events, compensate, motion_result, kept)
    if kept:
        motion_of[frame.frame_id] = kept[-1]
        if len(motion_of) > 64:
            motion_of.pop(next(iter(motion_of)))
    return result


C.base = base
E.base = base
_compose = E.compose


def owner(analysis, r):
    """Overlapping regions of an analysis and their states (>= 30 % of the witness)."""
    out = []
    if analysis is None:
        return out
    st = analysis.states if len(analysis.states) == len(analysis.rects) else (None,) * len(analysis.rects)
    for box, s in zip(analysis.rects, st):
        if box.intersection(r).area >= .3 * r.area:
            out.append((box, s))
    return out


def classify(frame, decision, state, out):
    private, public = regions(CLIP, frame.frame_id)
    for k, t in enumerate(public):
        r = Rect(*t)
        if state is C.State.BLOCKED or out is None:
            cause = "slate:" + (decision.reason or "motion")
        else:
            src, dst = frame.image[r.to_slices()], out[r.to_slices()]
            f = retained(src, dst)
            if f is None:
                continue
            if f == 1:
                cause = "preserved"
            else:
                legible = f >= .9
                mres = motion_of.get(frame.frame_id)
                own_a = owner(decision.anchor, r)
                own_f = owner(decision.future, r) if decision.future is not None else []
                masked = [m for m in decision.masks if m.pad(max(4, m.h // 2)).intersection(r).area > 0]
                if not own_a and not masked:
                    if mres and mres[2] is not None and np.any(mres[2][r.to_slices()]):
                        cause = "carry_only"
                    elif mres and mres[1] is not None and np.any(mres[1][r.to_slices()]):
                        cause = "motion_residual_undetected"
                    else:
                        cause = "alias_or_other"
                elif not own_a and masked:
                    cause = "neighbour_mask"  # padded mask of another region
                else:
                    sa = {s.value if s else "none" for _, s in own_a}
                    sf = {s.value if s else "none" for _, s in own_f}
                    for v in sa:
                        states_seen[v] += 1
                    for box, _ in own_a:
                        shapes[t][(box.w >= 1.7 * box.h and 8 <= box.h <= 128 and box.w <= 768,
                                   box.w // 32, box.h // 8)] += 1
                    if sa == {"confirmed_ui"}:
                        if decision.future is None:
                            cause = "confirmed_but_neighbour_mask" if masked else "confirmed_damaged"
                        elif sf != {"confirmed_ui"}:
                            cause = "confirmed_one_side:" + ",".join(sorted(sf))
                        elif masked:
                            raw = [m for m in masked if m.intersection(r).area > 0]
                            kinds = set()
                            for m in masked:
                                sm = dict(zip(decision.anchor.rects, decision.anchor.states)).get(m)
                                sm = sm or dict(zip(decision.future.rects, decision.future.states)).get(m)
                                kinds.add(sm.value if sm else "none")
                            cause = ("confirmed_overlap_mask:" + ("raw" if raw else "pad") + ":"
                                     + ",".join(sorted(kinds)))
                        else:
                            cause = "confirmed_motion_pixels"
                    else:
                        worst = sorted(sa - {"confirmed_ui"})[0]
                        cause = "state:" + worst
                if legible and cause != "preserved":
                    causes["legible_but_damaged"] += 1
        causes[cause.split(":")[0] if cause.startswith("slate") else ":".join(cause.split(":")[:2])] += 1
        per_witness[t][cause] += 1
        timeline[t].append((frame.frame_id, cause[:24]))


def compose(frame, decision, kind, events=None, placements=None, **kw):
    state, out = _compose(frame, decision, kind, events, placements, **kw)
    try:
        classify(frame, decision, state, out)
    except Exception as exc:  # diagnosis must never alter the run
        causes["diag_error:" + type(exc).__name__] += 1
    return state, out


E.compose = compose
_init = V.ProgressiveAnalyzer.__init__


def init(self, *a, **k):
    _init(self, *a, **k)
    self.trace = []
    analyzers.append(self)


V.ProgressiveAnalyzer.__init__ = init
sys.argv = ["validate_progressive.py"] + sys.argv[1:]
try:
    V.main()
finally:
    total = sum(causes.values())
    print("public_causes", dict(causes.most_common()), "total", total)
    for t, c in sorted(per_witness.items()):
        print("witness", t, dict(c.most_common(8)))
        print("  boxes(eligible,w/32,h/8)", dict(shapes[t].most_common(4)))
    for an in analyzers:
        reads = defaultdict(Counter)
        for pts, box, st, cat in an.trace:
            for t in {tuple(x) for x in regions(CLIP, 0)[1]} | set(per_witness):
                r = Rect(*t)
                if box.intersection(r).area >= .3 * r.area:
                    reads[t][(st, cat[0] if cat else None, cat[2] if cat else None)] += 1
        for t in sorted(per_witness):
            print("reads", t, dict(reads[t].most_common(5)))
        import os
        if os.environ.get("TIMELINE"):
            want = tuple(int(v) for v in os.environ["TIMELINE"].split(","))
            for pts, box, st, cat in an.trace:
                if box.intersection(Rect(*want)).area >= .3 * Rect(*want).area:
                    print("  read", int(pts), st, cat[0] if cat else None, cat[1] if cat else None)
            print("  causes", timeline[want])
        regs = list(an.regions.values())
        rd = Counter(min(v[1], 10) for v in regs)
        print("region_reads_hist", dict(sorted(rd.items())), "best_streak_hist",
              dict(sorted(Counter(min(v[4], 10) for v in regs).items())))
        keys = [k for k in an.counts if k.startswith(("job", "ocr_ms", "first_read"))]
        print("counts", {k: v for k, v in an.counts.items() if not k.startswith(("job", "ocr_ms", "first_read"))})
        print("groups", dict(an._groups.counts))
        print("sched", {k: round(an.counts[k], 1) for k in sorted(keys)})
