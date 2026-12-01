import sys, time
src = open(sys.argv[5]).read().split("def screens():")[0]
sys.argv[4] = sys.argv[6]; exec(src)
from PIL import Image, ImageDraw
def frame_img(c, S=4):
    img = Image.new("RGB", (W * S + 16, H * S + 16), (10, 11, 13)); d = ImageDraw.Draw(img)
    for y in range(H):
        for x in range(W):
            col = c.px.get((x, y), (26, 29, 34)); cx, cy = 8 + x * S + 2, 8 + y * S + 2
            d.ellipse((cx - 1.6, cy - 1.6, cx + 1.6, cy + 1.6), fill=col)
    return img
def gif(name, frames, ms):
    frames[0].save(f"{sys.argv[4]}/{name}.gif", save_all=True, append_images=frames[1:], duration=ms, loop=0, optimize=True)
sign.state["weather"] = sign.sample_weather(); sign.state["daily"] = sign.sample_daily(); sign.state["report"] = sign.sample_report()
fr = []
for i in range(30, len(sign.MILO_ACTS)):
    for k in range(6):
        c = Canvas(); sign.draw_milo_act(c, F, i, k / 6 * 2.0); fr.append(frame_img(c))
    for k in range(30):
        c = Canvas(); sign.draw_milo_act(c, F, i, sign.MILO_TITLE + 3 + k / 8); fr.append(frame_img(c))
gif("milo50", fr, 125); print("milo50", len(fr))
fr = []
t = 0
while t < sign.report_length():
    c = Canvas(); sign.draw_report(c, F, t); fr.append(frame_img(c)); t += 0.125
gif("surf", fr, 125)
fr = []
for n, icon in sign.DEMO_HOLIDAYS:
    for k in range(20):
        c = Canvas(); sign.draw_holiday_card(c, F, 0.5 + k / 8, n, icon); fr.append(frame_img(c))
gif("holidays", fr, 125)
fr = []; now = time.time()
for k in range(60):
    c = Canvas(); sign.draw_prayer_alert(c, F, now + k / 4, k / 4, ("Asr", now + 600)); fr.append(frame_img(c))
gif("alert", fr, 250)
fr = []
cards = sign.daily_cards(F); L = cards[0][1] + cards[1][1]
t = 0
while t < L:
    c = Canvas(); sign.draw_daily(c, F, t); fr.append(frame_img(c)); t += 0.2
gif("daily2", fr, 200)
