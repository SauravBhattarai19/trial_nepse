"""Automatic Elliott Wave counts on daily, weekly and monthly bars.

The method is the one most published auto-wave tools use (e.g. the open
TradingView scripts by LuxAlgo / UAlgo and the Pine "auto Elliott" family),
written out here so every step can be checked and tested on NEPSE:

1. Bars. Daily rows from stock_features.adjusted_ohlcv (bonus/rights
   adjusted), resampled to weeks (Sun-Sat) and calendar months. Before
   2018-02-19 NEPSE's open/high/low are unreliable, so those rows use
   max/min(open, close) as the bar's range (open was ~ the previous close).
2. Swings. An ATR zigzag: a swing high is confirmed once price falls
   k x ATR(14) below the running high, and vice versa. Three values of k
   per timeframe give three wave degrees (minor -> primary). The zigzag is
   causal: a pivot never moves once confirmed, and the current, still
   running extreme is kept as the provisional last pivot.
3. Counts. For each degree, the last 2-6 pivots ending at the current
   extreme are read as every pattern that fits the pivot alternation:
   a 5-wave impulse up/down with 2..5 waves done, or an A-B-C correction
   with B or C running. Elliott's three hard rules are enforced:
     * wave 2 never retraces more than 100% of wave 1,
     * wave 3 is never the shortest of 1, 3 and 5,
     * wave 4 never enters wave 1's price territory (no diagonals here);
   plus wave 3 must go beyond wave 1's end, and B may not exceed 138% of A.
4. Score (0-1). The geometric fit of every ratio present to its Fibonacci
   guideline (wave 2 = .5/.618 of 1, wave 3 = 1.618/2.618 of 1, wave 4 =
   .236/.382 of 3, wave 5 = .618/1 of 1 or .618 of 0->3; B = .382-.786 of A
   (zigzag) or ~1 (flat); C = .618/1/1.618 of A), alternation between 2 and
   4, whether the start is a real swing extreme, and the Elliott Wave
   Oscillator (SMA5 - SMA35): wave 3 should carry the oscillator's peak and
   a wave 5 usually shows divergence. The best count over all degrees is the
   primary count; the best count that reads the other way is the alternate.
5. Each count gives the next Fibonacci target and the price that would
   invalidate it (e.g. wave 2 below wave 1's start, wave 4 into wave 1).

Elliott counts are subjective and the textbook claims are not evidence:
scripts/deep_research.py measures, on NEPSE and without look-ahead, what
actually followed each state. Read the state names as descriptions.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

RELIABLE_FROM = "2018-02-19"

# ATR multiples (wave degrees) per timeframe; log prices on monthly bars.
DEGREES = {"D": (2.0, 3.5, 5.5), "W": (1.6, 2.6, 4.0), "M": (1.2, 2.0, 3.0)}
LOG_SCALE = {"D": False, "W": False, "M": True}
MIN_BARS = {"D": 60, "W": 40, "M": 24}
SIGMA = 0.13              # log-ratio tolerance of a Fibonacci fit (~13% off -> 0.6)

# state code -> (label, textbook bias, what comes next)
STATES = {
    "U2": ("Wave 2 pullback in a new uptrend", 1, "wave 3 up is the textbook next move (usually the longest)"),
    "U3": ("Wave 3 up", 2, "the strongest leg; then a wave 4 pullback and a wave 5"),
    "U4": ("Wave 4 pullback", 1, "one more leg up (wave 5) is expected"),
    "U5": ("Wave 5 up (late)", -1, "the last leg; an A-B-C correction usually follows"),
    "D2": ("Wave 2 bounce in a downtrend", -1, "wave 3 down is the textbook next move"),
    "D3": ("Wave 3 down", -2, "the strongest decline; a bounce (wave 4) then a last low (wave 5)"),
    "D4": ("Wave 4 bounce in a downtrend", -1, "one more low (wave 5) is expected"),
    "D5": ("Wave 5 down (exhaustion)", 1, "the last low of the decline; a rebound usually follows"),
    "AB": ("Correction: wave B bounce", -1, "wave C down is expected (often as long as A)"),
    "AC": ("Correction: wave C down", 1, "when C completes, the prior uptrend can resume"),
    "BB": ("Counter-rally: wave B dip", 1, "wave C up is expected"),
    "BC": ("Counter-rally: wave C up", -1, "when C completes, the decline can resume"),
}
CODES = list(STATES)
CODE_ID = {c: i + 1 for i, c in enumerate(CODES)}       # 0 = no count


# ---------------------------------------------------------------- bars
def daily_bars(a: pd.DataFrame) -> pd.DataFrame:
    """Daily OHLC for wave work: unreliable pre-2018 ranges -> open/close range."""
    d = a[["date", "o", "h", "l", "c", "amt"]].copy()
    old = d["date"].astype(str) < RELIABLE_FROM
    d.loc[old, "h"] = np.maximum(d.loc[old, "o"], d.loc[old, "c"])
    d.loc[old, "l"] = np.minimum(d.loc[old, "o"], d.loc[old, "c"])
    d["date"] = pd.to_datetime(d["date"])
    return d.reset_index(drop=True)


def resample(d: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Weekly ('W', Sunday-Saturday) or monthly ('M') bars from daily_bars().
    Each bar is dated by its last trading day; `end` is the period's last
    calendar day (a bar is final once a later period has started)."""
    if tf == "D":
        out = d.copy()
        out["end"] = out["date"]
        return out
    per = d["date"].dt.to_period("W-SAT" if tf == "W" else "M")
    g = d.groupby(per, sort=True)
    out = pd.DataFrame({
        "date": g["date"].last(), "o": g["o"].first(), "h": g["h"].max(), "l": g["l"].min(),
        "c": g["c"].last(), "amt": g["amt"].sum(),
    })
    out["end"] = out.index.to_timestamp(how="end").normalize()
    return out.reset_index(drop=True)


