import sys, time
src = open(sys.argv[5]).read().split("def screens():")[0]
sys.argv[4] = sys.argv[6]; exec(src)
sign.state["trains"], sign.state["surf"] = sign.sample_data()
sign.state["weather"] = sign.sample_weather(); sign.state["prayers"] = sign.sample_prayers()
sign.state["scores"], sign.state["scores_ok"] = sign.sample_scores(), time.time()
sign.state["trains_ok"] = sign.state["weather_ok"] = time.time()
sign.state["recap"] = sign.sample_recap()
now = time.time(); seen = set()
for t in range(0, 400):
    c = Canvas(); sign.draw_screen(c, F, now + t); seen.add(sign.current_screen(now + t)[0])
for t in range(0, 460):
    c = Canvas(); sign.draw_munch(c, F, t / 10)
    c = Canvas(); sign.draw_recap(c, F, t / 10)
print("screens drawn without errors:", sorted(seen))
