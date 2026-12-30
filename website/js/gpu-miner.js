/* Alpha browser miner — WebGPU compute backend.
   Runs the same PoW hash as js/miner-worker.js (sha256d, plus
   sha3-256 for PoW-v2) on the GPU via a WGSL compute shader.
   Falls back silently — miner.js keeps CPU workers either way.
   Usage: GpuMiner.create({onHashes, onHit}) -> instance or null. */
(function () {
  "use strict";

  var MAXHITS = 4096;
  var HIT_U32S = 1 + MAXHITS * 2;
  var INV_PER_ROUND = 65536;   // 256 workgroups x 256 invocations
  var CHUNK = 64;              // nonces per invocation

  var WGSL = /* wgsl */`
struct Params {
    midstate: array<u32, 8>,
    block2: array<u32, 16>,
    blkTarget: array<u32, 8>,
    poolTgt: array<u32, 8>,
    useV2: u32,
    nonceBase: u32,
    chunk: u32,
    debugNonce: u32,
    _pad0: u32, _pad1: u32, _pad2: u32, _pad3: u32,
};
@group(0) @binding(0) var<uniform> P: Params;
@group(0) @binding(1) var<storage, read_write> hits: array<atomic<u32>>;
@group(0) @binding(2) var<storage, read_write> digestOut: array<u32, 10>;

const H0: array<u32, 8> = array<u32, 8>(
    0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
    0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u);

const K256: array<u32, 64> = array<u32, 64>(
    0x428a2f98u,0x71374491u,0xb5c0fbcfu,0xe9b5dba5u,0x3956c25bu,0x59f111f1u,0x923f82a4u,0xab1c5ed5u,
    0xd807aa98u,0x12835b01u,0x243185beu,0x550c7dc3u,0x72be5d74u,0x80deb1feu,0x9bdc06a7u,0xc19bf174u,
    0xe49b69c1u,0xefbe4786u,0x0fc19dc6u,0x240ca1ccu,0x2de92c6fu,0x4a7484aau,0x5cb0a9dcu,0x76f988dau,
    0x983e5152u,0xa831c66du,0xb00327c8u,0xbf597fc7u,0xc6e00bf3u,0xd5a79147u,0x06ca6351u,0x14292967u,
    0x27b70a85u,0x2e1b2138u,0x4d2c6dfcu,0x53380d13u,0x650a7354u,0x766a0abbu,0x81c2c92eu,0x92722c85u,
    0xa2bfe8a1u,0xa81a664bu,0xc24b8b70u,0xc76c51a3u,0xd192e819u,0xd6990624u,0xf40e3585u,0x106aa070u,
    0x19a4c116u,0x1e376c08u,0x2748774cu,0x34b0bcb5u,0x391c0cb3u,0x4ed8aa4au,0x5b9cca4fu,0x682e6ff3u,
    0x748f82eeu,0x78a5636fu,0x84c87814u,0x8cc70208u,0x90befffau,0xa4506cebu,0xbef9a3f7u,0xc67178f2u);

fn rotr(x: u32, n: u32) -> u32 { return (x >> n) | (x << (32u - n)); }
fn bswap(x: u32) -> u32 {
    return ((x >> 24u) | ((x >> 8u) & 0x0000FF00u) |
            ((x << 8u) & 0x00FF0000u) | (x << 24u));
}

fn schedule(w: ptr<function, array<u32, 64>>, w16: array<u32, 16>) {
    for (var i = 0u; i < 16u; i++) { (*w)[i] = w16[i]; }
    for (var i = 16u; i < 64u; i++) {
        let x = (*w)[i - 15u];
        let s0 = rotr(x, 7u) ^ rotr(x, 18u) ^ (x >> 3u);
        let y = (*w)[i - 2u];
        let s1 = rotr(y, 17u) ^ rotr(y, 19u) ^ (y >> 10u);
        (*w)[i] = (*w)[i - 16u] + s0 + (*w)[i - 7u] + s1;
    }
}

fn rounds(st: ptr<function, array<u32, 8>>, w: ptr<function, array<u32, 64>>) {
    var a = (*st)[0u]; var b = (*st)[1u]; var c = (*st)[2u]; var d = (*st)[3u];
    var e = (*st)[4u]; var f = (*st)[5u]; var g = (*st)[6u]; var h = (*st)[7u];
    for (var i = 0u; i < 64u; i++) {
        let S1 = rotr(e, 6u) ^ rotr(e, 11u) ^ rotr(e, 25u);
        let ch = (e & f) ^ (~e & g);
        let t1 = h + S1 + ch + K256[i] + (*w)[i];
        let S0 = rotr(a, 2u) ^ rotr(a, 13u) ^ rotr(a, 22u);
        let mj = (a & b) ^ (a & c) ^ (b & c);
        let t2 = S0 + mj;
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    (*st)[0u] += a; (*st)[1u] += b; (*st)[2u] += c; (*st)[3u] += d;
    (*st)[4u] += e; (*st)[5u] += f; (*st)[6u] += g; (*st)[7u] += h;
}

fn compress16(st: ptr<function, array<u32, 8>>, w16: array<u32, 16>) {
    var w: array<u32, 64>;
    schedule(&w, w16);
    rounds(st, &w);
}

fn compress64(st: ptr<function, array<u32, 8>>, w: ptr<function, array<u32, 64>>) {
    rounds(st, w);
}

// ---- Keccak-f[1600] on 25 lanes of vec2<u32> (lo, hi) ----
const RC: array<vec2<u32>, 24> = array<vec2<u32>, 24>(
    vec2<u32>(0x00000001u, 0x00000000u), vec2<u32>(0x00008082u, 0x00000000u),
    vec2<u32>(0x0000808au, 0x80000000u), vec2<u32>(0x80008000u, 0x80000000u),
    vec2<u32>(0x0000808bu, 0x00000000u), vec2<u32>(0x80000001u, 0x00000000u),
    vec2<u32>(0x80008081u, 0x80000000u), vec2<u32>(0x00008009u, 0x80000000u),
    vec2<u32>(0x0000008au, 0x00000000u), vec2<u32>(0x00000088u, 0x00000000u),
    vec2<u32>(0x80008009u, 0x00000000u), vec2<u32>(0x8000000au, 0x00000000u),
    vec2<u32>(0x8000808bu, 0x00000000u), vec2<u32>(0x0000008bu, 0x80000000u),
    vec2<u32>(0x00008089u, 0x80000000u), vec2<u32>(0x00008003u, 0x80000000u),
    vec2<u32>(0x00008002u, 0x80000000u), vec2<u32>(0x00000080u, 0x80000000u),
    vec2<u32>(0x0000800au, 0x00000000u), vec2<u32>(0x8000000au, 0x80000000u),
    vec2<u32>(0x80008081u, 0x80000000u), vec2<u32>(0x00008080u, 0x80000000u),
    vec2<u32>(0x80000001u, 0x00000000u), vec2<u32>(0x80008008u, 0x80000000u));
const ROTC: array<u32, 24> = array<u32, 24>(
    1u,3u,6u,10u,15u,21u,28u,36u,45u,55u,2u,14u,
    27u,41u,56u,8u,25u,43u,62u,18u,39u,61u,20u,44u);

fn rotl1(v: vec2<u32>, n: u32) -> vec2<u32> {
    return vec2<u32>((v.x << n) | (v.y >> (32u - n)),
                     (v.y << n) | (v.x >> (32u - n)));
}
fn rotl64(v: vec2<u32>, n: u32) -> vec2<u32> {
    if (n == 0u) { return v; }
    if (n < 32u) { return rotl1(v, n); }
    if (n == 32u) { return vec2<u32>(v.y, v.x); }
    return rotl1(vec2<u32>(v.y, v.x), n - 32u);
}

fn keccakF(s: ptr<function, array<vec2<u32>, 25>>) {
    for (var round = 0u; round < 24u; round++) {
        var C: array<vec2<u32>, 5>;
        for (var x = 0u; x < 5u; x++) {
            C[x] = (*s)[x] ^ (*s)[x + 5u] ^ (*s)[x + 10u] ^
                   (*s)[x + 15u] ^ (*s)[x + 20u];
        }
        var D: array<vec2<u32>, 5>;
        for (var x2 = 0u; x2 < 5u; x2++) {
            D[x2] = C[(x2 + 4u) % 5u] ^ rotl64(C[(x2 + 1u) % 5u], 1u);
        }
        for (var x3 = 0u; x3 < 5u; x3++) {
            for (var y3 = 0u; y3 < 5u; y3++) { (*s)[x3 + 5u * y3] ^= D[x3]; }
        }
        var x = 1u; var y = 0u;
        var cur = (*s)[1u];
        for (var t = 0u; t < 24u; t++) {
            let X = y;
            let Y = (2u * x + 3u * y) % 5u;
            let idx = X + 5u * Y;
            let tmp = (*s)[idx];
            (*s)[idx] = rotl64(cur, ROTC[t]);
            cur = tmp;
            x = X; y = Y;
        }
        for (y = 0u; y < 5u; y++) {
            let b = y * 5u;
            let r0 = (*s)[b];     let r1 = (*s)[b + 1u];
            let r2 = (*s)[b + 2u]; let r3 = (*s)[b + 3u];
            let r4 = (*s)[b + 4u];
            let n1 = vec2<u32>(~r1.x, ~r1.y);
            let n2 = vec2<u32>(~r2.x, ~r2.y);
            let n3 = vec2<u32>(~r3.x, ~r3.y);
            let n4 = vec2<u32>(~r4.x, ~r4.y);
            let n0 = vec2<u32>(~r0.x, ~r0.y);
            (*s)[b]     = r0 ^ (n1 & r2);
            (*s)[b + 1u] = r1 ^ (n2 & r3);
            (*s)[b + 2u] = r2 ^ (n3 & r4);
            (*s)[b + 3u] = r3 ^ (n4 & r0);
            (*s)[b + 4u] = r4 ^ (n0 & r1);
        }
        (*s)[0u] ^= RC[round];
    }
}

fn leq8(a: ptr<function, array<u32, 8>>, b: ptr<function, array<u32, 8>>) -> bool {
    for (var j = 0u; j < 8u; j++) {
        if ((*a)[j] != (*b)[j]) { return (*a)[j] < (*b)[j]; }
    }
    return true;
}

fn nonceWord(n: u32) -> u32 {
    return ((n & 255u) << 24u) | (((n >> 8u) & 255u) << 16u) |
           (((n >> 16u) & 255u) << 8u) | ((n >> 24u) & 255u);
}

fn record(n: u32, kind: u32) {
    let idx = atomicAdd(&hits[0u], 1u);
    if (idx < ${MAXHITS}u) {
        atomicStore(&hits[1u + 2u * idx], n);
        atomicStore(&hits[2u + 2u * idx], kind);
    }
}

@compute @workgroup_size(256)
fn main(@builtin(global_invocation_id) gid: vec3<u32>) {
    let inv = gid.x;
    var tgt: array<u32, 8>;
    var ptgt: array<u32, 8>;
    for (var ci = 0u; ci < 8u; ci++) {
        tgt[ci] = P.blkTarget[ci];
        ptgt[ci] = P.poolTgt[ci];
    }
    for (var k = 0u; k < P.chunk; k++) {
        let n = P.nonceBase + inv * P.chunk + k;
        var w1: array<u32, 64>;
        var w16: array<u32, 16>;
        w16[0u] = P.block2[0u]; w16[1u] = P.block2[1u];
        w16[2u] = P.block2[2u]; w16[3u] = nonceWord(n);
        for (var i4 = 4u; i4 < 16u; i4++) { w16[i4] = P.block2[i4]; }
        var st1 = P.midstate;
        compress16(&st1, w16);

        // sha256_32(st1 bytes): single 64-byte block, H0 state
        for (var i = 0u; i < 64u; i++) { w1[i] = 0u; }
        for (var i8 = 0u; i8 < 8u; i8++) { w1[i8] = st1[i8]; }
        w1[8u] = 0x80000000u;
        w1[15u] = 0x00000100u;
        for (var i16 = 16u; i16 < 64u; i16++) {
            let x = w1[i16 - 15u];
            let s0 = rotr(x, 7u) ^ rotr(x, 18u) ^ (x >> 3u);
            let y = w1[i16 - 2u];
            let s1 = rotr(y, 17u) ^ rotr(y, 19u) ^ (y >> 10u);
            w1[i16] = w1[i16 - 16u] + s0 + w1[i16 - 7u] + s1;
        }
        var st2 = H0;
        compress64(&st2, &w1);

        var lane: array<u32, 8>;
        if (P.useV2 == 0u) {
            for (var j = 0u; j < 8u; j++) { lane[j] = bswap(st2[7u - j]); }
        } else {
            var s: array<vec2<u32>, 25>;
            for (var i25 = 0u; i25 < 25u; i25++) { s[i25] = vec2<u32>(0u, 0u); }
            for (var i4b = 0u; i4b < 4u; i4b++) {
                s[i4b] = vec2<u32>(bswap(st2[2u * i4b]), bswap(st2[2u * i4b + 1u]));
            }
            s[4u] = vec2<u32>(0x00000006u, 0u);
            s[16u] = vec2<u32>(0u, 0x80000000u);
            keccakF(&s);
            lane[0u] = s[3u].y; lane[1u] = s[3u].x;
            lane[2u] = s[2u].y; lane[3u] = s[2u].x;
            lane[4u] = s[1u].y; lane[5u] = s[1u].x;
            lane[6u] = s[0u].y; lane[7u] = s[0u].x;
        }

        if (inv == 0u && k == 0u) {
            digestOut[0u] = n;
            for (var j = 0u; j < 8u; j++) { digestOut[1u + j] = lane[j]; }
            digestOut[9u] = 0x00C0FFEEu;
        }
        if (leq8(&lane, &tgt)) {
            record(n, 1u);
        } else if (leq8(&lane, &ptgt)) {
            record(n, 2u);
        }
    }
}
`;

  function u32sToF32(u32) {
    var b = new ArrayBuffer(4);
    var v = new DataView(b);
    v.setUint32(0, u32 >>> 0, true);
    return v.getFloat32(0, true);
  }

  window.GpuMiner = {
    MAXHITS: MAXHITS,

    async create(opts) {
      opts = opts || {};
      if (!navigator.gpu) return null;
      var adapter;
      try { adapter = await navigator.gpu.requestAdapter(); }
      catch (e) { return null; }
      if (!adapter) return null;
      var device;
      try { device = await adapter.requestDevice(); }
      catch (e) { return null; }
      var module, pipeline;
      try {
        module = device.createShaderModule({ code: WGSL });
        var info = await module.getCompilationInfo();
        var errs = (info.messages || []).filter(function (m) {
          return m.type === "error";
        });
        if (errs.length) {
          if (opts.onShaderError) opts.onShaderError(errs);
          try { device.destroy(); } catch (e2) {}
          return null;
        }
        pipeline = device.createComputePipeline({
          layout: "auto",
          compute: { module: module, entryPoint: "main" }
        });
      } catch (e) {
        try { device.destroy(); } catch (e2) {}
        return null;
      }

      var paramsU32 = new Uint32Array(48);
      var paramsBuf = device.createBuffer({
        size: 48 * 4,
        usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST
      });
      var hitsBuf = device.createBuffer({
        size: HIT_U32S * 4,
        usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC |
               GPUBufferUsage.COPY_DST
      });
      var readBuf = device.createBuffer({
        size: HIT_U32S * 4,
        usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST
      });
      var digestBuf = device.createBuffer({
        size: 10 * 4,
        usage: GPUBufferUsage.STORAGE | GPUBufferUsage.COPY_SRC |
               GPUBufferUsage.COPY_DST
      });
      var digestRead = device.createBuffer({
        size: 10 * 4,
        usage: GPUBufferUsage.MAP_READ | GPUBufferUsage.COPY_DST
      });
      var bind = device.createBindGroup({
        layout: pipeline.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: paramsBuf } },
          { binding: 1, resource: { buffer: hitsBuf } },
          { binding: 2, resource: { buffer: digestBuf } }
        ]
      });

      var INV = opts.invPerRound || INV_PER_ROUND;
      var CH = opts.chunk || CHUNK;
      var st = {
        device: device, pipeline: pipeline, paramsBuf: paramsBuf,
        paramsU32: paramsU32, hitsBuf: hitsBuf, readBuf: readBuf,
        digestBuf: digestBuf, digestRead: digestRead, bind: bind,
        work: null, nonceBase: (Math.random() * 0xF0000000) >>> 0,
        round: 0, running: false, destroyed: false,
        hashes: 0, lastT: 0, looping: false, broken: false,
        digestBusy: false,
        zeroU32: new Uint32Array([0]),
        zeroDigest: new Uint32Array(10)
      };
      device.addEventListener("uncapturederror", function (ev) {
        st.broken = true;
        if (opts.onError) opts.onError(ev && ev.error && ev.error.message);
      });

      function dispatch() {
        if (st.destroyed || !st.running) return;
        device.queue.writeBuffer(hitsBuf, 0, st.zeroU32, 0, 1);
        var enc = device.createCommandEncoder();
        var pass = enc.beginComputePass();
        pass.setPipeline(pipeline);
        pass.setBindGroup(0, bind);
        pass.dispatchWorkgroups(Math.ceil(INV / 256));
        pass.end();
        enc.copyBufferToBuffer(hitsBuf, 0, readBuf, 0, HIT_U32S * 4);
        device.queue.submit([enc.finish()]);
        readResults().then(function () {
          if (st.destroyed || !st.running) { st.looping = false; return; }
          st.round++;
          if (st.round * INV * CH > 0xF0000000) {
            st.nonceBase = (Math.random() * 0xF0000000) >>> 0;
          } else {
            st.nonceBase = (st.nonceBase + INV * CH) >>> 0;
          }
          paramsU32[41] = st.nonceBase;
          device.queue.writeBuffer(paramsBuf, 41 * 4, paramsU32, 41, 1);
          setTimeout(dispatch, 0);
        });
      }

      function readResults() {
        return readBuf.mapAsync(GPUMapMode.READ).then(function (ab) {
          if (st.destroyed) { try { readBuf.unmap(); } catch (e) {} return; }
          var u = new Uint32Array(ab);
          var cnt = Math.min(u[0], MAXHITS);
          st.hashes += INV * CH;
          if (opts.onHashes) opts.onHashes(INV * CH);
          for (var i = 0; i < cnt; i++) {
            var nonce = u[1 + 2 * i];
            var kind = u[2 + 2 * i];
            if (opts.onHit) opts.onHit(nonce, kind);
          }
          readBuf.unmap();
        }).catch(function () { try { readBuf.unmap(); } catch (e) {} });
      }

      st.setWork = function (w) {
        // w: {midstate:[8]u32, block2:[16]u32, targetLanes:[8],
        //     poolLanes:[8]|null, useV2:bool, debugNonce:u32}
        var p = paramsU32;
        for (var i = 0; i < 8; i++) p[i] = w.midstate[i] >>> 0;
        for (i = 0; i < 16; i++) p[8 + i] = w.block2[i] >>> 0;
        for (i = 0; i < 8; i++) p[24 + i] = w.targetLanes[i] >>> 0;
        if (w.poolLanes) {
          for (i = 0; i < 8; i++) p[32 + i] = w.poolLanes[i] >>> 0;
        } else {
          for (i = 0; i < 8; i++) p[32 + i] = 0;
        }
        p[40] = w.useV2 ? 1 : 0;
        p[41] = st.nonceBase;
        p[42] = CH;
        p[43] = w.debugNonce >>> 0;
        p[44] = 0;
        device.queue.writeBuffer(paramsBuf, 0, p, 0, 48);
        device.queue.writeBuffer(hitsBuf, 0, st.zeroU32, 0, 1);
        device.queue.writeBuffer(digestBuf, 0, st.zeroDigest, 0, 10);
        st.work = w;
      };

      st.readDigest = function (cb) {
        if (st.digestBusy) return; // caller polls; skip while a read is in flight
        st.digestBusy = true;
        var enc = device.createCommandEncoder();
        enc.copyBufferToBuffer(digestBuf, 0, digestRead, 0, 10 * 4);
        device.queue.submit([enc.finish()]);
        digestRead.mapAsync(GPUMapMode.READ).then(function (ab) {
          st.digestBusy = false;
          var u = new Uint32Array(ab);
          var out = Array.prototype.slice.call(u, 0);
          digestRead.unmap();
          if (cb) cb(out);
        }).catch(function () {
          st.digestBusy = false;
          try { digestRead.unmap(); } catch (e) {}
        });
      };

      st.start = function () {
        if (st.running || st.destroyed) return;
        st.running = true;
        st.lastT = Date.now();
        if (!st.looping) { st.looping = true; dispatch(); }
      };
      st.stop = function () {
        st.running = false;
      };
      st.destroy = function () {
        st.destroyed = true;
        st.running = false;
        try { device.destroy(); } catch (e) {}
      };
      st.hashrate = function () {
        var now = Date.now();
        var dt = (now - st.lastT) / 1000;
        st.lastT = now;
        return dt > 0 ? st.hashes / dt : 0;
      };
      return st;
    }
  };
})();
