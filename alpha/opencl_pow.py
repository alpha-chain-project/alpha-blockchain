"""OpenCL proof-of-work for Alpha.

The digest is the same function the node checks:
  v1: sha256d(header)
  v2: sha3_256(sha256d(header))
A GPU result is used only after it matches the CPU digest.
"""

from __future__ import annotations

import ctypes
import os
import sys

from .block import pow_digest
from .constants import POW_V2_MIN_VERSION

CL_SUCCESS = 0
CL_DEVICE_TYPE_GPU = 1 << 2
CL_DEVICE_NAME = 0x102B
CL_DEVICE_MAX_COMPUTE_UNITS = 0x1002
CL_PROGRAM_BUILD_LOG = 0x1183
CL_CONTEXT_PLATFORM = 0x1084
CL_MEM_READ_ONLY = 1 << 2
CL_MEM_WRITE_ONLY = 1 << 1
CL_MEM_READ_WRITE = 1 << 0
CL_TRUE = 1
CL_FALSE = 0

KERNEL_SRC = r"""
#pragma OPENCL EXTENSION cl_khr_byte_addressable_store : enable

inline uint rotr(uint x, uint n) { return rotate(x, 32u - n); }

inline uint load_be(const uchar *p) {
    return ((uint)p[0] << 24) | ((uint)p[1] << 16) | ((uint)p[2] << 8) | (uint)p[3];
}

inline void store_be(uchar *p, uint v) {
    p[0] = (uchar)(v >> 24);
    p[1] = (uchar)(v >> 16);
    p[2] = (uchar)(v >> 8);
    p[3] = (uchar)v;
}

__constant uint K[64] = {
    0x428a2f98u,0x71374491u,0xb5c0fbcfu,0xe9b5dba5u,0x3956c25bu,0x59f111f1u,0x923f82a4u,0xab1c5ed5u,
    0xd807aa98u,0x12835b01u,0x243185beu,0x550c7dc3u,0x72be5d74u,0x80deb1feu,0x9bdc06a7u,0xc19bf174u,
    0xe49b69c1u,0xefbe4786u,0x0fc19dc6u,0x240ca1ccu,0x2de92c6fu,0x4a7484aau,0x5cb0a9dcu,0x76f988dau,
    0x983e5152u,0xa831c66du,0xb00327c8u,0xbf597fc7u,0xc6e00bf3u,0xd5a79147u,0x06ca6351u,0x14292967u,
    0x27b70a85u,0x2e1b2138u,0x4d2c6dfcu,0x53380d13u,0x650a7354u,0x766a0abbu,0x81c2c92eu,0x92722c85u,
    0xa2bfe8a1u,0xa81a664bu,0xc24b8b70u,0xc76c51a3u,0xd192e819u,0xd6990624u,0xf40e3585u,0x106aa070u,
    0x19a4c116u,0x1e376c08u,0x2748774cu,0x34b0bcb5u,0x391c0cb3u,0x4ed8aa4au,0x5b9cca4fu,0x682e6ff3u,
    0x748f82eeu,0x78a5636fu,0x84c87814u,0x8cc70208u,0x90befffau,0xa4506cebu,0xbef9a3f7u,0xc67178f2u
};

inline void sha256_compress(uint *h, uint *w) {
    uint a=h[0], b=h[1], c=h[2], d=h[3], e=h[4], f=h[5], g=h[6], hh=h[7];
    for (int i = 0; i < 64; i++) {
        uint ww;
        if (i < 16) {
            ww = w[i];
        } else {
            uint s0 = rotr(w[(i+1)&15], 7) ^ rotr(w[(i+1)&15], 18) ^ (w[(i+1)&15] >> 3);
            uint s1 = rotr(w[(i+14)&15], 17) ^ rotr(w[(i+14)&15], 19) ^ (w[(i+14)&15] >> 10);
            ww = w[i&15] + s0 + w[(i+9)&15] + s1;
            w[i&15] = ww;
        }
        uint S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        uint ch = (e & f) ^ ((~e) & g);
        uint t1 = hh + S1 + ch + K[i] + ww;
        uint S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        uint maj = (a & b) ^ (a & c) ^ (b & c);
        uint t2 = S0 + maj;
        hh = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    h[0]+=a; h[1]+=b; h[2]+=c; h[3]+=d; h[4]+=e; h[5]+=f; h[6]+=g; h[7]+=hh;
}

inline void sha256_80(const uchar *hdr, uchar *out) {
    uint h[8] = {
        0x6a09e667u,0xbb67ae85u,0x3c6ef372u,0xa54ff53au,
        0x510e527fu,0x9b05688cu,0x1f83d9abu,0x5be0cd19u
    };
    uint w[16];
    for (int i = 0; i < 16; i++) w[i] = load_be(hdr + i*4);
    sha256_compress(h, w);
    for (int i = 0; i < 4; i++) w[i] = load_be(hdr + 64 + i*4);
    w[4] = 0x80000000u;
    for (int i = 5; i < 15; i++) w[i] = 0;
    w[15] = 640u;
    sha256_compress(h, w);
    for (int i = 0; i < 8; i++) store_be(out + i*4, h[i]);
}

inline void sha256_32(const uchar *msg, uchar *out) {
    uint h[8] = {
        0x6a09e667u,0xbb67ae85u,0x3c6ef372u,0xa54ff53au,
        0x510e527fu,0x9b05688cu,0x1f83d9abu,0x5be0cd19u
    };
    uint w[16];
    for (int i = 0; i < 8; i++) w[i] = load_be(msg + i*4);
    w[8] = 0x80000000u;
    for (int i = 9; i < 15; i++) w[i] = 0;
    w[15] = 256u;
    sha256_compress(h, w);
    for (int i = 0; i < 8; i++) store_be(out + i*4, h[i]);
}

inline ulong rotl64(ulong x, uint n) {
    return n ? ((x << n) | (x >> (64u - n))) : x;
}

inline void keccakf(ulong *st) {
    const ulong RC[24] = {
        0x0000000000000001UL,0x0000000000008082UL,0x800000000000808aUL,0x8000000080008000UL,
        0x000000000000808bUL,0x0000000080000001UL,0x8000000080008081UL,0x8000000000008009UL,
        0x000000000000008aUL,0x0000000000000088UL,0x0000000080008009UL,0x000000008000000aUL,
        0x000000008000808bUL,0x800000000000008bUL,0x8000000000008089UL,0x8000000000008003UL,
        0x8000000000008002UL,0x8000000000000080UL,0x000000000000800aUL,0x800000008000000aUL,
        0x8000000080008081UL,0x8000000000008080UL,0x0000000080000001UL,0x8000000080008008UL
    };
    const int RHO[24] = {
        1,3,6,10,15,21,28,36,45,55,2,14,27,41,56,8,25,43,62,18,39,61,20,44
    };
    const int PI[24] = {
        10,7,11,17,18,3,5,16,8,21,24,4,15,23,19,13,12,2,20,14,22,9,6,1
    };
    for (int round = 0; round < 24; round++) {
        ulong c[5], d[5], b[25];
        for (int x = 0; x < 5; x++)
            c[x] = st[x] ^ st[x+5] ^ st[x+10] ^ st[x+15] ^ st[x+20];
        for (int x = 0; x < 5; x++)
            d[x] = c[(x+4)%5] ^ rotl64(c[(x+1)%5], 1);
        for (int i = 0; i < 25; i++) st[i] ^= d[i%5];
        ulong cur = st[1];
        for (int i = 0; i < 24; i++) {
            int j = PI[i];
            ulong tmp = st[j];
            st[j] = rotl64(cur, (uint)RHO[i]);
            cur = tmp;
        }
        for (int y = 0; y < 5; y++) {
            for (int x = 0; x < 5; x++) b[x] = st[y*5 + x];
            for (int x = 0; x < 5; x++)
                st[y*5 + x] = b[x] ^ ((~b[(x+1)%5]) & b[(x+2)%5]);
        }
        st[0] ^= RC[round];
    }
}

inline void sha3_256_32(const uchar *msg, uchar *out) {
    ulong st[25];
    for (int i = 0; i < 25; i++) st[i] = 0;
    for (int i = 0; i < 32; i++) {
        int lane = i / 8;
        int shift = (i % 8) * 8;
        st[lane] |= ((ulong)msg[i]) << shift;
    }
    st[4] ^= 0x06UL << 0;          /* byte 32, SHA3 domain */
    st[16] ^= 0x80UL << 56;        /* byte 135 */
    keccakf(st);
    for (int i = 0; i < 32; i++) {
        int lane = i / 8;
        int shift = (i % 8) * 8;
        out[i] = (uchar)(st[lane] >> shift);
    }
}

inline void pow_hash(__global const uchar *prefix, uint nonce, int v2, uchar *out) {
    uchar hdr[80];
    for (int i = 0; i < 76; i++) hdr[i] = prefix[i];
    hdr[76] = (uchar)(nonce);
    hdr[77] = (uchar)(nonce >> 8);
    hdr[78] = (uchar)(nonce >> 16);
    hdr[79] = (uchar)(nonce >> 24);
    uchar mid[32];
    sha256_80(hdr, mid);
    if (v2) {
        uchar inner[32];
        sha256_32(mid, inner);
        sha3_256_32(inner, out);
    } else {
        sha256_32(mid, out);
    }
}

inline int meets_target(const uchar *digest, uint t0, uint t1, uint t2, uint t3,
                        uint t4, uint t5, uint t6, uint t7) {
    uint d[8];
    for (int i = 0; i < 8; i++) {
        d[i] = (uint)digest[i*4] | ((uint)digest[i*4+1] << 8)
             | ((uint)digest[i*4+2] << 16) | ((uint)digest[i*4+3] << 24);
    }
    uint t[8] = {t0,t1,t2,t3,t4,t5,t6,t7};
    for (int i = 7; i >= 0; i--) {
        if (d[i] < t[i]) return 1;
        if (d[i] > t[i]) return 0;
    }
    return 1;
}

__kernel void alpha_hash(__global const uchar *prefix, uint start_nonce, int v2,
                         __global uchar *digests) {
    uint gid = get_global_id(0);
    uchar out[32];
    pow_hash(prefix, start_nonce + gid, v2, out);
    for (int i = 0; i < 32; i++) digests[gid*32 + i] = out[i];
}

__kernel void alpha_mine(__global const uchar *prefix, int v2,
                         uint t0, uint t1, uint t2, uint t3,
                         uint t4, uint t5, uint t6, uint t7,
                         uint start_nonce,
                         __global uint *found) {
    uint gid = get_global_id(0);
    uint nonce = start_nonce + gid;
    uchar out[32];
    pow_hash(prefix, nonce, v2, out);
    if (meets_target(out, t0, t1, t2, t3, t4, t5, t6, t7)) {
        if (atomic_cmpxchg(found, 0u, 1u) == 0u)
            found[1] = nonce;
    }
}
"""


