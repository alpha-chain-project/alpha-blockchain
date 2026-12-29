// priceChart.js — TradingView-style responsive ALPHA/USDT chart.
// Candles / Line / Area, live price line, drag-pan, pinch-zoom,
// circular ‹ › history nav + LIVE reset + zoom keys, fullscreen mode.
import React, { useRef, useState } from "react";
import {
  View, Text, TouchableOpacity, Modal, StyleSheet, PanResponder,
  StatusBar,
} from "react-native";
import Svg, { Rect, Line, Polyline, Circle, Text as SvgText, Path } from "react-native-svg";

const UP = "#34e0a1";
const DOWN = "#ff5d6c";
const GRID = "#1c2333";
const TXT = "#5a6478";
const LIVE = "#f0b429";
const PAD_SIDE = 60; // approx plot padding used for pan math
const MIN_SPAN = 6;
const DEFAULT_SPAN = 100; // candles shown before the user pans/zooms

function niceStep(range, target) {
  const raw = range / target;
  const mag = Math.pow(10, Math.floor(Math.log10(raw || 1)));
  const norm = raw / mag;
  const step = norm >= 5 ? 5 : norm >= 2 ? 2 : 1;
  return step * mag;
}

const TYPES = ["candles", "line", "area"];
const TYPE_LABEL = { candles: "Candles", line: "Line", area: "Area" };

function touchesOf(e) {
  const t = e && e.nativeEvent && e.nativeEvent.touches;
  return Array.isArray(t) && t.length ? t : [];
}
function touchDist(t) {
  if (t.length < 2) return 0;
  const dx = t[0].pageX - t[1].pageX;
  const dy = t[0].pageY - t[1].pageY;
  return Math.sqrt(dx * dx + dy * dy);
}

