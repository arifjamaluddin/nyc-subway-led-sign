import sys, time
src = open(sys.argv[5]).read().split("def screens():")[0]
sys.argv[4] = sys.argv[6]; exec(src)
from datetime import datetime
said = []
sign.speak = lambda *steps, now=None: said.append((datetime.fromtimestamp(now, sign.NY).strftime("%a %H:%M"), [s[1][:40] for s in steps]))
sign.make_sounds = lambda folder: None
sign.threading.Thread = lambda *a, **k: type("T", (), {"start": lambda self: None})()
base = datetime(2026, 11, 5, 6, 0, tzinfo=sign.NY).timestamp()
asr = datetime(2026, 11, 5, 15, 7, tzinfo=sign.NY).timestamp()
sign.state["prayers"] = [("Asr", asr)]
sign.state["prayer_ends"] = [("Asr", asr + 6000)]
sign.state["weather"] = sign.sample_weather()
clock = {"t": base}
sign.time.time = lambda: clock["t"]
def fake_sleep(s):
    clock["t"] += 20
    if clock["t"] > base + 17 * 3600: raise SystemExit
sign.time.sleep = fake_sleep
try: sign.watch_sounds()
except SystemExit: pass
for x in said: print(x)
