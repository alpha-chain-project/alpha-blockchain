"""The full node: blockchain + mempool + wallet + P2P.

Handles Bitcoin's message flow:
  version/verack handshake -> headers sync (getheaders/headers)
  -> inventory relay (inv/getdata/tx/block) -> mempool.
"""

import os
import socket
import threading
import time

from . import constants, miner, net
from .txindex import TxIndex
from .pool import Pool
from .block import Block
from .blockchain import Blockchain, ChainError
from .mempool import Mempool, MempoolError
from .tokens import TokenDB
from .dex import DexDB
from .amm import AmmDB
from .identity import IdentityDB
from .web3 import Web3DB
from .ai import AiDB
from .enterprise import EntDB
from .escrow import EscrowDB
from .staking import StakeDB
from .pos import PosDB
from .market import TradeLog
from .addrman import AddrManager, is_public_ip
from .utils import mask_endpoint
from .transaction import Transaction
from .wallet import Wallet


class Node:
    def __init__(self, params=None, data_dir: str | None = None,
                 port: int | None = None, listen: bool = True,
                 proxy: tuple | None = None, onion: bool = False,
                 tor_control: tuple | None = None):
        self.params = params or constants.MAINNET
        self.port = port or self.params.default_port
        self.data_dir = data_dir
        self.proxy = proxy                    # SOCKS5 (host, port) for outbound
        self.onion_addr = None
        if onion:
            from . import tor
            ctl = tor_control or ("127.0.0.1", tor.CONTROL_PORT)
            try:
                self.onion_addr = tor.create_onion_service(self.port, ctl)
            except Exception as e:
                raise ValueError(f"tor hidden service failed: {e}")
        if data_dir:
            os.makedirs(data_dir, exist_ok=True)
        self.start_time = int(time.time())
        # token + dex layers: index every connected/disconnected block
        self.tokens = TokenDB()
        self.dex = DexDB()
        self.amm = AmmDB()
        # market-data index: DEX fills + AMM swaps -> OHLCV/trade APIs
        self.market = TradeLog()
        self.dex.trade_log = self.market
        self.amm.trade_log = self.market
        self.identity = IdentityDB()
        self.web3 = Web3DB()
        self.ai = AiDB()
        self.enterprise = EntDB()
        self.escrow = EscrowDB()
        self.staking = StakeDB()
        self.txindex = TxIndex(self.params, data_dir)
        self.chain = Blockchain(
            self.params,
            os.path.join(data_dir, "chain") if data_dir else None,
            autoload=False)
        # PoS finality layer (validators, attestations, checkpoints)
        self.pos = PosDB(self.params, self.chain, data_dir)
        self.chain.posdb = self.pos   # enables bond-seizure consensus rule
        self.chain.finality_guard = (
            lambda fork: self.pos.is_reorg_safe(fork.height))
        self.chain.on_block_connected = (
            lambda b, e, lookup, txout_lookup=None: (
                self.identity.apply_block(b, e.height, lookup),
                self.tokens.apply_block(b, e.height, lookup, self.identity),
                self.dex.apply_block(b, e.height, self.tokens, lookup),
                self.amm.apply_block(b, e.height, self.tokens, lookup),
                self.web3.apply_block(b, e.height, lookup),
                self.ai.apply_block(b, e.height, lookup),
                self.enterprise.apply_block(b, e.height, lookup),
                self.escrow.apply_block(b, e.height, self.tokens, lookup),
                self.staking.apply_block(b, e.height, lookup),
                self.pos.apply_block(b, e.height, lookup),
                self.txindex.apply_block(b, e.height, lookup,
                                         txout_lookup)))
        self.chain.on_block_disconnected = (
            lambda e: (
                self.pos.unapply_block(e),
                self.pool.unapply_block(e.height),
                self.staking.unapply_block(e.height),
                self.escrow.unapply_block(e.height, self.tokens),
                self.enterprise.unapply_block(e.height),
                self.ai.unapply_block(e.height),
                self.web3.unapply_block(e.height),
                self.identity.unapply_block(e.height),
                self.amm.unapply_block(e.height, self.tokens),
                self.dex.unapply_block(e.height, self.tokens),
                self.tokens.unapply_block(e.height),
                self.txindex.unapply_block(e.height)))
        # Pool must exist before load: replaying a stored fork can
        # disconnect the tip, and that callback updates pool state.
        self.pool = Pool(self, data_dir)
        self.chain.load()   # replay stored blocks (fires the token hook too)
        self.mempool = Mempool(self.chain)
        wallet_path = os.path.join(data_dir, "wallet.json") if data_dir else None
        self.wallet = Wallet(self.params, wallet_path)
        self.peers: list = []
        self.peers_lock = threading.RLock()
        self.addr_pool = AddrManager()   # prefix-bucketed (eclipse-safe)
        self.banned: dict = {}               # ip -> ban-until epoch
        self._violations: dict = {}          # ip -> strike count
        self.p2p_nonce = int.from_bytes(os.urandom(8), "little")
        self._self_ips: set = set()      # addresses that answered with our nonce
        self._persistent: list = []      # explicit --connect peers to keep up
        self._pending_compact: dict = {}
        self.stopped = False
        self.server = None
        self._syncing = False
        self._seen_height = -1
        self._stuck_since = time.time()
        if listen:
            self.server = net.PeerServer(self, "0.0.0.0", self.port)
            self.server.start()
        threading.Thread(target=self._addr_maintainer, daemon=True).start()
        threading.Thread(target=self._feeler_loop, daemon=True).start()
        threading.Thread(target=self._pool_maintainer, daemon=True).start()
        threading.Thread(target=self._keepalive_loop, daemon=True).start()
        # seed the addr pool with the other public seeds. This node's own
        # address is not a peer.
        seeds = self._resolved_seeds()
        if seeds:
            own = self._own_ips()
            for host, ip, sp in seeds:
                if ip in own or host in own:
                    continue
                self.addr_pool.add(ip, sp)

    def _pool_maintainer(self):
        """Periodically pay out matured pool mining credits."""
        import time
        time.sleep(45)   # let chain load / wallet init settle first
        while not self.stopped:
            try:
                sent = self.pool.due_payouts(self.chain)
                if sent:
                    print(f"pool payout: sent {len(sent)} transaction(s)",
                          flush=True)
            except Exception as e:
                print(f"pool payout error: {e}", flush=True)
            time.sleep(60)

    MAX_OUTBOUND = 10            # outbound peer target
    MAX_INBOUND = 32             # inbound peer ceiling (eclipse cap)
    MAX_CFILTERS_PER_MSG = 1_000  # getcfilters range cap per request
    MAX_PENDING_COMPACT = 256     # in-flight compact-block assemblies
    MAX_COMPACT_TXS = 100_000     # sanity cap on reconstructed tx count

    def _learn_addr(self, ip: str, port: int) -> None:
        """Gossip-learned address: pool it, never dial immediately.

        Dialing every advertised address let one peer make us open
        unlimited outbound connections (Sybil amplification). The
        maintainer dials later, diversity-sampled and capped. Private
        IPs are dropped unless regtest (LAN discovery covers local).
        """
        if self.params.name == "regtest" or is_public_ip(ip):
            self.addr_pool.add(ip, port)

    def _addr_maintainer(self):
        """Keep outbound connections topped up — prefix-diverse picks."""
        import time
        while not self.stopped:
            time.sleep(45)
            try:
                with self.peers_lock:
                    outbound = sum(1 for p in self.peers if not p.inbound)
                    connected = {p.addr[0] for p in self.peers if p.addr}
                want = self.MAX_OUTBOUND - outbound
                if want <= 0:
                    continue
                now_t = time.time()
                banned = {ip for ip, until in self.banned.items()
                          if until > now_t}
                exclude = connected | banned | self._self_ips
                for ip, port in self.addr_pool.select(want, exclude):
                    try:
                        self.connect(ip, port)
                    except Exception:
                        pass
            except Exception:
                pass

    FEELER_INTERVAL = 300        # seconds between feeler rounds
    FEELER_TIMEOUT = 4           # bare TCP probe timeout

    def _feeler_loop(self):
        """Bitcoin-style feeler: probe addrman entries with a bare TCP
        connect — no handshake — to verify reachability. Failed probes
        count toward eviction, so stale/Sybil entries decay out.
        Skipped when routing outbound via Tor proxy."""
        import socket as _s
        import time
        time.sleep(60)             # let addrman populate first
        while not self.stopped:
            try:
                if self.proxy:
                    time.sleep(self.FEELER_INTERVAL)
                    continue
                with self.peers_lock:
                    connected = {p.addr[0] for p in self.peers if p.addr}
                for ip, port in self.addr_pool.feeler_candidates(
                        2, connected):
                    try:
                        s = _s.create_connection((ip, port),
                                                 timeout=self.FEELER_TIMEOUT)
                        s.close()
                        self.addr_pool.note_feeler(ip, port, True)
                    except OSError:
                        self.addr_pool.note_feeler(ip, port, False)
            except Exception:
                pass
            time.sleep(self.FEELER_INTERVAL)

    # ------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------
    def stop(self) -> None:
        self.stopped = True
        if self.server:
            self.server.close()
        with self.peers_lock:
            for p in self.peers:
                p.close()
        self.txindex.close()

    def connect(self, ip: str, port: int) -> bool:
        return net.connect_peer(self, ip, port,
                                proxy=self.proxy) is not None

    def register_peer(self, peer) -> None:
        with self.peers_lock:
            self.peers.append(peer)

    def on_peer_disconnect(self, peer) -> None:
        with self.peers_lock:
            if peer in self.peers:
                self.peers.remove(peer)

    def peer_snapshot(self) -> list:
        """Copy of the peer list. Callers must not hold peers_lock."""
        with self.peers_lock:
            return list(self.peers)

    def handshaken_count(self) -> int:
        return sum(1 for p in self.peer_snapshot() if p.handshake_done)

    def has_live_peer(self, host: str) -> bool:
        return any(p.alive and p.addr and p.addr[0] == host
                   for p in self.peer_snapshot())

    def _resolved_seeds(self):
        """(hostname, ip, port) for each configured seed that resolves."""
        default_port = getattr(self.params, "default_port", None) or 8333
        out = []
        for s in getattr(self.params, "seed_nodes", ()) or ():
            parts = str(s).rsplit(":", 1)
            host = parts[0]
            try:
                port = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else default_port
            except ValueError:
                port = default_port
            try:
                ip = socket.gethostbyname(host)
            except OSError:
                continue
            out.append((host, ip, port))
        return out

    def _own_ips(self) -> set:
        """Addresses that are this machine, so we don't dial ourselves."""
        ips = {"127.0.0.1", "::1", "0.0.0.0"}
        ips.update(self._self_ips)
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                if info[4]:
                    ips.add(info[4][0])
        except OSError:
            pass
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.4)
            s.connect(("8.8.8.8", 80))
            ips.add(s.getsockname()[0])
            s.close()
        except OSError:
            pass
        return ips

    def _peer_matches_endpoint(self, peer, host, ip, port) -> bool:
        """True when this socket is the live link to host/ip:port.

        Outbound dials keep the listen port. Inbound sockets arrive from
        the seed's ephemeral source port, so requiring port 8333 made a
        healthy seed look missing and redialed it on every keepalive.
        """
        if not peer.alive or not peer.addr:
            return False
        if peer.addr[0] not in (host, ip):
            return False
        if getattr(peer, "inbound", False):
            return True
        return peer.addr[1] == port

    def seed_dial_targets(self, now: float | None = None):
        """Seeds that need a new outbound connection.

        A finished handshake counts. A socket opened in the last 20s
        counts, so we don't stampede. Anything older that never finished
        version/verack does not — that dead socket used to block the
        redial and the public peer count stayed at 0.
        """
        now = time.time() if now is None else now
        own = self._own_ips()
        targets = []
        peers = self.peer_snapshot()
        for host, ip, port in self._resolved_seeds():
            if ip in own or host in own:
                continue
            if self.is_banned(ip):
                continue
            matched = [p for p in peers
                       if self._peer_matches_endpoint(p, host, ip, port)]
            if any(p.handshake_done or now - p.connected_at < 20
                   for p in matched):
                continue
            targets.append((host, ip, port))
        return targets

    def add_persistent_peer(self, host: str, port: int) -> None:
        """Remember an explicit --connect target so a dropped link is redialed."""
        try:
            ip = socket.gethostbyname(host)
        except OSError:
            ip = host
        entry = (host, ip, int(port))
        if entry not in self._persistent:
            self._persistent.append(entry)

    def ensure_seed_connections(self) -> None:
        """Keep a live connection to every other public seed.

        Redial used to run only when this node had zero finished peers.
        One stray inbound socket was enough to leave the other seed
        disconnected, and the homepage then showed 0.
        """
        if self.stopped:
            return
        targets = list(self.seed_dial_targets())
        # Explicit --connect peers (the validator on this machine, for
        # example) are not seeds, so the seed loop never brought them back
        # after the main node restarted.
        now = time.time()
        peers = self.peer_snapshot()
        for host, ip, port in self._persistent:
            matched = [p for p in peers
                       if self._peer_matches_endpoint(p, host, ip, port)]
            if any(p.handshake_done or now - p.connected_at < 20
                   for p in matched):
                continue
            if (host, ip, port) not in targets and (ip, ip, port) not in targets:
                targets.append((host, ip, port))
        for host, ip, port in targets:
            for p in self.peer_snapshot():
                if (self._peer_matches_endpoint(p, host, ip, port)
                        and not p.handshake_done):
                    p.close()
            ok = self.connect(ip, port)
            print(f"connect {mask_endpoint(host)} "
                  f"({mask_endpoint(ip)}:{port}): "
                  f"{'ok' if ok else 'failed'}", flush=True)

    PEER_SILENCE_SECS = 75

    def drop_silent_peers(self, now: float | None = None) -> int:
        """Close peers that stopped answering after the internet dropped.

        A dead socket can stay marked alive, and that used to block the
        seed redial. Silence means no message and no pong.
        """
        now = time.time() if now is None else now
        peers = self.peer_snapshot()
        # While catching up, a peer that goes quiet mid-batch is usually
        # still alive (busy serving or on a slow link). Dropping it at 75s
        # restarted the download over and over — that is what parked nodes
        # at one height for tens of minutes.
        height = self.chain.height
        behind = any(p.handshake_done
                     and int(getattr(p, "best_height", 0) or 0) > height + 6
                     for p in peers)
        silence = self.PEER_SILENCE_SECS * (3 if behind else 1)
        dropped = 0
        for p in peers:
            if not p.alive or not p.handshake_done:
                continue
            last = max(getattr(p, "last_recv", 0) or 0,
                       getattr(p, "last_pong", 0) or 0,
                       getattr(p, "connected_at", 0) or 0)
            if now - last > silence:
                print(f"peer silent for {int(now - last)}s — dropping "
                      f"so the node can reconnect", flush=True)
                p.close()
                dropped += 1
        return dropped

    def _keepalive_loop(self) -> None:
        """Ping peers, drop silent links, and redial seeds.

        When the PC loses internet the old sockets can look connected.
        This loop closes those links and dials the seeds again as soon
        as the network is back. With zero peers it retries every 5s.
        """
        time.sleep(15)
        while not self.stopped:
            try:
                self.sweep_stale_handshakes()
                self.drop_silent_peers()
                for p in self.peer_snapshot():
                    if p.alive and p.handshake_done:
                        p.send("ping", os.urandom(8))
                self.ensure_seed_connections()
                self._repair_sync_if_stalled()
            except Exception:
                pass
            time.sleep(5 if self.handshaken_count() == 0 else 15)

    SYNC_STALL_SECS = 120

    def _repair_sync_if_stalled(self) -> None:
        """Re-kick headers sync when block download stalls mid-catch-up.

        A peer that drops mid-batch leaves a gap: the headers are known
        but the remaining getdata was never re-issued, so the node sat at
        one height while peers looked healthy. When the tip has not moved
        for SYNC_STALL_SECS while a peer is ahead, ask that peer for
        headers again — the headers handler re-issues getdata for every
        block still missing from the index.
        """
        height = self.chain.height
        if height != self._seen_height:
            self._seen_height = height
            self._stuck_since = time.time()
            return
        best_peer = None
        best_h = height
        for p in self.peer_snapshot():
            if not (p.alive and p.handshake_done):
                continue
            h = int(getattr(p, "best_height", 0) or 0)
            if h > best_h:
                best_h, best_peer = h, p
        if best_peer is None or best_h <= height + 6:
            return
        if time.time() - self._stuck_since < self.SYNC_STALL_SECS:
            return
        print(f"sync stalled at {height} (peer {best_h}) — "
              f"re-requesting headers", flush=True)
        self._stuck_since = time.time()
        try:
            self.request_headers(best_peer)
        except Exception:
            pass

    def sweep_stale_handshakes(self, timeout: float = 60.0) -> None:
        """Drop sockets that never finished version/verack.

        Those half-open connections used to count as peers, so the
        seed redial never ran and the public stats stayed at 0.
        """
        now_t = time.time()
        stale = [p for p in self.peer_snapshot()
                 if (not p.handshake_done
                     and now_t - p.connected_at > timeout)]
        for p in stale:
            p.close()

    # -- peer banning / abuse -------------------------------------------------
    BAN_SECONDS = 600
    BAN_STRIKES = 3

    def is_banned(self, ip: str) -> bool:
        until = self.banned.get(ip, 0)
        if until and until <= time.time():
            self.banned.pop(ip, None)
            return False
        return bool(until)

    def peer_violation(self, peer, reason: str) -> None:
        """Record a peer offense; BAN_STRIKES within the window -> ban."""
        ip = peer.addr[0] if peer.addr else ""
        if not ip:
            peer.close()
            return
        now_t = time.time()
        with self.peers_lock:
            strikes = self._violations.get(ip, [])
            strikes = [t for t in strikes if now_t - t < 3600]
            strikes.append(now_t)
            self._violations[ip] = strikes
            if len(strikes) >= self.BAN_STRIKES:
                self.banned[ip] = now_t + self.BAN_SECONDS
                self._violations.pop(ip, None)
                print(f"banned {ip} for {self.BAN_SECONDS}s "
                      f"({reason}, {len(strikes)} strikes)")
        peer.close()

    def broadcast_peers(self, command: str, payload: bytes) -> None:
        for p in self.peer_snapshot():
            p.send(command, payload)

    # ------------------------------------------------------------------
    # LAN peer discovery — nodes on the same local network find each
    # other via UDP broadcast, no internet/seed needed. UDP port 8334.
    # ------------------------------------------------------------------
    LAN_PORT = 8334

    def start_lan_discovery(self) -> None:
        """Broadcast 'ALPHA|<network>|<p2pport>' beacons on the LAN and
        auto-connect to other nodes we hear — works fully offline."""
        beacon = f"ALPHA|{self.params.name}|{self.port}".encode()

        def _discover():
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                s.bind(("", self.LAN_PORT))
            except OSError:
                s.bind(("", 0))          # port taken — listen on ephemeral
            s.settimeout(2.0)
            last_beacon = 0.0
            while getattr(self, "_lan_on", True):
                # broadcast our presence every ~30s
                if time.time() - last_beacon > 30:
                    try:
                        s.sendto(beacon, ("255.255.255.255", self.LAN_PORT))
                        last_beacon = time.time()
                    except OSError:
                        pass
                try:
                    data, addr = s.recvfrom(128)
                except socket.timeout:
                    continue
                except OSError:
                    break
                parts = data.decode(errors="ignore").split("|")
                if (len(parts) == 3 and parts[0] == "ALPHA"
                        and parts[1] == self.params.name):
                    ip, port = addr[0], int(parts[2])
                    if ip not in self._lan_known():
                        self.connect(ip, port)   # don't re-dial known peers
            s.close()

        self._lan_on = True
        threading.Thread(target=_discover, daemon=True).start()

    def _lan_known(self):
        # Peer has no `host` attr — this used to return {None} forever,
        # so every LAN beacon triggered a fresh outbound connection and
        # peers to the same node accumulated without bound.
        return {p.addr[0] for p in self.peers if p.addr}

    # ------------------------------------------------------------------
    # message dispatch
    # ------------------------------------------------------------------
    def note_peer_height(self, peer, height: int) -> None:
        """Remember the highest chain height this peer has shown us.

        The version message only reports height once, at connect time.
        Leaving that number on the dashboard made a caught-up peer look
        stuck for hours.
        """
        try:
            height = int(height)
        except (TypeError, ValueError):
            return
        if height > getattr(peer, "best_height", 0):
            peer.best_height = height

    def on_message(self, peer, command: str, payload: bytes) -> None:
        handler = getattr(self, f"_msg_{command}", None)
        if handler is None:
            return
        try:
            handler(peer, payload)
        except (ChainError, MempoolError, ValueError, KeyError, IndexError):
            peer.send("reject", net.pack_reject(command, 0x10, "invalid"))

    def _same_node_already(self, peer) -> bool:
        """True if another live socket is already the same remote process.

        One node dials every seed name, so the same machine showed up
        three or four times and the dashboard counted each socket.
        """
        nonce = (peer.peer_version or {}).get("nonce")
        if nonce is None:
            return False
        for other in self.peer_snapshot():
            if other is peer or not other.alive:
                continue
            if (other.peer_version or {}).get("nonce") == nonce:
                return True
        return False

    def _msg_version(self, peer, payload: bytes) -> None:
        peer.peer_version = net.unpack_version(payload)
        # self-connection: remote nonce equal to ours means we dialed
        # ourselves (or a reflection) — drop it
        if peer.peer_version.get("nonce") == peer.nonce:
            if peer.addr:
                self._self_ips.add(peer.addr[0])
            peer.close()
            return
        if self._same_node_already(peer):
            peer.close()
            return
        peer.best_height = int(peer.peer_version.get("start_height") or 0)
        if not peer.handshake_done:
            peer.send("verack")
            if peer.inbound:
                peer.send_version()

    def _msg_verack(self, peer, payload: bytes) -> None:
        if self._same_node_already(peer):
            peer.close()
            return
        if not peer.handshake_done:
            peer.handshake_done = True
            peer.send("sendheaders")
            peer.send("sendcmpct", net.pack_sendcmpct(announce=False))
            # headers sync once handshaken
            self.request_headers(peer)
            # Ask for the peer mempool. A transfer that arrived while this
            # node was busy otherwise stays on the other node, and miners
            # here keep building empty blocks.
            peer.send("mempool")
            if self.mempool.txs:
                peer.send_inv([(net.MSG_TX, t) for t in list(self.mempool.txs)[:5000]])

    def _msg_ping(self, peer, payload: bytes) -> None:
        peer.send("pong", payload)

    def _msg_pong(self, peer, payload: bytes) -> None:
        peer.last_pong = time.time()
        peer.last_recv = peer.last_pong

    def _msg_inv(self, peer, payload: bytes) -> None:
        want = []
        for itype, h in net.unpack_inv(payload):
            if itype in (net.MSG_BLOCK, net.MSG_WITNESS_BLOCK,
                         net.MSG_FILTERED_BLOCK):
                entry = self.chain.index.get(h)
                if entry is not None:
                    self.note_peer_height(peer, entry.height)
            if itype in (net.MSG_TX, net.MSG_WITNESS_TX):
                if h not in self.mempool.txs:
                    want.append((net.MSG_TX, h))
            elif itype in (net.MSG_BLOCK, net.MSG_WITNESS_BLOCK,
                           net.MSG_FILTERED_BLOCK):
                if h not in self.chain.index:
                    want.append((net.MSG_WITNESS_BLOCK, h))
        peer.getdata(want)

    def _msg_getdata(self, peer, payload: bytes) -> None:
        # cap items per request — an unbounded wishlist is a bandwidth DoS
        for itype, h in list(net.unpack_inv(payload))[:1024]:
            if itype in (net.MSG_TX, net.MSG_WITNESS_TX):
                entry = self.mempool.get(h)
                if entry:
                    peer.send("tx", entry.tx.serialize())
            elif itype == net.MSG_FILTERED_BLOCK and \
                    getattr(peer, "bloom", None) is not None:
                block = self.chain.get_block(h)
                if block:
                    self._send_filtered_block(peer, block)
            elif itype in (net.MSG_BLOCK, net.MSG_WITNESS_BLOCK):
                block = self.chain.get_block(h)
                if block:
                    peer.send("block", block.serialize())

    def _send_filtered_block(self, peer, block) -> None:
        """BIP37: serve only the txs matching the peer's bloom filter."""
        from .merkleproof import PartialMerkleTree
        matches = set()
        for i, tx in enumerate(block.txs):
            spk_hit = any(peer.bloom.contains(o.script_pubkey)
                          for o in tx.vout)
            sig_hit = any(peer.bloom.contains(tin.prevout.serialize())
                          for tin in tx.vin)
            if spk_hit or sig_hit or tx.is_coinbase():
                matches.add(i)
        pmt = PartialMerkleTree.build([t.txid() for t in block.txs],
                                      matches)
        peer.send("merkleblock", net.pack_merkleblock(block, pmt))
        for i in sorted(matches):
            if not block.txs[i].is_coinbase():
                peer.send("tx", block.txs[i].serialize())

    def _msg_tx(self, peer, payload: bytes) -> None:
        tx = Transaction.deserialize(payload)
        self.mempool.accept(tx)
        self.relay_tx(tx, exclude=peer)

    def _msg_block(self, peer, payload: bytes) -> None:
        block = Block.deserialize(payload)
        h = block.hash()
        try:
            entry = self.chain.add_block(block)
        except ChainError as e:
            if "orphan" in str(e):
                self.request_headers(peer)
            raise
        if entry is self.chain.tip:
            self.mempool.remove_for_block(block)
            # relay fresh blocks
            self.broadcast_inv([(net.MSG_BLOCK, h)], exclude=peer)
        self.note_peer_height(peer, entry.height)

    def _msg_getheaders(self, peer, payload: bytes) -> None:
        _, locator, stop = net.unpack_getheaders(payload)
        fork = self._locator_fork(locator)
        start = fork.height + 1 if fork else 1
        headers = []
        e_height = start
        while len(headers) < 2000:
            e = self.chain.get_block_index(e_height)
            if e is None or e.hash == stop:
                break
            headers.append(e.header)
            e_height += 1
        peer.send("headers", net.pack_headers(headers))

    def _msg_headers(self, peer, payload: bytes) -> None:
        headers = net.unpack_headers(payload)
        new = False
        want = []
        for hdr in headers:
            h = hdr.hash()
            if h in self.chain.index:
                continue
            want.append((net.MSG_WITNESS_BLOCK, h))
            new = True
        # batch requests — one getdata per header bursts past the peer
        # rate limit (200 msg/s) and gets the downloader banned mid-IBD
        for i in range(0, len(want), 500):
            peer.getdata(want[i:i + 500])
        if len(headers) == 2000 or new:
            self.request_headers(peer)
        if headers:
            entry = self.chain.index.get(headers[-1].hash())
            if entry is not None:
                self.note_peer_height(peer, entry.height)

    def _msg_getblocks(self, peer, payload: bytes) -> None:
        self._msg_getheaders(peer, payload)  # treat like getheaders

    def _msg_mempool(self, peer, payload: bytes) -> None:
        items = [(net.MSG_TX, t) for t in list(self.mempool.txs)[:50000]]
        peer.send_inv(items)

    def _msg_addr(self, peer, payload: bytes) -> None:
        for ts, services, ip, port in net.unpack_addr(payload):
            self._learn_addr(ip, port)

    def _msg_notfound(self, peer, payload: bytes) -> None:
        pass

    # -- PoS attestations ---------------------------------------------------------
    def _msg_posvote(self, peer, payload: bytes) -> None:
        """Gossiped validator attestation; relay if newly accepted."""
        res = self.pos.add_vote(payload)
        if res.get("accepted"):
            self.broadcast_peers("posvote", payload)

    def _msg_reject(self, peer, payload: bytes) -> None:
        pass

    def _msg_sendheaders(self, peer, payload: bytes) -> None:
        pass

    def _msg_addrv2(self, peer, payload: bytes) -> None:
        """BIP155 variable-length network addresses."""
        for services, ip, port, ts, netid in net.unpack_addrv2(payload):
            if netid in (net.ADDRV2_IPV4, net.ADDRV2_IPV6):
                self._learn_addr(ip, port)

    # -- bloom filters (BIP37) ---------------------------------------------------
    def _msg_filterload(self, peer, payload: bytes) -> None:
        from .utils import BytesReader
        from .filters import BloomFilter
        import struct
        r = BytesReader(payload)
        data = r.read(r.read_varint())
        peer.bloom = BloomFilter.__new__(BloomFilter)
        peer.bloom.data = bytearray(data)
        peer.bloom.n_funcs, peer.bloom.tweak = struct.unpack(
            "<II", r.read(8))
        peer.bloom.TWEAK = BloomFilter.TWEAK

    def _msg_filteradd(self, peer, payload: bytes) -> None:
        if getattr(peer, "bloom", None):
            peer.bloom.insert(payload[1:1 + payload[0]] if payload else b"")
            # actually: payload = varstr; decode
            from .utils import BytesReader
            r = BytesReader(payload)
            peer.bloom.insert(r.read(r.read_varint()))

    def _msg_filterclear(self, peer, payload: bytes) -> None:
        peer.bloom = None

    def _msg_sendcmpct(self, peer, payload: bytes) -> None:
        peer.announce, peer.cmpct_ver = net.unpack_sendcmpct(payload)
        peer.wants_cmpct = peer.announce and peer.cmpct_ver >= 2

    def _msg_getcfilters(self, peer, payload: bytes) -> None:
        """BIP157: send a compact filter for each block in the range."""
        import struct
        from .filters import block_filter
        r = net.BytesReader(payload)
        ftype, start = r.read(1)[0], struct.unpack("<I", r.read(4))[0]
        stop_hash = r.read(32)
        if ftype != 0:
            return                       # only 'basic' supported
        sent = 0
        for h in range(start, self.chain.height + 1):
            # cap filters per request — one getcfilters must not be able
            # to make us grind through the whole chain in a single msg
            if sent >= self.MAX_CFILTERS_PER_MSG:
                break
            e = self.chain.get_block_index(h)
            if e is None or e.hash == stop_hash:
                break
            block = self.chain.get_block(e.hash)
            if block is None:
                continue
            filt, _ = block_filter(
                block, int.from_bytes(e.hash[:16], "little"))
            peer.send("cfilter",
                      net.pack_cfilter(0, e.hash, filt))
            sent += 1

    # -- compact blocks (BIP152) --------------------------------------------------
    def _msg_cmpctblock(self, peer, payload: bytes) -> None:
        hdr, salt, short, prefilled = net.unpack_cmpctblock(payload)
        bh = hdr.hash()
        if bh in self.chain.index:
            return
        have = {net.siphash(0, 0, t.tx.txid()).to_bytes(8, "little")[:6]: t.tx
                for t in self.mempool.txs.values()}
        prefilled_map = dict(prefilled)
        n_tx = len(short) + len(prefilled_map)
        if n_tx > self.MAX_COMPACT_TXS:
            return                     # absurd tx count — drop the block
        txs = [None] * n_tx
        for idx, tx in prefilled_map.items():
            if idx < n_tx:
                txs[idx] = tx
        need_idx = []
        pi = 0
        for i in range(n_tx):
            if txs[i] is not None:
                continue
            sid = short[pi] if pi < len(short) else None
            pi += 1
            if sid in have:
                txs[i] = have[sid]
            else:
                need_idx.append(i)
        if need_idx:
            peer.send("getblocktxn", net.pack_getblocktxn(bh, need_idx))
            # bound in-flight compact assemblies (each holds a tx list)
            while len(self._pending_compact) >= self.MAX_PENDING_COMPACT:
                self._pending_compact.popitem()
            self._pending_compact[(bh, peer)] = (hdr, txs, need_idx)
            return
        self._submit_compact(hdr, txs)

    def _msg_blocktxn(self, peer, payload: bytes) -> None:
        from .utils import BytesReader
        r = BytesReader(payload)
        bh = r.read(32)
        n = r.read_varint()
        key = (bh, peer)
        if key not in self._pending_compact:
            return
        hdr, txs, need_idx = self._pending_compact.pop(key)
        for i in need_idx:
            txs[i] = Transaction.from_reader(r)
        # a short blocktxn leaves holes -> None entries would crash
        # add_block with AttributeError instead of a clean reject
        if any(t is None for t in txs):
            return
        self._submit_compact(hdr, txs)

    def _msg_getblocktxn(self, peer, payload: bytes) -> None:
        bh, idxs = net.unpack_getblocktxn(payload)
        block = self.chain.get_block(bh)
        if block:
            peer.send("blocktxn", net.pack_blocktxn(
                block, [i for i in idxs if i < len(block.txs)]))

    def _submit_compact(self, hdr, txs) -> None:
        self.submit_block(Block(hdr, txs))

    # ------------------------------------------------------------------
    # sync / relay helpers
    # ------------------------------------------------------------------
    def _locator_fork(self, locator: list):
        for h in locator:
            entry = self.chain.index.get(h)
            if (entry is not None and entry.height < len(self.chain.active)
                    and self.chain.active[entry.height].hash == h):
                return entry
        return self.chain.active[0] if self.chain.active else None

    def request_headers(self, peer) -> None:
        locator = self.chain.block_locator()
        peer.send("getheaders", net.pack_getheaders(net.PROTOCOL_VERSION,
                                                    locator))

    def broadcast_inv(self, items, exclude=None) -> None:
        for p in self.peer_snapshot():
            if p is not exclude and p.handshake_done:
                p.send_inv(items)

    def relay_tx(self, tx: Transaction, exclude=None) -> None:
        self.broadcast_inv([(net.MSG_TX, tx.txid())], exclude=exclude)

    def submit_tx(self, tx: Transaction) -> int:
        fee = self.mempool.accept(tx)
        self.relay_tx(tx)
        return fee

    def submit_block(self, block: Block) -> None:
        entry = self.chain.add_block(block)
        self.mempool.remove_for_block(block)
        self.broadcast_inv([(net.MSG_BLOCK, block.hash())])

    # ------------------------------------------------------------------
    # mining
    # ------------------------------------------------------------------
    def generate_block(self, payout_script: bytes, extranonce: int = 0,
                       max_tries: int | None = None) -> Block:
        block = miner.create_block_template(self.chain, self.mempool,
                                            payout_script,
                                            extranonce=extranonce)
        if not miner.mine_block(block, self.params.pow_limit_bits,
                                max_tries=max_tries,
                                extranonce_start=extranonce):
            raise ChainError("failed to find PoW")
        self.submit_block(block)
        return block

    def get_block_template(self, payout_script: bytes,
                           extranonce: int = 0,
                           reserved: bytes | None = None,
                           extra_data: bytes | None = None) -> Block:
        return miner.create_block_template(
            self.chain, self.mempool, payout_script,
            extranonce=extranonce, reserved=reserved,
            **({"extra_data": extra_data} if extra_data is not None else {}))
