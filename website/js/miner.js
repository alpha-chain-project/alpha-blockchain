/* Alpha browser miner — orchestrator.
   Spawns N Web Workers (js/miner-worker.js) that grind SHA-256d
   on separate threads; this file handles getwork/submitwork,
   stats and throttled share/block submission. */
(function () {
  "use strict";

  // ---- SHA-256 core (kept for selfTest) ----
  var K = [
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2
  ];
  var H0 = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];

  function rotr(x, n) { return (x >>> n) | (x << (32 - n)); }

  function compress(state, blk, off) {
    var w = new Array(64);
    for (var i = 0; i < 16; i++)
      w[i] = (blk[off + i*4] << 24) | (blk[off + i*4 + 1] << 16) |
             (blk[off + i*4 + 2] << 8) | blk[off + i*4 + 3];
    for (i = 16; i < 64; i++) {
      var s0 = rotr(w[i-15],7) ^ rotr(w[i-15],18) ^ (w[i-15] >>> 3);
      var s1 = rotr(w[i-2],17) ^ rotr(w[i-2],19) ^ (w[i-2] >>> 10);
      w[i] = (w[i-16] + s0 + w[i-7] + s1) | 0;
    }
    var a=state[0],b=state[1],c=state[2],d=state[3],
        e=state[4],f=state[5],g=state[6],h=state[7];
    for (i = 0; i < 64; i++) {
      var S1 = rotr(e,6) ^ rotr(e,11) ^ rotr(e,25);
      var ch = (e & f) ^ (~e & g);
      var t1 = (h + S1 + ch + K[i] + w[i]) | 0;
      var S0 = rotr(a,2) ^ rotr(a,13) ^ rotr(a,22);
      var mj = (a & b) ^ (a & c) ^ (b & c);
      var t2 = (S0 + mj) | 0;
      h=g; g=f; f=e; e=(d+t1)|0; d=c; c=b; b=a; a=(t1+t2)|0;
    }
    state[0]=(state[0]+a)|0; state[1]=(state[1]+b)|0;
    state[2]=(state[2]+c)|0; state[3]=(state[3]+d)|0;
    state[4]=(state[4]+e)|0; state[5]=(state[5]+f)|0;
    state[6]=(state[6]+g)|0; state[7]=(state[7]+h)|0;
  }

  function stateToBytes(st) {
    var out = new Uint8Array(32);
    for (var i = 0; i < 8; i++) {
      var v = st[i] >>> 0;
      out[i*4]   = v >>> 24; out[i*4+1] = (v >>> 16) & 255;
      out[i*4+2] = (v >>> 8) & 255;  out[i*4+3] = v & 255;
    }
    return out;
  }

  function sha256Bytes(input) {
    var bitLen = input.length * 8;
    var padLen = (((input.length + 8) >> 6) << 6) + 64 - input.length;
    var msg = new Uint8Array(input.length + padLen);
    msg.set(input, 0);
    msg[input.length] = 0x80;
    for (var i = 0; i < 8; i++)
      msg[msg.length - 1 - i] = (bitLen / Math.pow(256, i)) & 255;
    var st = H0.slice();
    for (var off = 0; off < msg.length; off += 64) compress(st, msg, off);
    return stateToBytes(st);
  }

  function hexToBytes(hex) {
    var out = new Uint8Array(hex.length / 2);
    for (var i = 0; i < out.length; i++)
      out[i] = parseInt(hex.substr(i * 2, 2), 16);
    return out;
  }

  function sha256_32(input) {
    var blk = new Uint8Array(64);
    blk.set(input, 0);
    blk[32] = 0x80;
    blk[62] = 0x01;
    var st = H0.slice();
    compress(st, blk, 0);
    return stateToBytes(st);
  }

  // CPU reference digest lanes — used to verify the GPU shader
  // produces bit-identical results before trusting its hits.
  function cpuDigestLanes(w, n) {
    var hdr = hexToBytes(w.data);
    var version = (hdr[0] | (hdr[1] << 8) | (hdr[2] << 16) | (hdr[3] << 24)) >>> 0;
    var useV2 = version >= 0x40000000;
    var mid = H0.slice();
    compress(mid, hdr, 0);
    var b2 = new Uint8Array(64);
    b2.set(hdr.subarray(64, 76), 0);
    b2[16] = 0x80;
    b2[62] = 0x02; b2[63] = 0x80;
    n = n >>> 0;
    b2[12] = n & 255; b2[13] = (n >>> 8) & 255;
    b2[14] = (n >>> 16) & 255; b2[15] = (n >>> 24) & 255;
    var st = mid.slice();
    compress(st, b2, 0);
    var h2 = sha256_32(stateToBytes(st));
    if (useV2 && window.AlphaPow) h2 = AlphaPow.sha3_256(h2);
    var lanes = new Array(8);
    for (var j = 0; j < 8; j++) {
      lanes[j] = ((h2[31 - 4 * j] << 24) | (h2[30 - 4 * j] << 16) |
                  (h2[29 - 4 * j] << 8) | h2[28 - 4 * j]) >>> 0;
    }
    return { lanes: lanes, useV2: useV2 };
  }

  function targetLanes(hex) {
    if (!hex) return null;
    var b = hexToBytes(hex);
    var lanes = new Array(8);
    for (var j = 0; j < 8; j++) {
      lanes[j] = ((b[4 * j] << 24) | (b[4 * j + 1] << 16) |
                  (b[4 * j + 2] << 8) | b[4 * j + 3]) >>> 0;
    }
    return lanes;
  }

  // ---- miner state ----
  var running = false, work = null, poolMode = false;
  var workers = [], hashes = 0, t0 = 0;
  var rateH = 0, rateT = 0, lastRate = 0;   // rolling hashrate over ~0.5s windows
  var sharesOk = 0, sharesBad = 0, blocksFound = 0, pendingAlpha = 0;
  var pendingBlocks = [], shareBatch = [], drainTimer = null, workTimer = null;
  var wakeLock = null, paused = false;
  var ADDR_KEY = "alpha-mine-addr";
  var gpu = null, gpuOk = false, gpuTested = false, gpuWorkCtx = null;
  var gpuTestTimer = null;

  function isPhone() {
    return window.matchMedia("(max-width: 720px), (pointer: coarse)").matches;
  }

  function api(path, cb) {
    fetch("/api/" + path).then(function (r) {
      return r.text().then(function (text) {
        var j;
        try { j = JSON.parse(text); }
        catch (e) { throw new Error("bad response (HTTP " + r.status + ")"); }
        if (!r.ok && j && j.error == null) j = { error: "HTTP " + r.status };
        return j;
      });
    }).then(cb).catch(function (e) {
      setStatus("API error: " + (e && e.message ? e.message : e));
      if (cb) cb({ error: "network/parse failure" });
    });
  }

  function getWork(pool, cb) {
    var addr = document.getElementById("mine-address").value.trim();
    if (!addr) { setStatus("Enter a payout address first."); return; }
    api("minework?address=" + encodeURIComponent(addr) +
        (pool ? "&pool=1" : ""), cb);
  }

  function submitNonces(list, wid, cb) {
    if (!wid || !list.length) { if (cb) cb(null); return; }
    var q = "submitwork?workid=" + encodeURIComponent(wid) +
            "&nonces=" + list.join(",");
    api(q, function (r) {
      if (!r || r.error) {
        var msg = r && r.error && (r.error.message || r.error);
        if (msg) setStatus("submit: " + msg);
        if (cb) cb(r);
        return;
      }
      if (r.shares_accepted) sharesOk += r.shares_accepted;
      if (r.shares_rejected) sharesBad += r.shares_rejected;
      if (r.accepted && r.hash) {
        blocksFound++;
        setStatus("BLOCK FOUND! height " + r.height + " " +
                  r.hash.slice(0, 16) + "… reward " + r.reward + " ALPHA");
        work = null;
        scheduleWork(500);
      } else if (r.stale) {
        work = null;
        scheduleWork(500);
      }
      renderStats();
      if (cb) cb(r);
    });
  }

  function flushPending(wid) {
    if (!wid) return;
    if (pendingBlocks.length)
      submitNonces(pendingBlocks.splice(0, 100), wid);
    if (shareBatch.length)
      submitNonces(shareBatch.splice(0, 400), wid);
  }

  function scheduleWork(ms) {
    if (workTimer) clearTimeout(workTimer);
    workTimer = setTimeout(refreshWork, ms);
  }

  function refreshWork() {
    if (!running) return;
    workTimer = null;
    getWork(poolMode, function (w) {
      if (!running) return;
      if (!w) { setStatus("getwork failed — retrying"); scheduleWork(5000); return; }
      var msg = w.error && (w.error.message || w.error);
      if (msg) {
        var wait = /rate limited/i.test(String(msg)) ? 11000 : 5000;
        if (!work) setStatus("getwork: " + msg + " — retrying in " + (wait / 1000) + "s");
        scheduleWork(wait);
        return;
      }
      if (!w.workid || !w.data || !w.target) {
        setStatus("getwork failed — retrying");
        scheduleWork(5000);
        return;
      }
      var prev = work && work.workid;
      if (prev && prev !== w.workid) flushPending(prev);
      work = w;
      var algo = w.pow || "sha3-256";
      var pooled = poolMode && !!w.pool_target;
      var note = "";
      if (poolMode && !w.pool_target) {
        note = " Pool is off on this node" +
          (w.pool_error ? " (" + w.pool_error + ")" : "") +
          " — solo only, shares are not credited.";
      }
      setStatus((paused ? "Paused (tab hidden) — " : "Mining — ") +
                "height " + w.height + " · " + algo +
                (pooled ? " · pool" : " · solo") +
                " · " + workers.length + " thread(s)" +
                (gpuOk ? " + GPU" : "") + note);
      broadcastWork(true);
      scheduleWork(25000);
      if (poolMode) refreshPool();
    });
  }

  function refreshPool() {
    var addr = document.getElementById("mine-address");
    if (!addr || !addr.value.trim()) return;
    api("poolinfo?address=" + encodeURIComponent(addr.value.trim()), function (p) {
      if (!p || p.error) return;
      pendingAlpha = Number(p.pending_alpha || 0);
      renderStats();
    });
  }

  function broadcastWork(andGo) {
    if (!work) return;
    var chunk = isPhone() ? 800 : 4000;
    workers.forEach(function (wk, i) {
      wk.postMessage({ cmd: "work", data: work.data, target: work.target,
                       poolTarget: work.pool_target || null,
                       tid: i, stride: workers.length, chunk: chunk });
    });
    if (andGo) workers.forEach(function (wk) { wk.postMessage({ cmd: "go" }); });
    if (gpu && gpuWorkCtx !== work) gpuPushWork();
  }

  // ---- WebGPU backend (optional; CPU workers always run too) ----
  function initGpu() {
    if (gpu || !window.GpuMiner || !navigator.gpu) return;
    GpuMiner.create({
      onHashes: function (n) { hashes += n; renderStats(); },
      onError: function () {
        if (gpu) { gpu.destroy(); gpu = null; gpuWorkCtx = null; gpuOk = false; }
      },
      onHit: function (nonce, kind) {
        if (!gpuOk) return;
        if (kind === 1) {
          if (pendingBlocks.length < 2000) pendingBlocks.push(nonce >>> 0);
        } else if (kind === 2) {
          if (shareBatch.length < 4000) shareBatch.push(nonce >>> 0);
        }
      }
    }).then(function (g) {
      if (!g || !running) { if (g) g.destroy(); return; }
      gpu = g;
      gpuWorkCtx = null;
      if (work) gpuPushWork();
    }).catch(function () {});
  }

  function gpuPushWork() {
    if (!gpu || !work) return;
    var hdr = hexToBytes(work.data);
    var version = (hdr[0] | (hdr[1] << 8) | (hdr[2] << 16) | (hdr[3] << 24)) >>> 0;
    var mid = H0.slice();
    compress(mid, hdr, 0);
    var b2 = new Uint8Array(64);
    b2.set(hdr.subarray(64, 76), 0);
    b2[16] = 0x80; b2[62] = 0x02; b2[63] = 0x80;
    var block2w = new Array(16);
    for (var i = 0; i < 16; i++) {
      block2w[i] = ((b2[i * 4] << 24) | (b2[i * 4 + 1] << 16) |
                    (b2[i * 4 + 2] << 8) | b2[i * 4 + 3]) >>> 0;
    }
    gpu.setWork({
      midstate: mid.map(function (v) { return v >>> 0; }),
      block2: block2w,
      targetLanes: targetLanes(work.target),
      poolLanes: work.pool_target ? targetLanes(work.pool_target) : null,
      useV2: version >= 0x40000000,
      debugNonce: 0
    });
    gpuWorkCtx = work;
    gpu.start();
    gpuTested = false;
    if (gpuTestTimer) { clearInterval(gpuTestTimer); gpuTestTimer = null; }
    // verify GPU digest == CPU digest for the debug nonce; retry a few
    // times since a slow GPU may not have reached it on the first read
    var tries = 0;
    gpuTestTimer = setInterval(function () {
      if (!gpu || gpuTested || gpu.broken) {
        clearInterval(gpuTestTimer);
        if (gpu && gpu.broken) { gpu.destroy(); gpu = null; gpuWorkCtx = null; }
        return;
      }
      if (++tries > 8) {
        clearInterval(gpuTestTimer);
        gpuTested = true;
        gpu.stop(); gpu.destroy(); gpu = null; gpuWorkCtx = null;
        setStatus("GPU miner timed out — CPU only.");
        renderStats();
        return;
      }
      gpu.readDigest(function (got) {
        // shader writes {nonce, 8 digest lanes, 0x00C0FFEE} for the
        // first nonce of each round — wait for the marker, then check
        // the lanes against the CPU reference for that same nonce
        if ((got[9] >>> 0) !== 0x00C0FFEE) return;
        clearInterval(gpuTestTimer);
        gpuTested = true;
        var want = cpuDigestLanes(work, got[0] >>> 0).lanes;
        var ok = true;
        for (var i = 0; i < 8; i++)
          if ((got[1 + i] >>> 0) !== (want[i] >>> 0)) { ok = false; break; }
        if (ok) {
          gpuOk = true;
          setStatus("GPU miner verified — CPU + GPU mining together.");
        } else {
          gpu.stop();
          gpu.destroy();
          gpu = null;
          gpuWorkCtx = null;
          setStatus("GPU miner failed verification — CPU only.");
        }
        renderStats();
      });
    }, 2500);
  }

  function onWorkerMsg(m) {
    hashes += m.hashes || 0;
    if (m.winners && m.winners.length) {
      for (var i = 0; i < m.winners.length; i++)
        if (pendingBlocks.length < 2000) pendingBlocks.push(m.winners[i]);
    }
    if (m.shares && m.shares.length) {
      for (i = 0; i < m.shares.length; i++)
        if (shareBatch.length < 4000) shareBatch.push(m.shares[i]);
    }
    renderStats();
  }

  // throttle submissions: node allows ~30 submits/min per address,
  // easy targets produce winners every chunk — drain on a timer
  function drain() {
    if (!running) return;
    if (work && pendingBlocks.length) {
      submitNonces(pendingBlocks.splice(0, 100), work.workid);
    }
    if (work && shareBatch.length >= 40) {
      submitNonces(shareBatch.splice(0, 400), work.workid);
    }
  }

  function spawnWorkers(n) {
    killWorkers();
    for (var i = 0; i < n; i++) {
      var w = new Worker("js/miner-worker.js?v=3");
      w.onmessage = function (e) { onWorkerMsg(e.data); };
      w.onerror = function (e) {
        setStatus("Miner thread error: " + (e.message || "could not start worker"));
      };
      workers.push(w);
    }
  }

  function killWorkers() {
    workers.forEach(function (w) { w.terminate(); });
    workers = [];
  }

  function threadCount() {
    var sel = document.getElementById("mine-threads");
    var cap = isPhone() ? 2 : 8;
    if (!sel) return 1;
    var v = sel.value;
    if (v === "all") return Math.max(1, Math.min(cap, (navigator.hardwareConcurrency || 2)));
    return Math.max(1, Math.min(cap, parseInt(v, 10) || 1));
  }

  function renderStats() {
    var el = document.getElementById("mine-stats");
    if (!el) return;
    var now = Date.now();
    if (now - rateT >= 500) {
      lastRate = (hashes > rateH) ? (hashes - rateH) / ((now - rateT) / 1000) : 0;
      rateH = hashes; rateT = now;
    }
    var rate = lastRate;
    var rateTxt = rate >= 1e6 ? (rate/1e6).toFixed(2)+" MH/s" :
                  rate >= 1e3 ? (rate/1e3).toFixed(1)+" kH/s" :
                  rate.toFixed(0)+" H/s";
    var set = function (id, v) { var n = document.getElementById(id); if (n) n.textContent = v; };
    set("m-rate", rateTxt);
    set("m-hashes", hashes.toLocaleString());
    set("m-shares", String(sharesOk));
    set("m-blocks", String(blocksFound));
    set("m-pending", pendingAlpha ? pendingAlpha.toFixed(8) : "0");
    el.textContent = "threads " + workers.length +
      " · rejected " + sharesBad +
      (work ? " · height " + work.height + " · " + (work.pow || "sha3-256") : "") +
      (paused ? " · paused" : "");
  }

  function holdWake() {
    if (!navigator.wakeLock || wakeLock) return;
    navigator.wakeLock.request("screen").then(function (lock) {
      wakeLock = lock;
      lock.addEventListener("release", function () { wakeLock = null; });
    }).catch(function () {});
  }

  function dropWake() {
    if (wakeLock) { wakeLock.release().catch(function () {}); wakeLock = null; }
  }

  function setStatus(msg) {
    var el = document.getElementById("mine-status");
    if (el) el.textContent = msg;
  }

  window.AlphaMiner = {
    start: function (pool) {
      if (running) return;
      var addrEl = document.getElementById("mine-address");
      var addr = addrEl ? addrEl.value.trim() : "";
      if (!addr) { setStatus("Enter a payout address first."); return; }
      try { localStorage.setItem(ADDR_KEY, addr); } catch (e) {}
      poolMode = !!pool;
      running = true;
      paused = false;
      hashes = 0; sharesOk = 0; sharesBad = 0; blocksFound = 0; pendingAlpha = 0;
      pendingBlocks = []; shareBatch = [];
      gpuOk = false; gpuTested = false;
      t0 = Date.now();
      rateH = 0; rateT = t0; lastRate = 0;
      spawnWorkers(threadCount());
      initGpu();
      drainTimer = setInterval(drain, 2500);
      holdWake();
      setStatus("Fetching work…");
      refreshWork();
    },
    stop: function () {
      running = false;
      paused = false;
      if (drainTimer) { clearInterval(drainTimer); drainTimer = null; }
      if (workTimer) { clearTimeout(workTimer); workTimer = null; }
      if (work) flushPending(work.workid);
      if (gpu) { gpu.stop(); gpu.destroy(); gpu = null; gpuWorkCtx = null; gpuOk = false; }
      if (gpuTestTimer) { clearInterval(gpuTestTimer); gpuTestTimer = null; }
      killWorkers();
      dropWake();
      work = null;
      setStatus("Stopped.");
      renderStats();
    },
    bind: function () {
      var addrEl = document.getElementById("mine-address");
      if (addrEl) {
        try {
          var saved = localStorage.getItem(ADDR_KEY);
          if (saved && !addrEl.value) addrEl.value = saved;
        } catch (e) {}
        addrEl.addEventListener("change", function () {
          try { localStorage.setItem(ADDR_KEY, addrEl.value.trim()); } catch (e) {}
        });
      }
      var sel = document.getElementById("mine-threads");
      if (sel && isPhone() && (sel.value === "2" || sel.value === "4")) sel.value = "1";
      document.addEventListener("visibilitychange", function () {
        if (!running) return;
        if (document.hidden) {
          paused = true;
          workers.forEach(function (wk) { wk.postMessage({ cmd: "stop" }); });
          if (gpu) gpu.stop();
          setStatus("Paused — keep this tab open and on screen to mine.");
        } else {
          paused = false;
          holdWake();
          if (gpu) gpu.start();
          if (work) {
            broadcastWork(true);
            setStatus("Mining resumed.");
          } else refreshWork();
        }
      });
    },
    isRunning: function () { return running; },
    // verify sha256 against FIPS vectors; returns true/false
    selfTest: function () {
      var abc = sha256Bytes(new Uint8Array([0x61, 0x62, 0x63]));
      var want = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
      var got = "";
      for (var i = 0; i < 32; i++) got += ("0" + abc[i].toString(16)).slice(-2);
      if (got !== want) return false;
      var d = sha256Bytes(sha256Bytes(new Uint8Array(0)));
      got = "";
      for (i = 0; i < 32; i++) got += ("0" + d[i].toString(16)).slice(-2);
      return got === "5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456";
    }
  };
})();
