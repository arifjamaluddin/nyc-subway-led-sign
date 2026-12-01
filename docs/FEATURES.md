# What the board shows (v9)

All settings are near the top of `pi/sign.py`.

## Normal rotation (`BOARDS["mta"]["screens"]`)
1. **Trains,** 40 s. A downtown at 42 St, then 1 downtown at Times Sq: 2 trains each, alternating every `ROTATE_SECONDS = 20`.
2. **Clock,** 10 s. Seven-segment digits whose colors drift through the day (`CLOCK_SKY`), plus the date, temperature and a sun or moon icon.
3. **Weather,** 10 s. Open-Meteo for your location (`WEATHER_LAT/LON`), in °F.
4. **Prayer,** 30 s. Only within `PRAYER_WINDOW = 30` minutes of a prayer time. The later (Hanafi) Asr.
5. **Scores,** 15 s per live game. Only while one of `MY_TEAMS` is playing:
   - Michigan football and men's basketball
   - Knicks, Nets
   - Seahawks, Lions
   - Chelsea, Bayern Munich, Barcelona (league, cups, UCL, UEL)

Night dimming runs from 11pm to 7am (brightness 50 → 15).

## Takeovers (`day_shows`): they queue one after another instead of overlapping
| Show | When | Setting |
|---|---|---|
| Prayer "10 MIN LEFT" alert | 10 minutes before each prayer's time ends (Fajr→sunrise, Dhuhr→Asr, Asr→Maghrib, Maghrib→Isha, Isha→Islamic midnight) | `PRAYER_ALERT_MINUTES` |
| Munch time: scrolling text, Milo dances, Luna sleeps and wakes grumpy saying "moowwww" | 8am, 12pm, 3pm, 6pm | `MUNCH_TIMES` |
| Milo & Luna activity: 80 cartoons, shuffled daily | :15 and :45, 7am–11pm | `MILO_MINUTES`, `MILO_HOURS` |
| Info of the day: intro, then word, history and quote, each scrolled twice | 8:15am, noon, 8pm | `DAILY_TIMES` |
| Beach 67 surf report: today, then the next 5 days | 8:30am, 6pm, 8pm | `SURF_REPORT_TIMES` |
| Holidays: about 50 a year, plus Islamic holidays and every Ramadan day, each with a graphic | 9:30am, 1:30pm, 5:30pm, 9:30pm | `HOLIDAY_TIMES`, `MY_DAYS` |
| Sunday sports recap of the week's results | Sun 9am, 12pm, 7pm | `RECAP_TIMES` |
| Sunday cat food reminder, a 2-minute cartoon | Sun 10am, 1, 4, 7, 10pm | `FOOD_TIMES` |

## Sound (USB speaker, `QUIET_HOURS = (23, 6)`)
- **Prayer chime** at each prayer time (`PRAYER_CHIME`).
- **10-minute alert:** a jingle, then Jenny saying "Ten minutes left for Asr." Prayer names are spelled for the voice in `PRONOUNCE`.
- **Game starts:** the "Take Me Out to the Ball Game" organ jingle (`GAME_JINGLE`), then Jenny: "Game time! The Knicks are starting."
- **Sports calls** (`SPORTS_CALLS`):
  - "Touchdown, Lions!" and "Field goal, Lions."
  - "Goal for Chelsea!"
  - "Final score. The Knicks win, 112 to 104." It only plays once ESPN marks the game final.
- **Sunday cat food cartoon:** a meow, then Milo (Jenny pitched up by `MILO_PITCH`) with the refill line.
- **Weekday 9am briefing** (`BRIEFING_TIME`): the weather and the next A train.
- Sounds queue so they never overlap.

## Characters
- **Milo:** a tuxedo cat (black with a white face blaze, chest and paws, and yellow-green eyes).
- **Luna:** a grey tabby (dark stripes, white muzzle, pink nose, green eyes).
- **In the code:** both are drawn by `milo(..., who="milo"|"luna")`. Luna also has a curled-up sleeping sprite (`draw_luna`).
