"""Deep research run: multi-timeframe Elliott Wave + model ensemble -> buy list.

Meant for your own computer or an HPC node, not GitHub Actions (a full run
fits a few hundred models). It writes small files that the site shows:

    python scripts/deep_research.py --quick            # ~10 min on a laptop: small grid
    python scripts/deep_research.py                    # full grid (Mac: ~1 h with 8 cores)
    python scripts/deep_research.py --jobs 32          # HPC: as many workers as cores
    python scripts/deep_research.py --log              # also upsert today's list into the forward-test log

Writes
  data/deep/deep-latest.json   the buy list with trade plans, its plain-language
                               scorecard (the site's Home page), every share's
                               multi-timeframe wave counts, and the evidence
                               (copied into the site by build_site.py)
  data/deep/REPORT.md          the same evidence as a readable report
  data/deep/deep-picks-log.csv forward-test record (--log; upserts the latest day only)

What it does, and why each step is there
  1. Point-in-time features (parallel, one process per share). For every
     trading day, what a careful analyst could have known at that close:
       * Elliott Wave state on daily, weekly and monthly bars
         (scripts/elliott.py; weekly/monthly use completed bars only), with
         its Fibonacci target and invalidation level, and the Elliott Wave
         Oscillator on each timeframe;
       * Elder's Triple Screen (weekly impulse = 13-week EMA slope + weekly
         MACD-histogram slope; daily 2-day force index pullback);
       * Weinstein's stage on the true 30-week average, Faber's 10-month
         average rule, monthly 12-1 momentum, weekly RSI;
       * returns from the NEXT open over 20, 60 and 120 sessions.
  2. Elliott Wave evidence. For every state on every timeframe: what the
     share did next versus the average share (20/60/120 sessions), in two
     separate periods (2018-21, 2022-now; counts only when both agree), and
     a trade test: buy at the next open when a bullish count appears, sell
     at its Fibonacci target or its invalidation level or after a time limit,
     whichever comes first (a "triple barrier"), after costs.
  3. Models. Gradient-boosted trees (scikit-learn; LightGBM too if
     installed) and a ridge regression on ranks, each with a grid of
     settings, predicting the within-day rank of the 20-, 60- and
     120-session return. Every setting is tested walk-forward by year
     (2020 on), each year scored by a model trained only on data that ended
     a horizon + 2 sessions before the year began. Which setting is used for
     year Y is chosen only from years before Y, so even the model choice is
     out of sample. An ablation fits the same model without the Elliott /
     multi-timeframe inputs, so you can see whether they add anything.
  4. Overfitting checks (Bailey, Borwein, Lopez de Prado & Zhu): the
     probability of backtest overfitting from combinatorially symmetric
     cross-validation over all settings tried, and the deflated Sharpe ratio
     of the final portfolio given how many settings were tried.
  5. Conviction = the average within-day rank of the 20/60/120-session
     model scores. Today's list: the most liquid high-conviction shares (at
     most 2 per sector), each with its wave counts on all three timeframes,
     an entry, a stop (the nearest bullish wave invalidation, else 2.5 ATR)
     and a target (the nearest wave target, else 2x the risk).
  6. Scorecard: exactly that list rule (pick_rule), run on every day since
     2020 with the out-of-sample conviction, in plain terms: how many picks
     in 100 rose and beat the average share (vs a random share), what
     1 lakh became, years and months ahead, worst fall, and how sure we can
     be (deflated Sharpe).

Nothing here is advice: it is a measured description of how NEPSE prices
behaved. Re-run it at least weekly (Saturday, when the market is closed) so
the list is current; the site shows its date and says when it is stale.
"""
import argparse
import csv
import importlib.util
import datetime as dt
import itertools
import json
import math
import os
import sys
import time
import warnings
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elliott as E  # noqa: E402
from build_screener import (  # noqa: E402
    FEATURES, STUDY_FROM, SPLIT, FIRST_TEST_YEAR, build_panel, daily_ic, r, rlist,
)
from stock_features import rsi, weinstein_stage  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "deep"
SIGNAL_LOG = ROOT / "data" / "signal-log.csv"
HORIZONS = (20, 60, 120)
COST = 0.01                       # round trip, as in build_screener
# The buy list (the site's Home page): the LIST_N highest-conviction shares with at
# least LIST_LIQ_MIN of median daily turnover, at most LIST_PER_SECTOR per sector,
# held LIST_HOLD sessions. Chosen in Dec 2026 from the rules in rule_grid() on their
# RULE_CHOSEN_ON results only (2020-22); 2023 on is its out-of-sample check. The
# scorecard tests exactly this rule, so change it here and nowhere else.
LIST_N, LIST_PER_SECTOR, LIST_LIQ_MIN, LIST_HOLD = 10, 2, 5e5, 60
RULE_CHOSEN_ON = ("2020-01-01", "2023-01-01")
INDEX_PATH = ROOT / "data" / "nepse-index.csv"
TRADE_HOLD = {"D": 60, "W": 120, "M": 250}     # time barrier, sessions
TRADE_MIN_SCORE = 0.5
TF_NAME = {"D": "daily", "W": "weekly", "M": "monthly"}

MTF_RANKED = ["ewoD", "ewoW", "ewoM", "rsiW", "faberM", "mom12_1M", "ewD_score", "ewW_score", "ewM_score",
              "ewD_tgt", "ewW_tgt", "ewD_risk", "ewW_risk", "fi2"]
MTF_UNRANKED = ["ewD_bias", "ewW_bias", "ewM_bias", "impW", "stageW", "ts_buy"]
MTF_CODES = ["ewD_code", "ewW_code", "ewM_code"]
MTF_LABELS = {
    "ewoD": "Elliott Wave Oscillator (daily)", "ewoW": "Elliott Wave Oscillator (weekly)", "ewoM": "Elliott Wave Oscillator (monthly)",
    "rsiW": "Weekly RSI 14", "faberM": "Price vs 10-month average (Faber)", "mom12_1M": "12-1 month momentum (monthly bars)",
    "ewD_score": "Daily wave-count fit", "ewW_score": "Weekly wave-count fit", "ewM_score": "Monthly wave-count fit",
    "ewD_tgt": "Room to daily wave target", "ewW_tgt": "Room to weekly wave target",
    "ewD_risk": "Distance to daily invalidation", "ewW_risk": "Distance to weekly invalidation", "fi2": "2-day force index",
    "ewD_bias": "Elliott bias, daily (textbook)", "ewW_bias": "Elliott bias, weekly (textbook)", "ewM_bias": "Elliott bias, monthly (textbook)",
    "impW": "Elder weekly impulse", "stageW": "Weinstein stage 2 (30-week)", "ts_buy": "Elder triple-screen buy",
    "ewD_code": "Daily wave state", "ewW_code": "Weekly wave state", "ewM_code": "Monthly wave state",
}


# ---------------------------------------------------------------- 1. point-in-time features
def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False, min_periods=n).mean().to_numpy()


def align(daily_dates, tf_frame, cols):
    """Each day gets the values of the last COMPLETED weekly/monthly bar."""
    right = tf_frame[["end"] + cols].sort_values("end")
    left = pd.DataFrame({"date": daily_dates})
    m = pd.merge_asof(left, right, left_on="date", right_on="end", direction="backward", allow_exact_matches=False)
    return m[cols]


def ew_frame(hs, c, pre):
    tgt_pct = hs.tgt.to_numpy() / c - 1
    risk = np.abs(c - hs.inv.to_numpy()) / c
    return pd.DataFrame({
        f"{pre}_code": hs.code.to_numpy().astype(float), f"{pre}_score": hs.score.to_numpy(),
        f"{pre}_bias": hs.bias.to_numpy().astype(float), f"{pre}_tgt": tgt_pct, f"{pre}_risk": risk,
        f"{pre}_tgtp": hs.tgt.to_numpy(), f"{pre}_invp": hs.inv.to_numpy(),
    })


