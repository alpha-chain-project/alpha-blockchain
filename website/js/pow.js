/* PoW-v2 helper: FIPS 202 SHA3-256.
   Consensus hash is sha3_256(sha256d(header)) when the header version
   is >= 0x40000000. This file is loaded by the browser worker via
   importScripts and has no dependencies. */
var AlphaPow = (function () {
  "use strict";

  var MASK = (1n << 64n) - 1n;
  var V2 = 0x40000000;
  var RC = [
    0x0000000000000001n, 0x0000000000008082n, 0x800000000000808an,
    0x8000000080008000n, 0x000000000000808bn, 0x0000000080000001n,
    0x8000000080008081n, 0x8000000000008009n, 0x000000000000008an,
    0x0000000000000088n, 0x0000000080008009n, 0x000000008000000an,
    0x000000008000808bn, 0x800000000000008bn, 0x8000000000008089n,
    0x8000000000008003n, 0x8000000000008002n, 0x8000000000000080n,
    0x000000000000800an, 0x800000008000000an, 0x8000000080008081n,
    0x8000000000008080n, 0x0000000080000001n, 0x8000000080008008n
  ];
  var ROT = [
    1, 3, 6, 10, 15, 21, 28, 36, 45, 55, 2, 14,
    27, 41, 56, 8, 25, 43, 62, 18, 39, 61, 20, 44
  ];

  function rotl64(x, n) {
    return ((x << BigInt(n)) | (x >> BigInt(64 - n))) & MASK;
  }

  function keccakF(s) {
    var x, y, i, t, round;
    for (round = 0; round < 24; round++) {
      var C0 = s[0] ^ s[5] ^ s[10] ^ s[15] ^ s[20];
      var C1 = s[1] ^ s[6] ^ s[11] ^ s[16] ^ s[21];
      var C2 = s[2] ^ s[7] ^ s[12] ^ s[17] ^ s[22];
      var C3 = s[3] ^ s[8] ^ s[13] ^ s[18] ^ s[23];
      var C4 = s[4] ^ s[9] ^ s[14] ^ s[19] ^ s[24];
      var D0 = C4 ^ rotl64(C1, 1);
      var D1 = C0 ^ rotl64(C2, 1);
      var D2 = C1 ^ rotl64(C3, 1);
      var D3 = C2 ^ rotl64(C4, 1);
      var D4 = C3 ^ rotl64(C0, 1);
      s[0] ^= D0; s[5] ^= D0; s[10] ^= D0; s[15] ^= D0; s[20] ^= D0;
      s[1] ^= D1; s[6] ^= D1; s[11] ^= D1; s[16] ^= D1; s[21] ^= D1;
      s[2] ^= D2; s[7] ^= D2; s[12] ^= D2; s[17] ^= D2; s[22] ^= D2;
      s[3] ^= D3; s[8] ^= D3; s[13] ^= D3; s[18] ^= D3; s[23] ^= D3;
      s[4] ^= D4; s[9] ^= D4; s[14] ^= D4; s[19] ^= D4; s[24] ^= D4;

      x = 1; y = 0;
      var current = s[1];
      for (t = 0; t < 24; t++) {
        var X = y;
        var Y = (2 * x + 3 * y) % 5;
        var idx = X + 5 * Y;
        var tmp = s[idx];
        s[idx] = rotl64(current, ROT[t]);
        current = tmp;
        x = X;
        y = Y;
      }

      for (y = 0; y < 5; y++) {
        var b = y * 5;
        var r0 = s[b], r1 = s[b + 1], r2 = s[b + 2], r3 = s[b + 3], r4 = s[b + 4];
        s[b]     = (r0 ^ ((~r1) & r2)) & MASK;
        s[b + 1] = (r1 ^ ((~r2) & r3)) & MASK;
        s[b + 2] = (r2 ^ ((~r3) & r4)) & MASK;
        s[b + 3] = (r3 ^ ((~r4) & r0)) & MASK;
        s[b + 4] = (r4 ^ ((~r0) & r1)) & MASK;
      }
      s[0] = (s[0] ^ RC[round]) & MASK;
    }
  }

  function xorRate(s, bytes, off) {
    var dv = new DataView(bytes.buffer, bytes.byteOffset + off, 136);
    for (var i = 0; i < 17; i++) s[i] ^= dv.getBigUint64(i * 8, true);
  }

  function sha3_256(input) {
    var rate = 136;
    var s = [
      0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n,
      0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n, 0n
    ];
    var off = 0;
    while (off + rate <= input.length) {
      xorRate(s, input, off);
      keccakF(s);
      off += rate;
    }
    var block = new Uint8Array(rate);
    if (off < input.length) block.set(input.subarray(off));
    block[input.length - off] ^= 0x06;
    block[rate - 1] ^= 0x80;
    xorRate(s, block, 0);
    keccakF(s);
    var out = new Uint8Array(32);
    var ov = new DataView(out.buffer);
    for (var i = 0; i < 4; i++) ov.setBigUint64(i * 8, s[i], true);
    return out;
  }

  function hex(bytes) {
    var h = "";
    for (var i = 0; i < bytes.length; i++) h += ("0" + bytes[i].toString(16)).slice(-2);
    return h;
  }

  function selfTest() {
    var empty = hex(sha3_256(new Uint8Array(0)));
    if (empty !== "a7ffc6f8bf1ed76651c14756a061d662f580ff4de43b49fa82d80a4b80f8434a")
      return false;
    var abc = hex(sha3_256(new Uint8Array([0x61, 0x62, 0x63])));
    return abc === "3a985da74fe225b2045c172d6bd390bd855f086e3e9d525b46bfe24511431532";
  }

  return { sha3_256: sha3_256, selfTest: selfTest, V2: V2 };
})();
