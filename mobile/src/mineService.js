// 24-hour pool mining session. A foreground notification keeps the
// phone hashing after the screen turns off. The session ends by itself;
// the user taps again to start the next day.
import { NativeModules, PermissionsAndroid, Platform } from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";
import BackgroundService from "react-native-background-actions";
import { api } from "./api";
import { b2hex, hexToB, hashAsLEint, powDigest } from "./alphacrypto";

export const SESSION_MS = 24 * 60 * 60 * 1000;
const UNTIL_KEY = "alpha_mine_until";
const THREADS_KEY = "alpha_mine_threads";
const POOL_KEY = "alpha_mine_pool";
const MAX_THREADS = 8;

const listeners = new Set();
const state = {
  running: false,
  rate: 0,
  hashes: 0,
  shares: 0,
  blocks: 0,
  pending: 0,
  status: "Tap once to mine for 24 hours.",
  until: 0,
  address: "",
  threads: 1,
  cores: 1,
  pool: true,
};

let localRun = false;
let usingService = false;
let want = false;
let threads = 1;
let poolOn = true;
let workEpoch = 0;

function clampThreads(n) {
  const v = parseInt(n, 10);
  if (!v || v < 1) return 1;
  return v > MAX_THREADS ? MAX_THREADS : v;
}

export async function loadPool() {
  const raw = await AsyncStorage.getItem(POOL_KEY);
  poolOn = raw == null ? true : raw === "1";
  state.pool = poolOn;
  emit();
  return poolOn;
}

export async function setPool(on) {
  poolOn = !!on;
  state.pool = poolOn;
  workEpoch += 1;
  await AsyncStorage.setItem(POOL_KEY, poolOn ? "1" : "0");
  emit();
  return poolOn;
}

export async function loadThreads() {
  const raw = await AsyncStorage.getItem(THREADS_KEY);
  const native = NativeModules.AlphaMiner;
  if (native && native.cores) {
    try { state.cores = await native.cores(); } catch (e) { state.cores = 1; }
  }
  const cores = Math.max(1, Number(state.cores) || 1);
  threads = raw == null ? clampThreads(Math.min(cores, MAX_THREADS)) : clampThreads(raw);
  state.threads = threads;
  emit();
  return threads;
}

export async function setThreads(n) {
  threads = clampThreads(n);
  state.threads = threads;
  await AsyncStorage.setItem(THREADS_KEY, String(threads));
  emit();
  return threads;
}

function emit() {
  const snap = { ...state };
  listeners.forEach((fn) => fn(snap));
}

export function subscribe(fn) {
  listeners.add(fn);
  fn({ ...state });
  return () => listeners.delete(fn);
}

export function getState() {
  return { ...state };
}

export async function loadSession() {
  const raw = await AsyncStorage.getItem(UNTIL_KEY);
  state.until = raw ? parseInt(raw, 10) || 0 : 0;
  if (!state.running) {
    state.status = state.until > Date.now()
      ? "Session still open. Tap to resume."
      : "Tap once to mine for 24 hours.";
  }
  emit();
  return state.until;
}

function alive() {
  // Our own flag, not BackgroundService.isRunning(): on Android that flag
  // flips true only after start() resolves, which is after this loop begins.
  return want && Date.now() < state.until;
}

async function notify(desc) {
  if (!usingService) return;
  try {
    await BackgroundService.updateNotification({
      taskTitle: "Alpha mining",
      taskDesc: desc,
    });
  } catch (e) { /* notification text is optional */ }
}

async function grindSlice(hdr, targetHex, poolHex, nonce) {
  const native = NativeModules.AlphaMiner;
  if (native && native.grind) {
    try {
      const r = await native.grind(b2hex(hdr.subarray(0, 76)), targetHex, poolHex || "", threads, 500, nonce);
      const shares = [];
      const raw = r.shares || [];
      for (let i = 0; i < raw.length; i++) shares.push(raw[i] >>> 0);
      return {
        hashes: Number(r.hashes) || 0,
        shares,
        block: r.block == null || r.block < 0 ? -1 : (r.block >>> 0),
        nextNonce: r.nextNonce >>> 0,
      };
    } catch (e) { /* one JavaScript thread if the native miner is missing */ }
  }
  const target = BigInt("0x" + targetHex);
  const ptarget = poolHex ? BigInt("0x" + poolHex) : null;
  const full = new Uint8Array(80);
  full.set(hdr.subarray(0, 76));
  const t0 = Date.now();
  let n = nonce >>> 0;
  let hps = 0;
  const shares = [];
  let block = -1;
  while (alive() && Date.now() - t0 < 280) {
    full[76] = n & 255;
    full[77] = (n >>> 8) & 255;
    full[78] = (n >>> 16) & 255;
    full[79] = (n >>> 24) & 255;
    const hv = hashAsLEint(powDigest(full));
    if (hv <= target) { block = n; n = (n + 1) >>> 0; hps++; break; }
    if (ptarget && hv <= ptarget) shares.push(n);
    n = (n + 1) >>> 0;
    hps++;
    if (shares.length >= 20) break;
  }
  return { hashes: hps, shares, block, nextNonce: n };
}

