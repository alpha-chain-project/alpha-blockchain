"""GPU proof-of-work must match the CPU consensus digest."""

import unittest

from alpha.block import pow_digest
from alpha.constants import POW_V2_MIN_VERSION


class TestOpenCLPow(unittest.TestCase):
    def test_gpu_digest_matches_cpu_when_a_gpu_is_present(self):
        from alpha.opencl_pow import try_open_gpu
        gpu, err = try_open_gpu()
        if gpu is None:
            self.skipTest(f"no verified OpenCL GPU: {err}")
        try:
            prefix = bytes(range(76))
            start = 123456
            digests = gpu.hash_many(prefix, start, 16, POW_V2_MIN_VERSION)
            for i, got in enumerate(digests):
                hdr = prefix + (start + i).to_bytes(4, "little")
                self.assertEqual(got, pow_digest(hdr, POW_V2_MIN_VERSION))
        finally:
            gpu.close()


if __name__ == "__main__":
    unittest.main()