def atr(h, l, c, n=14):
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum.reduce([h - l, np.abs(h - pc), np.abs(l - pc)])
    out = np.full(len(c), np.nan)
    if len(c) == 0:
        return out
    a = tr[0]
    for i in range(len(c)):
        a = tr[i] if i == 0 else a + (tr[i] - a) / n          # Wilder
        out[i] = a
    return out


def ewo(c, fast=5, slow=35):
    """Elliott Wave Oscillator, as % of price."""
    s = pd.Series(c)
    return ((s.rolling(fast).mean() - s.rolling(slow).mean()) / s * 100).to_numpy()


# ---------------------------------------------------------------- zigzag
def zigzag(h, l, thr):
    """Causal ATR zigzag.

    Returns (pivots, prov):
      pivots  list of confirmed (idx, price, kind, confirmed_at); kind +1 high, -1 low
      prov    per bar: (idx, price, kind) of the running extreme of the current leg
              as known at that bar's close (idx -1 before the first swing).
    """
    n = len(h)
    pivots = []
    prov_i = np.full(n, -1, dtype=np.int64)
    prov_p = np.full(n, np.nan)
    prov_k = np.zeros(n, dtype=np.int8)
    if n == 0:
        return pivots, (prov_i, prov_p, prov_k)
    # Before the trend is known, track both extremes from bar 0.
    hi_i, lo_i = 0, 0
    trend = 0
    ext_i = 0
    for t in range(n):
        th = thr[t] if np.isfinite(thr[t]) else np.nan
        if trend == 0:
            if h[t] > h[hi_i]:
                hi_i = t
            if l[t] < l[lo_i]:
                lo_i = t
            if np.isfinite(th) and h[hi_i] - l[lo_i] >= th and hi_i != lo_i:
                if lo_i < hi_i:      # rose first: the low is the first pivot, now in an up leg
                    pivots.append((lo_i, float(l[lo_i]), -1, t))
                    trend, ext_i = 1, hi_i
                else:
                    pivots.append((hi_i, float(h[hi_i]), 1, t))
                    trend, ext_i = -1, lo_i
        elif trend == 1:
            if h[t] >= h[ext_i]:
                ext_i = t
            elif np.isfinite(th) and h[ext_i] - l[t] >= th:
                pivots.append((ext_i, float(h[ext_i]), 1, t))
                trend, ext_i = -1, t
        else:
            if l[t] <= l[ext_i]:
                ext_i = t
            elif np.isfinite(th) and h[t] - l[ext_i] >= th:
                pivots.append((ext_i, float(l[ext_i]), -1, t))
                trend, ext_i = 1, t
        if trend != 0:
            prov_i[t] = ext_i
            prov_p[t] = h[ext_i] if trend == 1 else l[ext_i]
            prov_k[t] = trend
    return pivots, (prov_i, prov_p, prov_k)


