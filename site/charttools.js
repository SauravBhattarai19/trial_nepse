// A small TradingView-style tool strip for Lightweight Charts panes: reset, zoom,
// jump to latest, log scale, chart type, horizontal and trend lines (saved per
// chart in this browser), PNG snapshot and full screen. Used by the Stock view
// (screener.js) and the Market breadth chart (app.js).
//
//   const tools = ChartTools.attach({
//     host,            // element that goes full screen and owns the keyboard
//     before,          // the strip is inserted before this element
//     float,           // element (position: relative) that holds the "latest »" button
//     panes,           // [{ chart, el }], first = the price pane drawings go on
//     main,            // () => the series drawings and the magnet use
//     times,           // () => the shared date axis (logical index -> time)
//     reset,           // () => re-apply the default visible range
//     key,             // () => localStorage key for this chart's drawings (or null)
//     title,           // () => text for the snapshot header / file name
//     types,           // optional { list: [[id, label]], get(), set(id) }
//     scales,          // price scale ids to auto-scale on reset (default ["right"])
//   });
//   tools.load() / tools.unload()   after / before replacing the chart data
//   tools.sync()                    refresh pressed states (log, type)
//   tools.redraw()                  re-create drawings (main series changed)
//   tools.destroy()
(function () {
  "use strict";
  const LC = window.LightweightCharts;
  if (!LC) return;

  const P = {
    reset: '<path d="M3.5 8a6.5 6.5 0 1 1 1.9 4.6"/><path d="M3.5 3v5h5"/>',
    zin: '<circle cx="8" cy="8" r="5.5"/><path d="M8 5.5v5M5.5 8h5M12 12l4 4"/>',
    zout: '<circle cx="8" cy="8" r="5.5"/><path d="M5.5 8h5M12 12l4 4"/>',
    latest: '<path d="M4 4l5 6-5 6M10 4l5 6-5 6"/>',
    candle: '<path d="M6 2v3M6 13v5M14 4v3M14 15v3"/><rect x="4" y="5" width="4" height="8"/><rect x="12" y="7" width="4" height="8" fill="currentColor"/>',
    bar: '<path d="M6 3v14M3 6h3M6 13h3M14 3v14M11 12h3M14 6h3"/>',
    line: '<path d="M2 15l5-6 4 3 7-9"/>',
    log: '<path d="M3 17C6 17 9 15 11 10S15 3 17 3"/><path d="M3 3v14h14"/>',
    hline: '<path d="M2 10h16"/><circle cx="10" cy="10" r="1.8" fill="currentColor"/>',
    trend: '<path d="M3 16L17 4"/><circle cx="3.5" cy="15.5" r="1.8" fill="currentColor"/><circle cx="16.5" cy="4.5" r="1.8" fill="currentColor"/>',
    undo: '<path d="M7 4L3 8l4 4"/><path d="M3 8h9a5 5 0 0 1 0 10H8"/>',
    clear: '<path d="M4 6h12M8 6V4h4v2M6 6l1 11h6l1-11"/>',
    shot: '<path d="M3 7h3l2-2h4l2 2h3v9H3z"/><circle cx="10" cy="11" r="3"/>',
    max: '<path d="M3 8V3h5M12 3h5v5M17 12v5h-5M8 17H3v-5"/>',
    min: '<path d="M8 3v5H3M17 8h-5V3M12 17v-5h5M3 12h5v5"/>',
  };
  const svg = (k) => `<svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[k]}</svg>`;
  const css = (n) => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
  const fin = (x) => typeof x === "number" && isFinite(x);
  const store = {
    get(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch (e) { return null; } },
    set(k, v) { try { if (v && v.length) localStorage.setItem(k, JSON.stringify(v)); else localStorage.removeItem(k); } catch (e) { /* private mode */ } },
  };

  function attach(o) {
    if (o.host._ct) o.host._ct.destroy();
    const c0 = o.panes[0].chart, scales = o.scales || ["right"];
    let mode = null, pending = null, preview = null, hover = false, key = null, alive = true, raf = 0, last = "";
    let drawings = [], drawn = [], cleared = null;

    // ------------------------------------------------------------- the strip
    const bar = document.createElement("div");
    bar.className = "ct-bar";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", "Chart tools");
    const b = (id, icon, label, tip, cls) =>
      `<button type="button" class="ct-b${cls ? " " + cls : ""}" data-ct="${id}" title="${tip}" aria-label="${label}">${svg(icon)}<span class="ct-l">${label}</span></button>`;
    const sep = '<span class="ct-sep" aria-hidden="true"></span>';
    bar.innerHTML = [
      b("reset", "reset", "Reset", "Reset zoom and price scale (R, or double-click the chart)", "ct-keep"),
      b("in", "zin", "Zoom in", "Zoom in (+)"),
      b("out", "zout", "Zoom out", "Zoom out (−)"),
      b("latest", "latest", "Latest", "Jump to the latest bar (End)", "ct-lab"),
      sep,
      o.types ? o.types.list.map(([id, lab]) => b("type:" + id, id, lab, lab + " chart")).join("") + sep : "",
      b("log", "log", "Log", "Logarithmic price scale: equal % moves look equal (L)", "ct-lab"),
      sep,
      b("hline", "hline", "H-line", "Horizontal line: click a price (H). Snaps to the bar's open/high/low/close.", "ct-lab"),
      b("trend", "trend", "Trend", "Trend line: click two points; shows the % change between them (T)", "ct-lab"),
      b("undo", "undo", "Undo", "Remove the last line (Ctrl+Z)"),
      b("clear", "clear", "Clear", "Remove all lines on this chart"),
      sep,
      b("shot", "shot", "Snapshot", "Save the chart as a PNG"),
      b("max", "max", "Full screen", "Full screen (F; Esc to leave)"),
      '<span class="ct-msg" aria-live="polite"></span>',
    ].join("");
    o.before.parentNode.insertBefore(bar, o.before);
    const msgEl = bar.querySelector(".ct-msg");
    const fl = document.createElement("button");
    fl.type = "button";
    fl.className = "ct-float";
    fl.title = "Jump to the latest bar (End)";
    fl.setAttribute("aria-label", "Jump to the latest bar");
    fl.innerHTML = svg("latest");
    fl.hidden = true;
    o.float.appendChild(fl);

    const msg = (t) => { msgEl.textContent = t || ""; };
    function sync() {
      for (const el of bar.querySelectorAll("[data-ct]")) {
        const id = el.dataset.ct;
        let on = null;
        if (id === "log") on = isLog();
        else if (id === "hline" || id === "trend") on = mode === id;
        else if (id === "max") on = isMax();
        else if (id.startsWith("type:")) on = o.types.get() === id.slice(5);
        if (on != null) el.setAttribute("aria-pressed", String(on));
        if (id === "undo") el.disabled = !drawings.length && !cleared;
        if (id === "clear") el.disabled = !drawings.length;
      }
      const mx = bar.querySelector('[data-ct="max"]');
      mx.innerHTML = svg(isMax() ? "min" : "max") + `<span class="ct-l">${isMax() ? "Exit" : "Full screen"}</span>`;
      mx.setAttribute("aria-label", isMax() ? "Exit full screen" : "Full screen");
    }

    // ------------------------------------------------------------- navigation
    const ts = () => c0.timeScale();
    function zoom(f) {
      const r = ts().getVisibleLogicalRange();
      if (!r) return;
      const w = Math.max(10, (r.to - r.from) * f);
      ts().setVisibleLogicalRange({ from: r.to - w, to: r.to });
    }
    function pan(f) {
      const r = ts().getVisibleLogicalRange();
      if (!r) return;
      const d = (r.to - r.from) * f;
      ts().setVisibleLogicalRange({ from: r.from + d, to: r.to + d });
    }
    const latest = () => ts().scrollToRealTime();
    function reset() {
      cancel();
      for (const p of o.panes) for (const id of scales) { try { p.chart.priceScale(id).applyOptions({ autoScale: true }); } catch (e) { /* no such scale */ } }
      o.reset();
    }
    const isLog = () => c0.priceScale("right").options().mode === LC.PriceScaleMode.Logarithmic;
    function toggleLog() {
      c0.priceScale("right").applyOptions({ mode: isLog() ? LC.PriceScaleMode.Normal : LC.PriceScaleMode.Logarithmic, autoScale: true });
      sync();
    }
    const updFloat = () => {
      const sp = ts().scrollPosition();
      fl.hidden = !(fin(sp) && sp < -2);
    };
    ts().subscribeVisibleLogicalRangeChange(updFloat);

    // ------------------------------------------------------------- full screen
    const isMax = () => o.host.classList.contains("ct-max");
    function resizeAll() {
      const r = ts().getVisibleLogicalRange();
      for (const p of o.panes) if (p.el.clientWidth) p.chart.resize(p.el.clientWidth, p.el.clientHeight);
      if (r) ts().setVisibleLogicalRange(r);
    }
    function toggleMax(on) {
      on = on == null ? !isMax() : on;
      o.host.classList.toggle("ct-max", on);
      document.documentElement.classList.toggle("ct-noscroll", on);
      bar.scrollLeft = 0;   // keep Reset in view on narrow screens
      requestAnimationFrame(resizeAll);
      sync();
    }
    const ro = new ResizeObserver(() => { if (isMax()) resizeAll(); });
    ro.observe(o.host);

    // ------------------------------------------------------------- snapshot
    function shot() {
      const cs = o.panes.map((p) => p.chart.takeScreenshot());
      const w = Math.max(...cs.map((c) => c.width));
      const r = cs[0].width / Math.max(1, o.panes[0].el.clientWidth);
      const hh = Math.round(30 * r);
      const out = document.createElement("canvas");
      out.width = w;
      out.height = hh + cs.reduce((a, c) => a + c.height, 0);
      const g = out.getContext("2d");
      g.fillStyle = css("--surface") || "#fff";
      g.fillRect(0, 0, w, out.height);
      g.fillStyle = css("--ink") || "#000";
      g.font = `600 ${Math.round(13 * r)}px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;
      g.textBaseline = "middle";
      const title = o.title();
      g.fillText(title, Math.round(10 * r), hh / 2);
      let y = hh;
      for (const c of cs) { g.drawImage(c, 0, y); y += c.height; }
      out.toBlob((blob) => {
        if (!blob) return;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = title.replace(/[^\w.-]+/g, "-").replace(/-+/g, "-").replace(/^-|-$/g, "") + ".png";
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      }, "image/png");
    }

    // ------------------------------------------------------------- drawings
    // ink (black / white): apart from the blue/orange/green indicator lines
    const color = () => css("--ink") || "#111";
    function pointAt(p) {
      if (!p || !p.point || p.logical == null) return null;
      const m = o.main(), times = o.times();
      if (!m || !times.length) return null;
      const i = Math.max(0, Math.min(times.length - 1, Math.round(p.logical)));
      let price = m.coordinateToPrice(p.point.y);
      if (!fin(price)) return null;
      // magnet: snap to the bar's open/high/low/close when within 10 px
      const d = m.dataByIndex ? m.dataByIndex(i) : null;
      if (d) {
        let best = null, bd = 10;
        for (const v of [d.open, d.high, d.low, d.close, d.value]) {
          if (!fin(v)) continue;
          const y = m.priceToCoordinate(v);
          if (y != null && Math.abs(y - p.point.y) < bd) { bd = Math.abs(y - p.point.y); best = v; }
        }
        if (best != null) price = best;
      }
      return { t: times[i], i, p: price };
    }
    const trendOpts = (col) => ({
      color: col, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => null,   // drawings never stretch the price scale
    });
    function setTrend(s, a, z, ia, iz, col) {
      const [p, q] = ia <= iz ? [a, z] : [z, a];
      s.setData(ia === iz ? [{ time: p[0], value: p[1] }] : [{ time: p[0], value: p[1] }, { time: q[0], value: q[1] }]);
      if (ia === iz) { s.setMarkers([]); return; }
      const ch = (q[1] / p[1] - 1) * 100;
      s.setMarkers([{ time: q[0], position: "inBar", shape: "circle", size: 0.4, color: col,
        text: `${ch >= 0 ? "+" : "−"}${Math.abs(ch).toFixed(1)}% · ${Math.abs(iz - ia)} bars` }]);
    }
    function unrender() {
      for (const d of drawn) {
        try { if (d.line) d.s.removePriceLine(d.line); else c0.removeSeries(d.s); } catch (e) { /* chart gone */ }
      }
      drawn = [];
    }
    function render() {
      unrender();
      const m = o.main(), times = o.times(), col = color();
      if (!m || !times.length) return;
      const idx = new Map(times.map((t, i) => [t, i]));
      for (const d of drawings) {
        if (d.k === "h") {
          drawn.push({ s: m, line: m.createPriceLine({ price: d.p, color: col, lineWidth: 1, lineStyle: LC.LineStyle.Solid, axisLabelVisible: true, title: "" }) });
        } else if (d.k === "t") {
          const ia = idx.get(d.a[0]), iz = idx.get(d.z[0]);
          if (ia == null || iz == null || ia === iz) continue;   // not on this axis
          const s = c0.addLineSeries(trendOpts(col));
          setTrend(s, d.a, d.z, ia, iz, col);
          drawn.push({ s });
        }
      }
      sync();
    }
    function save() { if (key) store.set(key, drawings); }
    function add(d) { drewAt = performance.now(); drawings.push(d); cleared = null; save(); render(); }
    function undo() {
      if (drawings.length) drawings.pop();
      else if (cleared) { drawings = cleared; cleared = null; }
      else return;
      save(); render();
      msg("");
    }
    function clearAll() {
      if (!drawings.length) return;
      cleared = drawings; drawings = [];
      save(); render();
      msg("Lines removed · Undo brings them back");
    }
    function dropPreview() {
      cancelAnimationFrame(raf);
      last = "";
      if (preview) { try { c0.removeSeries(preview); } catch (e) { /* chart gone */ } preview = null; }
    }
    function cancel() {
      pending = null;
      dropPreview();
      if (mode) { mode = null; o.host.classList.remove("ct-drawing"); msg(""); sync(); }
    }
    function setMode(m) {
      const next = mode === m ? null : m;
      cancel();
      mode = next;
      o.host.classList.toggle("ct-drawing", !!mode);
      msg(mode === "hline" ? "Click a price · Esc to cancel" : mode === "trend" ? "Click the first point · Esc to cancel" : "");
      sync();
    }
    let drewAt = 0;
    const onClick = (p) => {
      if (!mode || !p) return;
      const pt = pointAt(p);
      if (!pt) return;
      if (mode === "hline") { add({ k: "h", p: pt.p }); cancel(); return; }
      if (!pending) {
        pending = pt;
        preview = c0.addLineSeries(trendOpts(color()));
        setTrend(preview, [pt.t, pt.p], [pt.t, pt.p], pt.i, pt.i, color());
        msg("Click the second point · Esc to cancel");
        return;
      }
      if (pt.i === pending.i) return;
      const a = pending;
      cancel();
      add({ k: "t", a: [a.t, a.p], z: [pt.t, pt.p] });
    };
    // Updating a series inside the crosshair callback re-fires it, so the preview
    // follows the pointer one frame later and only when the point really moved.
    const onMove = (p) => {
      if (!pending || !preview) return;
      const pt = pointAt(p);
      if (!pt) return;
      const sig = pt.i + ":" + pt.p;
      if (sig === last) return;
      last = sig;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        if (pending && preview) setTrend(preview, [pending.t, pending.p], [pt.t, pt.p], pending.i, pt.i, color());
      });
    };
    // Clicks are read from pointer events: LC swallows a second click that comes
    // quickly after the first, which is how people place a trend line.
    const el0 = o.panes[0].el;
    let down = null;
    const toParam = (e) => {
      const r = el0.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      // (the time scale reports width 0 on panes that hide it, so use the price axis width)
      if (x < 0 || y < 0 || x > r.width - c0.priceScale("right").width() || y > r.height) return null;
      return { point: { x, y }, logical: ts().coordinateToLogical(x) };
    };
    const onDown = (e) => { down = mode && e.button === 0 ? { x: e.clientX, y: e.clientY } : null; };
    const onUp = (e) => {
      if (!down || !mode) return;
      const moved = Math.hypot(e.clientX - down.x, e.clientY - down.y);
      down = null;
      if (moved < 6) onClick(toParam(e));   // a drag still pans the chart
    };
    el0.addEventListener("pointerdown", onDown, true);
    el0.addEventListener("pointerup", onUp, true);
    c0.subscribeCrosshairMove(onMove);

    function load() {
      cancel();
      key = o.key();
      drawings = (key && store.get(key)) || [];
      cleared = null;
      render();
      updFloat();
    }
    function unload() { cancel(); unrender(); }

    // ------------------------------------------------------------- events
    bar.addEventListener("click", (e) => {
      const el = e.target.closest("[data-ct]");
      if (!el || el.disabled) return;
      const id = el.dataset.ct;
      if (id.startsWith("type:")) { o.types.set(id.slice(5)); sync(); return; }
      ({ reset, in: () => zoom(0.7), out: () => zoom(1.45), latest, log: toggleLog, hline: () => setMode("hline"), trend: () => setMode("trend"),
        undo, clear: clearAll, shot, max: () => toggleMax() })[id]();
    });
    fl.addEventListener("click", latest);
    const onDbl = (e) => {
      if (mode || performance.now() - drewAt < 800 || !e.target.closest(".chart") || e.target.closest(".ct-float")) return;
      reset();
    };
    o.host.addEventListener("dblclick", onDbl);
    const onEnter = () => { hover = true; }, onLeave = () => { hover = false; };
    o.host.addEventListener("pointerenter", onEnter);
    o.host.addEventListener("pointerleave", onLeave);
    const onKey = (e) => {
      if (!o.host.offsetParent && !isMax()) return;   // view hidden
      if (!hover && !isMax() && !o.host.contains(document.activeElement)) return;
      if (e.target.closest && e.target.closest("input, textarea, select, [contenteditable]")) return;
      const k = e.key;
      if (k === "Escape") { if (mode || pending) cancel(); else if (isMax()) toggleMax(false); else return; }
      else if ((e.ctrlKey || e.metaKey) && (k === "z" || k === "Z")) undo();
      else if (e.ctrlKey || e.metaKey || e.altKey) return;
      else if (k === "+" || k === "=") zoom(0.7);
      else if (k === "-" || k === "_") zoom(1.45);
      else if (k === "ArrowLeft") pan(-0.15);
      else if (k === "ArrowRight") pan(0.15);
      else if (k === "End") latest();
      else if (k === "r" || k === "R") reset();
      else if (k === "l" || k === "L") toggleLog();
      else if (k === "h" || k === "H") setMode("hline");
      else if (k === "t" || k === "T") setMode("trend");
      else if (k === "f" || k === "F") toggleMax();
      else return;
      e.preventDefault();
    };
    document.addEventListener("keydown", onKey);
    // drawings take their colour from the theme
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onTheme = () => setTimeout(() => { if (alive) { try { render(); } catch (e) { /* chart replaced */ } } }, 0);
    mq.addEventListener("change", onTheme);

    function destroy() {
      if (!alive) return;
      alive = false;
      try { unload(); } catch (e) { /* chart gone */ }
      try { c0.unsubscribeCrosshairMove(onMove); ts().unsubscribeVisibleLogicalRangeChange(updFloat); } catch (e) { /* chart gone */ }
      document.removeEventListener("keydown", onKey);
      el0.removeEventListener("pointerdown", onDown, true);
      el0.removeEventListener("pointerup", onUp, true);
      mq.removeEventListener("change", onTheme);
      o.host.removeEventListener("dblclick", onDbl);
      o.host.removeEventListener("pointerenter", onEnter);
      o.host.removeEventListener("pointerleave", onLeave);
      ro.disconnect();
      if (isMax()) { o.host.classList.remove("ct-max"); document.documentElement.classList.remove("ct-noscroll"); }
      o.host.classList.remove("ct-drawing");
      bar.remove();
      fl.remove();
      delete o.host._ct;
    }

    const api = { load, unload, sync, redraw: render, reset, destroy };
    o.host._ct = api;
    sync();
    return api;
  }

  window.ChartTools = { attach };
})();
