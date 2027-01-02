"""Consensus constants and chain parameters.

Values are identical to Bitcoin unless noted. Everything that differs is
network identity only (name, magic bytes, ports, genesis message) -- the
money supply, schedule and rules are the same.
"""

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Monetary units
# ---------------------------------------------------------------------------
# The base unit of Alpha is the "alphasat" (like Bitcoin's satoshi).
# 1 ALPHA = 100,000,000 alphasats.
COIN = 100_000_000

# Upper bound for any single amount check. The real total supply ends up
# slightly below this (20,999,999.9769 coins) because of integer halving.
MAX_MONEY = 21_000_000 * COIN

# ---------------------------------------------------------------------------
# Issuance schedule (identical to Bitcoin) -- used by REGTEST only
# ---------------------------------------------------------------------------
INITIAL_SUBSIDY = 50 * COIN          # 50 coins per block at genesis
HALVING_INTERVAL = 210_000           # halve block subsidy every 210,000 blocks
MAX_HALVINGS = 64                    # subsidy becomes 0 after enough shifts

# ---------------------------------------------------------------------------
# ALPHA emission schedule (approved tokenomics, see EMISSION_SCHEDULE.md)
# 10 ALPHA subsidy, 120 s blocks, halvings every 1,051,200 blocks, hard
# truncation at height 10,334,400 -> exactly 21,000,000 ALPHA, zero dust.
# Difficulty retargets every 720 blocks (24 h at 120 s spacing).
# ---------------------------------------------------------------------------
ALPHA_INITIAL_SUBSIDY = 10 * COIN
ALPHA_HALVING_INTERVAL = 1_051_200
ALPHA_LAST_ISSUANCE_HEIGHT = 10_334_400
ALPHA_POW_TARGET_SPACING = 120
ALPHA_POW_TARGET_TIMESPAN = 86_400   # 720 blocks * 120 s

# ---------------------------------------------------------------------------
# Proof of work (identical to Bitcoin)
# ---------------------------------------------------------------------------
POW_TARGET_SPACING = 10 * 60                     # 10 minutes between blocks
POW_TARGET_TIMESPAN = 14 * 24 * 60 * 60          # 2-week retarget window
POW_INTERVAL = POW_TARGET_TIMESPAN // POW_TARGET_SPACING  # 2016 blocks
POW_MAX_ADJUST = 4                               # clamp retarget to [x/4, 4x]

# Compact "bits" encoding of the maximum allowed target (difficulty 1).
# Bitcoin mainnet value: 0x1d00ffff.
POW_LIMIT_BITS = 0x1D00FFFF

# ---------------------------------------------------------------------------
# Block / transaction limits (identical to Bitcoin)
# ---------------------------------------------------------------------------
MAX_BLOCK_WEIGHT = 4_000_000         # segwit weight limit (BIP141)
MAX_BLOCK_BASE_SIZE = 1_000_000      # pre-segwit 1 MB limit
MAX_BLOCK_SIGOPS_COST = 80_000       # weighted sigop limit per block
MAX_TX_WEIGHT = 400_000              # mempool standardness; consensus
                                     # still accepts any tx that fits in a block
COINBASE_MATURITY = 100              # blocks a coinbase output must mature
MAX_TX_IN_SEQUENCE = 0xFFFFFFFF
SEQUENCE_FINAL = 0xFFFFFFFF
SEQUENCE_LOCKTIME_DISABLE_FLAG = 1 << 31   # nSequence bit: opt out of CSV
SEQUENCE_LOCKTIME_TYPE_FLAG = 1 << 22      # nSequence bit: time vs height
SEQUENCE_LOCKTIME_MASK = 0x0000FFFF
SEQUENCE_LOCKTIME_GRANULARITY = 9          # time locks in 512s granularity
LOCKTIME_THRESHOLD = 500_000_000     # nLockTime < this => block height
LOCKTIME_MEDIAN_TIME_PAST = 0
MAX_FUTURE_BLOCK_TIME = 2 * 60 * 60  # reject blocks >2h ahead of our clock
MEDIAN_TIME_SPAN = 11                # blocks used for median-time-past
COINBASE_SCRIPT_MIN = 2              # coinbase scriptSig size bounds
COINBASE_SCRIPT_MAX = 100
BIP34_ENABLED_HEIGHT = 1             # height-in-coinbase enforced from block 1
DERSIG_ENFORCED = True               # BIP66 strict-DER from genesis
NULLDUMMY_ENFORCED = True            # BIP147 from genesis
WITNESS_ENABLED = True               # segwit rules from genesis

