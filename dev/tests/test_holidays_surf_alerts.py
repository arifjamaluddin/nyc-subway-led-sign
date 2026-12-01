import sys, time
src = open(sys.argv[5]).read().split("def screens():")[0]
sys.argv[4] = sys.argv[6]; exec(src)
from datetime import datetime, date
class R:
    def __init__(s, js): s._js = js
    def raise_for_status(s): pass
    def json(s): return s._js
def fake_get(url, timeout=None, headers=None, params=None):
    if "gToH" in url: return R({"data": {"hijri": {"day": "10", "month": {"number": 12}}}})
    if "timings" in url:
        return R({"data": {"timings": {"Fajr": "05:55", "Sunrise": "07:22 (EST)", "Dhuhr": "11:52", "Asr": "14:32",
                  "Maghrib": "16:45", "Isha": "18:06", "Midnight": "23:53"}}})
    raise RuntimeError("offline")
sign.requests.get = fake_get
p = sign.fetch_prayers()
fmt = lambda ts: datetime.fromtimestamp(ts, sign.NY).strftime("%m-%d %H:%M")
print("ends:", [(n, fmt(e)) for n, e in sign.state["prayer_ends"][:5]])
print("hijri:", sign.fetch_hijri(date(2027, 5, 16)))
# holidays across a year
from datetime import timedelta
d0 = date(2026, 11, 1); hits = []
for k in range(366):
    d = d0 + timedelta(days=k)
    for name, icon in sign.holidays_on(d):
        hits.append(f"{d:%m-%d} {name}")
print(len(hits), "holidays in a year, e.g.:", hits[:12])
# schedule for a day with everything
sign.state["daily"] = dict(sign.sample_daily(), hijri=(12, 10), date=date(2026, 11, 26).isoformat())
sign.state["report"] = sign.sample_report(); sign.state["recap"] = []
sign.state["weather"] = sign.sample_weather()
shows = sign.day_shows(date(2026, 11, 26), F)
for s_, e, k, x in shows:
    t = datetime.fromtimestamp(s_, sign.NY).strftime("%H:%M:%S")
    if k not in ("clock", "milo"):
        print(t, k, round(e - s_), x if k == "prayer_alert" else "")
print("holidays on 11-26 w/ Eid:", sign.holidays_on(date(2026, 11, 26)))
print("daily cards:", [(k, round(v)) for k, v in sign.daily_cards(F)])
# render stills
for name, fn in (("surf_title", lambda c: sign.draw_report(c, F, 1.5)), ("surf_today", lambda c: sign.draw_report(c, F, 5)),
                 ("surf_week", lambda c: sign.draw_report(c, F, 14)), ("intro", lambda c: sign.draw_daily(c, F, 1)),
                 ("alert", lambda c: sign.draw_prayer_alert(c, F, time.time(), 0.2, ("Asr", time.time() + 600)))):
    c = Canvas(); fn(c); save(c, name)
for i, (n, icon) in enumerate(sign.DEMO_HOLIDAYS):
    c = Canvas(); sign.draw_holiday_card(c, F, 3, n, icon); save(c, f"hol{i:02d}")
# run every demo for errors
now = time.time()
for demo in ("surf", "holiday", "prayer_alert", "daily", "milo", "clock"):
    sign.state["demo"], sign.state["demo_start"] = demo, now
    for t in range(0, 3000, 7):
        c = Canvas(); sh = sign.current_show(now + t / 10, F); sign.draw_show(c, F, now + t / 10, sh)
sign.state["demo"] = None
print("ok, no errors")
