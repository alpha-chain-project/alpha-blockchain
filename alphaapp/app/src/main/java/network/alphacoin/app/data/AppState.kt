package network.alphacoin.app.data

import android.content.Context
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch
import network.alphacoin.app.crypto.Hd
import network.alphacoin.app.crypto.Hybrid
import network.alphacoin.app.crypto.Pos
import network.alphacoin.app.crypto.Tx
import network.alphacoin.app.net.AlphaApi
import network.alphacoin.app.net.MarketApi
import org.json.JSONObject

/** Shared app state — wallet, network stats, market data. */
class AppState(context: Context) {
    val appContext = context.applicationContext
    val api = AlphaApi()
    val market = MarketApi()
    val store = WalletStore(context)

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    sealed class WalletState {
        object Loading : WalletState()
        object Empty : WalletState()
        data class PendingBackup(val mnemonic: String, val legacyAddr: String,
                                 val hybridAddr: String, val keys: Hd.WalletKeys) : WalletState()
        data class Ready(val mnemonic: String, val legacyAddr: String, val hybridAddr: String,
                         val keys: Hd.WalletKeys) : WalletState()
        data class Error(val msg: String) : WalletState()
    }

    private val _wallet = MutableStateFlow<WalletState>(WalletState.Loading)
    val wallet: StateFlow<WalletState> = _wallet

    private val _stats = MutableStateFlow<JSONObject?>(null)
    val stats: StateFlow<JSONObject?> = _stats

    private val _balance = MutableStateFlow(0.0)
    val balance: StateFlow<Double> = _balance

    private val _hybridBalance = MutableStateFlow(0.0)
    val hybridBalance: StateFlow<Double> = _hybridBalance

    private val _utxos = MutableStateFlow<List<Tx.Utxo>>(emptyList())
    val utxos: StateFlow<List<Tx.Utxo>> = _utxos

    private val _tip = MutableStateFlow(0)
    val tip: StateFlow<Int> = _tip

    private val _lightStatus = MutableStateFlow<JSONObject?>(null)
    val lightStatus: StateFlow<JSONObject?> = _lightStatus

    private var lightJob: kotlinx.coroutines.Job? = null
    private var lastBeatAt = 0L

    init {
        Hd.init(context)
        restore()
        refreshStats()
        // start the light-node heartbeat loop whenever a wallet is ready
        // and the user has enabled it
        scope.launch {
            wallet.collect { w ->
                if (w is WalletState.Ready && store.lightEnabled()) startLightLoop()
            }
        }
    }

    // ---------- light-client reward pool ----------

    fun setLightNodeEnabled(on: Boolean) {
        store.setLightEnabled(on)
        if (on) {
            startLightLoop()
            scheduleLightWorker()
        } else {
            lightJob?.cancel(); lightJob = null
            cancelLightWorker()
            _lightStatus.value = null
        }
    }

    fun lightNodeEnabled(): Boolean = store.lightEnabled()

    /** One heartbeat round: register (idempotent), beat, answer any
     *  pending challenge, refresh status. Shared by the foreground loop
     *  and the WorkManager periodic worker. */
    suspend fun lightBeatOnce() {
        val w = _wallet.value as? WalletState.Ready ?: return
        try { api.lightRegister(store.deviceId(), w.keys.addr) } catch (_: Exception) {}
        try {
            val r = api.lightBeat(store.deviceId())
            val ch = r.optJSONObject("challenge")
            if (ch != null) {
                val h = ch.optInt("height", 0)
                if (h > 0) {
                    val b = api.block(h.toString())
                    val hash = b.optString("hash", "")
                    if (hash.isNotEmpty()) {
                        api.lightAnswer(store.deviceId(), ch.optString("id", ""), hash)
                    }
                }
            }
            _lightStatus.value = api.lightStatus(store.deviceId())
        } catch (_: Exception) {}
    }

    private fun startLightLoop() {
        if (lightJob?.isActive == true) return
        lightJob = scope.launch {
            while (true) {
                lightBeatOnce()
                kotlinx.coroutines.delay(60_000)
            }
        }
    }