# Coinbase marker inputs
COINBASE_PREV_HASH = b"\x00" * 32
COINBASE_PREV_VOUT = 0xFFFFFFFF

# Version-bits / tx versions
TX_VERSION = 2
BLOCK_VERSION = 0x60000000           # 0x20000000 versionbits-top +
                                     # 0x40000000 PoW-v2 (SHA3 margin) flag
POW_V2_MIN_VERSION = 0x40000000      # blocks with version >= this use
                                     # sha3_256(sha256d(header)) as PoW hash


# ---------------------------------------------------------------------------
# Network parameters
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ChainParams:
    name: str
    pow_limit_bits: int
    pow_target_spacing: int
    pow_target_timespan: int
    halving_interval: int
    initial_subsidy: int
    coinbase_maturity: int
    base58_pubkey_address: int   # version byte for P2PKH addresses
    base58_script_address: int   # version byte for P2SH addresses
    base58_secret_key: int       # WIF private-key prefix
    bech32_hrp: str              # segwit address human-readable prefix
    network_magic: int           # P2P message magic bytes
    default_port: int
    genesis_message: bytes
    genesis_timestamp: int
    seed_nodes: tuple = ()       # public seed nodes for auto-connect
    checkpoints: dict | None = None   # {height: blockhash-hex} — young-chain
                                    # reorg protection (like early Bitcoin's
                                    # -checkpoint option); nodes reject any
                                    # block or reorg that conflicts.
    last_issuance_height: int = 0     # subsidy = 0 at/after this height
                                    # (0 = no truncation; used to make the
                                    # emission schedule sum to exactly 21M)
    # -- PoS finality layer (alpha/pos.py) ------------------------------------
    pos_enabled: bool = False         # master switch (mainnet stays off
                                    # until Phase 6b/15 audit)
    pos_checkpoint_interval: int = 0  # attest every N blocks (0 = off)
    pos_min_bond: int = 0             # minimum bond sats for eligibility
    pos_finality_window: int = 0      # votes accepted this many blocks deep
    pos_unbonding_delay: int = 0      # stake exitable within N blocks
                                    # doesn't count toward voting weight
    # -- PoS reward split (consensus-enforced when pool spk is set) ---------
    validator_pool_spk: bytes | None = None
        # scriptPubKey that MUST receive the validator share of every
        # coinbase. None = disabled (miner keeps 100% — pre-PoS behavior).
        # MUST differ from any miner payout script or enforcement is
        # vacuous. Set only when the pool spend path is defined.
    pos_pool_activation_height: int = 0
        # First height at which the coinbase must pay validator_pool_spk.
        # 0 = from genesis (testnet/regtest). A live chain sets this
        # above the current tip so older blocks stay valid.
    pos_subsidy_share_bps: int = 500   # 5% of block subsidy -> pool
    pos_fee_share_bps: int = 2000      # 20% of tx fees -> pool
    pos_delegator_share_bps: int = 0   # of rewards earned by DELEGATED
                                    # bond weight, this share goes to
                                    # delegators pro-rata (rest = operator
                                    # commission). 0 = delegators earn 0.
    # -- Light-client reward pool (mobile app heartbeat rewards) -------------
    light_pool_spk: bytes | None = None
        # scriptPubKey that MUST receive the light-client share of every
        # coinbase subsidy. None = disabled.
    light_pool_activation_height: int = 0
        # First height at which the coinbase must pay light_pool_spk.
        # Set above the current tip so older blocks stay valid.
    light_pool_share_bps: int = 100    # 1% of block SUBSIDY -> light pool
                                    # (fees are not shared)
    # Six-month miner-coin lock (alpha/minerlock.py). 0 keeps the rule off
    # so existing chains and tests stay unchanged until an activation
    # height is set. end height 0 means the lock stays on until removed.
    miner_lock_activation_height: int = 0
    miner_lock_end_height: int = 0
    miner_lock_blocks: int = 131_400
    pos_committee_size: int = 0        # 0 = all eligible validators vote;
                                    # N > 0 = deterministic committee of N
                                    # (sha256(pubkey || parent hash))
    pow_no_retargeting: bool = False   # REGTEST only: keep pow_limit_bits
                                    # forever (like Bitcoin regtest) —
                                    # otherwise simulated blocks ratchet
                                    # difficulty up 4x per interval and
                                    # long test chains become unmineable
    pow_v2_height: int = 0            # height at which PoW-v2 (version >=
                                    # POW_V2_MIN_VERSION) becomes mandatory;
                                    # 0 = never mandatory (v1 stays valid)
    pos_require_pq: bool = False      # reject classical (ECDSA-only)
                                    # attestations — validators MUST bind
                                    # an ML-DSA key via OP_REGISTER_PQ and
                                    # vote with hybrid signatures
    # one-time difficulty resets: tuple of (height, target_num,
    # target_den) triples. At each listed height the next block's target
    # becomes prev_target * num // den, clamped to the pow_limit in
    # effect at that height (num>den = easier/fast era, num<den =
    # harder/slow era). Historical entries must remain so old blocks
    # keep validating.
    pow_resets: tuple = ()
    # height-aware retarget-spacing schedule: the FIRST entry whose
    # below_height exceeds the block height supplies pow_target_spacing
    # for the retarget interval; if none matches, pow_target_spacing
    # itself is used. Needed because block time changed on a live chain
    # — every historical era must validate under the rule it was mined
    # with. Entries are permanent.
    pow_spacing_schedule: tuple = ()
    # permanent record of pow_limit_bits changes: ((from_height, bits),
    # ...). The effective limit for a block at height h is the bits of
    # the latest entry with from_height <= h, else pow_limit_bits.
    # Entries must NEVER be removed — blocks mined under an easier limit
    # would fail validation if the limit were raised back. To end a
    # fast-difficulty era, append a new entry restoring the old bits.
    pow_limit_schedule: tuple = ()

    @property
    def pow_interval(self) -> int:
        return self.pow_target_timespan // self.pow_target_spacing

    @property
    def subsidy_halving_interval(self) -> int:
        return self.halving_interval


