"""Pump.fun 6h paper bot: buy only coins showing broad, fast, mostly one-way
demand shortly after creation, in small size, and leave quickly.

Idea: most new coins die. The few that run usually show it early - many
different buyers, buy volume well ahead of sell volume, and a price that has
moved up without already multiplying. This bot waits for that signature,
risks a small fixed slice per coin (so no single rug can hurt much), takes
profit into strength, and cuts anything that stalls or rolls over. It needs
at least 20 round trips of 0.01 SOL or more, so it caps total entries well
above that and never re-enters a coin it has left.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Entry signature: broad demand, early, not yet extended.
MAX_AGE_SLOTS = 2500          # only consider coins this young
MIN_BUYS = 15
MIN_BUYERS = 10
MIN_BUY_VOL = 2 * SOL         # 2 SOL of buys seen
MAX_SELL_SHARE = 0.8          # two-way tape is fine; a sell rout is not
MIN_REAL_QUOTE = 15 * SOL // 10
MIN_PRICE_RATIO = 1.15        # already moving up vs first seen price
MAX_PRICE_RATIO = 2.2         # but not already multiplied
RECENT_BUY_SLOTS = 40         # demand must still be arriving

# Sizing: small fixed slices, bigger only for the strongest signatures.
STAKE_STRONG = 9 * SOL // 100
STAKE_MID = 7 * SOL // 100
STAKE_BASE = 5 * SOL // 100
MIN_STAKE = 25 * SOL // 1000
MAX_ENTRIES = 30

# Exits: pump moves are fast, so bank +25% and cut -8% rather than hoping.
TAKE_PROFIT = 1.25
STOP_LOSS = 0.92
TRAIL_ARM = 1.4               # trailing stop arms after +40%
TRAIL_DROP = 0.85             # sell 15% below the peak once armed
STALL_SLOTS = 1800            # ~12 min without progress: leave
STALL_MAX_RATIO = 1.10
HARD_TIME_SLOTS = 3600        # never hold longer than this
BUY_SLIPPAGE_BPS = 1500
SELL_SLIPPAGE_BPS = 2500


class Coin:
    __slots__ = ("born", "first_price", "buys", "sells", "buy_vol", "sell_vol",
                 "buyers", "last_buy_slot", "done", "entry_slot", "entry_price",
                 "peak_price")

    def __init__(self, slot, price):
        self.born = slot
        self.first_price = price
        self.buys = 0
        self.sells = 0
        self.buy_vol = 0
        self.sell_vol = 0
        self.buyers = set()
        self.last_buy_slot = -10 ** 9
        self.done = False
        self.entry_slot = None
        self.entry_price = None
        self.peak_price = None


coins = {}
entries = 0


def curve_price(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def stake_for(coin):
    if coin.buy_vol >= 4 * SOL and len(coin.buyers) >= 18:
        return STAKE_STRONG
    if coin.buy_vol >= 25 * SOL // 10 and len(coin.buyers) >= 12:
        return STAKE_MID
    return STAKE_BASE


def wants_entry(state, mint, coin, price):
    if coin.done or mint in state.positions or entries >= MAX_ENTRIES:
        return False
    if state.slot - coin.born > MAX_AGE_SLOTS:
        return False
    if coin.buys < MIN_BUYS or len(coin.buyers) < MIN_BUYERS:
        return False
    if coin.buy_vol < MIN_BUY_VOL or coin.sell_vol > MAX_SELL_SHARE * coin.buy_vol:
        return False
    if state.slot - coin.last_buy_slot > RECENT_BUY_SLOTS:
        return False
    curve = state.curves.get(mint)
    if curve is None or curve.complete or curve.real_quote_reserves < MIN_REAL_QUOTE:
        return False
    if not coin.first_price or price is None:
        return False
    ratio = price / coin.first_price
    return MIN_PRICE_RATIO <= ratio <= MAX_PRICE_RATIO


def wants_exit(state, mint, coin, price):
    if coin.entry_price is None or price is None:
        return False
    if coin.peak_price is None or price > coin.peak_price:
        coin.peak_price = price
    ratio = price / coin.entry_price
    held_slots = state.slot - (coin.entry_slot or state.slot)
    if ratio >= TAKE_PROFIT or ratio <= STOP_LOSS:
        return True
    if coin.peak_price >= TRAIL_ARM * coin.entry_price:
        if price <= TRAIL_DROP * coin.peak_price:
            return True
    if held_slots >= HARD_TIME_SLOTS:
        return True
    if held_slots >= STALL_SLOTS and ratio < STALL_MAX_RATIO:
        return True
    # Sellers have taken over the tape since creation and we are underwater.
    if coin.sell_vol > 0.8 * coin.buy_vol and ratio < 1.0:
        return True
    return False


def on_batch(state, batch):
    global entries
    slot = state.slot
    touched = []
    for event in batch["events"]:
        mint = event["mint"]
        price = curve_price(state.curves.get(mint))
        coin = coins.get(mint)
        if coin is None:
            coin = Coin(slot, price)
            coins[mint] = coin
        if event["event"] == "CreateEvent":
            coin.born = slot
            if price:
                coin.first_price = price
        elif event["event"] == "TradeEvent":
            amount = int(event.get("quote_amount") or event.get("sol_amount") or 0)
            if event.get("is_buy"):
                coin.buys += 1
                coin.buy_vol += amount
                coin.buyers.add(event.get("user"))
                coin.last_buy_slot = slot
            else:
                coin.sells += 1
                coin.sell_vol += amount
        elif event["event"] == "CompleteEvent":
            coin.done = True
        if mint not in touched:
            touched.append(mint)

    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    slots = caps["max_open_positions"] - state.committed_position_count()
    orders = []

    # Exits first: freeing a slot matters more than a new entry.
    for mint in list(state.positions):
        coin = coins.get(mint)
        if coin is None:
            continue
        price = curve_price(state.curves.get(mint))
        if wants_exit(state, mint, coin, price):
            holding = state.positions[mint]
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            coin.done = True
            slots += 1

    # Entries, strongest demand first among this batch's touched coins.
    candidates = []
    for mint in touched:
        coin = coins[mint]
        price = curve_price(state.curves.get(mint))
        if wants_entry(state, mint, coin, price):
            candidates.append((coin.buy_vol, mint, coin, price))
    candidates.sort(key=lambda item: (-item[0], item[1]))

    for _vol, mint, coin, price in candidates:
        if len(orders) >= caps["max_orders_per_batch"] or slots <= 0:
            break
        amount = min(stake_for(coin), state.max_buy_lamports(mint))
        if amount < MIN_STAKE or free < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": BUY_SLIPPAGE_BPS})
        coin.entry_slot = slot
        coin.entry_price = price
        coin.peak_price = price
        coin.done = True  # one shot per coin, win or lose
        entries += 1
        free -= amount + tx
        slots -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