export function PriceChart({
  candles = [],        // [{o,h,l,c,t}]
  line = null,         // fallback closes array when no OHLC
  livePrice = 0,
  height = 230,
  type = "candles",    // candles | line | area
  onType,
}) {
  const [fs, setFs] = useState(false);
  const [w, setW] = useState(0);
  const [fsSize, setFsSize] = useState({ w: 0, h: 0 });
  const [view, setView] = useState({ off: 0, span: 0 });
  const viewRef = useRef(view);
  viewRef.current = view;
  const drag = useRef({ pan: 0, lastX: 0, pinchD: 0, startOff: 0 });
  const sbTop = StatusBar.currentHeight || 24;

  // normalize candles once — same math as the web chart
  const all = (candles && candles.length)
    ? candles
    : (line || []).map((v) => ({ o: +v, h: +v, l: +v, c: +v }));
  const n = all.length;
  const span = Math.max(MIN_SPAN, Math.min(view.span || Math.min(n, DEFAULT_SPAN), n));
  const maxOff = Math.max(0, n - span);
  const off = Math.max(0, Math.min(view.off, maxOff));
  const vis = all.slice(Math.max(0, n - span - off), n - off);
  const visLen = Math.max(1, vis.length);

  const plotW = () => Math.max(40, (fs ? fsSize.w : w) - PAD_SIDE);
  const pxPerCandle = () => plotW() / visLen;

  /* latest-values ref — the PanResponder below is created once, so every
     gesture callback reads through api.current instead of stale closures */
  const api = useRef({});
  api.current = {
    n, span, off, maxOff, visLen,
    pxPerCandle,
    applyView: (o, s) => setView((v) => {
      const nNow = api.current.n;
      if (!nNow) return v;
      const sp = Math.max(MIN_SPAN, Math.min(s == null
        ? (v.span || Math.min(nNow, DEFAULT_SPAN)) : s, nNow));
      const mo = Math.max(0, nNow - sp);
      const no = Math.max(0, Math.min(mo, Math.round(o)));
      return no === v.off && sp === v.span ? v : { off: no, span: sp };
    }),
    zoomBy: (factor) => {
      const g = api.current;
      if (!g.n) return;
      const s0 = g.span;
      const s1 = Math.max(MIN_SPAN, Math.min(Math.round(s0 / factor), g.n));
      const centre = g.n - g.off - s0 / 2;   // candle index at window centre
      api.current.applyView(g.n - centre - s1 / 2, s1);
    },
  };

  const pan = useRef(PanResponder.create({
    // single finger: only claim horizontal drags so the page still scrolls;
    // two fingers: always claim so pinch-zoom works anywhere on the chart
    onStartShouldSetPanResponder: () => false,
    onMoveShouldSetPanResponder: (e, g) => {
      if (touchesOf(e).length >= 2) return true;
      return Math.abs(g.dx) > 6 && Math.abs(g.dx) > Math.abs(g.dy) * 1.4;
    },
    onPanResponderTerminationRequest: () => false,
    onPanResponderGrant: (e) => {
      const t = touchesOf(e);
      const g = api.current;
      drag.current = {
        pan: 0,
        lastX: t.length ? t[0].pageX : 0,
        pinchD: t.length >= 2 ? touchDist(t) : 0,
        startOff: g.off,
      };
    },
    onPanResponderMove: (e) => {
      const t = touchesOf(e);
      const g = api.current;
      if (!g.n) return;
      if (t.length >= 2) {
        // pinch — span follows finger distance, window centre stays anchored
        const d = touchDist(t);
        if (drag.current.pinchD > 0 && d > 0) {
          const s1 = Math.max(MIN_SPAN,
            Math.min(Math.round(g.span * drag.current.pinchD / d), g.n));
          const centre = g.n - g.off - g.span / 2;
          g.applyView(g.n - centre - s1 / 2, s1);
        }
        drag.current.pinchD = d;
        return;
      }
      if (drag.current.pinchD > 0) {
        // pinch ended, one finger left — resume panning from here
        drag.current.pinchD = 0;
        if (t.length === 1) {
          drag.current.lastX = t[0].pageX;
          drag.current.pan = 0;
          drag.current.startOff = g.off;
        }
        return;
      }
      if (t.length === 1) {
        const x = t[0].pageX;
        const dx = x - drag.current.lastX;
        drag.current.lastX = x;
        drag.current.pan += -dx / g.pxPerCandle();
        g.applyView(drag.current.startOff + Math.round(drag.current.pan), g.span);
      }
    },
  })).current;

  const nav = (dir) => {
    // dir +1 = older (left), -1 = newer (right/live)
    const g = api.current;
    g.applyView(g.off + dir * Math.max(4, g.span), g.span);
  };
  const resetView = () => setView({ off: 0, span: 0 });
  const zoomKey = (f) => api.current.zoomBy(f);

  const canOlder = off < maxOff;
  const canNewer = off > 0;
  const viewingHistory = off > 0;

  const navBtn = (label, onPress, dis, txtStyle) => (
    <TouchableOpacity
      key={label}
      style={[s.navBtn, dis && s.navDis]}
      disabled={!!dis}
      onPress={onPress}
      activeOpacity={0.7}
    >
      <Text style={[s.navTxt, txtStyle, dis && s.navTxtDis]}>{label}</Text>
    </TouchableOpacity>
  );

  const navRow = (
    <View style={s.navRow}>
      {navBtn("‹", () => nav(1), !canOlder)}
      {navBtn("›", () => nav(-1), !canNewer, { color: "#5ee6ff" })}
      {navBtn("LIVE", resetView, !viewingHistory, { fontSize: 9, color: viewingHistory ? "#0a0d14" : "#8b96ab" })}
      <Text style={s.navHint} numberOfLines={1}>
        {viewingHistory ? "History — tap › or LIVE" : "Drag · pinch zoom"}
      </Text>
      {navBtn("−", () => zoomKey(1 / 1.6), false)}
      {navBtn("+", () => zoomKey(1.6), false)}
    </View>
  );

  const typeBtns = (inFs) => TYPES.map((t) => (
    <TouchableOpacity
      key={t}
      style={[s.ctlBtn, type === t && s.ctlOn]}
      onPress={() => onType && onType(t)}
      activeOpacity={0.8}
    >
      <Text style={[s.ctlTxt, type === t && s.ctlTxtOn]}>{TYPE_LABEL[t]}</Text>
    </TouchableOpacity>
  ));

  const inlineH = height;
  const body = (drawW, drawH) =>
    drawW > 40 ? (
      <ChartBody
        candles={vis}
        livePrice={livePrice}
        width={drawW}
        height={drawH}
        type={type}
      />
    ) : (
      <View style={{ width: drawW, height: drawH }} />
    );

  return (
    <View style={[s.wrap, fs && s.fsWrap]}>
      {/* inline chart */}
      <View
        style={{ height: inlineH }}
        onLayout={(e) => setW(e.nativeEvent.layout.width)}
        {...pan.panHandlers}
      >
        {body(w, inlineH)}
      </View>
      {navRow}
      {!fs && onType ? (
        <View style={s.ctl}>
          {typeBtns(false)}
          <TouchableOpacity style={s.ctlBtn} onPress={() => setFs(true)} activeOpacity={0.8}>
            <Text style={s.ctlTxt}>⛶</Text>
          </TouchableOpacity>
        </View>
      ) : null}

      {/* fullscreen */}
      <Modal
        visible={fs}
        animationType="fade"
        onRequestClose={() => setFs(false)}
        statusBarTranslucent
      >
        <View style={[s.fsBg, { paddingTop: sbTop + 8 }]}>
          <View style={s.fsBar}>
            <View style={{ flex: 1 }}>
              <Text style={s.fsTitle}>ALPHA / USDT</Text>
              {!!livePrice && (
                <Text style={s.fsPrice}>
                  {"$" + Number(livePrice).toLocaleString("en-US",
                    { minimumFractionDigits: 2, maximumFractionDigits: 6 })}
                </Text>
              )}
            </View>
            <View style={s.fsTypes}>{typeBtns(true)}</View>
            <TouchableOpacity
              style={[s.ctlBtn, s.fsClose]}
              onPress={() => setFs(false)}
              activeOpacity={0.8}
            >
              <Text style={[s.ctlTxt, s.ctlTxtOn]}>✕</Text>
            </TouchableOpacity>
          </View>
          <View
            style={s.fsChart}
            onLayout={(e) =>
              setFsSize({
                w: e.nativeEvent.layout.width,
                h: e.nativeEvent.layout.height,
              })
            }
            {...pan.panHandlers}
          >
            {body(fsSize.w, fsSize.h)}
          </View>
          {navRow}
        </View>
      </Modal>
    </View>
  );
}