# ---------------------------------------------------------------------------
# MAINNET -- ALPHA emission schedule (see EMISSION_SCHEDULE.md)
# NOTE: changing economics changes the genesis block; stale checkpoints
# from the pre-tokenomics chain are cleared and must be re-issued by the
# network operators before relying on checkpoint-based reorg protection.
# ---------------------------------------------------------------------------
MAINNET = ChainParams(
    name="main",
    pow_limit_bits=0x1E0FFFFF,                       # CPU-friendly launch diff
                                                   # (~2^20 avg hashes; Bitcoin's
                                                   # own pow limit is 0x1D00FFFF)
    pow_target_spacing=ALPHA_POW_TARGET_SPACING,  # 120 s — fast-issuance
                                    # era over; retarget normalizes
                                    # difficulty back automatically
    pow_resets=((5276, 24, 1),        # historical: target ×24
                (5733, 3, 1),          # historical: target ×3 (hit
                                    # pow_limit floor)
                (6200, 4, 1),          # historical: target ×4 with
                                    # raised pow_limit below
                (202118, 1, 124),      # REVERT: target ÷124 -> ~120 s
                                    # blocks on VPS-only hashrate
                (202120, 8, 1),         # correction: target ×8 (diff ~4)
                                    # — ÷124 overshot, observed ~20 min
                                    # blocks; retarget fine-tunes after
                (213600, 24, 1)),      # 5 s era: target ×24 -> diff ÷24
                                    # so VPS hashrate sustains ~5 s blocks
    pow_limit_schedule=((6200, 0x1E3FFFFC),  # ~4x easier limit during
                        (202118, 0x1E0FFFFF)),  # restores original limit
                                    # from revert height onward
    pow_spacing_schedule=((5274, 120),   # original era: interval 720 —
                        (202118, 1),    # 1s era: interval 86400 (the 5s
                                    # era never reached a retarget, so
                                    # spacing=1 rule reproduces it);
                        (213600, 120),  # 120 s era continues to 213599
                        (10**9, 5)),    # >=213600: 5 s blocks, retarget
                                    # interval = 86400//5 = 17280
    pow_target_timespan=ALPHA_POW_TARGET_TIMESPAN,   # retarget every 720 blocks (~24 h at 120 s)
    halving_interval=ALPHA_HALVING_INTERVAL,         # 1,051,200 blocks
    initial_subsidy=ALPHA_INITIAL_SUBSIDY,           # 10 ALPHA
    last_issuance_height=ALPHA_LAST_ISSUANCE_HEIGHT, # exact 21M cap
    coinbase_maturity=COINBASE_MATURITY,             # 100
    base58_pubkey_address=0x00,                      # addresses start with '1' (same as BTC)
    base58_script_address=0x05,                      # P2SH addresses start with '3'
    base58_secret_key=0x80,                          # WIF '5'/'K'/'L' prefix
    bech32_hrp="alpha",                              # segwit addresses: alpha1...
    network_magic=0xD9B4BEF9,                        # own magic (same length/layout as BTC)
    default_port=8333,                               # same port as Bitcoin
    genesis_message=(
        b"The Times 03/Jan/2009 Chancellor on brink of second bailout for banks"
    ),
    genesis_timestamp=1231006505,                    # same as Bitcoin genesis
    seed_nodes=("68.178.163.58", "seed.alphacoin.network",
                "seed2.alphacoin.network"),  # DNS seeds + GoDaddy VPS (AWS joins via outbound mesh)
    checkpoints=None,   # cleared: pre-tokenomics chain checkpoints are stale
    pos_enabled=True,   # PoS enabled on mainnet (owner decision — testnet-proven code)
    pos_checkpoint_interval=720,       # ~24 h at 120 s blocks (proposed)
    pos_min_bond=100 * 100_000_000,    # 100 ALPHA proposed minimum bond
    pos_finality_window=10000,
    pos_unbonding_delay=100,
    pos_delegator_share_bps=8000,       # 80% of delegated-weight rewards
                                        # to delegators, 20% operator fee
    pow_v2_height=1,                    # PoW-v2 mandatory from block 1
                                        # (fresh chain — no legacy blocks)
    pos_require_pq=True,                # mainnet: PQ attestations only
    # P2PKH pool. Spend key is gitignored mainnet_pool.key (not in git).
    # Claims co-sign with that key. Activation is a checkpoint height
    # above the Dec 2026 tip (~203k) so every earlier coinbase stays valid.
    # 292 * 720 = 210240. Upgrade miner + both seeds before this height.
    validator_pool_spk=bytes.fromhex(
        "76a914e301653720c1bf5668f4105a2a6aba6708fde42688ac"),
    pos_pool_activation_height=210240,
    # Light-client reward pool (mobile app). P2WPKH of the dedicated pool
    # wallet alpha1qd5j3ahu282czery4c4dxtzumn794v6dm8q29qu — 1% of subsidy
    # (~0.1 ALPHA/block, ~72/day) split equally among eligible devices by
    # alpha/poolpayout.py. Activation is a few hours past the deploy tip
    # so every mining node is upgraded before the rule activates — an
    # old-code block after activation would be rejected by new nodes.
    light_pool_spk=bytes.fromhex(
        "00146d251edf8a3ab02c8c95c55a658b9b9f8b5669bb"),
    light_pool_activation_height=218400,
    miner_lock_activation_height=212950,
)