async function mineLoop() {
  let w = null;
  let gotAt = 0;
  let nonce = 0;
  let lastNote = 0;
  let seenEpoch = workEpoch;
  state.running = true;
  state.status = "Fetching work…";
  emit();
  try {
    while (alive()) {
      if (seenEpoch !== workEpoch) {
        seenEpoch = workEpoch;
        w = null;
        nonce = 0;
      }
      if (!w || Date.now() - gotAt > 25000) {
        w = await api.minework(state.address, poolOn);
        gotAt = Date.now();
        if (!w || w.error || !w.data) {
          const msg = (w && (w.error && (w.error.message || w.error))) || "no work";
          state.status = "Retrying — " + msg;
          emit();
          await sleep(8000);
          w = null;
          continue;
        }
        api.poolinfo(state.address).then((p) => {
          state.pending = Number(p && p.pending_alpha) || 0;
          emit();
        }).catch(() => {});
        state.status = (poolOn ? "Pool" : "Solo") + " · " + threads + (threads === 1 ? " thread" : " threads") + " · height " + w.height;
        emit();
      }
      const hdr = hexToB(w.data);
      const batch = [];
      const t0 = Date.now();
      const found = await grindSlice(hdr, w.target, poolOn ? (w.pool_target || "") : "", nonce);
      let n = nonce;
      let hps = found.hashes;
      if (found.block >= 0) {
        if (found.shares.length) await credit(w.workid, found.shares);
        const r = await api.submitwork(w.workid, found.block);
        if (r && !r.error && !r.stale) {
          state.blocks += 1;
          state.status = "Block found";
        }
        w = null;
        nonce = 0;
        emit();
      } else {
        for (const sn of found.shares) {
          batch.push(sn);
          if (batch.length >= 20) await credit(w.workid, batch.splice(0));
        }
        if (w && batch.length) await credit(w.workid, batch.splice(0));
        n = found.nextNonce >>> 0;
        if (n < nonce) { w = null; nonce = 0; }
        else nonce = n;
      }
      state.hashes += hps;
      const elapsed = (Date.now() - t0) / 1000 || 0.28;
      const inst = hps / elapsed;
      state.rate = Math.round(state.rate ? state.rate * 0.7 + inst * 0.3 : inst);
      state.threads = threads;
      emit();
      if (Date.now() - lastNote > 8000) {
        lastNote = Date.now();
        const left = formatLeft(state.until - Date.now());
        await notify(rateText(state.rate) + " · " + state.shares + " shares · " + left + " left");
      }
      await sleep(30);
    }
  } catch (e) {
    state.status = "Stopped — " + (e && e.message ? e.message : "network");
  } finally {
    state.running = false;
    localRun = false;
    if (Date.now() >= state.until) state.status = "24 hours finished. Tap to mine again.";
    else if (!state.status.startsWith("Stopped")) state.status = "Paused. Tap to resume this session.";
    emit();
    if (usingService) {
      usingService = false;
      try { await BackgroundService.stop(); } catch (e) {}
    }
  }
}

async function credit(workid, batch) {
  if (!batch.length || !workid) return;
  try {
    const r = await api.submitshares(workid, batch);
    if (r && r.shares_accepted) state.shares += r.shares_accepted;
    emit();
  } catch (e) {}
}

const serviceOptions = {
  taskName: "AlphaMining",
  taskTitle: "Alpha mining",
  taskDesc: "Pool mining is running",
  taskIcon: { name: "ic_launcher", type: "mipmap" },
  color: "#5ee6ff",
  linkingURI: "alphawallet://mine",
  foregroundServiceType: ["specialUse"],
};

async function ensureNotifyPermission() {
  if (Platform.OS !== "android" || Platform.Version < 33) return;
  try {
    await PermissionsAndroid.request(PermissionsAndroid.PERMISSIONS.POST_NOTIFICATIONS);
  } catch (e) {}
}

export async function startMining(address) {
  const addr = (address || "").trim();
  if (!addr) throw new Error("Create a wallet first");
  if (state.running) return;
  await loadPool();
  await loadThreads();
  const now = Date.now();
  let until = state.until;
  if (!until || until <= now) {
    until = now + SESSION_MS;
    await AsyncStorage.setItem(UNTIL_KEY, String(until));
  }
  state.until = until;
  state.address = addr;
  state.status = "Starting…";
  want = true;
  emit();
  await ensureNotifyPermission();
  usingService = true;
  try {
    await BackgroundService.start(mineLoop, serviceOptions);
  } catch (e) {
    usingService = false;
    localRun = true;
    mineLoop();
  }
}

export async function stopMining() {
  want = false;
  localRun = false;
  if (usingService || BackgroundService.isRunning()) {
    try { await BackgroundService.stop(); } catch (e) {}
  }
  usingService = false;
  state.running = false;
  if (Date.now() < state.until) state.status = "Paused. Tap to resume this session.";
  emit();
}

export function formatLeft(ms) {
  if (ms <= 0) return "0m";
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  if (h <= 0) return m + "m";
  return h + "h " + m + "m";
}

export function rateText(rate) {
  if (rate >= 1000) return (rate / 1000).toFixed(1) + " kH/s";
  return Math.round(rate || 0) + " H/s";
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