    private fun scheduleLightWorker() {
        val req = androidx.work.PeriodicWorkRequestBuilder<
            network.alphacoin.app.worker.LightHeartbeatWorker>(15, java.util.concurrent.TimeUnit.MINUTES)
            .setConstraints(
                androidx.work.Constraints.Builder()
                    .setRequiredNetworkType(androidx.work.NetworkType.CONNECTED)
                    .build()
            )
            .build()
        androidx.work.WorkManager.getInstance(appContext)
            .enqueueUniquePeriodicWork(
                "alpha_light_heartbeat",
                androidx.work.ExistingPeriodicWorkPolicy.UPDATE,
                req,
            )
    }

    private fun cancelLightWorker() {
        androidx.work.WorkManager.getInstance(appContext)
            .cancelUniqueWork("alpha_light_heartbeat")
    }

    fun restore() {
        val mn = store.loadMnemonic()
        if (mn == null) {
            _wallet.value = WalletState.Empty
            return
        }
        scope.launch(Dispatchers.Default) {
            try {
                val keys = Hd.walletFromMnemonic(mn, "", appContext)
                store.saveAddresses(keys.addr, keys.hybrid)
                _wallet.value = WalletState.Ready(mn, keys.addr, keys.hybrid, keys)
                refreshBalance()
            } catch (e: Exception) {
                _wallet.value = WalletState.Error(e.message ?: "wallet load failed")
            }
        }
    }

    fun createWallet(mnemonic: String? = null, onCreated: ((String) -> Unit)? = null) {
        scope.launch(Dispatchers.Default) {
            try {
                val mn = mnemonic ?: Hd.newMnemonic()
                val keys = Hd.walletFromMnemonic(mn, "", appContext)
                // not persisted until the user confirms the backup
                _wallet.value = WalletState.PendingBackup(mn, keys.addr, keys.hybrid, keys)
                onCreated?.invoke(mn)
            } catch (e: Exception) {
                _wallet.value = WalletState.Error(e.message ?: "create failed")
            }
        }
    }

    /** Called after the user confirms they saved the recovery phrase. */
    fun confirmBackup() {
        val p = _wallet.value as? WalletState.PendingBackup ?: return
        store.saveMnemonic(p.mnemonic)
        store.saveAddresses(p.legacyAddr, p.hybridAddr)
        _wallet.value = WalletState.Ready(p.mnemonic, p.legacyAddr, p.hybridAddr, p.keys)
        refreshBalance()
    }

    fun importWallet(phrase: String) {
        scope.launch(Dispatchers.Default) {
            try {
                val keys = Hd.walletFromMnemonic(phrase, "", appContext)
                store.saveMnemonic(keys.mnemonic)
                store.saveAddresses(keys.addr, keys.hybrid)
                _wallet.value = WalletState.Ready(keys.mnemonic, keys.addr, keys.hybrid, keys)
                refreshBalance()
            } catch (e: Exception) {
                _wallet.value = WalletState.Error(e.message ?: "import failed")
            }
        }
    }

    fun logout() {
        store.clear()
        _wallet.value = WalletState.Empty
        _balance.value = 0.0
        _hybridBalance.value = 0.0
        _utxos.value = emptyList()
    }

    fun refreshStats() {
        scope.launch {
            try {
                val s = api.stats()
                _stats.value = s
                _tip.value = s.optInt("height", s.optInt("blocks", 0))
            } catch (_: Exception) {}
        }
    }

