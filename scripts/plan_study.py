"""Re-check the plan's rule choices: vary one rule at a time and print the results.

    python scripts/plan_study.py            # about 2-3 minutes

A research script, like the old signal_study.py: it prints a report, writes
nothing and is not run in CI. Every run uses the same out-of-sample scores as
the site (invest.score: quarterly walk-forward model), the same portfolio
simulation (invest.simulate: decide at the close, trade at the next open,
0.5% cost per side) and the same period (from invest.BACKTEST_FROM).

What to look for: the plan's settings (marked *) should sit in a broad region
of similar results, not on a lone peak, and should hold up in both halves of
the period. If a neighbour beats the plan only in one half, it is noise.
"""

import sys
import time
import warnings
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import invest as I  # noqa: E402

warnings.filterwarnings("ignore")
SPLIT = "2022-01-01"


def row(label, R, plan=False):
    eq = R["equity"]
    p = I.perf(eq)
    a, b = I.perf(eq[eq.index < SPLIT]), I.perf(eq[eq.index >= SPLIT])
    years = len(eq) / 230.0
    expo = R["exposure"].mean()
    print(f"  {'*' if plan else ' '} {label:<34} {p['cagr'] * 100:6.1f}% {p['maxdd'] * 100:7.1f}%"
          f" {a['cagr'] * 100:8.1f}% {b['cagr'] * 100:8.1f}% {len(R['trades']) / years:7.0f} {expo * 100:6.0f}%")


def head(title):
    print(f"\n{title}\n    {'':<34} {'a year':>7} {'worst':>8} {'2017-21':>9} {'2022-now':>9} {'trades':>7} {'in':>7}")


def main():
    t0 = time.time()
    L = I.load()
    M = I.market(L)
    X = I.model_rows(L, M)
    X, _, fits = I.score(X, L["D"])
    print(f"Data to {L['D'][-1]}; {len(fits)} quarterly model fits; prepared in {time.time() - t0:.0f}s")
    sim = lambda **kw: I.simulate(L, M, X, **kw)  # noqa: E731

    head("1. Timing: does holding cash on weak money flow help? (same share picks)")
    plan = sim()
    row("the plan (stance on)", plan, True)
    row("always fully invested", sim(use_stance=False))
    nx = M["nepse"][M.index >= I.BACKTEST_FROM].ffill()
    p = I.perf(nx)
    print(f"    {'NEPSE index':<34} {p['cagr'] * 100:6.1f}% {p['maxdd'] * 100:7.1f}%")

    head("2. Stance settings: money-flow windows and dead band")
    _, _, up, dn = I.money_flow(L)
    for w in [(10, 15, 20), (5, 10, 15), (15, 20, 30), (20, 40, 60), (20,)]:
        for on, off in [(0.53, 0.47), (0.55, 0.45), (0.58, 0.42)]:
            st = I.stance_of(up, dn, w, on, off)[2]          # one value per date of L["D"]
            mark = w == I.MF_WINDOWS and (on, off) == (I.MF_ON, I.MF_OFF)
            row(f"{'/'.join(map(str, w))} sessions, {on:.0%}/{off:.0%}", sim(stance=st), mark)

    head("3. Which shares: the score's ingredients (stance on)")
    base = X["score"]
    for label, col, k in [("factor rank only", "factor_rank", I.SMOOTH), ("model rank only", "model_rank", I.SMOOTH),
                          ("blend, not smoothed", "blend", 1), ("blend, smoothed 4 (plan)", "blend", 4),
                          ("blend, smoothed 8", "blend", 8)]:
        X["score"] = I.smoothed_score(X, col, k)
        row(label, sim(), col == "blend" and k == I.SMOOTH)
    X["score"] = base

    head("4. Portfolio rules, one at a time")
    for n in (5, 10, 15):
        row(f"{n} slots", sim(n_slots=n), n == I.N_SLOTS)
    for t in (0.10, 0.15, 0.20, 1.0):
        row("no trailing stop" if t >= 1 else f"trailing stop {t:.0%}", sim(trail=t), t == I.TRAIL_STOP)
    for r in (10, 20, 40):
        row(f"review every {r} sessions", sim(review=r), r == I.REVIEW_EVERY)
    for b in (70, 80, 90):
        row(f"buy at score >= {b}", sim(buy_at=b), b == I.BUY_AT)
    for s in (30, 50, 70):
        row(f"sell below score {s}", sim(sell_below=s), s == I.SELL_BELOW)
    for c in (1, 2, 10):
        row(f"at most {c} per sector", sim(sector_cap=c), c == I.SECTOR_CAP)
    for c in (0.0025, 0.005, 0.01):
        row(f"cost {c:.2%} per side", sim(cost=c), c == I.COST)

    print(f"\nDone in {time.time() - t0:.0f}s. 'a year' = yearly growth after costs; 'worst' = largest fall from a peak;"
          f"\n'trades' = sells a year; 'in' = average share of money in shares.")


if __name__ == "__main__":
    main()