def _load_lib():
    if sys.platform == "win32":
        names = ["OpenCL.dll"]
    elif sys.platform == "darwin":
        names = ["/System/Library/Frameworks/OpenCL.framework/OpenCL"]
    else:
        names = ["libOpenCL.so.1", "libOpenCL.so"]
    last = None
    for name in names:
        try:
            return ctypes.CDLL(name)
        except OSError as e:
            last = e
    raise OSError(f"OpenCL library not found: {last}")


def _bind(lib):
    lib.clGetPlatformIDs.argtypes = [
        ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_uint)]
    lib.clGetPlatformInfo.argtypes = [
        ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t)]
    lib.clGetDeviceIDs.argtypes = [
        ctypes.c_void_p, ctypes.c_ulonglong, ctypes.c_uint,
        ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint)]
    lib.clGetDeviceInfo.argtypes = [
        ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t)]
    lib.clCreateContext.restype = ctypes.c_void_p
    lib.clCreateContext.argtypes = [
        ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    lib.clCreateCommandQueue.restype = ctypes.c_void_p
    lib.clCreateCommandQueue.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulonglong,
        ctypes.POINTER(ctypes.c_int)]
    lib.clCreateProgramWithSource.restype = ctypes.c_void_p
    lib.clCreateProgramWithSource.argtypes = [
        ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_char_p),
        ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_int)]
    lib.clBuildProgram.argtypes = [
        ctypes.c_void_p, ctypes.c_uint, ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p]
    lib.clGetProgramBuildInfo.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
        ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)]
    lib.clCreateKernel.restype = ctypes.c_void_p
    lib.clCreateKernel.argtypes = [
        ctypes.c_void_p, ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
    lib.clCreateBuffer.restype = ctypes.c_void_p
    lib.clCreateBuffer.argtypes = [
        ctypes.c_void_p, ctypes.c_ulonglong, ctypes.c_size_t, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_int)]
    lib.clSetKernelArg.argtypes = [
        ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    lib.clEnqueueWriteBuffer.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
        ctypes.c_size_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
        ctypes.c_void_p]
    lib.clEnqueueReadBuffer.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
        ctypes.c_size_t, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
        ctypes.c_void_p]
    lib.clEnqueueNDRangeKernel.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t),
        ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    lib.clFinish.argtypes = [ctypes.c_void_p]
    lib.clReleaseMemObject.argtypes = [ctypes.c_void_p]
    lib.clReleaseKernel.argtypes = [ctypes.c_void_p]
    lib.clReleaseProgram.argtypes = [ctypes.c_void_p]
    lib.clReleaseCommandQueue.argtypes = [ctypes.c_void_p]
    lib.clReleaseContext.argtypes = [ctypes.c_void_p]


