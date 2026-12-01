# Preview and test kit

These draw the sign's screens on a normal computer, with no Pi or LED panels. They need
Python 3, Pillow and requests (`pip install pillow requests`).

- `fake/rgbmatrix.py` stands in for the Pi's LED library and records pixels.
- `fonts/` has the same BDF fonts the Pi uses.
- `render_harness.py` provides `Canvas`, `save()` (an LED-dot PNG), and helpers.

Each test is run with the same six arguments:
```
cd dev
python3 -I tests/test_rotation.py "$PWD/fake" "$PWD/.." "$PWD/fonts/" x "$PWD/render_harness.py" "$PWD/out"
```
- argument 1: the fake LED library
- argument 2: the folder that holds `sign.py`
- argument 3: the fonts folder
- argument 5: the harness
- argument 6: the output folder (make it first: `mkdir -p out`)

Set `TZ=America/New_York` to match the Pi.

What each test covers:
- `test_rotation.py`: every normal screen draws without errors.
- `test_food_show.py`: the Sunday cat food cartoon draws without errors.
- `test_sports_calls.py`: simulates a game day and prints what the speaker would say.
- `test_sound_schedule.py`: simulates a day of timed sounds.
- `test_holidays_surf_alerts.py`: holidays, the surf report, the prayer alert and the schedule.
- `make_preview_gifs.py`: makes animated previews.

Always render a preview and run `test_rotation.py` before deploying a new `sign.py`.
