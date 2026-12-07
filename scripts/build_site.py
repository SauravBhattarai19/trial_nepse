"""Build the site into _site/: the static pages plus the data they read.

  python scripts/build_site.py          # build _site/
  python scripts/build_site.py --log    # also record today's plan in data/plan-log.csv (CI)

Writes
  _site/data/plan.json       today's stance, the model portfolio and its actions,
                             every rated share, sectors and the track record
  _site/data/market.json     NEPSE, the stance and its money-flow readings, breadth (chart)
  _site/data/s/<SYM>.json    one file per share: 3 years of adjusted prices, score
                             history, the model portfolio's trades in it

The engine (rules, model, portfolio) is scripts/invest.py.
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import invest as I  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE_SRC = ROOT / "site"
OUT_DIR = ROOT / "_site"
LOG_PATH = ROOT / "data" / "plan-log.csv"
STOCK_DAYS = 750            # sessions of price history per share file (~3 years)
MARKET_FROM = "2012-01-01"  # market chart start
ASSETS = ("style.css", "app.js", "charttools.js", "vendor/lightweight-charts.standalone.production.js")

f2 = lambda x: I.finite(x, 2)  # noqa: E731
f4 = lambda x: I.finite(x, 4)  # noqa: E731


def pct(x, d=1):
    return I.finite(None if x is None else 100 * x, d)


def stamp_assets(out_dir: Path):
    """Add ?v=<content hash> to the page's script/style links so a browser never
    pairs a cached app.js with a new page (GitHub Pages caches for a while)."""
    page = out_dir / "index.html"
    html = page.read_text()
    for name in ASSETS:
        digest = hashlib.sha1((out_dir / name).read_bytes()).hexdigest()[:10]
        for attr in ("href", "src"):
            html = html.replace(f'{attr}="{name}"', f'{attr}="{name}?v={digest}"')
    page.write_text(html)


# ----------------------------------------------------------------- pieces
def stance_payload(M):
    s = M["stance"]
    last = s.iloc[-1]
    level = int(round(last * 3))
    # when did the current level start?
    change = s.ne(s.shift()).cumsum()
    since = s.index[change == change.iloc[-1]][0]
    sessions = int((change == change.iloc[-1]).sum())
    readings = []
    for n in I.MF_WINDOWS:
        v, on = M[f"mf{n}"].iloc[-1], int(M[f"on{n}"].iloc[-1])
        readings.append({"n": n, "mf": f4(v), "on": on})
    # every change of level since 2013 (for the timeline)
    hist = s[s.index >= "2013-01-01"]
    changes = hist[hist.ne(hist.shift())]
    return {
        "invested": f4(last), "level": level, "since": since, "sessions": sessions,
        "readings": readings, "on": I.MF_ON, "off": I.MF_OFF,
        "changes": [[d, f4(v)] for d, v in changes.items()],
    }


def nepse_fwd(M, h=20):
    """NEPSE's move from the next session's open (close before 2018) to the close h sessions later."""
    c = M["nepse"].ffill()
    return c.shift(-h) / c.shift(-1) - 1


def stance_evidence(M):
    """What NEPSE did over the next month at each stance level (2013 on)."""
    f = nepse_fwd(M, 20)
    lv = (M["stance"] * 3).round()
    out = []
    m = (M.index >= "2013-01-01") & f.notna()
    for k in range(4):
        sel = m & (lv == k)
        if sel.sum() == 0:
            continue
        out.append({"level": k, "days": int(sel.sum()), "share": f4(sel.sum() / m.sum()),
                    "avg": pct(f[sel].mean(), 2), "up": pct((f[sel] > 0).mean(), 0)})
    allr = f[m]
    return {"levels": out, "all_avg": pct(allr.mean(), 2), "all_up": pct((allr > 0).mean(), 0)}


def score_evidence(X):
    """Out-of-sample: 60-session return vs the average rated share, by score band (2017 on)."""
    T = X[(X["date"] >= I.BACKTEST_FROM) & X["fwd_ex"].notna() & X["score"].notna()].copy()
    T["band"] = np.minimum(T["score"] // 10, 9).astype(int)
    rows = []
    for b, g in T.groupby("band"):
        rows.append({"band": int(b), "n": int(len(g)), "ex": pct(g["fwd_ex"].mean(), 2),
                     "beat": pct((g["fwd_ex"] > 0).mean(), 0), "up": pct((g["fwd"] > 0).mean(), 0)})
    ic = T.groupby("date").apply(lambda g: g["score"].corr(g["fwd"], method="spearman"))
    yearly = ic.groupby(ic.index.str[:4]).mean()
    top, bot = T[T["score"] >= I.BUY_AT], T[T["score"] < I.SELL_BELOW]
    return {
        "bands": rows,
        "ic": f4(ic.mean()), "ic_years": {k: f4(v) for k, v in yearly.items()},
        "buy_beat": pct((top["fwd_ex"] > 0).mean(), 0), "sell_beat": pct((bot["fwd_ex"] > 0).mean(), 0),
        "buy_ex": pct(top["fwd_ex"].mean(), 2), "sell_ex": pct(bot["fwd_ex"].mean(), 2),
        "from": T["date"].min(), "to": T["date"].max(),
    }


def trade_stats(trades):
    if not trades:
        return {}
    t = pd.DataFrame(trades)
    wins = t[t["ret"] > 0]
    why = t["why"].value_counts().to_dict()
    return {
        "n": int(len(t)), "win": pct((t["ret"] > 0).mean(), 0), "avg": pct(t["ret"].mean(), 2),
        "avg_win": pct(wins["ret"].mean(), 1), "avg_loss": pct(t.loc[t["ret"] <= 0, "ret"].mean(), 1),
        "median_days": int(t["days"].median()), "best": pct(t["ret"].max(), 1), "worst": pct(t["ret"].min(), 1),
        "why": {k: int(v) for k, v in why.items()},
    }


def curve(eq, base=100):
    eq = eq.dropna()
    return [f2(v) for v in (eq / eq.iloc[0] * base)]


def record_payload(L, M, X, plan, always):
    D = L["D"]
    nep = M["nepse"].ffill()
    nep = nep[nep.index >= I.BACKTEST_FROM]
    dates = list(plan["equity"].index)
    pp, pa, pn = I.perf(plan["equity"]), I.perf(always["equity"]), I.perf(nep)
    years = sorted(set(pp["years"]) | set(pn["years"]))
    split = SPLIT

    def part(eq, lo, hi):
        e = eq[(eq.index >= lo) & (eq.index < hi)]
        return I.perf(e)["cagr"] if len(e) > 20 else None

    halves = []
    for lo, hi, lab in ((I.BACKTEST_FROM, split, "2017–2020"), (split, "2100", "2021–now")):
        halves.append({"label": lab, "plan": pct(part(plan["equity"], lo, hi)),
                       "always": pct(part(always["equity"], lo, hi)), "nepse": pct(part(nep, lo, hi))})
    recent = sorted(plan["trades"], key=lambda t: t["sell_date"], reverse=True)[:40]
    return {
        "from": dates[0], "to": dates[-1],
        "summary": {k: {"cagr": pct(p["cagr"]), "maxdd": pct(p["maxdd"]), "total": pct(p["total"], 0)}
                    for k, p in (("plan", pp), ("always", pa), ("nepse", pn))},
        "exposure": pct(plan["exposure"].mean(), 0),
        "halves": halves,
        "years": [{"y": y, "plan": pct(pp["years"].get(y)), "always": pct(pa["years"].get(y)), "nepse": pct(pn["years"].get(y))} for y in years],
        "curve": {"d": dates, "plan": curve(plan["equity"]), "always": curve(always["equity"]),
                  "nepse": curve(nep.reindex(plan["equity"].index).ffill()),
                  "expo": [f2(v) for v in plan["exposure"]],
                  "dd": [pct(v, 1) for v in pp["dd"]]},
        "trades": trade_stats(plan["trades"]),
        "recent": [{"sym": t["sym"], "sector": L["sector"].get(t["sym"]), "buy_date": t["buy_date"], "buy": f2(t["buy"]),
                    "sell_date": t["sell_date"], "sell": f2(t["sell"]), "ret": pct(t["ret"]), "days": t["days"], "why": t["why"]}
                   for t in recent],
        "stance": stance_evidence(M),
        "score": score_evidence(X),
    }


SETUPS = ((I.N_SLOTS, I.SECTOR_CAP), (10, None), (5, 2), (5, None))  # (slots, max per sector; None = no limit); first = the plan
SPLIT = "2021-01-01"                                 # the record's two periods


def setups_payload(L, M, X, plan):
    """The plan's rules with fewer slots and/or no sector limit, for the My portfolio
    page. Besides the run from BACKTEST_FROM, each setup is restarted every quarter of
    2017-2019, because with few holdings one lucky start can carry the result."""
    starts = [str(d.date()) for d in pd.date_range(I.BACKTEST_FROM, "2019-12-31", freq="QS")]
    out = []
    for slots, cap in SETUPS:
        kw = {"n_slots": slots, "sector_cap": cap if cap is not None else 10 ** 6}
        R = plan if (slots, cap) == SETUPS[0] else I.simulate(L, M, X, **kw)
        eq = R["equity"]
        p = I.perf(eq)
        runs = [I.perf(I.simulate(L, M, X, start=s, **kw)["equity"]) for s in starts]
        cagrs = np.array([r["cagr"] for r in runs])
        out.append({
            "slots": slots, "cap": cap,
            "cagr": pct(p["cagr"]), "maxdd": pct(p["maxdd"]),
            "h1": pct(I.perf(eq[eq.index < SPLIT])["cagr"]), "h2": pct(I.perf(eq[eq.index >= SPLIT])["cagr"]),
            "trades": round(len(R["trades"]) / (len(eq) / 230.0)),
            "starts": len(starts), "med": pct(np.median(cagrs)), "lo": pct(cagrs.min()), "hi": pct(cagrs.max()),
            "worst": pct(min(r["maxdd"] for r in runs)),
            "positions": sorted(x["sym"] for x in R["positions"]),
        })
    return out


def share_reasons(row):
    parts = []
    for k, sign, label in I.FACTOR_SCORE:
        q = row.get("q_" + k)
        parts.append({"k": k, "label": label, "v": None if q is None or not np.isfinite(q) else round(100 * (q if sign > 0 else 1 - q))})
    m = row.get("model_rank")
    parts.append({"k": "model", "label": "Model (60 sessions)", "v": None if m is None or not np.isfinite(m) else round(100 * m)})
    return parts


def stocks_payload(L, X, today):
    """One row per rated share, plus the unrated ones (with why)."""
    D = L["D"]
    rows = []
    T = X[X["date"] == today].set_index("sym")
    for s in L["syms"]:
        a = L["shares"][s]
        last_date = a.index[-1]
        c = a["c"]
        r = {"s": s, "sec": L["sector"].get(s), "last": last_date, "close": f2(c.iloc[-1]),
             "chg": f2(a["eff"].iloc[-1]) if last_date == today else 0.0,
             "r20": pct(c.iloc[-1] / c.iloc[-21] - 1) if len(c) > 21 else None,
             "r60": pct(c.iloc[-1] / c.iloc[-61] - 1) if len(c) > 61 else None,
             "r250": pct(c.iloc[-1] / c.iloc[-251] - 1) if len(c) > 251 else None,
             "hi": pct(c.iloc[-1] / c.tail(250).max() - 1),
             "liq": f2(a["amt"].tail(20).median() / 1e5)}
        ma50, ma200 = c.tail(50).mean(), c.tail(200).mean() if len(c) >= 200 else None
        r["above50"] = int(c.iloc[-1] > ma50)
        r["above200"] = None if ma200 is None else int(c.iloc[-1] > ma200)
        if s in T.index:
            row = T.loc[s]
            r["score"] = I.finite(row["score"], 0)
            r["rating"] = I.rating(row["score"])
            r["why"] = share_reasons(row)
        else:
            r["score"] = None
            r["rating"] = "Not rated"
            if last_date < D[-6]:
                r["note"] = "no trade in the last week"
            elif len(a) < I.MIN_AGE:
                r["note"] = f"listed {len(a)} sessions ago (needs {I.MIN_AGE})"
            else:
                r["note"] = "too thinly traded"
        rows.append(r)
    return rows


def portfolio_payload(L, plan, stocks):
    by = {r["s"]: r for r in stocks}
    pos = []
    for p in sorted(plan["positions"], key=lambda p: p["date"]):
        r = by.get(p["sym"], {})
        pos.append({"s": p["sym"], "sec": L["sector"].get(p["sym"]), "date": p["date"], "px": f2(p["px"]), "close": f2(p["close"]),
                    "ret": pct(p["close"] / p["px"] - 1 - 2 * I.COST), "days": p["days"], "peak": f2(p["peak"]),
                    "stop": f2(p["peak"] * (1 - I.TRAIL_STOP)), "weight": pct(p["weight"], 1),
                    "score": r.get("score"), "rating": r.get("rating")})
    sells, buys = plan["pending"]
    why_text = {"stop": "closed 15%+ under its highest close since buying (trailing stop)",
                "score": "score fell below 50 at the monthly review",
                "stance": "market stance cut: fewer shares to hold",
                "unrated": "no longer rated (thin trading or no trades)"}
    return {
        "positions": pos, "cash": pct(plan["cash"], 1),
        "sell": [{"s": s, "why": why, "text": why_text.get(why, why), "close": by.get(s, {}).get("close")} for s, why in sells],
        "buy": [{"s": s, "score": I.finite(v, 0), "sec": L["sector"].get(s), "close": by.get(s, {}).get("close")} for s, v in buys],
        "last_review": plan["last_review"], "next_review_in": plan["next_review_in"],
    }


def sectors_payload(stocks):
    df = pd.DataFrame([r for r in stocks if r.get("score") is not None])
    out = []
    for name, g in df.groupby("sec"):
        out.append({"sec": name, "n": int(len(g)), "score": I.finite(g["score"].mean(), 0),
                    "buy": int((g["rating"] == "Buy").sum()), "sell": int((g["rating"] == "Sell").sum()),
                    "r20": I.finite(g["r20"].mean(), 1), "r60": I.finite(g["r60"].mean(), 1),
                    "above50": pct(g["above50"].mean(), 0), "top": list(g.sort_values("score", ascending=False)["s"].head(3))})
    return sorted(out, key=lambda r: -(r["score"] or 0))


def market_payload(M, L):
    m = M[M.index >= MARKET_FROM]
    ix = L["index"].reindex(m.index)
    return {
        "d": list(m.index),
        "o": [f2(v) for v in ix["open"]], "h": [f2(v) for v in ix["high"]], "l": [f2(v) for v in ix["low"]], "c": [f2(v) for v in ix["close"]],
        "t": [I.finite(v / 1e7, 1) for v in m["turnover"]],   # NPR crore
        "stance": [f2(v) for v in m["stance"]],
        **{f"mf{n}": [f4(v) for v in m[f"mf{n}"]] for n in I.MF_WINDOWS},
        "pab50": [f4(v) for v in m["pab50"]], "pab200": [f4(v) for v in m["pab200"]],
        "adv": [int(v) for v in m["adv"]], "dec": [int(v) for v in m["dec"]],
    }


def market_today(M):
    last = M.iloc[-1]
    c = M["nepse"].ffill()
    return {"nepse": f2(c.iloc[-1]), "chg": pct(c.iloc[-1] / c.iloc[-2] - 1, 2),
            "r20": pct(c.iloc[-1] / c.iloc[-21] - 1), "r60": pct(c.iloc[-1] / c.iloc[-61] - 1),
            "adv": int(last["adv"]), "dec": int(last["dec"]), "turnover": I.finite(last["turnover"] / 1e7, 1),
            "pab50": pct(last["pab50"], 0), "pab200": pct(last["pab200"], 0)}


def share_files(L, X, plan, out):
    out.mkdir(parents=True, exist_ok=True)
    hist = X[X["score"].notna()][["date", "sym", "score"]]
    hist_by = {s: g for s, g in hist.groupby("sym")}
    trades_by = {}
    for t in plan["trades"]:
        trades_by.setdefault(t["sym"], []).append(t)
    held = {p["sym"]: p for p in plan["positions"]}
    for s in L["syms"]:
        a = L["shares"][s].tail(STOCK_DAYS)
        h = hist_by.get(s)
        doc = {
            "s": s, "sec": L["sector"].get(s),
            "d": list(a.index), "o": [f2(v) for v in a["o"]], "h": [f2(v) for v in a["h"]],
            "l": [f2(v) for v in a["l"]], "c": [f2(v) for v in a["c"]],
            "v": [I.finite(v / 1e5, 1) for v in a["amt"]],   # turnover, NPR lakh
            "score": [] if h is None else [[d, I.finite(v, 0)] for d, v in zip(h["date"], h["score"]) if d >= a.index[0]],
            "trades": [{"b": t["buy_date"], "bp": f2(t["buy"]), "sd": t["sell_date"], "sp": f2(t["sell"]),
                        "ret": pct(t["ret"]), "why": t["why"]} for t in trades_by.get(s, []) if t["sell_date"] >= a.index[0]],
        }
        if s in held:
            p = held[s]
            doc["held"] = {"b": p["date"], "bp": f2(p["px"]), "stop": f2(p["peak"] * (1 - I.TRAIL_STOP))}
        (out / f"{s}.json").write_text(json.dumps(doc, separators=(",", ":")))


# ----------------------------------------------------------------- forward log
LOG_FIELDS = ["date", "invested", "mf10", "mf15", "mf20", "nepse", "holdings", "sell", "buy", "top10", "logged_at_utc"]


def update_log(today, stance, M, port, stocks):
    """Upsert the latest day only; earlier rows are never rewritten (forward-test record)."""
    rated = sorted([r for r in stocks if r.get("score") is not None], key=lambda r: -r["score"])
    row = {
        "date": today, "invested": stance["invested"],
        **{f"mf{n}": f4(M[f"mf{n}"].iloc[-1]) for n in I.MF_WINDOWS},
        "nepse": f2(M["nepse"].ffill().iloc[-1]),
        "holdings": " ".join(p["s"] for p in port["positions"]),
        "sell": " ".join(f"{x['s']}:{x['why']}" for x in port["sell"]),
        "buy": " ".join(x["s"] for x in port["buy"]),
        "top10": " ".join(r["s"] for r in rated[:10]),
        "logged_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    rows = []
    if LOG_PATH.exists():
        with LOG_PATH.open() as f:
            rows = [r for r in csv.DictReader(f) if r["date"] != today]
    rows.append(row)
    rows.sort(key=lambda r: r["date"])
    with LOG_PATH.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return rows


def live_payload(rows, M):
    """The forward record: what the plan said each logged day, and NEPSE since."""
    if not rows:
        return {"rows": []}
    c = M["nepse"].ffill()
    out = []
    for r in rows[-60:]:
        out.append({"date": r["date"], "invested": I.finite(r["invested"], 2), "nepse": I.finite(r["nepse"], 2),
                    "holdings": r["holdings"].split() if r["holdings"] else [],
                    "buy": r["buy"].split() if r["buy"] else [], "sell": r["sell"].split() if r["sell"] else []})
    return {"first": rows[0]["date"], "n": len(rows), "nepse_since": pct(c.iloc[-1] / float(rows[0]["nepse"]) - 1) if rows[0].get("nepse") else None,
            "rows": out}


# ----------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", action="store_true", help="record today's plan in data/plan-log.csv")
    args = ap.parse_args()
    t0 = dt.datetime.now()
    L = I.load()
    M = I.market(L)
    X = I.model_rows(L, M)
    X, _, fits = I.score(X, L["D"])
    plan = I.simulate(L, M, X)
    always = I.simulate(L, M, X, use_stance=False)
    today = L["D"][-1]

    stance = stance_payload(M)
    stocks = stocks_payload(L, X, today)
    port = portfolio_payload(L, plan, stocks)
    rows = update_log(today, stance, M, port, stocks) if args.log else (
        list(csv.DictReader(LOG_PATH.open())) if LOG_PATH.exists() else [])
    payload = {
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "as_of": today,
        "rules": {"slots": I.N_SLOTS, "sector_cap": I.SECTOR_CAP, "review": I.REVIEW_EVERY, "buy_at": I.BUY_AT,
                  "sell_below": I.SELL_BELOW, "trail": I.TRAIL_STOP, "cost": I.COST, "liq_min_lakh": I.LIQ_MIN / 1e5,
                  "min_age": I.MIN_AGE, "horizon": I.HORIZON, "mf": list(I.MF_WINDOWS), "on": I.MF_ON, "off": I.MF_OFF},
        "stance": stance,
        "market": market_today(M),
        "portfolio": port,
        "stocks": stocks,
        "sectors": sectors_payload(stocks),
        "record": record_payload(L, M, X, plan, always),
        "setups": setups_payload(L, M, X, plan),
        "live": live_payload(rows, M),
        "model": {"fits": [{"quarter": q, "rows": n} for q, n in fits]},
    }

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    shutil.copytree(SITE_SRC, OUT_DIR)
    stamp_assets(OUT_DIR)
    data = OUT_DIR / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "plan.json").write_text(json.dumps(payload, separators=(",", ":")))
    (data / "market.json").write_text(json.dumps(market_payload(M, L), separators=(",", ":")))
    share_files(L, X, plan, data / "s")
    (OUT_DIR / ".nojekyll").touch()

    rec = payload["record"]["summary"]
    rated = sum(1 for r in stocks if r.get("score") is not None)
    print(f"Built {OUT_DIR} for {today} in {(dt.datetime.now() - t0).seconds}s: invested {stance['invested']:.0%}, "
          f"{len(port['positions'])} holdings, {rated} rated shares; since {I.BACKTEST_FROM}: plan {rec['plan']['cagr']}%/yr "
          f"(worst {rec['plan']['maxdd']}%), NEPSE {rec['nepse']['cagr']}%/yr (worst {rec['nepse']['maxdd']}%)")


if __name__ == "__main__":
    main()
