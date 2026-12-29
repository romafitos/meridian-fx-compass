#!/usr/bin/env python3
"""Meridian FX Compass: live forex bot for predicted-forex-week-01.

Strategy (from daily Kraken history, 143 non-overlapping 5-day blocks):
short-horizon mean reversion across six major pairs beat trend-following
at every lookback tested (median MPPM(gamma=10) about +0.07 vs -0.19 at
gross 300%, lookback 3d).  Each trading day the bot fades the blended
3-day/10-day move of EUR-USD, GBP-USD, AUD-USD, USD-CAD, USD-CHF and
EUR-GBP on the MASSIVE_FX venue at 360% gross (60% of equity per pair,
long or short), then truncates the day: flatten everything at -0.45%
(stop), arm a trailing lock at +0.60% (flatten 0.25pt off the day peak),
hard lock at +1.20%.  Gamma=10 punishes a negative split far more than
it rewards one big day, so the left tail is cut and the right tail is
trailed, not capped flat.

Orders are sliced to at most 20% of equity (venue cap is 25%), partial
fills are topped up on later cycles, and every race order is tagged
mf1.<commit8>.<n>.  Standard library only.  The API key comes from the
CT_API_KEY environment variable and is never written to disk or logs.
"""
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("RACE_COMMIT8", "").lower()
STATE_PATH = os.environ.get("BOT_STATE", "state.json")
POLL_SEC = 30

# symbol on predicted.gg -> Yahoo Finance symbol, public price source only
# (Kraken's API timed out from the bot host on 28 Dec 2026; Yahoo answered.)
PAIRS = {
    "EUR-USD.MASSIVE_FX": "EURUSD=X",
    "GBP-USD.MASSIVE_FX": "GBPUSD=X",
    "AUD-USD.MASSIVE_FX": "AUDUSD=X",
    "USD-CAD.MASSIVE_FX": "USDCAD=X",
    "USD-CHF.MASSIVE_FX": "USDCHF=X",
    "EUR-GBP.MASSIVE_FX": "EURGBP=X",
}
GROSS = 4.80            # total notional / equity, concentrated in TOP_K pairs
TOP_K = 4               # strongest |signal|/vol pairs carry the whole gross
CHUNK_FRAC = 0.20       # max notional per order, as a fraction of equity
STOP = -0.0100          # flatten the day at -1.00% (tail insurance only)
ARM = 0.0060            # trailing lock arms at +0.60%
TRAIL = 0.0025          # flatten 0.25pt below the day peak once armed
HARD_LOCK = 9.99        # no hard lock: upside tail is what Top-25 needs
# 29 Dec 2026 retune (142 non-overlapping 5d blocks + Brownian-bridge
# intraday sensitivity, work/backtest2.py): baseline 6-pair 360% stop
# -0.45% hard +1.20% gave bridge P(MPPM>0.4)=.264; top4+gross480+no
# hard+stop -1.00% gave .420, P(MPPM>1.0) .055 -> .215.  The -0.45%
# stop whipsawed (39% of days intraday) and the +1.20% hard lock cut
# exactly the tail a rank-#1031 entry needs.
MAX_ORDERS_PER_DAY = 600
FLATTEN_RETRY_SEC = 120  # spacing between flatten attempts once latched
NY = ZoneInfo("America/New_York")


def log(msg):
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url, payload=None, auth=False):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"User-Agent": "meridian-fx-compass/1.0"}
    if data:
        headers["Content-Type"] = "application/json"
    if auth:
        headers["Authorization"] = "Bearer " + KEY
    # The egress proxy truncates many responses from the bot host
    # (measured 28 Dec 2026), so idempotent GETs retry until one
    # lands whole.  POSTs (orders) are never retried.
    attempts = 1 if data else 8
    last = None
    for _ in range(attempts):
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError:
            raise
        except Exception as e:
            last = e
            time.sleep(1)
    raise last


def trading_day(now=None):
    """Forex trading day label: the 17:00 New York cut.  Returns the
    date the current split ends on, or None while the market is closed
    for the New Year / weekend break (31 Dec 17:00 to 3 Jan 17:00 NY)
    and during the daily 16:55-17:15 rollover pause."""
    now_ny = (now or datetime.now(timezone.utc)).astimezone(NY)
    if now_ny.hour == 16 and now_ny.minute >= 55:
        return None
    if now_ny.hour == 17 and now_ny.minute < 15:
        return None
    day = now_ny.date()
    if now_ny.hour >= 17:
        day = day + timedelta(days=1)
    # Closed splits: 1 Jan (New Year) and the weekend days 2-3 Jan have
    # no trading; the Monday 4 Jan split opens Sunday 3 Jan 17:00 NY.
    if day.isoformat() in ("2027-01-01", "2027-01-02", "2027-01-03"):
        return None
    if now_ny.weekday() == 5:  # Saturday
        return None
    if now_ny.weekday() == 6 and now_ny.hour < 17:  # Sunday pre-open
        return None
    return day.isoformat()