# ---------------------------------------------------------------------------
# PRIVATE — founder chain. Identical economics/PoS rules to MAINNET but a
# distinct network_magic + genesis => a fully separate chain the previous
# network can never merge into (P2P handshake rejects foreign magic).
# Runs localhost-first; going public later = add seed_nodes + open 8333.
# ---------------------------------------------------------------------------
PRIVATE = ChainParams(
    name="private",
    pow_limit_bits=0x1E0FFFFF,
    pow_target_spacing=ALPHA_POW_TARGET_SPACING,
    pow_target_timespan=ALPHA_POW_TARGET_TIMESPAN,
    halving_interval=ALPHA_HALVING_INTERVAL,
    initial_subsidy=ALPHA_INITIAL_SUBSIDY,
    last_issuance_height=ALPHA_LAST_ISSUANCE_HEIGHT,
    coinbase_maturity=COINBASE_MATURITY,
    base58_pubkey_address=0x00,
    base58_script_address=0x05,
    base58_secret_key=0x80,
    bech32_hrp="alpha",
    network_magic=0x51A70C01,                        # unique — old chain can't peer
    default_port=8333,
    genesis_message=b"Alpha Blockchain genesis - founder chain",
    genesis_timestamp=1760000000,
    seed_nodes=(),                                  # no seeds until public launch
    checkpoints=None,
    pos_enabled=True,
    pos_checkpoint_interval=720,
    pos_min_bond=100 * 100_000_000,
    pos_finality_window=10000,
    pos_unbonding_delay=100,
    pos_delegator_share_bps=8000,
    pow_v2_height=10000,                # ~4 days of headroom past the
                                        # PoW-v2 code deployment point
                                        # (tip was ~8650 at upgrade time)
)