def stock_features(job):
    """Worker: all point-in-time multi-timeframe readings + Elliott trades for one share."""
    sym, a = job
    d = E.daily_bars(a)

    o, h, l, c, amt = (d[k].to_numpy(dtype=float) for k in ("o", "h", "l", "c", "amt"))
    out = pd.DataFrame({"date": d["date"]})
    nxt_o = np.r_[o[1:], np.nan]
    for k in HORIZONS[1:]:
        fut = np.r_[c[k:], np.full(k, np.nan)]
        out[f"fwd{k}"] = fut / nxt_o - 1
    out["ewoD"] = E.ewo(c)
    fi = np.r_[np.nan, np.diff(c)] * amt
    out["fi2"] = ema(fi, 2) / (pd.Series(amt).rolling(20).mean().to_numpy() + 1)

    # daily Elliott state, bar by bar
    hd = E.history_states(E.resample(d, "D"), "D")
    out = pd.concat([out, ew_frame(hd, c, "ewD")], axis=1)

    # weekly: Elliott, EWO, RSI, Elder impulse, 30-week Weinstein stage
    w = E.resample(d, "W")
    wc = w.c.to_numpy(dtype=float)
    hw = E.history_states(w, "W")
    wf = ew_frame(hw, wc, "ewW")
    wf["end"] = w["end"].to_numpy()
    wf["ewoW"] = E.ewo(wc)
    wf["rsiW"] = rsi(pd.Series(wc), 14).to_numpy()
    e13 = ema(wc, 13)
    macd = ema(wc, 12) - ema(wc, 26)
    hist = macd - ema(np.nan_to_num(macd), 9)
    imp = np.sign(np.r_[np.nan, np.diff(e13)]) + np.sign(np.r_[np.nan, np.diff(hist)])
    wf["impW"] = np.where(imp >= 2, 1.0, np.where(imp <= -2, -1.0, 0.0))
    ma30 = pd.Series(wc).rolling(30).mean().to_numpy()
    slope = ma30 / pd.Series(ma30).shift(4).to_numpy() - 1
    wf["stageW"] = (weinstein_stage(wc, ma30, slope, flat=0.005) == 2).astype(float)
    wcols = [x for x in wf.columns if x != "end"]
    out[wcols] = align(out["date"], wf, wcols).to_numpy()

    # monthly: Elliott, EWO, Faber 10-month rule, 12-1 momentum
    m = E.resample(d, "M")
    mc = m.c.to_numpy(dtype=float)
    hm = E.history_states(m, "M")
    mf = ew_frame(hm, mc, "ewM")
    mf["end"] = m["end"].to_numpy()
    mf["ewoM"] = E.ewo(mc)
    mf["faberM"] = mc / pd.Series(mc).rolling(10).mean().to_numpy() - 1
    ms = pd.Series(mc)
    mf["mom12_1M"] = (ms.shift(1) / ms.shift(12) - 1).to_numpy()
    mcols = [x for x in mf.columns if x != "end"]
    out[mcols] = align(out["date"], mf, mcols).to_numpy()

    # Elder triple screen: weekly impulse not falling + a daily force-index dip
    out["ts_buy"] = ((out["impW"] >= 0) & (out["fi2"] < 0)).astype(float)

    trades = elliott_trades(sym, out, o, h, l, c)
    out["sym"] = sym
    return out, trades


def elliott_trades(sym, f, o, h, l, c):
    """Triple-barrier test of every bullish wave count when it first appears."""
    rows = []
    dates = f["date"].to_numpy()
    start = np.searchsorted(dates, np.datetime64(STUDY_FROM))
    for tf in ("D", "W", "M"):
        code = f[f"ew{tf}_code"].to_numpy()
        bias = f[f"ew{tf}_bias"].to_numpy()
        sc = f[f"ew{tf}_score"].to_numpy()
        tg, iv = f[f"ew{tf}_tgtp"].to_numpy(), f[f"ew{tf}_invp"].to_numpy()
        hold = TRADE_HOLD[tf]
        prev = np.r_[np.nan, code[:-1]]
        for t in range(max(start, 1), len(c) - 1):
            if not (code[t] > 0 and code[t] != prev[t] and bias[t] > 0 and sc[t] >= TRADE_MIN_SCORE):
                continue
            stop, target = iv[t], tg[t]
            if not (np.isfinite(stop) and np.isfinite(target) and stop < c[t] < target):
                continue
            entry = o[t + 1]
            if not (entry > stop and entry < target):
                continue
            out, ex_i, ex_p = 0, None, None
            for j in range(t + 1, min(len(c), t + 1 + hold)):
                if l[j] <= stop:
                    out, ex_i, ex_p = -1, j, min(o[j], stop)
                    break
                if h[j] >= target:
                    out, ex_i, ex_p = 1, j, max(o[j], target)
                    break
            if ex_i is None:
                if t + hold >= len(c):
                    continue                      # still open: no outcome yet
                ex_i, ex_p = t + hold, c[t + hold]
            rows.append({
                "sym": sym, "tf": tf, "code": E.CODES[int(code[t]) - 1], "score": float(sc[t]),
                "date": pd.Timestamp(dates[t]), "exit_date": pd.Timestamp(dates[ex_i]),
                "ret": ex_p / entry - 1 - COST, "risk": 1 - stop / entry, "reward": target / entry - 1,
                "out": out, "days": int(ex_i - t),
            })
    return rows


def run_features(per_stock, jobs):
    from joblib import Parallel, delayed
    work = [(s, f[["date", "o", "h", "l", "c", "amt"]].copy()) for s, f in per_stock.items() if len(f) >= 120]
    res = Parallel(n_jobs=jobs, verbose=0)(delayed(stock_features)(w) for w in work)
    feats = pd.concat([x[0] for x in res], ignore_index=True)
    trades = pd.DataFrame([t for x in res for t in x[1]])
    return feats, trades


# ---------------------------------------------------------------- 2. merge + targets
def build(p, feats):
    q = p.merge(feats, on=["sym", "date"], how="left")
    pu = q[q.uni]
    g = pu.groupby("date")
    cols = {}
    for k in HORIZONS[1:]:
        cols[f"ex{k}"] = pu[f"fwd{k}"] - g[f"fwd{k}"].transform("mean")
        cols[f"y{k}"] = g[f"fwd{k}"].rank(pct=True)
    cols["y20"] = pu["y"]
    for x in MTF_RANKED:
        cols["q_" + x] = g[x].rank(pct=True)
    q = pd.concat([q, pd.DataFrame(cols).reindex(q.index)], axis=1)
    return q


# ---------------------------------------------------------------- 3. Elliott evidence
def verdict(a, b, thr=0.25):
    if not (np.isfinite(a) and np.isfinite(b)):
        return "thin"
    if a >= thr and b >= thr:
        return "up"
    if a <= -thr and b <= -thr:
        return "down"
    return "none"


def ew_evidence(q):
    s = q[q.uni & (q.date >= STUDY_FROM) & q.ex20.notna()]
    halves = {"h1": s.date < SPLIT, "h2": s.date >= SPLIT}
    out = {}
    for tf in ("D", "W", "M"):
        col = f"ew{tf}_code"
        prev = s.groupby("sym")[col].shift(1)
        fresh = (s[col] != prev) & (s[col] > 0)
        rec_tf = {}
        for code, cid in E.CODE_ID.items():
            m_all = s[col] == cid
            rec = {"label": E.STATES[code][0], "bias": E.STATES[code][1], "share": r(m_all.mean() * 100, 1)}
            for hz in HORIZONS:
                exc = f"ex{hz}"
                part = {}
                vals = []
                for hk, hm in halves.items():
                    e = s[hm & m_all & fresh][exc].dropna()
                    part[hk] = {"n": int(len(e)), "ex": r(e.mean() * 100, 2) if len(e) else None,
                                "hit": r((e > 0).mean() * 100, 0) if len(e) else None}
                    vals.append(e.mean() * 100 if len(e) >= 30 else np.nan)
                    # every day in the state (not only the first), for context
                    ea = s[hm & m_all][exc].dropna()
                    part[hk]["ex_all"] = r(ea.mean() * 100, 2) if len(ea) else None
                thr = 0.25 * math.sqrt(hz / 20)
                part["verdict"] = verdict(*vals, thr=thr)
                rec[f"h{hz}"] = part
            rec_tf[code] = rec
        out[tf] = rec_tf
    return out


def trade_evidence(trades, mkt_level):
    if trades.empty:
        return {}
    t = trades[trades.date >= STUDY_FROM].copy()
    lv = mkt_level
    a = lv.reindex(t.date, method="ffill").to_numpy()
    b = lv.reindex(t.exit_date, method="ffill").to_numpy()
    t["mkt"] = b / a - 1
    t["ex"] = t.ret - t.mkt
    t["R"] = t.ret / t.risk.clip(lower=0.005)
    out = {}
    for (tf, code), g in t.groupby(["tf", "code"]):
        h1, h2 = g[g.date < SPLIT], g[g.date >= SPLIT]
        rec = {"n": int(len(g)), "win": r((g.out == 1).mean() * 100, 0), "stop": r((g.out == -1).mean() * 100, 0),
               "ret": r(g.ret.mean() * 100, 2), "mkt": r(g.mkt.mean() * 100, 2), "ex": r(g.ex.mean() * 100, 2),
               "R": r(g.R.mean(), 2), "days": r(g.days.median(), 0), "risk": r(g.risk.median() * 100, 1),
               "reward": r(g.reward.median() * 100, 1),
               "h1": {"n": int(len(h1)), "ex": r(h1.ex.mean() * 100, 2) if len(h1) else None},
               "h2": {"n": int(len(h2)), "ex": r(h2.ex.mean() * 100, 2) if len(h2) else None}}
        e1 = h1.ex.mean() * 100 if len(h1) >= 30 else np.nan
        e2 = h2.ex.mean() * 100 if len(h2) >= 30 else np.nan
        rec["verdict"] = verdict(e1, e2, 0.5)
        out.setdefault(tf, {})[code] = rec
    return out


