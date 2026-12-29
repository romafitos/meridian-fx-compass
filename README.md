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
short, concentrated in the four strongest |signal|/vol pairs at 480%
gross (120% of equity per pair). The day flattens at -1.00% (tail
insurance only) and a trailing lock arms at +0.60% and flattens 0.25
points off the day peak; there is no hard lock, because the upside
tail is what a Top-25 finish needs. Orders are sliced to at most 20% of equity (the venue
caps opening orders at 25%), partial fills are topped up on later
cycles, and every race order is tagged `mf1.<commit8>.<n>`.

Why this shape: on 721 days of Kraken daily history, in 142
non-overlapping 5-day blocks plus a Brownian-bridge intraday
sensitivity, the original six-pair 360% book with a -0.45% stop and
+1.20% hard lock gave P(MPPM > 0.4) about 0.26; concentrating in the
top-4 pairs at 480% gross, dropping the hard lock and widening the
stop to -1.00% raised it to about 0.42, and P(MPPM > 1.0) from 0.06
to 0.22. The tight stop whipsawed on 39% of days intraday and the
hard lock cut exactly the tail the paid zone requires. It raises the
chance of reaching the paid zone; it does not guarantee it.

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