# ---------------------------------------------------------------- counting
def fit(r, ideals):
    """How close ratio r is to the nearest Fibonacci ideal, 0..1 (log scale)."""
    if not (r > 0 and math.isfinite(r)):
        return 0.0
    return max(math.exp(-(math.log(r / x)) ** 2 / (2 * SIGMA ** 2)) for x in ideals)


def _impulse(p, up, ew_at):
    """p: prices of points 0..m (m = waves so far, 2..5), as seen in the trend's
    direction (for a down impulse the caller passes negated prices)."""
    m = len(p) - 1
    L = [p[i + 1] - p[i] for i in range(m)]          # signed in trend direction
    L1 = L[0]
    if L1 <= 0:
        return None
    fits = []
    # wave 2
    if m >= 2:
        if -L[1] <= 0 or -L[1] >= L1:                 # rule: 2 retraces < 100% of 1
            return None
        r2 = -L[1] / L1
        fits.append(max(fit(r2, (0.5, 0.618)), 0.8 * fit(r2, (0.382, 0.786))))
    if m >= 3:
        L3 = L[2]
        if L3 <= 0 or p[3] <= p[1]:                   # wave 3 must exceed wave 1's end
            return None
        fits.append(max(fit(L3 / L1, (1.618, 2.618)), 0.75 * fit(L3 / L1, (1.0, 4.236))))
    if m >= 4:
        if p[4] <= p[1]:                              # rule: 4 never overlaps 1
            return None
        r4 = -L[3] / L[2]
        if r4 <= 0:
            return None
        fits.append(fit(r4, (0.236, 0.382)) * 0.8 + 0.2 * fit(r4, (0.5,)))
        alt = (r2 - 0.5) * (r4 - 0.45) < 0           # alternation: one deep, one shallow
        fits.append(1.0 if alt else 0.55)
    if m >= 5:
        L5 = L[4]
        if L5 <= 0:
            return None
        if L[2] < L1 and L[2] < L5:                   # rule: 3 never the shortest
            return None
        fits.append(max(fit(L5 / L1, (0.618, 1.0, 1.618)), fit(L5 / (p[3] - p[0]), (0.618,))))
    elif m in (3, 4) and L[2] < L1:
        fits.append(0.6)                              # 3 < 1: wave 5 would have to be even shorter
    # Elliott Wave Oscillator: peak momentum in 3, divergence in 5
    if ew_at is not None:
        if m == 3 and ew_at[3] is not None and ew_at[1] is not None:
            fits.append(1.0 if ew_at[3] > ew_at[1] else 0.6)
        if m == 5 and ew_at[5] is not None and ew_at[3] is not None:
            fits.append(1.0 if ew_at[5] < ew_at[3] else 0.6)
    return float(np.exp(np.mean(np.log(np.maximum(fits, 1e-6)))))


def _abc(p):
    """p: points 0..m (m = 2: B running, 3: C running), as seen in the direction
    of wave A (so A is positive)."""
    m = len(p) - 1
    LA = p[1] - p[0]
    if LA <= 0:
        return None
    LB = p[1] - p[2]
    if LB <= 0:
        return None
    rB = LB / LA
    if rB > 1.382:
        return None
    fits = [max(fit(rB, (0.5, 0.618)), 0.8 * fit(rB, (0.382, 0.786)), 0.75 * fit(rB, (1.0, 1.236)))]
    if m >= 3:
        LC = p[3] - p[2]
        if LC <= 0:
            return None
        fits.append(max(fit(LC / LA, (1.0, 1.618)), 0.8 * fit(LC / LA, (0.618,))))
    return float(np.exp(np.mean(np.log(np.maximum(fits, 1e-6)))))


