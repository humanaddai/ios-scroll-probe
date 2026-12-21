"""Cut pictures out of each recording: python frames.py FOLDER

top.png = 1 s after navigation, swipeN.png = end of the pause after normal swipe N,
end.png = last frame.
"""
import json
import os
import subprocess
import sys


def cut(folder):
    meta = json.load(open(os.path.join(folder, "meta.json")))
    log = json.load(open(os.path.join(folder, "log.json")))
    video = os.path.join(folder, "video.mp4")
    pts = [float(x.strip().strip(",")) for x in subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time",
         "-of", "csv=p=0", video], text=True).split() if x.strip(",")]
    start = meta["record_started"]
    marks = {label: t for t, label in meta["marks"]}
    starts = [(log["timeOrigin"] + t[1]) / 1000 for t in log["touches"] if t[0] == "touchstart"]
    want = {"top": marks["navigate"] + 1.0}
    for i in range(8):
        if i + 1 < len(starts):
            want["swipe%d" % (i + 1)] = starts[i + 1] - 0.03
    want["end"] = start + pts[-1]
    for name, when in want.items():
        t = when - start
        n = max([i for i, p in enumerate(pts) if p <= t + 0.001], default=0)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video, "-vf", "select=eq(n\\,%d)" % n,
                        "-frames:v", "1", "-update", "1", os.path.join(folder, name + ".png")], check=True)


root = sys.argv[1]
for name in sorted(os.listdir(root)):
    d = os.path.join(root, name)
    if os.path.isfile(os.path.join(d, "log.json")):
        try:
            cut(d)
        except Exception as e:
            print("frames failed for %s: %s: %s" % (name, type(e).__name__, e))
