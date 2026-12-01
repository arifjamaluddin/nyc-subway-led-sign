import sys, time
src = open(sys.argv[5]).read().split("def screens():")[0]
sys.argv[4] = sys.argv[6]; exec(src)
now = time.time()
sign.state["demo"], sign.state["demo_start"] = "food", now
for t in range(0, 1250):
    c = Canvas(); sh = sign.current_show(now + t / 10, F); sign.draw_show(c, F, now + t / 10, sh)
print("food ok")