# ---------------------------------------------------------------- 4. models
EW_ONLY = {"q_ewD_score", "q_ewW_score", "q_ewM_score", "q_ewD_tgt", "q_ewW_tgt", "q_ewD_risk", "q_ewW_risk",
           "ewD_bias", "ewW_bias", "ewM_bias", *MTF_CODES}


def feature_sets():
    """base: the daily AI's inputs; mtf: + every new reading; noew: + the new
    readings except the Elliott wave states (so EW's own contribution shows)."""
    base = list(FEATURES)
    mtf = base + ["q_" + x for x in MTF_RANKED] + MTF_UNRANKED + MTF_CODES
    return {"base": base, "mtf": mtf, "noew": [c for c in mtf if c not in EW_ONLY]}


def grid(quick, has_lgb):
    out = []
    lrs, leaves, leafn = ((0.04,), (15,), (400,)) if quick else ((0.03, 0.08), (7, 15, 31), (200, 800))
    for lr, lv, ln in itertools.product(lrs, leaves, leafn):
        out.append(("hgb", {"lr": lr, "leaves": lv, "leaf_n": ln, "iters": 250}))
        if has_lgb and not quick:
            out.append(("lgb", {"lr": lr, "leaves": lv, "leaf_n": ln, "iters": 250}))
    out += [("ridge", {"alpha": a}) for a in ((10.0,) if quick else (1.0, 100.0))]
    return out


class Data:
    """The model inputs as one float32 matrix (rows = universe rows since
    STUDY_FROM), so parallel workers share it (joblib memory-maps it)."""

    def __init__(self, q):
        self.u = q[q.uni & (q.date >= STUDY_FROM)]
        sets = feature_sets()
        self.cols = sets["mtf"]
        self.X = self.u[self.cols].to_numpy(dtype=np.float32)
        self.cat = np.array([c in MTF_CODES for c in self.cols])
        self.base = np.array([c in sets["base"] for c in self.cols])
        self.noew = np.array([c in sets["noew"] for c in self.cols])
        self.y = {hz: self.u[f"y{hz}"].to_numpy(dtype=np.float64) for hz in HORIZONS}
        self.dates = self.u.date.to_numpy()


def fit_predict(kind, cfg, X, y, cat, cols_mask, tr, te):
    """Fit on rows tr, predict rows te. cols_mask selects the feature set."""
    Xtr, Xte = X[tr][:, cols_mask], X[te][:, cols_mask]
    cat = cat[cols_mask]
    if kind == "ridge":
        keep = ~cat
        Xtr, Xte = Xtr[:, keep], Xte[:, keep]
        mu = np.nanmean(Xtr, axis=0)
        mu = np.where(np.isfinite(mu), mu, 0.5)
        Xtr = np.where(np.isfinite(Xtr), Xtr, mu)
        Xte = np.where(np.isfinite(Xte), Xte, mu)
        cat = None
    if kind == "hgb":
        from sklearn.ensemble import HistGradientBoostingRegressor
        model = HistGradientBoostingRegressor(
            max_iter=cfg["iters"], learning_rate=cfg["lr"], max_leaf_nodes=cfg["leaves"], min_samples_leaf=cfg["leaf_n"],
            l2_regularization=1.0, categorical_features=cat if cat is not None and cat.any() else None, random_state=0)
    elif kind == "lgb":
        import lightgbm as lgb
        model = lgb.LGBMRegressor(n_estimators=cfg["iters"], learning_rate=cfg["lr"], num_leaves=cfg["leaves"],
                                  min_child_samples=cfg["leaf_n"], subsample=0.7, subsample_freq=1, colsample_bytree=0.7,
                                  reg_lambda=1.0, random_state=0, verbose=-1, n_jobs=1)
    else:
        from sklearn.linear_model import Ridge
        model = Ridge(alpha=cfg["alpha"])
    if kind == "lgb" and cat is not None and cat.any():
        model.fit(Xtr, y[tr], categorical_feature=[int(i) for i in np.flatnonzero(cat)])
    else:
        model.fit(Xtr, y[tr])
    return model.predict(Xte)


def walk_forward(q, D, quick, jobs, has_lgb, log):
    """Out-of-sample predictions for every (model setting, horizon, feature set)."""
    from joblib import Parallel, delayed
    dates = np.array(sorted(np.unique(D.dates)))
    last_year = pd.Timestamp(dates[-1]).year
    cfgs = grid(quick, has_lgb)
    allcols = np.ones(len(D.cols), dtype=bool)
    tasks, meta = [], []
    for hz in HORIZONS:
        lab = np.isfinite(D.y[hz])
        step = {20: 3, 60: 6, 120: 10}[hz]
        keep = np.isin(D.dates, dates[::step])
        for year in range(FIRST_TEST_YEAR, last_year + 1):
            s = np.searchsorted(dates, np.datetime64(f"{year}-01-01"))
            if s >= len(dates) or s - (hz + 2) < 100:
                continue
            cut = dates[s - (hz + 2)]
            tr = np.flatnonzero(lab & keep & (D.dates <= cut))
            te = np.flatnonzero((D.dates >= np.datetime64(f"{year}-01-01")) & (D.dates < np.datetime64(f"{year + 1}-01-01")))
            for ci, (kind, cfg) in enumerate(cfgs):
                tasks.append(delayed(fit_predict)(kind, cfg, D.X, D.y[hz], D.cat, allcols, tr, te))
                meta.append((hz, ci, "mtf", te))
            # ablation: the default tree setting without the new inputs, and without only the wave states
            for fs, mask in (("base", D.base), ("noew", D.noew)):
                tasks.append(delayed(fit_predict)(cfgs[0][0], cfgs[0][1], D.X, D.y[hz], D.cat, mask, tr, te))
                meta.append((hz, 0, fs, te))
    log(f"walk-forward: {len(tasks)} fits ({len(cfgs)} settings x {len(HORIZONS)} horizons x test years, + ablation) on {jobs} workers")
    res = Parallel(n_jobs=jobs, verbose=0, max_nbytes="1M")(tasks)
    preds = {}
    for (hz, ci, fs, te), pr in zip(meta, res):
        key = (hz, ci, fs)
        if key not in preds:
            preds[key] = np.full(len(D.u), np.nan)
        preds[key][te] = pr
    preds = {k: pd.Series(v, index=D.u.index).reindex(q.index) for k, v in preds.items()}
    return preds, cfgs


FS_NAME = {"mtf": "all inputs", "noew": "without wave states", "base": "daily-AI inputs only"}


def candidates(cfgs):
    """Every model setting on all inputs, plus the default setting on the two
    smaller input sets: the feature set is chosen like any other setting."""
    return [(ci, "mtf") for ci in range(len(cfgs))] + [(0, "noew"), (0, "base")]


def select_walkforward(q, preds, cfgs, hz):
    """For each test year, use the candidate (setting + input set) with the best
    mean IC over the earlier test years only (the first year: the default)."""
    target = f"ex{hz}"
    ics = {}
    for key in candidates(cfgs):
        ic = daily_ic(q.assign(pred=preds[(hz, *key)])[["date", "pred", target]], "pred", target)
        ics[key] = ic
    years = sorted({d.year for ic in ics.values() for d in ic.index})
    chosen = pd.Series(np.nan, index=q.index)
    picks = {}
    for y in years:
        past = {ci: ic[ic.index.year < y].mean() for ci, ic in ics.items()}
        past = {k: v for k, v in past.items() if np.isfinite(v)}
        key = max(past, key=past.get) if past else (0, "mtf")
        picks[y] = key
        m = q.date.dt.year == y
        chosen[m] = preds[(hz, *key)][m]
    best_overall = max(ics, key=lambda k: ics[k].mean() if len(ics[k]) else -9)
    return chosen, picks, ics, best_overall


