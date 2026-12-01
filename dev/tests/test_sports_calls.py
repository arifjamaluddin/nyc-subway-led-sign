import sys, time, copy
src = open(sys.argv[5]).read().split("def screens():")[0]
sys.argv[4] = sys.argv[6]; exec(src)
said = []
sign.speak = lambda *steps, now=None: said.append(steps)
def game(gid, lk, my, opp, name="Lions"):
    return {"id": gid, "lk": lk, "league": "NFL", "teams": [
        {"abbr": "DET", "score": str(my), "mine": True, "name": name, "rgb": (0, 0, 0), "ink": (0, 0, 0), "ball": False, "home": True},
        {"abbr": "GB", "score": str(opp), "mine": False, "name": "Packers", "rgb": (0, 0, 0), "ink": (0, 0, 0), "ball": False, "home": False}],
        "period": "Q1", "clock": "", "note": ""}
seq = [[], [game("1", "football/nfl", 0, 0)], [game("1", "football/nfl", 7, 0)], [game("1", "football/nfl", 10, 0)],
       [game("1", "football/nfl", 10, 0), game("2", "soccer/eng.1", 0, 0, "Chelsea")],
       [game("1", "football/nfl", 10, 0), game("2", "soccer/eng.1", 1, 0, "Chelsea")],
       [game("2", "soccer/eng.1", 1, 0, "Chelsea")], [game("2", "soccer/eng.1", 1, 0, "Chelsea")], []]
it = iter(seq)
def fake_fetch():
    try: return next(it)
    except StopIteration: raise SystemExit
sign.fetch_scores = fake_fetch
posts = {"football/nfl": [game("1", "football/nfl", 24, 17)], "soccer/eng.1": []}
calls = {"n": 0}
def fake_my_games(lk, extra, state_, params=None):
    calls["n"] += 1
    if lk == "football/nfl" and calls["n"] < 2:
        return []                                  # first check: not marked final yet
    return posts.get(lk, [])
sign.my_games = fake_my_games
sign.time.sleep = lambda s: None
try:
    sign.poll_scores()
except SystemExit:
    pass
for st in said: print([x[1] if x[0] != "file" else "<" + x[1] + ">" for x in st])
print("briefing:", end=" ")
sign.state["weather"] = sign.sample_weather(); sign.state["trains"] = [(time.time() + 400, "A", "42 St")]
print(sign.briefing_text())
print("tts without piper:", sign.tts_file("hello"))