class OpenCLPow:
    def __init__(self):
        self.lib = _load_lib()
        _bind(self.lib)
        self.device, self.name, self.compute_units = self._pick_gpu()
        self.ctx = None
        self.queue = None
        self.program = None
        self.k_hash = None
        self.k_mine = None
        self._prefix = None
        self._found = None
        self._build()

    def _pick_gpu(self):
        nplat = ctypes.c_uint()
        if self.lib.clGetPlatformIDs(0, None, ctypes.byref(nplat)) != CL_SUCCESS:
            raise RuntimeError("no OpenCL platform")
        plats = (ctypes.c_void_p * nplat.value)()
        self.lib.clGetPlatformIDs(nplat.value, plats, None)
        for plat in plats:
            nd = ctypes.c_uint()
            err = self.lib.clGetDeviceIDs(
                plat, CL_DEVICE_TYPE_GPU, 0, None, ctypes.byref(nd))
            if err != CL_SUCCESS or nd.value == 0:
                continue
            devs = (ctypes.c_void_p * nd.value)()
            self.lib.clGetDeviceIDs(
                plat, CL_DEVICE_TYPE_GPU, nd.value, devs, None)
            dev = devs[0]
            name = ctypes.create_string_buffer(256)
            self.lib.clGetDeviceInfo(dev, CL_DEVICE_NAME, 256, name, None)
            units = ctypes.c_uint()
            self.lib.clGetDeviceInfo(
                dev, CL_DEVICE_MAX_COMPUTE_UNITS, 4, ctypes.byref(units), None)
            return dev, name.value.decode(errors="replace"), int(units.value)
        raise RuntimeError("no OpenCL GPU")

    def _build(self):
        err = ctypes.c_int()
        devs = (ctypes.c_void_p * 1)(self.device)
        self.ctx = self.lib.clCreateContext(
            None, 1, devs, None, None, ctypes.byref(err))
        if err.value != CL_SUCCESS or not self.ctx:
            raise RuntimeError(f"clCreateContext failed ({err.value})")
        self.queue = self.lib.clCreateCommandQueue(
            self.ctx, self.device, 0, ctypes.byref(err))
        if err.value != CL_SUCCESS or not self.queue:
            raise RuntimeError(f"clCreateCommandQueue failed ({err.value})")
        src = KERNEL_SRC.encode("utf-8")
        src_buf = ctypes.c_char_p(src)
        lengths = (ctypes.c_size_t * 1)(len(src))
        self.program = self.lib.clCreateProgramWithSource(
            self.ctx, 1, ctypes.byref(src_buf), lengths, ctypes.byref(err))
        if err.value != CL_SUCCESS or not self.program:
            raise RuntimeError(f"clCreateProgramWithSource failed ({err.value})")
        build = self.lib.clBuildProgram(
            self.program, 1, devs, b"-cl-std=CL1.2", None, None)
        if build != CL_SUCCESS:
            log_len = ctypes.c_size_t()
            self.lib.clGetProgramBuildInfo(
                self.program, self.device, CL_PROGRAM_BUILD_LOG,
                0, None, ctypes.byref(log_len))
            log = ctypes.create_string_buffer(log_len.value or 1)
            self.lib.clGetProgramBuildInfo(
                self.program, self.device, CL_PROGRAM_BUILD_LOG,
                log_len.value, log, None)
            raise RuntimeError("OpenCL build failed: " + log.value.decode(
                errors="replace")[:800])
        self.k_hash = self.lib.clCreateKernel(
            self.program, b"alpha_hash", ctypes.byref(err))
        self.k_mine = self.lib.clCreateKernel(
            self.program, b"alpha_mine", ctypes.byref(err))
        if not self.k_hash or not self.k_mine:
            raise RuntimeError("OpenCL kernel missing")
        self._prefix = self.lib.clCreateBuffer(
            self.ctx, CL_MEM_READ_ONLY, 76, None, ctypes.byref(err))
        self._found = self.lib.clCreateBuffer(
            self.ctx, CL_MEM_READ_WRITE, 8, None, ctypes.byref(err))

    def _set_arg(self, kernel, index, ctype, value):
        obj = ctype(value)
        err = self.lib.clSetKernelArg(
            kernel, index, ctypes.sizeof(obj), ctypes.byref(obj))
        if err != CL_SUCCESS:
            raise RuntimeError(f"clSetKernelArg {index} failed ({err})")

    def _write_prefix(self, prefix: bytes):
        if len(prefix) != 76:
            raise ValueError("header prefix must be 76 bytes")
        buf = (ctypes.c_ubyte * 76).from_buffer_copy(prefix)
        err = self.lib.clEnqueueWriteBuffer(
            self.queue, self._prefix, CL_TRUE, 0, 76, buf, 0, None, None)
        if err != CL_SUCCESS:
            raise RuntimeError(f"prefix write failed ({err})")

    def hash_many(self, prefix: bytes, start_nonce: int, count: int,
                  version: int) -> list[bytes]:
        self._write_prefix(prefix)
        out_buf = self.lib.clCreateBuffer(
            self.ctx, CL_MEM_WRITE_ONLY, count * 32, None, None)
        v2 = 1 if version >= POW_V2_MIN_VERSION else 0
        self._set_arg(self.k_hash, 0, ctypes.c_void_p, self._prefix)
        self._set_arg(self.k_hash, 1, ctypes.c_uint, start_nonce & 0xFFFFFFFF)
        self._set_arg(self.k_hash, 2, ctypes.c_int, v2)
        self._set_arg(self.k_hash, 3, ctypes.c_void_p, out_buf)
        gsize = (ctypes.c_size_t * 1)(count)
        err = self.lib.clEnqueueNDRangeKernel(
            self.queue, self.k_hash, 1, None, gsize, None, 0, None, None)
        if err != CL_SUCCESS:
            self.lib.clReleaseMemObject(out_buf)
            raise RuntimeError(f"hash kernel failed ({err})")
        raw = (ctypes.c_ubyte * (count * 32))()
        err = self.lib.clEnqueueReadBuffer(
            self.queue, out_buf, CL_TRUE, 0, count * 32, raw, 0, None, None)
        self.lib.clReleaseMemObject(out_buf)
        if err != CL_SUCCESS:
            raise RuntimeError(f"digest read failed ({err})")
        blob = bytes(raw)
        return [blob[i * 32:(i + 1) * 32] for i in range(count)]

    def mine_batch(self, prefix: bytes, start_nonce: int, count: int,
                   target: int, version: int):
        """Hash `count` nonces. Return (hashes_done, found_nonce_or_None)."""
        self._write_prefix(prefix)
        zero = (ctypes.c_uint * 2)(0, 0)
        err = self.lib.clEnqueueWriteBuffer(
            self.queue, self._found, CL_TRUE, 0, 8, zero, 0, None, None)
        if err != CL_SUCCESS:
            raise RuntimeError(f"found reset failed ({err})")
        words = [(target >> (32 * i)) & 0xFFFFFFFF for i in range(8)]
        v2 = 1 if version >= POW_V2_MIN_VERSION else 0
        self._set_arg(self.k_mine, 0, ctypes.c_void_p, self._prefix)
        self._set_arg(self.k_mine, 1, ctypes.c_int, v2)
        for i, word in enumerate(words):
            self._set_arg(self.k_mine, 2 + i, ctypes.c_uint, word)
        self._set_arg(self.k_mine, 10, ctypes.c_uint, start_nonce & 0xFFFFFFFF)
        self._set_arg(self.k_mine, 11, ctypes.c_void_p, self._found)
        gsize = (ctypes.c_size_t * 1)(count)
        err = self.lib.clEnqueueNDRangeKernel(
            self.queue, self.k_mine, 1, None, gsize, None, 0, None, None)
        if err != CL_SUCCESS:
            raise RuntimeError(f"mine kernel failed ({err})")
        got = (ctypes.c_uint * 2)()
        err = self.lib.clEnqueueReadBuffer(
            self.queue, self._found, CL_TRUE, 0, 8, got, 0, None, None)
        if err != CL_SUCCESS:
            raise RuntimeError(f"found read failed ({err})")
        if got[0]:
            return count, int(got[1])
        return count, None

    def close(self):
        for obj, fn in (
            (self._found, self.lib.clReleaseMemObject),
            (self._prefix, self.lib.clReleaseMemObject),
            (self.k_mine, self.lib.clReleaseKernel),
            (self.k_hash, self.lib.clReleaseKernel),
            (self.program, self.lib.clReleaseProgram),
            (self.queue, self.lib.clReleaseCommandQueue),
            (self.ctx, self.lib.clReleaseContext),
        ):
            if obj:
                fn(obj)
        self._found = self._prefix = self.k_mine = self.k_hash = None
        self.program = self.queue = self.ctx = None


