"""Open each page in Safari, swipe with a finger, photograph the screen after every step. No web inspector."""
import json, os, subprocess, sys, time, urllib.request
OUT, UDID = sys.argv[1:3]
def req(m, p, b=None, t=900):
    r = urllib.request.Request('http://127.0.0.1:4723' + p, json.dumps(b).encode() if b is not None else None, {'Content-Type': 'application/json'}, method=m)
    return json.load(urllib.request.urlopen(r, timeout=t))['value']
LOG = open(os.path.join(OUT, 'look.log'), 'a')
def shot(p): subprocess.run(['xcrun', 'simctl', 'io', UDID, 'screenshot', '--type=jpeg', p], stdout=LOG, stderr=LOG)
def openurl(u): subprocess.run(['xcrun', 'simctl', 'openurl', UDID, u], stdout=LOG, stderr=LOG)
openurl('http://127.0.0.1:9/'); time.sleep(8)
caps = {'platformName': 'iOS', 'appium:automationName': 'XCUITest', 'appium:udid': UDID, 'appium:bundleId': 'com.apple.mobilesafari', 'appium:noReset': True, 'appium:forceAppLaunch': False, 'appium:newCommandTimeout': 900, 'appium:wdaLaunchTimeout': 600000, 'appium:waitForQuiescence': False, 'appium:waitForIdleTimeout': 0}
s = None
for i in range(3):
    try: s = '/session/' + req('POST', '/session', {'capabilities': {'alwaysMatch': caps}})['sessionId']; break
    except Exception as e: LOG.write(repr(e) + '\n'); time.sleep(15)
print('session', bool(s), flush=True)
rect = req('GET', s + '/window/rect'); x, low = int(rect['width'] * .5), int(rect['height'] * .78)
def swipe(d, ms=350):
    f = lambda t, **k: dict(type=t, **k)
    req('POST', s + '/actions', {'actions': [{'type': 'pointer', 'id': 'f', 'parameters': {'pointerType': 'touch'}, 'actions': [f('pointerMove', duration=0, x=x, y=low), f('pointerDown', button=0), f('pointerMove', duration=ms, x=x, y=low - d), f('pause', duration=250), f('pointerUp', button=0)]}]})
for u in json.loads(os.environ['URLS']):
    d = os.path.join(OUT, u['name']); os.makedirs(d, exist_ok=True); openurl(u['url'])
    n = 0
    for w in (3, 6): time.sleep(w); shot(f'{d}/{n:02d}.jpg'); n += 1
    rec = subprocess.Popen(['xcrun', 'simctl', 'io', UDID, 'recordVideo', '--codec', 'h264', '--force', f'{d}/video.mp4'], stdout=LOG, stderr=LOG); time.sleep(3)
    for k in range(9):
        try: swipe(110)
        except Exception as e: LOG.write(repr(e) + '\n')
        time.sleep(.6); shot(f'{d}/{n:02d}.jpg'); n += 1
    for k in range(6):
        try: swipe(420, 160)
        except Exception as e: LOG.write(repr(e) + '\n')
        time.sleep(.8); shot(f'{d}/{n:02d}.jpg'); n += 1
    rec.send_signal(2); rec.wait(60); print(u['name'], 'done', flush=True)
