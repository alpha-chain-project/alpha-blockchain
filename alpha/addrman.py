"""Addrman — Sybil-resistant peer address manager.

A flat set of gossip-learned addresses is eclipse-attack bait: an
attacker who controls one peer can flood `addr` messages with
thousands of entries, most sharing a single IP prefix, and eventually
fill the dial list so honest peers are never reached.

This manager groups addresses by network prefix (IPv4 /16, IPv6 /48)
with a per-group cap, samples *distinct groups* when picking dial
targets, tracks per-address feeler-probe failures, and evicts the
largest group when the table is full. Selection therefore always
spreads across prefixes — the attacker needs Sybil nodes on many
/different/ prefixes, which is exactly the cost eclipse attacks
exist to impose.
"""

import ipaddress
import random
import time


def group_key(ip: str) -> str:
    """Eclipse-resistance bucket: /16 for IPv4, /48 for IPv6."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "x:" + ip
    if addr.version == 4:
        return f"4:{addr.packed[0]}.{addr.packed[1]}"
    return "6:" + addr.packed[:6].hex()


def is_public_ip(ip: str) -> bool:
    """True for globally routable addresses only.

    Gossip-learned addrs pointing at loopback/RFC1918/link-local/
    multicast space are either useless or an SSRF-style dial vector —
    drop them. LAN peers are discovered via UDP broadcast instead.
    """
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return (addr.is_global and not addr.is_multicast
            and not addr.is_unspecified)


class AddrManager:
    """Prefix-bucketed, feeler-aware address table.

    Layout: ``{group_key: {(ip, port): [last_seen, fail_count]}}``.
    """

    MAX_ADDRS = 4096          # total entries across all groups
    MAX_PER_GROUP = 32        # per /16 or /48 — flood ceiling
    FEELER_FAIL_LIMIT = 2     # failed probes before eviction

    def __init__(self):
        self._groups: dict = {}
        self._total = 0

    # -- mutation ---------------------------------------------------------
    def add(self, ip: str, port: int, ts: int | None = None) -> bool:
        """Insert or refresh an address. Returns True if newly added."""
        if not (0 < int(port) < 65536):
            return False
        g = group_key(ip)
        bucket = self._groups.get(g)
        key = (ip, port)
        now = int(ts if ts is not None else time.time())
        if bucket is None:
            bucket = self._groups[g] = {}
        if key in bucket:
            bucket[key][0] = max(bucket[key][0], now)
            return False
        if len(bucket) >= self.MAX_PER_GROUP:
            # group is saturated — evict its stalest entry, not ours
            victim = min(bucket, key=lambda k: bucket[k][0])
            del bucket[victim]
            self._total -= 1
        bucket[key] = [now, 0]
        self._total += 1
        # global cap: repeatedly drain the largest group — the fairest
        # cheap eviction and it punishes prefix floods hardest
        while self._total > self.MAX_ADDRS:
            big = max(self._groups, key=lambda gk: len(self._groups[gk]))
            victim = random.choice(list(self._groups[big]))
            del self._groups[big][victim]
            self._total -= 1
            if not self._groups[big]:
                del self._groups[big]
        return True

    def note_feeler(self, ip: str, port: int, ok: bool) -> bool:
        """Record a feeler probe result. Returns False if evicted."""
        bucket = self._groups.get(group_key(ip))
        if not bucket or (ip, port) not in bucket:
            return False
        entry = bucket[(ip, port)]
        if ok:
            entry[0] = int(time.time())
            entry[1] = 0
            return True
        entry[1] += 1
        if entry[1] >= self.FEELER_FAIL_LIMIT:
            del bucket[(ip, port)]
            self._total -= 1
            if not bucket:
                del self._groups[group_key(ip)]
            return False
        return True

    def drop(self, ip: str, port: int) -> None:
        bucket = self._groups.get(group_key(ip))
        if bucket and (ip, port) in bucket:
            del bucket[(ip, port)]
            self._total -= 1
            if not bucket:
                del self._groups[group_key(ip)]

    # -- queries ----------------------------------------------------------
    def __len__(self) -> int:
        return self._total

    def groups(self) -> int:
        return len(self._groups)

    def select(self, count: int, exclude_ips=frozenset()) -> list:
        """Pick up to `count` addresses across *distinct* prefixes.

        Round-robins over shuffled groups — one entry per group per
        pass — so a single-prefix flood can contribute at most one
        dial target per round instead of dominating the list.
        """
        buckets = [b for b in self._groups.values() if b]
        random.shuffle(buckets)
        out, seen_ips = [], set()
        while len(out) < count:
            progressed = False
            for bucket in buckets:
                if len(out) >= count:
                    break
                cands = [(ip, port) for (ip, port), e in bucket.items()
                         if ip not in exclude_ips
                         and e[1] < self.FEELER_FAIL_LIMIT
                         and ip not in seen_ips]
                if not cands:
                    continue
                k = random.choice(cands)
                out.append(k)
                seen_ips.add(k[0])
                progressed = True
            if not progressed:
                break
        return out

    def feeler_candidates(self, count: int, exclude_ips=frozenset()) -> list:
        """Random reachable-check candidates (not yet connected)."""
        flat = [(ip, port)
                for bucket in self._groups.values()
                for (ip, port), e in bucket.items()
                if ip not in exclude_ips
                and e[1] < self.FEELER_FAIL_LIMIT]
        random.shuffle(flat)
        return flat[:count]

    def __contains__(self, key) -> bool:
        ip, port = key
        bucket = self._groups.get(group_key(ip))
        return bool(bucket and (ip, port) in bucket)
