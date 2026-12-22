"""Summarise an unpacked result folder: python analyze.py FOLDER"""
import json
import os
import statistics
import sys


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def picture(log, act):
    """How the animated elements moved compared with the scroll position."""
    mode = log.get("mode")
    res = {"mode": mode, "elements": log.get("count"), "timelines_supported": log.get("timelines")}
    if mode not in ("ly", "ob"):
        return res
    # Smallest change that counts, per value: scale, x px, y px (or relative top px).
    tol = [0.002, 1.0, 1.0] if mode == "ly" else [1.0]
    names = ["m11", "m41", "m42"] if mode == "ly" else ["rel_top"]
    frames = [(r[0], r[1], r[2], {x[0]: x[1:] for x in r[5]}) for r in act]

    # Usual movement per scrolled pixel for each element and value.
    rates = {}
    for a, b in zip(frames, frames[1:]):
        ds = abs(b[1] - a[1])
        if ds > 3:
            for k in set(a[3]) & set(b[3]):
                for j in range(len(tol)):
                    rates.setdefault((k, j), []).append(abs(b[3][k][j] - a[3][k][j]) / ds)
    usual = {k: pct(v, .95) for k, v in rates.items()}

    still_since = frames[0][0]
    late, late_max, jumps, inner_changes, inner_moves = 0, 0.0, [], 0, []
    for a, b in zip(frames, frames[1:]):
        ds = abs(b[1] - a[1])
        if ds > 0.5:
            still_since = b[0]
        inner = abs(b[2] - a[2]) > 0.5
        inner_changes += inner
        changed, worst = 0.0, None
        for k in set(a[3]) & set(b[3]):
            for j in range(len(tol)):
                dv = abs(b[3][k][j] - a[3][k][j])
                if dv <= tol[j]:
                    continue
                if j or mode == "ob":
                    changed = max(changed, dv)
                else:
                    changed = max(changed, tol[j])
                allowed = 3 * usual.get((k, j), 0) * ds + (0.02 if names[j] == "m11" else 8)
                if dv > allowed and (worst is None or dv / allowed > worst[0]):
                    worst = (dv / allowed, k, names[j], round(dv, 3))
        if changed and ds <= 0.5 and b[0] - still_since > 60:
            late += 1
            late_max = max(late_max, changed)
        if worst:
            jumps.append({"scrollY": round(b[1]), "scroll_step": round(ds, 1), "element": worst[1],
                          "value": worst[2], "change": worst[3], "frame_ms": round(b[0] - a[0]),
                          "with_inner_change": bool(inner)})
        if inner and changed and ds <= 0.5:
            inner_moves.append([round(b[1]), round(a[2]), round(b[2]), round(changed, 1)])
    res["changes_after_scroll_stopped"] = {"frames": late, "max_px": round(late_max, 1)}
    res["jumps"] = {"count": len(jumps), "with_inner_change": sum(j["with_inner_change"] for j in jumps),
                    "first": jumps[:6]}
    res["inner_height"] = {"changes": inner_changes, "moved_picture_with_scroll_still": len(inner_moves),
                           "first": inner_moves[:5]}
    res["visible_elements_seen"] = len({k for f in frames for k in f[3]})
    return res


def analyse(folder):
    meta = json.load(open(os.path.join(folder, "meta.json")))
    log = json.load(open(os.path.join(folder, "log.json")))
    rows, touches = log["rows"], log["touches"]
    starts = [t for t in touches if t[0] == "touchstart"]
    ends = [t for t in touches if t[0] != "touchstart"]
    out = {"ended": meta.get("ended"), "extra_swipes": meta.get("extra_swipes"),
           "page_height": meta["page"]["height"],
           "timelines_supported": log.get("timelines"), "errors": len(log["errors"]), "error_text": [e[1] for e in log["errors"]][:5],
           "layout_shift_supported": log["shiftSupported"], "layout_shifts": len(log["shifts"]),
           "touches": len(starts), "frames": len(rows)}
    if not starts:
        return out
    first, last = starts[0][1], ends[-1][1] + 1500
    kinds = [t[0] for t in touches]
    out["touches_clean"] = kinds == ["touchstart", "touchend"] * len(starts)
    gaps = [touches[i + 1][1] - touches[i][1] for i in range(1, len(touches) - 1, 2)][:7]
    if gaps and out["touches_clean"]:
        out["pause_between_first_8_swipes_ms"] = round(statistics.median(gaps))
    act = [r for r in rows if first <= r[0] <= last]

    # Frames while the page is actually moving, and over the whole gesture window.
    every, moving = [], []
    for a, b in zip(act, act[1:]):
        dt = b[0] - a[0]
        every.append(dt)
        if abs(b[1] - a[1]) > 0.5:
            moving.append(dt)
    for label, v in (("interval_ms", every), ("interval_ms_scrolling", moving)):
        if v:
            out[label] = {"median": round(statistics.median(v), 1), "p95": round(pct(v, .95), 1),
                          "max": round(max(v), 1), "over_50ms": sum(1 for x in v if x > 50), "n": len(v)}

    # Momentum: distance scrolled after the finger lifts, before the next touch.
    after = []
    for e in ends:
        nxt = min([s[1] for s in starts if s[1] > e[1]], default=e[1] + 2000)
        win = [r for r in rows if e[1] <= r[0] < nxt]
        if win:
            after.append(round(win[-1][1] - e[2]))
    mags = [abs(a) for a in after]
    if mags:
        out["momentum_px_after_lift"] = {"median": statistics.median(mags), "max": max(mags),
                                         "lifts_over_20px": sum(1 for m in mags if m > 20), "lifts": len(mags),
                                         "first_8_swipes": after[:8]}

    for label, i in (("innerHeight", 2), ("vv_height", 3), ("vv_offsetTop", 4)):
        v = [r[i] for r in act if r[i] is not None]
        if v:
            out[label] = {"min": round(min(v), 1), "max": round(max(v), 1),
                          "changes": sum(1 for a, b in zip(v, v[1:]) if abs(a - b) > 0.5)}

    # Jumps: a big scroll step inside one normal frame, or movement against the finger's direction.
    jumps = []
    for a, b in zip(act, act[1:]):
        if b[0] - a[0] < 25 and abs(b[1] - a[1]) > 200:
            jumps.append([round(b[0]), round(a[1]), round(b[1])])
    out["scroll_jumps"] = {"count": len(jumps), "first": jumps[:5]}
    steps = [abs(b[1] - a[1]) for a, b in zip(act, act[1:])]
    out["max_scroll_step_px"] = round(max(steps)) if steps else 0

    out.update(picture(log, act))
    return out


def main(root):
    summary = {}
    info = os.path.join(root, "info.json")
    if os.path.exists(info):
        j = json.load(open(info))
        summary["device"] = "%s, %s" % (j.get("device"), j.get("runtime"))
    for name in sorted(os.listdir(root)):
        f = os.path.join(root, name)
        if not os.path.isdir(f):
            continue
        try:
            summary[name] = analyse(f)
        except Exception as e:
            summary[name] = {"failed": "%s: %s" % (type(e).__name__, e)}
    with open(os.path.join(root, "summary.json"), "w") as out:
        json.dump(summary, out, indent=1)
    for k, v in summary.items():
        print(k, json.dumps(v))


main(sys.argv[1])
