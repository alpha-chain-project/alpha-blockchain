/* Homepage live ALPHA/USDT widget — price + interactive chart.
   Candles / Line / Area, 1m·5m·15m·1H timeframes, fullscreen.
   Drag to pan, wheel/pinch to zoom, ‹ › circular history nav,
   double-click / double-tap reset — TradingView-style.
   Polls the same trade tick bundle as the trade desk. */
(function () {
  const host = document.getElementById("livechart");
  if (!host) return;
  const cv = document.getElementById("livechart-canvas");
  const pxEl = document.getElementById("livechart-px");
  const chEl = document.getElementById("livechart-chg");
  const updEl = document.getElementById("livechart-upd");
  let candles = [];
  let prevPx = null;
  let tf = "1m";
  let ctype = "candles";
  let viewOff = 0;    // candles hidden off the right edge (pan back in time)
  let viewSpan = 0;   // visible candle count (0 = all)

  function fmtPx(n) {
    return "$" + Number(n || 0).toLocaleString("en-US",
      { minimumFractionDigits: 2, maximumFractionDigits: 6 });
  }

  /* visible window — same slicing math as the trade desk chart */
  function viewInfo() {
    const n = candles.length;
    const span = Math.max(8, Math.min(viewSpan || n, n));
    const off = Math.max(0, Math.min(viewOff, Math.max(0, n - span)));
    return { n, span, off, maxOff: Math.max(0, n - span) };
  }

  function size() {
    const dpr = window.devicePixelRatio || 1;
    const w = cv.clientWidth || 600, h = cv.clientHeight || 260;
    if (cv.width !== Math.round(w * dpr) || cv.height !== Math.round(h * dpr)) {
      cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr);
    }
    const ctx = cv.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return [ctx, w, h];
  }

  function draw() {
    if (!cv || !candles.length) return;
    const [ctx, w, h] = size();
    ctx.clearRect(0, 0, w, h);
    const { n: nAll, span, off } = viewInfo();
    const vis = candles.slice(Math.max(0, nAll - span - off), nAll - off);
    if (!vis.length) return;
    const live = Number(window.__homePx) || 0;
    let max, min;
    if (ctype === "candles") {
      max = Math.max(...vis.map(c => c.h), live || 0);
      min = Math.min(...vis.map(c => c.l), live || Infinity);
    } else {
      const vals = vis.map(c => c.c);
      max = Math.max(...vals, live || 0);
      min = Math.min(...vals, live || Infinity);
    }
    if (min === Infinity) min = max - 0.01;
    if (max === min) { max += 0.0001; min = Math.max(0, min - 0.0001); }
    const pad = 14;
    const y = v => pad + (max - v) / (max - min) * (h - pad * 2);
    const n = vis.length;
    const cw = (w - pad * 2) / n;
    const up = vis[n - 1].c >= vis[0].o;
    const col = up ? "#34e0a1" : "#ff5d6c";

    if (ctype === "candles") {
      vis.forEach((k, i) => {
        const x = pad + i * cw + cw / 2;
        const u = k.c >= k.o;
        ctx.strokeStyle = ctx.fillStyle = u ? "#34e0a1" : "#ff5d6c";
        ctx.beginPath(); ctx.moveTo(x, y(k.h)); ctx.lineTo(x, y(k.l)); ctx.stroke();
        const top = y(Math.max(k.o, k.c)), bot = y(Math.min(k.o, k.c));
        ctx.fillRect(x - Math.max(2, cw * 0.3), top, Math.max(4, cw * 0.6), Math.max(1, bot - top));
      });
    } else {
      const pts = vis.map((k, i) => [pad + i * cw + cw / 2, y(k.c)]);
      if (ctype === "area") {
        const g = ctx.createLinearGradient(0, pad, 0, h - pad);
        g.addColorStop(0, up ? "rgba(52,224,161,.25)" : "rgba(255,93,108,.25)");
        g.addColorStop(1, "rgba(0,0,0,0)");
        ctx.beginPath();
        ctx.moveTo(pts[0][0], h - pad);
        pts.forEach(p => ctx.lineTo(p[0], p[1]));
        ctx.lineTo(pts[pts.length - 1][0], h - pad);
        ctx.closePath(); ctx.fillStyle = g; ctx.fill();
      }
      ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.lineJoin = "round";
      ctx.beginPath();
      pts.forEach((p, i) => i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]));
      ctx.stroke(); ctx.lineWidth = 1;
      ctx.fillStyle = col;
      ctx.beginPath(); ctx.arc(pts[pts.length - 1][0], pts[pts.length - 1][1], 3.5, 0, Math.PI * 2); ctx.fill();
    }
    if (live > 0 && live >= min && live <= max) {
      ctx.strokeStyle = "#f0b429"; ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.moveTo(pad, y(live)); ctx.lineTo(w - pad, y(live)); ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "#f0b429"; ctx.font = "11px monospace";
      ctx.fillText(fmtPx(live), pad + 4, y(live) - 4);
    }
    paintNav();
  }

  /* ---------------- history nav + zoom ---------------- */
  function redraw() { draw(); paintNav(); }
  function curSpan() { return viewInfo().span; }
  function zoomBy(factor) {
    const { n } = viewInfo();
    if (!n) return;
    const s0 = curSpan();
    const s1 = Math.max(8, Math.min(Math.round(s0 / factor), n));
    const centre = n - viewOff - s0 / 2;
    viewSpan = s1;
    viewOff = Math.max(0, Math.min(n - s1, Math.round(n - centre - s1 / 2)));
    redraw();
  }
  function nav(dir) {
    const { span } = viewInfo();
    const step = Math.max(4, span);
    viewOff = Math.max(0, Math.min(viewInfo().maxOff, viewOff + dir * step));
    redraw();
  }
  function resetView() { viewOff = 0; viewSpan = 0; redraw(); }
  function paintNav() {
    const { off, maxOff } = viewInfo();
    const set = (id, dis) => { const b = document.getElementById(id); if (b) b.disabled = dis; };
    set("lcnavolder", !(off < maxOff));
    set("lcnavnewer", !(off > 0));
    set("lcnavlive", !(off > 0));
    const hint = document.getElementById("lcnavhint");
    if (hint) hint.textContent = off > 0 ? "History view — tap › or LIVE" : "";
  }

  /* ---------------- pointer gestures: pan + pinch + double-tap ---------------- */
  (function gestures() {
    const pts = new Map();
    let drag = null, pinch = null, lastTap = 0;
    cv.style.cursor = "grab";
    cv.style.touchAction = "none";
    const pDist = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    const pxPerCandle = () => {
      const { span } = viewInfo();
      return (cv.clientWidth || 600) / span;
    };

    cv.addEventListener("pointerdown", (e) => {
      cv.setPointerCapture && cv.setPointerCapture(e.pointerId);
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (pts.size === 1) {
        drag = { lx: e.clientX, ly: e.clientY, moved: false };
        cv.style.cursor = "grabbing";
      } else if (pts.size === 2) {
        const [a, b] = [...pts.values()];
        pinch = { d: pDist(a, b), span: curSpan(), off: viewOff };
        drag = null;
        cv.style.cursor = "default";
      } else { pinch = null; drag = null; }
    });
    cv.addEventListener("pointermove", (e) => {
      if (!pts.has(e.pointerId)) return;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const { n } = viewInfo();
      if (pinch && pts.size >= 2) {
        const [a, b] = [...pts.values()];
        const d = pDist(a, b);
        if (pinch.d > 0 && d > 0 && n) {
          const s1 = Math.max(8, Math.min(Math.round(pinch.span * pinch.d / d), n));
          const centre = n - pinch.off - pinch.span / 2;
          viewSpan = s1;
          viewOff = Math.max(0, Math.min(n - s1, Math.round(n - centre - s1 / 2)));
          redraw();
        }
        return;
      }
      if (drag && pts.size === 1) {
        const dx = e.clientX - drag.lx, dy = e.clientY - drag.ly;
        drag.lx = e.clientX; drag.ly = e.clientY;
        if (Math.abs(dx) > 3 || Math.abs(dy) > 3) drag.moved = true;
        if (drag.moved && n) {
          viewOff = Math.max(0, Math.min(viewInfo().maxOff,
            viewOff + Math.max(1, Math.round(-dx / pxPerCandle()))));
          redraw();
        }
      }
    });
    function endPointer(e) {
      pts.delete(e.pointerId);
      if (pts.size < 2) pinch = null;
      if (pts.size === 0) {
        if (drag && !drag.moved) {
          const now = Date.now();
          if (now - lastTap < 350) { resetView(); lastTap = 0; }
          else lastTap = now;
        }
        drag = null;
        cv.style.cursor = "grab";
      } else if (pts.size === 1) {
        const [p] = [...pts.values()];
        drag = { lx: p.x, ly: p.y, moved: false };
      }
    }
    cv.addEventListener("pointerup", endPointer);
    cv.addEventListener("pointercancel", endPointer);
    cv.addEventListener("wheel", (e) => {
      e.preventDefault();
      zoomBy(e.deltaY > 0 ? 1 / 1.25 : 1.25);
    }, { passive: false });
    cv.addEventListener("dblclick", resetView);
  })();

  /* ---------------- fullscreen (native + iOS-safe CSS fallback) ---------------- */
  let fsFallback = false;
  function fsNative() { return !!(document.fullscreenElement || document.webkitFullscreenElement); }
  function fsExit() {
    if (fsNative()) {
      const ex = document.exitFullscreen || document.webkitExitFullscreen;
      if (ex) ex.call(document);
    } else if (fsFallback) {
      fsFallback = false;
      host.classList.remove("is-fs");
      document.body.classList.remove("fs-lock");
      fsBtn.textContent = "⛶"; fsBtn.title = "Fullscreen";
      draw();
    }
  }
  function enterFsFallback() {
    fsFallback = true;
    host.classList.add("is-fs");
    document.body.classList.add("fs-lock");
    fsBtn.textContent = "✕"; fsBtn.title = "Exit fullscreen";
    draw();
  }
  const fsBtn = document.getElementById("livechart-fs");
  if (fsBtn) fsBtn.onclick = () => {
    if (fsNative() || fsFallback) { fsExit(); return; }
    const req = host.requestFullscreen || host.webkitRequestFullscreen;
    if (req) {
      try {
        const p = req.call(host);
        if (p && p.catch) p.catch(() => { if (!fsNative()) enterFsFallback(); });
        else setTimeout(() => { if (!fsNative() && !fsFallback) enterFsFallback(); }, 400);
      } catch (e) { enterFsFallback(); }
    } else enterFsFallback();
  };
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && fsFallback) fsExit(); });
  ["fullscreenchange", "webkitfullscreenchange"].forEach(ev =>
    document.addEventListener(ev, draw));
  if (window.ResizeObserver && cv) new ResizeObserver(draw).observe(cv);

  /* ---------------- nav buttons ---------------- */
  const on = (id, fn) => { const b = document.getElementById(id); if (b) b.onclick = fn; };
  on("lcnavolder", () => nav(1));
  on("lcnavnewer", () => nav(-1));
  on("lcnavlive", resetView);
  on("lczoomin", () => zoomBy(1.6));
  on("lczoomout", () => zoomBy(1 / 1.6));

  async function poll() {
    try {
      const r = await fetch("/api/trade/tick?interval=" + tf + "&limit=120", { cache: "no-store" });
      const j = await r.json();
      if (j.error) return;
      const px = Number(j.market && j.market.price) || 0;
      window.__homePx = px;
      candles = j.candles || [];
      if (pxEl) {
        pxEl.textContent = fmtPx(px);
        if (prevPx !== null && px !== prevPx) {
          pxEl.style.color = px > prevPx ? "#34e0a1" : "#ff5d6c";
          setTimeout(() => { pxEl.style.color = ""; }, 1200);
        }
        prevPx = px;
      }
      if (chEl && candles.length > 1) {
        const first = candles[0].o, last = px || candles[candles.length - 1].c;
        const pct = first ? (last - first) / first * 100 : 0;
        chEl.textContent = (pct >= 0 ? "+" : "") + pct.toFixed(2) + "%";
        chEl.style.color = pct >= 0 ? "#34e0a1" : "#ff5d6c";
      }
      if (updEl) updEl.textContent = new Date().toLocaleTimeString();
      draw();
    } catch (e) {}
  }

  // controls
  host.querySelectorAll("[data-tf]").forEach(b => b.onclick = () => {
    tf = b.dataset.tf;
    viewOff = 0; viewSpan = 0;
    host.querySelectorAll("[data-tf]").forEach(x => x.classList.toggle("on", x === b));
    poll();
  });
  host.querySelectorAll("[data-ct]").forEach(b => b.onclick = () => {
    ctype = b.dataset.ct;
    host.querySelectorAll("[data-ct]").forEach(x => x.classList.toggle("on", x === b));
    draw();
  });

  poll();
  setInterval(poll, 1200);
})();
