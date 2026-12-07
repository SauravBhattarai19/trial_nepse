"""The investment engine behind the site: market stance, stock scores, model portfolio.

Built for a mid-term investor (holdings kept one to three months, the question
"how much of my money should be in shares right now?" answered every day).
Everything here was chosen from a walk-forward study of 2013-2026 NEPSE data
(see README, "How the plan was chosen"); the rules are deliberately few.

1. Market stance (how much to invest): money flow, the share of the market's
   turnover that went into rising shares, over 10, 15 and 20 sessions. Each
   reading turns bullish above 55% and bearish below 45% (in between it keeps
   its previous state, so it doesn't flip-flop). Invested = bullish readings / 3:
   0%, 33%, 67% or 100%.

2. Stock score (0-100, which shares): the average of two ranks, each across
   the shares we rate (traded in the last week, 250+ sessions of history,
   median turnover >= Rs 10 lakh a day, not in the least-traded quarter):
     * the factor rank: mean percentile of 12-month momentum (skipping the last
       month), sector strength over 20 sessions, 50-day buying pressure (turnover
       on up days vs down days) and size (less-traded shares score higher)
     * the model rank: a gradient-boosted tree (scikit-learn) that ranks the
       return of the next 60 sessions from 27 price/turnover readings plus 6
       market readings. Walk-forward: refit every quarter on outcomes known
       before that quarter (65-session gap); today's scores come from the same
       quarterly model, so the track record and today's list match.
   The score is the rank of the two ranks' average, smoothed over the last 4
   weekly readings (about a month). Ratings: Buy >= 80, Hold 50-79, Sell < 50.

3. Model portfolio: 10 slots of 10% each, at most 2 shares per sector.
     * Buy: the highest-scored shares rated Buy, into empty slots.
     * Review every 20 sessions (about a month): sell holdings rated Sell.
     * Trailing stop: sell if a close is 15% under the highest close since buying.
     * Stance: hold round(10 x invested) shares; when the stance drops, sell the
       lowest-scored holdings first; when it rises, buy the top-rated.
   Decisions at the close, trades at the next session's open, 0.5% cost per buy
   or sell (broker, SEBON, DP fee and slippage). Cash earns nothing, cash
   dividends are not counted and capital-gains tax is not deducted.

Prices are bonus/rights adjusted (stock_features.adjusted_ohlcv), so a book
closure never looks like a crash.
"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sectors import UNCLASSIFIED, load_sectors  # noqa: E402
from securities import EQUITY, load_companies  # noqa: E402
from stock_features import adjusted_ohlcv  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
INDEX_PATH = ROOT / "data" / "nepse-index.csv"

# ----------------------------------------------------------------- the rules
AXIS_START = "2010-01-01"     # first date on the shared axis (warm-up for breadth)
TRAIN_FROM = "2013-01-01"     # fewer than ~45 shares traded a day before this
BACKTEST_FROM = "2017-01-01"  # first year the walk-forward model has 3+ years to learn from
RELIABLE_OPEN = "2018-02-19"  # before this a share's open is just the previous close

MF_WINDOWS = (10, 15, 20)     # money-flow windows, sessions
MF_ON, MF_OFF = 0.55, 0.45    # dead band: turn bullish above 55%, bearish below 45%

N_SLOTS = 10                  # holdings when fully invested (10% each)
SECTOR_CAP = 2                # at most this many holdings per sector
REVIEW_EVERY = 20             # sessions between portfolio reviews (about a month)
BUY_AT = 80                   # score needed to buy
SELL_BELOW = 50               # at a review, sell holdings scored below this
TRAIL_STOP = 0.15             # sell on a close 15% under the highest close since buying
COST = 0.005                  # per buy or sell
LIQ_MIN = 10e5                # Rs 10 lakh median daily turnover (20 sessions)
MIN_AGE = 250                 # sessions of history before a share is rated
LISTING_SKIP = 20             # a share's first sessions are left out of market readings
SAMPLE_EVERY = 5              # model rows: every 5th session (+ the latest)
HORIZON = 60                  # the model ranks the next 60 sessions' return
EMBARGO = 65                  # sessions between the last training label and the scored quarter
SMOOTH = 4                    # the score averages the last 4 weekly readings (about a month)

FACTORS = ["r5", "r10", "r20", "r60", "r120", "r250", "mom12_1", "hi250", "lo250", "d20", "d50",
           "d200", "ma50_200", "vol20", "vol60", "vol_ratio", "max20", "liq", "turn_trend",
           "updown20", "updown50", "cmf20", "updays20", "rsi14", "sec_r20", "sec_r60", "sec_r120"]
MARKET_INPUTS = ["m_mf20", "m_pab50", "m_pab200", "m_r60", "m_r20", "m_d200"]
# the factor rank: (column, +1 higher is better / -1 lower is better, plain label)
FACTOR_SCORE = [
    ("mom12_1", 1, "12-month trend"),
    ("sec_r20", 1, "Sector strength"),
    ("updown50", 1, "Buying pressure"),
    ("liq", -1, "Smaller share"),
]


def rating(score):
    if score is None or not np.isfinite(score):
        return "Not rated"
    return "Buy" if score >= BUY_AT else ("Hold" if score >= SELL_BELOW else "Sell")


# ----------------------------------------------------------------- loading
def load():
    """Every ordinary share on one date axis, plus the NEPSE index."""
    sector_of = load_sectors()
    shares = {}
    for symbol, kind, df in load_companies():
        if kind != EQUITY:
            continue
        a = adjusted_ohlcv(df)
        if len(a) < 30:
            continue
        shares[symbol] = a.set_index("date")
    idx = pd.read_csv(INDEX_PATH).drop_duplicates("published_date", keep="last")
    idx = idx.sort_values("published_date").set_index("published_date")
    dates = set(idx.index)
    for a in shares.values():
        dates.update(a.index)
    D = pd.Index(sorted(d for d in dates if d >= AXIS_START))
    syms = sorted(shares)
    panel = {k: pd.DataFrame({s: shares[s][k].reindex(D) for s in syms}) for k in ("o", "h", "l", "c", "amt", "eff")}
    index = idx.reindex(D)[["open", "high", "low", "close", "turnover"]].astype(float)
    sector = {s: sector_of.get(s, UNCLASSIFIED) for s in syms}
    return {"D": D, "syms": syms, "shares": shares, "panel": panel, "index": index, "sector": sector}


def hysteresis(on, off):
    """1 from the first `on` day until the next `off` day, then 0 until `on` again."""
    on, off = np.asarray(on, dtype=bool), np.asarray(off, dtype=bool)
    out = np.zeros(len(on))
    state = 0
    for i in range(len(on)):
        if state == 0 and on[i]:
            state = 1
        elif state == 1 and off[i]:
            state = 0
        out[i] = state
    return out


# ----------------------------------------------------------------- market
def money_flow(L):
    """Daily turnover in rising and in falling shares (listing runs and bad ticks left out)."""
    P = L["panel"]
    eff = P["eff"] / 100
    age = P["c"].notna().cumsum()
    eff = eff.where((age > LISTING_SKIP) & (eff.abs() < 0.5))
    amt = P["amt"]
    return eff, amt, amt.where(eff > 0, 0).sum(axis=1), amt.where(eff < 0, 0).sum(axis=1)


def stance_of(up_amt, dn_amt, windows=MF_WINDOWS, on=MF_ON, off=MF_OFF):
    """Money flow per window, its bullish flag (with the dead band) and the stance (0..1)."""
    mf, flag = {}, {}
    for n in windows:
        u, d = up_amt.rolling(n).sum(), dn_amt.rolling(n).sum()
        mf[n] = u / (u + d)
        flag[n] = hysteresis(mf[n] > on, mf[n] < off)
    return mf, flag, sum(flag.values()) / len(windows)


def market(L):
    """Per-date market readings and the stance."""
    D = L["D"]
    eff, amt, up_amt, dn_amt = money_flow(L)
    m = pd.DataFrame(index=D)
    m["adv"], m["dec"] = (eff > 0).sum(axis=1), (eff < 0).sum(axis=1)
    m["traded"] = eff.notna().sum(axis=1)
    m["ew"] = eff.mean(axis=1)                    # average share's move today
    m["turnover"] = amt.sum(axis=1)
    mf, flag, m["stance"] = stance_of(up_amt, dn_amt)
    for n in MF_WINDOWS:
        m[f"mf{n}"], m[f"on{n}"] = mf[n], flag[n]
    # breadth: share of rated-age shares above their own 50/200-session average
    above = {}
    for k in (50, 200):
        cols = {}
        for s, a in L["shares"].items():
            ma = a["c"].rolling(k).mean()
            cols[s] = (a["c"] > ma).where(ma.notna())
        above[k] = pd.DataFrame(cols).reindex(D).ffill(limit=5).astype(float)
        m[f"pab{k}"] = above[k].mean(axis=1)
    ix = L["index"]
    m["nepse"] = ix["close"]
    c = ix["close"].ffill()
    m["m_r20"], m["m_r60"] = c / c.shift(20) - 1, c / c.shift(60) - 1
    m["m_d200"] = c / c.rolling(200).mean() - 1
    m["m_mf20"], m["m_pab50"], m["m_pab200"] = m["mf20"], m["pab50"], m["pab200"]
    return m


# ----------------------------------------------------------------- features
def share_features(a):
    """Readings for one share on its own trading days (a = adjusted_ohlcv rows)."""
    c, o, h, l = a["c"], a["o"], a["h"], a["l"]
    amt = a["amt"].fillna(0)
    e = (a["eff"] / 100).where(lambda x: x.abs() < 0.5)
    f = pd.DataFrame(index=a.index)
    f["age"] = np.arange(len(a))
    for k in (5, 10, 20, 60, 120, 250):
        f[f"r{k}"] = c / c.shift(k) - 1
    f["mom12_1"] = c.shift(20) / c.shift(250) - 1
    f["hi250"] = c / c.rolling(250, min_periods=120).max() - 1
    f["lo250"] = c / c.rolling(250, min_periods=120).min() - 1
    for n in (20, 50, 200):
        f[f"d{n}"] = c / c.rolling(n).mean() - 1
    f["ma50_200"] = c.rolling(50).mean() / c.rolling(200).mean() - 1
    f["vol20"] = e.rolling(20, min_periods=15).std()
    f["vol60"] = e.rolling(60, min_periods=40).std()
    f["vol_ratio"] = f["vol20"] / f["vol60"]
    f["max20"] = e.rolling(20, min_periods=10).max()
    f["liq"] = np.log1p(amt.rolling(60, min_periods=30).median())
    f["liq20"] = amt.rolling(20, min_periods=10).median()
    f["turn_trend"] = np.log((amt.rolling(20).mean() + 1) / (amt.rolling(120, min_periods=60).mean() + 1))
    up, dn = amt.where(e > 0, 0), amt.where(e < 0, 0)
    f["updown20"] = np.log((up.rolling(20).sum() + 1) / (dn.rolling(20).sum() + 1))
    f["updown50"] = np.log((up.rolling(50).sum() + 1) / (dn.rolling(50).sum() + 1))
    rng = (h - l).replace(0, np.nan)
    mfm = (((c - l) - (h - c)) / rng).fillna(0)
    f["cmf20"] = (mfm * amt).rolling(20).sum() / amt.rolling(20).sum().replace(0, np.nan)
    f["updays20"] = (e > 0).rolling(20).mean()
    delta = c.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta).clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        f["rsi14"] = 100 - 100 / (1 + gain / loss)
    return f


def model_rows(L, M):
    """Long table (date, sym, readings, ranks, target) on sample dates + the latest date."""
    D, P = L["D"], L["panel"]
    n = len(D)
    sample = sorted(set(range(0, n, SAMPLE_EVERY)) | {n - 1})
    sample = [i for i in sample if D[i] >= TRAIN_FROM]
    sdates = D[sample]
    # forward return: buy at the share's next open (within 5 sessions), value at the close HORIZON sessions later
    C, O = P["c"], P["o"]
    nxt_open = O.where(C.notna()).bfill(limit=5).shift(-1)
    fwd = (C.ffill().shift(-HORIZON) / nxt_open - 1).loc[sdates]
    parts = []
    for s, a in L["shares"].items():
        if len(a) < 130:
            continue
        f = share_features(a).reindex(D).ffill(limit=5).loc[sdates]
        f["traded5"] = C[s].reindex(D).notna().rolling(5).sum().loc[sdates] > 0
        f["sym"], f["date"] = s, sdates
        f["fwd"] = fwd[s].to_numpy()
        f["close"] = C[s].ffill().loc[sdates].to_numpy()
        parts.append(f.reset_index(drop=True))
    X = pd.concat(parts, ignore_index=True)
    X = X[(X["age"] >= MIN_AGE) & X["traded5"] & X["r20"].notna()]
    # rated universe: not in the least-traded quarter, and at least LIQ_MIN a day
    X = X[X.groupby("date")["liq"].rank(pct=True) >= 0.25]
    X = X[X["liq20"] >= LIQ_MIN].copy()
    X["sector"] = X["sym"].map(L["sector"])
    for k in ("r20", "r60", "r120"):
        X[f"sec_{k}"] = X.groupby(["date", "sector"])[k].transform("mean")
    X = X.join(M[MARKET_INPUTS], on="date")
    g = X.groupby("date")
    for k in FACTORS:
        X["q_" + k] = g[k].rank(pct=True)
    X["y"] = g["fwd"].rank(pct=True)
    X["fwd_ex"] = X["fwd"] - g["fwd"].transform("mean")
    fs = sum((X["q_" + k] if sign > 0 else 1 - X["q_" + k]) for k, sign, _ in FACTOR_SCORE) / len(FACTOR_SCORE)
    X["factor"] = fs
    return X.reset_index(drop=True)


def new_model():
    from sklearn.ensemble import HistGradientBoostingRegressor
    return HistGradientBoostingRegressor(max_iter=300, learning_rate=0.03, max_leaf_nodes=15,
                                         min_samples_leaf=300, l2_regularization=1.0, random_state=0)


def score(X, D):
    """Walk-forward model predictions, refit every quarter, and the 0-100 score.

    Each quarter's rows (today's included) are scored by a model trained only on
    rows whose 60-session outcome was known EMBARGO sessions before the quarter
    began, so the backtest and today's list come from the same procedure.
    """
    inputs = ["q_" + k for k in FACTORS] + MARKET_INPUTS
    X = X.copy()
    X["model"] = np.nan
    pos = {d: i for i, d in enumerate(D)}
    X["ipos"] = X["date"].map(pos)
    labelled = X["y"].notna()
    first_q = pd.Period(str(int(TRAIN_FROM[:4]) + 3) + "Q1", freq="Q")
    last_q = pd.Period(X["date"].max(), freq="Q")
    fits = []
    for q in pd.period_range(first_q, last_q, freq="Q"):
        lo, hi = str(q.start_time.date()), str(q.end_time.date())
        te = (X["date"] >= lo) & (X["date"] <= hi)
        if not te.any():
            continue
        start = int(np.searchsorted(D, lo))
        tr = X[labelled & (X["ipos"] < start - EMBARGO)]
        if tr["date"].nunique() < 100:
            continue
        mdl = new_model().fit(tr[inputs], tr["y"])
        X.loc[te, "model"] = mdl.predict(X.loc[te, inputs])
        fits.append((str(q), len(tr)))
    g = X.groupby("date")
    X["model_rank"] = g["model"].rank(pct=True)
    X["factor_rank"] = g["factor"].rank(pct=True)
    X["blend"] = (X["model_rank"] + X["factor_rank"]) / 2
    X["score"] = smoothed_score(X)
    X = X.sort_values(["date", "sym"]).reset_index(drop=True)
    return X, inputs, fits


def smoothed_score(X, col="blend", smooth=SMOOTH):
    """0-100 rank of `col` averaged over each share's last `smooth` samples (about a
    month for 4), so a rating doesn't flip from week to week."""
    srt = X.sort_values(["sym", "date"])
    avg = srt.groupby("sym")[col].transform(lambda v: v.rolling(smooth, min_periods=1).mean()).reindex(X.index)
    return (avg.groupby(X["date"]).rank(pct=True) * 100).where(X["model"].notna())