    fun refreshBalance() {
        val w = _wallet.value as? WalletState.Ready ?: return
        scope.launch {
            try {
                val addrs = listOf(w.legacyAddr, w.hybridAddr)
                val bal = api.balances(addrs)
                _balance.value = bal.optJSONObject(w.legacyAddr)?.optDouble("balance", 0.0) ?: 0.0
                _hybridBalance.value = bal.optJSONObject(w.hybridAddr)?.optDouble("balance", 0.0) ?: 0.0
                // UTXOs for sending — merge legacy + hybrid address scans
                val list = mutableListOf<Tx.Utxo>()
                for (a in addrs) {
                    try {
                        val resp = api.address(a)
                        val arr = resp.optJSONArray("utxos")
                        if (arr != null) {
                            for (i in 0 until arr.length()) {
                                val u = arr.getJSONObject(i)
                                list.add(Tx.Utxo(
                                    txid = u.optString("txid"),
                                    vout = u.optInt("vout"),
                                    amount = u.optDouble("amount", 0.0),
                                    height = u.optInt("height", 0),
                                    coinbase = u.optBoolean("coinbase", false),
                                    scriptPubKey = u.optString("scriptPubKey", ""),
                                ))
                            }
                        }
                    } catch (_: Exception) {}
                }
                _utxos.value = list
            } catch (_: Exception) {}
        }
    }

    /** Try spend paths in order: hybrid (quantum) → segwit → legacy p2pkh.
     *  First path that covers the amount wins. */
    fun send(destAddr: String, amountAlpha: Double, onDone: (Boolean, String) -> Unit) {
        val w = _wallet.value as? WalletState.Ready ?: run {
            onDone(false, "no wallet"); return
        }
        scope.launch {
            try {
                val sats = Math.round(amountAlpha * 1e8)
                val destSpk = Tx.destSpkFor(destAddr)
                val utxos = _utxos.value
                val tip = _tip.value
                val hkeys = Hybrid.Keys(
                    taprootPriv = w.keys.taprootPriv,
                    taprootPub = w.keys.taprootPub,
                    pqSeed = w.keys.pqSeed,
                    pqPk = w.keys.pqPk,
                    hybrid = w.hybridAddr,
                )
                val raws = mutableListOf<String>()
                var lastErr: Exception? = null
                // 1) hybrid quantum-address coins
                try {
                    raws.addAll(Tx.buildHybridSends(utxos, hkeys, destSpk, sats, tip))
                } catch (e: Exception) { lastErr = e }
                // 2) segwit alpha1 coins + unlocked non-quantum miner locks
                if (raws.isEmpty()) {
                    try {
                        raws.addAll(Tx.buildSegwitSends(utxos, w.keys.priv, w.keys.pub, destSpk, sats, tip))
                    } catch (e: Exception) { lastErr = e }
                }
                // 3) legacy p2pkh coins (only when dest is a base58 address or p2pkh spk)
                if (raws.isEmpty()) {
                    try {
                        val destPkh = Tx.p2pkhFromBase58(destAddr.ifEmpty { "" })
                        raws.add(Tx.buildP2pkhSend(utxos, w.keys.priv, w.keys.pub, Tx.spkP2pkh(destPkh), sats))
                    } catch (e: Exception) { lastErr = e }
                }
                if (raws.isEmpty()) {
                    onDone(false, lastErr?.message ?: "insufficient funds")
                    return@launch
                }
                var ok = true
                var err = ""
                for (raw in raws) {
                    val r = api.broadcast(raw)
                    if (r.has("error")) { ok = false; err = r.optString("error", "broadcast failed") }
                }
                onDone(ok, if (ok) "sent ${raws.size} tx(s)" else err)
                refreshBalance()
            } catch (e: Exception) {
                onDone(false, e.message ?: "send failed")
            }
        }
    }

    // ---------- PoS delegation ----------

    /** List live POSBOND positions for the wallet's alpha1 address. */
    suspend fun myBonds(): JSONObject {
        val w = _wallet.value as? WalletState.Ready
            ?: throw IllegalStateException("no wallet")
        return api.posbonds(w.keys.addr)
    }