# ---------------------------------------------------------------------------
# REGTEST -- easy-difficulty local test chain (like bitcoin -regtest)
# Halving interval follows Bitcoin Core regtest (150 blocks) so the full
# supply schedule can be exercised; economics per block remain identical.
# ---------------------------------------------------------------------------
REGTEST = ChainParams(
    name="regtest",
    pow_limit_bits=0x207FFFFF,                       # trivial PoW (regtest pow limit)
    pow_target_spacing=POW_TARGET_SPACING,
    pow_target_timespan=POW_TARGET_TIMESPAN,
    halving_interval=150,                            # like Bitcoin Core regtest
    initial_subsidy=INITIAL_SUBSIDY,
    coinbase_maturity=COINBASE_MATURITY,
    base58_pubkey_address=0x6F,                      # 'm'/'n' like Bitcoin testnet
    base58_script_address=0xC4,                      # '2'
    base58_secret_key=0xEF,                          # '9'/'c' WIF
    bech32_hrp="alphart",
    network_magic=0xDAB5BFFA,                        # like Bitcoin regtest magic
    default_port=18444,
    genesis_message=b"Alpha Blockchain regtest genesis",
    genesis_timestamp=1296688602,                    # Bitcoin regtest genesis time
    pos_enabled=True,                  # exercise PoS finality in tests
    pos_checkpoint_interval=10,        # fast checkpoints for regtest
    pos_min_bond=1,                    # 1 sat — regtest permissive
    pos_finality_window=200,
    pos_unbonding_delay=5,
    pow_no_retargeting=True,             # trivial PoW stays trivial
    # regtest mirrors testnet's validator pool so reward accounting and
    # OP_CLAIM payouts are exercisable in tests (same demo pool key).
    validator_pool_spk=bytes.fromhex(
        "76a9143537200797b77e65c588e3645f562b51dad9ab4788ac"),
    pos_delegator_share_bps=8000,
)

# ---------------------------------------------------------------------------
# TESTNET -- mirrors MAINNET launch params; CPU-friendly PoW limit so
# community miners see ~2 min blocks (0x1D00FFFF would pin diff at 1.0
# and give ~45+ min blocks on 2-core CPU — unusable for public testing)
TESTNET = ChainParams(
    name="test",
    pow_limit_bits=0x1E0FFFFF,
    pow_target_spacing=ALPHA_POW_TARGET_SPACING,
    pow_target_timespan=ALPHA_POW_TARGET_TIMESPAN,
    halving_interval=ALPHA_HALVING_INTERVAL,
    initial_subsidy=ALPHA_INITIAL_SUBSIDY,
    last_issuance_height=ALPHA_LAST_ISSUANCE_HEIGHT,
    coinbase_maturity=COINBASE_MATURITY,
    base58_pubkey_address=0x6F,
    base58_script_address=0xC4,
    base58_secret_key=0xEF,
    bech32_hrp="alphat",
    network_magic=0x0709110B,
    default_port=18333,
    genesis_message=b"Alpha Blockchain testnet genesis",
    genesis_timestamp=1296688602,
    pos_enabled=True,                  # testnet mirrors intended PoS rules
    pos_checkpoint_interval=100,
    pos_min_bond=100 * 100_000_000,    # 100 ALPHA proposed minimum bond
    pos_finality_window=2000,
    pos_unbonding_delay=100,           # ~3.3 h at 120 s blocks
    # validator reward pool: 5% subsidy + 20% fees must pay this script.
    # Key lives in gitignored testnet_pool.key (testnet-only, rotate
    # before mainnet; mainnet pool spk decided at launch).
    validator_pool_spk=bytes.fromhex(
        "76a9143537200797b77e65c588e3645f562b51dad9ab4788ac"),
    pos_delegator_share_bps=8000,
    pow_v2_height=1,                    # fresh chain — PoW-v2 from block 1
    pos_require_pq=True,                # testnet mirrors mainnet: PQ only
)

NETWORKS = {"main": MAINNET, "test": TESTNET, "regtest": REGTEST,
            "private": PRIVATE}
