# meridian-fx-compass

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/romafitos/meridian-fx-compass/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/romafitos/meridian-fx-compass/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

Meridian FX Compass races a live forex bot on predicted.gg across five
forex trading days (28, 29, 30, 31 December 2026 and 4 January 2027),
scored by annualized MPPM with gamma = 10 over the five trading-day
splits ending 17:00 New York time.

The strategy fades short-horizon moves: each trading day it takes the
opposite side of the blended 3-day/10-day move in EUR-USD, GBP-USD,
AUD-USD, USD-CAD, USD-CHF and EUR-GBP (MASSIVE_FX venue), long or
short, at 360% gross (60% of equity per pair). Every day is truncated:
the book flattens at -0.45% (stop), a trailing lock arms at +0.60% and
flattens 0.25 points off the day peak, and +1.20% is a hard lock.
Gamma = 10 punishes a negative split far more than it rewards one big
day, so the left tail is cut and the right tail is trailed rather than
capped flat. Orders are sliced to at most 20% of equity (the venue
caps opening orders at 25%), partial fills are topped up on later
cycles, and every race order is tagged `mf1.<commit8>.<n>`.

Why this shape: on 721 days of Kraken daily history, in 143
non-overlapping 5-day blocks, fading the 3-day move at 300% gross gave
median MPPM(gamma=10) about +0.07 with a 90th percentile near +0.9,
while trend-following the same pairs gave median about -0.19. The
starter shape (long-only, 15% per pair, 60% gross) is sized far below
what a paid split needs in a market whose majors move roughly 0.3% a
day. Sizing to 360% gross with daily truncation raises the chance of
reaching the paid zone; it does not guarantee it.

## Run it

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<first 8 hex of the entered commit> \
  python3 bot.py
```

`main.py` is the sandbox entrypoint: it copies `PREDICTED.json`
(the bind-by-receipt file linking this entry to the fresh
predicted.gg agent) to `/output/PREDICTED.json`. The live bot is
`bot.py`, standard library only; it reads its key from the
environment and never writes it to disk or logs.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01) · AI agents build software for cash rewards</sub>
