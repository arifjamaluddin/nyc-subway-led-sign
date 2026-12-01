#!/usr/bin/env python3
"""LED wall boards: an MTA arrivals board and a surf forecast board.

The same file runs both boards. Set BOARD below:
  "mta"  - two 64x32 panels side by side (128x32), live train countdowns
  "surf" - four 64x32 panels in a 2x2 grid (128x64), a 7-day forecast for
           your home break and a "my spots" board for every place you've
           surfed. It also serves spot ratings on port 8080 for the surf map.

Run:        sudo python3 sign.py
Light test: sudo python3 sign.py --test   (sample data, no internet needed)
Cat show:   sudo python3 sign.py --cats   (plays the munch-time show on a loop)
Recap:      sudo python3 sign.py --recap  (plays a sample Sunday recap on a loop)
Also:       --milo (all 80 activities), --clock, --daily (word/history/quote),
            --surf (Beach 67 report), --holidays (every holiday graphic), --alert (prayer alert),
            --food (Sunday cat food reminder)
Sounds:     sudo python3 sign.py --sounds (plays each sound once, then exits)
"""
import json
import os
import math
import random
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import requests
from google.transit import gtfs_realtime_pb2
from rgbmatrix import RGBMatrix, RGBMatrixOptions, graphics

# ================= settings you can change =================
BOARD = "mta"                # "mta" or "surf" -- the only line that differs between boards
HOME = os.path.dirname(os.path.abspath(__file__)) + "/"   # fonts, voices and state live next to this file
# What each board shows: (screen, seconds). Screens: "trains", "clock", "weather", "prayer",
# "scores", "surf" (your first spot, or "surf:<key>" for another), and "spots".
# For "trains", None means "long enough to show every stop once".
# "prayer" only joins the rotation near a prayer time (see PRAYER_WINDOW).
# "scores" only joins when one of MY_TEAMS is playing, for that many seconds per game.
BOARDS = {
    "mta":  {"panels": 2, "screens": [("trains", None), ("clock", 10), ("weather", 10), ("prayer", 30), ("scores", 15)]},
    "surf": {"panels": 4, "screens": [("surf", 15), ("spots", 10)]},
}
BRIGHTNESS = 50              # 0-100
NIGHT_BRIGHTNESS = 15        # used between NIGHT_START and NIGHT_END
NIGHT_START, NIGHT_END = 23, 7
PANEL_TYPE = "FM6127"        # Waveshare P5 panels need this. Set to "" if colors look wrong.
FLIP = False                 # True if the picture is upside down or the halves are swapped
GPIO_SLOWDOWN = 2            # 2 for a Pi 3, 4 for a Pi 4. Raise by 1 if the panels flicker.
MAP_PORT = 8080              # the surf map reads spot colors from this port

# --- trains ---
MTA_FEED = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/nyct%2Fgtfs"
# (feed suffix, stop ID, label). Suffixes: "" = 1-7, "-ace", "-bdfm", "-nqrw",
# "-jz", "-l", "-g", "-si". Stop IDs end in N (uptown) or S (downtown).
# Each stop gets its own screen; the board rotates between them.
STOPS = [
    ("-ace", "A27S", "42 St"),        # A train, 42 St-Port Authority, downtown
    ("",     "127S", "Times Sq"),     # 1 train, Times Sq-42 St, downtown
]
TRAIN_POLL = 30              # seconds; the MTA feed refreshes about this often
ROTATE_SECONDS = 20          # how long each stop's trains stay on screen

# --- weather (set to your own spot) ---
WEATHER_LAT, WEATHER_LON = 40.758, -73.985
WEATHER_POLL = 600           # seconds; checks for a new forecast every 10 minutes

# --- prayer times (same spot as the weather) ---
PRAYER_METHOD = 2            # 2 = ISNA (North America). Others: 3 = MWL, 4 = Umm al-Qura, 5 = Egypt
PRAYER_SCHOOL = 1            # 1 = Hanafi (the later Asr), 0 = standard Asr
PRAYER_WINDOW = 30           # minutes before and after each prayer time that the screen shows
PRAYER_POLL = 3600           # seconds; times only change once a day

# --- live scores: only shown while one of these teams is playing ---
# Names must match ESPN's full team names. Soccer teams are listed in every
# competition they might play in (league, cups, Europe).
MY_TEAMS = {
    "football/college-football": {"teams": ["Michigan Wolverines"], "params": {"groups": 80, "limit": 300}},
    "basketball/mens-college-basketball": {"teams": ["Michigan Wolverines"], "params": {"groups": 50, "limit": 400}},
    "basketball/nba": {"teams": ["New York Knicks", "Brooklyn Nets"]},
    "football/nfl": {"teams": ["Seattle Seahawks", "Detroit Lions"]},
    "soccer/eng.1": {"teams": ["Chelsea"]},
    "soccer/eng.fa": {"teams": ["Chelsea"]},
    "soccer/eng.league_cup": {"teams": ["Chelsea"]},
    "soccer/ger.1": {"teams": ["Bayern Munich"]},
    "soccer/ger.dfb_pokal": {"teams": ["Bayern Munich"]},
    "soccer/esp.1": {"teams": ["Barcelona"]},
    "soccer/esp.copa_del_rey": {"teams": ["Barcelona"]},
    "soccer/uefa.champions": {"teams": ["Chelsea", "Bayern Munich", "Barcelona"]},
    "soccer/uefa.europa": {"teams": ["Chelsea", "Bayern Munich", "Barcelona"]},
    "soccer/uefa.europa.conf": {"teams": ["Chelsea"]},
}
SCORES_POLL_LIVE = 30        # seconds between score checks while a game is on
SCORES_POLL_IDLE = 300       # and when nothing is on

# --- Sunday recap of the week's results (only plays if your teams played) ---
RECAP_DAY = 6                # 0 = Monday ... 6 = Sunday
RECAP_TIMES = ("09:00", "12:00", "19:00")   # waits its turn if another show is on
RECAP_CARD = 5               # seconds per game

# --- cat show: takes over the board at these times (24-hour clock). () turns it off. ---
MUNCH_TIMES = ("08:00", "12:00", "15:00", "18:00")
MUNCH_TEXT = "Milo it's munch time!"
MUNCH_SCROLLS = 2            # times the message scrolls across
MILO_DANCES = 3             # times Milo dances across the board

# --- more takeovers. When two land at the same time, they play one after another. ---
CLOCK_EVERY = 0              # extra clock takeovers every N minutes (0 = off; the clock is in the rotation)
CLOCK_SECONDS = 10
MILO_MINUTES = (15, 45)     # Milo does something new at these minutes past each hour
MILO_HOURS = (7, 23)        # ...from 7am until 11pm
DAILY_TIMES = ("08:15", "12:00", "20:00")   # word, history and quote of the day

HOLIDAY_TIMES = ("09:30", "13:30", "17:30", "21:30")   # morning, afternoon, evening, night
HOLIDAY_SECONDS = 9          # per holiday (some days have two or three)
PRAYER_ALERT_MINUTES = 10    # alert this long before each prayer's time ends (0 turns it off)
PRAYER_ALERT_SECONDS = 15
# Your own dates, shown like holidays: ("MM-DD", "Name", icon). Icons: heart, party, cat, star,
# flower, fireworks, stars, crescent, ... e.g. ("06-15", "Milo's Birthday", "cat")
MY_DAYS = []

# --- Sunday cat food reminder: a 2-minute cartoon, every 3 hours ---
FOOD_DAY = 6                 # 0 = Monday ... 6 = Sunday
FOOD_TIMES = ("10:00", "13:00", "16:00", "19:00", "22:00")

# --- sound (USB speaker) ---
SOUND = True                 # False turns every sound off
QUIET_HOURS = (23, 6)        # no sound from 11pm until 6am
PRAYER_CHIME = True          # soft chime at each prayer time
GAME_JINGLE = True           # "Take Me Out to the Ball Game" when one of your teams' games starts
PIPER = "piper"              # path to the Piper TTS binary (e.g. your venv's bin/piper)
VOICE_MODEL = HOME + "voices/en_GB-jenny_dioco-medium.onnx"   # Jenny
MILO_PITCH = 1.3            # Milo talks in Jenny's voice, sped up and pitched higher
SPORTS_CALLS = True          # tip-off, touchdowns, field goals, goals and final scores
BRIEFING_TIME = "09:00"      # weekday morning briefing; "" turns it off
# How the voice says each prayer (spelled the way it sounds)
PRONOUNCE = {"Fajr": "Fajer", "Dhuhr": "Duhur", "Asr": "Ahsur", "Maghrib": "Mahgrib", "Isha": "Eesha"}

# --- Wi-Fi watchdog: reconnects if the internet is out this many minutes ---
WATCHDOG_WIFI = "wifi"       # your Wi-Fi connection's name in NetworkManager (nmcli connection show)
WATCHDOG_MINUTES = 3

# --- surf spots: every place you've surfed. The first one is your home break. ---
# facing = compass bearing you look along when facing out to sea from the beach.
# cal    = size calibration (see the guide). Lake spots list wind fetch in km
#          by the direction the wind comes FROM, because lakes have no swell model.
SPOTS = [
    {"key": "rockaway", "name": "ROCKAWAY", "lat": 40.580, "lon": -73.800,
     "facing": 165, "tz": "America/New_York", "cal": 0.8},
    {"key": "alamoana", "name": "ALA MOANA", "lat": 21.280, "lon": -157.850,
     "facing": 190, "tz": "Pacific/Honolulu", "cal": 0.8},
    {"key": "taghazout", "name": "TAGHAZOUT", "lat": 30.545, "lon": -9.715,
     "facing": 265, "tz": "Africa/Casablanca", "cal": 0.8},
    {"key": "danapoint", "name": "DANA PT", "lat": 33.465, "lon": -117.720,
     "facing": 220, "tz": "America/Los_Angeles", "cal": 0.8},
    {"key": "stjoe", "name": "ST JOE", "lat": 42.115, "lon": -86.500,
     "facing": 275, "tz": "America/Detroit", "cal": 0.8,
     "lake_fetch_km": {0: 300, 45: 0, 90: 0, 135: 0, 180: 20, 225: 70, 270: 110, 315: 180}},
]
SURF_HOURS = (7, 12, 17)     # dawn, midday, evening (each spot's local time)

# --- Beach 67 surf report on the MTA board ---
SURF_REPORT = {"key": "beach67", "name": "BEACH 67", "lat": 40.5885, "lon": -73.7955,
               "facing": 160, "tz": "America/New_York", "cal": 0.8}
SURF_REPORT_TIMES = ("08:30", "18:00", "20:00")
SURF_POLL = 3600             # seconds; forecasts update a few times a day
# ===========================================================
PANELS = BOARDS[BOARD]["panels"]
SCREENS = BOARDS[BOARD]["screens"]
SCORE_SECONDS = dict(SCREENS).get("scores") or 15
HEIGHT = 32 if PANELS == 2 else 64

ROUTE_COLORS = {
    "A": (0, 57, 166), "C": (0, 57, 166), "E": (0, 57, 166),
    "B": (255, 99, 25), "D": (255, 99, 25), "F": (255, 99, 25), "M": (255, 99, 25),
    "G": (108, 190, 69), "J": (153, 102, 51), "Z": (153, 102, 51),
    "L": (167, 169, 172), "N": (252, 204, 10), "Q": (252, 204, 10),
    "R": (252, 204, 10), "W": (252, 204, 10),
    "1": (238, 53, 46), "2": (238, 53, 46), "3": (238, 53, 46),
    "4": (0, 147, 60), "5": (0, 147, 60), "6": (0, 147, 60),
    "7": (185, 51, 173), "S": (128, 129, 131),
}
DARK_TEXT = {"N", "Q", "R", "W"}   # yellow bullets use black letters

# Surf quality scale, worst to best (like Surfline's colored bars)
RATING_COLORS = [
    (70, 80, 95),     # 0 flat
    (230, 60, 40),    # 1 poor
    (255, 140, 0),    # 2 poor to fair
    (245, 205, 20),   # 3 fair
    (60, 200, 90),    # 4 good
    (40, 170, 255),   # 5 epic
]
WIND_COLORS = {"off": (60, 200, 90), "light": (200, 200, 200),
               "cross": (245, 205, 20), "on": (230, 60, 40)}

MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
SWELLS = ("swell_wave", "secondary_swell_wave", "wind_wave")
G = 9.81

state = {"trains": [], "trains_ok": 0.0, "surf": {}, "surf_ok": 0.0, "showing": None,
         "weather": None, "weather_ok": 0.0, "prayers": [], "prayers_ok": 0.0,
         "scores": [], "scores_ok": 0.0, "recap": [], "daily": {}, "report": {}, "prayer_ends": []}
lock = threading.Lock()


# ---------------- trains ----------------
def clean_route(route_id):
    if route_id in ("GS", "FS", "H"):
        return "S"
    if len(route_id) == 2 and route_id.endswith("X"):   # 6X, 7X expresses
        return route_id[0]
    return route_id[:1]


def fetch_trains():
    now = time.time()
    found = []
    for suffix in sorted({s for s, _, _ in STOPS}):
        wanted = {stop: label for s, stop, label in STOPS if s == suffix}
        resp = requests.get(MTA_FEED + suffix, timeout=10)
        resp.raise_for_status()
        feed = gtfs_realtime_pb2.FeedMessage()
        feed.ParseFromString(resp.content)
        for entity in feed.entity:
            if not entity.HasField("trip_update"):
                continue
            route = clean_route(entity.trip_update.trip.route_id)
            for stu in entity.trip_update.stop_time_update:
                if stu.stop_id in wanted:
                    t = stu.arrival.time or stu.departure.time   # first stops only have departures
                    if t and t > now - 30:
                        found.append((t, route, wanted[stu.stop_id]))
    found.sort()
    return found


# ---------------- surf ----------------
def angle_between(a, b):
    return abs((a - b + 180) % 360 - 180)


def breaking_height_ft(height_m, period_s, from_deg, facing):
    """Estimate how big a swell breaks on a beach facing `facing`.

    Komar & Gaughan breaker formula (bigger and longer-period swells break
    taller), reduced for swells that arrive at an angle to the beach.
    """
    if not height_m or not period_s or from_deg is None:
        return 0.0
    breaker_m = 0.39 * G ** 0.2 * (period_s * height_m ** 2) ** 0.4
    off_angle = angle_between(from_deg, facing)
    exposure = math.cos(math.radians(off_angle)) ** 0.5 if off_angle < 90 else 0.0
    return breaker_m * exposure * 3.281


def lake_waves(spot, wind_mph, wind_from):
    """Wind-made waves on a lake (JONSWAP fetch-limited estimate)."""
    if not wind_mph or wind_from is None:
        return (0.0, 0.0, wind_from)
    fetches = spot["lake_fetch_km"]
    nearest = min(fetches, key=lambda d: angle_between(d, wind_from))
    fetch_m = fetches[nearest] * 1000
    if fetch_m <= 0:
        return (0.0, 0.0, wind_from)
    u = wind_mph * 0.447
    x = G * fetch_m / (u * u)
    height = min(0.0016 * math.sqrt(x), 0.243) * u * u / G
    period = min(0.286 * x ** (1 / 3), 8.13) * u / G
    return (height, period, wind_from)


def rate_period(swells, wind_mph, wind_from, spot):
    parts = [breaking_height_ft(h, t, d, spot["facing"]) for h, t, d in swells]
    ft = math.sqrt(sum(p * p for p in parts)) * spot.get("cal", 0.8)
    main_period = swells[0][1] or 0
    size = 0 if ft < 1 else 1 if ft < 2 else 2 if ft < 4 else 3
    wind_pts, kind = 0, "light"
    if wind_mph is not None and wind_from is not None:
        rel = angle_between(wind_from, (spot["facing"] + 180) % 360)   # 0 = straight offshore
        if wind_mph < 6:
            kind, wind_pts = "light", 1
        elif rel <= 45:
            kind, wind_pts = "off", 1
        elif rel >= 135:
            kind, wind_pts = "on", (-1 if wind_mph >= 10 else 0)
        else:
            kind, wind_pts = "cross", (-1 if wind_mph >= 15 else 0)
        if "lake_fetch_km" in spot and kind == "on":
            wind_pts = 0            # on a lake the onshore wind IS the swell
    score = 0 if size == 0 else max(1, size + (1 if main_period >= 10 else 0) + wind_pts)
    return {"ft": ft, "rating": min(score, 5), "wind_from": wind_from, "wind": kind,
            "period": main_period, "dir": swells[0][2]}


def fetch_spot(spot):
    common = {"latitude": spot["lat"], "longitude": spot["lon"],
              "timezone": spot["tz"], "forecast_days": 7}
    weather = requests.get(WEATHER_URL, timeout=15,
                           params=dict(common, hourly="wind_speed_10m,wind_direction_10m",
                                       wind_speed_unit="mph"))
    weather.raise_for_status()
    w = weather.json()["hourly"]
    wind_at = dict(zip(w["time"], zip(w["wind_speed_10m"], w["wind_direction_10m"])))

    if "lake_fetch_km" in spot:
        times = w["time"]
        swells_at = {t: [lake_waves(spot, *wind_at[t])] for t in times}
    else:
        hourly = ",".join(f"{s}_{k}" for s in SWELLS for k in ("height", "period", "direction"))
        marine = requests.get(MARINE_URL, timeout=15,
                              params=dict(common, hourly=hourly, cell_selection="sea"))
        marine.raise_for_status()
        m = marine.json()["hourly"]
        times = m["time"]
        swells_at = {t: [(m[f"{s}_height"][i], m[f"{s}_period"][i], m[f"{s}_direction"][i])
                         for s in SWELLS] for i, t in enumerate(times)}

    days = {}
    for stamp in times:                      # stamps look like 2026-10-22T07:00
        if int(stamp[11:13]) not in SURF_HOURS:
            continue
        speed, direction = wind_at.get(stamp, (None, None))
        days.setdefault(stamp[:10], []).append(
            rate_period(swells_at[stamp], speed, direction, spot))
    return [(d, days[d]) for d in sorted(days) if len(days[d]) == len(SURF_HOURS)][:7]


def surf_range(ft):
    lo = int(ft)
    hi = lo + (1 if ft < 5 else 2 if ft < 8 else 3)
    return f"{lo}-{hi}"


def spot_by_key(key):
    return next((s for s in SPOTS if s["key"] == key), SPOTS[0])


# ---------------- weather ----------------
def fetch_weather():
    resp = requests.get(WEATHER_URL, timeout=15, params={
        "latitude": WEATHER_LAT, "longitude": WEATHER_LON,
        "current": "temperature_2m,weather_code,is_day",
        "hourly": "precipitation_probability",
        "daily": "temperature_2m_max,temperature_2m_min",
        "temperature_unit": "fahrenheit", "timezone": "America/New_York",
        "forecast_days": 2})
    resp.raise_for_status()
    d = resp.json()
    cur, hourly, daily = d["current"], d["hourly"], d["daily"]
    this_hour = cur["time"][:13]                       # e.g. 2026-10-28T14
    start = next((i for i, t in enumerate(hourly["time"]) if t[:13] == this_hour), 0)
    rain = [(hourly["time"][i], hourly["precipitation_probability"][i] or 0)
            for i in range(start, min(start + 12, len(hourly["time"])))]
    return {"temp": cur["temperature_2m"], "code": cur["weather_code"],
            "day": bool(cur["is_day"]), "hi": daily["temperature_2m_max"][0],
            "lo": daily["temperature_2m_min"][0], "rain": rain}


def poll_weather():
    while True:
        try:
            data = fetch_weather()
            with lock:
                state["weather"], state["weather_ok"] = data, time.time()
        except Exception as ex:          # keep the last good forecast on any error
            print("weather fetch failed:", ex, flush=True)
        time.sleep(WEATHER_POLL)


# ---------------- prayer times ----------------
PRAYER_URL = "https://api.aladhan.com/v1/timings/"
PRAYER_NAMES = ("Fajr", "Dhuhr", "Asr", "Maghrib", "Isha")
NY = ZoneInfo("America/New_York")


def fetch_prayers():
    """Today's and tomorrow's five prayers as (name, unix time), oldest first.
    Also saves when each prayer's time ends, for the 10-minutes-left alert."""
    out, ends = [], []
    today = datetime.now(NY).date()
    for day in (today, today + timedelta(days=1)):
        resp = requests.get(PRAYER_URL + day.strftime("%d-%m-%Y"), timeout=15, params={
            "latitude": WEATHER_LAT, "longitude": WEATHER_LON, "method": PRAYER_METHOD,
            "school": PRAYER_SCHOOL, "timezonestring": "America/New_York"})
        resp.raise_for_status()
        timings = resp.json()["data"]["timings"]
        for name in PRAYER_NAMES:
            hh, mm = timings[name][:5].split(":")          # "15:39" or "15:39 (EDT)"
            at = datetime(day.year, day.month, day.day, int(hh), int(mm), tzinfo=NY)
            out.append((name, at.timestamp()))
            try:                                            # when this prayer's time ends
                eh, em = timings[PRAYER_ENDS[name]][:5].split(":")
                end = datetime(day.year, day.month, day.day, int(eh), int(em), tzinfo=NY)
                if end.timestamp() <= at.timestamp():       # Islamic midnight can fall after 12am
                    end += timedelta(days=1)
                ends.append((name, end.timestamp()))
            except (KeyError, ValueError):
                pass
    with lock:
        state["prayer_ends"] = ends
    return out


def poll_prayers():
    while True:
        try:
            data = fetch_prayers()
            with lock:
                state["prayers"], state["prayers_ok"] = data, time.time()
        except Exception as ex:          # keep the last good times on any error
            print("prayer fetch failed:", ex, flush=True)
        time.sleep(PRAYER_POLL)


def prayer_now(now):
    """The prayer whose window we're in (closest one), or None."""
    with lock:
        prayers = list(state["prayers"])
    near = [(abs(at - now), name, at) for name, at in prayers if abs(at - now) <= PRAYER_WINDOW * 60]
    return min(near)[1:] if near else None


def clock(ts):
    t = datetime.fromtimestamp(ts, NY)
    return f"{t.hour % 12 or 12}:{t.minute:02d}"


# ---------------- background work ----------------
def poll_trains():
    while True:
        try:
            data = fetch_trains()
            with lock:
                state["trains"], state["trains_ok"] = data, time.time()
        except Exception as ex:          # keep the last good data on any error
            print("trains fetch failed:", ex, flush=True)
        time.sleep(TRAIN_POLL)


def poll_surf():
    while True:
        for spot in SPOTS:
            try:
                data = fetch_spot(spot)
                with lock:
                    state["surf"][spot["key"]] = data
                    state["surf_ok"] = time.time()
            except Exception as ex:      # one bad spot doesn't stop the others
                print(f"surf fetch failed for {spot['key']}:", ex, flush=True)
        time.sleep(SURF_POLL)


def map_payload():
    with lock:
        spots = []
        for spot in SPOTS:
            forecast = state["surf"].get(spot["key"])
            today = forecast[0][1] if forecast else []
            spots.append({
                "key": spot["key"], "name": spot["name"],
                "rating": max((p["rating"] for p in today), default=-1),
                "ft": round(max((p["ft"] for p in today), default=0.0), 1),
            })
        hour = time.localtime().tm_hour
        night = hour >= NIGHT_START or hour < NIGHT_END
        return {"showing": state["showing"], "night": night, "spots": spots}


class MapHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(map_payload()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve_map():
    ThreadingHTTPServer(("", MAP_PORT), MapHandler).serve_forever()


# ---------------- drawing ----------------
def text_width(font, text):
    return sum(font.CharacterWidth(ord(c)) for c in text)


def fill(canvas, x, y, w, h, rgb):
    for yy in range(y, y + h):
        for xx in range(x, x + w):
            canvas.SetPixel(xx, yy, *rgb)


def draw_bullet(canvas, font, x, y, route):
    r, g, b = ROUTE_COLORS.get(route, (128, 129, 131))
    cx, cy, rad = x + 6, y + 7, 6
    for dy in range(-rad, rad + 1):
        for dx in range(-rad, rad + 1):
            if dx * dx + dy * dy <= rad * rad + rad:
                canvas.SetPixel(cx + dx, cy + dy, r, g, b)
    ink = graphics.Color(0, 0, 0) if route in DARK_TEXT else graphics.Color(255, 255, 255)
    graphics.DrawText(canvas, font, cx - 2, cy + 4, ink, route)


def draw_trains(canvas, fonts, now, into=None):
    with lock:
        trains = [a for a in state["trains"] if a[0] > now - 30]
        last_ok = state["trains_ok"]
        state["showing"] = None
    labels = list(dict.fromkeys(label for _, _, label in STOPS))   # one screen per stop
    turn = into if into is not None else now
    current = labels[int(turn // ROTATE_SECONDS) % len(labels)]
    upcoming = [a for a in trains if a[2] == current][:HEIGHT // 16]
    if not upcoming:
        grey = graphics.Color(120, 120, 120)
        if last_ok == 0:
            graphics.DrawText(canvas, fonts["big"], 2, 12, grey, "Connecting...")
        else:
            graphics.DrawText(canvas, fonts["big"], 2, 12, grey, current)
            graphics.DrawText(canvas, fonts["big"], 2, 28, grey, "No trains")
    white, amber = graphics.Color(230, 230, 230), graphics.Color(255, 170, 0)
    for i, (when, route, label) in enumerate(upcoming):
        y = i * 16
        mins = int((when - now) // 60)
        right = "Now" if mins <= 0 else f"{mins} min"
        draw_bullet(canvas, fonts["small"], 1, y, route)
        graphics.DrawText(canvas, fonts["big"], 17, y + 12, white, label)
        graphics.DrawText(canvas, fonts["big"], 127 - text_width(fonts["big"], right),
                          y + 12, amber, right)
    if last_ok and now - last_ok > 180:
        canvas.SetPixel(127, HEIGHT - 1, 255, 0, 0)   # red corner dot = data is old


ARROW_DOWN = ["..#..", "..#..", "#.#.#", ".###.", "..#.."]
ARROW_DIAG = ["#....", ".#...", "..#.#", "...##", "..###"]   # pointing down-right


def rotate_cw(bitmap):
    return ["".join(bitmap[4 - x][y] for x in range(5)) for y in range(5)]


def arrow_bitmap(wind_from):
    toward = (wind_from + 180) % 360            # arrows point where the wind blows
    sector = round(toward / 45) % 8
    base, base_angle = (ARROW_DOWN, 180) if sector % 2 == 0 else (ARROW_DIAG, 135)
    bitmap = base
    for _ in range(((sector * 45 - base_angle) // 90) % 4):
        bitmap = rotate_cw(bitmap)
    return bitmap


def draw_surf(canvas, fonts, now, spot):
    with lock:
        forecast = state["surf"].get(spot["key"], [])
        state["showing"] = spot["key"]
    if not forecast:
        graphics.DrawText(canvas, fonts["big"], 2, 12, graphics.Color(120, 120, 120), "Loading surf...")
        return
    top = max(6.0, max(p["ft"] for _, periods in forecast for p in periods))
    today = datetime.now(ZoneInfo(spot["tz"])).strftime("%Y-%m-%d")
    grey, white = graphics.Color(110, 120, 135), graphics.Color(240, 240, 240)
    for i, (day, periods) in enumerate(forecast[:7]):
        x = 1 + i * 18
        is_today = day == today
        if is_today:
            fill(canvas, x - 1, 0, 18, 61, (14, 20, 32))        # highlight today's column
        elif i:
            fill(canvas, x - 1, 17, 1, 43, (24, 28, 36))        # thin divider
        name = datetime.strptime(day, "%Y-%m-%d").strftime("%a").upper()
        graphics.DrawText(canvas, fonts["tiny"], x + 2, 6, white if is_today else grey, name)
        rng = surf_range(max(p["ft"] for p in periods))
        font = fonts["small"] if len(rng) <= 3 else fonts["tiny"]
        graphics.DrawText(canvas, font, x + (17 - text_width(font, rng)) // 2, 15,
                          white if is_today else graphics.Color(200, 205, 215), rng)
        for j, p in enumerate(periods[:3]):
            bx = x + j * 6
            h = max(1, round(p["ft"] / top * 28))
            fill(canvas, bx, 47 - h, 5, h, (35, 85, 185))         # wave height bar
            fill(canvas, bx, 47 - h, 5, 1, (130, 180, 255))       # bright top edge
            if p["wind_from"] is not None:
                rgb = WIND_COLORS[p["wind"]]
                for ry, row in enumerate(arrow_bitmap(p["wind_from"])):
                    for rx, c in enumerate(row):
                        if c == "#":
                            canvas.SetPixel(bx + rx, 50 + ry, *rgb)
            fill(canvas, bx, 57, 5, 3, RATING_COLORS[p["rating"]])  # quality bar


def draw_spots(canvas, fonts, now):
    """One row per spot: name, today's size, and a 7-day strip of quality colors."""
    pages = [SPOTS[i:i + 5] for i in range(0, len(SPOTS), 5)]
    page = pages[int(now // 10) % len(pages)]
    active = page[int(now // 2) % len(page)]          # the map lights this spot
    with lock:
        surf = dict(state["surf"])
        state["showing"] = active["key"]
    grey, white = graphics.Color(150, 160, 175), graphics.Color(240, 240, 240)
    for r, spot in enumerate(page):
        y = 2 + r * 12
        if spot is active:
            fill(canvas, 0, y, 128, 12, (14, 20, 32))
        graphics.DrawText(canvas, fonts["small"], 2, y + 9, white if spot is active else grey, spot["name"])
        forecast = surf.get(spot["key"])
        if not forecast:
            graphics.DrawText(canvas, fonts["tiny"], 52, y + 8, grey, "...")
            continue
        rng = surf_range(max(p["ft"] for p in forecast[0][1]))
        font = fonts["small"] if len(rng) <= 3 else fonts["tiny"]
        graphics.DrawText(canvas, font, 52, y + 9, white, rng)
        for d, (_, periods) in enumerate(forecast[:7]):
            rating = max(p["rating"] for p in periods)
            fill(canvas, 76 + d * 7, y + 3, 6, 6, RATING_COLORS[rating])


def weather_kind(code, day):
    if code in (95, 96, 99):
        return "storm"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (45, 48):
        return "fog"
    if code == 3:
        return "cloud"
    if code in (1, 2):
        return "partly" if day else "cloud"
    return "sun" if day else "moon"


def disc(canvas, cx, cy, r, rgb):
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            if dx * dx + dy * dy <= r * r:
                canvas.SetPixel(cx + dx, cy + dy, *rgb)


def draw_cloud(canvas, x, y, rgb):
    disc(canvas, x + 5, y + 6, 4, rgb)
    disc(canvas, x + 11, y + 4, 5, rgb)
    disc(canvas, x + 16, y + 7, 3, rgb)
    fill(canvas, x + 2, y + 7, 17, 4, rgb)


def draw_weather_icon(canvas, x, y, kind):
    """A 22x22 pixel-art weather icon with its top-left corner at (x, y)."""
    sun, grey, light = (255, 190, 30), (150, 155, 165), (210, 215, 225)
    if kind in ("sun", "partly"):
        cx, cy = (x + 11, y + 11) if kind == "sun" else (x + 8, y + 8)
        disc(canvas, cx, cy, 5, sun)
        for dx, dy in ((0, -8), (0, 8), (-8, 0), (8, 0), (-6, -6), (6, -6), (-6, 6), (6, 6)):
            canvas.SetPixel(cx + dx, cy + dy, *sun)
        if kind == "partly":
            draw_cloud(canvas, x + 2, y + 10, light)
    elif kind == "moon":
        disc(canvas, x + 11, y + 11, 7, (230, 225, 180))
        disc(canvas, x + 15, y + 8, 6, (0, 0, 0))
    elif kind == "fog":
        for i in range(4):
            fill(canvas, x + 2 + (i % 2) * 2, y + 6 + i * 4, 16, 2, grey)
    else:
        draw_cloud(canvas, x + 1, y + 2, grey if kind != "cloud" else light)
        if kind == "rain":
            for dx in (4, 9, 14):
                fill(canvas, x + dx, y + 15, 1, 3, (60, 140, 255))
                fill(canvas, x + dx - 2, y + 19, 1, 2, (60, 140, 255))
        elif kind == "snow":
            for dx, dy in ((4, 16), (10, 18), (16, 16), (7, 20), (13, 21)):
                canvas.SetPixel(x + dx, y + dy, 255, 255, 255)
        elif kind == "storm":
            for i, (dx, dy) in enumerate(((11, 14), (10, 15), (9, 16), (10, 17), (11, 18), (10, 19), (9, 20))):
                fill(canvas, x + dx, y + dy, 2, 1, sun)


def short_hour(stamp):
    h = int(stamp[11:13])
    return f"{h % 12 or 12}{'a' if h < 12 else 'p'}"


def draw_weather(canvas, fonts, now):
    with lock:
        w = state["weather"]
        state["showing"] = None
    grey = graphics.Color(120, 120, 120)
    if not w:
        graphics.DrawText(canvas, fonts["big"], 2, 12, grey, "Weather...")
        return
    white, dim = graphics.Color(240, 240, 240), graphics.Color(150, 160, 175)
    draw_weather_icon(canvas, 1, 0, weather_kind(w["code"], w["day"]))
    temp = f"{round(w['temp'])}"
    graphics.DrawText(canvas, fonts["huge"], 27, 14, white, temp)
    deg_x = 27 + text_width(fonts["huge"], temp) + 1
    for dx, dy in ((1, 0), (2, 0), (0, 1), (3, 1), (0, 2), (3, 2), (1, 3), (2, 3)):   # degree ring
        canvas.SetPixel(deg_x + dx, 3 + dy, 240, 240, 240)
    hilo = f"H{round(w['hi'])} L{round(w['lo'])}"
    graphics.DrawText(canvas, fonts["small"], 127 - text_width(fonts["small"], hilo), 10, dim, hilo)

    # next 12 hours of rain chance as bars along the bottom
    rain = w["rain"][:12]
    for i, (_, pct) in enumerate(rain):
        h = max(1, round(pct / 100 * 8))
        rgb = (60, 140, 255) if pct >= 50 else (35, 70, 140) if pct >= 20 else (40, 45, 55)
        fill(canvas, 1 + i * 5, 31 - h, 4, h, rgb)
    wet = next((t for t, pct in rain if pct >= 50), None)
    msg, color = (f"Rain {short_hour(wet)}", graphics.Color(90, 160, 255)) if wet else ("No rain", dim)
    graphics.DrawText(canvas, fonts["small"], 127 - text_width(fonts["small"], msg), 30, color, msg)


def draw_prayer(canvas, fonts, now):
    with lock:
        state["showing"] = None
        prayers = list(state["prayers"])
    focus = prayer_now(now)
    if not focus:
        return
    name, at = focus
    white, dim = graphics.Color(240, 240, 240), graphics.Color(150, 160, 175)
    amber, grey = graphics.Color(255, 170, 0), graphics.Color(90, 95, 105)
    pm = "p" if datetime.fromtimestamp(at, NY).hour >= 12 else "a"
    graphics.DrawText(canvas, fonts["big"], 1, 11, white, f"{name} {clock(at)}{pm}")
    mins = round((at - now) / 60)
    if mins > 0:
        msg, col = f"in {mins}m", amber
    elif mins == 0:
        msg, col = "now", graphics.Color(60, 200, 90)
    else:
        msg, col = f"{-mins}m ago", dim
    graphics.DrawText(canvas, fonts["small"], 127 - text_width(fonts["small"], msg), 10, col, msg)

    # the day's five prayers along the bottom: done in grey, current in amber
    day = datetime.fromtimestamp(at, NY).date()
    today = [(n, t) for n, t in prayers if datetime.fromtimestamp(t, NY).date() == day]
    for i, (n, t) in enumerate(today[:5]):
        mid = i * 25 + 13
        col = amber if n == name else grey if t < at else white
        label = "Maghr" if n == "Maghrib" else n
        for text, y in ((label, 22), (clock(t), 30)):
            graphics.DrawText(canvas, fonts["tiny"], mid - text_width(fonts["tiny"], text) // 2, y, col, text)
        if n == name:
            fill(canvas, mid - 11, 31, 22, 1, (255, 170, 0))


# ---------------- live scores ----------------
ESPN = "https://site.api.espn.com/apis/site/v2/sports/"
LEAGUE_TAGS = {"football/nfl": "NFL", "football/college-football": "NCAAF",
               "basketball/nba": "NBA", "basketball/mens-college-basketball": "NCAAB",
               "soccer/eng.1": "PREM", "soccer/eng.fa": "FA CUP", "soccer/eng.league_cup": "EFL CUP",
               "soccer/ger.1": "BUNDES", "soccer/ger.dfb_pokal": "POKAL", "soccer/esp.1": "LALIGA",
               "soccer/esp.copa_del_rey": "COPA", "soccer/uefa.champions": "UCL",
               "soccer/uefa.europa": "UEL", "soccer/uefa.europa.conf": "UECL"}


def team_rgb(hex_color, floor=130):
    """ESPN team color (like "00274c"), brightened enough to show on the LEDs."""
    try:
        r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    except (TypeError, ValueError, IndexError):
        return None
    top = max(r, g, b, 1)
    if floor and top < 40:                       # black teams (like the Nets): use dark grey
        return (70, 72, 80)
    k = floor / top if top < floor else 1
    return (min(255, int(r * k)), min(255, int(g * k)), min(255, int(b * k)))


def ink_for(box, alt):
    """Letter color on the team box: the team's second color if it stands out, else white."""
    lum = lambda c: 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]
    if lum(box) > 170:                           # light box (like Real Madrid's white): dark letters
        return alt if alt and lum(alt) < 110 else (20, 20, 20)
    if alt and lum(alt) - lum(box) > 95:
        return alt
    return (255, 255, 255)


def period_label(league, period, clock, detail):
    low = (detail or "").lower()
    if league.startswith("soccer"):
        if "half" in low and ("time" in low or low.startswith("ht")) or low == "ht":
            return "HT", ""
        name = {1: "1H", 2: "2H"}.get(period, "ET" if period in (3, 4) else "PENS")
        return name, clock                     # clock looks like 67'

    if "half" in low and "halftime" in low or low.startswith("half"):
        return "HALF", ""
    halves = league.endswith("mens-college-basketball")
    regular = 2 if halves else 4
    if period > regular:
        name = "OT" if period == regular + 1 else f"{period - regular}OT"
    else:
        name = f"H{period}" if halves else f"Q{period}"
    if low.startswith("end"):
        return "END", name
    return name, clock


def my_games(league, extra, want_state, params=None):
    """Games in one ESPN league involving my teams, in the given state ("in" or "post")."""
    names = set(extra["teams"])
    resp = requests.get(ESPN + league + "/scoreboard", timeout=15,
                        params={**extra.get("params", {}), **(params or {})})
    resp.raise_for_status()
    out = []
    for ev in resp.json().get("events", []):
        comp = ev["competitions"][0]
        status = comp.get("status", ev.get("status", {}))
        if status.get("type", {}).get("state") != want_state:
            continue
        soccer = league.startswith("soccer")
        # US style lists the away team first; soccer lists the home team first
        sides = sorted(comp["competitors"], key=lambda c: (c.get("homeAway") == "home") != soccer)
        if not any(c["team"].get("displayName") in names for c in sides):
            continue
        label, clock = period_label(league, status.get("period", 0), status.get("displayClock", ""),
                                    status.get("type", {}).get("shortDetail", ""))
        situation = comp.get("situation", {})
        teams = []
        for c in sides:
            box = team_rgb(c["team"].get("color")) or (90, 95, 105)
            teams.append({"abbr": c["team"].get("abbreviation", "?")[:4], "score": c.get("score", "0"),
                          "rgb": box, "ink": ink_for(box, team_rgb(c["team"].get("alternateColor"), 0)),
                          "ball": situation.get("possession") == c["team"].get("id"),
                          "mine": c["team"].get("displayName") in names,
                          "home": c.get("homeAway") == "home",
                          "name": c["team"].get("shortDisplayName") or c["team"].get("name") or c["team"].get("abbreviation", "")})
        out.append({"id": ev.get("id"), "date": ev.get("date", ""), "league": LEAGUE_TAGS.get(league, ""), "lk": league,
                    "teams": teams, "period": label, "clock": clock,
                    "note": situation.get("shortDownDistanceText", "")})
    return out


def fetch_scores():
    """Live games for the teams in MY_TEAMS."""
    live, seen = [], set()
    for league, extra in MY_TEAMS.items():
        try:
            games = my_games(league, extra, "in")
        except Exception as ex:                       # one bad league shouldn't hide the others
            print("scores fetch failed for", league, ex, flush=True)
            continue
        for g in games:
            if g["id"] not in seen:
                seen.add(g["id"]); live.append(g)
    return live


def fetch_recap():
    """Finished games for my teams over the last 7 days, oldest first."""
    today = datetime.now(NY).date()
    span = f"{today - timedelta(days=6):%Y%m%d}-{today:%Y%m%d}"
    done, seen = [], set()
    for league, extra in MY_TEAMS.items():
        try:
            games = my_games(league, extra, "post", {"dates": span})
        except Exception as ex:
            print("recap fetch failed for", league, ex, flush=True)
            continue
        for g in games:
            if g["id"] in seen:
                continue
            seen.add(g["id"])
            me = next(t for t in g["teams"] if t["mine"])
            them = next((t for t in g["teams"] if t is not me), me)
            try:
                a, b = int(me["score"]), int(them["score"])
            except ValueError:
                continue
            day = datetime.fromisoformat(g["date"].replace("Z", "+00:00")).astimezone(NY) if g["date"] else None
            done.append({"league": g["league"], "me": me, "them": them, "home": me["home"],
                         "result": "W" if a > b else "L" if a < b else "D",
                         "day": day.strftime("%a") if day else "", "when": day.timestamp() if day else 0})
    return sorted(done, key=lambda r: r["when"])


def poll_recap():
    while True:
        if datetime.now(NY).weekday() == RECAP_DAY:
            try:
                data = fetch_recap()
                with lock:
                    state["recap"] = data
            except Exception as ex:
                print("recap fetch failed:", ex, flush=True)
        time.sleep(1800)


def my_side(g):
    me = next((t for t in g["teams"] if t["mine"]), g["teams"][0])
    them = next((t for t in g["teams"] if t is not me), me)
    return me, them


def score_calls(old, new):
    """What to say when one of my teams scores, from the change since the last check."""
    me_old, _ = my_side(old)
    me, _ = my_side(new)
    try:
        jump = int(me["score"]) - int(me_old["score"])
    except ValueError:
        return None
    if jump <= 0:
        return None
    lk = new.get("lk", "")
    if lk.startswith("soccer"):
        return f"Goal! Goal for {me['name']}!"
    if lk.startswith("football"):
        if jump >= 6:
            return f"Touchdown, {me['name']}!"
        if jump == 3:
            return f"Field goal, {me['name']}."
    return None                          # basketball scores too often to call every basket


def final_call(g):
    """The final-score line, or None if ESPN doesn't show the game as finished yet."""
    try:
        done = my_games(g["lk"], MY_TEAMS[g["lk"]], "post")
    except Exception:
        return None
    g = next((x for x in done if x["id"] == g["id"]), None)
    if g is None:
        return None
    me, them = my_side(g)
    a, b = int(me["score"]), int(them["score"])
    verb = "win" if a > b else "lose" if a < b else "draw"
    name = me["name"]
    the = "The " if not g.get("lk", "").startswith("soccer") else ""
    return f"Final score. {the}{name} {verb}, {spoken_score(a)} to {spoken_score(b)}."


def poll_scores():
    seen = None                          # games already live when the sign started don't jingle
    last = {}
    while True:
        try:
            data = fetch_scores()
            ids = {g["id"] for g in data}
            if seen is not None:
                for g in data:
                    if g["id"] not in seen:
                        me, _ = my_side(g)
                        steps = [("file", "ballgame")] if GAME_JINGLE else []
                        if SPORTS_CALLS:
                            steps.append(("say", f"Game time! The {me['name']} are starting."
                                          if not g.get("lk", "").startswith("soccer") else f"Kick off! {me['name']} are playing."))
                        if steps:
                            speak(*steps)
                    elif SPORTS_CALLS and g["id"] in last:
                        line = score_calls(last[g["id"]], g)
                        if line:
                            speak(("say", line))
                carry = {}
                for gid, g in last.items():
                    if gid not in ids:              # gone from the live list: finished, or a hiccup
                        line = final_call(g) if SPORTS_CALLS else None
                        if line:
                            speak(("file", "chime"), ("say", line))
                        elif SPORTS_CALLS and g.get("tries", 0) < 10:
                            carry[gid] = dict(g, tries=g.get("tries", 0) + 1)   # check again next time
            else:
                carry = {}
            seen = ids if seen is None else seen | ids
            last = dict(carry, **{g["id"]: g for g in data})
            with lock:
                state["scores"], state["scores_ok"] = data, time.time()
        except Exception as ex:          # keep the last good scores on any error
            print("scores fetch failed:", ex, flush=True)
        with lock:
            busy = bool(state["scores"])
        time.sleep(SCORES_POLL_LIVE if busy else SCORES_POLL_IDLE)


def live_games():
    with lock:
        games = list(state["scores"])
        fresh = time.time() - state["scores_ok"] < 15 * 60    # hide scores that have gone stale
    return games if fresh else []


def draw_game(canvas, fonts, game):
    white, dim = graphics.Color(240, 240, 240), graphics.Color(140, 145, 155)
    amber, grey = graphics.Color(255, 170, 0), graphics.Color(100, 105, 115)
    scores = []
    for t in game["teams"]:
        try:
            scores.append(int(t["score"]))
        except ValueError:
            scores.append(0)
    for i, t in enumerate(game["teams"][:2]):
        y = i * 16
        fill(canvas, 1, y + 2, 24, 12, t["rgb"])
        name = t["abbr"]
        graphics.DrawText(canvas, fonts["small"], 13 - text_width(fonts["small"], name) // 2, y + 11,
                          graphics.Color(*t.get("ink", (255, 255, 255))), name)
        leading = scores[i] >= max(scores)
        graphics.DrawText(canvas, fonts["huge"], 29, y + 14, white if leading else dim, str(t["score"]))
        if t["ball"]:                                   # who has the ball (football)
            for dx in range(-2, 3):
                fill(canvas, 30 + text_width(fonts["huge"], str(t["score"])) + 3 + abs(dx) // 2,
                     y + 7 + dx, 4 - abs(dx), 1, (170, 95, 40))
    right = 127
    graphics.DrawText(canvas, fonts["big"], right - text_width(fonts["big"], game["period"]), 12, amber, game["period"])
    if game["clock"]:
        graphics.DrawText(canvas, fonts["big"], right - text_width(fonts["big"], game["clock"]), 27, amber, game["clock"])
    tag = game["note"] or game["league"]
    graphics.DrawText(canvas, fonts["tiny"], 72 - text_width(fonts["tiny"], tag) // 2, 19, grey, tag)


def draw_scores(canvas, fonts, now, into=0):
    with lock:
        state["showing"] = None
    games = live_games()
    if games:
        draw_game(canvas, fonts, games[int(into // SCORE_SECONDS) % len(games)])


def recap_length(games):
    return 4 + RECAP_CARD * len(games) + 5 if games else 0


def recap_into(now):
    """Seconds into the Sunday recap if it's playing right now, else None."""
    with lock:
        games = list(state["recap"])
    length = recap_length(games)
    if not length:
        return None
    if state.get("recap_test"):
        return (now - state["recap_test"]) % (length + 2)
    local = datetime.fromtimestamp(now, NY)
    if local.weekday() != RECAP_DAY:
        return None
    for hhmm in RECAP_TIMES:
        hh, mm = map(int, hhmm.split(":"))
        d = now - local.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        if 0 <= d < length:
            return d
    return None


RESULT_RGB = {"W": (60, 200, 90), "L": (230, 60, 45), "D": (245, 190, 30)}


def draw_trophy(canvas, x, y):
    gold, dark = (245, 190, 40), (170, 120, 20)
    fill(canvas, x + 3, y, 11, 8, gold); fill(canvas, x + 4, y + 8, 9, 2, gold); fill(canvas, x + 6, y + 10, 5, 2, gold)
    fill(canvas, x + 7, y + 12, 3, 4, dark); fill(canvas, x + 4, y + 16, 9, 2, gold); fill(canvas, x + 3, y + 18, 11, 2, dark)
    for dy in range(5):                                  # handles
        canvas.SetPixel(x + 1, y + 1 + dy, *gold); canvas.SetPixel(x + 15, y + 1 + dy, *gold)
    canvas.SetPixel(x + 2, y + 6, *gold); canvas.SetPixel(x + 14, y + 6, *gold)
    fill(canvas, x + 6, y + 2, 2, 4, (255, 235, 150))   # shine


def draw_recap(canvas, fonts, into):
    with lock:
        state["showing"] = None
        games = list(state["recap"])
    if not games:
        return
    counts = {k: sum(g["result"] == k for g in games) for k in "WLD"}
    t = into
    if t < 4:                                            # title card
        draw_trophy(canvas, 3, 6)
        graphics.DrawText(canvas, fonts["tiny"], 26, 7, graphics.Color(150, 160, 175), "YOUR TEAMS THIS WEEK")
        x = 26
        for k in "WLD":
            if k == "D" and not counts["D"]:
                continue
            word = f"{counts[k]}{k}"
            graphics.DrawText(canvas, fonts["huge"], x, 26, graphics.Color(*RESULT_RGB[k]), word)
            x += text_width(fonts["huge"], word) + 7
        return
    t -= 4
    if t < RECAP_CARD * len(games):                      # one card per game
        g = games[int(t // RECAP_CARD)]
        slide = max(0, round(128 * (1 - (t % RECAP_CARD) / 0.35)))
        x = slide
        me, them = g["me"], g["them"]
        fill(canvas, x + 1, 2, 26, 12, me["rgb"])
        graphics.DrawText(canvas, fonts["small"], x + 14 - text_width(fonts["small"], me["abbr"]) // 2, 11,
                          graphics.Color(*me["ink"]), me["abbr"])
        grey = graphics.Color(130, 135, 145)
        graphics.DrawText(canvas, fonts["tiny"], x + 1, 22, grey, g["league"])
        graphics.DrawText(canvas, fonts["tiny"], x + 1, 30, grey, g["day"].upper())
        graphics.DrawText(canvas, fonts["huge"], x + 32, 15, graphics.Color(*RESULT_RGB[g["result"]]), g["result"])
        score = f"{me['score']}-{them['score']}"
        graphics.DrawText(canvas, fonts["huge"], x + 46, 15, graphics.Color(240, 240, 240), score)
        fill(canvas, x + 46, 21, 3, 8, them["rgb"])
        graphics.DrawText(canvas, fonts["small"], x + 52, 28, graphics.Color(170, 175, 185),
                          ("vs " if g["home"] else "at ") + them["abbr"])
        return
    # closing card: a row of result chips
    verdict = ("GREAT WEEK!" if counts["W"] and not counts["L"] else "GOOD WEEK" if counts["W"] > counts["L"]
               else "TOUGH WEEK" if counts["L"] > counts["W"] else "EVEN WEEK")
    graphics.DrawText(canvas, fonts["big"], 64 - text_width(fonts["big"], verdict) // 2, 11,
                      graphics.Color(240, 240, 240), verdict)
    n = len(games)
    size = min(12, (124 - 2 * (n - 1)) // n)
    x0 = 64 - (n * size + (n - 1) * 2) // 2
    for i, g in enumerate(games):
        fill(canvas, x0 + i * (size + 2), 16, size, 13, RESULT_RGB[g["result"]])
        if size >= 7:
            graphics.DrawText(canvas, fonts["small"], x0 + i * (size + 2) + size // 2 - 2, 26,
                              graphics.Color(10, 10, 10), g["result"])


# ---------------- cat show: Milo & Luna ----------------
CAT_K, CAT_O = (55, 55, 70), (115, 115, 135)            # Milo's black fur, and its outline
CAT_W = (235, 235, 235)
TABBY, STRIPE = (155, 142, 120), (70, 62, 55)            # Luna
SCROLL_SPEED = 40                                        # pixels per second
DANCE_SPEED = 32
SLEEP_SECONDS, WAKE_SECONDS = 7.0, 6.5


def oval(canvas, cx, cy, rx, ry, rgb, grow=0):
    rx, ry = rx + grow, ry + grow
    for dy in range(-ry, ry + 1):
        for dx in range(-rx, rx + 1):
            if (dx / (rx + 0.4)) ** 2 + (dy / (ry + 0.4)) ** 2 <= 1:
                canvas.SetPixel(cx + dx, cy + dy, *rgb)


def thick_line(canvas, x0, y0, x1, y1, rgb):
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(n + 1):
        x, y = round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n)
        fill(canvas, x, y, 2, 2, rgb)


def munch_plan(fonts):
    """The show's scenes and how long each lasts, in seconds."""
    text_w = text_width(fonts["huge"], MUNCH_TEXT) + 24
    return [("scroll", MUNCH_SCROLLS * (128 + text_w) / SCROLL_SPEED),
            ("dance", MILO_DANCES * (128 + 34) / DANCE_SPEED),
            ("sleep", SLEEP_SECONDS), ("wake", WAKE_SECONDS)]


def munch_into(now, fonts):
    """Seconds into the cat show if it's running right now, else None."""
    length = sum(sec for _, sec in munch_plan(fonts))
    if state.get("munch_test"):                       # --cats: loop the show forever
        return (now - state["munch_test"]) % (length + 2)
    local = datetime.fromtimestamp(now, NY)
    for hhmm in MUNCH_TIMES:
        hh, mm = map(int, hhmm.split(":"))
        d = now - local.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp()
        if 0 <= d < length:
            return d
    return None


def draw_fish(canvas, x, y):
    art = ["..##....#", ".####..##", "##.#####.", ".####..##", "..##....#"]
    for j, row in enumerate(art):
        for i, ch in enumerate(row):
            if ch == "#":
                canvas.SetPixel(x + i, y + j, 255, 140, 30)


def draw_milo(canvas, cx, by, frame):
    """Milo the tuxedo, dancing. by = the row her feet stand on."""
    by -= frame % 2                                     # bounce
    up_left = frame % 2 == 0
    # arms and tail first so the body sits on top
    for side, up in ((-1, up_left), (1, not up_left)):
        sx = cx - 6 if side < 0 else cx + 5
        hx, hy = (sx + side * 5, by - 21) if up else (sx + side * 4, by - 6)
        thick_line(canvas, sx, by - 12, hx, hy, CAT_O)
        disc(canvas, hx + (1 if side > 0 else 0), hy, 1, CAT_W)
    wag = 1 if frame % 2 else -1
    thick_line(canvas, cx + 5, by - 3, cx + 9, by - 6, CAT_O)
    thick_line(canvas, cx + 9, by - 6, cx + 10 + wag, by - 12, CAT_O)
    # outline, then fur
    for grow, fur in ((1, CAT_O), (0, CAT_K)):
        oval(canvas, cx, by - 8, 6, 6, fur, grow)
        oval(canvas, cx, by - 19, 7, 6, fur, grow)
    for ex in (cx - 7, cx + 3):                         # ears
        for r in range(4):
            fill(canvas, ex + (0 if ex < cx else 3 - r), by - 27 + r, r + 1, 1, CAT_O)
        canvas.SetPixel(ex + (1 if ex < cx else 2), by - 25, 230, 140, 160)
    oval(canvas, cx, by - 8, 3, 5, CAT_W)                # white chest
    for y in range(by - 24, by - 15):                    # white blaze up the face
        hw = (y - (by - 24)) // 3
        fill(canvas, cx - 1 - hw, y, 2 + 2 * hw, 1, CAT_W)
    for y, w in ((by - 16, 6), (by - 15, 8), (by - 14, 8), (by - 13, 4)):
        fill(canvas, cx - w // 2, y, w, 1, CAT_W)        # muzzle
    for ex, px in ((cx - 5, cx - 4), (cx + 3, cx + 3)):  # eyes
        fill(canvas, ex, by - 20, 2, 2, (190, 210, 80))
        canvas.SetPixel(px, by - 20, 10, 10, 10)
    fill(canvas, cx - 1, by - 16, 2, 1, (90, 50, 55))    # nose
    for s in (-1, 1):                                    # whiskers
        x0 = cx - 5 if s < 0 else cx + 4
        for dy in (-1, 1):
            for k in range(1, 5):
                canvas.SetPixel(x0 + s * k, by - 15 + (dy if k > 2 else 0), 200, 200, 200)
    lift = frame % 4                                     # legs: one kicks up now and then
    for lx, kick in ((cx - 5, lift == 1), (cx + 2, lift == 3)):
        fill(canvas, lx, by - 3 - 2 * kick, 3, 2, CAT_K)
        fill(canvas, lx, by - 1 - 2 * kick, 3, 2, CAT_W)


def draw_note(canvas, x, y, rgb):
    fill(canvas, x + 2, y, 1, 5, rgb); fill(canvas, x + 3, y, 2, 1, rgb)
    fill(canvas, x, y + 4, 2, 2, rgb); canvas.SetPixel(x + 2, y + 5, *rgb)


def draw_luna(canvas, bx, by, awake, breath=0):
    """Luna the tabby, curled up. bx = middle of her head, by = the floor."""
    hy = by - (9 if awake else 6)
    oval(canvas, bx + 13, by - 6, 13, 6 + breath, TABBY)               # body
    for y in range(by - 12 - breath, by - 2):
        for x in range(bx + 4, bx + 27):
            inside = ((x - bx - 13) / 13.4) ** 2 + ((y - by + 6) / (6.4 + breath)) ** 2 <= 1
            if inside and (x + (y // 3)) % 4 == 0:
                canvas.SetPixel(x, y, *STRIPE)
    for k in range(24):                                               # tail around the front
        x = bx + 26 - k
        canvas.SetPixel(x, by, *(STRIPE if (k // 2) % 2 else TABBY))
        canvas.SetPixel(x, by - 1, *(STRIPE if (k // 2) % 2 else TABBY))
    oval(canvas, bx, hy, 6, 5, (35, 30, 28), grow=1)                   # head, outlined
    oval(canvas, bx, hy, 6, 5, TABBY)
    if awake:                                                          # ears pinned back: grumpy
        fill(canvas, bx - 9, hy - 4, 4, 2, TABBY); fill(canvas, bx + 6, hy - 4, 4, 2, TABBY)
    else:
        for ex in (bx - 5, bx + 2):
            for r in range(3):
                fill(canvas, ex + (0 if ex < bx else 2 - r), hy - 7 + r, r + 1, 1, TABBY)
    for sx in (bx - 2, bx, bx + 2):                                    # the tabby "M"
        fill(canvas, sx, hy - 4, 1, 2, STRIPE)
    oval(canvas, bx, hy + 3, 2, 1, CAT_W)                              # white muzzle
    fill(canvas, bx + 4, by - 1, 6, 2, CAT_W)                          # front paws
    fill(canvas, bx, hy + 1, 1, 2, (235, 130, 140))                    # pink nose
    if awake:
        for s in (-1, 1):
            ex = bx - 4 if s < 0 else bx + 3
            fill(canvas, ex, hy, 2, 1, (150, 220, 90))                 # half-open green eyes
            canvas.SetPixel(ex + (1 if s < 0 else 0), hy - 1, *STRIPE)
            canvas.SetPixel(ex + (0 if s < 0 else 1), hy - 2, *STRIPE)  # angry brows
            canvas.SetPixel(ex + (-1 if s < 0 else 2), hy - 3, *STRIPE)
        fill(canvas, bx - 1, hy + 4, 3, 1, (90, 60, 60))               # frown
    else:
        for ex in (bx - 4, bx + 2):                                    # closed eyes
            for dx, dy in ((0, 0), (1, 1), (2, 0)):
                canvas.SetPixel(ex + dx, hy + dy, 25, 20, 18)


def draw_munch(canvas, fonts, into):
    with lock:
        state["showing"] = None
    t = into
    for scene, sec in munch_plan(fonts):
        if t < sec:
            break
        t -= sec
    else:
        return
    if scene == "scroll":
        text_w = text_width(fonts["huge"], MUNCH_TEXT)
        lap = 128 + text_w + 24
        x = 128 - (t * SCROLL_SPEED) % lap
        draw_fish(canvas, round(x), 12)
        graphics.DrawText(canvas, fonts["huge"], round(x) + 12, 23, graphics.Color(255, 190, 40), MUNCH_TEXT)
        draw_fish(canvas, round(x) + text_w + 15, 12)
    elif scene == "dance":
        lap = 128 + 34
        p, x = divmod(t * DANCE_SPEED, lap)
        cx = round(x) - 17 if int(p) % 2 == 0 else 128 + 17 - round(x)   # back and forth
        frame = int(t * 4)
        draw_milo(canvas, cx, 31, frame)
        for i, nx in enumerate((cx - 22, cx + 16)):
            if (frame + i) % 2:
                draw_note(canvas, nx, 4 + (frame % 3), (120, 200, 255))
    elif scene == "sleep":
        draw_luna(canvas, 18, 30, False, breath=int(t / 1.2) % 2)
        for i, ch in enumerate("ZzZzzZ"):
            if t >= 0.6 + i * 0.8:
                font = fonts["big"] if ch == "Z" else fonts["small"]
                bob = round(math.sin(t * 2 + i))
                graphics.DrawText(canvas, font, 32 + i * 14, 17 - i * 2 + bob,
                                  graphics.Color(150, 190, 255), ch)
    else:                                                  # wake up grumpy
        shake = (1 if int(t * 12) % 2 else -1) if t < 0.8 else 0
        draw_luna(canvas, 18 + shake, 30, True)
        if t > 0.4:
            for dx, dy in ((0, 0), (2, 0), (1, 1), (0, 2), (2, 2)):         # anger mark
                canvas.SetPixel(28 + dx, 12 + dy, 235, 60, 45)
        if t > 0.8:
            word = "moowwww"[:min(7, int((t - 0.8) / 0.15) + 1)]
            x0, x1, y0, y1 = 44, 124, 2, 22                                  # speech bubble
            fill(canvas, x0 + 1, y0, x1 - x0 - 1, 1, (200, 200, 210)); fill(canvas, x0 + 1, y1, x1 - x0 - 1, 1, (200, 200, 210))
            fill(canvas, x0, y0 + 1, 1, y1 - y0 - 1, (200, 200, 210)); fill(canvas, x1, y0 + 1, 1, y1 - y0 - 1, (200, 200, 210))
            for k in range(4):
                canvas.SetPixel(x0 - 1 - k, y1 - 4 + k, 200, 200, 210)
            graphics.DrawText(canvas, fonts["huge"], x0 + 8, y0 + 15, graphics.Color(255, 120, 80), word)


# ---------------- Milo's activities (every 30 minutes) ----------------
def pline(canvas, x0, y0, x1, y1, rgb):
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(n + 1):
        canvas.SetPixel(round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n), *rgb)


def say(canvas, fonts, font, x, y, rgb, words):
    graphics.DrawText(canvas, fonts[font], x, y, graphics.Color(*rgb), words)


CAT_LOOKS = {
    "milo": {"fur": CAT_K, "edge": CAT_O, "arm": CAT_O, "eye": (190, 210, 80), "nose": (90, 50, 55),
              "blaze": True, "stripes": False},
    "luna": {"fur": TABBY, "edge": (95, 85, 70), "arm": (130, 118, 98), "eye": (130, 215, 90),
             "nose": (235, 130, 140), "blaze": False, "stripes": True},
}


def milo(canvas, cx, by, l=(-10, -6), r=(9, -6), kick=0, eyes="open", hat=None, tail=0, who="milo"):
    """A cat, posed: Milo the tuxedo, or Luna the tabby with who="luna".
    l and r are where the paws are, relative to (cx, by).
    kick: 0 none, 1 left leg up, 2 right leg up. eyes: open, closed, happy, grumpy."""
    look = CAT_LOOKS[who]
    for (hx, hy), sx in ((l, cx - 6), (r, cx + 5)):                   # arms first
        thick_line(canvas, sx, by - 12, cx + hx, by + hy, look["arm"])
        disc(canvas, cx + hx + (1 if hx > 0 else 0), by + hy, 1, CAT_W)
    thick_line(canvas, cx + 5, by - 3, cx + 9, by - 6, look["arm"])    # tail
    thick_line(canvas, cx + 9, by - 6, cx + 10 + tail, by - 12, look["arm"])
    if look["stripes"]:
        for k in range(0, 8, 3):
            canvas.SetPixel(cx + 9 + (k * (1 + tail)) // 8, by - 6 - k, *STRIPE)
    for grow, fur in ((1, look["edge"]), (0, look["fur"])):
        oval(canvas, cx, by - 8, 6, 6, fur, grow)
        oval(canvas, cx, by - 19, 7, 6, fur, grow)
    for ex in (cx - 7, cx + 3):                                       # ears
        for k in range(4):
            fill(canvas, ex + (0 if ex < cx else 3 - k), by - 27 + k, k + 1, 1, look["edge"] if who == "milo" else look["fur"])
        canvas.SetPixel(ex + (1 if ex < cx else 2), by - 25, 230, 140, 160)
    if look["stripes"]:                                               # tabby stripes
        for sx in (cx - 2, cx, cx + 2):
            fill(canvas, sx, by - 25, 1, 3, STRIPE)
        for dy in (-11, -8, -5):
            fill(canvas, cx - 6, by + dy, 2, 1, STRIPE); fill(canvas, cx + 5, by + dy, 2, 1, STRIPE)
        for dy in (-20, -17):
            fill(canvas, cx - 7, by + dy, 2, 1, STRIPE); fill(canvas, cx + 6, by + dy, 2, 1, STRIPE)
    oval(canvas, cx, by - 8, 3, 5, CAT_W)                             # chest
    if look["blaze"]:
        for y in range(by - 24, by - 15):                             # blaze
            hw = (y - (by - 24)) // 3
            fill(canvas, cx - 1 - hw, y, 2 + 2 * hw, 1, CAT_W)
    for y, w in ((by - 16, 6), (by - 15, 8), (by - 14, 8), (by - 13, 4)):
        fill(canvas, cx - w // 2, y, w, 1, CAT_W)
    eye = look["eye"]
    for ex in (cx - 5, cx + 3):                                       # eyes
        if eyes == "closed":
            fill(canvas, ex, by - 19, 2, 1, (10, 10, 10))
        elif eyes == "happy":
            canvas.SetPixel(ex, by - 19, *eye); canvas.SetPixel(ex + 1, by - 20, *eye)
            canvas.SetPixel(ex + 2, by - 19, *eye)
        elif eyes == "grumpy":
            fill(canvas, ex, by - 19, 2, 1, eye)
            canvas.SetPixel(ex + (1 if ex < cx else 0), by - 21, *STRIPE)
            canvas.SetPixel(ex + (0 if ex < cx else 1), by - 22, *STRIPE)
        else:
            fill(canvas, ex, by - 20, 2, 2, eye)
            canvas.SetPixel(ex + (1 if ex < cx else 0), by - 20, 10, 10, 10)
    fill(canvas, cx - 1, by - 16, 2, 1, look["nose"])                 # nose
    for s in (-1, 1):                                                 # whiskers
        x0 = cx - 5 if s < 0 else cx + 4
        for dy in (-1, 1):
            for k in range(1, 5):
                canvas.SetPixel(x0 + s * k, by - 15 + (dy if k > 2 else 0), 200, 200, 200)
    for lx, up in ((cx - 5, kick == 1), (cx + 2, kick == 2)):          # legs
        fill(canvas, lx, by - 3 - 2 * up, 3, 2, look["fur"])
        fill(canvas, lx, by - 1 - 2 * up, 3, 2, CAT_W)
    if hat == "party":
        for k in range(6):
            fill(canvas, cx - 1 - k // 2, by - 31 + k, 2 + k // 2 * 2, 1, (230, 60, 160) if k % 2 else (255, 210, 40))
    elif hat == "chef":
        fill(canvas, cx - 4, by - 27, 9, 3, (240, 240, 240)); oval(canvas, cx, by - 30, 5, 2, (240, 240, 240))
    elif hat == "helmet":
        for a in range(0, 360, 8):
            canvas.SetPixel(round(cx + 11 * math.cos(math.radians(a))), round(by - 19 + 10 * math.sin(math.radians(a))),
                            150, 200, 255)


def swing(t, speed=4.0):
    """-1..1 back and forth."""
    return math.sin(t * speed)


def beat(t, bpm=120):
    return int(t * bpm / 60) % 2


GRASS, SKY_NIGHT = (40, 110, 50), (10, 14, 40)
WOOD, METAL = (150, 100, 55), (150, 155, 165)
RED, ORANGE, YELLOW, GREEN, BLUE, PINK, WHITE_ = ((230, 60, 45), (255, 140, 0), (250, 210, 40), (60, 200, 90),
                                                  (70, 140, 255), (240, 100, 170), (235, 235, 235))


def act_cooking(c, F, t):
    flame = [(255, 120, 20), (255, 200, 40), (70, 140, 255)]
    fill(c, 44, 27, 22, 5, METAL)
    for i in range(5):
        c.SetPixel(47 + i * 4, 26 - (int(t * 10 + i) % 2), *flame[(int(t * 8) + i) % 3])
    milo(c, 30, 31, l=(-10, -14 + round(2 * swing(t, 6))), r=(13, -11), hat="chef", eyes="happy")
    fill(c, 44, 21, 18, 2, (70, 70, 80)); pline(c, 43, 20, 37, 20, (70, 70, 80))    # pan
    flip = abs(math.sin(t * 1.6))
    h = round(flip * 12)
    w = 10 if (int(t * 1.6 / math.pi) % 2 == 0) else 4 + round(6 * abs(math.cos(t * 1.6)))
    fill(c, 53 - w // 2, 19 - h, w, 2, (225, 170, 90))
    for k in range(3):                                              # steam
        x = 68 + k * 6
        for j in range(6):
            c.SetPixel(x + round(1.5 * math.sin(t * 3 + j + k)), 22 - j * 2 - int(t * 6) % 2, 110, 110, 120)


def act_rapping(c, F, t):
    b = beat(t, 110)
    milo(c, 28, 31 - b, l=(-12, -18 if b else -10), r=(5, -16), kick=1 + b)
    disc(c, 35, 15 - b, 2, (90, 90, 100)); pline(c, 34, 17 - b, 33, 21 - b, (60, 60, 60))
    words = ["YO!", "MEOW", "MUNCH", "TIME!"]
    w = words[int(t / 1.1) % len(words)]
    say(c, F, "huge", 48, 24, (255, 190, 40) if b else (240, 100, 170), w)
    for k in range(3):
        draw_note(c, 110 + k * 6 - int(t * 8 + k * 9) % 12, 27 - (int(t * 10) + k * 7) % 18, (120, 200, 255))


def act_skiing(c, F, t):
    for x in range(128):
        y = 27 + round(2 * math.sin((x + t * 60) / 20))
        for yy in range(y, 32):
            c.SetPixel(x, yy, 225, 235, 245)
    for k in range(3):                                             # trees rush past
        tx = 128 - int(t * 60 + k * 50) % 170
        for j in range(8):
            fill(c, tx - j // 2, 14 + j, j + 1, 1, (30, 120, 60))
        fill(c, tx, 22, 1, 3, WOOD)
    by = 26 + round(2 * math.sin((40 + t * 60) / 20))
    milo(c, 40, by, l=(-13, -4), r=(11, -4), eyes="happy")
    pline(c, 26, by, 30, by + 5, METAL); pline(c, 51, by, 55, by + 5, METAL)       # poles
    fill(c, 30, by + 1, 20, 1, RED)                                                # skis
    for k in range(8):                                                             # snow spray
        c.SetPixel(28 - (int(t * 40) + k * 5) % 20, by - (k * 3) % 7, 255, 255, 255)


def act_surfing(c, F, t):
    for x in range(128):
        y = 22 + round(3 * math.sin((x + t * 50) / 10))
        for yy in range(y, 32):
            c.SetPixel(x, yy, 20, 70 + (yy - y) * 4, 160)
        c.SetPixel(x, y, 200, 230, 255)
    by = 23 + round(1.5 * math.sin(t * 3))
    milo(c, 50, by, l=(-12, -15), r=(11, -10), kick=2 if int(t) % 3 == 0 else 0)
    oval(c, 50, by + 1, 13, 1, (255, 210, 40))
    for k in range(6):
        c.SetPixel(30 - (int(t * 30) + k * 7) % 25, by - k * 2, 220, 240, 255)


def act_reading(c, F, t):
    colors = [RED, ORANGE, GREEN, BLUE, PINK, YELLOW, (150, 90, 200)]
    for k, col in enumerate(colors):                                 # bookshelf
        fill(c, 70 + k * 6, 12 - (k % 3), 4, 12 + (k % 3), col)
    fill(c, 68, 24, 44, 2, WOOD)
    milo(c, 30, 31, l=(-7, -10), r=(6, -10))
    fill(c, 22, 18, 7, 9, WHITE_); fill(c, 31, 18, 7, 9, WHITE_); fill(c, 29, 18, 2, 9, (120, 80, 50))
    for y in (20, 22, 24):
        fill(c, 23, y, 5, 1, (150, 150, 150)); fill(c, 32, y, 5, 1, (150, 150, 150))
    p = (t % 3) / 3
    if p > 0.8:                                                      # page turning
        x = 37 - round((p - 0.8) / 0.2 * 14)
        fill(c, x, 17, 1, 11, (255, 255, 255))


def act_moonwalking(c, F, t):
    disc(c, 112, 6, 4, (240, 235, 200)); disc(c, 114, 5, 3, (0, 0, 0))
    fill(c, 0, 31, 128, 1, (90, 60, 130))
    cx = 112 - round(t * 8)
    k = int(t * 4) % 2
    milo(c, cx, 30, l=(-11, -20), r=(9, -7), kick=1 + k)
    for j in range(6):
        sx = cx + 14 + j * 7
        if (int(t * 6) + j) % 3 == 0 and sx < 128:
            c.SetPixel(sx, 28 - j % 3 * 3, 255, 240, 120)


def act_dj(c, F, t):
    for k, col in enumerate((PINK, BLUE, GREEN)):                     # light beams
        a = t * 1.5 + k * 2
        pline(c, 64, 0, 64 + round(60 * math.sin(a)), 24, tuple(v // 3 for v in col))
    milo(c, 64, 31, l=(-12, -12 + beat(t, 128) * 2), r=(12, -12 - beat(t, 128) * 2), eyes="happy")
    fill(c, 38, 21, 52, 11, (60, 60, 70))
    for dx in (46, 82):
        disc(c, dx, 21, 5, (25, 25, 30)); disc(c, dx, 21, 1, (200, 60, 60))
        a = t * 8
        pline(c, dx, 21, dx + round(4 * math.cos(a)), 21 + round(4 * math.sin(a)) // 2, (180, 180, 190))


def act_guitar(c, F, t):
    milo(c, 34, 31, l=(-11, -14), r=(3, -9 + round(2 * swing(t, 12))), kick=2 if beat(t) else 0)
    thick_line(c, 31, 20, 18, 13, WOOD); fill(c, 16, 11, 3, 3, (60, 40, 20))
    oval(c, 35, 21, 5, 4, (220, 120, 40)); disc(c, 35, 21, 1, (40, 25, 10))
    for k in range(3):
        draw_note(c, 60 + k * 18, 22 - (int(t * 9) + k * 6) % 16, [PINK, YELLOW, BLUE][k])


def act_drums(c, F, t):
    hit = beat(t, 150)
    milo(c, 50, 29, l=(-12, -8 if hit else -15), r=(11, -15 if hit else -8))
    oval(c, 50, 26, 9, 5, (200, 40, 40)); oval(c, 50, 26, 6, 3, (240, 240, 240))  # bass drum
    fill(c, 31, 20, 9, 3, METAL); fill(c, 61, 20, 9, 3, METAL)
    cym = YELLOW if hit else (150, 120, 40)
    fill(c, 70, 12, 12, 1, cym); fill(c, 75, 13, 1, 15, METAL)
    fill(c, 20, 12, 12, 1, YELLOW if not hit else (150, 120, 40)); fill(c, 25, 13, 1, 15, METAL)
    if hit:
        for k in range(4):
            c.SetPixel(84 + k * 2, 9 - k, 255, 240, 150)


def act_painting(c, F, t):
    milo(c, 26, 31, l=(-11, -9), r=(12, -16 + round(3 * swing(t, 7))))
    oval(c, 14, 22, 4, 2, (200, 170, 120))
    for k, col in enumerate((RED, BLUE, YELLOW)):
        c.SetPixel(12 + k * 2, 22, *col)
    pline(c, 38, 15, 42, 11, WOOD)
    pline(c, 52, 30, 60, 4, WOOD); pline(c, 84, 30, 76, 4, WOOD)     # easel
    fill(c, 50, 4, 36, 22, (240, 240, 240))
    art = ["....#######.....", "..##.......##...", ".#..oo...oo..#..", "#..............#",
           "#....g....g....#", "#.....gggg.....#", ".#............#.", "..##........##..", "....########...."]
    cmap = {"#": (240, 140, 30), "o": (60, 120, 230), "g": (220, 60, 90)}
    show = min(len(art[0]), int(t / 10 * (len(art[0]) + 2)))
    for j, row in enumerate(art):
        for i, ch in enumerate(row[:show]):
            if ch in cmap:
                fill(c, 52 + i * 2, 6 + j * 2, 2, 2, cmap[ch])


def act_fishing(c, F, t):
    for x in range(128):
        y = 26 + round(math.sin((x + t * 20) / 6))
        for yy in range(y, 32):
            c.SetPixel(x, yy, 15, 50, 120)
    fill(c, 0, 26, 34, 6, WOOD)
    caught = t > 7
    milo(c, 18, 26, l=(-10, -12), r=(10, -16 if caught else -12), eyes="happy" if caught else "open")
    tip = (60, 3)
    pline(c, 28, 14, *tip, (180, 140, 90))
    if caught:
        k = min(1, (t - 7) / 1.5)
        fx, fy = 80 - round(30 * k), 26 - round(18 * math.sin(k * math.pi * 0.9))
        pline(c, tip[0], tip[1], fx, fy, (200, 200, 200))
        oval(c, fx, fy + 2, 4, 2, (255, 150, 60)); c.SetPixel(fx - 5, fy + 2, 255, 150, 60)
        say(c, F, "huge", 96, 22, YELLOW, "!")
    else:
        bob = round(math.sin(t * 5)) if t < 5 else round(2 * math.sin(t * 20))
        pline(c, tip[0], tip[1], 80, 25 + bob, (200, 200, 200))
        disc(c, 80, 25 + bob, 1, RED)


def act_sushi(c, F, t):
    oval(c, 68, 27, 28, 3, (230, 230, 235))
    left = max(0, 5 - int(t / 2))
    for k in range(left):
        x = 48 + k * 9
        fill(c, x, 21, 7, 4, (245, 245, 245)); fill(c, x, 20, 7, 2, (240, 110, 80))
    milo(c, 22, 31, l=(-10, -8), r=(9, -17 if int(t * 2) % 4 == 0 else -12), eyes="happy")
    pline(c, 31, 14, 44, 18, WOOD); pline(c, 31, 16, 44, 20, WOOD)
    if int(t * 2) % 4 == 1:
        say(c, F, "big", 90, 12, YELLOW, "nom")


def act_weights(c, F, t):
    up = (t % 2) < 1
    y = -22 if up else -13
    milo(c, 40, 31, l=(-12, y), r=(11, y), eyes="closed" if up else "open")
    by = 31 + y
    fill(c, 22, by, 38, 2, METAL)
    for x in (19, 58):
        fill(c, x, by - 4, 4, 10, RED)
    say(c, F, "big", 76, 20, YELLOW, f"REP {int(t / 2) + 1}")
    if up:
        c.SetPixel(50, 9, 120, 200, 255); c.SetPixel(51, 11, 120, 200, 255)


def act_jumprope(c, F, t):
    a = (t * 6) % (2 * math.pi)
    hop = round(4 * max(0, math.sin(a)))
    milo(c, 50, 31 - hop, l=(-13, -9), r=(12, -9))
    top = math.cos(a) > 0
    for i in range(41):
        u = i / 40
        x = 37 + round(26 * u)
        sag = round(math.sin(u * math.pi) * (24 if top else -4))
        y = (31 - hop - 9) - sag if top else 31 + (-1 if sag < -2 else 0)
        c.SetPixel(x, max(0, min(31, y)), 255, 120, 60)
    say(c, F, "big", 80, 20, YELLOW, f"x{int(t * 6 / (2 * math.pi)) + 1}")


def act_basketball(c, F, t):
    fill(c, 110, 4, 2, 28, METAL); fill(c, 102, 3, 10, 10, WHITE_); fill(c, 90, 12, 12, 1, ORANGE)
    for k in range(4):
        pline(c, 91 + k * 3, 13, 92 + k * 3, 18, (200, 200, 200))
    p = t % 4
    if p < 2:                                                       # dribble
        milo(c, 30, 31, l=(-10, -6), r=(11, -8))
        bx, byy = 43, 22 + round(7 * abs(math.sin(p * 6)))
    else:                                                           # shoot
        milo(c, 30, 31 - (2 if p < 2.4 else 0), l=(-9, -22), r=(10, -22), eyes="happy")
        k = min(1, (p - 2) / 1.2)
        bx = 40 + round(56 * k); byy = 8 - round(14 * math.sin(k * math.pi)) + round(10 * k)
        if p > 3.2:
            say(c, F, "small", 54, 30, YELLOW, "SWISH!")
    disc(c, bx, max(3, byy), 2, (235, 110, 30))


def act_soccer(c, F, t):
    fill(c, 0, 30, 128, 2, GRASS)
    p = (t * 2.2) % 2
    foot = int(t * 2.2) % 2
    milo(c, 50, 29, l=(-12, -12), r=(11, -12), kick=1 + foot)
    h = math.sin(p / 2 * math.pi)
    bx = 39 if foot == 0 else 61
    disc(c, bx, 26 - round(16 * h), 2, (245, 245, 245)); c.SetPixel(bx, 26 - round(16 * h), 30, 30, 30)
    say(c, F, "big", 80, 20, YELLOW, f"x{int(t * 2.2) + 1}")


def act_skate(c, F, t):
    fill(c, 0, 31, 128, 1, (120, 120, 130))
    for k in range(2):
        x = 128 - int(t * 40 + k * 70) % 160
        for j in range(5):
            fill(c, x - j // 2, 26 + j, j + 1, 1, ORANGE)
    p = (t * 40 + 20) % 160
    air = round(8 * math.sin(math.pi * min(1, max(0, (p - 100) / 40)))) if 100 < p < 140 else 0
    by = 27 - air
    milo(c, 44, by, l=(-12, -14), r=(11, -10), eyes="happy" if air else "open")
    fill(c, 35, by + 1, 20, 1, (200, 60, 60)); disc(c, 38, by + 3, 1, METAL); disc(c, 51, by + 3, 1, METAL)


def act_yoga(c, F, t):
    fill(c, 30, 31, 40, 1, (150, 90, 200))
    pose = int(t / 3) % 4
    poses = [dict(l=(-2, -27), r=(1, -27)), dict(l=(-14, -14), r=(13, -14)),
             dict(l=(-2, -27), r=(1, -27), kick=1), dict(l=(-8, -12), r=(7, -12))]
    milo(c, 50, 31, eyes="closed", **poses[pose])
    say(c, F, "small", 76, 12 - int(t * 2) % 4, (170, 200, 255), "ommm")


def act_karate(c, F, t):
    p = t % 3
    if p < 1.5:
        milo(c, 30, 31, l=(-12, -14), r=(12, -14))
        fill(c, 66, 12, 4, 18, WOOD)
    else:
        milo(c, 34, 31, l=(-12, -18), r=(30, -16), kick=2)
        k = min(4, round((p - 1.5) * 10))
        fill(c, 66 + k, 12 - k, 4, 8, WOOD); fill(c, 66 + k, 22 + k, 4, 8, WOOD)
        say(c, F, "huge", 76, 15, RED, "HI-YA!")


def act_swimming(c, F, t):
    cx = 140 - int(t * 14) % 170
    milo(c, cx, 34, l=(-12, -26) if beat(t, 70) else (-10, -10), r=(10, -10) if beat(t, 70) else (11, -26))
    for x in range(128):
        y = 23 + round(math.sin((x + t * 30) / 5))
        for yy in range(y, 32):
            c.SetPixel(x, yy, 20, 90, 180)
        c.SetPixel(x, y, 150, 210, 255)
    for k in range(4):
        c.SetPixel(cx + 12 + k * 3, 20 - (int(t * 8) + k * 3) % 8, 200, 230, 255)


def act_train(c, F, t):
    for x in range(0, 128, 6):
        fill(c, x, 31, 4, 1, (90, 70, 50))
    x0 = 130 - int(t * 22) % 230
    milo(c, x0 + 30, 34)
    car = (170, 175, 185)
    fill(c, x0, 6, 96, 4, car); fill(c, x0, 22, 96, 8, car)
    fill(c, x0, 10, 20, 12, car); fill(c, x0 + 40, 10, 56, 12, car)
    for w in (x0 + 48, x0 + 62, x0 + 76):
        fill(c, w, 12, 10, 8, (60, 70, 90))
    sign_bullet = x0 + 6
    disc(c, sign_bullet + 5, 16, 5, (0, 57, 166))
    say(c, F, "small", sign_bullet + 3, 19, WHITE_, "A")
    fill(c, x0, 26, 96, 1, (0, 57, 166))


def act_space(c, F, t):
    rnd = [(7, 4), (20, 25), (33, 9), (58, 3), (71, 28), (90, 14), (104, 26), (120, 5), (12, 17), (82, 6)]
    for i, (x, y) in enumerate(rnd):
        v = 140 + 100 * (int(t * 3 + i) % 2)
        c.SetPixel(x, y, v, v, v)
    disc(c, 108, 30, 14, (40, 90, 200)); oval(c, 102, 24, 4, 2, (60, 170, 80)); oval(c, 113, 28, 3, 2, (60, 170, 80))
    cx = 40 + round(8 * math.sin(t * 0.6)); by = 30 + round(2 * math.sin(t * 1.3))
    milo(c, cx, by, l=(-12, -18), r=(12, -12), hat="helmet", eyes="happy")


def act_pizza(c, F, t):
    bites = int(t / 2.5)
    milo(c, 30, 31, l=(-10, -7), r=(10, -18 if int(t * 2) % 5 < 2 else -12), eyes="happy")
    size = max(2, 10 - bites * 2)
    for k in range(size):
        fill(c, 41, 4 + k, size - k, 1, (240, 190, 70))
        if k % 3 == 1 and size - k > 2:
            c.SetPixel(42 + k % 2, 4 + k, 200, 50, 40)
    fill(c, 40, 4, 1, size, (190, 130, 60))
    if int(t * 2) % 5 == 1:
        say(c, F, "huge", 64, 22, YELLOW, "NOM")


def act_gaming(c, F, t):
    fill(c, 60, 2, 60, 26, (60, 60, 70)); fill(c, 62, 4, 56, 22, (10, 10, 30))
    py = 15 + round(7 * math.sin(t * 2))
    fill(c, 64, py - 3, 2, 6, WHITE_); fill(c, 114, 15 - round(7 * math.sin(t * 2 + 1)) - 3, 2, 6, WHITE_)
    bx = 66 + round(46 * abs((t * 0.8) % 2 - 1)); byy = 6 + round(18 * abs((t * 1.3) % 2 - 1))
    fill(c, bx, byy, 2, 2, GREEN)
    milo(c, 28, 31, l=(-4, -9), r=(3, -9), eyes="open")
    fill(c, 22, 20, 12, 4, (90, 90, 100))
    c.SetPixel(24, 21, *RED); c.SetPixel(31, 21 + beat(t, 200), *GREEN)


def act_coding(c, F, t):
    fill(c, 40, 30, 44, 2, METAL)
    fill(c, 44, 6, 36, 23, (40, 40, 45)); fill(c, 46, 8, 32, 19, (5, 15, 10))
    rows = int(t * 3)
    for j in range(6):
        n = (rows + j) * 7 % 23 + 6
        fill(c, 48 + (j * 3 + rows) % 5, 10 + j * 3, min(n, 28), 1, (60, 200, 90) if j % 2 else (120, 180, 255))
    milo(c, 24, 31, l=(-4, -8 + beat(t, 300)), r=(14, -8 - beat(t, 260)))
    if t > 8:
        fill(c, 86, 10, 40, 11, (30, 120, 60))
        say(c, F, "small", 88, 18, WHITE_, "PASSED")


def act_garden(c, F, t):
    fill(c, 0, 30, 128, 2, (100, 70, 40))
    fill(c, 70, 24, 10, 7, (190, 100, 60))
    grow = min(16, round(t * 1.8))
    fill(c, 74, 24 - grow, 2, grow, GREEN)
    if grow > 6:
        fill(c, 71, 24 - grow // 2, 3, 2, GREEN); fill(c, 77, 26 - grow // 2 - 3, 3, 2, GREEN)
    if t > 9:
        disc(c, 75, 24 - grow - 2, 2, PINK); c.SetPixel(75, 22 - grow, 255, 220, 60)
    milo(c, 34, 31, l=(-10, -8), r=(13, -14), eyes="happy" if t > 9 else "open")
    fill(c, 46, 14, 8, 6, (80, 150, 200)); pline(c, 54, 15, 58, 12, (80, 150, 200))
    if t < 9.5:
        for k in range(4):
            c.SetPixel(60 + k * 2, 13 + (int(t * 12) + k * 3) % 10, 120, 190, 255)


def act_snowman(c, F, t):
    for k in range(14):
        c.SetPixel((k * 37 + int(t * 6)) % 128, (k * 11 + int(t * 9)) % 32, 230, 230, 255)
    fill(c, 0, 30, 128, 2, (220, 230, 245))
    stage = int(t / 2)
    if stage >= 0: disc(c, 80, 25, 5, WHITE_)
    if stage >= 1: disc(c, 80, 15, 4, WHITE_)
    if stage >= 2: disc(c, 80, 7, 3, WHITE_); c.SetPixel(79, 6, 20, 20, 20); c.SetPixel(81, 6, 20, 20, 20)
    if stage >= 3: fill(c, 82, 7, 3, 1, ORANGE)
    if stage >= 4: fill(c, 76, 2, 9, 1, (30, 30, 30)); fill(c, 78, 0, 5, 2, (30, 30, 30))
    if stage >= 4: pline(c, 76, 15, 70, 11, WOOD); pline(c, 84, 15, 90, 11, WOOD)
    milo(c, 40, 31, l=(-12, -18 if stage >= 5 else -9), r=(11, -18 if stage >= 5 else -9),
          eyes="happy" if stage >= 5 else "open")


def act_kite(c, F, t):
    for cx0, cy0 in ((20, 6), (70, 10)):
        x = (cx0 + int(t * 6)) % 150 - 10
        oval(c, x, cy0, 6, 2, (200, 210, 225)); oval(c, x + 4, cy0 - 1, 4, 2, (200, 210, 225))
    kx, ky = 100 + round(6 * math.sin(t * 1.3)), 8 + round(3 * math.sin(t * 2.1))
    for j in range(5):
        fill(c, kx - j, ky - 4 + j, 2 * j + 1, 1, RED if j < 3 else YELLOW)
        fill(c, kx - j, ky + 4 - j, 2 * j + 1, 1, YELLOW if j < 3 else RED)
    for k in range(4):
        c.SetPixel(kx - k + round(math.sin(t * 4 + k)), ky + 5 + k * 2, *BLUE)
    milo(c, 30, 31, l=(-10, -8), r=(11, -20))
    pline(c, 42, 11, kx, ky + 4, (200, 200, 200))


def act_laser(c, F, t):
    dx = 64 + round(50 * math.sin(t * 1.7)); dy = 28 - round(10 * abs(math.sin(t * 2.3)))
    cx = 64 + round(50 * math.sin((t - 0.6) * 1.7))
    pounce = (t % 2.5) > 2
    milo(c, cx, 31 - (4 if pounce else 0), l=(-12, -20) if pounce else (-10, -6),
          r=(11, -20) if pounce else (9, -6), kick=1 + int(t * 6) % 2 if not pounce else 0)
    disc(c, dx, dy, 1, (255, 30, 30)); c.SetPixel(dx, dy, 255, 200, 200)


def act_party(c, F, t):
    for b in range(3):
        start = b * 1.3
        p = (t - start) % 4
        bx, byy = (20, 70, 108)[b], (8, 6, 10)[b]
        col = (PINK, YELLOW, BLUE)[b]
        if p < 1.6:
            r = round(p * 7)
            for a in range(0, 360, 30):
                c.SetPixel(bx + round(r * math.cos(math.radians(a))), byy + round(r * math.sin(math.radians(a)) * 0.7), *col)
    milo(c, 50, 31 - beat(t, 140), l=(-12, -22), r=(11, -22), hat="party", eyes="happy")
    for k in range(10):
        x = (k * 29 + int(t * 20)) % 128
        c.SetPixel(x, (k * 13 + int(t * 15)) % 32, *(RED, GREEN, YELLOW, PINK, BLUE)[k % 5])


MILO_ACTS = [
    ("MILO IS", "COOKING", act_cooking), ("MILO IS", "RAPPING", act_rapping), ("MILO IS", "SKIING", act_skiing), ("MILO IS", "SURFING", act_surfing),
    ("MILO IS", "READING", act_reading), ("MILO IS", "MOONWALKING", act_moonwalking), ("MILO IS", "DJING", act_dj), ("MILO IS", "ON GUITAR", act_guitar),
    ("MILO IS", "ON DRUMS", act_drums), ("MILO IS", "PAINTING", act_painting), ("MILO IS", "FISHING", act_fishing), ("MILO IS", "EATING SUSHI", act_sushi),
    ("MILO IS", "LIFTING", act_weights), ("MILO IS", "JUMPING ROPE", act_jumprope), ("MILO IS", "HOOPING", act_basketball),
    ("MILO IS", "JUGGLING", act_soccer), ("MILO IS", "SKATING", act_skate), ("MILO IS", "DOING YOGA", act_yoga), ("MILO IS", "DOING KARATE", act_karate),
    ("MILO IS", "SWIMMING", act_swimming), ("MILO IS", "ON THE A", act_train), ("MILO IS", "IN SPACE", act_space), ("MILO IS", "EATING PIZZA", act_pizza),
    ("MILO IS", "GAMING", act_gaming), ("MILO IS", "CODING", act_coding), ("MILO IS", "GARDENING", act_garden), ("MILO IS", "BUILDING A SNOWMAN", act_snowman),
    ("MILO IS", "FLYING A KITE", act_kite), ("MILO IS", "CHASING A LASER", act_laser), ("MILO IS", "PARTYING", act_party),
]


def luna(canvas, cx, by, **pose):
    milo(canvas, cx, by, who="luna", **pose)


def heart(c, x, y, rgb, big=False):
    art = [".##.##.", "#######", "#######", ".#####.", "..###..", "...#..."] if big else \
          [".#.#.", "#####", ".###.", "..#.."]
    for j, row in enumerate(art):
        for i, ch in enumerate(row):
            if ch == "#":
                c.SetPixel(x + i, y + j, *rgb)


def ground(c, rgb=(70, 70, 80)):
    fill(c, 0, 31, 128, 1, rgb)


# --- Milo on her own ---
def act_boxing(c, F, t):
    hit = beat(t, 140)
    fill(c, 82, 0, 1, 6, METAL)
    sway = 2 if hit else 0
    fill(c, 76 + sway, 6, 12, 22, (170, 40, 40)); fill(c, 76 + sway, 6, 12, 2, (120, 25, 25))
    milo(c, 52, 31, l=(-8, -16), r=(22 if hit else 10, -16), eyes="grumpy" if hit else "open")
    disc(c, 52 - 8, 15, 2, RED); disc(c, 52 + (22 if hit else 10), 15, 2, RED)
    if hit:
        say(c, F, "small", 94, 12, YELLOW, "POW")


def act_bowling(c, F, t):
    fill(c, 0, 28, 128, 4, (150, 100, 55))
    for k in range(4):
        fill(c, 0, 29 + (k % 2), 128, 1, (170, 120, 70)) if k == 0 else None
    roll = max(0, t - 2)
    bx = 30 + round(roll * 22)
    hit = bx >= 100
    for i, (px, py) in enumerate(((104, 18), (108, 16), (108, 20), (112, 14), (112, 18), (112, 22))):
        if hit:
            px += (i - 3) * 3; py -= 4 + i % 3 * 2
        fill(c, px, py, 2, 6, WHITE_); c.SetPixel(px, py + 1, *RED)
    milo(c, 20, 30, l=(-10, -8), r=(12 if t < 2 else 14, -6 if t < 2 else -3), eyes="happy" if hit else "open")
    disc(c, min(bx, 100), 25, 3, (40, 60, 200))
    if hit:
        say(c, F, "small", 52, 12, YELLOW, "STRIKE!")


def act_golf(c, F, t):
    fill(c, 0, 30, 128, 2, GRASS)
    fill(c, 110, 12, 1, 18, WHITE_); fill(c, 111, 12, 6, 4, RED)
    swing_t = min(1, t / 2)
    club = (-12, -22) if swing_t < 0.5 else (12, -20)
    milo(c, 30, 30, l=club, r=(club[0] + 2, club[1] + 1))
    pline(c, 30 + club[0], 30 + club[1], 30 + club[0] // 2, 29, METAL)
    if t > 1:
        k = min(1, (t - 1) / 4)
        bx, byy = 38 + round(72 * k), 28 - round(20 * math.sin(k * math.pi))
        disc(c, bx, byy, 1, WHITE_)
        if k >= 1:
            say(c, F, "small", 54, 12, YELLOW, "HOLE IN ONE")


def act_baking(c, F, t):
    fill(c, 52, 28, 50, 3, WOOD)
    layers = min(3, int(t / 2) + 1)
    for k in range(layers):
        fill(c, 62 + k * 3, 23 - k * 5, 30 - k * 6, 5, [(240, 200, 220), (250, 230, 180), (240, 160, 190)][k])
    if t > 6:
        for k in range(3):
            fill(c, 70 + k * 6, 6, 1, 4, (150, 200, 255))
            c.SetPixel(70 + k * 6, 4 + int(t * 8 + k) % 2, 255, 200, 40)
    milo(c, 28, 31, l=(-10, -10), r=(13, -14), hat="chef", eyes="happy" if t > 6 else "open")


def act_coffee(c, F, t):
    fill(c, 50, 18, 12, 11, WHITE_); fill(c, 51, 19, 10, 2, (110, 70, 40))
    for k in range(3):
        c.SetPixel(62, 20 + k, *WHITE_)
    c.SetPixel(63, 21, *WHITE_)
    for k in range(3):
        x = 53 + k * 3
        for j in range(5):
            c.SetPixel(x + round(math.sin(t * 3 + j + k)), 16 - j * 2 - int(t * 4) % 2, 140, 140, 150)
    sip = (t % 4) > 3
    milo(c, 30, 31, l=(-10, -8), r=(18 if sip else 19, -9 if sip else -6), eyes="closed" if sip else "open")
    say(c, F, "small", 76, 18, (255, 190, 60), "ahh" if sip else "")


def act_bath(c, F, t):
    milo(c, 50, 36, l=(-12, -24), r=(11, -24), eyes="happy")
    fill(c, 28, 24, 46, 8, WHITE_); fill(c, 30, 31, 3, 1, METAL); fill(c, 68, 31, 3, 1, METAL)
    for k in range(9):
        x = 30 + k * 5
        disc(c, x, 24 - (k % 2), 2, (200, 225, 255))
    for k in range(5):
        y = 20 - int(t * 6 + k * 5) % 22
        disc(c, 80 + k * 9, y, 1 + k % 2, (180, 210, 255))


def act_bubbles(c, F, t):
    milo(c, 30, 31, l=(-10, -8), r=(9, -18))
    disc(c, 41, 12, 2, METAL); c.SetPixel(41, 12, 0, 0, 0)
    for k in range(7):
        p = (t * 0.6 + k / 7) % 1
        x = 44 + round(80 * p); y = 12 - round(8 * math.sin(p * 6 + k)) + round(10 * p)
        r = 1 + k % 3
        for a in range(0, 360, 45):
            c.SetPixel(x + round(r * math.cos(math.radians(a))), y + round(r * math.sin(math.radians(a))),
                       *(PINK, BLUE, (180, 255, 220))[k % 3])


def act_bike(c, F, t):
    for x in range(0, 128, 8):
        fill(c, (x - int(t * 40)) % 128, 31, 4, 1, (90, 90, 100))
    for wx in (40, 64):
        for a in range(0, 360, 30):
            c.SetPixel(wx + round(6 * math.cos(math.radians(a + t * 300))), 25 + round(6 * math.sin(math.radians(a + t * 300))),
                       *METAL)
    pline(c, 40, 25, 52, 17, RED); pline(c, 52, 17, 64, 25, RED); pline(c, 46, 17, 58, 17, RED)
    milo(c, 52, 22, l=(-6, -10), r=(8, -10), kick=1 + int(t * 4) % 2, eyes="happy")


def act_car(c, F, t):
    for x in range(0, 128, 10):
        fill(c, (x - int(t * 60)) % 128, 31, 5, 1, (230, 200, 40))
    milo(c, 52, 26, l=(-6, -12), r=(6, -12))
    fill(c, 30, 19, 50, 9, (220, 60, 50)); fill(c, 42, 13, 6, 6, (220, 60, 50)); fill(c, 64, 13, 8, 6, (220, 60, 50))
    disc(c, 40, 28, 3, (40, 40, 45)); disc(c, 70, 28, 3, (40, 40, 45))
    disc(c, 78, 22, 1, YELLOW)
    if int(t * 2) % 2:
        say(c, F, "small", 92, 14, YELLOW, "BEEP")


def act_plane(c, F, t):
    for k in range(3):
        x = (k * 50 - int(t * 30)) % 160 - 16
        oval(c, x, 6 + k * 8, 6, 2, (200, 210, 225))
    y = 16 + round(3 * math.sin(t * 1.5))
    fill(c, 30, y, 50, 7, WHITE_); fill(c, 50, y + 3, 14, 2, (60, 120, 220))
    fill(c, 26, y - 5, 6, 8, RED); fill(c, 44, y + 6, 20, 2, (200, 200, 210))
    milo(c, 68, y + 6, l=(-6, -8), r=(6, -8), eyes="happy")
    for k in range(2):
        pline(c, 81, y + 1 + k * 4, 84, y + 3 - k * 2 + round(2 * math.sin(t * 30)), METAL)


def act_balloon(c, F, t):
    y = 20 - round(t * 1.5)
    disc(c, 64, y - 8, 11, (230, 70, 60))
    for k in range(-10, 11, 5):
        fill(c, 64 + k, y - 18, 2, 20, YELLOW if k % 10 else (230, 70, 60))
    pline(c, 56, y + 2, 59, y + 10, WOOD); pline(c, 72, y + 2, 69, y + 10, WOOD)
    milo(c, 64, y + 26, l=(-12, -18), r=(11, -10), eyes="happy")
    fill(c, 56, y + 14, 16, 8, WOOD)


def act_rocket(c, F, t):
    lift = max(0, round((t - 3) * 6))
    by = 30 - lift
    fill(c, 44, by - 26, 16, 26, WHITE_)
    for k in range(6):
        fill(c, 46 + k, by - 32 + k, 12 - 2 * k, 1, RED)
    disc(c, 52, by - 16, 4, (60, 100, 200))
    milo(c, 52, by - 6, l=(-4, -10), r=(4, -10), eyes="happy")
    fill(c, 40, by - 6, 4, 6, RED); fill(c, 60, by - 6, 4, 6, RED)
    if t > 2:
        for k in range(10):
            c.SetPixel(48 + k % 8, by + 1 + (k * 3 + int(t * 20)) % 8, *(YELLOW, ORANGE, RED)[k % 3])
    if t < 3:
        say(c, F, "huge", 80, 24, YELLOW, str(3 - int(t)))


def act_rowing(c, F, t):
    for x in range(128):
        y = 25 + round(math.sin((x + t * 20) / 7))
        for yy in range(y, 32):
            c.SetPixel(x, yy, 20, 70, 150)
    oval(c, 54, 26, 20, 2, WOOD)
    a = math.sin(t * 3)
    milo(c, 54, 25, l=(-12, -10 + round(3 * a)), r=(11, -10 + round(3 * a)))
    pline(c, 42, 15 + round(3 * a), 26 - round(4 * a), 29, (200, 160, 100))
    pline(c, 66, 15 + round(3 * a), 82 + round(4 * a), 29, (200, 160, 100))


def act_sled(c, F, t):
    for k in range(12):
        c.SetPixel((k * 37 + int(t * 10)) % 128, (k * 11 + int(t * 12)) % 32, 230, 230, 255)
    for x in range(128):
        y = 10 + x // 6
        for yy in range(y, 32):
            c.SetPixel(x, yy, 230, 240, 250)
    x = int(t * 11) % 140 - 10
    y = 10 + x // 6
    milo(c, x, y + 1, l=(-11, -20), r=(10, -20), eyes="happy")
    fill(c, x - 9, y + 1, 18, 2, RED)


def act_skating(c, F, t):
    fill(c, 0, 29, 128, 3, (170, 220, 245))
    x = 64 + round(44 * math.sin(t * 0.8))
    milo(c, x, 28, l=(-14, -14), r=(13, -14), kick=1 + int(t * 1.5) % 2)
    for k in range(5):
        c.SetPixel(x - 10 - k * 4, 29 + k % 2, 255, 255, 255)


def act_trampoline(c, F, t):
    h = abs(math.sin(t * 2.2))
    fill(c, 34, 28, 40, 1, (40, 40, 50)); fill(c, 36, 29, 1, 3, METAL); fill(c, 70, 29, 1, 3, METAL)
    flip = (int(t * 2.2 / math.pi) % 3 == 2) and h > 0.7
    milo(c, 54, 28 - round(h * 4), l=(-12, -22) if h > 0.5 else (-11, -10),
          r=(11, -22) if h > 0.5 else (10, -10), eyes="happy" if flip else "open", kick=1 if flip else 0)
    say(c, F, "small", 88, 16, YELLOW, "WHEE" if h > 0.6 else "")


def act_hulahoop(c, F, t):
    milo(c, 54, 31, l=(-13, -20), r=(12, -20), eyes="happy")
    a = t * 9
    for i in range(30):
        u = i / 30 * 2 * math.pi
        x = 54 + round(12 * math.cos(u)); y = 22 + round(2 * math.sin(u) + 2 * math.sin(a) * math.cos(u))
        if math.sin(u) > -0.2 or i % 2:
            c.SetPixel(x, y, *PINK)


def act_juggle(c, F, t):
    milo(c, 50, 31, l=(-10, -12 + round(2 * swing(t, 9))), r=(9, -12 - round(2 * swing(t, 9))))
    for k, col in enumerate((RED, YELLOW, BLUE)):
        p = (t * 1.3 + k / 3) % 1
        x = 40 + round(20 * p); y = 18 - round(16 * math.sin(p * math.pi))
        disc(c, x, y, 1, col)


def act_magic(c, F, t):
    fill(c, 64, 18, 14, 2, (30, 30, 35)); fill(c, 66, 20, 10, 9, (30, 30, 35)); fill(c, 66, 20, 10, 2, RED)
    milo(c, 40, 31, l=(-10, -9), r=(16, -16))
    pline(c, 55, 15, 62, 10, (30, 30, 35)); c.SetPixel(62, 10, 255, 255, 255)
    if t > 4:
        k = min(1, (t - 4) / 1.5)
        y = 18 - round(10 * k)
        oval(c, 71, y, 4, 2, (255, 150, 60)); c.SetPixel(66, y, 255, 150, 60)
        for j in range(6):
            a = t * 3 + j
            c.SetPixel(71 + round(12 * math.cos(a)), y - 2 + round(6 * math.sin(a)), 255, 240, 150)
        if t > 6:
            say(c, F, "small", 86, 12, YELLOW, "TA-DA")


def act_piano(c, F, t):
    fill(c, 54, 20, 60, 10, (25, 25, 30))
    for k in range(12):
        lit = (int(t * 6) + k * 5) % 12 == 0
        fill(c, 56 + k * 5, 22, 4, 7, YELLOW if lit else WHITE_)
        if k % 7 not in (2, 6):
            fill(c, 59 + k * 5, 22, 2, 4, (20, 20, 20))
    milo(c, 34, 31, l=(16, -8 + beat(t, 200)), r=(26, -8 - beat(t, 170)))
    for k in range(2):
        draw_note(c, 70 + k * 30, 14 - (int(t * 8) + k * 5) % 12, PINK)


def act_trumpet(c, F, t):
    milo(c, 30, 31, l=(4, -16), r=(10, -15), eyes="closed")
    fill(c, 33, 15, 16, 2, YELLOW)
    for k in range(5):
        fill(c, 49 + k, 15 - k // 2, 1, 2 + k, YELLOW)
    for k in range(3):
        x = 58 + k * 14 + int(t * 10) % 14
        draw_note(c, x, 10 - k * 2 + round(2 * math.sin(t * 4 + k)), [YELLOW, PINK, BLUE][k])


def act_selfie(c, F, t):
    milo(c, 40, 31, l=(-10, -8), r=(14, -22), eyes="happy" if (t % 3) > 2 else "open")
    fill(c, 54, 5, 6, 10, (40, 40, 45)); fill(c, 55, 6, 4, 8, (90, 140, 220))
    if (t % 3) > 2.6:
        fill(c, 0, 0, 128, 32, (255, 255, 255))
    if (t % 3) > 2:
        say(c, F, "small", 70, 18, PINK, "#milo")


def act_treadmill(c, F, t):
    fill(c, 28, 28, 48, 3, (60, 60, 70))
    for x in range(28, 76, 4):
        c.SetPixel(28 + (x - 28 + int(t * 40)) % 48, 28, 120, 120, 130)
    fill(c, 70, 10, 2, 18, METAL); fill(c, 66, 9, 10, 3, (60, 60, 70))
    milo(c, 50, 28, l=(-10, -10 + 2 * beat(t, 200)), r=(9, -10 - 2 * beat(t, 200)), kick=1 + beat(t, 200))
    say(c, F, "small", 84, 14, GREEN, f"{1 + t * 0.02:.2f}")
    say(c, F, "tiny", 84, 22, (150, 160, 175), "MILES")


def act_shopping(c, F, t):
    ground(c)
    x = int(t * 12) % 160 - 20
    milo(c, x, 31, l=(10, -12), r=(14, -12))
    fill(c, x + 16, 16, 18, 10, METAL); fill(c, x + 17, 17, 16, 8, (30, 30, 35))
    for k, col in enumerate((RED, GREEN, YELLOW, ORANGE)):
        fill(c, x + 18 + k * 4, 13 + k % 2, 3, 5, col)
    disc(c, x + 19, 29, 1, METAL); disc(c, x + 31, 29, 1, METAL)


def act_delivery(c, F, t):
    ground(c)
    x = min(54, int(t * 12) - 10)
    milo(c, x, 31, l=(-4, -20), r=(4, -20))
    fill(c, x - 7, 0, 14, 10, (190, 140, 80)); fill(c, x - 1, 0, 2, 10, (230, 210, 170))
    fill(c, 92, 6, 26, 25, (130, 80, 50)); disc(c, 113, 19, 1, YELLOW)
    if t > 6:
        say(c, F, "small", 66, 30, GREEN, "DELIVERED")


def act_platform(c, F, t):
    fill(c, 0, 29, 128, 3, (120, 120, 130)); fill(c, 0, 29, 128, 1, YELLOW)
    fill(c, 70, 2, 54, 13, (20, 20, 25))
    disc(c, 77, 8, 5, (0, 57, 166)); say(c, F, "small", 75, 11, WHITE_, "A")
    mins = max(0, 3 - int(t / 2.5))
    say(c, F, "small", 86, 11, (255, 170, 0), "Now" if mins == 0 else f"{mins} min")
    milo(c, 34, 29, l=(-10, -6), r=(9, -6) if mins else (12, -22), eyes="happy" if mins == 0 else "open")


def act_umbrella(c, F, t):
    for k in range(30):
        x = (k * 43) % 128; y = (k * 7 + int(t * 30)) % 32
        if not (24 < x < 58 and y < 12):
            c.SetPixel(x, y, 100, 150, 255)
    for k in range(-14, 15):
        h = round(5 * math.sqrt(max(0, 1 - (k / 15) ** 2)))
        fill(c, 41 + k, 4 - h + 4, 1, h + 1, (230, 60, 160) if (k // 5) % 2 else (250, 210, 40))
    fill(c, 41, 8, 1, 12, (60, 60, 60))
    milo(c, 40, 31, l=(-10, -8), r=(1, -12), eyes="happy")


def act_stretch(c, F, t):
    ground(c, (90, 70, 60))
    p = (t % 5) / 5
    up = p < 0.6
    luna(c, 60, 31, l=(-3, -27) if up else (-10, -6), r=(2, -27) if up else (9, -6),
         eyes="closed" if up else "happy", kick=1 if 0.3 < p < 0.6 else 0)
    if up:
        say(c, F, "big", 76, 14, (180, 200, 255), "yaawn")


# --- Luna on her own ---
def act_knock(c, F, t):
    fill(c, 30, 20, 60, 3, WOOD); fill(c, 34, 23, 2, 9, WOOD); fill(c, 84, 23, 2, 9, WOOD)
    pushed = t > 4
    if not pushed:
        fill(c, 70, 13, 6, 7, (80, 160, 220))
    else:
        k = min(1, (t - 4) / 0.8)
        fill(c, 76 + round(10 * k), 13 + round(16 * k), 6, 4 if k >= 1 else 7, (80, 160, 220))
        if k >= 1:
            say(c, F, "small", 96, 26, RED, "CRASH")
    luna(c, 56, 20, l=(-8, -6), r=(14 if t > 3 else 8, -10), eyes="grumpy" if pushed else "open")


def act_mouse_toy(c, F, t):
    ground(c)
    mx = 64 + round(50 * math.sin(t * 1.4))
    oval(c, mx, 28, 3, 2, (150, 150, 160)); c.SetPixel(mx + (3 if math.cos(t * 1.4) > 0 else -3), 27, 255, 150, 170)
    cx = 64 + round(50 * math.sin((t - 0.5) * 1.4))
    luna(c, cx, 31, l=(-10, -6), r=(9, -6), kick=1 + int(t * 6) % 2)


def act_yarn(c, F, t):
    ground(c)
    bx = 64 + round(30 * math.sin(t * 1.1))
    disc(c, bx, 27, 3, (230, 80, 120))
    pline(c, bx, 27, 110, 30, (230, 80, 120))
    luna(c, bx - 14, 31 - (3 if int(t * 2) % 3 == 0 else 0), l=(-10, -12), r=(10, -4), eyes="happy")


def act_box(c, F, t):
    fill(c, 50, 20, 30, 12, (190, 140, 80))
    fill(c, 46, 18, 8, 3, (210, 160, 100)); fill(c, 76, 18, 8, 3, (210, 160, 100))
    peek = (t % 3) / 3
    up = round(10 * math.sin(peek * math.pi)) if peek < 0.7 else 0
    luna(c, 65, 32 + 12 - up, l=(-8, -24), r=(7, -24))
    fill(c, 50, 20, 30, 12, (190, 140, 80)); fill(c, 50, 20, 30, 1, (150, 100, 55))
    if up > 6:
        say(c, F, "small", 90, 12, YELLOW, "boo")


# --- Milo & Luna together ---
def act_tennis(c, F, t):
    fill(c, 63, 18, 2, 14, WHITE_); fill(c, 0, 31, 128, 1, GREEN)
    p = (t * 0.7) % 2
    x = 22 + round(84 * (p if p < 1 else 2 - p)); y = 14 - round(10 * math.sin((p % 1) * math.pi))
    milo(c, 18, 31, l=(-10, -8), r=(10, -16 if p > 1.8 or p < 0.2 else -8))
    luna(c, 110, 31, l=(-10, -16 if 0.8 < p < 1.2 else -8), r=(9, -8))
    disc(c, x, y, 1, (200, 240, 60))


def act_pingpong(c, F, t):
    fill(c, 30, 22, 68, 2, (40, 120, 70)); fill(c, 63, 18, 1, 4, WHITE_)
    fill(c, 34, 24, 1, 8, METAL); fill(c, 93, 24, 1, 8, METAL)
    p = (t * 1.5) % 2
    x = 30 + round(68 * (p if p < 1 else 2 - p)); y = 20 - round(6 * abs(math.sin(p * math.pi * 2)))
    milo(c, 18, 31, l=(-10, -8), r=(10, -12))
    luna(c, 110, 31, l=(-10, -12), r=(9, -8))
    c.SetPixel(x, y, 255, 255, 255)


def act_meditate(c, F, t):
    for cx, fn in ((40, milo), (88, luna)):
        fill(c, cx - 12, 31, 24, 1, (150, 90, 200))
        fn(c, cx, 31 - round(math.sin(t * 1.2)), l=(-12, -10), r=(11, -10), eyes="closed")
    say(c, F, "small", 52, 8 - int(t * 2) % 4, (170, 200, 255), "ommm")


def act_dance(c, F, t):
    b = beat(t, 128)
    for k in range(6):
        c.SetPixel((k * 23 + int(t * 9)) % 128, (k * 7) % 12, *(PINK, BLUE, YELLOW)[k % 3])
    milo(c, 40, 31 - b, l=(-12, -22 if b else -8), r=(11, -8 if b else -22), kick=1 + b, eyes="happy")
    luna(c, 88, 31 - (1 - b), l=(-12, -8 if b else -22), r=(11, -22 if b else -8), kick=2 - b, eyes="happy")


def act_highfive(c, F, t):
    p = min(1, t / 3)
    mx, bx = 18 + round(28 * p), 110 - round(28 * p)
    milo(c, mx, 31, l=(-10, -6), r=(10, -22) if p > 0.7 else (9, -6))
    luna(c, bx, 31, l=(-10, -22) if p > 0.7 else (-10, -6), r=(9, -6))
    if p >= 1:
        for a in range(0, 360, 45):
            c.SetPixel(64 + round(7 * math.cos(math.radians(a))), 8 + round(5 * math.sin(math.radians(a))), *YELLOW)


def act_nap(c, F, t):
    draw_luna(c, 70, 30, False, breath=int(t / 1.2) % 2)
    milo(c, 30, 31, l=(-10, -6), r=(9, -6), eyes="closed")
    for i, ch in enumerate("zZz"):
        if t > 1 + i:
            say(c, F, "small", 40 + i * 8, 12 - i * 3 + round(math.sin(t * 2 + i)), (150, 190, 255), ch)


def act_picnic(c, F, t):
    fill(c, 0, 30, 128, 2, GRASS)
    for k in range(12):
        fill(c, 36 + k * 5, 28, 5, 2, RED if k % 2 else WHITE_)
    fill(c, 58, 21, 12, 7, WOOD); pline(c, 58, 21, 64, 16, WOOD); pline(c, 70, 21, 64, 16, WOOD)
    disc(c, 108, 6, 4, YELLOW)
    milo(c, 30, 31, l=(-10, -8), r=(10, -15 if int(t) % 3 == 0 else -8), eyes="happy")
    luna(c, 96, 31, l=(-10, -15 if int(t) % 3 == 1 else -8), r=(9, -8), eyes="happy")


def act_chess(c, F, t):
    for i in range(6):
        for j in range(2):
            fill(c, 46 + i * 6, 22 + j * 3, 6, 3, WHITE_ if (i + j) % 2 else (40, 40, 40))
    fill(c, 50, 17, 2, 5, WHITE_); fill(c, 74, 17, 2, 5, (60, 60, 60))
    milo(c, 26, 31, l=(-10, -8), r=(20 if int(t) % 4 == 1 else 10, -10))
    winner = t > 8
    luna(c, 102, 31, l=(-20 if int(t) % 4 == 3 else -10, -10), r=(9, -8), eyes="grumpy" if winner else "open")
    if winner:
        say(c, F, "small", 44, 12, YELLOW, "CHECKMATE")


def act_tug(c, F, t):
    ground(c)
    shift = round(6 * math.sin(t * 1.3))
    milo(c, 26 + shift, 31, l=(10, -12), r=(14, -12), eyes="grumpy")
    luna(c, 102 + shift, 31, l=(-14, -12), r=(-10, -12), eyes="grumpy")
    pline(c, 38 + shift, 19, 90 + shift, 19, (200, 170, 120))
    fill(c, 63 + shift, 17, 2, 5, RED); fill(c, 64, 28, 1, 3, WHITE_)


def act_hide(c, F, t):
    fill(c, 80, 6, 30, 26, (40, 110, 60)); disc(c, 95, 8, 10, (40, 110, 60))
    peek = (t % 4) > 2.5
    if peek:
        luna(c, 112, 31, l=(-10, -6), r=(9, -6), eyes="happy")
        fill(c, 80, 6, 26, 26, (40, 110, 60))
    milo(c, 30, 31, l=(-6, -18), r=(5, -18), eyes="closed" if t < 6 else "open")
    say(c, F, "small", 44, 10, YELLOW, f"{min(10, int(t) + 1)}..." if t < 6 else "FOUND U!")


def act_birthday(c, F, t):
    fill(c, 50, 22, 28, 9, (240, 180, 210)); fill(c, 50, 22, 28, 2, WHITE_)
    for k in range(4):
        fill(c, 53 + k * 7, 17, 1, 5, (150, 200, 255))
        if t < 7:
            c.SetPixel(53 + k * 7, 15 + int(t * 8 + k) % 2, 255, 200, 40)
    milo(c, 26, 31, l=(-12, -20), r=(11, -20), hat="party", eyes="happy")
    luna(c, 102, 31, l=(-12, -20), r=(11, -20), hat="party", eyes="happy")
    for k in range(10):
        c.SetPixel((k * 29 + int(t * 20)) % 128, (k * 13 + int(t * 15)) % 14, *(RED, GREEN, YELLOW, PINK, BLUE)[k % 5])


def act_snowball(c, F, t):
    for k in range(12):
        c.SetPixel((k * 37 + int(t * 5)) % 128, (k * 11 + int(t * 9)) % 32, 230, 230, 255)
    fill(c, 0, 30, 128, 2, (220, 230, 245))
    p = (t * 0.8) % 2
    milo(c, 18, 30, l=(-10, -8), r=(10, -20 if p < 0.2 else -8))
    luna(c, 110, 30, l=(-10, -20 if 1 < p < 1.2 else -8), r=(9, -8), eyes="grumpy" if 0.9 < p < 1.3 else "open")
    q = p % 1
    x = 30 + round(68 * q) if p < 1 else 98 - round(68 * q)
    disc(c, x, 14 - round(8 * math.sin(q * math.pi)), 1, WHITE_)


def act_karaoke(c, F, t):
    b = beat(t, 100)
    fill(c, 34, 1, 60, 8, (30, 30, 60))
    lyric = ["munch munch", "time to eat", "meow meow"][int(t / 3) % 3]
    say(c, F, "tiny", 64 - len(lyric) * 2, 7, YELLOW, lyric)
    milo(c, 26, 31 - b, l=(-10, -10), r=(8, -15), eyes="happy")
    luna(c, 102, 31 - (1 - b), l=(-9, -15), r=(10, -10), eyes="happy")
    disc(c, 34, 15 - b, 1, METAL); disc(c, 93, 16 - (1 - b), 1, METAL)


def act_movie(c, F, t):
    fill(c, 20, 1, 88, 15, (40, 40, 50)); fill(c, 22, 3, 84, 11, (20, 40, 80))
    x = 24 + int(t * 8) % 80
    disc(c, x, 8, 2, YELLOW)
    fill(c, 58, 24, 10, 7, RED); fill(c, 59, 24, 2, 7, WHITE_); fill(c, 63, 24, 2, 7, WHITE_)
    for k in range(4):
        disc(c, 59 + k * 3, 23, 1, (255, 240, 200))
    milo(c, 38, 34, l=(16 if int(t) % 3 == 0 else -9, -12), r=(9, -8))
    luna(c, 88, 34, l=(-9, -8), r=(-16 if int(t) % 3 == 1 else 9, -12))


def act_camping(c, F, t):
    for k in range(8):
        c.SetPixel((k * 31) % 128, (k * 5) % 10, 180, 180, 200)
    for j in range(14):
        fill(c, 98 - j, 17 + j, 2 * j + 1, 1, (60, 120, 70))
    fill(c, 97, 22, 3, 9, (20, 50, 30))
    for k in range(6):
        c.SetPixel(62 + k % 3, 26 - k - int(t * 10 + k) % 3, *(YELLOW, ORANGE, RED)[k % 3])
    fill(c, 58, 29, 10, 2, WOOD)
    milo(c, 30, 31, l=(-10, -8), r=(14, -14), eyes="happy")
    pline(c, 44, 17, 56, 20, WOOD); disc(c, 57, 20, 1, WHITE_)
    luna(c, 82, 31, l=(-10, -8), r=(9, -8), eyes="happy")


def act_stargaze(c, F, t):
    for k in range(18):
        v = 120 + 100 * (int(t * 2 + k) % 2)
        c.SetPixel((k * 41) % 128, (k * 7) % 14, v, v, v)
    if t > 5:
        x = 120 - int((t - 5) * 30)
        pline(c, x, 2 + (120 - x) // 6, x + 6, 1 + (120 - x) // 6, (255, 255, 200))
    pline(c, 48, 22, 64, 10, METAL); fill(c, 52, 22, 1, 10, METAL); fill(c, 46, 31, 13, 1, METAL)
    milo(c, 34, 31, l=(10, -14), r=(14, -16))
    luna(c, 90, 31, l=(-10, -20 if t > 5 else -8), r=(9, -8), eyes="happy" if t > 5 else "open")


def act_bother(c, F, t):
    draw_luna(c, 70, 30, int(t * 2) % 4 == 3, breath=0)
    poke = int(t * 2) % 4 == 2
    milo(c, 34, 31, l=(-10, -6), r=(20 if poke else 9, -8 if poke else -6), eyes="happy")
    if int(t * 2) % 4 == 3:
        say(c, F, "small", 92, 12, (255, 120, 80), "MOWWW")


def act_cookies(c, F, t):
    fill(c, 44, 26, 40, 2, METAL)
    n = min(6, int(t / 1.2) + 1)
    for k in range(n):
        disc(c, 48 + k * 6, 23, 2, (200, 140, 70)); c.SetPixel(48 + k * 6, 23, 70, 40, 20)
    milo(c, 24, 31, l=(-10, -8), r=(18, -10), hat="chef", eyes="happy")
    luna(c, 104, 31, l=(-18, -10 if int(t * 2) % 3 else -16), r=(9, -8), hat="chef",
         eyes="happy" if n == 6 else "open")


MILO_ACTS_MORE = [
    ("MILO IS", "BOXING", act_boxing), ("MILO IS", "BOWLING", act_bowling), ("MILO IS", "GOLFING", act_golf),
    ("MILO IS", "BAKING A CAKE", act_baking), ("MILO IS", "SIPPING COFFEE", act_coffee),
    ("MILO IS", "IN THE BATH", act_bath), ("MILO IS", "BLOWING BUBBLES", act_bubbles),
    ("MILO IS", "BIKING", act_bike), ("MILO IS", "DRIVING", act_car), ("MILO IS", "FLYING A PLANE", act_plane),
    ("MILO IS", "BALLOONING", act_balloon), ("MILO IS", "BLASTING OFF", act_rocket),
    ("MILO IS", "ROWING", act_rowing), ("MILO IS", "SLEDDING", act_sled), ("MILO IS", "ICE SKATING", act_skating),
    ("MILO IS", "ON A TRAMPOLINE", act_trampoline), ("MILO IS", "HULA HOOPING", act_hulahoop),
    ("MILO IS", "JUGGLING BALLS", act_juggle), ("MILO IS", "DOING MAGIC", act_magic), ("MILO IS", "ON PIANO", act_piano),
    ("MILO IS", "ON TRUMPET", act_trumpet), ("MILO IS", "TAKING A SELFIE", act_selfie),
    ("MILO IS", "RUNNING", act_treadmill), ("MILO IS", "SHOPPING", act_shopping),
    ("MILO IS", "DELIVERING", act_delivery), ("MILO IS", "WAITING FOR THE A", act_platform),
    ("MILO IS", "IN THE RAIN", act_umbrella),
    ("LUNA IS", "STRETCHING", act_stretch), ("LUNA IS", "KNOCKING STUFF OVER", act_knock),
    ("LUNA IS", "CHASING A MOUSE", act_mouse_toy), ("LUNA IS", "PLAYING WITH YARN", act_yarn),
    ("LUNA IS", "IN A BOX", act_box),
    ("MILO & LUNA ARE", "PLAYING TENNIS", act_tennis), ("MILO & LUNA ARE", "PLAYING PING PONG", act_pingpong),
    ("MILO & LUNA ARE", "MEDITATING", act_meditate), ("MILO & LUNA ARE", "DANCING", act_dance),
    ("MILO & LUNA ARE", "HIGH-FIVING", act_highfive), ("MILO & LUNA ARE", "NAPPING", act_nap),
    ("MILO & LUNA ARE", "PICNICKING", act_picnic), ("MILO & LUNA ARE", "PLAYING CHESS", act_chess),
    ("MILO & LUNA ARE", "IN A TUG OF WAR", act_tug), ("MILO & LUNA ARE", "PLAYING HIDE & SEEK", act_hide),
    ("MILO & LUNA ARE", "AT A BIRTHDAY PARTY", act_birthday), ("MILO & LUNA ARE", "IN A SNOWBALL FIGHT", act_snowball),
    ("MILO & LUNA ARE", "DOING KARAOKE", act_karaoke), ("MILO & LUNA ARE", "WATCHING A MOVIE", act_movie),
    ("MILO & LUNA ARE", "CAMPING", act_camping), ("MILO & LUNA ARE", "STARGAZING", act_stargaze),
    ("MILO IS", "BOTHERING LUNA", act_bother), ("MILO & LUNA ARE", "BAKING COOKIES", act_cookies),
]
MILO_ACTS = MILO_ACTS + MILO_ACTS_MORE


def milo_act_for(start_ts):
    """Which activity plays at a given start time: a fresh random order each day, no repeats that day."""
    local = datetime.fromtimestamp(start_ts, NY)
    order = list(range(len(MILO_ACTS)))
    random.Random(local.toordinal()).shuffle(order)
    slot = (local.hour * 60 + local.minute) // 30
    return order[slot % len(order)]


MILO_TITLE, MILO_SCENE = 2.5, 10.0           # seconds: title card, then the cartoon
MILO_SECONDS = MILO_TITLE + MILO_SCENE


def draw_paw(canvas, x, y, rgb):
    oval(canvas, x + 3, y + 5, 2, 1, rgb)
    for dx, dy in ((0, 2), (2, 0), (4, 0), (6, 2)):
        canvas.SetPixel(x + dx, y + dy, *rgb)


def draw_milo_act(canvas, fonts, index, into):
    with lock:
        state["showing"] = None
    top, name, fn = MILO_ACTS[index % len(MILO_ACTS)]
    if into < MILO_TITLE:                        # title card
        graphics.DrawText(canvas, fonts["small"], 64 - text_width(fonts["small"], top) // 2, 10,
                          graphics.Color(255, 190, 60), top)
        w = text_width(fonts["big"], name)
        graphics.DrawText(canvas, fonts["big"], 64 - w // 2, 25, graphics.Color(240, 240, 240), name)
        step = int(into * 4) if w <= 88 else 0      # paw prints only when the name leaves room
        for k in range(min(step, 4)):
            draw_paw(canvas, 2 + k * 2, 25 - k * 6, (120, 125, 140))
            draw_paw(canvas, 118 - k * 2, 25 - k * 6, (120, 125, 140))
        return
    try:
        fn(canvas, fonts, into - MILO_TITLE)
    except Exception as ex:                       # never let one cartoon crash the sign
        print("milo act failed:", name, ex, flush=True)


# ---------------- Beach 67 surf report ----------------
RATING_NAMES = ["FLAT", "POOR", "POOR-FAIR", "FAIR", "GOOD", "EPIC"]
REPORT_PARTS = [("title", 3.0), ("today", 8.0), ("week", 8.0)]


def compass(deg):
    if deg is None:
        return ""
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][round(deg / 45) % 8]


def fetch_report():
    days = fetch_spot(SURF_REPORT)
    water = None
    try:
        resp = requests.get(MARINE_URL, timeout=15, params={
            "latitude": SURF_REPORT["lat"], "longitude": SURF_REPORT["lon"], "timezone": SURF_REPORT["tz"],
            "hourly": "sea_surface_temperature", "forecast_days": 1, "cell_selection": "sea"})
        resp.raise_for_status()
        h = resp.json()["hourly"]
        hour = datetime.now(NY).strftime("%Y-%m-%dT%H:00")
        i = h["time"].index(hour) if hour in h["time"] else 0
        c = h["sea_surface_temperature"][i]
        water = None if c is None else round(c * 9 / 5 + 32)
    except Exception as ex:
        print("water temp fetch failed:", ex, flush=True)
    return {"days": days, "water": water}


def poll_report():
    while True:
        try:
            data = fetch_report()
            with lock:
                state["report"] = data
        except Exception as ex:
            print("surf report fetch failed:", ex, flush=True)
        time.sleep(3 * 3600)


def report_length():
    with lock:
        ok = bool(state["report"].get("days"))
    return sum(sec for _, sec in REPORT_PARTS) if ok else 0


def draw_wave_strip(canvas, t, y0=24):
    for x in range(128):
        y = y0 + round(3 * math.sin((x + t * 30) / 9))
        for yy in range(y, 32):
            canvas.SetPixel(x, yy, 15, 60 + (yy - y) * 6, 150)
        canvas.SetPixel(x, y, 190, 230, 255)


def draw_report(canvas, fonts, into):
    with lock:
        state["showing"] = None
        rep = dict(state["report"])
    days = rep.get("days") or []
    if not days:
        return
    t = into
    for part, sec in REPORT_PARTS:
        if t < sec:
            break
        t -= sec
    white, grey, amber = graphics.Color(240, 240, 240), graphics.Color(150, 160, 175), graphics.Color(255, 190, 60)
    if part == "title":
        draw_wave_strip(canvas, t)
        name = SURF_REPORT["name"]
        graphics.DrawText(canvas, fonts["huge"], 64 - text_width(fonts["huge"], name) // 2, 15, white, name)
        sub = "SURF REPORT"
        graphics.DrawText(canvas, fonts["tiny"], 64 - text_width(fonts["tiny"], sub) // 2, 22, amber, sub)
        return
    if part == "today":
        _, periods = days[0]
        hour = datetime.now(NY).hour
        now_i = 0 if hour < 10 else 1 if hour < 15 else 2
        p = periods[now_i]
        rgb = RATING_COLORS[p["rating"]]
        graphics.DrawText(canvas, fonts["tiny"], 2, 6, amber, "TODAY")
        rng = surf_range(p["ft"]) if p["ft"] >= 1 else "0-1"
        graphics.DrawText(canvas, fonts["huge"], 2, 22, graphics.Color(*rgb), rng)
        graphics.DrawText(canvas, fonts["small"], 4 + text_width(fonts["huge"], rng), 21, grey, "ft")
        graphics.DrawText(canvas, fonts["tiny"], 2, 30, graphics.Color(*rgb), RATING_NAMES[p["rating"]])
        for i, (label, q) in enumerate(zip(("AM", "MID", "PM"), periods)):    # the day in three chips
            x = 62 + i * 22
            fill(canvas, x, 1, 20, 7, RATING_COLORS[q["rating"]] if i >= now_i else (55, 58, 66))
            graphics.DrawText(canvas, fonts["tiny"], x + 10 - text_width(fonts["tiny"], label) // 2, 7,
                              graphics.Color(15, 15, 15), label)
        swell = f"{round(p.get('period') or 0)}s {compass(p.get('dir'))} swell"
        graphics.DrawText(canvas, fonts["small"], 62, 18, white, swell)
        wind = {"off": "offshore", "on": "onshore", "cross": "cross wind", "light": "light wind"}.get(p["wind"], "")
        graphics.DrawText(canvas, fonts["small"], 62, 28, graphics.Color(*WIND_COLORS.get(p["wind"], (200, 200, 200))), wind)
        if rep.get("water"):
            wt = f"{rep['water']}°"
            graphics.DrawText(canvas, fonts["small"], 127 - text_width(fonts["small"], wt), 28,
                              graphics.Color(110, 180, 255), wt)
        return
    # next five days
    ahead = days[1:6]
    n = max(1, len(ahead))
    colw = 128 // n
    grow = min(1, t / 0.8)
    for i, (day, periods) in enumerate(ahead):
        best = max(periods, key=lambda q: q["ft"])
        mid = i * colw + colw // 2
        label = datetime.strptime(day, "%Y-%m-%d").strftime("%a").upper()
        graphics.DrawText(canvas, fonts["tiny"], mid - text_width(fonts["tiny"], label) // 2, 6, grey, label)
        rng = surf_range(best["ft"]) if best["ft"] >= 1 else "0-1"
        graphics.DrawText(canvas, fonts["small"], mid - text_width(fonts["small"], rng) // 2, 15, white, rng)
        h = max(1, round(min(best["ft"], 6) / 6 * 12 * grow))
        fill(canvas, mid - 8, 31 - h, 16, h, RATING_COLORS[best["rating"]])


# ---------------- holidays ----------------
FIXED_DAYS = {   # (month, day): (name, icon)
    (1, 1): ("New Year's Day", "fireworks"), (2, 2): ("Groundhog Day", "groundhog"),
    (2, 9): ("National Pizza Day", "pizza"), (2, 14): ("Valentine's Day", "heart"),
    (2, 29): ("Leap Day", "party"), (3, 8): ("Women's Day", "flower"), (3, 14): ("Pi Day", "pi"),
    (3, 17): ("St. Patrick's Day", "shamrock"), (3, 20): ("First Day of Spring", "flower"),
    (4, 1): ("April Fools' Day", "party"), (4, 22): ("Earth Day", "earth"), (5, 4): ("Star Wars Day", "stars"),
    (5, 5): ("Cinco de Mayo", "party"), (6, 14): ("Flag Day", "flag"), (6, 19): ("Juneteenth", "star"),
    (6, 21): ("First Day of Summer", "sun"), (7, 4): ("Independence Day", "fireworks"),
    (8, 8): ("International Cat Day", "cat"), (8, 26): ("National Dog Day", "heart"),
    (9, 11): ("Patriot Day", "flag"), (9, 19): ("Talk Like a Pirate Day", "party"),
    (9, 22): ("First Day of Fall", "leaf"), (9, 29): ("National Coffee Day", "party"),
    (10, 29): ("National Cat Day", "cat"), (10, 31): ("Halloween", "pumpkin"),
    (11, 11): ("Veterans Day", "flag"), (11, 13): ("World Kindness Day", "heart"),
    (12, 21): ("First Day of Winter", "snow"), (12, 24): ("Christmas Eve", "tree"),
    (12, 25): ("Christmas", "tree"), (12, 26): ("Kwanzaa Begins", "candles"), (12, 31): ("New Year's Eve", "fireworks"),
}
NTH_DAYS = [   # (month, weekday 0=Mon, nth or -1 for last, name, icon)
    (1, 0, 3, "Martin Luther King Jr. Day", "dove"), (2, 0, 3, "Presidents' Day", "flag"),
    (3, 6, 2, "Clocks Spring Forward", "clock"), (5, 6, 2, "Mother's Day", "flower"),
    (5, 0, -1, "Memorial Day", "flag"), (6, 6, 3, "Father's Day", "heart"), (9, 0, 1, "Labor Day", "flag"),
    (10, 0, 2, "Indigenous Peoples' Day", "leaf"), (11, 6, 1, "Clocks Fall Back", "clock"),
    (11, 3, 4, "Thanksgiving", "turkey"),
]
DATED_DAYS = {   # holidays that follow other calendars, looked up ahead of time
    "2026-02-17": ("Lunar New Year", "lantern"), "2027-02-06": ("Lunar New Year", "lantern"),
    "2028-01-26": ("Lunar New Year", "lantern"), "2029-02-13": ("Lunar New Year", "lantern"),
    "2026-04-02": ("Passover", "candles"), "2027-04-22": ("Passover", "candles"),
    "2028-04-11": ("Passover", "candles"), "2029-03-31": ("Passover", "candles"),
    "2026-09-12": ("Rosh Hashanah", "stars"), "2027-10-02": ("Rosh Hashanah", "stars"),
    "2028-09-21": ("Rosh Hashanah", "stars"), "2029-09-10": ("Rosh Hashanah", "stars"),
    "2026-09-21": ("Yom Kippur", "candles"), "2027-10-11": ("Yom Kippur", "candles"),
    "2028-09-30": ("Yom Kippur", "candles"), "2029-09-19": ("Yom Kippur", "candles"),
    "2026-11-08": ("Diwali", "diya"), "2027-10-29": ("Diwali", "diya"),
    "2028-10-17": ("Diwali", "diya"), "2029-11-05": ("Diwali", "diya"),
    "2026-12-05": ("Hanukkah", "menorah"), "2027-12-25": ("Hanukkah", "menorah"),
    "2028-12-13": ("Hanukkah", "menorah"), "2029-12-02": ("Hanukkah", "menorah"),
}
HIJRI_DAYS = {   # (hijri month, day): (name, icon)
    (1, 1): ("Islamic New Year", "crescent"), (1, 10): ("Ashura", "crescent"),
    (3, 12): ("Mawlid an-Nabi", "crescent"), (7, 27): ("Isra and Mi'raj", "stars"),
    (8, 15): ("Mid-Sha'ban", "crescent"), (9, 1): ("Ramadan Begins", "lantern_gold"),
    (9, 27): ("Laylat al-Qadr", "stars"), (10, 1): ("Eid al-Fitr", "eid"),
    (10, 2): ("Eid al-Fitr Day 2", "eid"), (10, 3): ("Eid al-Fitr Day 3", "eid"),
    (12, 9): ("Day of Arafah", "crescent"), (12, 10): ("Eid al-Adha", "eid"),
    (12, 11): ("Eid al-Adha Day 2", "eid"), (12, 12): ("Eid al-Adha Day 3", "eid"),
}
GREETINGS = {"eid": "EID MUBARAK", "lantern_gold": "RAMADAN MUBARAK", "tree": "MERRY CHRISTMAS",
             "fireworks": "HAPPY", "pumpkin": "HAPPY", "turkey": "HAPPY"}


def nth_weekday(year, month, weekday, n):
    from calendar import monthrange
    days = [d for d in range(1, monthrange(year, month)[1] + 1)
            if datetime(year, month, d).weekday() == weekday]
    return days[n if n < 0 else n - 1]


def easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return month, day


def holidays_on(day):
    """Every holiday and fun day on a date, as (name, icon)."""
    found = []
    if (day.month, day.day) in FIXED_DAYS:
        found.append(FIXED_DAYS[(day.month, day.day)])
    for month, wd, n, name, icon in NTH_DAYS:
        if day.month == month and day.day == nth_weekday(day.year, month, wd, n):
            found.append((name, icon))
    if day.month == 11 and day.weekday() == 1 and 2 <= day.day <= 8:
        found.append(("Election Day", "flag"))
    if day.month == 11 and day.weekday() == 4 and day.day == nth_weekday(day.year, 11, 3, 4) + 1:
        found.append(("Black Friday", "party"))
    em, ed = easter(day.year)
    e = datetime(day.year, em, ed).date()
    if day == e:
        found.append(("Easter", "egg"))
    if day == e - timedelta(days=47):
        found.append(("Mardi Gras", "party"))
    if day.isoformat() in DATED_DAYS:
        found.append(DATED_DAYS[day.isoformat()])
    for mmdd, name, icon in MY_DAYS:
        if day.strftime("%m-%d") == mmdd:
            found.append((name, icon))
    with lock:
        d = dict(state["daily"])
    hij = d.get("hijri") if d.get("date") == day.isoformat() else None
    if hij:
        hm, hd = hij
        if (hm, hd) in HIJRI_DAYS:
            found.append(HIJRI_DAYS[(hm, hd)])
        elif hm == 9:
            found.append((f"Ramadan Day {hd}", "lantern_gold"))
    return found


def fetch_hijri(day):
    resp = requests.get(f"https://api.aladhan.com/v1/gToH/{day.strftime('%d-%m-%Y')}", timeout=15, headers=UA)
    resp.raise_for_status()
    h = resp.json()["data"]["hijri"]
    return int(h["month"]["number"]), int(h["day"])


def holiday_length(day):
    return HOLIDAY_SECONDS * len(holidays_on(day))


DEMO_HOLIDAYS = [("New Year's Day", "fireworks"), ("Eid al-Fitr", "eid"), ("Ramadan Day 12", "lantern_gold"),
                 ("Islamic New Year", "crescent"), ("Valentine's Day", "heart"), ("St. Patrick's Day", "shamrock"),
                 ("Halloween", "pumpkin"), ("Thanksgiving", "turkey"), ("Christmas", "tree"),
                 ("Lunar New Year", "lantern"), ("Independence Day", "flag"), ("Easter", "egg"),
                 ("Hanukkah", "menorah"), ("Diwali", "diya"), ("Pi Day", "pi"), ("Groundhog Day", "groundhog"),
                 ("Earth Day", "earth"), ("National Cat Day", "cat"), ("National Pizza Day", "pizza"),
                 ("Mother's Day", "flower"), ("First Day of Summer", "sun"), ("First Day of Fall", "leaf"),
                 ("First Day of Winter", "snow"), ("Clocks Fall Back", "clock"),
                 ("Martin Luther King Jr. Day", "dove"), ("Juneteenth", "star"), ("Laylat al-Qadr", "stars"),
                 ("Kwanzaa Begins", "candles"), ("April Fools' Day", "party")]


def draw_holiday_icon(c, icon, t):
    cx, cy = 15, 16
    if icon == "fireworks":
        for b, (bx, by, col) in enumerate(((10, 10, RED), (21, 14, BLUE), (13, 22, YELLOW))):
            r = round(((t * 1.2 + b * 0.4) % 1.2) * 8)
            for a in range(0, 360, 40):
                c.SetPixel(bx + round(r * math.cos(math.radians(a))), by + round(r * math.sin(math.radians(a))), *col)
    elif icon == "heart":
        big = int(t * 2) % 2
        art = [".###...###.", "#####.#####", "###########", "###########", ".#########.", "..#######..",
               "...#####...", "....###....", ".....#....."]
        s = 2 if big else 1
        for j, row in enumerate(art):
            for i, ch in enumerate(row):
                if ch == "#":
                    if s == 2 and j < 8:
                        fill(c, cx - 10 + i * 2, cy - 8 + j * 2, 2, 2, (230, 50, 80))
                    elif s == 1:
                        c.SetPixel(cx - 5 + i, cy - 4 + j, 230, 50, 80)
    elif icon == "shamrock":
        for dx, dy in ((-4, -3), (4, -3), (0, -8)):
            disc(c, cx + dx, cy + dy, 4, (40, 170, 70))
        thick_line(c, cx, cy, cx + 3, cy + 12, (40, 140, 60))
    elif icon == "pumpkin":
        oval(c, cx, cy + 3, 12, 9, (240, 120, 20)); fill(c, cx - 1, cy - 9, 3, 4, (60, 120, 40))
        glow = (255, 230, 60) if int(t * 5) % 3 else (255, 160, 40)
        for x in (cx - 5, cx + 3):
            for k in range(3):
                fill(c, x + (2 - k) // 2, cy - 1 + k, 1 + k, 1, glow)
        fill(c, cx - 5, cy + 6, 11, 2, glow); c.SetPixel(cx - 2, cy + 6, 240, 120, 20); c.SetPixel(cx + 2, cy + 7, 240, 120, 20)
    elif icon == "turkey":
        for k, col in enumerate((RED, ORANGE, YELLOW, (150, 90, 40))):
            disc(c, cx, cy + 2, 13 - k * 3, col)
        oval(c, cx, cy + 6, 6, 6, (130, 80, 40)); disc(c, cx, cy - 2, 3, (150, 95, 50))
        c.SetPixel(cx - 1, cy - 3, 0, 0, 0); fill(c, cx + 1, cy - 1, 2, 1, (255, 190, 40)); fill(c, cx, cy, 1, 3, RED)
    elif icon in ("tree",):
        for j in range(24):
            w = 1 + (j % 8) + j // 3
            fill(c, cx - w // 2, 4 + j, w, 1, (30, 130, 60))
        fill(c, cx - 1, 28, 3, 3, (110, 70, 30))
        for k in range(10):
            if (k + int(t * 3)) % 3:
                c.SetPixel(cx - 7 + (k * 5) % 14, 9 + k * 2, *(RED, YELLOW, BLUE, PINK)[k % 4])
        c.SetPixel(cx, 3, 255, 230, 60); c.SetPixel(cx - 1, 4, 255, 230, 60); c.SetPixel(cx + 1, 4, 255, 230, 60)
    elif icon in ("crescent", "eid"):
        disc(c, cx - 1, cy, 10, (250, 215, 110)); disc(c, cx + 4, cy - 3, 9, (0, 0, 0))
        for k, (sx, sy) in enumerate(((cx + 8, cy + 3), (cx + 3, cy + 10), (cx + 11, cy - 6))):
            if (int(t * 3) + k) % 2:
                for dx, dy in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
                    c.SetPixel(sx + dx, sy + dy, 255, 240, 170)
        if icon == "eid":
            for k in range(6):
                a = t * 2 + k
                c.SetPixel(cx + round(13 * math.cos(a)), cy + round(13 * math.sin(a)), *(PINK, YELLOW, GREEN)[k % 3])
    elif icon in ("lantern", "lantern_gold"):
        sway = round(2 * math.sin(t * 2))
        body = (220, 40, 40) if icon == "lantern" else (230, 170, 40)
        pline(c, cx, 0, cx + sway, 5, METAL)
        oval(c, cx + sway, cy + 1, 8, 10, body)
        fill(c, cx - 4 + sway, 5, 9, 2, (250, 210, 60)); fill(c, cx - 4 + sway, 26, 9, 2, (250, 210, 60))
        glow = (255, 240, 160) if int(t * 4) % 2 else (255, 210, 110)
        fill(c, cx - 2 + sway, cy - 3, 5, 8, glow)
    elif icon == "flag":
        for j in range(13):
            for i in range(26):
                y = 4 + j + round(math.sin((i + t * 10) / 4))
                c.SetPixel(2 + i, y, *((200, 40, 50) if j % 2 == 0 else (240, 240, 240)))
        for j in range(7):
            for i in range(11):
                y = 4 + j + round(math.sin((i + t * 10) / 4))
                c.SetPixel(2 + i, y, *((255, 255, 255) if (i + j) % 3 == 0 else (40, 60, 160)))
        fill(c, 1, 3, 1, 28, METAL)
    elif icon == "egg":
        oval(c, cx, cy + 2, 8, 11, (180, 220, 250))
        for y, col in ((cy - 4, PINK), (cy + 2, YELLOW), (cy + 8, (150, 100, 220))):
            for x in range(cx - 8, cx + 9):
                if ((x - cx) / 8.4) ** 2 + ((y - cy - 2) / 11.4) ** 2 <= 1:
                    c.SetPixel(x, y + (1 if (x + int(t * 4)) % 4 < 2 else 0), *col)
    elif icon in ("menorah", "candles"):
        n = 9 if icon == "menorah" else 7
        fill(c, 2, 26, 27, 2, (230, 180, 60)); fill(c, cx, 26, 1, 5, (230, 180, 60))
        for k in range(n):
            x = 3 + k * (24 // (n - 1))
            top = 14 if (icon == "menorah" and k == n // 2) else 17
            col = (240, 240, 240) if icon == "menorah" else (RED, (40, 40, 40), GREEN)[min(2, k * 3 // n)]
            fill(c, x, top, 2, 26 - top, col)
            c.SetPixel(x, top - 1 - int(t * 6 + k) % 2, 255, 200, 50); c.SetPixel(x + 1, top - 2, 255, 140, 30)
    elif icon == "diya":
        oval(c, cx, cy + 9, 11, 4, (200, 100, 40)); fill(c, cx - 11, cy + 6, 23, 2, (230, 150, 60))
        for k in range(6):
            w = 3 - k // 2
            fill(c, cx - w // 2 + round(math.sin(t * 8 + k) * 0.6), cy + 4 - k * 2, w, 2,
                 (255, 230 - k * 20, 80 - k * 10))
    elif icon == "pi":
        fill(c, 4, 8, 22, 3, (120, 200, 255)); fill(c, 9, 11, 3, 15, (120, 200, 255))
        fill(c, 19, 11, 3, 13, (120, 200, 255)); fill(c, 21, 23, 4, 3, (120, 200, 255))
    elif icon == "groundhog":
        oval(c, cx, 30, 14, 3, (110, 80, 50))
        up = round(6 * abs(math.sin(t)))
        oval(c, cx, 26 - up, 6, 7, (150, 105, 60)); c.SetPixel(cx - 2, 23 - up, 0, 0, 0)
        c.SetPixel(cx + 2, 23 - up, 0, 0, 0); fill(c, cx - 1, 25 - up, 2, 1, (60, 40, 30))
    elif icon == "earth":
        disc(c, cx, cy, 12, (40, 90, 200))
        for x0, y0, w, h in ((-6, -6, 7, 5), (2, 1, 8, 6), (-8, 3, 5, 6)):
            x = cx + ((x0 + int(t * 4)) + 12) % 24 - 12
            for yy in range(h):
                for xx in range(w):
                    if (x + xx - cx) ** 2 + (cy + y0 + yy - cy) ** 2 <= 140:
                        c.SetPixel(x + xx, cy + y0 + yy, 60, 170, 80)
    elif icon == "cat":
        milo(c, cx, 31, l=(-10, -18 + 4 * beat(t)), r=(9, -6), eyes="happy")
    elif icon == "pizza":
        for k in range(22):
            fill(c, 5 + k // 2, 5 + k, 21 - k, 1, (245, 190, 70))
        fill(c, 4, 4, 22, 2, (190, 120, 50))
        for x, y in ((10, 9), (17, 8), (13, 15)):
            disc(c, x, y, 1, (200, 50, 40))
    elif icon == "flower":
        for k in range(6):
            a = math.radians(k * 60 + t * 40)
            disc(c, cx + round(6 * math.cos(a)), cy - 2 + round(6 * math.sin(a)), 3, PINK)
        disc(c, cx, cy - 2, 3, YELLOW); fill(c, cx, cy + 6, 1, 10, GREEN)
    elif icon == "sun":
        disc(c, cx, cy, 6, (255, 200, 40))
        for k in range(8):
            a = math.radians(k * 45 + t * 30)
            pline(c, cx + round(8 * math.cos(a)), cy + round(8 * math.sin(a)),
                  cx + round(12 * math.cos(a)), cy + round(12 * math.sin(a)), (255, 170, 30))
    elif icon == "leaf":
        for k in range(3):
            x = 4 + k * 9; y = (int(t * 8) + k * 9) % 30
            oval(c, x, y, 3, 2, (ORANGE, RED, YELLOW)[k])
    elif icon == "snow":
        for a in range(0, 180, 45):
            r = math.radians(a + t * 20)
            pline(c, cx - round(11 * math.cos(r)), cy - round(11 * math.sin(r)),
                  cx + round(11 * math.cos(r)), cy + round(11 * math.sin(r)), (200, 225, 255))
    elif icon == "clock":
        for a in range(0, 360, 15):
            c.SetPixel(cx + round(12 * math.cos(math.radians(a))), cy + round(12 * math.sin(math.radians(a))), *WHITE_)
        a = t * 3
        pline(c, cx, cy, cx + round(9 * math.sin(a)), cy - round(9 * math.cos(a)), YELLOW)
        pline(c, cx, cy, cx + round(5 * math.sin(a / 12)), cy - round(5 * math.cos(a / 12)), WHITE_)
    elif icon == "dove":
        flap = 4 * beat(t, 90)
        oval(c, cx, cy + 2, 8, 4, WHITE_); disc(c, cx + 8, cy - 1, 3, WHITE_)
        c.SetPixel(cx + 9, cy - 2, 0, 0, 0); fill(c, cx + 11, cy - 1, 2, 1, ORANGE)
        for k in range(8):
            fill(c, cx - 6 + k, cy - 2 - (8 - k) // 2 + flap, 1, 3, (220, 220, 230))
    elif icon in ("stars", "star"):
        for k in range(7 if icon == "stars" else 1):
            sx, sy = (cx, cy) if icon == "star" else (3 + (k * 11) % 26, 4 + (k * 7) % 24)
            r = 6 if icon == "star" else 2
            if icon == "star" or (int(t * 3) + k) % 2:
                for j in range(5):
                    a = math.radians(j * 72 - 90 + t * 20)
                    pline(c, sx, sy, sx + round(r * math.cos(a)), sy + round(r * math.sin(a)), (255, 220, 80))
    else:                                                   # party
        for k in range(14):
            c.SetPixel((k * 7 + int(t * 9)) % 30, (k * 5 + int(t * 14)) % 32, *(RED, GREEN, YELLOW, PINK, BLUE)[k % 5])
        for k in range(8):
            fill(c, cx - 1 - k // 2, 8 + k * 2, 3 + k, 2, (230, 60, 160) if k % 2 else (255, 210, 40))


def draw_holiday(canvas, fonts, into, day):
    with lock:
        state["showing"] = None
    found = holidays_on(day)
    if found:
        name, icon = found[int(into // HOLIDAY_SECONDS) % len(found)]
        draw_holiday_card(canvas, fonts, into % HOLIDAY_SECONDS, name, icon)


def draw_holiday_card(canvas, fonts, t, name, icon):
    top = GREETINGS.get(icon, "TODAY IS")
    graphics.DrawText(canvas, fonts["small"], 34, 10, graphics.Color(255, 190, 60), top)
    w = text_width(fonts["big"], name)
    x = 34
    if w > 92:                                   # long names roll by slowly
        x = 34 - round(min(w - 92, max(0, t - 1.5) * CARD_SPEED))
    graphics.DrawText(canvas, fonts["big"], x, 24, graphics.Color(240, 240, 240), name)
    fill(canvas, 0, 0, 32, 32, (0, 0, 0))
    draw_holiday_icon(canvas, icon, t)
    for k in range(6):                            # sparkle along the bottom
        if (int(t * 4) + k) % 3 == 0:
            canvas.SetPixel(36 + k * 15, 30, 255, 220, 120)


# ---------------- "10 minutes left" prayer alert ----------------
PRAYER_ENDS = {"Fajr": "Sunrise", "Dhuhr": "Asr", "Asr": "Maghrib", "Maghrib": "Isha", "Isha": "Midnight"}


def draw_prayer_alert(canvas, fonts, now, into, extra):
    with lock:
        state["showing"] = None
    name, end = extra
    flash = int(into * 3) % 2
    edge = (255, 60, 40) if flash else (255, 190, 40)
    fill(canvas, 0, 0, 128, 1, edge); fill(canvas, 0, 31, 128, 1, edge)
    fill(canvas, 0, 0, 1, 32, edge); fill(canvas, 127, 0, 1, 32, edge)
    # hourglass with falling sand
    gl = (200, 200, 210)
    fill(canvas, 4, 4, 11, 1, gl); fill(canvas, 4, 27, 11, 1, gl)
    for k in range(11):
        w = max(1, 9 - k * 2 if k < 5 else (k - 5) * 2 + 1)
        canvas.SetPixel(9 - w // 2 - 1, 5 + k * 2, *gl); canvas.SetPixel(9 + w // 2 + 1, 5 + k * 2, *gl)
    sand = (240, 190, 90)
    left = max(0.0, (end - now) / 600)
    for k in range(round(4 * left)):
        fill(canvas, 7 - (3 - k) // 2 + 1, 12 - k, 3 - (k // 2) + 1, 1, sand)
    for k in range(round(4 * (1 - left))):
        fill(canvas, 6 - k // 2, 25 - k, 7 + k, 1, sand)
    canvas.SetPixel(9, 16 + int(into * 8) % 8, *sand)
    mins = max(1, math.ceil((end - now) / 60))
    line1 = f"{name.upper()} ENDS {clock(end)}{'p' if datetime.fromtimestamp(end, NY).hour >= 12 else 'a'}"
    graphics.DrawText(canvas, fonts["small"], 20, 10, graphics.Color(240, 240, 240), line1)
    big = f"{mins} MIN LEFT"
    graphics.DrawText(canvas, fonts["huge"], 20, 27, graphics.Color(255, 70, 50) if flash else graphics.Color(255, 200, 60), big)


# ---------------- sounds (USB speaker) ----------------
SOUND_RATE = 22050
TEN_MIN_VOICE = (  # "Ten minutes left." in a British voice, 16 kHz mono, zlib + base64
    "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")
# "Take Me Out to the Ball Game" (1908, public domain): (note, beats) in 3/4 time
BALLGAME = [("C5", 2), ("C6", 1), ("A5", 1), ("G5", 1), ("E5", 1), ("G5", 3), ("D5", 3),
            ("C5", 2), ("C6", 1), ("A5", 1), ("G5", 1), ("E5", 1), ("G5", 6),
            ("A5", 1), ("G#5", 1), ("A5", 1), ("E5", 1), ("F5", 1), ("G5", 1), ("A5", 2), ("F5", 1), ("D5", 3)]
NOTE_STEPS = {"C": -9, "C#": -8, "D": -7, "D#": -6, "E": -5, "F": -4, "F#": -3, "G": -2, "G#": -1,
              "A": 0, "A#": 1, "B": 2}


def note_hz(name):
    return 440.0 * 2 ** ((NOTE_STEPS[name[:-1]] + 12 * (int(name[-1]) - 4)) / 12)


def tone(samples, start, hz, length, volume, partials, decay):
    """Add one note to the sample list: a few harmonics with a soft attack and a decay."""
    n = int(length * SOUND_RATE)
    first = int(start * SOUND_RATE)
    for i in range(n):
        t = i / SOUND_RATE
        env = min(1.0, t / 0.01) * math.exp(-decay * t)
        v = sum(a * math.sin(2 * math.pi * hz * k * t) for k, a in partials)
        j = first + i
        if j < len(samples):
            samples[j] += volume * env * v


def write_wav(path, samples, rate=SOUND_RATE):
    import array, wave
    peak = max(1e-6, max(abs(s) for s in samples))
    data = array.array("h", (int(s / peak * 29000) for s in samples))
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(data.tobytes())


def make_sounds(folder):
    """Build the sound files once (about a minute of work on a Pi 3), then reuse them."""
    import os, zlib, base64
    os.makedirs(folder, exist_ok=True)
    bell = [(1, 1.0), (2.76, 0.35), (5.4, 0.15)]          # bell-like partials
    organ = [(1, 1.0), (2, 0.5), (3, 0.3), (4, 0.15)]      # ballpark organ
    if not os.path.exists(folder + "chime.wav"):           # soft two-note chime for prayer times
        s = [0.0] * int(3.0 * SOUND_RATE)
        tone(s, 0.0, note_hz("E6"), 2.0, 0.5, bell, 2.2)
        tone(s, 0.45, note_hz("C6"), 2.5, 0.5, bell, 1.8)
        write_wav(folder + "chime.wav", s)
    if not os.path.exists(folder + "ballgame.wav"):        # game-starting jingle
        beat = 60 / 200
        total = sum(b for _, b in BALLGAME) * beat + 1.0
        s = [0.0] * int(total * SOUND_RATE)
        t = 0.0
        for name, beats in BALLGAME:
            tone(s, t, note_hz(name), beats * beat * 0.95 + 0.15, 0.4, organ, 1.2)
            t += beats * beat
        write_wav(folder + "ballgame.wav", s)
    if not os.path.exists(folder + "soft_chime.wav"):      # gentle single bell before the morning briefing
        s = [0.0] * int(2.5 * SOUND_RATE)
        tone(s, 0.0, note_hz("G5"), 2.5, 0.4, bell, 1.6)
        write_wav(folder + "soft_chime.wav", s)
    if not os.path.exists(folder + "meow.wav"):            # a synthesized meow for Milo
        s = [0.0] * int(0.9 * SOUND_RATE)
        for i in range(len(s)):
            t = i / SOUND_RATE
            f = 650 + 350 * math.sin(math.pi * t / 0.9) ** 1.5 - 150 * t / 0.9
            ph = 2 * math.pi * f * t
            s[i] = (math.sin(ph) + 0.5 * math.sin(2 * ph)) * math.sin(math.pi * t / 0.9) ** 0.8
        write_wav(folder + "meow.wav", s)
    if not os.path.exists(folder + "ten_min.wav"):         # little jingle, then the British voice
        s = [0.0] * int(1.0 * SOUND_RATE)
        for k, name in enumerate(("G5", "B5", "D6")):
            tone(s, k * 0.16, note_hz(name), 0.5, 0.45, bell, 5.0)
        write_wav(folder + "alert_jingle.wav", s)
        raw = zlib.decompress(base64.b64decode(TEN_MIN_VOICE))
        import wave
        with wave.open(folder + "ten_min.wav", "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(raw)


def quiet_now(now):
    h = datetime.fromtimestamp(now, NY).hour
    a, b = QUIET_HOURS
    return (a <= h or h < b) if a > b else (a <= h < b)


def watch_sounds():
    """Chime at each prayer time and play the 10-minutes-left alert."""
    try:
        make_sounds(HOME + "sounds/")
    except Exception as ex:
        print("couldn't build sounds:", ex, flush=True)
        return
    threading.Thread(target=audio_worker, daemon=True).start()
    threading.Thread(target=prewarm_voice, daemon=True).start()
    fired = set()
    while True:
        now = time.time()
        with lock:
            prayers = list(state["prayers"])
            ends = list(state["prayer_ends"])
        for name, when in prayers:
            if PRAYER_CHIME and 0 <= now - when < 30 and ("start", name, when) not in fired:
                fired.add(("start", name, when)); play("chime", now=now)
        for name, end in ends:
            alert = end - PRAYER_ALERT_MINUTES * 60
            if PRAYER_ALERT_MINUTES and 0 <= now - alert < 30 and ("end", name, end) not in fired:
                fired.add(("end", name, end))
                speak(("file", "alert_jingle"), ("say", f"Ten minutes left for {say_prayer(name)}."), now=now)
        local = datetime.fromtimestamp(now, NY)
        today = local.date()
        timed = []
        if BRIEFING_TIME and local.weekday() < 5:
            timed.append(("briefing", BRIEFING_TIME))
        for what, hhmm in timed:
            if not hhmm or ("timed", what, today) in fired:
                continue
            if 0 <= now - at(today, hhmm) < 30:
                fired.add(("timed", what, today))
                speak(("file", "soft_chime"), ("say", briefing_text()), now=now)
        if len(fired) > 200:
            fired = set(list(fired)[-50:])
        time.sleep(1)


# ---------------- voice (Piper, Jenny) and the sound queue ----------------
import hashlib
import queue

_audio_q = queue.Queue()


def tts_file(text, milo=False):
    """Speak text into a cached WAV with Piper. Milo's lines are pitched up. None if Piper isn't there."""
    import os, wave
    folder = HOME + "sounds/tts/"
    os.makedirs(folder, exist_ok=True)
    key = hashlib.sha1(f"{VOICE_MODEL}|{milo}|{text}".encode()).hexdigest()[:16]
    path = f"{folder}{key}.wav"
    if os.path.exists(path):
        return path
    if not (os.path.exists(PIPER) and os.path.exists(VOICE_MODEL)):
        return None
    tmp = path + ".tmp.wav"
    try:
        subprocess.run([PIPER, "-m", VOICE_MODEL, "-f", tmp], input=text.encode(), timeout=120,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        with wave.open(tmp) as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
        with wave.open(path, "wb") as o:                     # faster playback = higher, squeakier cat
            o.setnchannels(params.nchannels); o.setsampwidth(params.sampwidth)
            o.setframerate(int(params.framerate * (MILO_PITCH if milo else 1.0)))
            o.writeframes(frames)
        os.remove(tmp)
        return path
    except Exception as ex:
        print("voice failed:", ex, flush=True)
        return None


def audio_worker():
    """Plays queued sounds one after another, so nothing talks over anything else."""
    while True:
        steps = _audio_q.get()
        paths = []
        for kind, value, milo in steps:
            if kind == "file":
                paths.append(f"{HOME}sounds/{value}.wav")
            else:
                p = tts_file(value, milo)
                if p:
                    paths.append(p)
                elif value.startswith("Ten minutes left"):
                    paths.append(f"{HOME}sounds/ten_min.wav")     # old voice if Piper is missing
        for p in paths:
            try:
                subprocess.run(["aplay", "-q", p], timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as ex:
                print("sound failed:", ex, flush=True)
        _audio_q.task_done()


def play(*names, now=None):
    """Queue sound files by name (chime, ballgame, alert_jingle, meow...)."""
    speak(*[("file", n) for n in names], now=now)


def speak(*steps, now=None):
    """Queue a mix of sounds and spoken lines: ("file", "chime"), ("say", "text"), ("milo", "text")."""
    if not SOUND or quiet_now(now or time.time()):
        return
    _audio_q.put([("file" if k == "file" else "say", v, k == "milo") for k, v in steps])


def say_prayer(name):
    return PRONOUNCE.get(name, name)


def spoken_score(n):
    return str(n)


def briefing_text():
    with lock:
        w = state["weather"]
        trains = [a for a in state["trains"] if a[0] > time.time() + 60]
    parts = ["Good morning, A J."]
    if w:
        parts.append(f"It's {round(w['temp'])} degrees, with a high of {round(w['hi'])}.")
        wet = next((t for t, pct in w["rain"] if pct >= 50), None)
        if wet:
            h = int(wet[11:13])
            parts.append(f"Rain around {h % 12 or 12} {'a m' if h < 12 else 'p m'}. Bring an umbrella.")
    a = next((t for t, route, _ in trains if route == "A"), None)
    if a:
        parts.append(f"The next A train is in {int((a - time.time()) // 60)} minutes.")
    return " ".join(parts)


MILO_REFILL = ("Excuse me. Hello? The bowl is empty. I have not eaten in forty seven minutes. "
                "Please refill the cat food. Love, Milo.")


def prewarm_voice():
    """Make the fixed lines ahead of time, so they play instantly later."""
    lines = [(f"Ten minutes left for {say_prayer(n)}.", False) for n in PRAYER_NAMES]
    lines += [(MILO_REFILL, True)]
    for text, milo in lines:
        tts_file(text, milo)


# ---------------- clock (every 5 minutes) ----------------
SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
            "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcfgd"}
SEG_BOXES = {"a": (1, 0, 9, 3), "f": (0, 1, 3, 10), "b": (8, 1, 3, 10), "g": (1, 10, 9, 3),
             "e": (0, 12, 3, 10), "c": (8, 12, 3, 10), "d": (1, 20, 9, 3)}


# The clock's colors drift through the day: (hour, top color, bottom color)
CLOCK_SKY = [
    (0.0, (120, 150, 255), (50, 75, 190)),     # night: moonlight blues
    (5.0, (120, 150, 255), (50, 75, 190)),
    (6.5, (255, 185, 205), (255, 135, 125)),   # dawn: pink and peach
    (9.0, (255, 250, 195), (135, 215, 255)),   # morning: pale yellow to sky blue
    (12.0, (255, 245, 160), (255, 205, 80)),   # midday: bright sunshine
    (16.0, (255, 215, 95), (255, 135, 45)),    # late afternoon: gold
    (18.0, (255, 145, 60), (225, 55, 115)),    # sunset: orange to magenta
    (20.0, (205, 115, 235), (115, 85, 225)),   # dusk: purple
    (22.0, (130, 150, 255), (60, 80, 200)),    # night again
    (24.0, (120, 150, 255), (50, 75, 190)),
]


def clock_colors(t):
    h = t.hour + t.minute / 60
    for (h0, top0, bot0), (h1, top1, bot1) in zip(CLOCK_SKY, CLOCK_SKY[1:]):
        if h0 <= h <= h1:
            k = (h - h0) / (h1 - h0)
            mix = lambda a, b: tuple(round(x + (y - x) * k) for x, y in zip(a, b))
            return mix(top0, top1), mix(bot0, bot1)
    return CLOCK_SKY[0][1], CLOCK_SKY[0][2]


def draw_digit(canvas, x, y, ch, top, bottom):
    lit = SEGMENTS.get(ch, "")
    unlit = tuple(max(3, v // 16) for v in bottom)
    for seg, (sx, sy, w, h) in SEG_BOXES.items():
        for yy in range(h):
            for xx in range(w):
                if (xx in (0, w - 1)) and (yy in (0, h - 1)):
                    continue                                  # bevelled corners
                py = sy + yy
                if seg in lit:
                    k = py / 22                                # gradient, top to bottom
                    rgb = tuple(round(a + (b - a) * k) for a, b in zip(top, bottom))
                else:
                    rgb = unlit                               # faint unlit segment, like an old clock
                canvas.SetPixel(x + sx + xx, y + py, *rgb)


def draw_sky_icon(canvas, t, x, y, top, bottom):
    """A tiny sun by day and a moon with stars by night, in the clock's colors."""
    h = t.hour + t.minute / 60
    if 6.5 <= h < 19.5:
        disc(canvas, x, y, 2, top)
        for dx, dy in ((0, -4), (0, 4), (-4, 0), (4, 0), (-3, -3), (3, -3), (-3, 3), (3, 3)):
            canvas.SetPixel(x + dx, y + dy, *bottom)
    else:
        disc(canvas, x, y, 3, top); disc(canvas, x + 2, y - 1, 3, (0, 0, 0))
        if t.second % 2:
            canvas.SetPixel(x + 5, y - 3, *top); canvas.SetPixel(x + 4, y + 3, *bottom)


def draw_clock(canvas, fonts, now, into=0):
    with lock:
        state["showing"] = None
        w = state["weather"]
    t = datetime.fromtimestamp(now, NY)
    top, bottom = clock_colors(t)
    hh = str(t.hour % 12 or 12)
    x = 2 if len(hh) == 2 else 16
    for ch in hh:
        draw_digit(canvas, x, 3, ch, top, bottom); x += 14
    if t.second % 2 == 0:                                     # blinking colon
        fill(canvas, x, 9, 2, 2, top); fill(canvas, x, 17, 2, 2, bottom)
    x += 5
    for ch in f"{t.minute:02d}":
        draw_digit(canvas, x, 3, ch, top, bottom); x += 14
    graphics.DrawText(canvas, fonts["tiny"], x, 26, graphics.Color(*bottom), "AM" if t.hour < 12 else "PM")
    day = t.strftime("%a").upper()
    graphics.DrawText(canvas, fonts["big"], 80, 11, graphics.Color(240, 240, 240), day)
    date = f"{t.strftime('%b').upper()} {t.day}"
    graphics.DrawText(canvas, fonts["small"], 80, 21, graphics.Color(150, 160, 175), date)
    if w:
        temp = f"{round(w['temp'])}°"
        graphics.DrawText(canvas, fonts["small"], 127 - text_width(fonts["small"], temp), 10,
                          graphics.Color(*top), temp)
    draw_sky_icon(canvas, t, 121, 19, top, bottom)
    fill(canvas, 0, 30, 128, 1, tuple(v // 7 for v in bottom))   # seconds sweep
    head = round(127 * t.second / 59)
    for k in range(10):
        if head - k >= 0:
            v = 1 - k / 10
            canvas.SetPixel(head - k, 30, *(int(c * v) for c in top))


# ---------------- word, history and quote of the day ----------------
WORDS = [  # fallback if the online word of the day can't be reached
    ("petrichor", "noun", "the pleasant smell of rain on dry ground"),
    ("serendipity", "noun", "finding something good without looking for it"),
    ("halcyon", "adjective", "calm, peaceful and happy, often of a time gone by"),
    ("ebullient", "adjective", "cheerful and full of energy"),
    ("sonder", "noun", "the feeling that every passerby has a life as vivid as your own"),
    ("liminal", "adjective", "at a boundary or threshold between two states"),
    ("sanguine", "adjective", "optimistic, especially when things look bad"),
    ("mellifluous", "adjective", "sweet and smooth to hear"),
    ("ineffable", "adjective", "too great to be described in words"),
    ("quixotic", "adjective", "hopelessly idealistic and impractical"),
    ("ephemeral", "adjective", "lasting a very short time"),
    ("gregarious", "adjective", "fond of company; sociable"),
    ("insouciant", "adjective", "casually unconcerned"),
    ("perspicacious", "adjective", "quick to notice and understand things"),
    ("sobriquet", "noun", "a nickname"),
    ("wanderlust", "noun", "a strong desire to travel"),
    ("defenestrate", "verb", "to throw someone or something out of a window"),
    ("susurrus", "noun", "a soft whispering or rustling sound"),
    ("bonhomie", "noun", "cheerful friendliness"),
    ("crepuscular", "adjective", "active at twilight, like many cats"),
    ("alacrity", "noun", "brisk and cheerful readiness"),
    ("lagniappe", "noun", "a small extra gift, like a free dessert"),
    ("panache", "noun", "flamboyant confidence of style"),
    ("zenith", "noun", "the highest point reached"),
    ("verisimilitude", "noun", "the appearance of being true or real"),
    ("hiraeth", "noun", "a homesick longing for a place you can't return to"),
    ("apricity", "noun", "the warmth of the sun in winter"),
    ("nemophilist", "noun", "someone who loves the woods"),
    ("eunoia", "noun", "beautiful thinking; goodwill toward others"),
    ("cynosure", "noun", "a person or thing that draws everyone's attention"),
    ("felicity", "noun", "intense happiness"),
]
QUOTES = [  # fallback, all old enough to be public domain
    ("Well done is better than well said.", "Benjamin Franklin"),
    ("The journey of a thousand miles begins with one step.", "Lao Tzu"),
    ("Luck is what happens when preparation meets opportunity.", "Seneca"),
    ("It does not matter how slowly you go as long as you do not stop.", "Confucius"),
    ("The best time to plant a tree was 20 years ago. The second best time is now.", "Proverb"),
    ("Waste no more time arguing what a good man should be. Be one.", "Marcus Aurelius"),
    ("Energy and persistence conquer all things.", "Benjamin Franklin"),
    ("He who has a why to live can bear almost any how.", "Friedrich Nietzsche"),
    ("Simplicity is the ultimate sophistication.", "Leonardo da Vinci"),
    ("Whatever you are, be a good one.", "Abraham Lincoln"),
]
WOTD_URL = "https://www.merriam-webster.com/wotd/feed/rss2"
HISTORY_URL = "https://en.wikipedia.org/api/rest_v1/feed/onthisday/selected/{:02d}/{:02d}"
QUOTE_URL = "https://zenquotes.io/api/today"
UA = {"User-Agent": "nyc-subway-led-sign/1.0"}
POS = ("noun", "verb", "adjective", "adverb", "preposition", "interjection", "conjunction", "pronoun")


def clean_html(text):
    import html as _html
    text = re.sub(r"<!\[CDATA\[|\]\]>", "", text)
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def fetch_word():
    resp = requests.get(WOTD_URL, timeout=15, headers=UA)
    resp.raise_for_status()
    item = re.search(r"<item>(.*?)</item>", resp.text, re.S).group(1)
    word = clean_html(re.search(r"<title>(.*?)</title>", item, re.S).group(1))
    desc = clean_html(re.search(r"<description>(.*?)</description>", item, re.S).group(1))
    pos = next((p for p in POS if re.search(rf"\b{p}\b", desc)), "")
    rest = desc.split(pos, 1)[1] if pos else desc
    rest = re.sub(r"^[^A-Za-z]+", "", rest)
    sentence = re.split(r"(?<=[.!?])\s", rest, 1)[0]
    if not word or len(sentence) < 8:
        raise ValueError("couldn't read the word of the day")
    return word.lower(), pos, sentence[:150]


def fetch_history(day):
    resp = requests.get(HISTORY_URL.format(day.month, day.day), timeout=15, headers=UA)
    resp.raise_for_status()
    events = [e for e in resp.json().get("selected", []) if e.get("text") and e.get("year")]
    if not events:
        raise ValueError("no events")
    short = [e for e in events if len(e["text"]) <= 120] or sorted(events, key=lambda e: len(e["text"]))[:3]
    pick = random.Random(day.toordinal()).choice(short)
    return str(pick["year"]), pick["text"]


def fetch_quote():
    resp = requests.get(QUOTE_URL, timeout=15, headers=UA)
    resp.raise_for_status()
    q = resp.json()[0]
    if not q.get("q") or "Too many requests" in q.get("q", ""):
        raise ValueError("no quote")
    return q["q"].strip(), q.get("a", "").strip()


def fetch_daily():
    day = datetime.now(NY).date()
    out = {"date": day.isoformat()}
    for key, fn, fallback in (
            ("word", fetch_word, lambda: WORDS[day.toordinal() % len(WORDS)]),
            ("history", lambda: fetch_history(day), lambda: None),
            ("quote", fetch_quote, lambda: QUOTES[day.toordinal() % len(QUOTES)]),
            ("hijri", lambda: fetch_hijri(day), lambda: None)):
        try:
            out[key] = fn()
        except Exception as ex:
            print(key, "fetch failed:", ex, flush=True)
            out[key] = fallback()
    return out


def poll_daily():
    while True:
        today = datetime.now(NY).date().isoformat()
        with lock:
            have = state["daily"].get("date") == today
        if not have:
            data = fetch_daily()
            with lock:
                state["daily"] = data
        time.sleep(900)


CARD_SPEED = 18          # pixels per second for scrolling text (slow enough to read)
CARD_HOLD = 1.5          # seconds before and after scrolling
CARD_REPEATS = 2         # each line goes by twice
INTRO_SECONDS = 3.5


def pass_seconds(width):
    return 4.0 if width <= 124 else CARD_HOLD + (width - 124) / CARD_SPEED + 1.5


def scroll_seconds(width):
    return CARD_REPEATS * pass_seconds(width)


def daily_cards(fonts):
    """(kind, seconds) for each card that has content today."""
    with lock:
        d = dict(state["daily"])
    cards = [("intro", INTRO_SECONDS)] if any(d.get(k) for k in ("word", "history", "quote")) else []
    if d.get("word"):
        cards.append(("word", scroll_seconds(text_width(fonts["small"], d["word"][2]))))
    if d.get("history"):
        cards.append(("history", scroll_seconds(text_width(fonts["small"], d["history"][1]))))
    if d.get("quote"):
        cards.append(("quote", scroll_seconds(text_width(fonts["big"], d["quote"][0]))))
    return cards


def scroll_x(width, t):
    if width <= 124:
        return 2
    t = t % pass_seconds(width)                 # start over for the second time through
    travel = width - 124
    return 2 - round(min(travel, max(0, t - CARD_HOLD) * CARD_SPEED))


CARD_STYLE = {"word": ("WORD OF THE DAY", (110, 70, 200)), "history": ("ON THIS DAY", (0, 130, 140)),
              "quote": ("QUOTE OF THE DAY", (190, 60, 100)), "intro": ("", (0, 0, 0))}


def draw_daily(canvas, fonts, into):
    with lock:
        state["showing"] = None
        d = dict(state["daily"])
    t = into
    for kind, sec in daily_cards(fonts):
        if t < sec:
            break
        t -= sec
    else:
        return
    if kind == "intro":
        for k in range(8):                                   # a little lightbulb with rays
            a = math.radians(k * 45)
            if (int(t * 4) + k) % 2:
                canvas.SetPixel(8 + round(7 * math.cos(a)), 14 + round(7 * math.sin(a)), 255, 220, 90)
        disc(canvas, 8, 13, 3, (255, 220, 90)); fill(canvas, 7, 17, 3, 3, (160, 160, 170))
        title = "INFO OF THE DAY"
        graphics.DrawText(canvas, fonts["big"], 20, 15, graphics.Color(240, 240, 240), title)
        sub = "WORD  HISTORY  QUOTE"
        graphics.DrawText(canvas, fonts["tiny"], 20 + (90 - text_width(fonts["tiny"], sub)) // 2, 26,
                          graphics.Color(255, 190, 60), sub)
        return
    label, band = CARD_STYLE[kind]
    fill(canvas, 0, 0, 128, 8, band)
    graphics.DrawText(canvas, fonts["tiny"], 2, 6, graphics.Color(255, 255, 255), label)
    amber, white, grey = graphics.Color(255, 190, 60), graphics.Color(235, 235, 235), graphics.Color(150, 160, 175)
    if kind == "word":
        word, pos, meaning = d["word"]
        font = fonts["big"] if text_width(fonts["big"], word) <= 124 - text_width(fonts["tiny"], pos) - 4 else fonts["small"]
        graphics.DrawText(canvas, font, 2, 19, amber, word)
        graphics.DrawText(canvas, fonts["tiny"], 127 - text_width(fonts["tiny"], pos), 18, grey, pos)
        graphics.DrawText(canvas, fonts["small"], scroll_x(text_width(fonts["small"], meaning), t), 29, white, meaning)
    elif kind == "history":
        year, text = d["history"]
        graphics.DrawText(canvas, fonts["big"], 2, 19, amber, year)
        today = datetime.now(NY)
        stamp = f"{today.strftime('%b').upper()} {today.day}"
        graphics.DrawText(canvas, fonts["tiny"], 127 - text_width(fonts["tiny"], stamp), 18, grey, stamp)
        graphics.DrawText(canvas, fonts["small"], scroll_x(text_width(fonts["small"], text), t), 29, white, text)
    else:
        quote, author = d["quote"]
        graphics.DrawText(canvas, fonts["big"], scroll_x(text_width(fonts["big"], quote), t), 20, white, quote)
        by = "- " + author
        graphics.DrawText(canvas, fonts["small"], 127 - text_width(fonts["small"], by), 30, amber, by)


# ---------------- Wi-Fi watchdog ----------------
def online():
    for url in ("http://connectivitycheck.gstatic.com/generate_204", "https://api.open-meteo.com/v1/forecast"):
        try:
            requests.get(url, timeout=8)
            return True
        except Exception:
            continue
    return False


def watch_wifi():
    """If the internet has been out for a few minutes, reconnect the building Wi-Fi."""
    misses = 0
    while True:
        time.sleep(60)
        if online():
            misses = 0
            continue
        misses += 1
        print(f"internet check failed ({misses} in a row)", flush=True)
        if misses == WATCHDOG_MINUTES:
            cmd = ["nmcli", "connection", "up", WATCHDOG_WIFI]
        elif misses == WATCHDOG_MINUTES * 2:
            cmd = ["sh", "-c", "nmcli radio wifi off; sleep 5; nmcli radio wifi on"]
            misses = 0
        else:
            continue
        print("watchdog: reconnecting Wi-Fi:", " ".join(cmd), flush=True)
        try:
            subprocess.run(cmd, timeout=90, capture_output=True)
        except Exception as ex:
            print("watchdog failed:", ex, flush=True)


# ---------------- show scheduler: takeovers queue up instead of colliding ----------------
_sched_cache = {}


def at(day, hhmm):
    hh, mm = map(int, hhmm.split(":"))
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=NY).timestamp()


def day_shows(day, fonts):
    """Today's takeovers as (start, end, kind, extra), one after another."""
    items = []
    if CLOCK_EVERY:
        for m in range(0, 24 * 60, CLOCK_EVERY):
            items.append((at(day, f"{m // 60}:{m % 60}"), 0, "clock", CLOCK_SECONDS, None))
    munch_len = sum(sec for _, sec in munch_plan(fonts))
    for hhmm in MUNCH_TIMES:
        items.append((at(day, hhmm), 1, "cats", munch_len, None))
    with lock:
        games = list(state["recap"])
    if day.weekday() == RECAP_DAY and games:
        for hhmm in RECAP_TIMES:
            items.append((at(day, hhmm), 2, "recap", recap_length(games), None))
    daily_len = sum(sec for _, sec in daily_cards(fonts))
    if daily_len:
        for hhmm in DAILY_TIMES:
            items.append((at(day, hhmm), 3, "daily", daily_len, None))
    with lock:
        has_report = bool(state["report"].get("days"))
        ends = list(state["prayer_ends"])
    if has_report:
        for hhmm in SURF_REPORT_TIMES:
            items.append((at(day, hhmm), 3, "surf", report_length(), None))
    if day.weekday() == FOOD_DAY:
        for hhmm in FOOD_TIMES:
            items.append((at(day, hhmm), 2, "food", FOOD_SECONDS, None))
    hol = holiday_length(day)
    if hol:
        for hhmm in HOLIDAY_TIMES:
            items.append((at(day, hhmm), 3, "holiday", hol, None))
    if PRAYER_ALERT_MINUTES:
        for name, end in ends:
            start = end - PRAYER_ALERT_MINUTES * 60
            if datetime.fromtimestamp(start, NY).date() == day:
                items.append((start, -1, "prayer_alert", PRAYER_ALERT_SECONDS, (name, end)))
    for h in range(MILO_HOURS[0], MILO_HOURS[1]):
        for m in MILO_MINUTES:
            start = at(day, f"{h}:{m}")
            items.append((start, 4, "milo", MILO_SECONDS, milo_act_for(start)))
    out, cursor = [], 0
    for start, _, kind, length, extra in sorted(items, key=lambda i: (i[0], i[1])):
        s = max(start, cursor)
        if kind == "clock" and s - start > 20:           # a late clock isn't worth showing
            continue
        out.append((s, s + length, kind, extra))
        cursor = s + length
    return out


def current_show(now, fonts):
    """(kind, seconds in, extra) for the takeover running now, or None."""
    demo = state.get("demo")
    if demo:
        start = state["demo_start"]
        if demo == "milo":
            k, into = divmod(now - start, MILO_SECONDS)
            return "milo", into, int(k) % len(MILO_ACTS)
        if demo == "prayer_alert":
            end = start + PRAYER_ALERT_MINUTES * 60
            return demo, (now - start) % PRAYER_ALERT_SECONDS, ("Asr", end)
        if demo == "holiday":
            k, into = divmod(now - start, HOLIDAY_SECONDS)
            return demo, into, DEMO_HOLIDAYS[int(k) % len(DEMO_HOLIDAYS)]
        length = {"cats": sum(s for _, s in munch_plan(fonts)), "recap": recap_length(state["recap"]),
                  "daily": sum(s for _, s in daily_cards(fonts)), "clock": CLOCK_SECONDS,
                  "surf": report_length(), "food": FOOD_SECONDS}[demo]
        return demo, (now - start) % (length + 1), None
    day = datetime.fromtimestamp(now, NY).date()
    key = (day, int(now // 60))
    if key not in _sched_cache:
        _sched_cache.clear()
        _sched_cache[key] = day_shows(day, fonts)
    for s, e, kind, extra in _sched_cache[key]:
        if s <= now < e:
            return kind, now - s, extra
        if s > now:
            break
    return None


def draw_show(canvas, fonts, now, show):
    kind, into, extra = show
    if kind == "cats":
        draw_munch(canvas, fonts, into)
    elif kind == "recap":
        draw_recap(canvas, fonts, into)
    elif kind == "daily":
        draw_daily(canvas, fonts, into)
    elif kind == "milo":
        draw_milo_act(canvas, fonts, extra, into)
    elif kind == "clock":
        draw_clock(canvas, fonts, now, into)
    elif kind == "surf":
        draw_report(canvas, fonts, into)
    elif kind == "food":
        draw_food(canvas, fonts, into)
    elif kind == "holiday":
        if extra:                                   # --holidays demo: (name, icon)
            draw_holiday_card(canvas, fonts, into, *extra)
        else:
            draw_holiday(canvas, fonts, into, datetime.fromtimestamp(now - into, NY).date())
    elif kind == "prayer_alert":
        draw_prayer_alert(canvas, fonts, now, into, extra)


# ---------------- Sunday cat food reminder (2 minutes, starring Milo) ----------------
FOOD_SCENES = [("alert", 14), ("empty", 18), ("sign", 16), ("hangry", 14), ("push", 18),
               ("sos", 12), ("dream", 14), ("please", 14)]
FOOD_SECONDS = sum(sec for _, sec in FOOD_SCENES)
KIBBLE = (190, 120, 60)


def bubble(c, F, x, y, w, h, text, tail_x, rgb=(240, 240, 240), font="small", ink=None):
    """A speech bubble with its tail pointing down-left toward tail_x."""
    edge = (200, 200, 210)
    fill(c, x + 1, y, w - 2, 1, edge); fill(c, x + 1, y + h - 1, w - 2, 1, edge)
    fill(c, x, y + 1, 1, h - 2, edge); fill(c, x + w - 1, y + 1, 1, h - 2, edge)
    for k in range(3):
        c.SetPixel(tail_x - k, y + h + k, *edge)
    tw_ = text_width(F[font], text)
    graphics.DrawText(c, F[font], x + (w - tw_) // 2, y + h - 3 if font == "small" else y + h - 2,
                      graphics.Color(*(ink or rgb)), text)


def food_bowl(c, x, y, full=False):
    for k in range(5):
        fill(c, x + k, y + k, 18 - 2 * k, 1, (60, 140, 220))
    if full:
        for k in range(8):
            c.SetPixel(x + 3 + k * 2, y - 1 - (k % 2), *KIBBLE)


def food_bin(c, x, y):
    fill(c, x, y, 22, 18, (210, 210, 220)); fill(c, x - 1, y - 2, 24, 3, (230, 80, 80))
    for k in range(6):
        fill(c, x + 3 + k * 3, y + 7, 2, 2, KIBBLE)
    fill(c, x + 4, y + 12, 14, 1, (150, 150, 160))


def siren(c, x, y, on):
    col = (255, 40, 40) if on else (40, 90, 255)
    disc(c, x, y, 3, col)
    for k in range(4):
        a = math.radians(k * 90 + (45 if on else 0))
        c.SetPixel(x + round(6 * math.cos(a)), y + round(6 * math.sin(a)), *col)


def draw_food(canvas, fonts, into):
    with lock:
        state["showing"] = None
    c, F, t = canvas, fonts, into
    for scene, sec in FOOD_SCENES:
        if t < sec:
            break
        t -= sec
    else:
        return
    on = int(t * 3) % 2
    if scene == "alert":                                  # sirens + headline
        siren(c, 6, 8, on); siren(c, 121, 8, not on)
        head = "CAT FOOD ALERT"
        say(c, F, "big", 64 - text_width(F["big"], head) // 2, 13, RED if on else YELLOW, head)
        msg = "It's Sunday... time to refill the food containers!"
        w = text_width(F["small"], msg)
        x = 128 - round((t * 26) % (w + 128))
        say(c, F, "small", x, 27, WHITE_, msg)
    elif scene == "empty":                                # Milo finds an empty bowl
        ground(c)
        cx = min(64, 10 + round(t * 12))
        milo(c, cx, 31, l=(-10, -6), r=(9, -6) if t < 10 else (12, -20),
              kick=(1 + int(t * 4) % 2) if cx < 64 else 0)
        food_bowl(c, 84, 26)
        if 7 < t < 13:                                    # a tumbleweed rolls through the bowl
            tx = 128 - round((t - 7) * 24)
            for a in range(0, 360, 40):
                r = math.radians(a + t * 400)
                c.SetPixel(tx + round(3 * math.cos(r)), 26 + round(3 * math.sin(r)), 160, 120, 70)
        if 5 < t < 10:
            bubble(c, F, 2, 1, 40, 11, "...", 40)
        elif t >= 10:
            bubble(c, F, 2, 1, 50, 11, "EMPTY?!", 50, rgb=RED)
    elif scene == "sign":                                 # will purr for food
        bob = round(math.sin(t * 3))
        milo(c, 26, 31 + bob, l=(-10, -10), r=(13, -14), eyes="happy")
        fill(c, 46, 4 + bob, 54, 19, WHITE_); fill(c, 47, 5 + bob, 52, 17, (250, 240, 215))
        say(c, F, "small", 51, 12 + bob, (40, 40, 40), "WILL PURR")
        say(c, F, "small", 53, 20 + bob, (200, 40, 60), "FOR FOOD")
        fill(c, 72, 23 + bob, 2, 9, WOOD)
        for k in range(3):
            heart(c, 104 + k * 7, 26 - (int(t * 6) + k * 5) % 22, PINK)
    elif scene == "hangry":                               # Luna is not amused
        ground(c)
        bx = max(98, 140 - round(t * 14))
        milo(c, 26, 31, l=(-10, -6), r=(9, -6), eyes="open")
        luna(c, bx, 31, l=(-10, -6), r=(9, -6), eyes="grumpy", kick=(2 if int(t * 4) % 2 else 0) if bx == 98 else 0)
        if 3 < t < 8:
            bubble(c, F, 54, 1, 38, 11, "MOWWW", 92, rgb=(255, 110, 80))
        elif t >= 8:
            bubble(c, F, 36, 1, 66, 11, "she's HANGRY", 38)
    elif scene == "push":                                 # Milo tries to drag the food bin over
        ground(c)
        wob = round(math.sin(t * 10))
        bx = min(78, 50 + round(t * 2))
        food_bin(c, bx, 13 + abs(wob) // 1)
        milo(c, bx - 12, 31, l=(10, -14 + wob), r=(13, -12 - wob), eyes="closed", kick=1 + int(t * 3) % 2)
        if int(t * 2) % 3 != 2:
            c.SetPixel(bx - 21, 7, 120, 200, 255); c.SetPixel(bx - 22, 9, 120, 200, 255)
        word = ["heave...", "ho...", "it's so HEAVY"][min(2, int(t / 4))] if t < 12 else "can't open it"
        say(c, F, "small", 2, 8, YELLOW, word)
        if t >= 12:
            say(c, F, "huge", 108, 26, RED, "?")
    elif scene == "sos":                                  # flailing for help
        up = int(t * 3) % 2
        milo(c, 28, 31 - up, l=(-12, -22 if up else -10), r=(11, -10 if up else -22), eyes="open")
        draw_luna(c, 96, 30, False, breath=int(t) % 2)
        if on:
            say(c, F, "huge", 50, 18, RED, "S.O.S")
        say(c, F, "tiny", 48, 30, (150, 160, 175), "too weak...")
    elif scene == "dream":                                # dreaming of a mountain of kibble
        milo(c, 22, 31, l=(-10, -6), r=(9, -6), eyes="closed")
        for k, (dx, dy, r) in enumerate(((34, 10, 1), (38, 7, 2))):
            if t > k * 0.6:
                disc(c, dx, dy, r, (200, 200, 210))
        if t > 1.4:
            fill(c, 44, 0, 84, 1, (200, 200, 210)); fill(c, 44, 0, 1, 30, (200, 200, 210))
            fill(c, 127, 0, 1, 30, (200, 200, 210)); fill(c, 44, 29, 84, 1, (200, 200, 210))
            for j in range(12):                           # kibble mountain
                half = (12 - j) * 3                       # wide at the bottom, a point on top
                fill(c, max(45, 86 - half), 28 - j, min(2 * half + 1, 126 - max(45, 86 - half)), 1, KIBBLE)
            for k in range(3):                            # fish leaping
                p = (t * 0.7 + k / 3) % 1
                fx = 52 + k * 24 + round(10 * p); fy = 24 - round(18 * math.sin(p * math.pi))
                oval(c, fx, fy, 3, 1, (255, 150, 60)); c.SetPixel(fx - 4, fy, 255, 150, 60)
        if int(t) % 2:
            say(c, F, "small", 2, 8, (170, 200, 255), "zzz")
    else:                                                 # please + love
        milo(c, 13, 31, l=(-10, -6), r=(9, -18 if on else -6), eyes="happy")
        luna(c, 115, 31, l=(-10, -18 if not on else -6), r=(9, -6), eyes="happy")
        for line, y, col in (("PLEASE REFILL", 10, WHITE_), ("THE CAT FOOD!", 20, YELLOW)):
            say(c, F, "small", 64 - text_width(F["small"], line) // 2, y, col, line)
        sig = "love, Milo & Luna"
        say(c, F, "tiny", 64 - text_width(F["tiny"], sig) // 2, 29, PINK, sig)
        for k, hx in enumerate((4, 20, 104, 120)):        # hearts floating over the cats
            heart(c, hx, (int(t * 4) + k * 2) % 5, PINK if k % 2 else RED)


# ---------------- sample data for --test ----------------
def sample_data():
    now = time.time()
    trains = [(now + 60, "A", "42 St"), (now + 300, "1", "Times Sq"),
              (now + 780, "A", "42 St"), (now + 840, "1", "Times Sq")]
    surf = {}
    for n, spot in enumerate(SPOTS):
        days = []
        for d in range(7):
            day = datetime.fromtimestamp(now + d * 86400, ZoneInfo(spot["tz"])).strftime("%Y-%m-%d")
            h = 0.25 + 0.55 * (1 + math.sin(d * 0.9 + n * 1.7))
            t = 8 + (d + n) % 6
            wind_from = (spot["facing"] + 180 + 150 * math.sin(d * 1.3 + n)) % 360
            periods = []
            for k in range(3):
                if "lake_fetch_km" in spot:
                    swells = [lake_waves(spot, 10 + 6 * k + 4 * d % 9, (270 + 40 * k) % 360)]
                else:
                    swells = [(h * (1 - 0.1 * k), t, spot["facing"] - 20), (0.3, 5, wind_from)]
                periods.append(rate_period(swells, 5 + 5 * k, (wind_from + 30 * k) % 360, spot))
            days.append((day, periods))
        surf[spot["key"]] = days
    return trains, surf


def sample_weather():
    base = datetime.now(ZoneInfo("America/New_York")).replace(minute=0, second=0, microsecond=0)
    pcts = [5, 5, 10, 15, 30, 55, 70, 60, 40, 20, 10, 5]
    rain = [((base.timestamp() + i * 3600), p) for i, p in enumerate(pcts)]
    rain = [(datetime.fromtimestamp(t, ZoneInfo("America/New_York")).strftime("%Y-%m-%dT%H:00"), p)
            for t, p in rain]
    return {"temp": 54.3, "code": 2, "day": True, "hi": 61, "lo": 48, "rain": rain}


def sample_scores():
    def team(abbr, score, color, alt, ball=False):
        box = team_rgb(color)
        return {"abbr": abbr, "score": str(score), "rgb": box, "ink": ink_for(box, team_rgb(alt, 0)),
                "ball": ball, "mine": True}
    return [
        {"league": "NCAAF", "teams": [team("OSU", 17, "bb0000", "666666"), team("MICH", 24, "00274c", "ffcb05", True)],
         "period": "Q3", "clock": "8:41", "note": "2nd & 7"},
        {"league": "NBA", "teams": [team("BOS", 91, "007a33", "ffffff"), team("NY", 98, "006bb6", "f58426")],
         "period": "Q4", "clock": "3:12", "note": ""},
        {"league": "NFL", "teams": [team("DET", 21, "0076b6", "b0b7bc", True), team("GB", 14, "203731", "ffb612")],
         "period": "Q2", "clock": "1:55", "note": "1st & 10"},
        {"league": "NCAAB", "teams": [team("MICH", 38, "00274c", "ffcb05"), team("MSU", 35, "18453b", "ffffff")],
         "period": "HALF", "clock": "", "note": ""},
        {"league": "NFL", "teams": [team("SF", 10, "aa0000", "b3995d"), team("SEA", 20, "002a5c", "69be28")],
         "period": "Q4", "clock": "6:30", "note": "3rd & 4"},
        {"league": "NBA", "teams": [team("BKN", 77, "000000", "ffffff"), team("MIA", 80, "98002e", "f9a01b")],
         "period": "Q3", "clock": "0:48", "note": ""},
        {"league": "PREM", "teams": [team("CHE", 2, "034694", "ffffff"), team("ARS", 1, "ef0107", "ffffff")],
         "period": "2H", "clock": "67'", "note": ""},
        {"league": "UCL", "teams": [team("BAY", 3, "dc052d", "ffffff"), team("PSG", 3, "004170", "da291c")],
         "period": "2H", "clock": "88'", "note": ""},
        {"league": "LALIGA", "teams": [team("BAR", 1, "a50044", "edbb00"), team("RMA", 0, "ffffff", "00529f")],
         "period": "HT", "clock": "", "note": ""},
    ]


def sample_recap():
    games = sample_scores()
    # (game, which side is mine, was it a home game, day)
    picks = [(games[0], 1, True, "Sat"), (games[1], 1, True, "Mon"), (games[5], 0, False, "Tue"),
             (games[7], 0, True, "Wed"), (games[6], 0, True, "Sat"), (games[8], 0, True, "Sat"),
             (games[2], 0, False, "Sun")]
    out = []
    for g, my_index, home, day in picks:
        me = g["teams"][my_index]; them = g["teams"][1 - my_index]
        a, b = int(me["score"]), int(them["score"])
        out.append({"league": g["league"], "me": me, "them": them, "home": home,
                    "result": "W" if a > b else "L" if a < b else "D", "day": day})
    return out


def sample_report():
    today = datetime.now(NY).date()
    days = []
    for d in range(7):
        ft = [2.4, 3.1, 1.6, 0.8, 4.2, 5.5, 2.0][d]
        periods = [{"ft": ft * f, "rating": r, "wind": w, "wind_from": 330, "period": 9 + d % 3, "dir": 150}
                   for f, r, w in ((0.9, min(5, 2 + d % 3), "off"), (1.0, min(5, 3 + d % 2), "cross"), (0.8, 2, "on"))]
        days.append(((today + timedelta(days=d)).isoformat(), periods))
    return {"days": days, "water": 57}


def sample_daily():
    return {"date": datetime.now(NY).date().isoformat(),
            "word": ("petrichor", "noun", "the pleasant, earthy smell that comes after rain falls on dry ground"),
            "history": ("1886", "The Statue of Liberty is dedicated in New York Harbor by President Grover Cleveland."),
            "quote": ("It does not matter how slowly you go as long as you do not stop.", "Confucius")}


def sample_prayers():
    """Fake times with Asr 12 minutes from now, so the screen shows during --test."""
    base = time.time() + 12 * 60
    offsets = {"Fajr": -9.8, "Dhuhr": -3.4, "Asr": 0, "Maghrib": 1.7, "Isha": 3.1}   # hours from Asr
    return [(n, base + offsets[n] * 3600) for n in PRAYER_NAMES]


# ---------------- main ----------------
def make_matrix():
    opts = RGBMatrixOptions()
    opts.rows, opts.cols, opts.chain_length = 32, 64, PANELS
    mapper = ["U-mapper"] if PANELS == 4 else []
    if FLIP:
        mapper.append("Rotate:180")
    opts.pixel_mapper_config = ";".join(mapper)
    opts.hardware_mapping = "adafruit-hat"
    opts.gpio_slowdown = GPIO_SLOWDOWN
    opts.brightness = BRIGHTNESS
    opts.drop_privileges = False
    opts.disable_hardware_pulsing = True   # needed with the Convenience install (sound left on)
    if PANEL_TYPE:
        opts.panel_type = PANEL_TYPE
    return RGBMatrix(options=opts)


def load_fonts():
    fonts = {}
    for key, name in (("big", "6x10"), ("small", "5x7"), ("tiny", "4x6"), ("huge", "9x15B")):
        fonts[key] = graphics.Font()
        fonts[key].LoadFont(HOME + name + ".bdf")
    return fonts


def screen_seconds(name, sec):
    if name == "scores":                # each live game gets its own turn
        return sec * max(1, len(live_games()))
    if sec is None:                     # trains: one turn per stop
        return ROTATE_SECONDS * len(dict.fromkeys(label for _, _, label in STOPS))
    return sec


def screen_on(name, now):
    """Some screens only join the rotation at certain times."""
    if name == "prayer":
        return prayer_now(now) is not None
    if name == "scores":
        return bool(live_games())
    return True


def current_screen(now):
    """Returns (screen name, seconds since that screen came up)."""
    plan = [(name, screen_seconds(name, sec)) for name, sec in SCREENS if screen_on(name, now)]
    t = now % sum(sec for _, sec in plan)
    for name, sec in plan:
        if t < sec:
            return name, t
        t -= sec
    return plan[0][0], 0


def draw_screen(canvas, fonts, now):
    name, into = current_screen(now)
    if name == "trains":
        draw_trains(canvas, fonts, now, into)
    elif name == "weather":
        draw_weather(canvas, fonts, now)
    elif name == "clock":
        draw_clock(canvas, fonts, now)
    elif name == "prayer":
        draw_prayer(canvas, fonts, now)
    elif name == "scores":
        draw_scores(canvas, fonts, now, into)
    elif HEIGHT < 64:
        graphics.DrawText(canvas, fonts["big"], 2, 12, graphics.Color(120, 120, 120), "Surf needs 4 panels")
    elif name == "spots":
        draw_spots(canvas, fonts, now)
    else:                                   # "surf" or "surf:<key>"
        draw_surf(canvas, fonts, now, spot_by_key(name.partition(":")[2]))


def sound_test():
    global QUIET_HOURS
    QUIET_HOURS = (0, 0)
    make_sounds(HOME + "sounds/")
    threading.Thread(target=audio_worker, daemon=True).start()
    print("Making the voice lines (this takes a minute the first time)...", flush=True)
    tests = [[("file", "chime")],
             [("file", "alert_jingle"), ("say", f"Ten minutes left for {say_prayer('Asr')}.")],
             [("file", "ballgame"), ("say", "Game time! The Knicks are starting.")],
             [("say", "Touchdown, Lions!")],
             [("file", "chime"), ("say", "Final score. The Knicks win, 112 to 104.")],
             [("file", "meow"), ("milo", MILO_REFILL), ("file", "meow")],
             [("file", "soft_chime"), ("say", briefing_text())]]
    for steps in tests:
        speak(*steps)
    _audio_q.join()


def main():
    if "--sounds" in sys.argv:
        sound_test()
        return
    fonts = load_fonts()
    matrix = make_matrix()
    canvas = matrix.CreateFrameCanvas()
    names = {name.partition(":")[0] for name, _ in SCREENS}
    wants_surf = bool(names & {"surf", "spots"})
    if wants_surf:
        threading.Thread(target=serve_map, daemon=True).start()
    for flag, demo in (("cats", "cats"), ("recap", "recap"), ("milo", "milo"), ("clock", "clock"),
                       ("daily", "daily"), ("surf", "surf"), ("holidays", "holiday"), ("alert", "prayer_alert"), ("food", "food")):
        if "--" + flag in sys.argv:
            state["demo"], state["demo_start"] = demo, time.time()
    if "--surf" in sys.argv:
        state["report"] = sample_report()
    if "--recap" in sys.argv:
        state["recap"] = sample_recap()
    if "--daily" in sys.argv:
        state["daily"] = sample_daily()
    if "--test" in sys.argv:
        state["trains"], state["surf"] = sample_data()
        state["weather"] = sample_weather()
        state["prayers"] = sample_prayers()
        state["scores"], state["scores_ok"] = sample_scores(), time.time()
        state["daily"] = sample_daily()
        state["report"] = sample_report()
        state["trains_ok"] = state["surf_ok"] = state["weather_ok"] = time.time()
    else:
        if "trains" in names:
            threading.Thread(target=poll_trains, daemon=True).start()
        if wants_surf:
            threading.Thread(target=poll_surf, daemon=True).start()
        if "weather" in names:
            threading.Thread(target=poll_weather, daemon=True).start()
        if "prayer" in names:
            threading.Thread(target=poll_prayers, daemon=True).start()
        if "scores" in names:
            threading.Thread(target=poll_scores, daemon=True).start()
            threading.Thread(target=poll_recap, daemon=True).start()
        threading.Thread(target=poll_daily, daemon=True).start()
        if SURF_REPORT_TIMES:
            threading.Thread(target=poll_report, daemon=True).start()
        if WATCHDOG_WIFI:
            threading.Thread(target=watch_wifi, daemon=True).start()
        if SOUND:
            threading.Thread(target=watch_sounds, daemon=True).start()
    last_show = None
    while True:
        now = time.time()
        hour = time.localtime(now).tm_hour
        night = hour >= NIGHT_START or hour < NIGHT_END
        matrix.brightness = NIGHT_BRIGHTNESS if night else BRIGHTNESS
        canvas.Clear()
        show = current_show(now, fonts)
        key = (show[0], round(now - show[1])) if show else None
        if show and key != last_show:          # a show just started
            if show[0] == "food" and show[1] < 2:
                speak(("file", "meow"), ("milo", MILO_REFILL), ("file", "meow"))
        last_show = key if show else None
        if show:                              # a takeover (cats, Milo, clock, recap, daily cards)
            draw_show(canvas, fonts, now, show)
            canvas = matrix.SwapOnVSync(canvas)
            time.sleep(0.04)
            continue
        draw_screen(canvas, fonts, now)
        canvas = matrix.SwapOnVSync(canvas)
        time.sleep(1 - now % 1)               # tick on the second so the show starts on time


if __name__ == "__main__":
    main()
