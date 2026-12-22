"""Drive Mobile Safari on an iOS Simulator with real touch gestures.

Everything that could identify a page goes into files under OUT (which is
encrypted before upload). The console only gets short labels.
"""
import base64
import functools
import http.server
import json
import os
import platform
import signal
import subprocess
import sys
import threading
import time
import traceback
import urllib.request

OUT = os.path.abspath(sys.argv[1])
UDID = sys.argv[2]
APPIUM = "http://127.0.0.1:4723"
CONTROL_PORT = 8765
os.makedirs(OUT, exist_ok=True)
LOG = open(os.path.join(OUT, "probe.log"), "a", buffering=1)


def say(msg):
    print(msg, flush=True)
    LOG.write("%.3f %s\n" % (time.time(), msg))


def req(method, path, body=None, timeout=900):
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(APPIUM + path, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return json.load(resp).get("value")
    except urllib.error.HTTPError as e:
        raise RuntimeError("HTTP %s on %s: %s" % (e.code, path, e.read().decode()[:2000]))


class Session:
    def __init__(self):
        caps = {
            "platformName": "iOS",
            "browserName": "Safari",
            "appium:automationName": "XCUITest",
            "appium:udid": UDID,
            "appium:noReset": True,
            "appium:newCommandTimeout": 900,
            "appium:wdaLaunchTimeout": 900000,
            "appium:simulatorStartupTimeout": 900000,
            "appium:wdaConnectionTimeout": 900000,
            "appium:webviewConnectTimeout": 120000,
            "appium:showSafariConsoleLog": True,
            "appium:waitForQuiescence": False,
            "appium:safariInitialUrl": "http://127.0.0.1:%d/blank.html" % CONTROL_PORT,
        }
        v = req("POST", "/session", {"capabilities": {"alwaysMatch": caps}})
        self.id = v["sessionId"]
        self.caps = v["capabilities"]
        self.one_call = False
        self.base = "/session/" + self.id
        self.post("/appium/settings", {"settings": {"waitForIdleTimeout": 0, "animationCoolOffTimeout": 0}})

    def post(self, path, body):
        return req("POST", self.base + path, body)

    def get(self, path):
        return req("GET", self.base + path)

    def native(self):
        self.post("/context", {"name": "NATIVE_APP"})

    def web(self):
        for _ in range(30):
            ctx = [c for c in self.get("/contexts") if str(c).startswith("WEBVIEW")]
            if ctx:
                self.post("/context", {"name": ctx[-1]})
                return
            time.sleep(1)
        raise RuntimeError("no web context")

    def js(self, script, *args):
        return self.post("/execute/sync", {"script": script, "args": list(args)})

    def gestures(self, x, swipes):
        """swipes: list of (y_from, y_to, move_ms, pause_after_ms).

        With one_call each swipe is its own finger path, offset in time, so the pauses are exact.
        (Several down/up pairs on one path get merged into overlapping touches, so never do that.)
        Otherwise each swipe is its own request and the pause is at least pause_after_ms.
        """
        def path(i, delay, y0, y1, ms):
            acts = [{"type": "pause", "duration": delay}] if delay else []
            acts += [
                {"type": "pointerMove", "duration": 0, "x": x, "y": y0, "origin": "viewport"},
                {"type": "pointerDown", "button": 0},
                {"type": "pointerMove", "duration": ms, "x": x, "y": y1, "origin": "viewport"},
                {"type": "pointerUp", "button": 0},
            ]
            return {"type": "pointer", "id": "finger%d" % i, "parameters": {"pointerType": "touch"}, "actions": acts}

        if self.one_call and len(swipes) > 1:
            paths, t = [], 0
            for i, (y0, y1, ms, pause) in enumerate(swipes):
                paths.append(path(i + 1, t, y0, y1, ms))
                t += ms + pause
            self.post("/actions", {"actions": paths})
            time.sleep(swipes[-1][3] / 1000)
        else:
            for y0, y1, ms, pause in swipes:
                self.post("/actions", {"actions": [path(1, 0, y0, y1, ms)]})
                time.sleep(pause / 1000)


LOGGER = r"""
if (window.__probe) return 'already';
var P = window.__probe = {rows: [], touches: [], shifts: [], errors: [], marks: [], shiftSupported: false,
  timeOrigin: performance.timeOrigin, started: performance.now()};
window.addEventListener('error', function (e) { P.errors.push([performance.now(), String(e.message || e.type)]); }, true);
window.addEventListener('unhandledrejection', function (e) { P.errors.push([performance.now(), 'rejection ' + String(e.reason)]); });
['touchstart', 'touchend', 'touchcancel'].forEach(function (t) {
  window.addEventListener(t, function (e) {
    var c = e.changedTouches[0];
    P.touches.push([t, performance.now(), window.scrollY, c ? c.clientY : null]);
  }, {passive: true, capture: true});
});
try {
  if (PerformanceObserver.supportedEntryTypes.indexOf('layout-shift') >= 0) {
    P.shiftSupported = true;
    new PerformanceObserver(function (l) {
      l.getEntries().forEach(function (s) { P.shifts.push([s.startTime, s.value, s.hadRecentInput]); });
    }).observe({type: 'layout-shift', buffered: true});
  }
} catch (e) {}
P.timelines = !!(window.CSS && CSS.supports('animation-timeline: view()'));
var ly = document.querySelectorAll('.ly'), ob = document.querySelectorAll('.ob');
P.mode = ly.length ? 'ly' : (ob.length ? 'ob' : 'none');
var els = P.mode === 'ly' ? ly : (P.mode === 'ob' ? ob : []);
P.count = els.length;
function shown(c) {
  var r = c.getBoundingClientRect();
  if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.top >= innerHeight || r.right <= 0 || r.left >= innerWidth) return false;
  if (c.checkVisibility) return c.checkVisibility({opacityProperty: true, visibilityProperty: true, checkOpacity: true, checkVisibilityCSS: true});
  var s = getComputedStyle(c);
  return s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
}
function items() {
  var out = [];
  for (var i = 0; i < els.length; i++) {
    var e = els[i];
    if (!shown(e)) continue;
    if (P.mode === 'ly') {
      var t = getComputedStyle(e).transform;
      var m = new DOMMatrixReadOnly(t === 'none' ? undefined : t);
      out.push([i, m.m11, m.m41, m.m42]);
    } else {
      var a = e.parentElement && e.parentElement.closest('[data-anchor]');
      if (a) out.push([i, e.getBoundingClientRect().top - a.getBoundingClientRect().top]);
    }
  }
  return out;
}
// Sample after the frame has rendered, so the page's own frame callbacks have already run.
var ch = new MessageChannel(), stamp = 0;
ch.port1.onmessage = function () {
  var v = window.visualViewport;
  P.rows.push([stamp, window.scrollY, window.innerHeight, v ? v.height : null, v ? v.offsetTop : null, items()]);
};
function tick() {
  stamp = performance.now();
  ch.port2.postMessage(0);
  requestAnimationFrame(tick);
}
requestAnimationFrame(tick);
return 'ok';
"""

STATE = """var d = document.documentElement;
return [window.scrollY, window.innerHeight, Math.max(d.scrollHeight, document.body ? document.body.scrollHeight : 0)];"""


def shot(path):
    subprocess.run(["xcrun", "simctl", "io", UDID, "screenshot", "--type=png", path],
                   check=True, stdout=subprocess.DEVNULL, stderr=LOG)


def run_page(s, name, url):
    d = os.path.join(OUT, name)
    os.makedirs(d, exist_ok=True)
    meta = {"name": name, "marks": []}
    video = os.path.join(d, "video.mp4")
    rec = subprocess.Popen(["xcrun", "simctl", "io", UDID, "recordVideo", "--codec", "h264", "--force", video],
                           stdout=LOG, stderr=subprocess.PIPE, text=True)
    started = threading.Event()

    def watch():
        for line in rec.stderr:
            if "Recording started" in line and not started.is_set():
                meta["record_started"] = time.time()
                started.set()
            LOG.write(line)

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    if not started.wait(120):
        rec.kill()
        raise RuntimeError("recording did not start")
    time.sleep(1)

    def mark(label):
        meta["marks"].append([time.time(), label])

    try:
        s.web()
        mark("navigate")
        s.js("var u = arguments[0]; setTimeout(function(){ window.location.href = u; }, 0); return 1;", url)
        time.sleep(6)
        s.web()
        meta["page"] = s.js("return {href: location.href, title: document.title, ready: document.readyState,"
                            " height: document.documentElement.scrollHeight, inner: [innerWidth, innerHeight],"
                            " dpr: devicePixelRatio, ua: navigator.userAgent, canvases: document.querySelectorAll('canvas').length,"
                            " textLength: (document.body.innerText || '').length};")
        if not meta["page"]["href"].startswith(url.split("#")[0].split("?")[0].rstrip("/")):
            raise RuntimeError("navigation did not land on the requested page")
        s.js(LOGGER)
        time.sleep(1)

        s.native()
        rect = s.get("/window/rect")
        meta["screen_points"] = rect
        x = int(rect["width"] * 0.5)
        low = int(rect["height"] * 0.80)  # finger start for upward swipes, above the toolbar

        mark("swipes")
        # One chain, so the 550 ms pauses are exact. Pictures are cut from the video afterwards.
        s.gestures(x, [(low, low - 420, 280, 550)] * 8)

        mark("flicks")
        s.gestures(x, [(low, low - 500, 90, 350)] * 4)
        time.sleep(1.5)

        mark("direction")
        down = (low - 420, low, 280, 550)  # finger moves down, page goes back up
        up = (low, low - 420, 280, 550)
        s.gestures(x, [down, up, down])
        time.sleep(1.0)

        mark("to_bottom")
        same, last, count, reason = 0, None, 0, "limit"
        while count < 90:
            s.web()
            y, inner, height = s.js(STATE)
            if y + inner >= height - 4:
                reason = "bottom"
                break
            same = same + 1 if last is not None and abs(y - last) < 2 else 0
            if same >= 4:
                reason = "stuck"
                break
            last = y
            s.native()
            s.gestures(x, [(low, low - 420, 280, 550)])
            count += 1
        meta["extra_swipes"] = count
        meta["ended"] = reason
        time.sleep(1.5)
        mark("end")
        s.web()
        meta["final_state"] = s.js(STATE)
        data = s.js("return JSON.stringify(window.__probe || null);")
        with open(os.path.join(d, "log.json"), "w") as f:
            f.write(data)
    finally:
        rec.send_signal(signal.SIGINT)
        try:
            rec.wait(120)
        except subprocess.TimeoutExpired:
            rec.kill()
        watcher.join(10)
        with open(os.path.join(d, "meta.json"), "w") as f:
            json.dump(meta, f, indent=1)


def clean_touches(touches, expected):
    kinds = [t[0] for t in touches]
    return kinds == ["touchstart", "touchend"] * expected


def check_one_call(s, control):
    """Try three swipes in one request; keep that method only if the page saw three separate touches."""
    s.web()
    s.js("var u = arguments[0]; setTimeout(function(){ window.location.href = u; }, 0); return 1;", control + "?t=1")
    time.sleep(6)
    s.web()
    s.js(LOGGER)
    s.native()
    rect = s.get("/window/rect")
    x, low = int(rect["width"] * 0.5), int(rect["height"] * 0.80)
    s.one_call = True
    try:
        s.gestures(x, [(low, low - 420, 280, 550)] * 3)
        time.sleep(2)
        s.web()
        touches = json.loads(s.js("return JSON.stringify(window.__probe.touches);"))
        ok = clean_touches(touches, 3) and all(touches[i][3] < touches[i - 1][3] - 300 for i in (1, 3, 5))
    except Exception:
        LOG.write(traceback.format_exc())
        touches, ok = [], False
    LOG.write("one-call touches: %s\n" % json.dumps(touches))
    s.one_call = ok
    s.web()
    return ok


def serve_control():
    site = os.path.join(os.path.dirname(os.path.abspath(__file__)), "control")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", CONTROL_PORT), functools.partial(Quiet, directory=site))
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def main():
    urls = json.loads(os.environ["URLS"])
    serve_control()
    control = "http://127.0.0.1:%d/control.html" % CONTROL_PORT
    pages = [("control", control)] + [(u["name"], u["url"]) for u in urls] + [("control_end", control)]
    s = None
    for attempt in range(3):
        try:
            say("starting browser session, attempt %d" % (attempt + 1))
            s = Session()
            break
        except Exception:
            LOG.write(traceback.format_exc())
            time.sleep(20)
    if s is None:
        say("could not start a browser session")
        return 1
    info = {"device": os.environ.get("SIM_NAME"), "runtime": os.environ.get("SIM_RUNTIME"),
            "host": platform.platform(), "capabilities": s.caps}
    with open(os.path.join(OUT, "info.json"), "w") as f:
        json.dump(info, f, indent=1)
    info["one_call_swipes"] = check_one_call(s, control)
    say("swipes sent in one request: %s" % info["one_call_swipes"])
    with open(os.path.join(OUT, "info.json"), "w") as f:
        json.dump(info, f, indent=1)
    failed = 0
    for name, url in pages:
        say("page %s start" % name)
        try:
            run_page(s, name, url)
            say("page %s done" % name)
        except Exception:
            failed += 1
            LOG.write(traceback.format_exc())
            say("page %s FAILED (details in encrypted log)" % name)
            try:
                shot(os.path.join(OUT, name, "failure.png"))
            except Exception:
                pass
    try:
        req("DELETE", s.base)
    except Exception:
        pass
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException:
        LOG.write(traceback.format_exc())
        print("probe crashed (details in encrypted log)", flush=True)
        sys.exit(1)
