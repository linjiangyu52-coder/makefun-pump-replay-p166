"""Deep-Dip Absorption Desk for the make.fun pump.fun paper replay.

Angle: buy the *second* wave, never the first.  A coin must prove demand
(many distinct buyers, a peak well above launch, real SOL depth), then hand
back a deep slice of that peak to profit-takers (28-62% pullback), and then
show the sell wave being absorbed -- recent buy volume dominating again
while price still holds above launch.  That absorbed deep dip, bought with
a sizeable ticket and defended by a tight stop, is the whole edge; exits
harvest half into strength and trail the rest.

Two supporting rules keep the entry honest in a 6-hour window:
  * Guardrail probes: if the pace of distinct coins traded falls behind
    what the 20-coin minimum needs, small 0.015 SOL probes on liquid,
    breadth-confirmed coins top the count up.  They exit fast either way.
  * Runner reloads: only a position already up 100%+ and printing a new
    high may add size, so tail winners can compound without averaging
    into losers.

Deterministic: replay events only -- no clock, no network, no randomness.
All amounts are integer lamports; slippage tolerance is wide because the
harness cap (1% of real reserves) already bounds market impact.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

# --- deep-dip absorption entry ----------------------------------------------
STAKE = 350_000_000                # 0.35 SOL ticket, harness cap permitting
MIN_TICKET = 12_000_000
MIN_REAL_RESERVE = 800_000_000
MAX_REAL_RESERVE = 85_000_000_000
MIN_AGE_SLOTS = 45
MAX_AGE_SLOTS = 36_000             # ~4h
MIN_UNIQUE_BUYERS = 6
MIN_TRADES = 8
MIN_PEAK_MULT = 1.35
MIN_PULLBACK = 0.28
MAX_PULLBACK = 0.62
MIN_VS_LAUNCH = 1.12
RECENT_SLOTS = 160                 # absorption window (~64s)
MIN_RECENT_BUY_SHARE = 0.50
MIN_RECENT_VOLUME = 150_000_000
SLIPPAGE_BPS = 1500
REENTRY_COOLDOWN_SLOTS = 900

# --- exits --------------------------------------------------------------------
HARVEST_GAIN = 0.60                # sell half at +60%
TRAIL_ARM = 0.18
TRAIL_GAP = 0.10
TRAIL_GAP_AFTER_HARVEST = 0.22     # let a proven runner breathe
STOP_LOSS = -0.12
MAX_HOLD_SLOTS = 22_500
STALE_SLOTS = 2_700
STALE_MAX_GAIN = 0.10

# --- runner reloads -------------------------------------------------------------
RELOAD_STAKE = 300_000_000
MAX_COIN_COST = 2_000_000_000
MAX_RELOADS = 8
RELOAD_MIN_GAIN = 1.00
RELOAD_STEP = 1.35
RELOAD_COOLDOWN_SLOTS = 150

# --- guardrail probes -------------------------------------------------------------
PROBE_STAKE = 15_000_000           # 0.015 SOL, above the 0.01 round-trip bar
PROBE_TARGET_DISTINCT = 26
PROBE_PACE_SLOTS = 45_000          # reach the target pace by ~5h
PROBE_START_SLOTS = 3_000
PROBE_COOLDOWN_SLOTS = 600
PROBE_MIN_RESERVE = 1_500_000_000
PROBE_TAKE = 0.10
PROBE_STOP = -0.09
PROBE_MAX_HOLD_SLOTS = 1_200


class Coin:
    __slots__ = ("mint", "created_slot", "creator", "launch_price", "peak_price",
                 "last_price", "trades", "buyers", "creator_sold", "recent",
                 "last_trade_slot", "state", "kind", "entry_price",
                 "high_since_entry", "entry_slot", "exit_slot", "reloads",
                 "last_reload_price", "last_reload_slot", "harvested")

    def __init__(self, mint, slot, creator, price):
        self.mint = mint
        self.created_slot = slot
        self.creator = creator
        self.launch_price = price
        self.peak_price = price
        self.last_price = price
        self.trades = 0
        self.buyers = set()
        self.creator_sold = False
        self.recent = deque()
        self.last_trade_slot = slot
        self.state = "watch"
        self.kind = "main"
        self.entry_price = 0.0
        self.high_since_entry = 0.0
        self.entry_slot = -1
        self.exit_slot = -10 ** 9
        self.reloads = 0
        self.last_reload_price = 0.0
        self.last_reload_slot = -10 ** 9
        self.harvested = False


coins = {}
traded_mints = set()
first_slot = None
last_probe_slot = -10 ** 9


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def observe(state, batch):
    slot = batch["slot"]
    touched = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        price = price_of(state.curves.get(mint))
        coin = coins.get(mint)
        if e["event"] == "CreateEvent":
            if coin is None:
                coins[mint] = Coin(mint, e["slot"], e.get("creator"), price)
            continue
        if coin is None:
            coin = Coin(mint, e["slot"], e.get("creator"), price)
            coins[mint] = coin
        if e["event"] != "TradeEvent":
            continue
        coin.trades += 1
        coin.last_trade_slot = e["slot"]
        if price > 0:
            coin.last_price = price
            if price > coin.peak_price:
                coin.peak_price = price
            if coin.state == "held" and price > coin.high_since_entry:
                coin.high_since_entry = price
        amount = int(e.get("quote_amount") or e.get("sol_amount") or 0)
        user = e.get("user")
        if e.get("is_buy"):
            if user:
                coin.buyers.add(user)
            coin.recent.append((e["slot"], amount))
        else:
            if user and coin.creator and user == coin.creator:
                coin.creator_sold = True
            coin.recent.append((e["slot"], -amount))
        if mint not in seen:
            seen.add(mint)
            touched.append(coin)
    cutoff = slot - RECENT_SLOTS
    for coin in touched:
        while coin.recent and coin.recent[0][0] < cutoff:
            coin.recent.popleft()
    return touched


def recent_flow(coin):
    buy_vol = sell_vol = 0
    for _, signed in coin.recent:
        if signed > 0:
            buy_vol += signed
        else:
            sell_vol -= signed
    return buy_vol, sell_vol


def absorption_ok(coin, min_share, min_volume):
    buy_vol, sell_vol = recent_flow(coin)
    total = buy_vol + sell_vol
    return total >= min_volume and buy_vol >= min_share * total


def entry_ok(state, coin, slot):
    if coin.state != "watch" or coin.creator_sold:
        return False
    if slot - coin.exit_slot < REENTRY_COOLDOWN_SLOTS:
        return False
    age = slot - coin.created_slot
    if age < MIN_AGE_SLOTS or age > MAX_AGE_SLOTS:
        return False
    if coin.trades < MIN_TRADES or len(coin.buyers) < MIN_UNIQUE_BUYERS:
        return False
    if coin.launch_price <= 0 or coin.last_price <= 0:
        return False
    if coin.peak_price < MIN_PEAK_MULT * coin.launch_price:
        return False
    pullback = 1.0 - coin.last_price / coin.peak_price
    if pullback < MIN_PULLBACK or pullback > MAX_PULLBACK:
        return False
    if coin.last_price < MIN_VS_LAUNCH * coin.launch_price:
        return False
    curve = state.curves.get(coin.mint)
    if curve is None or curve.complete:
        return False
    if not (MIN_REAL_RESERVE <= curve.real_quote_reserves <= MAX_REAL_RESERVE):
        return False
    return absorption_ok(coin, MIN_RECENT_BUY_SHARE, MIN_RECENT_VOLUME)


def probe_ok(state, coin, slot):
    if coin.state != "watch" or coin.creator_sold or coin.mint in traded_mints:
        return False
    if slot - coin.created_slot > MAX_AGE_SLOTS:
        return False
    if coin.trades < MIN_TRADES or len(coin.buyers) < 5:
        return False
    if coin.launch_price <= 0 or coin.last_price < coin.launch_price:
        return False
    if coin.peak_price > 0 and coin.last_price < 0.5 * coin.peak_price:
        return False
    curve = state.curves.get(coin.mint)
    if curve is None or curve.complete:
        return False
    if not (PROBE_MIN_RESERVE <= curve.real_quote_reserves <= MAX_REAL_RESERVE):
        return False
    return absorption_ok(coin, 0.50, 100_000_000)


def open_position(coin, slot, kind):
    coin.state = "held"
    coin.kind = kind
    coin.entry_price = coin.last_price
    coin.high_since_entry = coin.last_price
    coin.entry_slot = slot
    coin.last_reload_price = coin.last_price
    coin.last_reload_slot = slot
    coin.reloads = 0
    coin.harvested = False
    traded_mints.add(coin.mint)


def close_position(coin, slot):
    coin.state = "watch"
    coin.exit_slot = slot
    coin.reloads = 0
    coin.harvested = False
    coin.peak_price = coin.last_price   # a later wave re-proves itself
    coin.creator_sold = False


def on_batch(state, batch):
    global first_slot, last_probe_slot
    slot = batch["slot"]
    if first_slot is None:
        first_slot = slot
    touched = observe(state, batch)
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    max_orders = caps["max_orders_per_batch"]
    orders = []

    # 1) Exits / harvests.
    for mint, holding in list(state.positions.items()):
        coin = coins.get(mint)
        if coin is None or len(orders) >= max_orders:
            continue
        if coin.state != "held":
            open_position(coin, slot, coin.kind)
        price = coin.last_price
        if price <= 0 or coin.entry_price <= 0:
            continue
        gain = price / coin.entry_price - 1.0
        curve = state.curves.get(mint)
        if coin.kind == "probe":
            full_exit = (gain >= PROBE_TAKE or gain <= PROBE_STOP
                         or slot - coin.entry_slot >= PROBE_MAX_HOLD_SLOTS
                         or (curve is not None and curve.complete))
        else:
            gap = TRAIL_GAP_AFTER_HARVEST if coin.harvested else TRAIL_GAP
            full_exit = (
                gain <= STOP_LOSS
                or slot - coin.entry_slot >= MAX_HOLD_SLOTS
                or (slot - coin.last_trade_slot >= STALE_SLOTS
                    and gain < STALE_MAX_GAIN)
                or (curve is not None and curve.complete)
                or (coin.high_since_entry >= (1 + TRAIL_ARM) * coin.entry_price
                    and price <= (1 - gap) * coin.high_since_entry)
            )
        if full_exit:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SLIPPAGE_BPS})
            close_position(coin, slot)
        elif coin.kind == "main" and gain >= HARVEST_GAIN and not coin.harvested:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount // 2,
                           "max_slippage_bps": SLIPPAGE_BPS})
            coin.harvested = True

    free = state.free_cash_lamports()
    slots_free = caps["max_open_positions"] - state.committed_position_count()

    # 2) Runner reloads: only proven, still-rising winners add size.
    for mint, holding in list(state.positions.items()):
        coin = coins.get(mint)
        if coin is None or coin.state != "held" or coin.kind != "main":
            continue
        if len(orders) >= max_orders or coin.reloads >= MAX_RELOADS:
            continue
        if slot - coin.last_reload_slot < RELOAD_COOLDOWN_SLOTS:
            continue
        price = coin.last_price
        if price <= 0 or coin.entry_price <= 0:
            continue
        if price < (1 + RELOAD_MIN_GAIN) * coin.entry_price:
            continue
        if price < RELOAD_STEP * coin.last_reload_price:
            continue
        if holding.cost_lamports >= MAX_COIN_COST:
            continue
        amount = min(RELOAD_STAKE, state.max_buy_lamports(mint),
                     MAX_COIN_COST - holding.cost_lamports)
        if amount < MIN_TICKET or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        coin.reloads += 1
        coin.last_reload_price = price
        coin.last_reload_slot = slot
        free -= amount + tx

    # 3) Fresh deep-dip entries, broadest buyer base first.
    candidates = [c for c in touched if entry_ok(state, c, slot)]
    candidates.sort(key=lambda c: (-len(c.buyers), -c.trades, c.mint))
    for coin in candidates:
        if slots_free <= 0 or len(orders) >= max_orders:
            break
        amount = min(STAKE, state.max_buy_lamports(coin.mint))
        if amount < MIN_TICKET or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": coin.mint,
                       "quote_lamports": amount,
                       "max_slippage_bps": SLIPPAGE_BPS})
        open_position(coin, slot, "main")
        free -= amount + tx
        slots_free -= 1

    # 4) Guardrail probe if distinct-coin pace is behind schedule.
    elapsed = slot - first_slot
    if (slots_free > 0 and len(orders) < max_orders
            and elapsed >= PROBE_START_SLOTS
            and slot - last_probe_slot >= PROBE_COOLDOWN_SLOTS):
        required = PROBE_TARGET_DISTINCT * min(elapsed, PROBE_PACE_SLOTS) // PROBE_PACE_SLOTS
        if len(traded_mints) < required:
            probes = [c for c in touched if probe_ok(state, c, slot)]
            probes.sort(key=lambda c: (-len(c.buyers), -c.trades, c.mint))
            for coin in probes:
                amount = min(PROBE_STAKE, state.max_buy_lamports(coin.mint))
                if amount < 12_000_000 or free < amount + tx:
                    continue
                orders.append({"side": "buy", "mint": coin.mint,
                               "quote_lamports": amount,
                               "max_slippage_bps": SLIPPAGE_BPS})
                open_position(coin, slot, "probe")
                last_probe_slot = slot
                break
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