    /** Bond ALPHA to a validator (client-side POSBOND tx + broadcast).
     *  `validatorAddr` is the validator's alpha1… address; `blocks` is the
     *  CLTV unlock delay added to the current tip. */
    fun delegateStake(amountAlpha: Double, validatorAddr: String, blocks: Int,
                      onDone: (Boolean, String) -> Unit) {
        val w = _wallet.value as? WalletState.Ready ?: run {
            onDone(false, "no wallet"); return
        }
        scope.launch {
            try {
                val pj = api.pos()
                val info = pj.optJSONObject("info")
                val tip = info?.optInt("chain_height", info.optInt("height", _tip.value))
                    ?: _tip.value
                // resolve validator pkh from address, find in registry
                val vPkh = Tx.p2pkhFromAlpha(validatorAddr)
                val vPkhHex = network.alphacoin.app.crypto.Tx.hex(vPkh)
                val validators = pj.optJSONArray("validators")
                var delegatePub: ByteArray? = null
                var found = false
                var slashed = false
                if (validators != null) {
                    for (i in 0 until validators.length()) {
                        val v = validators.getJSONObject(i)
                        if (v.optString("pkh", "").equals(vPkhHex, true) ||
                            v.optString("address", "") == validatorAddr) {
                            found = true
                            slashed = v.optBoolean("slashed", false)
                            val pk = v.optString("pubkey", "")
                            if (pk.isNotEmpty()) delegatePub = Pos.validatorPubFromHex(pk)
                            break
                        }
                    }
                }
                if (!found) throw IllegalStateException("that address is not a registered validator")
                if (slashed) throw IllegalStateException("that validator is slashed — do not delegate to it")
                if (delegatePub == null) throw IllegalStateException("validator pubkey missing in registry")

                if (amountAlpha < 100) throw IllegalStateException("minimum delegation is 100 ALPHA")
                if (blocks !in 1..1_000_000) throw IllegalStateException("unlock blocks must be 1–1000000")
                val unlock = (tip + blocks).toLong()
                val sats = Math.round(amountAlpha * 1e8)
                val raw = Tx.buildPosbondTx(
                    _utxos.value, w.keys.priv, w.keys.pub, unlock, sats,
                    w.keys.pkh, delegatePub, tip)
                val r = api.broadcast(raw)
                if (r.has("error")) {
                    onDone(false, r.optString("error", "broadcast failed"))
                } else {
                    onDone(true, "delegated $amountAlpha ALPHA — unlocks at block $unlock")
                    refreshBalance()
                }
            } catch (e: Exception) {
                onDone(false, e.message ?: "delegation failed")
            }
        }
    }

    /** Withdraw matured POSBOND positions (node-side sweep, no signature). */
    fun withdrawBonds(onDone: (Boolean, String) -> Unit) {
        val w = _wallet.value as? WalletState.Ready ?: run {
            onDone(false, "no wallet"); return
        }
        scope.launch {
            try {
                val r = api.poswithdraw(w.keys.addr)
                if (r.has("error")) {
                    onDone(false, r.optString("error", "withdraw failed"))
                } else {
                    val txids = r.optJSONArray("txids")
                    val n = txids?.length() ?: 0
                    val amt = r.optDouble("withdrawn", 0.0)
                    onDone(true, if (n > 0) "withdrew %.4f ALPHA (%d tx)".format(amt, n)
                               else "no matured bond positions")
                    refreshBalance()
                }
            } catch (e: Exception) {
                onDone(false, e.message ?: "withdraw failed")
            }
        }
    }

    /** Claim accrued delegator rewards — OP_CLAIMD payload signed locally,
     *  funded by the validator pool on the node. */
    fun claimDelegated(onDone: (Boolean, String) -> Unit) {
        val w = _wallet.value as? WalletState.Ready ?: run {
            onDone(false, "no wallet"); return
        }
        scope.launch {
            try {
                val r = api.posbonds(w.keys.addr)
                val sats = r.optLong("delegator_rewards_sats", 0)
                if (sats <= 0) { onDone(false, "no staking rewards accrued yet"); return@launch }
                val payload = Tx.hex(Pos.encodeClaimd(w.keys.priv, sats, w.keys.pkh))
                val w2 = api.posclaimd(payload)
                if (w2.has("error")) {
                    onDone(false, w2.optString("error", "claim failed"))
                } else {
                    onDone(true, "claimed %.4f ALPHA".format(w2.optDouble("amount", sats / 1e8)))
                    refreshBalance()
                }
            } catch (e: Exception) {
                onDone(false, e.message ?: "claim failed")
            }
        }
    }
}