# ----------------------------------------------------------------- portfolio
def simulate(L, M, X, start=BACKTEST_FROM, use_stance=True, n_slots=N_SLOTS, cost=COST, stance=None,
             trail=TRAIL_STOP, review=REVIEW_EVERY, sector_cap=SECTOR_CAP, buy_at=BUY_AT, sell_below=SELL_BELOW):
    """Run the model portfolio day by day. Returns equity, exposure, trades,
    open positions and the orders decided at the last close (for the next open).
    The keyword rules default to the plan's; plan_study.py varies them."""
    D, P = L["D"], L["panel"]
    syms = L["syms"]
    col = {s: j for j, s in enumerate(syms)}
    Cf = P["c"].ffill().to_numpy()
    Ot = P["o"].where(P["c"].notna()).to_numpy()
    # before RELIABLE_OPEN the open is the previous close: trade at that day's close instead
    early = np.asarray(D < RELIABLE_OPEN)
    sector = L["sector"]
    if stance is None:
        stance = M["stance"] if use_stance else pd.Series(1.0, index=D)
    stance = np.asarray(stance, dtype=float)
    by_date = {d: g.set_index("sym") for d, g in X[X["score"].notna()].groupby("date")}
    sdates = sorted(by_date)
    spos = np.array([D.get_loc(d) for d in sdates])
    i0 = int(np.searchsorted(D, start))
    cash, hold = 1.0, {}
    equity, exposure, trades = [], [], []
    last_review, pending = -10 ** 9, None
    for i in range(i0, len(D)):
        if pending is not None:
            sells, buys = pending
            for s, why in sells:
                if s not in hold:
                    continue
                h = hold.pop(s)
                j = col[s]
                px = Ot[i, j] if (np.isfinite(Ot[i, j]) and not early[i]) else Cf[i, j]
                if not np.isfinite(px):
                    px = Cf[i - 1, j]
                cash += h["units"] * px * (1 - cost)
                trades.append({"sym": s, "buy_date": h["date"], "buy": h["px"], "sell_date": D[i], "sell": float(px),
                               "ret": float(px * (1 - cost) / (h["px"] / (1 - cost)) - 1), "days": i - h["i"], "why": why})
            value = cash + sum(h["units"] * Cf[i - 1, col[s]] for s, h in hold.items())
            for s, sc in buys:
                j = col[s]
                px = Ot[i, j] if (np.isfinite(Ot[i, j]) and not early[i]) else Cf[i, j]
                if not np.isfinite(px) or px <= 0:
                    continue
                amount = min(cash, value / n_slots)
                if amount <= value * 0.002:
                    break
                hold[s] = {"units": amount * (1 - cost) / px, "px": float(px), "date": D[i], "i": i, "peak": float(px), "score": sc}
                cash -= amount
            pending = None
        for s, h in hold.items():
            h["peak"] = max(h["peak"], Cf[i, col[s]])
        value = cash + sum(h["units"] * Cf[i, col[s]] for s, h in hold.items())
        equity.append(value)
        exposure.append(1 - cash / value if value > 0 else 0.0)
        k = int(np.searchsorted(spos, i, side="right")) - 1
        if k < 0 or spos[k] < i - SAMPLE_EVERY:
            continue
        g = by_date[sdates[k]]
        sc = g["score"]
        target = int(round(n_slots * stance[i]))
        sells = []
        for s, h in hold.items():
            if Cf[i, col[s]] < h["peak"] * (1 - trail):
                sells.append((s, "stop"))
        due = i - last_review >= review
        if due:
            last_review = i
            for s in hold:
                if s not in sc.index:
                    sells.append((s, "unrated"))
                elif sc[s] < sell_below:
                    sells.append((s, "score"))
        seen = set()
        sells = [x for x in sells if not (x[0] in seen or seen.add(x[0]))]
        kept = [s for s in hold if s not in seen]
        if len(kept) > target:
            extra = sorted(kept, key=lambda s: sc.get(s, -1))[:len(kept) - target]
            sells += [(s, "stance") for s in extra]
            kept = [s for s in kept if s not in extra]
        buys = []
        room = target - len(kept)
        if room > 0:
            per_sector = {}
            for s in kept:
                per_sector[sector[s]] = per_sector.get(sector[s], 0) + 1
            for s, v in sc.sort_values(ascending=False).items():
                if len(buys) >= room or v < buy_at:
                    break
                if s in hold or per_sector.get(sector[s], 0) >= sector_cap:
                    continue
                buys.append((s, float(v)))
                per_sector[sector[s]] = per_sector.get(sector[s], 0) + 1
        if sells or buys:
            pending = (sells, buys)
    eq = pd.Series(equity, index=D[i0:])
    ex = pd.Series(exposure, index=D[i0:])
    last_close = {s: float(Cf[-1, col[s]]) for s in hold}
    positions = [{"sym": s, "date": h["date"], "px": h["px"], "peak": float(h["peak"]), "score_in": h["score"],
                  "close": last_close[s], "days": len(D) - 1 - h["i"],
                  "weight": h["units"] * last_close[s] / equity[-1]} for s, h in hold.items()]
    return {"equity": eq, "exposure": ex, "trades": trades, "positions": positions,
            "pending": pending or ([], []), "cash": cash / equity[-1], "last_review": D[last_review] if last_review >= 0 else None,
            "next_review_in": max(0, review - (len(D) - 1 - last_review))}


# ----------------------------------------------------------------- statistics
def perf(eq):
    """Yearly growth, worst fall and per-calendar-year returns of an equity curve."""
    eq = eq.dropna()
    years = len(eq) / 230.0
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / years) - 1 if years > 0 else float("nan")
    dd = eq / eq.cummax() - 1
    yr = eq.groupby(eq.index.str[:4])
    first = yr.first()
    prev_last = yr.last().shift(1)
    start = prev_last.fillna(first)
    by_year = (yr.last() / start - 1)
    return {"cagr": cagr, "maxdd": float(dd.min()), "total": float(eq.iloc[-1] / eq.iloc[0] - 1),
            "years": {k: float(v) for k, v in by_year.items()}, "dd": dd}


def finite(x, digits=4):
    if x is None:
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, digits) if math.isfinite(x) else None
