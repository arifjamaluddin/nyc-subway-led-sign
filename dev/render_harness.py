"""Render 128x32 LED mock-ups for 20 data-source ideas, using the sign's own fonts."""
import math, os, sys, time
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
import sign
from rgbmatrix import graphics
from PIL import Image, ImageDraw

OUT = sys.argv[4]
os.makedirs(OUT, exist_ok=True)
sign.HOME = sys.argv[3]
F = sign.load_fonts()
G = graphics
W, H = 128, 32


class Canvas:
    def __init__(s): s.px = {}
    def SetPixel(s, x, y, r, g, b):
        if 0 <= x < W and 0 <= y < H:
            s.px[(x, y)] = (int(r), int(g), int(b))


def C(r, g, b): return G.Color(r, g, b)
WHITE, DIM, GREY = C(235, 235, 235), C(150, 160, 175), C(100, 105, 115)
AMBER, GREEN, RED, BLUE = C(255, 170, 0), C(60, 200, 90), C(235, 60, 45), C(80, 150, 255)


def text(c, font, x, y, col, s): return G.DrawText(c, F[font], x, y, col, s)
def tw(font, s): return sign.text_width(F[font], s)
def rtext(c, font, xr, y, col, s): text(c, font, xr - tw(font, s), y, col, s)
fill, disc = sign.fill, sign.disc


def line(c, x0, y0, x1, y1, rgb):
    n = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(n + 1):
        c.SetPixel(round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n), *rgb)


def save(c, name):
    S = 6
    img = Image.new("RGB", (W * S + 24, H * S + 24), (10, 11, 13))
    d = ImageDraw.Draw(img)
    for y in range(H):
        for x in range(W):
            col = c.px.get((x, y), (26, 29, 34))
            cx, cy = 12 + x * S + 3, 12 + y * S + 3
            d.ellipse((cx - 2.3, cy - 2.3, cx + 2.3, cy + 2.3), fill=col)
    img.save(f"{OUT}/{name}.png", optimize=True)