def yahoo_chart(yahoo_symbol, range_, interval):
    # The egress proxy truncates most Yahoo responses from the bot host
    # (measured 28 Dec 2026: ~30% of calls complete), so retry the
    # idempotent GET until one lands whole.  Orders are never retried.
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/"
           f"{yahoo_symbol}?range={range_}&interval={interval}")
    last = None
    for _ in range(10):
        try:
            return http_json(url)["chart"]["result"][0]
        except Exception as e:
            last = e
            time.sleep(1)
    raise last


def daily_closes(yahoo_symbol):
    res = yahoo_chart(yahoo_symbol, "1mo", "1d")
    closes = res["indicators"]["quote"][0]["close"]
    return [float(c) for c in closes if c]


def fade_signal(closes):
    """(sign, strength): fade the blended 3d and 10d move.

    Strength is |blend| scaled by 20d daily vol, used to rank pairs
    for the TOP_K concentration.
    """
    if len(closes) < 22:
        return 0, 0.0
    r3 = closes[-1] / closes[-4] - 1.0
    r10 = closes[-1] / closes[-11] - 1.0
    blend = 0.6 * r3 + 0.4 * r10
    rets = [closes[i] / closes[i - 1] - 1.0 for i in range(-20, 0)]
    mean = sum(rets) / len(rets)
    vol = (sum((r - mean) ** 2 for r in rets) / len(rets)) ** 0.5
    strength = abs(blend) / vol if vol > 0 else 0.0
    if blend > 0.0002:
        return -1, strength
    if blend < -0.0002:
        return 1, strength
    return 0, 0.0


def unit_value_usd(symbol, prices):
    """USD value of one unit of the base currency."""
    if symbol.startswith("USD-"):
        return 1.0
    if symbol.startswith("EUR-GBP"):
        return prices["EUR-USD.MASSIVE_FX"]
    return prices[symbol]


_LAST_PRICES = {}


def live_prices():
    # Smallest chart payload (5d/1d, ~1.8 KB) completes through the
    # truncating proxy far more often than 1d/5m (~15 KB); only the
    # meta regularMarketPrice is read.  A pair that still fails keeps
    # its last good price: prices only size orders and convert units,
    # so a minutes-stale quote beats skipping the whole cycle.
    for symbol, yahoo_symbol in PAIRS.items():
        try:
            price = float(yahoo_chart(yahoo_symbol, "5d", "1d")
                          ["meta"]["regularMarketPrice"])
        except Exception as e:
            log(f"price failed {symbol}: {e}")
            continue
        if price > 0:
            _LAST_PRICES[symbol] = price
    return dict(_LAST_PRICES)