def verify_gpu(gpu: OpenCLPow, samples: int = 64) -> None:
    """Raise if any GPU digest differs from the CPU consensus digest."""
    prefix = os.urandom(76)
    version = POW_V2_MIN_VERSION
    start = 0xA5A50000
    digests = gpu.hash_many(prefix, start, samples, version)
    for i, got in enumerate(digests):
        hdr = prefix + ((start + i) & 0xFFFFFFFF).to_bytes(4, "little")
        expect = pow_digest(hdr, version)
        if got != expect:
            raise RuntimeError(
                f"GPU digest mismatch at nonce {start + i}: "
                f"gpu={got.hex()} cpu={expect.hex()}")
    # v1 path as well, a smaller sample
    digests = gpu.hash_many(prefix, start, 8, 1)
    for i, got in enumerate(digests):
        hdr = prefix + ((start + i) & 0xFFFFFFFF).to_bytes(4, "little")
        if got != pow_digest(hdr, 1):
            raise RuntimeError("GPU v1 digest mismatch")


def try_open_gpu():
    """Return a verified OpenCLPow, or (None, reason)."""
    gpu = None
    try:
        gpu = OpenCLPow()
        verify_gpu(gpu)
        return gpu, None
    except Exception as e:
        if gpu is not None:
            try:
                gpu.close()
            except Exception:
                pass
        return None, str(e)