def _targets(code, P, logp=False):
    """Targets for the move the count expects next, and the price that would
    invalidate it, in real prices. P: real prices of the count's points (0..m).
    On log charts (monthly) the Fibonacci arithmetic is done on log prices."""
    if logp:
        tg, inv = _targets(code, [math.log(x) for x in P])
        return [math.exp(x) for x in tg], (None if inv is None else math.exp(inv))
    if code[0] in "UD":
        sgn = 1 if code[0] == "U" else -1
        m = int(code[1])
        L1 = P[1] - P[0]
        if m == 2:   # wave 3 projection from the end of wave 2
            return [P[2] + 1.618 * L1, P[2] + 1.0 * L1], P[0]
        if m == 3:   # wave 3 still running: 1.618 / 2.618 of wave 1
            t = [P[2] + 1.618 * L1, P[2] + 2.618 * L1]
            t = [x for x in t if sgn * (x - P[3]) > 0] or [P[3] + 0.618 * L1]
            return t, P[1]
        if m == 4:   # wave 5 = wave 1, or .618 of 0->3
            return sorted({P[4] + L1, P[4] + 0.618 * (P[3] - P[0])}, key=lambda x: sgn * x), P[1]
        # m == 5: the correction that follows: back to wave 4's end, .382 of the whole move
        return [P[4], P[5] - 0.382 * (P[5] - P[0])], None
    # corrections: A-B-C against the prior move (AB/AC = down, BB/BC = up)
    LA = P[1] - P[0]
    if code[1] == "B":       # B running: C is next, usually = A (or 1.618 A)
        return [P[2] + LA, P[2] + 1.618 * LA], P[0]
    # C running: the move after C heads back to B's end, then A's start; the
    # count fails if C stretches beyond 1.618 x A
    return [P[2], P[0]], P[2] + 1.618 * LA


def counts_at(piv, ew_vals, logp, ctx=0):
    """All counts that end at the last pivot. piv: list of (idx, price, kind),
    oldest first, the last one the provisional extreme. ew_vals: EWO at each
    pivot (or None). ctx: the larger trend (+1 up, -1 down, 0 flat; slope of the
    50-bar average), which decides between readings the pivots alone cannot
    tell apart (a wave 2 and a wave B have the same shape): impulses and
    corrections that go with the larger trend score higher.
    Returns list of dicts sorted by score (best first)."""
    def with_trend(direction):        # direction of the trend the count belongs to
        return 1.0 if ctx == 0 else (1.0 if direction == ctx else 0.78)
    out = []
    k = len(piv)
    if k < 3:
        return out
    tx = (lambda x: math.log(x)) if logp else (lambda x: x)
    for m in range(2, 6):                         # impulses with m waves so far
        if k < m + 1:
            break
        w = piv[-(m + 1):]
        start_kind = w[0][2]
        up = start_kind == -1                     # starts at a low -> impulse up
        pr = [tx(x[1]) for x in w]
        seen = pr if up else [-x for x in pr]
        ewv = None
        if ew_vals is not None:
            e = ew_vals[-(m + 1):]
            ewv = [None if v is None or not np.isfinite(v) else (v if up else -v) for v in e]
        s = _impulse(seen, up, ewv)
        if s is None:
            continue
        # the start should be a real extreme: beyond the two swings before it
        before = [tx(x[1]) for x in piv[:-(m + 1)][-4:] if x[2] == start_kind]
        if before:
            ok = min(before) > pr[0] if up else max(before) < pr[0]
            s *= 1.0 if ok else 0.72
        s *= 0.84 + 0.05 * m                     # more waves = more evidence
        s *= with_trend(1 if up else -1)
        code = ("U" if up else "D") + str(m)
        out.append({"code": code, "score": s, "pts": w, "labels": [str(i) for i in range(m + 1)]})
    for m in (2, 3):                              # A-B-C, B or C running
        if k < m + 1:
            continue
        w = piv[-(m + 1):]
        down = w[0][2] == 1                       # starts at a high -> correction down
        pr = [tx(x[1]) for x in w]
        seen = [-x for x in pr] if down else pr
        s = _abc(seen)
        if s is None:
            continue
        # a correction follows a move: its start should top (or bottom) the swings before it
        before = [tx(x[1]) for x in piv[:-(m + 1)][-4:] if x[2] == w[0][2]]
        if before:
            ok = max(before) < pr[0] if down else min(before) > pr[0]
            s *= 1.0 if ok else 0.72
        s *= 0.82 + 0.05 * m                     # a bare A-B is weaker evidence than a 1-2
        s *= with_trend(1 if down else -1)       # a down correction belongs to an uptrend
        code = ("A" if down else "B") + ("B" if m == 2 else "C")
        out.append({"code": code, "score": s, "pts": w, "labels": ["0", "A", "B", "C"][: m + 1]})
    out.sort(key=lambda x: -x["score"])
    return out


