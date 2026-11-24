/* Alpha browser miner — SHA-256d via getwork/submitwork.
   Hashes header[0:76] + nonce(4B LE), compares sha256d digest
   (display order) against the block target, submits winning
   nonces. Pool mode additionally batches nonces meeting
   pool_target as shares. */
(function () {
  "use strict";

  // ---- SHA-256 core (operates on 64-byte blocks, big-endian words) ----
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

  // compress one 64-byte block into state (8 words, mutated)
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

  // general sha256 for arbitrary-length input (self-test + tooling)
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

  // sha256 of a 32-byte input (always fits one padded block)
  function sha256_32(input) {
    var blk = new Uint8Array(64);
    blk.set(input, 0);
    blk[32] = 0x80;
    blk[62] = 0x01;              // bit length = 256
    var st = H0.slice();
    compress(st, blk, 0);
    return stateToBytes(st);
  }

  function hexToBytes(hex) {
    var out = new Uint8Array(hex.length / 2);
    for (var i = 0; i < out.length; i++)
      out[i] = parseInt(hex.substr(i*2, 2), 16);
    return out;
  }

  // ---- miner state ----
  var running = false, work = null, midstate = null, block2 = null;
  var nonce = 0, hashes = 0, t0 = 0;
  var sharesOk = 0, sharesBad = 0, blocksFound = 0;
  var shareBatch = [];           // pool mode: nonces meeting pool_target
  var targetBytes = null, poolTargetBytes = null;

  function cmpLE(a, b) {         // a,b Uint8Array big-endian, return a<=b
    for (var i = 0; i < 32; i++) {
      if (a[i] !== b[i]) return a[i] < b[i];
    }
    return true;
  }

  function loadWork(w) {
    var hdr = hexToBytes(w.data);          // 76 bytes
    // midstate = sha256 state after header[0:64]
    midstate = H0.slice();
    compress(midstate, hdr, 0);
    // second block: header[64:80] (16B) + nonce at +12, pad to 64B
    block2 = new Uint8Array(64);
    block2.set(hdr.subarray(64, 76), 0);   // bytes 64..75
    // bytes 76..79 = nonce LE
    // byte 16 = 0x80, bytes 57..63 = bitlen 640 BE
    block2[16] = 0x80;
    block2[62] = 0x02; block2[63] = 0x80;  // 640 = 0x280
    targetBytes = hexToBytes(w.target);
    poolTargetBytes = w.pool_target ? hexToBytes(w.pool_target) : null;
    nonce = 0;
    work = w;
  }

  // hash one nonce; returns display-order digest (32B)
  function hashNonce(n) {
    block2[12] = n & 255; block2[13] = (n >>> 8) & 255;
    block2[14] = (n >>> 16) & 255; block2[15] = (n >>> 24) & 255;
    var st = midstate.slice();
    compress(st, block2, 0);              // inner sha256 -> h1 bytes
    var h1 = stateToBytes(st);
    var h2 = sha256_32(h1);               // outer sha256
    // display order = reversed
    var disp = new Uint8Array(32);
    for (var i = 0; i < 32; i++) disp[i] = h2[31 - i];
    return disp;
  }

  function api(path, cb) {
    fetch("/api/" + path).then(function (r) { return r.json(); })
      .then(cb)
      .catch(function (e) {
        setStatus("API error: " + e);
        if (cb) cb({ error: "network/parse failure" });
      });
  }

  function getWork(pool, cb) {
    var addr = document.getElementById("mine-address").value.trim();
    if (!addr) { setStatus("Enter a payout address first."); return; }
    api("minework?address=" + encodeURIComponent(addr) +
        (pool ? "&pool=1" : ""), cb);
  }

  function submitNonces(list, cb) {
    if (!work || !list.length) { if (cb) cb(null); return; }
    var wid = work.workid;
    var q = "submitwork?workid=" + encodeURIComponent(wid) +
            "&nonces=" + list.join(",");
    api(q, function (r) {
      if (r.shares_accepted) sharesOk += r.shares_accepted;
      if (r.shares_rejected) sharesBad += r.shares_rejected;
      if (r.accepted && r.hash) {
        blocksFound++;
        setStatus("BLOCK FOUND! height " + r.height + " " +
                  r.hash.slice(0, 16) + "… reward " + r.reward + " ALPHA");
      } else if (r.stale) {
        refreshWork();
      }
      if (cb) cb(r);
    });
  }

  var poolMode = false;

  function refreshWork() {
    if (!running) return;
    getWork(poolMode, function (w) {
      if (!w) { setStatus("getwork failed — retrying"); setTimeout(refreshWork, 5000); return; }
      var msg = w.error && (w.error.message || w.error);
      if (msg) {
        // rate limits: node allows 1 template / 5s, alphaweb 12 / min —
        // back off longer than the limit window to avoid retry storms
        var wait = /rate limited/i.test(String(msg)) ? 11000 : 5000;
        setStatus("getwork: " + msg + " — retrying in " + (wait/1000) + "s");
        setTimeout(refreshWork, wait);
        return;
      }
      if (!w.workid) { setStatus("getwork failed — retrying"); setTimeout(refreshWork, 5000); return; }
      loadWork(w);
      setStatus("Mining — height " + w.height +
                (poolMode ? " (pool shares)" : " (solo)"));
      tick();
    });
  }

  var ticking = false;
  function tick() {
    if (!running || ticking) return;
    ticking = true;
    (function loop() {
      if (!running) { ticking = false; return; }
      if (!work) { setTimeout(loop, 200); return; }   // work still loading
      var CHUNK = 100000;
      var end = nonce + CHUNK;
      var winners = [], shareN = [];
      for (; nonce < end; nonce++) {
        var d = hashNonce(nonce);
        hashes++;
        if (cmpLE(d, targetBytes)) winners.push(nonce);
        else if (poolMode && poolTargetBytes && cmpLE(d, poolTargetBytes))
          shareN.push(nonce);
      }
      if (winners.length) {
        // one verified block nonce is enough — the server submits the
        // block on the first target-meeting nonce; cap keeps the GET
        // URL small (easy targets yield thousands of winners/chunk)
        submitNonces(winners.slice(0, 100), function () { refreshWork(); });
        work = null;                 // wait for fresh template, don't hash dead workid
        nonce = 0;
      }
      if (shareN.length) {
        shareBatch = shareBatch.concat(shareN.slice(0, 400));
        if (shareBatch.length > 2000) shareBatch = shareBatch.slice(-1000);
        if (shareBatch.length >= 400) {
          var batch = shareBatch.splice(0, 400);
          submitNonces(batch);
        }
      }
      renderStats();
      setTimeout(loop, 0);
    })();
  }

  function renderStats() {
    var el = document.getElementById("mine-stats");
    if (!el) return;
    var rate = t0 ? (hashes / ((Date.now() - t0) / 1000)) : 0;
    el.innerHTML =
      "Hashrate: <b>" + (rate >= 1e6 ? (rate/1e6).toFixed(2)+" MH/s" :
                        rate >= 1e3 ? (rate/1e3).toFixed(1)+" kH/s" :
                        rate.toFixed(0)+" H/s") + "</b> &nbsp;" +
      "Hashes: " + hashes.toLocaleString() + " &nbsp;" +
      "Shares: " + sharesOk + " ok / " + sharesBad + " rej &nbsp;" +
      "Blocks: " + blocksFound +
      (work ? " &nbsp; Height: " + work.height : "");
  }

  function setStatus(msg) {
    var el = document.getElementById("mine-status");
    if (el) el.textContent = msg;
  }

  window.AlphaMiner = {
    start: function (pool) {
      poolMode = !!pool;
      running = true;
      hashes = 0; sharesOk = 0; sharesBad = 0; blocksFound = 0;
      shareBatch = []; t0 = Date.now();
      setStatus("Fetching work…");
      refreshWork();
      tick();
    },
    stop: function () {
      running = false;
      if (shareBatch.length && work)
        submitNonces(shareBatch.splice(0, shareBatch.length));
      setStatus("Stopped.");
      renderStats();
    },
    isRunning: function () { return running; },
    // verify sha256d against FIPS vectors; returns true/false
    selfTest: function () {
      var abc = sha256Bytes(new Uint8Array([0x61, 0x62, 0x63]));
      var want = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
      var got = "";
      for (var i = 0; i < 32; i++) got += ("0" + abc[i].toString(16)).slice(-2);
      if (got !== want) return false;
      // sha256d("") = 5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456
      var d = sha256Bytes(sha256Bytes(new Uint8Array(0)));
      got = "";
      for (i = 0; i < 32; i++) got += ("0" + d[i].toString(16)).slice(-2);
      return got === "5df6e0e2761359d30a8275058e299fcc0381534545f55cf43e41983f5d4c9456";
    }
  };
})();