def pbo_cscv(ics, n_blocks=16):
    """Probability of backtest overfitting (Bailey et al. 2015) from the
    settings' monthly IC series: how often the in-sample winner ranks in the
    bottom half out of sample, over all symmetric block splits."""
    mat = pd.DataFrame({k: v.groupby(v.index.to_period("M")).mean() for k, v in ics.items()}).dropna()
    if mat.shape[1] < 2 or len(mat) < n_blocks:
        return None
    blocks = np.array_split(np.arange(len(mat)), n_blocks)
    vals = mat.to_numpy()
    logits = []
    for comb in itertools.combinations(range(n_blocks), n_blocks // 2):
        ins = np.concatenate([blocks[i] for i in comb])
        oos = np.concatenate([blocks[i] for i in range(n_blocks) if i not in comb])
        best = np.argmax(vals[ins].mean(axis=0))
        oos_perf = vals[oos].mean(axis=0)
        rank = (oos_perf < oos_perf[best]).sum() + 0.5 * ((oos_perf == oos_perf[best]).sum() - 1)
        w = (rank + 0.5) / len(oos_perf)
        logits.append(math.log(w / (1 - w)))
    return float(np.mean(np.array(logits) <= 0))


def deflated_sharpe(ret, sr_trials, n_trials):
    """Bailey & Lopez de Prado (2014): probability the true Sharpe is above
    what the best of n_trials random strategies would show."""
    x = np.asarray(ret, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 10 or n_trials < 2:
        return None, None
    sr = x.mean() / x.std(ddof=1)
    g3 = float(pd.Series(x).skew())
    g4 = float(pd.Series(x).kurt()) + 3
    v = float(np.var(sr_trials, ddof=1)) if len(sr_trials) > 1 else 0.0
    nd = NormalDist()
    gamma = 0.5772156649
    sr0 = math.sqrt(v) * ((1 - gamma) * nd.inv_cdf(1 - 1 / n_trials) + gamma * nd.inv_cdf(1 - 1 / (n_trials * math.e)))
    den = math.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    z = (sr - sr0) * math.sqrt(len(x) - 1) / den
    return float(nd.cdf(z)), float(sr)


def portfolio(q, score, hz, n=10, cost=COST):
    """Every hz sessions buy the top n by score (equal weight) at the next open,
    hold hz sessions; vs the average share. Returns per-period frame + stats."""
    fwd = "fwd20" if hz == 20 else f"fwd{hz}"
    s = q.assign(_s=score)
    s = s[s.uni & s._s.notna() & s[fwd].notna()]
    dates = np.array(sorted(s.date.unique()))[::hz]
    prev, rows = set(), []
    for d in dates:
        g = s[s.date == d]
        if len(g) < 3 * n:
            continue
        top = g.nlargest(n, "_s")
        cur = set(top.sym)
        turn = 1.0 if not prev else 1 - len(cur & prev) / n
        prev = cur
        rows.append((d, top[fwd].mean() - turn * cost, top[fwd].mean(), g[fwd].mean(), turn))
    b = pd.DataFrame(rows, columns=["d", "top", "gross", "mkt", "turn"])
    if b.empty:
        return b, {}
    per_year = 240 / hz
    years = len(b) / per_year
    cagr = lambda x: (float((1 + x).prod()) ** (1 / years) - 1) * 100  # noqa: E731
    curve = (1 + b.top).cumprod()
    dd = float((curve / curve.cummax() - 1).min() * 100)
    ex = b.top - b.mkt
    stats = {"cagr": r(cagr(b.top), 1), "gross": r(cagr(b.gross), 1), "mkt": r(cagr(b.mkt), 1),
             "sharpe": r(b.top.mean() / b.top.std(ddof=1) * math.sqrt(per_year), 2) if len(b) > 2 else None,
             "maxdd": r(dd, 1), "beat": r((ex > 0).mean() * 100, 0), "turnover": r(b.turn.mean() * 100, 0),
             "periods": int(len(b)), "hold": hz}
    return b, stats


def portfolio_variants(q, per_stock, score, hz, n=10, cost=COST):
    """The conviction top-n portfolio, held hz sessions from the next open, with
    the usual risk controls a trader would add, each measured the same way:
      none     hold to the rebalance
      atr      sell if the low touches entry - 2.5 x ATR(14) (stay in cash after)
      wave     sell at the nearest bullish wave invalidation (daily, else weekly),
               when it is 4-25% below; else the ATR stop
      regime   no stop, but stay in cash while under half of the stocks are above
               their 50-day average (a common breadth filter)
    """
    px = {s: (pd.to_datetime(f.date).to_numpy(), f.o.to_numpy(float), f.l.to_numpy(float), f.c.to_numpy(float))
          for s, f in per_stock.items()}
    s = q.assign(_s=score)
    fwd = "fwd20" if hz == 20 else f"fwd{hz}"
    s = s[s.uni & s._s.notna() & s[fwd].notna()]
    dates = np.array(sorted(s.date.unique()))[::hz]
    res = {k: [] for k in ("none", "atr", "wave", "regime")}
    prev = set()
    for d in dates:
        g = s[s.date == d]
        if len(g) < 3 * n:
            continue
        top = g.nlargest(n, "_s")
        cur = set(top.sym)
        turn = 1.0 if not prev else 1 - len(cur & prev) / n
        prev = cur
        mk = g[fwd].mean()
        outs = {"none": [], "atr": [], "wave": []}
        for _, row in top.iterrows():
            dd, o, lo, c = px[row.sym]
            i = int(np.searchsorted(dd, np.datetime64(d)))
            if i + hz >= len(c) or i + 1 >= len(c):
                continue
            entry = o[i + 1]
            atr_stop = entry - 2.5 * row.atr14 if np.isfinite(row.atr14) else -np.inf
            wave_stop = atr_stop
            for tf in ("D", "W"):
                iv, b = row.get(f"ew{tf}_invp"), row.get(f"ew{tf}_bias")
                if np.isfinite(iv) and b > 0 and 0.04 <= 1 - iv / entry <= 0.25:
                    wave_stop = iv
                    break
            end = c[i + hz] / entry - 1
            outs["none"].append(end)
            for k, stop in (("atr", atr_stop), ("wave", wave_stop)):
                path = lo[i + 1:i + hz + 1]
                hit = np.flatnonzero(path <= stop)
                if len(hit):
                    j = i + 1 + hit[0]
                    outs[k].append(min(o[j], stop) / entry - 1)
                else:
                    outs[k].append(end)
        if not outs["none"]:
            continue
        for k in ("none", "atr", "wave"):
            extra = 0.0 if k == "none" else cost / 2 * (np.mean(np.array(outs[k]) != np.array(outs["none"])))
            res[k].append((d, np.mean(outs[k]) - turn * cost - extra, mk))
        risk_on = g.mkt_breadth50.iloc[0] >= 0.5 if "mkt_breadth50" in g and np.isfinite(g.mkt_breadth50.iloc[0]) else True
        res["regime"].append((d, (np.mean(outs["none"]) - turn * cost) if risk_on else 0.0, mk))
    out = {}
    per_year = 240 / hz
    for k, rows in res.items():
        b = pd.DataFrame(rows, columns=["d", "top", "mkt"])
        if len(b) < 3:
            continue
        years = len(b) / per_year
        curve = (1 + b.top).cumprod()
        out[k] = {"cagr": r((float(curve.iloc[-1]) ** (1 / years) - 1) * 100, 1),
                  "mkt": r((float((1 + b.mkt).prod()) ** (1 / years) - 1) * 100, 1),
                  "maxdd": r(float((curve / curve.cummax() - 1).min() * 100), 1),
                  "sharpe": r(b.top.mean() / b.top.std(ddof=1) * math.sqrt(per_year), 2)}
    return out


def pick_rule(g, col, n=None, liq=None, cap=None):
    """The buy list's rule, used for today's list, the scorecard and the rule
    grid alike: per date, the n highest by col among shares with at least liq
    of median daily turnover, at most cap per sector (0 = no cap)."""
    n = LIST_N if n is None else n
    liq = LIST_LIQ_MIN if liq is None else liq
    cap = LIST_PER_SECTOR if cap is None else cap
    g = g[g.liq20 >= liq] if liq else g
    g = g.sort_values(["date", col], ascending=[True, False], kind="mergesort")
    if cap:
        g = g[g.groupby(["date", "sector"]).cumcount() < cap]
    return g[g.groupby("date").cumcount() < n]


def rule_portfolio(by, dates, fwd, mkt, hz, phase, lo=None, hi=None, cost=COST):
    """Switch to the list every hz sessions from dates[phase]; equal weight,
    bought at the next open, cost on the part that changes. by: date -> list."""
    prev, rows = set(), []
    for d in dates[phase::hz]:
        if d not in by or (lo is not None and d < lo) or (hi is not None and d >= hi):
            continue
        top = by[d]
        cur = set(top.sym)
        turn = 1.0 if not prev else 1 - len(cur & prev) / max(1, len(cur))
        prev = cur
        rows.append((d, top[fwd].mean() - turn * cost, mkt[d]))
    return pd.DataFrame(rows, columns=["d", "top", "mkt"])


def _cagr(x, hz):
    years = len(x) * hz / 240
    return (float((1 + x).prod()) ** (1 / years) - 1) * 100 if years > 0 else np.nan


def _typical(res, hz):
    """[list %/yr, average share %/yr, edge, start days ahead, start days] for
    the start day with the median edge (so the three numbers belong together)."""
    pairs = sorted((_cagr(x.top, hz), _cagr(x.mkt, hz)) for x in res if len(x) >= 2)
    if not pairs:
        return [None, None, None, 0, 0]
    pairs.sort(key=lambda z: z[0] - z[1])
    top, mk = pairs[len(pairs) // 2]
    return [r(top, 1), r(mk, 1), r(top - mk, 1), int(sum(1 for a, m in pairs if a > m)), len(pairs)]


def rule_grid(q, cost=COST):
    """Every list rule tried (hold, score, liquidity floor, sector cap, size),
    each scored over several start days in 2020-22 (where the rule was chosen)
    and 2023 on (its out-of-sample check)."""
    lo, hi = np.datetime64(RULE_CHOSEN_ON[0]), np.datetime64(RULE_CHOSEN_ON[1])
    out = []
    for hz in (20, 60):
        fwd = f"fwd{hz}"
        s = q[q.uni & q.conv.notna() & q[fwd].notna()]
        mkt = s.groupby("date")[fwd].mean()
        dates = np.array(sorted(s.date.unique()))
        for col, liq, cap, n in itertools.product(["conv", f"s{hz}"], [0, 5e5, 25e5], [0, 2], [10, 30]):
            L = pick_rule(s, col, n, liq, cap)
            by = dict(tuple(L.groupby("date")))
            rec = {"hz": hz, "score": "conviction" if col == "conv" else f"{hz}-session model", "liq": liq / 1e5, "cap": cap, "n": n,
                   "beat": r((L[fwd] > L.date.map(mkt)).mean() * 100, 1),
                   "chosen": bool(hz == LIST_HOLD and col == "conv" and liq == LIST_LIQ_MIN and cap == LIST_PER_SECTOR and n == LIST_N)}
            for tag, a, b in (("all", None, None), ("h1", lo, hi), ("h2", hi, None)):
                res = [rule_portfolio(by, dates, fwd, mkt, hz, k, a, b, cost) for k in range(0, hz, hz // 5)]
                rec[tag] = _typical(res, hz)
            out.append(rec)
    return out


def scorecard(q, score, trial_sr, n_trials, grid=None, hz=None, cost=COST):
    """The home page's accuracy numbers, in plain terms, for exactly the list
    the site shows (pick_rule on the out-of-sample conviction score), bought at
    the next open and held hz sessions.

    Per pick (every trading day's list since 2020, so no lucky start day):
    how often it rose by more than the round-trip cost, how often it beat the
    average share over the same sessions, the average return; the same for a
    share picked at random from the universe. Per holding period (a portfolio
    that switches to the new list every hz sessions, paying cost on what
    changes), from every possible start day; the typical (median) start day
    gives the curve: growth of 1 lakh, periods and calendar years ahead of the
    average share, worst period, worst fall from a peak; plus the deflated
    Sharpe ratio of the edge given every model setting and list rule tried,
    and the 2020-22 (rule chosen) / 2023-on (out of sample) split.
    Calibration: by conviction decile, how often a share beat the average."""
    hz = hz or LIST_HOLD
    fwd = f"fwd{hz}"
    s = q.assign(_s=score)
    s = s[s.uni & s._s.notna() & s[fwd].notna()].copy()
    if s.empty:
        return None
    mkt = s.groupby("date")[fwd].mean()
    s = s.assign(_mkt=s.date.map(mkt))
    dates = np.array(sorted(s.date.unique()))
    picks = pick_rule(s, "_s")
    by = dict(tuple(picks.groupby("date")))
    rand = s[s.date.isin(list(by))]
    by_day = rand.groupby("date")
    per_pick = {
        "n": int(len(picks)), "days": int(len(by)),
        "up": r((picks[fwd] > cost).mean() * 100, 1),
        "beat": r((picks[fwd] > picks._mkt).mean() * 100, 1),
        "avg": r((picks[fwd].mean() - cost) * 100, 2),
        "median": r((picks[fwd].median() - cost) * 100, 2),
        "rand_up": r(by_day[fwd].apply(lambda x: (x > cost).mean()).mean() * 100, 1),
        "rand_beat": r((rand[fwd] > rand._mkt).groupby(rand.date).mean().mean() * 100, 1),
        "mkt": r(by_day[fwd].mean().mean() * 100, 2),
        "big_loss": r((picks[fwd] < -0.10).mean() * 100, 1),
        "rand_big_loss": r(by_day[fwd].apply(lambda x: (x < -0.10).mean()).mean() * 100, 1),
    }
    per_year = 240 / hz
    grow = lambda x: float((1 + x).prod())  # noqa: E731
    dd = lambda x: float(((1 + x).cumprod() / (1 + x).cumprod().cummax() - 1).min() * 100)  # noqa: E731
    # every possible start day; the median one (by edge over the average share) is the one shown
    phases = [rule_portfolio(by, dates, fwd, mkt, hz, k, cost=cost) for k in range(hz)]
    phases = [x for x in phases if len(x) >= 4]
    edge = np.array([np.log(grow(x.top) / grow(x.mkt)) for x in phases])
    b = phases[int(np.argsort(edge)[len(edge) // 2])]
    years = len(b) / per_year
    yr = b.assign(y=pd.to_datetime(b.d).dt.year).groupby("y")
    yearly = [[int(y), r((grow(g.top) - 1) * 100, 1), r((grow(g.mkt) - 1) * 100, 1), int(len(g))] for y, g in yr]
    full_years = [x for x in yearly if x[3] >= per_year * 0.75]
    lo, hi = np.datetime64(RULE_CHOSEN_ON[0]), np.datetime64(RULE_CHOSEN_ON[1])
    split = {}
    for tag, a, z in (("chosen_on", lo, hi), ("after", hi, None)):
        top, mk, _, ahead, n_st = _typical([rule_portfolio(by, dates, fwd, mkt, hz, k, a, z, cost) for k in range(hz)], hz)
        split[tag] = {"from": str(a)[:10], "to": str(z)[:10] if z is not None else None,
                      "top": top, "mkt": mk, "ahead": ahead, "starts": n_st}
    n_rules = len(grid) if grid else 1
    dsr, _ = deflated_sharpe(b.top - b.mkt, trial_sr, max(2, n_trials + n_rules - 1))
    dec = np.minimum((s.groupby("date")._s.rank(pct=True) * 10).astype(int), 9)
    cal = s.assign(dec=dec).groupby("dec").apply(lambda g: pd.Series({
        "beat": (g[fwd] > g._mkt).mean() * 100, "up": (g[fwd] > cost).mean() * 100}))
    axis = np.array(sorted(q.date.unique()))
    ends = [axis[min(len(axis) - 1, int(np.searchsorted(axis, d)) + hz)] for d in b.d]
    idx = None
    if INDEX_PATH.exists():
        ix = pd.read_csv(INDEX_PATH).drop_duplicates("published_date", keep="last")
        ix = ix.set_index(pd.to_datetime(ix.published_date)).close.astype(float).sort_index()
        a0, a1 = ix.asof(pd.Timestamp(b.d.iloc[0])), ix.asof(pd.Timestamp(ends[-1]))
        if np.isfinite(a0) and np.isfinite(a1) and a0 > 0:
            idx = r(a1 / a0, 2)
    rank_h1 = None
    if grid:
        order = sorted(grid, key=lambda x: -(x["h1"][2] if x["h1"][2] is not None else -99))
        rank_h1 = next((k for k, x in enumerate(order, 1) if x["chosen"]), None)
    return {
        "hz": hz, "n": LIST_N, "max_per_sector": LIST_PER_SECTOR, "liq_min": LIST_LIQ_MIN / 1e5, "cost": cost * 100,
        "from": pd.Timestamp(dates[0]).strftime("%Y-%m-%d"), "to": pd.Timestamp(ends[-1]).strftime("%Y-%m-%d"),
        "start": pd.Timestamp(b.d.iloc[0]).strftime("%Y-%m-%d"),
        "last_list": pd.Timestamp(dates[-1]).strftime("%Y-%m-%d"),
        "per_pick": per_pick,
        "periods": {"n": int(len(b)), "beat": r((b.top > b.mkt).mean() * 100, 0), "up": r((b.top > 0).mean() * 100, 0),
                    "worst": r(b.top.min() * 100, 1), "worst_mkt": r(b.mkt.min() * 100, 1),
                    "best": r(b.top.max() * 100, 1), "avg": r(b.top.mean() * 100, 2), "avg_mkt": r(b.mkt.mean() * 100, 2)},
        "growth": {"top": r(grow(b.top), 2), "mkt": r(grow(b.mkt), 2), "index": idx,
                   "cagr": r(_cagr(b.top, hz), 1), "cagr_mkt": r(_cagr(b.mkt, hz), 1), "years": r(years, 1),
                   "start_lo": r(min(grow(x.top) for x in phases), 2), "start_hi": r(max(grow(x.top) for x in phases), 2),
                   "starts": len(phases), "starts_ahead": int((edge > 0).sum())},
        "drawdown": {"top": r(dd(b.top), 1), "mkt": r(dd(b.mkt), 1)},
        "years": yearly, "years_beat": sum(1 for x in full_years if x[1] > x[2]), "years_n": len(full_years),
        "split": split, "rules_tried": n_rules, "rank_h1": rank_h1,
        "dsr": r(dsr, 3),
        "calibration": {"beat": rlist(cal.beat.reindex(range(10)).to_numpy(), 1), "up": rlist(cal.up.reindex(range(10)).to_numpy(), 1)},
        # growth of 100: a point at each switch date, the last one when the final holding ended
        "curve": {"d": [pd.Timestamp(x).strftime("%Y-%m-%d") for x in list(b.d) + [ends[-1]]],
                  "top": rlist(np.r_[100, (1 + b.top).cumprod().to_numpy() * 100], 1),
                  "mkt": rlist(np.r_[100, (1 + b.mkt).cumprod().to_numpy() * 100], 1)},
        "grid": grid,
    }


# ---------------------------------------------------------------- 5. today's list
def final_models(q, D, cfgs, best, jobs):
    """Refit each horizon's best setting on every labelled row; score the latest day."""
    from joblib import Parallel, delayed
    last = q.date.max()
    te = np.flatnonzero(D.dates == np.datetime64(last))
    allcols = np.ones(len(D.cols), dtype=bool)
    tasks, cut = [], {}
    for hz in HORIZONS:
        lab = np.isfinite(D.y[hz])
        dates = np.array(sorted(np.unique(D.dates[lab])))
        step = {20: 3, 60: 6, 120: 10}[hz]
        tr = np.flatnonzero(lab & np.isin(D.dates, dates[::step]))
        cut[hz] = pd.Timestamp(dates[-1]).strftime("%Y-%m-%d")
        ci, fs = best[hz]
        kind, cfg = cfgs[ci]
        mask = {"mtf": allcols, "noew": D.noew, "base": D.base}[fs]
        tasks.append(delayed(fit_predict)(kind, cfg, D.X, D.y[hz], D.cat, mask, tr, te))
    res = Parallel(n_jobs=min(jobs, len(tasks)), max_nbytes="1M")(tasks)
    today = D.u.iloc[te]
    out = today[["sym", "sector", "c", "liq20", "atr14", "date"]].copy()
    for hz, pr in zip(HORIZONS, res):
        out[f"s{hz}"] = pd.Series(pr, index=today.index).rank(pct=True)
    out["conv"] = out[[f"s{h}" for h in HORIZONS]].mean(axis=1)
    return out, cut


def trade_plan(row, ew):
    """Entry / stop / target from the wave counts (daily, then weekly), else ATR."""
    c = float(row.c)
    atr = float(row.atr14) if np.isfinite(row.atr14) else c * 0.03
    stops, targets, src = [], [], []
    for tf in ("D", "W"):
        x = ew.get(tf) or {}
        pr = x.get("primary") or {}
        if pr and pr.get("bias", 0) > 0:
            inv = pr.get("invalid")
            if inv and 0.04 <= 1 - inv / c <= 0.25:
                stops.append((inv, tf))
            for tg in pr.get("targets") or []:
                if tg and tg > c * 1.02:
                    targets.append((tg, tf))
    if stops:
        stop, s_src = max(stops)                   # the tightest valid wave stop
    else:
        stop, s_src = c - 2.5 * atr, "ATR"
    risk = c - stop
    if targets:
        tgt, t_src = min(targets)                  # the nearest wave target
    else:
        tgt, t_src = c + 2 * risk, "2R"
    src = f"stop: {s_src if s_src == 'ATR' else TF_NAME[s_src] + ' wave'}, target: {t_src if t_src == '2R' else TF_NAME[t_src] + ' wave'}"
    return {"entry": r(c), "stop": r(stop), "target": r(tgt), "risk": r(risk / c * 100, 1),
            "reward": r((tgt / c - 1) * 100, 1), "rr": r((tgt - c) / risk, 2) if risk > 0 else None, "src": src}


def update_log(path, last, picks):
    fields = ["date", "rank", "symbol", "sector", "close", "conviction", "stop", "target", "logged_at_utc"]
    rows = []
    if path.exists():
        with path.open(newline="") as fh:
            rows = list(csv.DictReader(fh))
    if rows and max(x["date"] for x in rows) > last:
        return
    rows = [x for x in rows if x["date"] != last]
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for k, x in enumerate(picks, 1):
        rows.append({"date": last, "rank": k, "symbol": x["s"], "sector": x["sec"], "close": x["plan"]["entry"],
                     "conviction": x["conv"], "stop": x["plan"]["stop"], "target": x["plan"]["target"], "logged_at_utc": now})
    with path.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def live_record(q, path):
    if not path.exists():
        return {"days": 0}
    log = pd.read_csv(path)
    if log.empty:
        return {"days": 0}
    log["date"] = pd.to_datetime(log.date)
    look = q[["sym", "date", "ex20", "ex60"]].rename(columns={"sym": "symbol"})
    m = log.merge(look, on=["symbol", "date"], how="left")
    out = {"days": int(log.date.nunique()), "since": log.date.min().strftime("%Y-%m-%d")}
    for hz in (20, 60):
        d = m[m[f"ex{hz}"].notna()].groupby("date")[f"ex{hz}"].mean()
        out[f"ex{hz}"] = r(d.mean() * 100, 2) if len(d) else None
        out[f"n{hz}"] = int(len(d))
    return out


# ---------------------------------------------------------------- main
def main(args):
    t0 = time.time()
    log = lambda m: print(f"[{time.time() - t0:6.0f}s] {m}", flush=True)  # noqa: E731
    has_lgb = importlib.util.find_spec("lightgbm") is not None and not args.no_lgb
    jobs = args.jobs or os.cpu_count() or 2

    p, per_stock = build_panel()
    log(f"panel {len(p):,} rows, {p.sym.nunique()} shares")
    feats, trades = run_features(per_stock, jobs)
    log(f"point-in-time Elliott + multi-timeframe features: {len(feats):,} rows, {len(trades):,} wave trades")
    q = build(p, feats)
    del feats

    # market level (equal weight, all shares 20+ sessions old) for trade excess returns
    s = p[(p.age >= 20) & p.eff.notna()]
    mkt_level = (1 + s.groupby("date").eff.mean() / 100).cumprod()

    ew_ev = ew_evidence(q)
    tr_ev = trade_evidence(trades, mkt_level)
    log("Elliott evidence done")

    # single-reading ICs for the new readings (like the "methods" table on the site)
    methods = []
    base_rows = q[q.uni & (q.date.dt.year >= FIRST_TEST_YEAR)]
    for col in MTF_UNRANKED + ["ewoD", "ewoW", "ewoM", "rsiW", "faberM", "mom12_1M", "ewD_score", "ewW_score"]:
        rec = {"key": col, "name": MTF_LABELS[col]}
        for hz in HORIZONS:
            ic = daily_ic(base_rows, col, f"ex{hz}")
            yearly = ic.groupby(ic.index.year).mean()
            rec[f"ic{hz}"] = r(ic.mean(), 3)
            rec[f"pos{hz}"] = f"{int((yearly > 0).sum())}/{len(yearly)}"
        methods.append(rec)

    D = Data(q)
    log(f"model matrix {D.X.shape[0]:,} rows x {D.X.shape[1]} inputs")
    preds, cfgs = walk_forward(q, D, args.quick, jobs, has_lgb, log)
    log("walk-forward done")
    model_ev, chosen, best = {}, {}, {}
    n_trials = len(candidates(cfgs)) * len(HORIZONS)
    for hz in HORIZONS:
        ch, picks, ics, bo = select_walkforward(q, preds, cfgs, hz)
        chosen[hz], best[hz] = ch, bo
        ic_sel = daily_ic(q.assign(pred=ch)[["date", "pred", f"ex{hz}"]], "pred", f"ex{hz}")
        ic_base = daily_ic(q.assign(pred=preds[(hz, 0, "base")])[["date", "pred", f"ex{hz}"]], "pred", f"ex{hz}")
        ic_noew = daily_ic(q.assign(pred=preds[(hz, 0, "noew")])[["date", "pred", f"ex{hz}"]], "pred", f"ex{hz}")
        ic_mtf0 = ics[(0, "mtf")]
        cfg_rows = [{"model": cfgs[ci][0], "cfg": cfgs[ci][1], "inputs": FS_NAME[fs], "ic": r(ics[(ci, fs)].mean(), 4)}
                    for ci, fs in candidates(cfgs)]
        model_ev[hz] = {
            "ic": r(ic_sel.mean(), 4), "ic_by_year": [[int(y), r(v, 4)] for y, v in ic_sel.groupby(ic_sel.index.year).mean().items()],
            "ablation": {"with_ew": r(ic_mtf0.mean(), 4), "no_ew_states": r(ic_noew.mean(), 4), "without_ew": r(ic_base.mean(), 4),
                         "years_better": int((ic_mtf0.groupby(ic_mtf0.index.year).mean() > ic_base.groupby(ic_base.index.year).mean()).sum()),
                         "years": int(ic_mtf0.index.year.nunique())},
            "chosen_by_year": {int(y): f"{cfgs[c][0]} {cfgs[c][1]}, {FS_NAME[fs]}" for y, (c, fs) in picks.items()},
            "final": {"model": cfgs[bo[0]][0], "cfg": cfgs[bo[0]][1], "inputs": FS_NAME[bo[1]]},
            "settings": cfg_rows, "pbo": r(pbo_cscv(ics), 3),
        }
        ab = model_ev[hz]["ablation"]
        log(f"h={hz}: selected IC {model_ev[hz]['ic']} | all inputs {ab['with_ew']}, without wave states {ab['no_ew_states']}, daily-AI inputs only {ab['without_ew']} | PBO {model_ev[hz]['pbo']}")

    # conviction = mean within-day rank of the three horizons' out-of-sample scores
    ranks = [q.assign(x=chosen[h])[["date", "x"]].groupby("date").x.rank(pct=True) for h in HORIZONS]
    conv = pd.concat(ranks, axis=1).mean(axis=1)
    q["conv"] = conv
    conv_ev, trial_srs = {}, {}
    for hz in HORIZONS:
        ic = daily_ic(q[["date", "conv", f"ex{hz}"]], "conv", f"ex{hz}")
        s_q = q[q.uni & q.conv.notna() & q[f"ex{hz}"].notna()]
        dec = s_q.assign(dec=np.minimum((s_q.groupby("date").conv.rank(pct=True) * 10).astype(int), 9))
        dmean = dec.groupby(["date", "dec"])[f"ex{hz}"].mean().groupby("dec").mean() * 100
        b, st = portfolio(q, q.conv, hz)
        # Sharpe of every setting's own top-10 portfolio, for the deflated Sharpe ratio
        trial_sr = []
        for key in candidates(cfgs):
            bb, ss = portfolio(q, preds[(hz, *key)], hz)
            if len(bb) > 2:
                trial_sr.append(bb.top.mean() / bb.top.std(ddof=1))
        trial_srs[hz] = trial_sr
        dsr, sr = deflated_sharpe(b.top - b.mkt if len(b) else [], trial_sr, max(2, n_trials)) if len(b) else (None, None)
        st["dsr"] = r(dsr, 3)
        st["variants"] = portfolio_variants(q, per_stock, q.conv, hz)
        conv_ev[hz] = {"ic": r(ic.mean(), 4), "deciles": rlist(dmean.reindex(range(10)).to_numpy(), 2),
                       "ic_by_year": [[int(y), r(v, 4)] for y, v in ic.groupby(ic.index.year).mean().items()],
                       "portfolio": st,
                       "curve": {"d": [pd.Timestamp(x).strftime("%Y-%m-%d") for x in b.d], "top": rlist((1 + b.top).cumprod() * 100, 1),
                                 "mkt": rlist((1 + b.mkt).cumprod() * 100, 1)} if len(b) else None}
        log(f"conviction h={hz}: IC {conv_ev[hz]['ic']}, top-10 {st.get('cagr')}%/yr after costs vs avg {st.get('mkt')}%, DSR {st.get('dsr')}")
        log("   risk controls: " + ", ".join(f"{k} {v['cagr']}%/yr (max dd {v['maxdd']}%)" for k, v in st["variants"].items()))

    if args.dump:
        # the out-of-sample scores, for your own research on list rules (not used by the site)
        keep = ["date", "sym", "sector", "uni", "liq20", "liq_rank", "mkt_breadth50"] + [f"fwd{h}" for h in HORIZONS] + ["conv"]
        q[keep].assign(**{f"s{h}": chosen[h] for h in HORIZONS}).to_pickle(args.dump)
        Path(str(args.dump) + ".trials.json").write_text(json.dumps({"n_trials": n_trials, "sr": {str(h): v for h, v in trial_srs.items()}}, default=float))
        log(f"wrote {args.dump}")

    # the home page's plain-language scorecard: exactly the list rule shown, out of sample
    for h in HORIZONS:
        q[f"s{h}"] = chosen[h]
    grid = rule_grid(q)
    log(f"list rules: {len(grid)} tried")
    home = scorecard(q, q.conv, trial_srs[LIST_HOLD], n_trials, grid)
    if home:
        pp, gr, sp = home["per_pick"], home["growth"], home["split"]
        log(f"scorecard (hold {LIST_HOLD}): {pp['up']}% of picks rose > {COST * 100:.0f}% (random share {pp['rand_up']}%), "
            f"{pp['beat']}% beat the average share (random {pp['rand_beat']}%); 1 lakh -> {gr['top']} lakh vs {gr['mkt']} "
            f"({gr['cagr']}%/yr vs {gr['cagr_mkt']}%), {gr['starts_ahead']}/{gr['starts']} start days ahead; "
            f"2020-22 {sp['chosen_on']['top']} vs {sp['chosen_on']['mkt']}, 2023- {sp['after']['top']} vs {sp['after']['mkt']}; "
            f"rank in 2020-22 {home['rank_h1']}/{home['rules_tried']}; DSR {home['dsr']}")

    # today's list
    today, cut = final_models(q, D, cfgs, best, jobs)
    last = q.date.max()
    last_s = last.strftime("%Y-%m-%d")
    cand = pick_rule(today, "conv")
    analyses = {}
    for sym, f in per_stock.items():
        if sym in set(today.sym):
            analyses[sym] = E.analyze(f[["date", "o", "h", "l", "c", "amt"]])
    picks = []
    for _, row in cand.iterrows():
        ew = analyses.get(row.sym, {})
        bull = sum(1 for tf in ("D", "W", "M") if (ew.get(tf) or {}).get("primary") and ew[tf]["primary"]["bias"] > 0)
        bear = sum(1 for tf in ("D", "W", "M") if (ew.get(tf) or {}).get("primary") and ew[tf]["primary"]["bias"] < 0)
        picks.append({"s": row.sym, "sec": row.sector, "c": r(row.c), "conv": int(round(row.conv * 98 + 1)),
                      "h": {str(h): int(round(row[f"s{h}"] * 98 + 1)) for h in HORIZONS},
                      "ew": {tf: ew_brief(ew.get(tf)) for tf in ("D", "W", "M")}, "bull": bull, "bear": bear,
                      "plan": trade_plan(row, ew)})
    # every scored share's conviction + wave states (the site's deep table)
    allrows = []
    for _, row in today.sort_values("conv", ascending=False).iterrows():
        ew = analyses.get(row.sym, {})
        allrows.append({"s": row.sym, "sec": row.sector, "conv": int(round(row.conv * 98 + 1)),
                        "h": [int(round(row[f"s{h}"] * 98 + 1)) for h in HORIZONS],
                        "ew": [((ew.get(tf) or {}).get("primary") or {}).get("code") for tf in ("D", "W", "M")],
                        "liq": bool(row.liq20 >= LIST_LIQ_MIN)})
    log_path = OUT / "deep-picks-log.csv"
    OUT.mkdir(parents=True, exist_ok=True)
    if args.log:
        update_log(log_path, last_s, picks)

    regime = {}
    if SIGNAL_LOG.exists():
        sl = pd.read_csv(SIGNAL_LOG)
        if len(sl):
            x = sl.iloc[-1]
            regime = {"date": str(x.date), "score": int(x.score), "flow": r(x.money_flow_10d, 1)}

    payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "last_date": last_s, "mode": "quick" if args.quick else "full", "runtime_s": int(time.time() - t0),
        "jobs": jobs, "lightgbm": has_lgb, "regime": regime,
        "horizons": list(HORIZONS), "trained_through": cut, "n_settings": len(candidates(cfgs)),
        "picks": picks, "all": allrows,
        "states": {c: {"label": v[0], "bias": v[1], "next": v[2]} for c, v in E.STATES.items()},
        "ew_evidence": ew_ev, "trade_evidence": tr_ev, "trade_rules": {"hold": TRADE_HOLD, "min_score": TRADE_MIN_SCORE, "cost": COST * 100},
        "methods": methods, "models": model_ev, "conviction": conv_ev, "halves": {"h1": f"{STUDY_FROM[:4]}–{int(SPLIT[:4]) - 1}", "h2": f"{SPLIT[:4]}–{last_s[:4]}"},
        "live": live_record(q, log_path), "home": home,
    }
    (OUT / "deep-latest.json").write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False, default=_json))
    (OUT / "REPORT.md").write_text(report(payload))
    log(f"wrote {OUT / 'deep-latest.json'} and REPORT.md: {len(picks)} picks")


def _json(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    raise TypeError(type(o))


def ew_brief(x):
    if not x or not x.get("primary"):
        return None
    pr = x["primary"]
    return {"code": pr["code"], "score": pr["score"], "targets": pr["targets"], "invalid": pr["invalid"], "deg": pr["deg"],
            "alt": (x.get("alt") or {}).get("code")}


# ---------------------------------------------------------------- report
def report(P):
    L = []
    w = L.append
    w(f"# Deep research report: data through {P['last_date']}\n")
    w(f"Generated {P['generated_at']} ({P['mode']} run, {P['n_settings']} model settings, {P['runtime_s'] // 60} min on {P['jobs']} workers). "
      "Everything below is measured walk-forward, without look-ahead: each number comes from data that was not used to make the decision it scores.\n")
    hm = P.get("home")
    if hm:
        pp, g, mo, sp = hm["per_pick"], hm["growth"], hm["periods"], hm["split"]
        w("## In plain words: how accurate is the list?\n")
        w(f"The list rule (top {hm['n']} by conviction, at least {hm['liq_min']:g} lakh median daily turnover, at most {hm['max_per_sector']} per sector, "
          f"held {hm['hz']} sessions), tested on every trading day from {hm['from']} to {hm['last_list']} ({pp['n']:,} picks), bought at the next open, "
          f"{hm['cost']}% cost, with models that never saw the year they were scored on:\n")
        w(f"- **{pp['beat']}%** of picks beat the average share over the holding period (a random share: {pp['rand_beat']}%).")
        w(f"- **{pp['up']}%** rose more than {hm['cost']}% (a random share: {pp['rand_up']}%); {pp['big_loss']}% lost more than 10% (random: {pp['rand_big_loss']}%).")
        w(f"- Average pick **{pp['avg']}%** per holding period after costs; the average share {pp['mkt']}%.")
        ix = f" and Rs {g['index']} lakh in the NEPSE index" if g.get("index") else ""
        w(f"- Rs 1 lakh became **Rs {g['top']} lakh** vs Rs {g['mkt']} lakh in the average share{ix} "
          f"({g['cagr']}% vs {g['cagr_mkt']}% a year; the median of {g['starts']} start days, {g['starts_ahead']} of them ahead; range Rs {g['start_lo']}–{g['start_hi']} lakh).")
        w(f"- Ahead of the average share in {hm['years_beat']} of {hm['years_n']} years and {mo['beat']}% of holding periods; {100 - mo['up']:.0f}% of periods lost money; "
          f"worst period {mo['worst']}%; worst fall from a peak {hm['drawdown']['top']}% (average share {hm['drawdown']['mkt']}%).")
        w(f"- The rule was chosen from {hm['rules_tried']} list rules on {sp['chosen_on']['from'][:4]}–{int(sp['chosen_on']['to'][:4]) - 1} only "
          f"(rank there now: {hm['rank_h1']}): {sp['chosen_on']['top']}% vs {sp['chosen_on']['mkt']}% a year. "
          f"Out of sample since {sp['after']['from'][:4]}: **{sp['after']['top']}% vs {sp['after']['mkt']}%** a year ({sp['after']['ahead']} of {sp['after']['starts']} start days ahead).")
        w(f"- Deflated Sharpe of the edge: {hm['dsr']} (above 0.95 is convincing).\n")
        if hm.get("grid"):
            w("### Every list rule tried (per year after costs, list vs average share on the start day with the median edge; then the edge and how many start days were ahead)\n")
            w("| Hold | Score | Min turnover | Per sector | Size | Picks beat avg | 2020-22 | 2023- | All |")
            w("|---|---|---|---|---|---|---|---|---|")
            cell = lambda x: f"{x[0]} vs {x[1]} ({x[2]:+}, {x[3]}/{x[4]})" if x[2] is not None else "–"  # noqa: E731
            for x in hm["grid"]:
                w(f"| {x['hz']}{' **(chosen)**' if x['chosen'] else ''} | {x['score']} | {x['liq']:g} lakh | {x['cap'] or 'any'} | {x['n']} | {x['beat']}% | "
                  f"{cell(x['h1'])} | {cell(x['h2'])} | {cell(x['all'])} |")
            w("")
    w("## Today's list\n")
    w("| # | Stock | Sector | Close | Conviction | 20/60/120 | Waves D · W · M | Stop | Target | R:R |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for k, x in enumerate(P["picks"], 1):
        ew = " · ".join((x["ew"][tf] or {}).get("code") or "–" for tf in ("D", "W", "M"))
        pl = x["plan"]
        w(f"| {k} | {x['s']} | {x['sec']} | {x['c']} | {x['conv']} | {x['h']['20']}/{x['h']['60']}/{x['h']['120']} | {ew} | "
          f"{pl['stop']} (−{pl['risk']}%) | {pl['target']} (+{pl['reward']}%) | {pl['rr']} |")
    w("\nWave codes: " + "; ".join(f"**{c}** {v['label']}" for c, v in P["states"].items()) + ".\n")
    w("## Does the model ensemble work?\n")
    w("| Horizon | Out-of-sample IC | All inputs | Without wave states | Daily-AI inputs only | PBO | Top-10 after costs | Average share | Max drawdown | Deflated Sharpe |")
    w("|---|---|---|---|---|---|---|---|---|---|")
    for hz in P["horizons"]:
        m, c = P["models"][hz], P["conviction"][hz]
        st, ab = c["portfolio"], m["ablation"]
        w(f"| {hz} sessions | {m['ic']} (conviction {c['ic']}) | {ab['with_ew']} | {ab['no_ew_states']} | {ab['without_ew']} | {m['pbo']} | "
          f"{st.get('cagr')}%/yr | {st.get('mkt')}%/yr | {st.get('maxdd')}% | {st.get('dsr')} |")
    w("\nFinal models: " + "; ".join(f"{hz} sessions: {P['models'][hz]['final']['model']} {P['models'][hz]['final']['cfg']} on {P['models'][hz]['final']['inputs']}" for hz in P["horizons"]) + ".\n")
    w("\n### Risk controls on the conviction top 10\n")
    w("| Horizon | No stop | 2.5 ATR stop | Wave-invalidation stop | Breadth filter (cash when < 50% above 50-day) |")
    w("|---|---|---|---|---|")
    for hz in P["horizons"]:
        v = P["conviction"][hz]["portfolio"].get("variants", {})
        cell = lambda k: f"{v[k]['cagr']}%/yr, dd {v[k]['maxdd']}%" if k in v else "–"  # noqa: E731
        w(f"| {hz} sessions | {cell('none')} | {cell('atr')} | {cell('wave')} | {cell('regime')} |")
    w("\nIC = average daily rank correlation with the return vs the average share (0 = no skill). PBO = probability that the "
      "best setting in-sample is below median out of sample (under 0.5 is good). Deflated Sharpe = probability the "
      "portfolio's edge over the average share is real after accounting for every setting tried (above 0.95 is convincing).\n")
    w("## Elliott Wave states: what followed on NEPSE\n")
    for tf in ("D", "W", "M"):
        w(f"### {TF_NAME[tf].title()} counts\n")
        w(f"| State | Textbook | Share of days | 20 sessions ({P['halves']['h1']} / {P['halves']['h2']}) | 60 sessions | 120 sessions | Verdict (60) |")
        w("|---|---|---|---|---|---|---|")
        for code, rec in P["ew_evidence"][tf].items():
            cell = lambda hz: f"{rec[f'h{hz}']['h1']['ex']} / {rec[f'h{hz}']['h2']['ex']} (n {rec[f'h{hz}']['h1']['n']}+{rec[f'h{hz}']['h2']['n']})"  # noqa: E731
            w(f"| {code} {rec['label']} | {'bullish' if rec['bias'] > 0 else 'bearish'} | {rec['share']}% | {cell(20)} | {cell(60)} | {cell(120)} | {rec['h60']['verdict']} |")
        w("")
    w("Numbers are % vs the average share, from the next open, for the first day each state appeared. "
      "A verdict needs both periods to agree.\n")
    w("## Trading the bullish counts (target / invalidation / time limit)\n")
    w("| Timeframe | State | Trades | Hit target | Stopped | Avg return | Avg share same days | Excess | Avg R | Median days | Verdict |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for tf, recs in P["trade_evidence"].items():
        for code, x in recs.items():
            w(f"| {TF_NAME[tf]} | {code} | {x['n']} | {x['win']}% | {x['stop']}% | {x['ret']}% | {x['mkt']}% | {x['ex']}% | {x['R']} | {x['days']} | {x['verdict']} |")
    w(f"\nBuy at the next open after a bullish count appears (fit ≥ {P['trade_rules']['min_score']}); sell at the first of its "
      f"Fibonacci target, its invalidation level, or a time limit ({', '.join(f'{TF_NAME[k]} {v}' for k, v in P['trade_rules']['hold'].items())} sessions); "
      f"{P['trade_rules']['cost']}% round-trip cost.\n")
    w("## Single readings (rank correlation with the return vs the average share)\n")
    w("| Reading | 20 sessions | 60 | 120 |")
    w("|---|---|---|---|")
    for m in P["methods"]:
        w(f"| {m['name']} | {m['ic20']} ({m['pos20']} yrs +) | {m['ic60']} ({m['pos60']}) | {m['ic120']} ({m['pos120']}) |")
    w("\n_Past behaviour, not advice. Prices and turnover only: no earnings, dividends or news._\n")
    return "\n".join(L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--quick", action="store_true", help="small model grid (a check, ~10 min)")
    ap.add_argument("--jobs", type=int, default=0, help="parallel workers (default: all cores)")
    ap.add_argument("--no-lgb", action="store_true", help="skip LightGBM even if installed")
    ap.add_argument("--log", action="store_true", help="upsert today's list into data/deep/deep-picks-log.csv")
    ap.add_argument("--dump", default=None, help="also save the out-of-sample scores to this pickle (research)")
    main(ap.parse_args())