function ChartBody({ candles, livePrice, width, height, type }) {
  const padL = 8, padR = 52, padT = 10, padB = 18;
  const cw = Math.max(1, width - padL - padR);
  const ch = Math.max(1, height - padT - padB);

  let pts = [];
  if (candles && candles.length) {
    pts = candles.map((c) => ({ o: +c.o, h: +c.h, l: +c.l, c: +c.c }));
  }
  if (pts.length < 2) {
    return <View style={{ width, height }} />;
  }

  const live = +livePrice || 0;
  let max = -Infinity, min = Infinity;
  pts.forEach((p) => {
    max = Math.max(max, p.h, p.c, live || -Infinity);
    min = Math.min(min, p.l, p.c, live || Infinity);
  });
  if (!isFinite(min)) min = max - 0.01;
  if (max === min) { max += 0.0001; min = Math.max(0, min - 0.0001); }
  const span = max - min;
  max += span * 0.06; min -= span * 0.06;
  const y = (v) => padT + (max - v) / (max - min) * ch;
  const n = pts.length;
  const slot = cw / n;
  const bodyW = Math.max(2, Math.min(slot * 0.62, 14));

  const last = pts[n - 1];
  const lastUp = last.c >= last.o;
  const lineCol = lastUp ? UP : DOWN;

  const step = niceStep(max - min, 4);
  const gridEls = [];
  for (let v = Math.ceil(min / step) * step; v <= max; v += step) {
    const gy = y(v);
    gridEls.push(
      <React.Fragment key={v}>
        <Line x1={padL} y1={gy} x2={width - padR} y2={gy} stroke={GRID} strokeWidth={1} />
        <SvgText x={width - padR + 5} y={gy + 3.5} fontSize={9.5} fill={TXT} fontFamily="monospace">
          {v.toFixed(v < 1 ? 5 : 2)}
        </SvgText>
      </React.Fragment>
    );
  }

  let series = null;
  if (type === "candles") {
    const els = [];
    pts.forEach((p, i) => {
      const x = padL + i * slot + slot / 2;
      const up = p.c >= p.o;
      const col = up ? UP : DOWN;
      els.push(
        <Line key={"w" + i} x1={x} y1={y(p.h)} x2={x} y2={y(p.l)} stroke={col} strokeWidth={1} />
      );
      const top = y(Math.max(p.o, p.c));
      const bot = y(Math.min(p.o, p.c));
      els.push(
        <Rect key={"b" + i} x={x - bodyW / 2} y={top} width={bodyW}
          height={Math.max(1, bot - top)} fill={col} rx={1} />
      );
    });
    series = els;
  } else {
    const coords = pts.map((p, i) => `${padL + i * slot + slot / 2},${y(p.c)}`).join(" ");
    if (type === "area") {
      const base = padT + ch;
      const firstX = padL + slot / 2;
      const lastX = padL + (n - 1) * slot + slot / 2;
      series = (
        <React.Fragment>
          <Path
            d={`M ${firstX} ${base} L ${coords.replace(/ /g, " L ")} L ${lastX} ${base} Z`}
            fill={lineCol} fillOpacity={0.18}
          />
          <Polyline points={coords} fill="none" stroke={lineCol} strokeWidth={2}
            strokeLinejoin="round" strokeLinecap="round" />
        </React.Fragment>
      );
    } else {
      series = (
        <Polyline points={coords} fill="none" stroke={lineCol} strokeWidth={2}
          strokeLinejoin="round" strokeLinecap="round" />
      );
    }
  }

  const liveEls = [];
  if (live > 0 && live >= min && live <= max) {
    const ly = y(live);
    liveEls.push(
      <React.Fragment key="live">
        <Line x1={padL} y1={ly} x2={width - padR} y2={ly}
          stroke={LIVE} strokeWidth={1} strokeDasharray="5,4" />
        <Rect x={width - padR + 2} y={ly - 8} width={padR - 4} height={16}
          rx={4} fill={LIVE} />
        <SvgText x={width - padR + 8} y={ly + 3.5} fontSize={9.5}
          fill="#0a0d14" fontWeight="700" fontFamily="monospace">
          {live < 1 ? live.toFixed(5) : live.toFixed(4)}
        </SvgText>
      </React.Fragment>
    );
  }

  const dotEls = type !== "candles" ? (
    <Circle
      cx={padL + (n - 1) * slot + slot / 2}
      cy={y(last.c)} r={3.5} fill={lineCol}
    />
  ) : null;

  return (
    <Svg width={width} height={height}>
      {gridEls}
      {series}
      {dotEls}
      {liveEls}
      <Line x1={padL} y1={padT + ch} x2={width - padR} y2={padT + ch} stroke={GRID} strokeWidth={1} />
    </Svg>
  );
}

