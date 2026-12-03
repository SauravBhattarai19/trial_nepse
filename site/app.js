/* NEPSE market breadth - interactive chart.
 *
 * data/market.json (built by scripts/build_site.py) holds one shared date
 * axis, the NEPSE index OHLC and, per security type, daily advancer /
 * decliner / unchanged counts. Breadth and the AD line are recomputed here
 * whenever mutual funds or debentures are toggled.
 *
 * Three stacked Lightweight Charts share that date axis: every series gets a
 * point (or whitespace) on every date, so logical indexes line up and the
 * panes can be scrolled, zoomed and crosshaired together.
 *
 * The "Breadth signals" section is computed here too, from the same data:
 * a 0-5 breadth score, AD-line crossover markers and what NEPSE did after
 * them. Returns are measured from the NEXT day's open (see fwd()), matching
 * scripts/signal_study.py, which holds the research behind these choices.
 */
(function () {
  "use strict";
  const LC = window.LightweightCharts;
  const $ = (id) => document.getElementById(id);

  const TYPE_LABEL = { equity: "Stock", mutual_fund: "Mutual fund", debenture: "Debenture" };
  const RANGE_MONTHS = { "1M": 1, "3M": 3, "6M": 6, "1Y": 12, "3Y": 36, "5Y": 60 };

  const MA_PRESETS = [3, 5, 7, 10, 20, 50];
  const MA_DEFAULT = [10, 20];   // the pair that held up best in scripts/signal_study.py
  const MA_MAX = 3;          // at most 3 lines: no 4-colour set stays distinguishable in every combination
  const MA_MIN_DAYS = 2, MA_MAX_DAYS = 1000;

  const PANES = ["breadth", "mcclellan", "flow", "above50", "hilo", "rs"];
  const BKEYS = ["a", "d", "u", "ut", "dt", "ab", "el", "hi", "lo", "se", "ne"];
  const PERIODS = {
    all: { from: "2013-01-01", to: "9999", label: "since 2013" },
    is: { from: "2013-01-01", to: "2020-01-01", label: "2013–2019" },
    oos: { from: "2020-01-01", to: "9999", label: "since 2020" },
  };

  const state = {
    mf: true, deb: true, adLine: true, symbol: "NEPSE", range: "1Y", mas: MA_DEFAULT.slice(), adj: true,
    pane: "breadth", sig: null /* null = default for the active MAs */, period: "all",
    sec: null,   // null = every sector; otherwise the list of sectors counted in breadth
  };
  const maSlot = new Map();  // period -> colour slot 0..2; a line keeps its colour while it is on
  let data = null;          // market.json
  let dates = [];           // shared axis, "YYYY-MM-DD"
  let breadth = null;       // {a, d, u, net, ad, mco, flow10, pctAdv10, score, ...}
  let price = null;         // {o, h, l, c, t, prev, label, kind, maCache}
  let typeOf = {};          // symbol -> type
  const companyCache = new Map();
  let charts, series, flowMid, tools;

  // ---------- state <-> URL hash ----------
  function readHash() {
    const p = new URLSearchParams(location.hash.slice(1));
    if (p.get("mf") === "0") state.mf = false;
    if (p.get("adj") === "0") state.adj = false;
    if (p.get("deb") === "0") state.deb = false;
    if (p.get("adl") === "0") state.adLine = false;
    if (p.get("s")) state.symbol = p.get("s").toUpperCase();
    if (p.get("r") && (RANGE_MONTHS[p.get("r")] || p.get("r") === "ALL")) state.range = p.get("r");
    if (PANES.includes(p.get("p"))) state.pane = p.get("p");
    if (p.get("sec")) state.sec = p.get("sec").split("|");
    if (p.get("sig")) state.sig = p.get("sig");
    if (PERIODS[p.get("per")]) state.period = p.get("per");
    if (p.has("ma")) {
      const ns = p.get("ma").split(",").map(Number).filter(validDays);
      state.mas = [...new Set(ns)].slice(0, MA_MAX);
    }
  }
  const validDays = (n) => Number.isInteger(n) && n >= MA_MIN_DAYS && n <= MA_MAX_DAYS;
  function writeHash() {
    const p = new URLSearchParams();
    // screener.js owns the view keys; keep them when this chart rewrites the hash
    const cur = new URLSearchParams(location.hash.slice(1));
    for (const k of ["v", "q"]) if (cur.has(k)) p.set(k, cur.get(k));
    if (!state.mf) p.set("mf", "0");
    if (!state.deb) p.set("deb", "0");
    if (!state.adLine) p.set("adl", "0");
    if (state.symbol !== "NEPSE") p.set("s", state.symbol);
    if (!state.adj) p.set("adj", "0");
    if (state.range !== "1Y") p.set("r", state.range);
    const mas = state.mas.slice().sort((x, y) => x - y).join(",");
    if (mas !== MA_DEFAULT.join(",")) p.set("ma", mas || "0");
    if (state.pane !== "breadth") p.set("p", state.pane);
    if (state.sec) p.set("sec", state.sec.join("|"));
    if (state.sig && state.sig !== defaultSig()) p.set("sig", state.sig);
    if (state.period !== "all") p.set("per", state.period);
    const h = p.toString().replace(/%2C/g, ",").replace(/%3A/g, ":").replace(/%7C/g, "|");
    history.replaceState(null, "", h ? "#" + h : location.pathname + location.search);
  }

  // ---------- formatting ----------
  const nf2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
  const fmt = (v) => (v == null || !isFinite(v) ? "–" : nf2.format(v));
  const fmtInt = (v) => (v == null || !isFinite(v) ? "–" : nf0.format(v));
  const signed = (v, f = fmt) => (v == null || !isFinite(v) ? "–" : (v > 0 ? "+" : v < 0 ? "−" : "") + f(Math.abs(v)));
  const cls = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "");
  function npr(v) { // Nepali units: lakh = 1e5, crore = 1e7, arba = 1e9
    if (v == null || !isFinite(v)) return "–";
    if (v >= 1e9) return nf2.format(v / 1e9) + " Arba";
    if (v >= 1e7) return nf2.format(v / 1e7) + " Cr";
    if (v >= 1e5) return nf2.format(v / 1e5) + " Lakh";
    return nf0.format(v);
  }
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---------- math ----------
  function sma(values, n) {
    const out = new Array(values.length).fill(null);
    const win = [];
    let sum = 0;
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      if (v == null) continue;          // skip non-trading days for this security
      win.push(v); sum += v;
      if (win.length > n) sum -= win.shift();
      if (win.length === n) out[i] = sum / n;
    }
    return out;
  }
  // moving average of `values`, computed once per period and cached on `owner`
  function maOf(owner, values, n) {
    if (!owner.maCache) owner.maCache = new Map();
    if (!owner.maCache.has(n)) owner.maCache.set(n, sma(values, n));
    return owner.maCache.get(n);
  }

  // Breadth universe: every ordinary share plus mutual funds / debentures if their
  // chips are on; or, with a sector filter, only the chosen sectors' shares.
  // Sector arrays start at data.sector_offset (2011).
  function universeGroups() {
    if (state.sec != null) return state.sec.filter((x) => data.sectors[x]).map((x) => [data.sectors[x], data.sector_offset]);
    const out = [[data.breadth.equity, 0]];
    if (state.mf) out.push([data.breadth.mutual_fund, 0]);
    if (state.deb) out.push([data.breadth.debenture, 0]);
    return out;
  }

  function computeBreadth() {
    const n = dates.length;
    const b = {};
    for (const k of BKEYS) b[k] = new Array(n).fill(0);
    for (const [g, off] of universeGroups()) {
      for (const k of BKEYS) {
        const src = g[k], dst = b[k];
        for (let j = 0; j < src.length; j++) dst[j + off] += src[j];
      }
    }
    b.net = b.a.map((x, i) => x - b.d[i]);
    b.ad = [];
    let run = 0;
    for (const x of b.net) { run += x; b.ad.push(run); }
    breadth = b;
    computeIndicators(breadth);
  }

  // EMA that carries its last value across days with no reading (pandas ewm, adjust=False)
  function ema(values, span) {
    const k = 2 / (span + 1), out = new Array(values.length).fill(null);
    let e = null;
    for (let i = 0; i < values.length; i++) {
      const v = values[i];
      if (v != null) e = e == null ? v : k * v + (1 - k) * e;
      out[i] = e;
    }
    return out;
  }

  /* Breadth indicators and the 0-5 score (same definitions as scripts/signal_study.py):
   *   AD line above its 10-day MA
   *   McClellan oscillator > 0   EMA19 - EMA39 of (A-D)/(A+D) x 1000, i.e. ratio-adjusted,
   *                              so it is comparable between 2013 (~45 stocks) and today (~300)
   *   10-day % advancing > 50%   EMA10 of A/(A+D)
   *   10-day money flow > 50%    EMA10 of the share of turnover traded in rising stocks
   *   Summation index rising     running total of the McClellan oscillator, up over 5 days */
  function computeIndicators(b) {
    const n = b.a.length;
    const ratio = b.a.map((x, i) => (x + b.d[i] ? ((x - b.d[i]) / (x + b.d[i])) * 1000 : null));
    b.ratio = ratio;
    b.mco = mcoFor(b, 19, 39);   // the score always uses the classic 19/39 oscillator
    b.msi = [];
    let s = 0;
    for (const x of b.mco) { if (x != null) s += x; b.msi.push(s); }
    b.pctAdv10 = ema(b.a.map((x, i) => (x + b.d[i] ? x / (x + b.d[i]) : null)), 10);
    b.flow = b.ut.map((x, i) => (x + b.dt[i] > 0 ? x / (x + b.dt[i]) : null));
    b.flow10 = ema(b.flow, 10);
    // participation readings (context only: they predicted well before 2020 but not since)
    b.above50 = b.el.map((e, i) => (e >= 10 ? (b.ab[i] / e) * 100 : null));
    // equal-weight "average stock" level and its strength relative to NEPSE
    b.ew = [];
    let lvl = 1;
    for (let i = 0; i < n; i++) { if (b.ne[i] > 0) lvl *= 1 + b.se[i] / b.ne[i] / 100; b.ew.push(lvl); }
    const ix = data.index.c;
    let lastC = null, lastI = -1;
    for (let i = n - 1; i >= 0; i--) if (ix[i] != null) { lastC = ix[i]; lastI = i; break; }
    const rsEnd = lastI >= 0 ? b.ew[lastI] / lastC : 1;
    b.rs = b.ew.map((e, i) => (ix[i] == null || b.ne[i] === 0 ? null : (e / ix[i] / rsEnd) * 100));   // = 100 on the last day
    const ma10 = maOf(b, b.ad, 10);
    b.comp = [];
    b.score = new Array(n).fill(null);
    for (let i = 0; i < n; i++) {
      if (ma10[i] == null || b.mco[i] == null || b.flow10[i] == null || i < 5) continue;
      const c = [b.ad[i] > ma10[i], b.mco[i] > 0, b.pctAdv10[i] > 0.5, b.flow10[i] > 0.5, b.msi[i] - b.msi[i - 5] > 0];
      b.comp[i] = c;
      b.score[i] = c.filter(Boolean).length;
    }
  }

  // McClellan-style oscillator for any pair: EMA(fast) - EMA(slow) of net % advancing (x1000).
  // The lower pane and the crossover check use the user's two shortest moving averages
  // (classic 19/39 when fewer than two are on); cached per pair like maOf().
  function mcoFor(b, fast, slow) {
    if (!b.oscCache) b.oscCache = new Map();
    const key = fast + "/" + slow;
    if (!b.oscCache.has(key)) {
      const ef = ema(b.ratio, fast), es = ema(b.ratio, slow);
      b.oscCache.set(key, ef.map((x, i) => (x == null ? null : x - es[i])));
    }
    return b.oscCache.get(key);
  }
  function mcPair() {
    const ns = state.mas.slice().sort((x, y) => x - y);
    return ns.length >= 2 ? [ns[0], ns[1]] : [19, 39];
  }
  const mcLive = () => mcoFor(breadth, ...mcPair());

  // ---------- forward returns (tradeable: act at the next day's open) ----------
  // Trading days of a price source ({o, c} arrays on the shared date axis: the NEPSE
  // index or a company), and for each date the position of the next trading day.
  function tradeDays(src) {
    if (src._td) return src._td;
    const days = [];
    for (let i = 0; i < dates.length; i++) if (src.o[i] > 0 && src.c[i] > 0) days.push(i);
    const after = new Int32Array(dates.length);
    let k = 0;
    for (let i = 0; i < dates.length; i++) {
      while (k < days.length && days[k] <= i) k++;
      after[i] = k;
    }
    Object.defineProperty(src, "_td", { value: { days, after }, enumerable: false });
    return src._td;
  }
  let idxDays = [];
  function buildForward() { idxDays = tradeDays(data.index).days; }
  // % change of `src` (default NEPSE) from the open of its next trading day after `i`
  // to the close h of its trading days after `i`
  function fwd(i, h, src = data.index) {
    const { days, after } = tradeDays(src);
    const k = after[i];
    if (k + h - 1 >= days.length) return null;
    return (src.c[days[k + h - 1]] / src.o[days[k]] - 1) * 100;
  }
  function summarize(list, h, src = data.index) {
    const v = [];
    for (const i of list) { const r = fwd(i, h, src); if (r != null) v.push(r); }
    if (!v.length) return { n: 0, avg: null, up: null };
    return { n: v.length, avg: v.reduce((x, y) => x + y, 0) / v.length, up: (v.filter((x) => x > 0).length / v.length) * 100 };
  }
  const inPeriod = (i) => dates[i] >= PERIODS[state.period].from && dates[i] < PERIODS[state.period].to;

  function priceFromIndex() {
    const ix = data.index;
    return finishPrice({ o: ix.o, h: ix.h, l: ix.l, c: ix.c, t: ix.t, label: "NEPSE Index", kind: null });
  }
  function finishPrice(p) {
    p.prev = new Array(p.c.length).fill(null);   // previous close, for the change readout
    let last = null;
    for (let i = 0; i < p.c.length; i++) { p.prev[i] = last; if (p.c[i] != null) last = p.c[i]; }
    return p;
  }

  // Effective daily % move of one row, same rule as scripts/price_changes.py:
  // close-to-close up to 2018-02-18 (that era's per_change is often a placeholder 0)
  // with moves beyond the old +-10% limit treated as bonus/rights adjustments
  // (null), and ShareSansar's per_change afterwards (measured against the adjusted
  // previous close).
  const LEGACY_END = "2018-02-18";
  function effChange(date, close, prevClose, perChange) {
    if (prevClose == null) return null;
    const ret = (close / prevClose - 1) * 100;
    if (date <= LEGACY_END) return Math.abs(ret) <= 10.5 ? ret : null;
    return perChange;
  }

  async function loadCompany(symbol) {
    const key = symbol + (state.adj ? "|adj" : "|raw");
    if (companyCache.has(key)) return companyCache.get(key);
    const res = await fetch("data/company-wise/" + encodeURIComponent(symbol) + ".csv");
    if (!res.ok) throw new Error("No data file for " + symbol);
    const lines = (await res.text()).trim().split(/\r?\n/);
    const head = lines.shift().split(",");
    const col = (name) => head.indexOf(name);
    const iD = col("published_date"), iO = col("open"), iH = col("high"), iL = col("low"), iC = col("close"),
      iT = col("traded_amount"), iP = col("per_change");
    const num = (s) => { const v = parseFloat(s); return isFinite(v) ? v : null; };
    const rows = [];
    for (const line of lines) {
      const f = line.split(",");
      const c = num(f[iC]);
      if (c == null || c <= 0) continue;  // unlisted/suspended placeholder rows
      rows.push({ d: f[iD], o: num(f[iO]) || c, h: num(f[iH]) || c, l: num(f[iL]) || c, c, t: num(f[iT]), pc: num(f[iP]) });
    }
    // One row per date, in date order (the last row of a repeated date wins), as
    // scripts/securities.py load_companies does; the adjustment walks neighbours.
    rows.sort((a, b) => (a.d < b.d ? -1 : a.d > b.d ? 1 : 0));
    for (let k = rows.length - 2; k >= 0; k--) if (rows[k].d === rows[k + 1].d) rows.splice(k, 1);
    // Back-adjust for bonus/rights issues: where the raw close-to-close move differs
    // from the effective move, scale every earlier price by the ratio, so charts and
    // moving averages don't show a fake crash on book-closure days.
    const factor = new Array(rows.length).fill(1);
    let adjusted = 0;
    if (state.adj) {
      let cum = 1;
      for (let k = rows.length - 1; k >= 1; k--) {
        factor[k] = cum;
        const raw = rows[k].c / rows[k - 1].c;
        const eff = effChange(rows[k].d, rows[k].c, rows[k - 1].c, rows[k].pc);
        const real = 1 + (eff == null ? 0 : eff) / 100;
        if (Math.abs(raw - real) > 0.002 && real > 0) { cum *= raw / real; adjusted++; }
      }
      if (rows.length) factor[0] = cum;
    }
    const pos = new Map(dates.map((d, i) => [d, i]));
    const n = dates.length;
    const p = { o: new Array(n).fill(null), h: new Array(n).fill(null), l: new Array(n).fill(null), c: new Array(n).fill(null), t: new Array(n).fill(null) };
    rows.forEach((r, k) => {
      const i = pos.get(r.d);
      if (i === undefined) return;
      const m = factor[k];
      p.o[i] = r.o * m; p.h[i] = r.h * m; p.l[i] = r.l * m; p.c[i] = r.c * m; p.t[i] = r.t;
    });
    p.label = symbol;
    p.kind = typeOf[symbol];
    p.adjusted = adjusted;
    finishPrice(p);
    companyCache.set(key, p);
    return p;
  }

  // ---------- charts ----------
  function theme() {
    const s = getComputedStyle(document.documentElement);
    const v = (n) => s.getPropertyValue(n).trim();
    return {
      surface: v("--surface"), grid: v("--grid"), border: v("--border"), muted: v("--muted"),
      ink: v("--ink"), up: v("--up"), down: v("--down"), ma: [v("--ma1"), v("--ma2"), v("--ma3")],
      ad: v("--ad"), vol: v("--vol"),
    };
  }

  function chartOptions(t, showTime, intAxis, logo) {
    return {
      layout: {
        attributionLogo: logo,
        background: { type: "solid", color: t.surface },
        textColor: t.muted,
        fontSize: 11,
        fontFamily: 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
      },
      grid: { vertLines: { color: t.grid }, horzLines: { color: t.grid } },
      rightPriceScale: { borderColor: t.border, minimumWidth: 84, scaleMargins: { top: 0.16, bottom: 0.08 } },
      timeScale: { borderColor: t.border, visible: showTime, rightOffset: 4, minBarSpacing: 0.02, timeVisible: false },
      crosshair: {
        mode: LC.CrosshairMode.Normal,
        vertLine: { color: t.muted, labelBackgroundColor: t.ink },
        horzLine: { color: t.muted, labelBackgroundColor: t.ink },
      },
      handleScroll: { vertTouchDrag: false },
      localization: { priceFormatter: intAxis ? (p) => nf0.format(p) : (p) => nf2.format(p) },
    };
  }

  function seriesOptions(t) {
    return {
      candles: {
        upColor: "rgba(0,0,0,0)", borderUpColor: t.up, wickUpColor: t.up,   // hollow up candles
        downColor: t.down, borderDownColor: t.down, wickDownColor: t.down,   // filled down candles
        priceLineVisible: true, priceLineColor: t.muted, lastValueVisible: true,
      },
      volume: { color: t.vol, priceScaleId: "vol", priceFormat: { type: "volume" }, priceLineVisible: false, lastValueVisible: false },
      ad: { color: t.ad, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      adv: { color: t.up, priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      dec: { color: t.down, priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      mco: { priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      flow: { color: t.ink, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      above50: { color: t.ink, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      hi: { color: t.up, priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      lo: { color: t.down, priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "price", precision: 0, minMove: 1 } },
      rs: { color: t.ink, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "price", precision: 1, minMove: 0.1 } },
    };
  }

  function createCharts() {
    const t = theme();
    const so = seriesOptions(t);
    const make = (id, showTime, intAxis, logo) => {
      const el = $(id);
      const c = LC.createChart(el, chartOptions(t, showTime, intAxis, logo));
      c.resize(el.clientWidth, el.clientHeight);
      return c;
    };
    charts = {
      price: make("c-price", false, false, false),
      ad: make("c-ad", false, true, false),
      hist: make("c-hist", true, true, true),   // one TradingView attribution, bottom pane
    };
    // Size charts ourselves (not autoSize) so a resize can keep the visible
    // date range instead of LC's default of keeping the bar spacing.
    const ro = new ResizeObserver(() => {
      const r = charts.price.timeScale().getVisibleLogicalRange();
      for (const [name, c] of Object.entries(charts)) {
        const el = $("c-" + name);
        c.resize(el.clientWidth, el.clientHeight);
      }
      if (r) charts.price.timeScale().setVisibleLogicalRange(r);
    });
    ro.observe($("panes"));
    window.nepseCharts = charts; // handy for debugging from the console
    series = {
      volume: charts.price.addHistogramSeries(so.volume),
      candles: charts.price.addCandlestickSeries(so.candles),
      ad: charts.ad.addLineSeries(so.ad),
      adv: charts.hist.addHistogramSeries(so.adv),
      dec: charts.hist.addHistogramSeries(so.dec),
      mco: charts.hist.addHistogramSeries(so.mco),
      flow: charts.hist.addLineSeries(so.flow),
      above50: charts.hist.addLineSeries(so.above50),
      hi: charts.hist.addHistogramSeries(so.hi),
      lo: charts.hist.addHistogramSeries(so.lo),
      rs: charts.hist.addLineSeries(so.rs),
    };
    const mid = (sr, price) => sr.createPriceLine({ price, color: t.muted, lineWidth: 1, lineStyle: LC.LineStyle.Dashed, axisLabelVisible: false, title: "" });
    flowMid = [mid(series.flow, 50), mid(series.above50, 50), mid(series.rs, 100)];
    charts.price.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    charts.hist.priceScale("right").applyOptions({ scaleMargins: { top: 0.18, bottom: 0.04 } });
    // reset / zoom / latest / log / lines / snapshot / full screen strip (charttools.js)
    tools = window.ChartTools && ChartTools.attach({
      host: $("panes"), before: $("panes").firstElementChild, float: $("c-price").parentNode,
      panes: ["price", "ad", "hist"].map((n) => ({ chart: charts[n], el: $("c-" + n) })),
      main: () => series.candles,
      times: () => dates,
      reset: applyRange,
      scales: ["right", "vol"],
      key: () => "nepse-draw:market:" + state.symbol,
      title: () => `${state.symbol} breadth ${dates[dates.length - 1] || ""}`,
    });

    const all = Object.values(charts);
    // keep the three time axes in lockstep
    let syncingRange = false;
    for (const c of all) {
      c.timeScale().subscribeVisibleLogicalRangeChange((r) => {
        if (syncingRange || !r) return;
        syncingRange = true;
        for (const o of all) if (o !== c) o.timeScale().setVisibleLogicalRange(r);
        syncingRange = false;
      });
    }
    // shared crosshair + legends
    const anchor = (name, i) => {
      if (name === "price") return [series.candles, nearest(price.c, i)];
      if (name === "ad") {
        const m = adMaSeries();  // the raw line may be hidden; anchor on a visible line
        return !state.adLine && m ? [m, maOf(breadth, breadth.ad, state.mas[0])[i]] : [series.ad, breadth.ad[i]];
      }
      if (state.pane === "mcclellan") return [series.mco, mcLive()[i]];
      if (state.pane === "flow") return [series.flow, breadth.flow10[i] == null ? null : breadth.flow10[i] * 100];
      if (state.pane === "above50") return [series.above50, breadth.above50[i]];
      if (state.pane === "hilo") return [series.hi, breadth.hi[i]];
      if (state.pane === "rs") return [series.rs, breadth.rs[i]];
      return [series.adv, breadth.a[i]];
    };
    let syncingCross = false;
    for (const [name, c] of Object.entries(charts)) {
      c.subscribeCrosshairMove((p) => {
        if (syncingCross) return;
        syncingCross = true;
        const i = p && p.time !== undefined && p.logical != null ? Math.round(p.logical) : null;
        for (const [oname, o] of Object.entries(charts)) {
          if (o === c) continue;
          if (i == null || i < 0 || i >= dates.length) { o.clearCrosshairPosition(); continue; }
          const [s, v] = anchor(oname, i);
          if (v == null) o.clearCrosshairPosition();
          else o.setCrosshairPosition(v, dates[i], s);
        }
        syncingCross = false;
        renderLegends(i != null && i >= 0 && i < dates.length ? i : null);
      });
    }

    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    (mq.addEventListener ? mq.addEventListener.bind(mq, "change") : mq.addListener.bind(mq))(applyTheme);
  }

  function nearest(arr, i) { // last available value at or before i
    for (let j = i; j >= 0; j--) if (arr[j] != null) return arr[j];
    return null;
  }

  function applyTheme() {
    const t = theme();
    charts.price.applyOptions(chartOptions(t, false, false, false));
    charts.ad.applyOptions(chartOptions(t, false, true, false));
    charts.hist.applyOptions(chartOptions(t, true, true, true));
    const so = seriesOptions(t);
    for (const k of Object.keys(series)) series[k].applyOptions(so[k]);
    for (const m of flowMid) m.applyOptions({ color: t.muted });
    setPane(state.pane);
    applyAdLine();
    setBreadthData();
    renderMas();
    renderSignals();
    btApplyTheme();
    renderTiles();
    renderLegends(null);
  }

  function lineData(values) {
    return dates.map((time, i) => (values[i] == null ? { time } : { time, value: values[i] }));
  }

  function setPriceData() {
    const p = price;
    if (tools) tools.unload();
    series.candles.setData(dates.map((time, i) =>
      p.c[i] == null || p.o[i] == null || p.h[i] == null || p.l[i] == null
        ? { time }
        : { time, open: p.o[i], high: Math.max(p.h[i], p.o[i], p.c[i]), low: Math.min(p.l[i], p.o[i], p.c[i]), close: p.c[i] }));
    series.volume.setData(lineData(p.t));
    if (tools) tools.load();
  }

  function setBreadthData() {
    const b = breadth;
    series.ad.setData(lineData(b.ad));
    series.adv.setData(dates.map((time, i) => ({ time, value: b.a[i] })));
    series.dec.setData(dates.map((time, i) => ({ time, value: -b.d[i] })));
    setMcoData();
    series.flow.setData(lineData(b.flow10.map((x) => (x == null ? null : x * 100))));
    series.above50.setData(lineData(b.above50));
    series.hi.setData(dates.map((time, i) => ({ time, value: b.hi[i] })));
    series.lo.setData(dates.map((time, i) => ({ time, value: -b.lo[i] })));
    series.rs.setData(lineData(b.rs));
  }

  function setMcoData() {
    const t = theme(), m = mcLive();
    series.mco.setData(dates.map((time, i) => (m[i] == null ? { time } : { time, value: m[i], color: m[i] >= 0 ? t.up : t.down })));
  }

  // First moving-average series on the AD pane (maSeries holds [chart, series] pairs in state.mas order).
  function adMaSeries() {
    const e = maSeries.find(([c]) => c === charts.ad);
    return e ? e[1] : null;
  }

  function applyAdLine() {
    series.ad.applyOptions({ visible: state.adLine });
    $("t-adline").setAttribute("aria-pressed", String(state.adLine));
  }

  function setPane(mode) {
    state.pane = mode;
    series.adv.applyOptions({ visible: mode === "breadth" });
    series.dec.applyOptions({ visible: mode === "breadth" });
    series.mco.applyOptions({ visible: mode === "mcclellan" });
    series.flow.applyOptions({ visible: mode === "flow" });
    series.above50.applyOptions({ visible: mode === "above50" });
    series.hi.applyOptions({ visible: mode === "hilo" });
    series.lo.applyOptions({ visible: mode === "hilo" });
    series.rs.applyOptions({ visible: mode === "rs" });
    for (const btn of document.querySelectorAll("#panes-mode button")) btn.setAttribute("aria-pressed", String(btn.dataset.pane === mode));
  }

  // ---------- moving averages ----------
  // One line on the price pane and one on the AD pane per active period.
  // Lines are rebuilt from scratch on any change (at most 6 series).
  let maSeries = [];
  const maStyle = (slot) => (slot === 2 ? LC.LineStyle.Dashed : LC.LineStyle.Solid);

  function assignSlots() {
    for (const n of [...maSlot.keys()]) if (!state.mas.includes(n)) maSlot.delete(n);
    for (const n of state.mas) {
      if (maSlot.has(n)) continue;
      const used = new Set(maSlot.values());
      maSlot.set(n, [0, 1, 2].find((s) => !used.has(s)));
    }
  }

  function renderMas() {
    assignSlots();
    for (const [chart, s] of maSeries) chart.removeSeries(s);
    maSeries = [];
    const t = theme();
    for (const n of state.mas) {
      const slot = maSlot.get(n);
      const opts = {
        color: t.ma[slot], lineWidth: 1.5, lineStyle: maStyle(slot),
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      };
      const ps = charts.price.addLineSeries(opts);
      ps.setData(lineData(maOf(price, price.c, n)));
      const as = charts.ad.addLineSeries(Object.assign({}, opts, { priceFormat: { type: "price", precision: 0, minMove: 1 } }));
      as.setData(lineData(maOf(breadth, breadth.ad, n)));
      maSeries.push([charts.price, ps], [charts.ad, as]);
    }
    renderMaControls();
  }

  function maSwatch(n) {
    const slot = maSlot.get(n);
    const c = theme().ma[slot];
    const bg = slot === 2 ? `repeating-linear-gradient(90deg, ${c} 0 4px, transparent 4px 7px)` : c;
    return `<span class="sw sw-line" style="background:${bg}"></span>`;
  }

  function renderMaControls() {
    const full = state.mas.length >= MA_MAX;
    const shown = [...new Set([...MA_PRESETS, ...state.mas])].sort((a, b) => a - b);
    $("ma-chips").innerHTML = shown.map((n) => {
      const on = state.mas.includes(n);
      return `<button type="button" class="ma" data-n="${n}" aria-pressed="${on}"` +
        (!on && full ? ` aria-disabled="true" title="Up to ${MA_MAX} at once"` : "") +
        `>${on ? maSwatch(n) : ""}${n}</button>`;
    }).join("");
  }

  function setMaMessage(text) { $("ma-msg").textContent = text || ""; }

  function toggleMa(n, forceOn) {
    const on = state.mas.includes(n);
    if (on && !forceOn) {
      state.mas = state.mas.filter((x) => x !== n);
    } else if (!on) {
      if (state.mas.length >= MA_MAX) {
        setMaMessage(`Up to ${MA_MAX} moving averages at once. Turn one off first.`);
        return;
      }
      state.mas = state.mas.concat(n);
    }
    setMaMessage("");
    renderMas();
    setMcoData();
    renderSignals();
    renderLegends(null);
    writeHash();
  }

  // ---------- sectors ----------
  const SECTOR_WINDOWS = [["1D", 1], ["1W", 5], ["1M", 21], ["3M", 63], ["1Y", 250]];
  let sectorSort = { key: "1M", dir: -1 };
  let sectorStats = null;

  // Per-sector equal-weight returns etc. (independent of the breadth universe; computed once).
  function buildSectorStats() {
    const off = data.sector_offset, n = dates.length, last = n - 1;
    const counts = {};
    for (const [, kind, , sec] of data.securities) if (kind === "equity") counts[sec] = (counts[sec] || 0) + 1;
    const lastIdx = idxDays.length - 1;
    sectorStats = Object.entries(data.sectors).map(([name, g]) => {
      const lvl = new Array(n).fill(null);
      let L = 1;
      for (let j = 0; j < g.se.length; j++) { if (g.ne[j] > 0) L *= 1 + g.se[j] / g.ne[j] / 100; lvl[j + off] = L; }
      const ret = {};
      for (const [k, w] of SECTOR_WINDOWS) {
        const back = idxDays[lastIdx - w];
        ret[k] = back != null && back >= off && lvl[back] ? (lvl[last] / lvl[back] - 1) * 100 : null;
      }
      const j = last - off;
      return { name, n: counts[name] || 0, a: g.a[j], d: g.d[j], u: g.u[j], ret,
        above50: g.el[j] >= 3 ? (g.ab[j] / g.el[j]) * 100 : null };
    });
  }

  function renderSectors() {
    if (!sectorStats) return;
    const t = theme();
    const on = (name) => state.sec == null || state.sec.includes(name);
    const rows = sectorStats.slice().sort((x, y) => {
      const k = sectorSort.key;
      const vx = k === "name" ? x.name : k === "n" ? x.n : k === "above50" ? x.above50 : x.ret[k];
      const vy = k === "name" ? y.name : k === "n" ? y.n : k === "above50" ? y.above50 : y.ret[k];
      if (vx == null) return 1;
      if (vy == null) return -1;
      return (vx > vy ? 1 : vx < vy ? -1 : 0) * sectorSort.dir;
    });
    const heat = (v) => {
      if (v == null) return "";
      const a = Math.min(Math.abs(v) / 10, 1) * 0.35;
      const rgb = v >= 0 ? t.up : t.down;
      return ` style="background:color-mix(in srgb, ${rgb} ${Math.round(a * 100)}%, transparent)"`;
    };
    const head = (key, label) => `<th><button type="button" data-sort="${key}" class="sort${sectorSort.key === key ? " on" : ""}">${label}${sectorSort.key === key ? (sectorSort.dir < 0 ? " ↓" : " ↑") : ""}</button></th>`;
    $("sector-table").innerHTML =
      `<thead><tr><th class="ck"></th>${head("name", "Sector")}${head("n", "Stocks")}<th class="ad-h">Today ▲ / ▼</th>` +
      SECTOR_WINDOWS.map(([k]) => head(k, k)).join("") + head("above50", "&gt; 50d MA") + `</tr></thead><tbody>` +
      rows.map((r) => {
        const tot = r.a + r.d;
        const wa = tot ? (r.a / tot) * 100 : 0;
        return `<tr class="${on(r.name) ? "" : "off"}">` +
          `<td class="ck"><input type="checkbox" data-sec="${esc(r.name)}" ${on(r.name) ? "checked" : ""} aria-label="Count ${esc(r.name)} in breadth"></td>` +
          `<td class="nm">${esc(r.name)} <button type="button" class="only" data-only="${esc(r.name)}">only</button></td>` +
          `<td>${r.n}</td>` +
          `<td class="adbar"><span class="split" title="${r.a} up, ${r.d} down, ${r.u} unchanged"><span class="sa" style="width:${wa}%"></span></span><span class="cnt">${r.a} / ${r.d}</span></td>` +
          SECTOR_WINDOWS.map(([k]) => `<td class="${cls(r.ret[k])}"${heat(r.ret[k])}>${r.ret[k] == null ? "–" : signed(r.ret[k], (v) => v.toFixed(1)) + "%"}</td>`).join("") +
          `<td>${r.above50 == null ? "–" : Math.round(r.above50) + "%"}</td></tr>`;
      }).join("") + `</tbody>`;
    const nOn = state.sec == null ? sectorStats.length : state.sec.length;
    $("sector-note").textContent = state.sec == null ? "All sectors count in breadth." : `Breadth counts ${nOn} of ${sectorStats.length} sectors (the whole page follows this choice).`;
    $("sec-all").disabled = state.sec == null;
  }

  function setSectors(list) {
    const all = sectorStats.map((r) => r.name);
    state.sec = !list || list.length === all.length ? null : list;
    renderBreadthAll(true);
    renderSectors();
    writeHash();
  }

  // ---------- breadth signals ----------
  const scoreWord = (s) => (s == null ? "" : s >= 4 ? "Bullish breadth" : s <= 1 ? "Bearish breadth" : "Mixed breadth");
  // [name, reading when bullish, reading when bearish]
  const COMP_TEXT = [
    ["AD line vs its 10-day MA", "above: more stocks rising than falling lately", "below: more stocks falling than rising lately"],
    ["McClellan oscillator (19/39)", "above 0: breadth momentum improving", "below 0: breadth momentum fading"],
    ["10-day % advancing", "above 50%: most stocks rose over two weeks", "below 50%: most stocks fell over two weeks"],
    ["10-day money flow", "above 50%: most turnover went into rising stocks", "below 50%: most turnover went into falling stocks"],
    ["Summation index, 5 days", "rising: the slower breadth trend is up", "falling: the slower breadth trend is down"],
  ];

  // Crossover choices follow the active moving averages: AD line x MA n, MA a x MA b, and the
  // McClellan oscillator built on the two shortest of them crossing zero.
  function sigOptions() {
    const ns = state.mas.slice().sort((x, y) => x - y);
    const out = ns.map((n) => ({ id: "ad:" + n, label: "AD line × MA" + n, a: null, b: n }));
    for (let i = 0; i < ns.length; i++)
      for (let j = i + 1; j < ns.length; j++) out.push({ id: `ma:${ns[i]}:${ns[j]}`, label: `MA${ns[i]} × MA${ns[j]}`, a: ns[i], b: ns[j] });
    const [f, sl] = mcPair();
    out.push({ id: "mco", label: `McClellan ${f}/${sl} × 0`, kind: "mco", a: f, b: sl });
    for (const o of out) o.group = "AD line (breadth) — NEPSE afterwards";
    // the same crossovers on the price chart (NEPSE or the chosen company)
    const lab = price ? price.label : "Price";
    const pg = `Price chart: ${lab} — ${lab} afterwards`;
    for (const n of ns) out.push({ id: "p:" + n, label: `${lab} × MA${n}`, kind: "price", a: null, b: n, group: pg });
    for (let i = 0; i < ns.length; i++)
      for (let j = i + 1; j < ns.length; j++) out.push({ id: `pm:${ns[i]}:${ns[j]}`, label: `${lab} MA${ns[i]} × MA${ns[j]}`, kind: "price", a: ns[i], b: ns[j], group: pg });
    return out;
  }
  function defaultSig() {
    const o = sigOptions();
    return (o.find((x) => x.id === "ad:10") || o[0] || { id: "off" }).id;
  }
  function activeSig() {
    if (state.sig === "off") return null;
    const o = sigOptions();
    return o.find((x) => x.id === state.sig) || o.find((x) => x.id === defaultSig()) || null;
  }
  function crossEvents(sg) {
    const b = breadth;
    let fast, slow;
    if (sg.kind === "price") {
      fast = sg.a == null ? price.c : maOf(price, price.c, sg.a);
      slow = maOf(price, price.c, sg.b);
    } else if (sg.kind === "mco") {
      fast = mcoFor(b, sg.a, sg.b);
      slow = fast.map((x) => (x == null ? null : 0));
    } else {
      fast = sg.a == null ? b.ad : maOf(b, b.ad, sg.a);
      slow = maOf(b, b.ad, sg.b);
    }
    const up = [], dn = [];
    let prev = null;
    for (let i = 0; i < dates.length; i++) {
      if (fast[i] == null || slow[i] == null) continue;
      const st = fast[i] > slow[i];
      if (prev !== null && st !== prev) (st ? up : dn).push(i);
      prev = st;
    }
    return { up, dn, above: prev };
  }

  function renderSignals() {
    if (!breadth || !charts) return;
    const t = theme(), b = breadth, last = dates.length - 1;
    for (const btn of document.querySelectorAll("#sig-period button")) btn.setAttribute("aria-pressed", String(btn.dataset.period === state.period));
    const per = PERIODS[state.period].label;

    // score card
    const sc = b.score[last], comp = b.comp[last] || [];
    const vals = [
      `${fmtInt(b.ad[last])} vs ${fmtInt(maOf(b, b.ad, 10)[last])}`,
      signed(b.mco[last], fmtInt),
      b.pctAdv10[last] == null ? "–" : Math.round(b.pctAdv10[last] * 100) + "%",
      b.flow10[last] == null ? "–" : Math.round(b.flow10[last] * 100) + "%",
      signed(b.msi[last] - b.msi[last - 5], fmtInt) + " in 5d",
    ];
    $("score-card").innerHTML =
      `<div class="score-top"><div><div class="k">Breadth score · ${dates[last]}</div>` +
      `<div class="score-big">${sc == null ? "–" : sc}<small>/5</small></div>` +
      `<div class="score-word">${scoreWord(sc)}</div></div>` +
      `<div class="meter" aria-hidden="true">${[0, 1, 2, 3, 4].map((k) => `<span class="${k < sc ? "on" : ""}"></span>`).join("")}</div></div>` +
      `<ul class="comps">` + COMP_TEXT.map(([name, good, bad], k) =>
        `<li class="${comp[k] ? "ok" : "bad"}"><span class="ic" aria-hidden="true">${comp[k] ? "▲" : "▼"}</span>` +
        `<span class="cn">${name}<small>${comp[k] ? good : bad}</small></span>` +
        `<span class="cv">${vals[k]}</span><span class="sr">${comp[k] ? "bullish" : "bearish"}</span></li>`).join("") + `</ul>`;

    // what followed each score
    const buckets = [0, 1, 2, 3, 4, 5].map(() => []);
    for (let i = 0; i < dates.length; i++) if (b.score[i] != null && inPeriod(i) && data.index.c[i] != null) buckets[b.score[i]].push(i);
    const rows = buckets.map((list, s) => Object.assign({ s }, summarize(list, 5), { m20: summarize(list, 20) }));
    const maxAbs = Math.max(0.01, ...rows.map((r) => Math.abs(r.avg || 0)));
    $("score-hist").innerHTML =
      `<h3>What followed each score <small>${per}</small></h3>` +
      `<p class="note">NEPSE over the next 5 trading days, from the next open.</p>` +
      `<table class="bars"><thead><tr><th>Score</th><th class="bar-h">Avg next 5 days</th><th>% up</th><th>20d avg</th><th>Days</th></tr></thead><tbody>` +
      rows.slice().reverse().map((r) => {
        const w = r.avg == null ? 0 : (Math.abs(r.avg) / maxAbs) * 50;
        const bar = `<span class="bar ${r.avg >= 0 ? "pos-bar" : "neg-bar"}" style="width:${w}%;${r.avg >= 0 ? "left:50%" : "right:50%"}"></span>`;
        return `<tr class="${r.s === sc ? "now" : ""}"><td>${r.s}${r.s === sc ? " <span class=\"tag\">now</span>" : ""}</td>` +
          `<td class="bar-c"><span class="track">${bar}<span class="zero"></span></span><span class="${cls(r.avg)} bv">${r.avg == null ? "–" : signed(r.avg) + "%"}</span></td>` +
          `<td>${r.up == null ? "–" : Math.round(r.up) + "%"}</td><td class="${cls(r.m20.avg)}">${r.m20.avg == null ? "–" : signed(r.m20.avg) + "%"}</td><td>${fmtInt(r.n)}</td></tr>`;
      }).join("") + `</tbody></table>`;

    // crossover select + stats + markers
    const opts = sigOptions();
    const sg = activeSig();
    const groups = [];
    for (const o of opts) { let g = groups.find((x) => x.name === o.group); if (!g) groups.push(g = { name: o.group, items: [] }); g.items.push(o); }
    $("sig-select").innerHTML = `<option value="off">Off (no markers)</option>` +
      groups.map((g) => `<optgroup label="${esc(g.name)}">` +
        g.items.map((o) => `<option value="${o.id}"${sg && sg.id === o.id ? " selected" : ""}>${esc(o.label)}</option>`).join("") + `</optgroup>`).join("");
    if (!sg) $("sig-select").value = "off";
    series.ad.setMarkers([]);
    for (const [c, s] of maSeries) if (c === charts.ad) s.setMarkers([]);
    series.candles.setMarkers([]);
    if (!sg) {
      $("cross-body").innerHTML = `<p class="note">Pick a crossover to mark it on the chart and see what happened next. The choices follow the moving averages you have switched on.</p>`;
      return;
    }
    const onPrice = sg.kind === "price";
    const src = onPrice ? price : data.index;
    const target = onPrice ? price.label : "NEPSE";
    const ev = crossEvents(sg);
    const mk = ev.up.map((i) => ({ i, up: true })).concat(ev.dn.map((i) => ({ i, up: false }))).sort((x, y) => x.i - y.i);
    // With the raw AD line hidden, its markers would vanish too, so draw them on a visible MA line instead.
    (onPrice ? series.candles : (!state.adLine && adMaSeries()) || series.ad).setMarkers(mk.map((m) => ({
      time: dates[m.i], position: m.up ? "belowBar" : "aboveBar", shape: m.up ? "arrowUp" : "arrowDown", color: m.up ? t.up : t.down, size: 1,
    })));
    const lastEv = mk[mk.length - 1];
    const upL = ev.up.filter(inPeriod), dnL = ev.dn.filter(inPeriod);
    const base = [];
    for (let i = 0; i < dates.length; i++) if (inPeriod(i) && src.c[i] != null) base.push(i);
    const st = [["Bullish crosses ▲", upL], ["Bearish crosses ▼", dnL], ["Any day (baseline)", base]].map(([name, l]) => [name, summarize(l, 5, src), summarize(l, 20, src)]);
    const spread5 = st[0][1].avg - st[1][1].avg, spread20 = st[0][2].avg - st[1][2].avg;
    const what = onPrice
      ? (sg.a == null ? `${esc(target)} closed ${"%DIR%"} its ${sg.b}-day MA` : `${esc(target)}'s ${sg.a}-day MA moved ${"%DIR%"} its ${sg.b}-day MA`)
      : sg.kind === "mco" ? `the McClellan oscillator (${sg.a}/${sg.b}) turned ${"%DIR%"}`
      : sg.a == null ? `the AD line moved ${"%DIR%"} its ${sg.b}-day MA` : `the AD line's ${sg.a}-day MA moved ${"%DIR%"} its ${sg.b}-day MA`;
    $("cross-body").innerHTML =
      (lastEv ? `<p class="latest"><span class="${lastEv.up ? "pos" : "neg"}">${lastEv.up ? "▲ Bullish" : "▼ Bearish"}</span> since ${dates[lastEv.i]}: ` +
        `${what.replace("%DIR%", sg.kind === "mco" ? (lastEv.up ? "positive" : "negative") : lastEv.up ? "above" : "below")}.</p>` : "") +
      `<table class="xt"><thead><tr><th></th><th>Times</th><th>Next 5d</th><th>% up</th><th>Next 20d</th><th>% up</th></tr></thead><tbody>` +
      st.map(([name, s5, s20]) => `<tr><td>${name}</td><td>${fmtInt(s5.n)}</td><td class="${cls(s5.avg)}">${s5.avg == null ? "–" : signed(s5.avg) + "%"}</td>` +
        `<td>${s5.up == null ? "–" : Math.round(s5.up) + "%"}</td><td class="${cls(s20.avg)}">${s20.avg == null ? "–" : signed(s20.avg) + "%"}</td>` +
        `<td>${s20.up == null ? "–" : Math.round(s20.up) + "%"}</td></tr>`).join("") + `</tbody></table>` +
      `<p class="note">Returns of <b>${esc(target)}</b>${onPrice && price.adjusted ? " (bonus-adjusted)" : ""}, from its next open.</p>` +
      (isFinite(spread5) ? `<p class="note">${per[0].toUpperCase() + per.slice(1)}, ${esc(target)} did <b class="${cls(spread5)}">${signed(spread5)}%</b> better over 5 days and ` +
        `<b class="${cls(spread20)}">${signed(spread20)}%</b> over 20 days after a bullish cross than after a bearish one.` +
        (upL.length < 15 ? ` Only ${upL.length} bullish crosses — treat as anecdotal.` : "") + `</p>` : "");
  }

  // ---------- rule backtester ----------
  // Same mechanics as backtest() in scripts/signal_study.py: the rule is read at day k's
  // close, the position changes at day k+1's open (so day k+1's opening gap still belongs
  // to the old position), and every buy or sell pays `cost`. Long NEPSE or cash.
  let btCharts = null, btPeriod = "all";

  function btConditions() {
    const f = $("bt-form").elements, b = breadth, ix = data.index;
    const int = (el, lo, hi, dflt) => { const v = Math.round(Number(el.value)); return v >= lo && v <= hi ? v : dflt; };
    const conds = [];
    if (f.flow.checked) {
      const m = int(f.flowMin, 1, 99, 50) / 100;
      conds.push({ text: `money flow above ${Math.round(m * 100)}%`, ok: (i) => b.flow10[i] != null && b.flow10[i] > m });
    }
    if (f.score.checked) {
      const m = int(f.scoreMin, 0, 5, 3);
      conds.push({ text: `score at least ${m}`, ok: (i) => b.score[i] != null && b.score[i] >= m });
    }
    if (f.adma.checked) {
      const n = int(f.adN, 2, 500, 10), ma = maOf(b, b.ad, n);
      conds.push({ text: `AD line above its ${n}-day MA`, ok: (i) => ma[i] != null && b.ad[i] > ma[i] });
    }
    if (f.adx.checked) {
      const a = int(f.adA, 2, 500, 10), c = int(f.adB, 2, 500, 20), ma = maOf(b, b.ad, a), mb = maOf(b, b.ad, c);
      conds.push({ text: `AD ${a}-day MA above its ${c}-day MA`, ok: (i) => ma[i] != null && mb[i] != null && ma[i] > mb[i] });
    }
    if (f.mco.checked) conds.push({ text: "McClellan (19/39) above 0", ok: (i) => b.mco[i] != null && b.mco[i] > 0 });
    if (f.msi.checked) conds.push({ text: "summation index rising", ok: (i) => i >= 5 && b.msi[i] - b.msi[i - 5] > 0 });
    if (f.px.checked) {
      const n = int(f.pxN, 2, 500, 20), ma = maOf(ix, ix.c, n);
      conds.push({ text: `NEPSE above its ${n}-day MA`, ok: (i) => ma[i] != null && ix.c[i] > ma[i] });
    }
    const cost = Math.min(Math.max(Number(f.cost.value) || 0, 0), 5) / 100;
    return { conds, cost };
  }

  function runBacktest() {
    if (!breadth || !$("bt-form")) return;
    const { conds, cost } = btConditions();
    const ix = data.index, days = idxDays, K = days.length;
    const pos = days.map((i) => (conds.length && conds.every((c) => c.ok(i)) ? 1 : 0));
    const per = PERIODS[btPeriod];
    const rows = [];   // {i, r, bh}
    for (let k = 2; k < K; k++) {
      const i = days[k];
      if (dates[i] < per.from || dates[i] >= per.to) continue;
      const gap = ix.o[i] / ix.c[days[k - 1]] - 1, intra = ix.c[i] / ix.o[i] - 1;
      const session = pos[k - 1], overnight = pos[k - 2];
      const r = (1 + overnight * gap) * (1 + session * intra) - 1 - Math.abs(session - overnight) * cost;
      rows.push({ i, r, bh: ix.c[i] / ix.c[days[k - 1]] - 1, inMkt: session, trade: Math.abs(session - overnight) });
    }
    const stats = (key) => {
      let eq = 1, peak = 1, dd = 0, sum = 0, sum2 = 0;
      const curve = [], under = [];
      for (const row of rows) {
        const r = row[key];
        eq *= 1 + r; peak = Math.max(peak, eq); dd = Math.min(dd, eq / peak - 1);
        sum += r; sum2 += r * r;
        curve.push({ time: dates[row.i], value: eq * 100 });
        under.push({ time: dates[row.i], value: (eq / peak - 1) * 100 });
      }
      const n = rows.length, yrs = n / 240, mean = sum / n, sd = Math.sqrt(Math.max(sum2 / n - mean * mean, 0));
      return { total: (eq - 1) * 100, cagr: (Math.pow(eq, 1 / yrs) - 1) * 100, dd: dd * 100, sharpe: sd ? (mean / sd) * Math.sqrt(240) : 0, curve, under };
    };
    const R = stats("r"), B = stats("bh");
    const yrs = rows.length / 240;
    const invested = (rows.reduce((x, r) => x + r.inMkt, 0) / rows.length) * 100;
    const trips = rows.reduce((x, r) => x + r.trade, 0) / 2 / yrs;
    const lastK = K - 1, nowIn = pos[lastK] === 1;
    const failing = conds.filter((c) => !c.ok(days[lastK])).map((c) => c.text);
    const t = theme();
    const row = (label, a, b2, fmtf, better) =>
      `<tr><td>${label}</td><td class="${better ? cls(better(a, b2)) : ""}">${fmtf(a)}</td><td>${fmtf(b2)}</td></tr>`;
    const pct = (v) => signed(v, (x) => x.toFixed(1)) + "%";
    $("bt-res").innerHTML =
      (conds.length
        ? `<p class="bt-now ${nowIn ? "in" : "out"}"><b>${nowIn ? "In the market" : "In cash"}</b> as of ${dates[days[lastK]]}` +
          (nowIn ? ": every condition holds." : `: ${failing.map(esc).join(", ")} ${failing.length > 1 ? "are" : "is"} not met.`) + `</p>`
        : `<p class="bt-now out">Tick at least one condition.</p>`) +
      `<table class="xt bt-table"><thead><tr><th>${PERIODS[btPeriod].label}</th><th>Your rule</th><th>Buy &amp; hold</th></tr></thead><tbody>` +
      row("Return a year", R.cagr, B.cagr, pct, (a, c) => a - c) +
      row("Total return", R.total, B.total, (v) => signed(v, fmtInt) + "%", (a, c) => a - c) +
      row("Worst drawdown", R.dd, B.dd, pct, (a, c) => a - c) +
      row("Return per unit of risk", R.sharpe, B.sharpe, (v) => v.toFixed(2), (a, c) => a - c) +
      `<tr><td>Time in the market</td><td>${Math.round(invested)}%</td><td>100%</td></tr>` +
      `<tr><td>Round trips a year</td><td>${trips.toFixed(1)}</td><td>0</td></tr>` +
      `</tbody></table>` +
      `<p class="note">${rows.length.toLocaleString()} trading days · cost ${(cost * 100).toFixed(2)}% per buy or sell · green/red = better/worse than buy &amp; hold.</p>`;

    if (!btCharts) {
      const mk = (id, log) => {
        const el = $(id);
        const c = LC.createChart(el, Object.assign(chartOptions(t, id === "c-dd", false, id === "c-dd"),
          { rightPriceScale: { borderColor: t.border, minimumWidth: 84, mode: log ? LC.PriceScaleMode.Logarithmic : LC.PriceScaleMode.Normal } }));
        c.resize(el.clientWidth, el.clientHeight);
        return c;
      };
      btCharts = { eq: mk("c-bt", true), dd: mk("c-dd", false) };
      const so = (color, w) => ({ color, lineWidth: w, priceLineVisible: false, lastValueVisible: true, priceFormat: { type: "price", precision: 0, minMove: 1 } });
      btCharts.s = {
        eqB: btCharts.eq.addLineSeries(so(t.muted, 1.5)), eqR: btCharts.eq.addLineSeries(so(t.ma[0], 2)),
        ddB: btCharts.dd.addLineSeries(so(t.muted, 1.5)), ddR: btCharts.dd.addLineSeries(so(t.ma[0], 2)),
      };
      let sync = false;
      const both = [btCharts.eq, btCharts.dd];
      for (const c of both) c.timeScale().subscribeVisibleLogicalRangeChange((r) => {
        if (sync || !r) return; sync = true; for (const o of both) if (o !== c) o.timeScale().setVisibleLogicalRange(r); sync = false;
      });
      new ResizeObserver(() => { for (const [id, c] of [["c-bt", btCharts.eq], ["c-dd", btCharts.dd]]) { const el = $(id); c.resize(el.clientWidth, el.clientHeight); } }).observe($("bt-chart"));
    }
    btCharts.s.eqR.setData(R.curve); btCharts.s.eqB.setData(B.curve);
    btCharts.s.ddR.setData(R.under); btCharts.s.ddB.setData(B.under);
    btCharts.eq.timeScale().fitContent(); btCharts.dd.timeScale().fitContent();
    $("bt-legend").innerHTML =
      `<span class="item"><span class="sw sw-line" style="background:${t.ma[0]}"></span>Your rule</span>` +
      `<span class="item"><span class="sw sw-line" style="background:${t.muted}"></span>Buy &amp; hold NEPSE</span>` +
      `<span class="item opt">top: growth of 100 (log scale) · bottom: % below the previous peak</span>`;
    for (const btn of document.querySelectorAll("#bt-period button")) btn.setAttribute("aria-pressed", String(btn.dataset.period === btPeriod));
  }

  function btApplyTheme() {
    if (!btCharts) return;
    const t = theme();
    btCharts.eq.applyOptions(chartOptions(t, false, false, false));
    btCharts.dd.applyOptions(chartOptions(t, true, false, true));
    btCharts.eq.priceScale("right").applyOptions({ mode: LC.PriceScaleMode.Logarithmic });
    btCharts.s.eqR.applyOptions({ color: t.ma[0] }); btCharts.s.ddR.applyOptions({ color: t.ma[0] });
    btCharts.s.eqB.applyOptions({ color: t.muted }); btCharts.s.ddB.applyOptions({ color: t.muted });
    runBacktest();
  }

  function applyRange() {
    const n = dates.length;
    let from = 0;
    if (state.range !== "ALL") {
      const end = new Date(dates[n - 1] + "T00:00:00Z");
      end.setUTCMonth(end.getUTCMonth() - RANGE_MONTHS[state.range]);
      const cutoff = end.toISOString().slice(0, 10);
      from = dates.findIndex((d) => d >= cutoff);
      if (from < 0) from = 0;
    }
    charts.price.timeScale().setVisibleLogicalRange({ from: from - 0.5, to: n - 1 + 4 });
    for (const b of document.querySelectorAll("#ranges button")) b.setAttribute("aria-pressed", String(b.dataset.range === state.range));
  }

  // ---------- readouts ----------
  function lastIndexWith(arr) { for (let i = arr.length - 1; i >= 0; i--) if (arr[i] != null) return i; return -1; }

  function renderLegends(i) {
    const t = theme();
    const p = price, b = breadth;
    const at = i == null ? lastIndexWith(p.c) : i;
    const bi = i == null ? dates.length - 1 : i;
    const sw = (color, line) => `<span class="sw${line ? " sw-line" : ""}" style="background:${color}"></span>`;
    const maItems = (value) => state.mas.slice().sort((x, y) => x - y)
      .map((n) => `<span class="item">${maSwatch(n)}MA${n} ${value(n)}</span>`).join("");

    let html = `<span class="item"><b>${esc(p.label)}</b>${p.kind ? `<span class="tag">${TYPE_LABEL[p.kind]}</span>` : ""}` +
      (p.adjusted ? `<span class="tag" title="Earlier prices scaled for ${p.adjusted} bonus/rights adjustment(s)">adjusted</span>` : "") + `</span>`;
    if (at >= 0 && p.c[at] != null) {
      const chg = p.prev[at] ? ((p.c[at] - p.prev[at]) / p.prev[at]) * 100 : null;
      html += `<span class="item">${dates[at]}</span>` +
        `<span class="item opt">O ${fmt(p.o[at])}</span><span class="item opt">H ${fmt(p.h[at])}</span>` +
        `<span class="item opt">L ${fmt(p.l[at])}</span><span class="item">C <b>${fmt(p.c[at])}</b></span>` +
        `<span class="item ${cls(chg)}">${signed(chg)}%</span>` +
        maItems((n) => fmt(maOf(p, p.c, n)[at])) +
        `<span class="item opt">Turnover ${npr(p.t[at])}</span>`;
    } else if (i != null) {
      html += `<span class="item">${dates[i]} · no trade</span>`;
    }
    $("lg-price").innerHTML = html;

    $("lg-ad").innerHTML =
      `<span class="item"><b>Advance/Decline line</b></span>` +
      `<span class="item opt">${dates[bi]}</span>` +
      (state.adLine
        ? `<span class="item">${sw(t.ad, 1)}<b>${fmtInt(b.ad[bi])}</b> <span class="${cls(b.net[bi])}">(${signed(b.net[bi], fmtInt)})</span></span>`
        : `<span class="item opt">AD line hidden · today ${signed(b.net[bi], fmtInt)}</span>`) +
      maItems((n) => fmtInt(maOf(b, b.ad, n)[bi]));

    if (state.sec) $("lg-ad").innerHTML += `<span class="item"><span class="tag">${state.sec.length === 1 ? esc(state.sec[0]) + " only" : state.sec.length + " sectors"}</span></span>`;
    const sg = activeSig();
    const xItem = sg ? `<span class="item opt"><span class="pos">▲</span><span class="neg">▼</span> ${esc(sg.label)} crosses</span>` : "";
    if (sg && sg.kind !== "price") $("lg-ad").innerHTML += xItem;
    if (sg && sg.kind === "price") $("lg-price").innerHTML += xItem;

    if (state.pane === "mcclellan") {
      const [f, sl] = mcPair(), v = mcLive()[bi];
      $("lg-hist").innerHTML =
        `<span class="item"><b>McClellan oscillator ${f}/${sl}</b></span>` +
        `<span class="item">${sw(v >= 0 ? t.up : t.down)}<span class="${cls(v)}">${signed(v, fmtInt)}</span></span>` +
        `<span class="item opt">${f}-day minus ${sl}-day EMA of net % advancing · ` +
        (state.mas.length >= 2 ? "follows your two shortest moving averages" : "classic setting; turn on two moving averages to change it") + `</span>`;
    } else if (state.pane === "flow") {
      const v = b.flow10[bi];
      $("lg-hist").innerHTML =
        `<span class="item"><b>Money flow, 10-day</b></span>` +
        `<span class="item">${sw(t.ink, 1)}${v == null ? "–" : Math.round(v * 100) + "%"} of turnover in rising stocks</span>` +
        `<span class="item opt">today ${b.flow[bi] == null ? "–" : Math.round(b.flow[bi] * 100) + "%"} · dashed line = 50%</span>`;
    } else if (state.pane === "above50") {
      const v = b.above50[bi];
      $("lg-hist").innerHTML =
        `<span class="item"><b>% above 50-day average</b></span>` +
        `<span class="item">${sw(t.ink, 1)}${v == null ? "–" : Math.round(v) + "%"} (${fmtInt(b.ab[bi])} of ${fmtInt(b.el[bi])})</span>` +
        `<span class="item opt">bonus-adjusted prices · context only, not predictive since 2020</span>`;
    } else if (state.pane === "hilo") {
      $("lg-hist").innerHTML =
        `<span class="item"><b>52-week highs / lows</b></span>` +
        `<span class="item">${sw(t.up)}New highs ${fmtInt(b.hi[bi])}</span>` +
        `<span class="item">${sw(t.down)}New lows ${fmtInt(b.lo[bi])}</span>`;
    } else if (state.pane === "rs") {
      const v = b.rs[bi];
      const since = v == null ? null : (100 / v - 1) * 100;
      $("lg-hist").innerHTML =
        `<span class="item"><b>Average stock vs NEPSE</b></span>` +
        `<span class="item">${sw(t.ink, 1)}${v == null ? "–" : v.toFixed(1)}</span>` +
        (since == null || bi === dates.length - 1 ? `<span class="item opt">equal-weight average ÷ NEPSE, = 100 on the latest day · rising = most stocks beating the index</span>`
          : `<span class="item">since ${dates[bi]}: average stock <span class="${cls(since)}">${signed(since)}%</span> vs NEPSE</span>`);
    } else {
      $("lg-hist").innerHTML =
        `<span class="item"><b>Daily breadth</b></span>` +
        `<span class="item">${sw(t.up)}Advancers ${fmtInt(b.a[bi])}</span>` +
        `<span class="item">${sw(t.down)}Decliners ${fmtInt(b.d[bi])}</span>` +
        `<span class="item opt">Unchanged ${fmtInt(b.u[bi])}</span>`;
    }
  }

  function renderTiles() {
    const t = theme();
    const ix = data.index, b = breadth, n = dates.length;
    const li = lastIndexWith(ix.c);
    let pi = li - 1; while (pi >= 0 && ix.c[pi] == null) pi--;
    const chg = pi >= 0 ? ix.c[li] - ix.c[pi] : null;
    const pct = pi >= 0 ? (chg / ix.c[pi]) * 100 : null;
    const last = n - 1;
    const total = b.a[last] + b.d[last] + b.u[last];
    const share = (x) => (total ? Math.round((x / total) * 100) + "% of " + fmtInt(total) : "");
    const tile = (k, v, d) => `<div class="tile"><div class="k">${k}</div><div class="v">${v}</div><div class="d">${d}</div></div>`;
    $("tiles").innerHTML =
      tile(`NEPSE · ${dates[li]}`, fmt(ix.c[li]), `<span class="${cls(chg)}">${signed(chg)} (${signed(pct)}%)</span> · Turnover ${npr(ix.t[li])}`) +
      tile(`<span class="sw" style="background:${t.up}"></span>Advancers`, fmtInt(b.a[last]), share(b.a[last])) +
      tile(`<span class="sw" style="background:${t.down}"></span>Decliners`, fmtInt(b.d[last]), share(b.d[last])) +
      tile("Breadth score", (b.score[last] == null ? "–" : b.score[last] + "<small>/5</small>"),
        `${scoreWord(b.score[last])} · <button type="button" class="linkish" data-scroll="signals">details</button>`) +
      tile("AD line, 5-day change", signed(b.ad[last] - b.ad[Math.max(0, last - 5)], fmtInt), `Today ${signed(b.net[last], fmtInt)}`);
  }

  function renderTable() {
    const ix = data.index, b = breadth, n = dates.length;
    const rows = [];
    for (let i = n - 1; i >= Math.max(0, n - 10); i--) {
      let pi = i - 1; while (pi >= 0 && ix.c[pi] == null) pi--;
      const pct = ix.c[i] != null && pi >= 0 ? ((ix.c[i] - ix.c[pi]) / ix.c[pi]) * 100 : null;
      rows.push(`<tr><td>${dates[i]}</td><td>${fmt(ix.c[i])}</td><td class="${cls(pct)}">${pct == null ? "–" : signed(pct) + "%"}</td>` +
        `<td>${fmtInt(b.a[i])}</td><td>${fmtInt(b.d[i])}</td><td>${fmtInt(b.u[i])}</td><td class="${cls(b.net[i])}">${signed(b.net[i], fmtInt)}</td></tr>`);
    }
    document.querySelector("#recent-table tbody").innerHTML = rows.join("");
  }

  function renderBreadthAll(keepRange) {
    const r = keepRange ? charts.price.timeScale().getVisibleLogicalRange() : null;
    computeBreadth();
    setBreadthData();
    renderMas();
    if (r) charts.price.timeScale().setVisibleLogicalRange(r);
    renderTiles();
    renderTable();
    renderSignals();
    runBacktest();
    renderLegends(null);
    for (const id of ["t-mf", "t-deb"]) {
      $(id).disabled = state.sec != null;
      $(id).title = state.sec != null ? "Not counted while a sector filter is on" : "";
    }
    $("t-mf").setAttribute("aria-pressed", String(state.mf));
    $("t-deb").setAttribute("aria-pressed", String(state.deb));
  }

  async function selectSymbol(sym) {
    sym = (sym || "NEPSE").trim().toUpperCase();
    if (sym === "" || sym === "NEPSE" || sym.startsWith("NEPSE ")) sym = "NEPSE";
    if (sym !== "NEPSE" && !typeOf[sym]) { $("symbol").value = state.symbol; return; }
    const r = charts.price.timeScale().getVisibleLogicalRange();
    try {
      price = sym === "NEPSE" ? priceFromIndex() : await loadCompany(sym);
      state.symbol = sym;
    } catch (e) {
      console.error(e);
      $("symbol").value = state.symbol;
      return;
    }
    $("symbol").value = sym;
    setPriceData();
    renderMas();
    renderSignals();
    if (r) charts.price.timeScale().setVisibleLogicalRange(r);
    renderLegends(null);
    writeHash();
  }

  function downloadCsv() {
    const ix = data.index, b = breadth;
    const mas = state.mas.slice().sort((x, y) => x - y);
    const adMa = mas.map((n) => maOf(b, b.ad, n));
    const ixMa = mas.map((n) => sma(ix.c, n));
    const r = (v, k) => (v == null ? "" : +v.toFixed(k));
    const lines = [["date,advancers,decliners,unchanged,net_advances,ad_line", ...mas.map((n) => "ad_line_ma" + n),
      "nepse_close", ...mas.map((n) => "nepse_close_ma" + n)].join(",")];
    dates.forEach((d, i) => lines.push([d, b.a[i], b.d[i], b.u[i], b.net[i], b.ad[i], ...adMa.map((m) => r(m[i], 2)),
      r(ix.c[i], 2), ...ixMa.map((m) => r(m[i], 2))].join(",")));
    const parts = ["nepse-breadth"];
    if (!state.mf) parts.push("ex-mutual-funds");
    if (!state.deb) parts.push("ex-debentures");
    const url = URL.createObjectURL(new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
    const a = Object.assign(document.createElement("a"), { href: url, download: parts.join("-") + ".csv" });
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function wireControls() {
    $("t-mf").addEventListener("click", () => { state.mf = !state.mf; renderBreadthAll(true); writeHash(); });
    $("t-deb").addEventListener("click", () => { state.deb = !state.deb; renderBreadthAll(true); writeHash(); });
    $("t-adline").addEventListener("click", () => {
      state.adLine = !state.adLine;
      applyAdLine();
      renderSignals();  // moves the crossover markers to/from the raw line
      renderLegends(null);
      writeHash();
    });
    $("t-adj").addEventListener("change", (e) => { state.adj = e.target.checked; selectSymbol(state.symbol); });
    for (const b of document.querySelectorAll("#ranges button")) {
      b.addEventListener("click", () => { state.range = b.dataset.range; applyRange(); writeHash(); });
    }
    const input = $("symbol");
    input.addEventListener("change", () => selectSymbol(input.value.split(" ")[0]));
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") input.blur(); });
    input.addEventListener("focus", () => input.select());
    $("download").addEventListener("click", downloadCsv);
    $("tiles").addEventListener("click", (e) => {
      const b = e.target.closest("[data-scroll]");
      if (b) $(b.dataset.scroll).scrollIntoView({ behavior: "smooth" });
    });
    $("sector-table").addEventListener("click", (e) => {
      const sortBtn = e.target.closest("button[data-sort]");
      if (sortBtn) {
        const k = sortBtn.dataset.sort;
        sectorSort = { key: k, dir: sectorSort.key === k ? -sectorSort.dir : k === "name" ? 1 : -1 };
        renderSectors();
        return;
      }
      const only = e.target.closest("button[data-only]");
      if (only) setSectors([only.dataset.only]);
    });
    $("sector-table").addEventListener("change", (e) => {
      const box = e.target.closest("input[data-sec]");
      if (!box) return;
      const cur = new Set(state.sec == null ? sectorStats.map((r) => r.name) : state.sec);
      if (box.checked) cur.add(box.dataset.sec); else cur.delete(box.dataset.sec);
      if (!cur.size) { box.checked = true; return; }   // keep at least one sector
      setSectors(sectorStats.map((r) => r.name).filter((x) => cur.has(x)));
    });
    $("sec-all").addEventListener("click", () => setSectors(null));
    let btTimer = null;
    const btLater = () => { clearTimeout(btTimer); btTimer = setTimeout(runBacktest, 150); };
    $("bt-form").addEventListener("input", btLater);
    $("bt-form").addEventListener("change", btLater);
    $("bt-form").addEventListener("submit", (e) => e.preventDefault());
    for (const btn of document.querySelectorAll("#bt-period button")) {
      btn.addEventListener("click", () => { btPeriod = btn.dataset.period; runBacktest(); });
    }
    for (const btn of document.querySelectorAll("#panes-mode button")) {
      btn.addEventListener("click", () => { setPane(btn.dataset.pane); renderLegends(null); writeHash(); });
    }
    for (const btn of document.querySelectorAll("#sig-period button")) {
      btn.addEventListener("click", () => { state.period = btn.dataset.period; renderSignals(); writeHash(); });
    }
    $("sig-select").addEventListener("change", (e) => { state.sig = e.target.value; renderSignals(); renderLegends(null); writeHash(); });
    $("ma-chips").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-n]");
      if (b) toggleMa(Number(b.dataset.n));
    });
    $("ma-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const field = $("ma-input");
      const n = Number(field.value);
      if (!validDays(n)) { setMaMessage(`Enter a whole number of days from ${MA_MIN_DAYS} to ${MA_MAX_DAYS}.`); return; }
      field.value = "";
      toggleMa(n, true);
    });
  }

  // "Data through ..." line; amber when no new trading day has arrived for a while.
  // More than 4 days covers a normal Fri-Sat weekend plus a day's slack; longer
  // gaps are either a market holiday or a missed update.
  function renderFreshness() {
    const nptNow = new Date(Date.now() + (5 * 60 + 45) * 60000);   // Nepal is UTC+5:45
    const todayNpt = nptNow.toISOString().slice(0, 10);
    const days = Math.round((Date.parse(todayNpt) - Date.parse(data.last_date)) / 86400000);
    const wd = new Date(data.last_date + "T00:00:00Z").toLocaleDateString("en-US", { weekday: "short", timeZone: "UTC" });
    let built = "";
    if (data.generated_at) {
      const g = new Date(Date.parse(data.generated_at) + (5 * 60 + 45) * 60000).toISOString();
      built = ` · site rebuilt ${g.slice(0, 10) === todayNpt ? "today" : g.slice(0, 10)} ${g.slice(11, 16)} NPT`;
    }
    const el = $("updated");
    el.className = days > 4 ? "fresh stale" : "fresh";
    el.textContent = `Data through ${wd} ${data.last_date}${built}` +
      (days > 4 ? ` · no new trading day for ${days} days (market holiday, or a missed update)` : "");
  }

  async function main() {
    readHash();
    const status = $("status");
    status.hidden = false;
    status.textContent = "Loading market data…";
    try {
      const res = await fetch("data/market.json", { cache: "no-cache" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      data = await res.json();
    } catch (e) {
      status.textContent = "Could not load data/market.json (" + e.message + ").";
      $("updated").textContent = "";
      return;
    }
    dates = data.dates;
    const counts = { equity: 0, mutual_fund: 0, debenture: 0 };
    const opts = ['<option value="NEPSE">NEPSE Index</option>'];
    for (const [sym, kind, , sec] of data.securities) {
      typeOf[sym] = kind;
      counts[kind]++;
      opts.push(`<option value="${esc(sym)}">${kind === "equity" && sec ? esc(sec) : TYPE_LABEL[kind]}</option>`);
    }
    $("symbols").innerHTML = opts.join("");
    for (const k of Object.keys(counts)) $("n-" + k).textContent = counts[k];
    $("t-adj").checked = state.adj;
    renderFreshness();

    buildForward();
    if (state.sec) state.sec = state.sec.filter((x) => data.sectors[x]);
    if (state.sec && !state.sec.length) state.sec = null;
    buildSectorStats();
    createCharts();
    setPane(state.pane);
    applyAdLine();
    price = priceFromIndex();
    setPriceData();
    renderBreadthAll(false);
    renderSectors();
    applyRange();
    wireControls();
    status.hidden = true;
    if (state.symbol !== "NEPSE") await selectSymbol(state.symbol);
    // The price-axis width is measured on first paint and narrows the plot,
    // which would shift the range set above, so set it again once drawn.
    requestAnimationFrame(() => requestAnimationFrame(applyRange));
  }

  // Started by screener.js the first time the "Market breadth" view is opened, so the
  // 2.5 MB market.json and the charts only load when someone looks at them.
  let started = false;
  window.NepseMarket = {
    start() { if (!started) { started = true; main(); } },
    openSymbol(sym) { if (started && charts) selectSymbol(sym); else state.symbol = sym; },
  };
})();
