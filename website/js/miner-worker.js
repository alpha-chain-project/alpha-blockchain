/* Alpha browser miner worker — PoW-v2 grinding on one thread.
   Hash is sha3_256(sha256d(header)) when version >= 0x40000000,
   otherwise sha256d. Receives {cmd:'work', data, target, poolTarget,
   tid, stride, chunk} then {cmd:'go'} / {cmd:'stop'}. */
importScripts("pow.js?v=3");
(function () {
  "use strict";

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

  function sha256_32(input) {
    var blk = new Uint8Array(64);
    blk.set(input, 0);
    blk[32] = 0x80;
    blk[62] = 0x01;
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

  function cmpLE(a, b) {
    for (var i = 0; i < 32; i++) {
      if (a[i] !== b[i]) return a[i] < b[i];
    }
    return true;
  }

  var midstate = null, block2 = null, useV2 = false;
  var targetBytes = null, poolTargetBytes = null;
  var nonce = 0, stride = 1, active = false, generation = 0, CHUNK = 4000;
  var queued = null;

  function setupWork(m) {
    var hdr = hexToBytes(m.data);              // 76 bytes
    var version = (hdr[0] | (hdr[1] << 8) | (hdr[2] << 16) | (hdr[3] << 24)) >>> 0;
    useV2 = version >= AlphaPow.V2;
    midstate = H0.slice();
    compress(midstate, hdr, 0);
    block2 = new Uint8Array(64);
    block2.set(hdr.subarray(64, 76), 0);
    block2[16] = 0x80;
    block2[62] = 0x02; block2[63] = 0x80;      // 640-bit message
    targetBytes = hexToBytes(m.target);
    poolTargetBytes = m.poolTarget ? hexToBytes(m.poolTarget) : null;
    nonce = m.tid >>> 0;
    stride = m.stride || 1;
    if (m.chunk) CHUNK = m.chunk;
  }

  function hashNonce(n) {
    block2[12] = n & 255; block2[13] = (n >>> 8) & 255;
    block2[14] = (n >>> 16) & 255; block2[15] = (n >>> 24) & 255;
    var st = midstate.slice();
    compress(st, block2, 0);
    var h1 = stateToBytes(st);
    var h2 = sha256_32(h1);
    if (useV2) h2 = AlphaPow.sha3_256(h2);
    var disp = new Uint8Array(32);
    for (var i = 0; i < 32; i++) disp[i] = h2[31 - i];
    return disp;
  }

  function loop(gen) {
    if (queued) { setupWork(queued); queued = null; }
    if (!active || gen !== generation || !midstate) return;
    var winners = [], shares = [], counted = 0;
    for (var k = 0; k < CHUNK; k++) {
      if (!active || gen !== generation) break;
      var n = nonce >>> 0;
      nonce = (nonce + stride) >>> 0;
      counted++;
      var d = hashNonce(n);
      if (cmpLE(d, targetBytes)) {
        if (winners.length < 8) winners.push(n);
      } else if (poolTargetBytes && cmpLE(d, poolTargetBytes)) {
        if (shares.length < 40) shares.push(n);
      }
      if (winners.length >= 8 || shares.length >= 40) break;
    }
    postMessage({ hashes: counted, winners: winners, shares: shares,
                  pow: useV2 ? "sha3-256" : "sha256d" });
    if (active && gen === generation) setTimeout(function () { loop(gen); }, 0);
  }

  onmessage = function (e) {
    var m = e.data || {};
    if (m.cmd === "work") {
      queued = m;
      if (!active) setupWork(m);
    }
    else if (m.cmd === "go") {
      generation++;
      var gen = generation;
      active = true;
      setTimeout(function () { loop(gen); }, 0);
    } else if (m.cmd === "stop") {
      active = false;
      generation++;
    } else if (m.cmd === "check") {
      setupWork({ data: m.data, target: "ff".repeat(32), tid: 0, stride: 1 });
      var d = hashNonce(m.nonce >>> 0);
      var hex = "";
      for (var i = 0; i < 32; i++) hex += ("0" + d[i].toString(16)).slice(-2);
      postMessage({ hex: hex, powOk: AlphaPow.selfTest(), v2: useV2 });
    }
  };
})();