const s = StyleSheet.create({
  wrap: { backgroundColor: "#0d1117", borderRadius: 14, overflow: "hidden" },
  fsWrap: { backgroundColor: "#07090f", borderRadius: 0 },
  ctl: {
    position: "absolute", top: 8, right: 8, flexDirection: "row", gap: 4,
    zIndex: 5,
  },
  ctlBtn: {
    backgroundColor: "rgba(13,17,23,.85)", borderRadius: 8, paddingHorizontal: 9,
    paddingVertical: 4, borderWidth: 1, borderColor: "#1c2333",
  },
  ctlOn: { backgroundColor: "#5ee6ff", borderColor: "#5ee6ff" },
  ctlTxt: { color: "#8b96ab", fontSize: 11, fontWeight: "700" },
  ctlTxtOn: { color: "#0a0d14" },
  navRow: {
    flexDirection: "row", alignItems: "center", gap: 6,
    paddingHorizontal: 8, paddingVertical: 7,
    backgroundColor: "#0d1117", borderTopWidth: 1, borderTopColor: "#1c2333",
  },
  navBtn: {
    minWidth: 32, height: 32, borderRadius: 16, alignItems: "center",
    justifyContent: "center", backgroundColor: "#131a26",
    borderWidth: 1, borderColor: "#2a3550", paddingHorizontal: 8,
  },
  navDis: { opacity: 0.35 },
  navTxt: { color: "#e8edf7", fontSize: 16, fontWeight: "800", marginTop: -1 },
  navTxtDis: { color: "#5a6478" },
  navHint: { flex: 1, color: "#5a6478", fontSize: 10, textAlign: "right" },
  fsBg: { flex: 1, backgroundColor: "#07090f" },
  fsBar: {
    flexDirection: "row", alignItems: "center",
    paddingHorizontal: 14, paddingBottom: 10, gap: 8,
  },
  fsTitle: { color: "#8b96ab", fontSize: 11, letterSpacing: 1.5, fontFamily: "monospace" },
  fsPrice: {
    color: "#e8edf7", fontSize: 22, fontWeight: "800",
    fontFamily: "monospace", marginTop: 2,
  },
  fsTypes: { flexDirection: "row", gap: 4, flexShrink: 1 },
  fsClose: { borderColor: "#ff5d6c" },
  fsChart: { flex: 1, backgroundColor: "#0d1117" },
});
