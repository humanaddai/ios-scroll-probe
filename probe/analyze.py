"""Summarise an unpacked result folder: python analyze.py FOLDER"""
import json
import os
import statistics
import sys


def pct(vals, p):
    s = sorted(vals)
    return s[min(len(s) - 1, int(round(p * (len(s) - 1))))]


def num(text):
    try:
        return float(str(text).split(",")[0])
    except ValueError:
        return None


def analyse(folder):
    meta = json.load(open(os.path.join(folder, "meta.json")))
    log = json.load(open(os.path.join(folder, "log.json")))
    rows, touches = log["rows"], log["touches"]
    starts = [t for t in touches if t[0] == "touchstart"]
    ends = [t for t in touches if t[0] != "touchstart"]
    out = {"ended": meta.get("ended"), "extra_swipes": meta.get("extra_swipes"),
           "page_height": meta["page"]["height"], "canvases": meta["page"]["canvases"],
           "errors": len(log["errors"]), "error_text": [e[1] for e in log["errors"]][:5],
           "layout_shift_supported": log["shiftSupported"], "layout_shifts": len(log["shifts"]),
           "touches": len(starts), "frames": len(rows)}
    if not starts:
        return out
    first, last = starts[0][1], ends[-1][1] + 1500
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

    ats = [(r[0], num(r[5]), r[1]) for r in act if r[5] != ""]
    ats = [a for a in ats if a[1] is not None]
    if len(ats) > 2:
        d = [abs(b[1] - a[1]) for a, b in zip(ats, ats[1:])]
        nz = [x for x in d if x > 0]
        med = statistics.median(nz) if nz else 0
        # A jump is a change far bigger than usual while the page itself barely moved that frame.
        odd = [[round(b[0]), a[1], b[1], round(abs(b[2] - a[2]))] for a, b in zip(ats, ats[1:])
               if med and abs(b[1] - a[1]) > 8 * med and b[0] - a[0] < 25]
        out["canvas_at"] = {"min": min(a[1] for a in ats), "max": max(a[1] for a in ats),
                            "median_step": round(med, 4), "max_step": round(max(d), 4),
                            "jumps": len(odd), "first_jumps": odd[:5]}
    else:
        out["canvas_at"] = None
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