def sparkline(c, x, y, w, h, vals, rgb):
    lo, hi = min(vals), max(vals)
    pts = [(x + round(i * (w - 1) / (len(vals) - 1)), y + h - 1 - round((v - lo) / (hi - lo or 1) * (h - 1)))
           for i, v in enumerate(vals)]
    for (a, b), (p, q) in zip(pts, pts[1:]):
        line(c, a, b, p, q, rgb)
    dim = tuple(v // 4 for v in rgb)
    for px, py in pts:
        for yy in range(py + 1, y + h):
            if (px, yy) not in c.px:
                c.SetPixel(px, yy, *dim)


def screens():
    # 1 weather now (the real screen)
    c = Canvas(); sign.state["weather"] = sign.sample_weather(); sign.draw_weather(c, F, time.time()); yield "weather", c

    # 2 rain soon: next 2 hours in 15-min steps
    c = Canvas()
    sign.draw_weather_icon(c, 1, 0, "rain")
    text(c, "big", 27, 11, BLUE, "Rain in 25 min")
    vals = [0, 0, 20, 55, 80, 90, 70, 40]
    for i, v in enumerate(vals):
        h = max(1, round(v / 100 * 9))
        fill(c, 27 + i * 12, 31 - h, 10, h, (60, 140, 255) if v >= 50 else (35, 70, 140) if v else (40, 45, 55))
    text(c, "tiny", 27, 21, DIM, "now")
    rtext(c, "tiny", 127, 21, DIM, "+2h")
    yield "rain-soon", c

    # 3 air quality
    c = Canvas()
    text(c, "small", 1, 8, DIM, "AIR QUALITY")
    text(c, "huge", 1, 25, GREEN, "42")
    text(c, "big", 24, 24, GREEN, "Good")
    stops = [(60, 200, 90), (245, 205, 20), (255, 140, 0), (230, 60, 40), (150, 60, 160)]
    for i, rgb in enumerate(stops):
        fill(c, 70 + i * 11, 16, 10, 4, rgb)
    for dy in range(3):
        fill(c, 73 - dy, 21 + dy, 1 + dy * 2, 1, (235, 235, 235))
    rtext(c, "tiny", 127, 8, DIM, "PM2.5 8")
    yield "air-quality", c

    # 4 sunrise / sunset arc
    c = Canvas()
    for i in range(0, 61):
        a = math.pi * i / 60
        c.SetPixel(round(34 - 30 * math.cos(a)), round(28 - 22 * math.sin(a)), 90, 80, 50)
    fill(c, 2, 28, 64, 1, (70, 75, 85))
    a = math.pi * 0.62
    disc(c, round(34 - 30 * math.cos(a)), round(28 - 22 * math.sin(a)), 3, (255, 190, 30))
    text(c, "small", 72, 9, AMBER, "Up 7:21a")
    text(c, "small", 72, 19, C(255, 120, 60), "Dn 5:52p")
    text(c, "tiny", 72, 29, DIM, "10h31m sun")
    yield "sun", c

    # 5 weather alert banner
    c = Canvas()
    fill(c, 0, 0, 128, 13, (200, 90, 0))
    text(c, "big", 3, 10, C(20, 10, 0), "WIND ADVISORY")
    text(c, "small", 2, 22, WHITE, "Gusts to 45 mph")
    text(c, "tiny", 2, 30, DIM, "until Thu 6pm")
    yield "weather-alert", c

    # 6 tides
    c = Canvas()
    for x in range(0, 128):
        y = 20 + round(6 * math.sin((x - 10) / 128 * 2 * math.pi * 1.6))
        c.SetPixel(x, y, 60, 140, 255)
        for yy in range(y + 1, 32):
            c.SetPixel(x, yy, 12, 30, 60)
    fill(c, 38, 9, 1, 23, (235, 235, 235))
    text(c, "tiny", 1, 6, DIM, "TIDE")
    text(c, "small", 20, 7, WHITE, "High 4:12p")
    rtext(c, "tiny", 127, 6, DIM, "Low 10:30p")
    yield "tides", c

    # 7 live buoy
    c = Canvas()
    text(c, "tiny", 1, 6, DIM, "BUOY 44065 NOW")
    text(c, "huge", 1, 21, C(130, 180, 255), "3.6")
    text(c, "small", 30, 20, C(130, 180, 255), "ft")
    text(c, "small", 44, 13, WHITE, "9s SE")
    text(c, "small", 44, 21, DIM, "swell")
    rtext(c, "small", 127, 13, WHITE, "58°")
    rtext(c, "tiny", 127, 21, DIM, "water")
    for x in range(128):
        y = 28 + round(2 * math.sin(x / 5))
        c.SetPixel(x, y, 40, 90, 170)
    yield "buoy", c

    # 8 citi bike
    c = Canvas()
    disc(c, 5, 20, 4, (0, 120, 200)); disc(c, 5, 20, 2, (0, 0, 0))
    disc(c, 19, 20, 4, (0, 120, 200)); disc(c, 19, 20, 2, (0, 0, 0))
    line(c, 5, 20, 10, 12, (0, 150, 230)); line(c, 10, 12, 19, 20, (0, 150, 230)); line(c, 10, 12, 16, 12, (0, 150, 230))
    line(c, 12, 20, 16, 12, (0, 150, 230)); line(c, 5, 20, 12, 20, (0, 150, 230))
    text(c, "small", 28, 8, DIM, "Times Sq")
    text(c, "big", 28, 20, WHITE, "7")
    text(c, "tiny", 36, 19, DIM, "bikes")
    text(c, "big", 60, 20, AMBER, "3")
    text(c, "tiny", 68, 19, DIM, "ebike")
    text(c, "big", 96, 20, GREEN, "12")
    text(c, "tiny", 109, 19, DIM, "dock")
    text(c, "tiny", 28, 30, GREY, "updated 1 min ago")
    yield "citi-bike", c

    # 9 bus
    c = Canvas()
    for i, (dest, mins) in enumerate((("Bx7 Riverdale", "3 min"), ("Bx7 Riverdale", "11 min"))):
        y = i * 16
        fill(c, 1, y + 2, 20, 12, (0, 57, 166))
        text(c, "tiny", 3, y + 11, WHITE, "Bx7")
        text(c, "big", 24, y + 12, WHITE, dest[4:])
        rtext(c, "big", 127, y + 12, AMBER, mins)
    yield "bus", c

    # 10 subway status
    c = Canvas()
    text(c, "tiny", 1, 6, DIM, "SUBWAY STATUS")
    for i, (r, ok) in enumerate((("A", 1), ("C", 1), ("E", 0), ("1", 1), ("2", 1), ("3", 2), ("4", 1), ("7", 1))):
        x = 1 + i * 16
        sign.draw_bullet(c, F["small"], x, 9, r)
        col = [(230, 60, 40), (60, 200, 90), (245, 205, 20)][ok]
        fill(c, x + 4, 25, 5, 3, col)
    rtext(c, "tiny", 127, 6, C(230, 90, 60), "E delays")
    yield "subway-status", c

    # 11 ferry
    c = Canvas()
    fill(c, 1, 2, 22, 12, (0, 150, 170))
    text(c, "tiny", 4, 11, WHITE, "RW")
    text(c, "big", 26, 12, WHITE, "Wall St")
    rtext(c, "big", 127, 12, AMBER, "8:15a")
    text(c, "small", 26, 24, DIM, "to Rockaway")
    rtext(c, "small", 127, 24, DIM, "~55 min")
    yield "ferry", c

    # 12 planes overhead
    c = Canvas()
    plane = ["......#.....", ".....##.....", "#....###....", "##########..", "############", "##########..",
             "#....###....", ".....##.....", "......#....."]
    for y, row in enumerate(plane):
        for x, ch in enumerate(row):
            if ch == "#":
                c.SetPixel(2 + x, 5 + y, 220, 220, 230)
    text(c, "big", 18, 12, WHITE, "DL 1452")
    rtext(c, "small", 127, 11, DIM, "3,200 ft")
    text(c, "small", 2, 24, AMBER, "LGA")
    line(c, 20, 21, 34, 21, (120, 130, 140)); c.SetPixel(33, 20, 120, 130, 140); c.SetPixel(33, 22, 120, 130, 140)
    text(c, "small", 38, 24, AMBER, "ATL")
    rtext(c, "tiny", 127, 30, GREY, "A321 · 2 mi away")
    yield "planes", c

    # 13 ISS
    c = Canvas()
    land = [(8, 6, 22, 14), (14, 15, 8, 9), (44, 4, 30, 9), (50, 13, 12, 10), (70, 6, 30, 10), (96, 18, 12, 6)]
    for x, y, w, h in land:
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                if (xx + yy) % 2 == 0:
                    c.SetPixel(xx, yy, 40, 90, 60)
    for x in range(0, 128):
        y = 16 + round(10 * math.sin((x - 20) / 128 * 2 * math.pi))
        if x % 3 == 0:
            c.SetPixel(x, y, 90, 90, 110)
    disc(c, 84, 22, 2, (255, 255, 255))
    fill(c, 80, 22, 9, 1, (120, 160, 255))
    text(c, "tiny", 1, 31, WHITE, "ISS over Pacific")
    rtext(c, "tiny", 127, 31, DIM, "17,500 mph")
    yield "iss", c

    # 14 rocket launch countdown
    c = Canvas()
    fill(c, 5, 4, 3, 16, (230, 230, 235)); fill(c, 6, 2, 1, 2, (230, 230, 235))
    fill(c, 3, 16, 2, 4, (200, 60, 50)); fill(c, 8, 16, 2, 4, (200, 60, 50))
    for i, rgb in enumerate(((255, 200, 40), (255, 140, 0), (230, 60, 40))):
        fill(c, 5, 21 + i * 2, 3, 2, rgb)
    text(c, "small", 15, 8, DIM, "FALCON 9 · STARLINK")
    text(c, "huge", 15, 25, WHITE, "2d 04:13")
    yield "launch", c

    # 15 baseball live
    c = Canvas()
    text(c, "big", 1, 12, WHITE, "NYY")
    rtext(c, "big", 46, 12, AMBER, "4")
    text(c, "big", 1, 27, DIM, "BOS")
    rtext(c, "big", 46, 27, DIM, "2")
    for dx, dy, on in ((70, 6, 1), (63, 13, 0), (77, 13, 1)):
        for i in range(-3, 4):
            w = 3 - abs(i)
            fill(c, dx - w, dy + i, 2 * w + 1, 1, (245, 205, 20) if on else (60, 65, 75))
    text(c, "small", 88, 12, WHITE, "Top 7")
    for i, on in enumerate((1, 1, 0)):
        disc(c, 90 + i * 8, 22, 2, (230, 60, 40) if on else (60, 65, 75))
    text(c, "tiny", 60, 30, GREY, "2-1 count")
    yield "baseball", c

    # 16 basketball
    c = Canvas()
    disc(c, 8, 16, 7, (230, 110, 30))
    line(c, 1, 16, 15, 16, (60, 25, 0)); line(c, 8, 9, 8, 23, (60, 25, 0))
    text(c, "big", 20, 12, WHITE, "NYK 98")
    text(c, "big", 20, 27, DIM, "BKN 91")
    rtext(c, "big", 127, 12, AMBER, "Q4")
    rtext(c, "big", 127, 27, AMBER, "3:12")
    yield "basketball", c

    # 17 stock
    c = Canvas()
    text(c, "big", 1, 10, WHITE, "AMZN")
    rtext(c, "big", 127, 10, WHITE, "231.45")
    text(c, "small", 1, 20, GREEN, "+2.76 +1.2%")
    vals = [226, 227, 226.5, 228, 229, 228.4, 229.5, 230.2, 229.8, 231, 230.6, 231.4]
    sparkline(c, 62, 14, 66, 18, vals, (60, 200, 90))
    yield "stock", c

    # 18 bitcoin
    c = Canvas()
    disc(c, 7, 9, 6, (247, 147, 26))
    text(c, "small", 5, 13, C(40, 20, 0), "B")
    text(c, "big", 17, 12, WHITE, "$68,410")
    text(c, "small", 1, 24, RED, "-0.8%")
    text(c, "tiny", 1, 31, GREY, "24h")
    vals = [69.1, 69.4, 69.0, 68.7, 68.9, 68.5, 68.6, 68.2, 68.3, 68.4]
    sparkline(c, 62, 4, 66, 26, vals, (235, 70, 55))
    yield "bitcoin", c

    # 19 github contribution graph
    c = Canvas()
    text(c, "tiny", 1, 6, DIM, "GITHUB · 312 THIS YEAR")
    shades = [(22, 27, 34), (14, 68, 41), (0, 109, 50), (38, 166, 65), (57, 211, 83)]
    import random
    rnd = random.Random(7)
    for wk in range(42):
        busy = 0.35 + 0.5 * abs(math.sin(wk / 6))
        for d in range(7):
            v = rnd.random() * (0.6 if d in (0, 6) else 1.0) * (0.6 + busy)
            lvl = 0 if v < 0.35 else 1 if v < 0.6 else 2 if v < 0.8 else 3 if v < 0.95 else 4
            fill(c, 1 + wk * 3, 9 + d * 3, 2, 2, shades[lvl])
    yield "github", c

    # 20 now playing
    c = Canvas()
    for y in range(32):
        for x in range(32):
            r = int(40 + 180 * (x / 31)); g = int(30 + 60 * (y / 31)); b = int(140 - 80 * (x / 31))
            if (x - 16) ** 2 + (y - 16) ** 2 < 60:
                r, g, b = 250, 220, 120
            c.SetPixel(x, y, r, g, b)
    text(c, "big", 36, 11, WHITE, "Song Title")
    text(c, "small", 36, 21, DIM, "Artist Name")
    fill(c, 36, 28, 90, 1, (60, 65, 75)); fill(c, 36, 28, 52, 1, (30, 215, 96))
    yield "now-playing", c


for name, canvas in screens():
    save(canvas, name)
    print(name)