def trend_ctx(c, n=50, look=10, flat=0.005):
    """+1 / -1 / 0 per bar: slope of the n-bar average over `look` bars."""
    ma = pd.Series(c).rolling(n, min_periods=n // 2).mean()
    sl = (ma / ma.shift(look) - 1).to_numpy()
    return np.where(np.isfinite(sl), np.where(sl > flat, 1, np.where(sl < -flat, -1, 0)), 0)


def _bias(code):
    return STATES[code][1] if code in STATES else 0


# ---------------------------------------------------------------- analysis
def analyze_tf(bars: pd.DataFrame, tf: str):
    """Current primary and alternate count on one timeframe's bars (incl. a
    partial last bar). Returns None when there are too few bars."""
    if len(bars) < MIN_BARS[tf]:
        return None
    h, l, c = (bars[x].to_numpy(dtype=float) for x in ("h", "l", "c"))
    logp = LOG_SCALE[tf]
    a = atr(np.log(h), np.log(l), np.log(c)) if logp else atr(h, l, c)
    ew = ewo(c)
    ctx = trend_ctx(c)
    best = []
    for deg, k in enumerate(DEGREES[tf]):
        thr = k * a
        if logp:
            piv, prov = zigzag(np.log(h), np.log(l), thr)
            piv = [(i, math.exp(p), kd, ca) for i, p, kd, ca in piv]
        else:
            piv, prov = zigzag(h, l, thr)
        t = len(c) - 1
        pi, pp, pk = prov[0][t], prov[1][t], prov[2][t]
        if pi < 0:
            continue
        seq = [(i, p, kd) for i, p, kd, _ in piv[-7:]]
        last_p = math.exp(pp) if logp else pp
        if seq and seq[-1][0] == pi:
            seq = seq[:-1]
        seq.append((int(pi), float(last_p), int(pk)))
        ewv = [float(ew[i]) if np.isfinite(ew[i]) else None for i, _, _ in seq]
        for cnt in counts_at(seq, ewv, logp, int(ctx[t])):
            cnt["deg"] = deg
            best.append(cnt)
    if not best:
        return {"tf": tf, "primary": None, "alt": None, "ewo": _r(ew[-1], 2)}
    best.sort(key=lambda x: -x["score"])
    prim = best[0]
    alt = next((x for x in best[1:] if np.sign(_bias(x["code"])) != np.sign(_bias(prim["code"]))), None)
    dates = bars["date"].dt.strftime("%Y-%m-%d").to_numpy()

    def pack(cnt):
        P = [x[1] for x in cnt["pts"]]
        tg, inv = _targets(cnt["code"], P, logp)
        label, bias, nxt = STATES[cnt["code"]]
        return {
            "code": cnt["code"], "label": label, "bias": bias, "next": nxt,
            "score": _r(cnt["score"], 2), "deg": ["minor", "intermediate", "primary"][cnt["deg"]],
            "pts": [[str(dates[i]), _r(p, 2), lab] for (i, p, _), lab in zip(cnt["pts"], cnt["labels"])],
            "targets": [_r(x, 2) for x in tg if x is not None and x > 0],
            "invalid": _r(inv, 2) if inv is not None and inv > 0 else None,
        }
    return {"tf": tf, "primary": pack(prim), "alt": pack(alt) if alt else None,
            "ewo": _r(ew[-1], 2), "last": _r(c[-1], 2)}


def analyze(a: pd.DataFrame) -> dict:
    """Current wave counts on D / W / M for one share (`a` from adjusted_ohlcv)."""
    d = daily_bars(a)
    out = {}
    for tf in ("D", "W", "M"):
        bars = resample(d, tf)
        if tf == "D":
            bars = bars.tail(750).reset_index(drop=True)     # ~3 years is enough for daily degree
        out[tf] = analyze_tf(bars, tf)
    return out


# ---------------------------------------------------------------- point in time (research)
def history_states(bars: pd.DataFrame, tf: str) -> pd.DataFrame:
    """The primary count's state as it would have been read at each bar's
    close, using only that bar and earlier ones (no look-ahead).

    Columns: date, end, code (0 = none, else CODE_ID), score, bias, tgt
    (nearest target), inv (invalidation), deg, ewo.
    """
    n = len(bars)
    cols = {"date": bars["date"].to_numpy(), "end": bars["end"].to_numpy()}
    code = np.zeros(n, dtype=np.int8)
    score = np.full(n, np.nan)
    bias = np.zeros(n, dtype=np.int8)
    tgt = np.full(n, np.nan)
    inv = np.full(n, np.nan)
    degs = np.full(n, -1, dtype=np.int8)
    if n < MIN_BARS[tf]:
        return pd.DataFrame({**cols, "code": code, "score": score, "bias": bias, "tgt": tgt, "inv": inv, "deg": degs,
                             "ewo": np.full(n, np.nan)})
    h, l, c = (bars[x].to_numpy(dtype=float) for x in ("h", "l", "c"))
    logp = LOG_SCALE[tf]
    H, L, C = (np.log(h), np.log(l), np.log(c)) if logp else (h, l, c)
    a = atr(H, L, C)
    ew = ewo(c)
    ctx = trend_ctx(c)
    per_deg = []
    for k in DEGREES[tf]:
        piv, prov = zigzag(H, L, k * a)
        conf_at = np.array([p[3] for p in piv], dtype=np.int64)
        per_deg.append((piv, prov, conf_at))
    cache = {}
    for t in range(MIN_BARS[tf] // 2, n):
        cands = []
        for deg, (piv, prov, conf_at) in enumerate(per_deg):
            pi = prov[0][t]
            if pi < 0:
                continue
            nconf = int(np.searchsorted(conf_at, t, side="right"))
            key = (deg, nconf, int(pi), int(ctx[t]))
            if key not in cache:
                seq = [(i, p, kd) for i, p, kd, _ in piv[max(0, nconf - 7):nconf]]
                if seq and seq[-1][0] == pi:
                    seq = seq[:-1]
                seq.append((int(pi), float(prov[1][t]), int(prov[2][t])))
                if logp:
                    seq = [(i, math.exp(p), kd) for i, p, kd in seq]
                ewv = [float(ew[i]) if np.isfinite(ew[i]) else None for i, _, _ in seq]
                cs = counts_at(seq, ewv, logp, int(ctx[t]))
                cache[key] = cs[0] if cs else None
            best = cache[key]
            if best is not None:
                cands.append((best["score"], deg, best))
        if not cands:
            continue
        s, deg, best = max(cands, key=lambda x: x[0])
        cd = best["code"]
        code[t], score[t], bias[t], degs[t] = CODE_ID[cd], s, _bias(cd), deg
        P = [x[1] for x in best["pts"]]
        tg, iv = _targets(cd, P, logp)
        if tg:
            # nearest target still ahead of the price in the expected direction
            ahead = [x for x in tg if (x - c[t]) * (1 if _bias(cd) > 0 else -1) > 0]
            tgt[t] = (min(ahead, key=lambda x: abs(x - c[t])) if ahead else tg[0])
        inv[t] = iv if iv is not None else np.nan
    return pd.DataFrame({**cols, "code": code, "score": score, "bias": bias, "tgt": tgt, "inv": inv, "deg": degs, "ewo": ew})


def _r(v, k=2):
    if v is None:
        return None
    v = float(v)
    return round(v, k) if math.isfinite(v) else None
