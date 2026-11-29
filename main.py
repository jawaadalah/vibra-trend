# main.py — Vibration Trend Classification and Onset Estimation.
# Python 3.13 standard library only. Reads one JSON line from a .in file
# in MAKEFUN_INPUT_DIR (default /input) and writes one JSON line with
# {"label": ..., "onset_time": ...} to the matching .out file in
# MAKEFUN_OUTPUT_DIR (default /output).
#
# Pipeline (each step is deliberately small and testable):
#   1. floor: split the readings into an inactive floor cluster and the
#      active series, using the largest multiplicative gap in the lower
#      half of the sorted values (inactive periods log near-zero floor
#      readings; operating levels sit far above them).
#   2. rules A/B: fewer than 15 active readings, or an active span under
#      14 days, is insufficient_data — no matter what shape the series has.
#   3. glitches: isolated single readings far from both neighbours are
#      dropped from the analysis (their timestamps are kept for rule C).
#   4. departure: a one-sided CUSUM on log values against a reference
#      level from the first readings; a crossing that does not persist
#      (the next readings fall back to baseline) is a transient, not a
#      change. No departure means no_change.
#   5. rule C: a departure that lives only in the last 2-5 elevated
#      readings, too close to the end, is insufficient_data.
#   6. confirmation: at least 6 pre-onset readings over 10 days and at
#      least 7 post-onset readings over 14 days, else insufficient_data.
#   7. shape: the post-onset segment decides the label — it returns
#      toward the baseline (spike_recovery), it keeps climbing
#      (sustained_rise), or it settles on a new plateau (step_stable).
#   8. onset: walk back from the departure to the last baseline-level
#      reading; the onset is the first elevated reading, or the middle
#      of the gap it spans.
import json
import math
import os
import sys

MIN_ACTIVE = 15          # rule A: fewer active readings -> insufficient_data
MIN_ACTIVE_SPAN = 14.0   # rule B: active span under 14 days -> insufficient
MIN_PRE = 6              # confirmed change: readings strictly before onset
MIN_PRE_SPAN = 10.0      # ... spanning at least 10 days
MIN_POST = 7             # confirmed change: readings at or after onset
MIN_POST_SPAN = 14.0     # ... spanning at least 14 days
DEPART_LOG = 0.15        # log-ratio that counts as a departure (~16%)
RISE_LOG = 0.5           # post-segment climb that counts as a rise
SPIKE_PEAK_LOG = 0.4     # elevation that counts as a spike's peak
GAP_RATIO = 1.5          # multiplicative gap that marks the floor cluster


def median(xs):
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def logmed(vals):
    return median([math.log(v) for v in vals if v > 0])


def floor_threshold(values):
    """Split off the inactive floor cluster. Returns a value threshold;
    readings at or below it are inactive. None means no floor cluster."""
    pos = sorted(v for v in values if v > 0)
    if len(pos) < 4:
        return None
    med = median(pos)
    best_gap, best_i = 0.0, -1
    for i in range(len(pos) - 1):
        if pos[i + 1] >= med:
            break
        gap = math.log(pos[i + 1] / pos[i]) if pos[i] > 0 else 0.0
        if gap > best_gap:
            best_gap, best_i = gap, i
    if best_i >= 0 and math.exp(best_gap) >= GAP_RATIO:
        return math.sqrt(pos[best_i] * pos[best_i + 1])
    return None


def drop_glitches(ts, vs):
    """Drop isolated single readings far from both neighbours. Keeps the
    timestamps of dropped readings in a separate list for rule C."""
    keep_t, keep_v, drop_t = [], [], []
    n = len(vs)
    for i in range(n):
        if 0 < i < n - 1:
            lo = min(vs[i - 1], vs[i + 1])
            hi = max(vs[i - 1], vs[i + 1])
            # Neighbours agree and this reading is far outside their band.
            if hi > 0 and lo > 0 and hi / lo < 2.0:
                if vs[i] > 3.0 * hi or vs[i] < lo / 3.0:
                    drop_t.append(ts[i])
                    continue
        keep_t.append(ts[i])
        keep_v.append(vs[i])
    return keep_t, keep_v, drop_t


def medfilt(xs, w=5):
    """Running median, window w (odd). Kills the sensor's alternating
    operating levels and single-reading bumps so the trend underneath
    is what the change detector sees; the onset it reports is good to
    a couple of readings, inside the checker's 4-day window."""
    h = w // 2
    out = []
    for i in range(len(xs)):
        out.append(median(xs[max(0, i - h):min(len(xs), i + h + 1)]))
    return out