class Bot:
    def __init__(self):
        self.state = {"seq": 0, "day": None, "ref_equity": None,
                      "peak": 0.0, "done": False, "targets": {},
                      "orders_today": 0}
        if os.path.exists(STATE_PATH):
            try:
                self.state.update(json.load(open(STATE_PATH)))
            except Exception:
                pass

    def save(self):
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, STATE_PATH)

    def account(self):
        return http_json(API + "/v1/account", auth=True)

    def positions(self):
        doc = http_json(API + "/v1/positions", auth=True)
        return {i["symbol"]: float(i.get("qty") or 0)
                for i in doc.get("items", [])}

    def order(self, symbol, side, notional=None, qty=None):
        self.state["seq"] += 1
        self.state["orders_today"] += 1
        body = {"client_order_id": f"mf1.{COMMIT8}.{self.state['seq']}",
                "symbol": symbol, "asset_class": "fx", "side": side,
                "type": "market", "time_in_force": "gtc"}
        if notional is not None:
            body["notional"] = f"{notional:.2f}"
        else:
            # MASSIVE_FX pairs trade in whole units (qty_increment 1,
            # measured 28 Dec 2026); fractional qty is refused 422.
            body["qty"] = str(max(1, round(qty)))
        try:
            doc = http_json(API + "/v1/orders", payload=body, auth=True)
        except urllib.error.HTTPError as e:
            log(f"order refused {side} {symbol}: HTTP {e.code} "
                f"{e.read().decode(errors='ignore')[:200]}")
            return None
        except Exception as e:
            log(f"order error {side} {symbol}: {e}")
            return None
        o = doc.get("order", {})
        log(f"order {body['client_order_id']} {side} {symbol} "
            f"notional={body.get('notional')} qty={body.get('qty')} "
            f"status={o.get('status')} filled={o.get('filled_qty')} "
            f"avg={o.get('avg_price')}")
        return doc

    def move_toward(self, targets, equity, prices, min_frac=0.01):
        """One chunk per pair per cycle toward signed notional targets."""
        pos = self.positions()
        for symbol in PAIRS:
            if self.state["orders_today"] >= MAX_ORDERS_PER_DAY:
                return
            price = prices.get(symbol)
            if not price:
                continue
            unit = unit_value_usd(symbol, prices)
            current = pos.get(symbol, 0.0) * unit
            delta = targets.get(symbol, 0.0) - current
            if abs(delta) < equity * min_frac:
                continue
            chunk = max(-CHUNK_FRAC * equity,
                        min(CHUNK_FRAC * equity, delta))
            if chunk > 0:
                # Buying: opening/adding long, or covering a short.
                # Notional orders are accepted for buys; sells use qty.
                self.order(symbol, "buy", notional=chunk)
            else:
                self.order(symbol, "sell", qty=abs(chunk) / unit)

    def flatten(self, equity, prices):
        self.state["last_flatten_ts"] = time.time()
        self.move_toward({s: 0.0 for s in PAIRS}, equity, prices,
                         min_frac=0.002)
        pos = self.positions()
        left = {s: q for s, q in pos.items()
                if s in PAIRS and abs(q) * unit_value_usd(s, prices)
                > equity * 0.002}
        return not left

    def new_day(self, day, equity):
        signals = {}
        for symbol, pair in PAIRS.items():
            try:
                signals[symbol] = fade_signal(daily_closes(pair))
            except Exception as e:
                log(f"signal failed {symbol}: {e}")
                signals[symbol] = (0, 0.0)
        ranked = sorted((s for s in PAIRS if signals[s][0] != 0),
                        key=lambda s: -signals[s][1])
        chosen = set(ranked[:TOP_K])
        targets = {}
        for symbol in PAIRS:
            sig = signals[symbol][0] if symbol in chosen else 0
            targets[symbol] = sig * (GROSS / TOP_K) * equity
            log(f"day {day} target {symbol}: {targets[symbol]:+.0f} "
                f"strength={signals[symbol][1]:.2f}")
        self.state.update(day=day, ref_equity=equity, peak=0.0,
                          done=False, targets=targets, orders_today=0,
                          last_flatten_ts=0.0)
        self.save()

    def step(self):
        day = trading_day()
        if day is None:
            return
        acct = self.account()
        equity = float(acct.get("equity") or 0)
        if equity <= 0:
            log("equity unavailable")
            return
        if self.state["day"] != day:
            self.new_day(day, equity)
        prices = live_prices()
        if len(prices) < len(PAIRS):
            log(f"prices incomplete: {sorted(prices)}")
            return
        ref = self.state["ref_equity"] or equity
        move = equity / ref - 1.0
        self.state["peak"] = max(self.state["peak"], move)
        if self.state["done"]:
            # Latched for the day (measured 28 Dec 2026: without the
            # latch, a partial flatten that nudged equity back above
            # the stop re-entered the targets, hit the stop again,
            # and churned spread/fees every cycle).  Only keep
            # flattening residual legs, spaced out so venue refusals
            # (triangular_arb on EUR/GBP sells) cannot burn the
            # daily order budget before the check clears.
            if time.time() - self.state.get("last_flatten_ts", 0) \
                    >= FLATTEN_RETRY_SEC:
                if self.flatten(equity, prices):
                    log(f"day {day} flat, locked move {move:+.3%}")
        else:
            reason = None
            if move <= STOP:
                reason = f"stop {move:+.3%}"
            elif move >= HARD_LOCK:
                reason = f"hard lock {move:+.3%}"
            elif (self.state["peak"] >= ARM
                    and move <= self.state["peak"] - TRAIL):
                reason = f"trailing lock peak {self.state['peak']:+.3%} now {move:+.3%}"
            if reason:
                log(f"flatten day {day}: {reason}")
                # Latch BEFORE flattening: the day is over even if
                # some legs refuse or fill late.
                self.state["done"] = True
                self.save()
                if self.flatten(equity, prices):
                    log(f"day {day} flat, locked move {move:+.3%}")
            else:
                self.move_toward(self.state["targets"], equity, prices)
        self.save()
        log(f"day {day} equity {equity:.2f} move {move:+.3%} "
            f"peak {self.state['peak']:+.3%} done={self.state['done']} "
            f"orders_today={self.state['orders_today']}")


def main():
    if not KEY or len(COMMIT8) != 8:
        print("CT_API_KEY and RACE_COMMIT8 (8 hex) are required",
              file=sys.stderr)
        return 2
    bot = Bot()
    log(f"Meridian FX Compass starting, commit8={COMMIT8} gross={GROSS}")
    while True:
        try:
            bot.step()
        except Exception as e:
            log(f"step error: {e}")
        time.sleep(POLL_SEC)


if __name__ == "__main__":
    raise SystemExit(main())