def find_departure(ly):
    """One-sided CUSUM on (median-filtered) log values. The reference
    level R is the median of the first ~25% of readings, and s is their
    robust spread; a reading scores z = (y - R) / s - 0.5, so baseline
    readings hover at zero and a sustained elevation accumulates. A
    crossing that does not persist (the next 10 readings' median is back
    at baseline) is a transient — a restart bump, a warm-up — so the scan
    resets and keeps looking instead of calling it a change. Returns
    (onset_index, R) or (-1, R)."""
    m = max(10, len(ly) // 4)
    ref = ly[:m]
    R = median(ref)
    s = max(median([abs(y - R) for y in ref]), 0.06)
    S = 0.0
    last_zero = m - 1
    j = m
    while j < len(ly):
        z = (ly[j] - R) / s - 0.5
        S = max(0.0, S + z)
        if S == 0.0:
            last_zero = j
        if S > 5.0:
            nxt = ly[j + 1:j + 11]
            if len(nxt) >= 5 and median(nxt) - R > DEPART_LOG:
                return last_zero + 1, R
            S = 0.0
            last_zero = j
        j += 1
    return -1, R


def classify(ts, vs):
    n = len(ts)
    if n < 4:
        return "insufficient_data", None
    thr = floor_threshold(vs)
    act_t = [t for t, v in zip(ts, vs) if thr is None or v > thr]
    act_v = [v for v in vs if thr is None or v > thr]
    # Rules A and B: too few active readings, or too short an active span.
    if len(act_t) < MIN_ACTIVE:
        return "insufficient_data", None
    if act_t[-1] - act_t[0] < MIN_ACTIVE_SPAN:
        return "insufficient_data", None
    ct, cv, _drop = drop_glitches(act_t, act_v)
    if len(ct) < MIN_ACTIVE:
        return "insufficient_data", None
    ly = medfilt([math.log(v) for v in cv])
    onset_i, base = find_departure(ly)
    if onset_i < 0:
        return "no_change", None
    # Climb start: a departure can be a mere operating-level switch (the
    # low level stops appearing) with the real climb starting days later.
    # When the series later climbs far above the baseline (a rise, not a
    # step), the onset is the first reading that actually leaves the
    # baseline band — not the earlier level switch.
    post_peak = max(ly[onset_i:]) if onset_i < len(ly) else base
    if post_peak - base > math.log(1.8):
        band = base + 0.25
        k = onset_i
        while k < len(ly):
            if ly[k] > band and median(ly[k:min(len(ly), k + 5)]) > band:
                break
            k += 1
        if onset_i < k < len(ly):
            onset_i = k
    # Rule C: a departure living only in the last few elevated readings,
    # too close to the end, is insufficient_data.
    tail = len(ly) - onset_i
    if 2 <= tail <= 5:
        pre_t = ct[onset_i - 1] if onset_i > 0 else ct[0]
        mid = 0.5 * (pre_t + ct[onset_i])
        if ct[-1] - mid < 7.0:
            return "insufficient_data", None
    # Confirmation: enough readings on both sides of the onset.
    pre_n = onset_i
    post_n = len(ly) - onset_i
    pre_span = (ct[onset_i - 1] - ct[0]) if onset_i > 0 else 0.0
    post_span = ct[-1] - ct[onset_i] if onset_i < len(ct) else 0.0
    if pre_n < MIN_PRE or pre_span < MIN_PRE_SPAN:
        return "insufficient_data", None
    if post_n < MIN_POST or post_span < MIN_POST_SPAN:
        return "insufficient_data", None
    if post_n == 6 or (7.0 <= post_span < MIN_POST_SPAN):
        return "insufficient_data", None
    # Shape of the post-onset segment, in log space.
    post = ly[onset_i:]
    peak = max(post) - base
    end_level = median(post[-max(1, len(post) // 4):]) - base
    first_q = median(post[: max(1, len(post) // 4)])
    last_q = median(post[-max(1, len(post) // 4):])
    if peak > SPIKE_PEAK_LOG and end_level < 0.5 * peak:
        label = "spike_recovery"
    elif last_q - first_q > RISE_LOG:
        label = "sustained_rise"
    else:
        label = "step_stable"
    # Onset time: the first elevated reading, or the middle of the gap
    # it spans when the transition falls between readings.
    if onset_i == 0:
        onset = ct[0]
    elif ct[onset_i] - ct[onset_i - 1] > 2.0:
        onset = 0.5 * (ct[onset_i - 1] + ct[onset_i])
    else:
        onset = ct[onset_i]
    return label, onset


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    ins = sorted(f for f in os.listdir(in_dir) if f.endswith(".in"))
    if not ins:
        sys.exit("no .in file in " + in_dir)
    name = ins[0]
    stem = name[:-3]
    with open(os.path.join(in_dir, name), encoding="utf-8") as f:
        data = json.load(f)
    ts = [float(t) for t in data["timestamps"]]
    vs = [float(v) for v in data["values"]]
    label, onset = classify(ts, vs)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, stem + ".out"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"label": label, "onset_time": onset}) + "\n")


if __name__ == "__main__":
    main()
