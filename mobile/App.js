import "react-native-get-random-values";
import React, { useEffect, useState } from "react";
import {
  View, Text, TextInput, TouchableOpacity, ScrollView,
  StyleSheet, Alert, StatusBar, Share, ActivityIndicator, BackHandler, Platform, AppState,
  KeyboardAvoidingView,
} from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";
import * as Clipboard from "expo-clipboard";
import * as SecureStore from "expo-secure-store";
import QRCode from "react-native-qrcode-svg";
import { api } from "./src/api";
import { saveSeed, loadSeed, clearSeed } from "./src/store";
import { buildSegwitSends } from "./src/alphacrypto";
import { newMnemonic, addrToSpk } from "./src/hd";
import { hybridFromMnemonic, buildHybridSends } from "./src/pqwallet";
import {
  subscribe, loadSession, loadThreads, setThreads, loadPool, setPool, startMining, stopMining, formatLeft, rateText,
} from "./src/mineService";
import { CameraView, useCameraPermissions } from "expo-camera";
import { loadAgents, addAgent, removeAgent, agentApi, pairWithCode, parsePairPayload, probeAgent } from "./src/devices";
import { subscribeToTopics } from "./src/notifications";
import { authenticate, requestBiometric } from "./src/biometric";
import PortfolioScreen from "./src/portfolio";
import HistoryScreen from "./src/history";
import NodeMonitorScreen from "./src/nodeMonitor";
import MiningDashboardScreen from "./src/miningDashboard";
import TradeScreen from "./src/tradeScreen";

export default function App() {
  const [tab, setTab] = useState("portfolio");
  const [key, setKey] = useState(null);
  const [ready, setReady] = useState(false);
  const [height, setHeight] = useState(null);
  const [freshWords, setFreshWords] = useState(null);
  const [biometricEnabled, setBiometricEnabled] = useState(false);
  const [creating, setCreating] = useState(false);
  const [opening, setOpening] = useState(false);
  const [bootError, setBootError] = useState("");
  const [locked, setLocked] = useState(false);
  const [pinDraft, setPinDraft] = useState("");
  const [autoLockMinutes, setAutoLockMinutes] = useState(5);
  const hiddenAt = React.useRef(0);

  useEffect(() => {
    let stop = false;
    (async () => {
      try {
        let saved = await loadSeed();
        if (!saved) saved = await loadSeed();
        if (!stop && saved) setKey(await hybridFromMnemonic(saved.mnemonic, saved.pass));
      } catch (e) {
        try {
          const saved = await loadSeed();
          if (!stop && saved) setKey(await hybridFromMnemonic(saved.mnemonic, saved.pass));
        } catch (e2) {
          if (!stop) setBootError(e2.message || "Saved wallet could not be opened");
        }
      } finally {
        if (!stop) setReady(true);
      }
    })();
    loadSession();
    loadThreads();
    loadPool();
    (async () => {
      try {
        const pin = await SecureStore.getItemAsync("alpha_pin");
        if (pin) setLocked(true);
        const bio = await SecureStore.getItemAsync("alpha_bio");
        if (bio === "1") setBiometricEnabled(true);
        const lockMin = await AsyncStorage.getItem("alpha_autolock");
        if (lockMin) setAutoLockMinutes(parseInt(lockMin, 10) || 5);
      } catch (e) {}
    })();
    // Setup notifications
    subscribeToTopics().catch(console.error);
    return () => { stop = true; };
  }, []);

  useEffect(() => {
    let stop = false;
    const pull = () => {
      api.stats().then((s) => { if (!stop && s && s.height != null) setHeight(s.height); }).catch(() => {});
    };
    pull();
    const id = setInterval(pull, 30000);
    return () => { stop = true; clearInterval(id); };
  }, []);

  useEffect(() => {
    const onBack = () => {
      if (freshWords) return true;
      if (locked) return true;
      if (tab === "node" || tab === "history" || tab === "settings") {
        setTab("more");
        return true;
      }
      if (tab === "send" || tab === "receive") {
        setTab("portfolio");
        return true;
      }
      if (tab !== "portfolio") {
        setTab("portfolio");
        return true;
      }
      return false;
    };
    const sub = BackHandler.addEventListener("hardwareBackPress", onBack);
    return () => sub.remove();
  }, [tab, freshWords, locked]);

  useEffect(() => {
    const sub = AppState.addEventListener("change", (next) => {
      if (next !== "active") {
        hiddenAt.current = Date.now();
        return;
      }
      SecureStore.getItemAsync("alpha_pin").then((pin) => {
        if (!pin) return;
        const waited = Date.now() - (hiddenAt.current || 0);
        if (hiddenAt.current && waited >= autoLockMinutes * 60 * 1000) setLocked(true);
      }).catch(() => {});
    });
    return () => sub.remove();
  }, [autoLockMinutes]);

  const create = async () => {
    if (creating || opening) return;
    setCreating(true);
    setOpening(true);
    try {
      await new Promise((r) => setTimeout(r, 40));
      const phrase = newMnemonic();
      const k = await hybridFromMnemonic(phrase, "");
      await saveSeed(k.mnemonic, "");
      setKey(k);
      setFreshWords(k.mnemonic);
      setBootError("");
    } catch (e) {
      Alert.alert("Wallet could not be created", e.message || "Try again");
    } finally {
      setCreating(false);
      setOpening(false);
    }
  };

  const handleBiometric = async () => {
    if (biometricEnabled) {
      setBiometricEnabled(false);
      try { await SecureStore.setItemAsync("alpha_bio", "0"); } catch (e) {}
      return;
    }
    const ok = await requestBiometric();
    if (ok) {
      setBiometricEnabled(true);
      try { await SecureStore.setItemAsync("alpha_bio", "1"); } catch (e) {}
      Alert.alert("Biometric enabled", "Fingerprint or face will be asked before send and backup.");
    }
  };

  const unlockWithPin = async () => {
    try {
      const pin = await SecureStore.getItemAsync("alpha_pin");
      if (pin && pinDraft === pin) {
        setLocked(false);
        setPinDraft("");
      } else {
        Alert.alert("Wrong PIN", "Enter the PIN set in Settings.");
      }
    } catch (e) {
      Alert.alert("PIN could not be checked", e.message || "Try again");
    }
  };

  const unlockWithBio = async () => {
    if (!biometricEnabled) return;
    const ok = await authenticate("Unlock Alpha");
    if (ok) {
      setLocked(false);
      setPinDraft("");
    }
  };

  const topPad = Platform.OS === "android" ? (StatusBar.currentHeight || 0) : 0;
  const bottomPad = Platform.OS === "android" ? 48 : 12;
  return (
    <View style={[s.root, { paddingTop: topPad }]}>
      <StatusBar barStyle="light-content" backgroundColor="#07090f" translucent={false} />
      <View style={s.header}>
        <View>
          <Text style={s.brand}>Alpha</Text>
          <Text style={s.brandSub}>Blockchain Ecosystem</Text>
        </View>
        <View style={s.pill}>
          <View style={s.dot} />
          <Text style={s.pillTxt}>{height == null ? "Mainnet" : "Block " + height}</Text>
        </View>
      </View>
      {!ready ? (
        <View style={s.center}><ActivityIndicator color="#5ee6ff" /></View>
      ) : locked ? (
        <View style={s.lockWrap}>
          <Text style={s.h1}>Wallet locked</Text>
          <Text style={s.dim}>Enter the PIN from Settings to open Alpha.</Text>
          <TextInput
            style={s.in}
            placeholder="PIN"
            placeholderTextColor="#5a6478"
            value={pinDraft}
            onChangeText={setPinDraft}
            keyboardType="number-pad"
            secureTextEntry
            maxLength={6}
          />
          <Btn label="Unlock" onPress={unlockWithPin} />
          {biometricEnabled ? <Btn label="Use fingerprint or face" ghost onPress={unlockWithBio} /> : null}
        </View>
      ) : (
        <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView style={{ flex: 1 }} contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
          {!!bootError && tab === "wallet" && <Text style={s.status}>{bootError}</Text>}
          {tab === "portfolio" && <PortfolioScreen key_={key} onNavigate={setTab} />}
          {tab === "wallet" && <WalletScreen key_={key} setKey={setKey} onCreate={create} creating={creating} opening={opening} setOpening={setOpening} biometricEnabled={biometricEnabled} onNavigate={setTab} />}
          {tab === "send" && <SendScreen key_={key} biometricEnabled={biometricEnabled} onNavigate={setTab} />}
          {tab === "receive" && <ReceiveScreen key_={key} onNavigate={setTab} />}
          {tab === "mining" && <MiningDashboardScreen key_={key} />}
          {tab === "trade" && <TradeScreen key_={key} />}
          {tab === "devices" && <DevicesScreen />}
          {tab === "more" && <MoreScreen onNavigate={setTab} />}
          {tab === "node" && <NodeMonitorScreen onNavigate={setTab} />}
          {tab === "history" && <HistoryScreen key_={key} />}
          {tab === "settings" && (
            <SettingsScreen
              biometricEnabled={biometricEnabled}
              onBiometric={handleBiometric}
              autoLockMinutes={autoLockMinutes}
              onAutoLock={async (m) => {
                setAutoLockMinutes(m);
                try { await AsyncStorage.setItem("alpha_autolock", String(m)); } catch (e) {}
              }}
            />
          )}
        </ScrollView>
        </KeyboardAvoidingView>
      )}
      <View style={[s.tabs, { paddingBottom: bottomPad }]}>
        <Tab id="portfolio" icon="⌂" label="Home" on={tab === "portfolio"} press={() => setTab("portfolio")} />
        <Tab id="wallet" icon="◈" label="Wallet" on={tab === "wallet" || tab === "send" || tab === "receive"} press={() => setTab("wallet")} />
        <Tab id="mining" icon="⛏" label="Mine" on={tab === "mining"} press={() => setTab("mining")} />
        <Tab id="trade" icon="⇄" label="Trade" on={tab === "trade"} press={() => setTab("trade")} />
        <Tab id="devices" icon="▣" label="Devices" on={tab === "devices"} press={() => setTab("devices")} />
        <Tab id="more" icon="···" label="More" on={tab === "more" || tab === "node" || tab === "history" || tab === "settings"} press={() => setTab("more")} />
      </View>
      {!!freshWords && (
        <View style={s.modalWrap}>
          <View style={s.modal}>
            <Text style={s.h}>Write down these 12 words</Text>
            <Text style={s.dim}>This is the same seed as the website wallet. Write it on paper. Anyone with these words can spend the coins.</Text>
            <Text style={s.wif} selectable>{freshWords}</Text>
            <Btn label="Copy words" onPress={() => Clipboard.setStringAsync(freshWords)} ghost />
            <Btn label="I have written them down" onPress={() => setFreshWords(null)} />
          </View>
        </View>
      )}
    </View>
  );
}

function Tab({ icon, label, on, press }) {
  return (
    <TouchableOpacity style={[s.tab, on && s.tabOn]} onPress={press} activeOpacity={0.75} hitSlop={{ top: 6, bottom: 6, left: 2, right: 2 }}>
      <Text style={[s.tabIcon, on && s.tabTxtOn]}>{icon}</Text>
      <Text style={[s.tabTxt, on && s.tabTxtOn]}>{label}</Text>
    </TouchableOpacity>
  );
}

function MoreScreen({ onNavigate }) {
  const rows = [
    ["node", "Node monitor", "Live CPU, RAM, node and miner status from a paired PC"],
    ["history", "History", "Incoming and outgoing ALPHA transactions"],
    ["settings", "Settings", "PIN, biometrics and wallet lock"],
  ];
  return (
    <View>
      <View style={s.hero}>
        <Text style={s.kicker}>MORE</Text>
        <Text style={s.h1}>Tools</Text>
        <Text style={s.dim}>Open a tool below. Each one loads live data from this phone or a paired computer.</Text>
      </View>
      {rows.map(([id, title, detail]) => (
        <TouchableOpacity key={id} style={s.card} onPress={() => onNavigate(id)} activeOpacity={0.8}>
          <Text style={s.h}>{title}</Text>
          <Text style={s.dim}>{detail}</Text>
        </TouchableOpacity>
      ))}
    </View>
  );
}

function WalletScreen({ key_, setKey, onCreate, creating, opening, setOpening, biometricEnabled, onNavigate }) {
  const [wordsIn, setWordsIn] = useState("");
  const [passIn, setPassIn] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [bal, setBal] = useState(null);
  const [lockedInfo, setLockedInfo] = useState(null);
  const [showSeed, setShowSeed] = useState(false);
  const [to, setTo] = useState("");
  const [amt, setAmt] = useState("");
  const [sendOpen, setSendOpen] = useState(false);
  const [status, setStatus] = useState("");
  const [authRequired, setAuthRequired] = useState(false);

  const cacheKey = key_ ? ("alpha_last_bal_" + (key_.hybrid || key_.addr)) : "";

  const refresh = async () => {
    if (!key_) return;
    if (bal == null) setStatus("Refreshing balance…");
    try {
      const addrs = [key_.addr, key_.hybrid].filter(Boolean).join(",");
      const b = await api.balances(addrs);
      if (!b || b.error) throw new Error("balance unavailable");
      let sum = 0;
      for (const ad of [key_.addr, key_.hybrid]) {
        const row = (ad && (b[ad] || b[ad.toLowerCase()])) || {};
        sum += Number(row.balance || 0);
      }
      setBal(sum);
      try {
        const locked = await api.locked(addrs);
        if (locked && !locked.error) setLockedInfo(locked);
      } catch (e) {}
      setStatus("");
      try { await AsyncStorage.setItem(cacheKey, JSON.stringify({ bal: sum, at: Date.now() })); } catch (e) {}
    } catch (e) {
      setStatus(bal == null ? "Offline. Connect to the internet to refresh." : "Offline. Last balance is kept.");
    }
  };
  useEffect(() => {
    let stop = false;
    (async () => {
      if (!key_ || !cacheKey) return;
      try {
        const raw = await AsyncStorage.getItem(cacheKey);
        const cached = raw ? JSON.parse(raw) : null;
        if (!stop && cached && cached.bal != null) setBal(Number(cached.bal));
      } catch (e) {}
      if (!stop) refresh();
    })();
    return () => { stop = true; };
  }, [key_]);

  const importSeed = async () => {
    if (opening) return;
    setOpening(true);
    try {
      await new Promise((r) => setTimeout(r, 40));
      const k = await hybridFromMnemonic(wordsIn, passIn);
      await saveSeed(k.mnemonic, passIn.trim());
      setKey(k);
      setWordsIn("");
      setPassIn("");
      setShowImport(false);
    } catch (e) { Alert.alert("Those words could not be read", e.message); }
    finally { setOpening(false); }
  };

  const copyAddr = async () => {
    const addr = key_.hybrid || key_.addr;
    if (!addr) {
      setStatus("Address is not ready yet");
      return;
    }
    await Clipboard.setStringAsync(addr);
    const back = await Clipboard.getStringAsync();
    setStatus(back === addr ? "Address copied" : "Copy failed — long-press the address");
  };

  const requireAuth = async () => {
    if (biometricEnabled) {
      const success = await authenticate("Authenticate to access wallet");
      if (!success) {
        setStatus("Authentication failed");
        return false;
      }
    }
    return true;
  };

  const moveOld = async () => {
    if (!(await requireAuth())) return;
    setStatus("Moving coins from the previous address…");
    try {
      const b = await api.balances(key_.addr);
      const row = b[key_.addr] || {};
      const u = await api.utxos(key_.addr);
      const fee = 1000;
      const chunks = Math.max(1, Math.ceil(((u.utxos || []).length) / 350));
      const sats = Math.round(Number(row.balance || 0) * 1e8) - fee * chunks;
      if (sats <= 0) throw new Error("No coins on the previous address");
      const raws = buildSegwitSends(u.utxos || [], key_, addrToSpk(key_.hybrid), sats, u.height || 0, fee);
      for (const raw of raws) {
        const r = await api.broadcast(raw);
        if (r.error) throw new Error(typeof r.error === "string" ? r.error : "move failed");
      }
      setStatus(raws.length > 1 ? ("Moved in " + raws.length + " transactions") : "Moved to the quantum address");
      setTimeout(refresh, 4000);
    } catch (e) { setStatus(e.message); }
  };

  const wipe = () => Alert.alert(
    "Remove this wallet from the phone?",
    "The 12 words are the only way to open it again, including on the website.",
    [{ text: "Cancel", style: "cancel" }, {
      text: "Remove", style: "destructive",
      onPress: async () => { await clearSeed(); setKey(null); setBal(null); setShowSeed(false); },
    }]
  );

  if (!key_) {
    return (
      <View>
        <View style={s.hero}>
          <Text style={s.kicker}>ON THIS PHONE</Text>
          <Text style={s.h1}>Create a wallet</Text>
          <Text style={s.dim}>Twelve words, the same wallet as the website. Mining pays that alpha1 address, so the coins show on the laptop too.</Text>
          <Btn label={creating || opening ? "Creating wallet…" : "Create wallet"} onPress={onCreate} disabled={creating || opening} />
          <Btn label={showImport ? "Hide restore" : "I already have 12 words"} ghost onPress={() => setShowImport((v) => !v)} />
          {showImport && (
            <View>
              <TextInput
                style={[s.in, { minHeight: 88 }]}
                placeholder="twelve words from the website wallet, spaces or new lines are fine"
                placeholderTextColor="#5a6478"
                value={wordsIn}
                onChangeText={setWordsIn}
                autoCapitalize="none"
                autoCorrect={false}
                multiline
              />
              <TextInput
                style={s.in}
                placeholder="Passphrase, if you set one (usually blank)"
                placeholderTextColor="#5a6478"
                value={passIn}
                onChangeText={setPassIn}
                autoCapitalize="none"
                autoCorrect={false}
                secureTextEntry
              />
              <Btn label={opening ? "Opening wallet…" : "Open wallet"} onPress={importSeed} disabled={opening} />
              {opening ? <Text style={s.status}>Opening the wallet from these 12 words. Keep the app open.</Text> : null}
            </View>
          )}
        </View>
      </View>
    );
  }

  return (
    <View>
      <View style={s.hero}>
        <Text style={s.kicker}>BALANCE</Text>
        <Text style={s.balance}>{bal === null ? "—" : bal.toFixed(4)}</Text>
        <Text style={s.unit}>ALPHA</Text>
        <Text style={s.fine}>{bal === null ? "Balance will appear after refresh" : bal.toFixed(8) + " ALPHA"}</Text>
        <TouchableOpacity style={s.addrChip} onPress={copyAddr} activeOpacity={0.8}>
          <Text style={s.addrChipTxt} numberOfLines={1}>
            {(key_.hybrid || key_.addr || "").slice(0, 14)}…{(key_.hybrid || key_.addr || "").slice(-6)}
          </Text>
          <Text style={s.addrChipCopy}>⧉</Text>
        </TouchableOpacity>
        <Text style={s.fine}>Tap address to copy — this is your receive address</Text>
      </View>
      <View style={s.card}>
        <Text style={s.h}>Locked coins</Text>
        <Text style={s.dim}>6-month locking period. Each batch unlocks at its own height.</Text>
        {!lockedInfo || !(lockedInfo.batches || []).length ? (
          <Text style={s.dim}>No locked coins</Text>
        ) : (
          <View>
            <Text style={s.dim}>{Number(lockedInfo.locked_amount || 0).toFixed(4)} ALPHA locked</Text>
            <Text style={s.dim}>{(lockedInfo.batches || []).length} batches · next unlock height {(lockedInfo.batches || [])[0].unlock_height} · {(lockedInfo.batches || [])[0].blocks_remaining} blocks left</Text>
            <Text style={s.dim}>Last unlock height {(lockedInfo.batches || [])[(lockedInfo.batches || []).length - 1].unlock_height} · {(lockedInfo.batches || [])[(lockedInfo.batches || []).length - 1].blocks_remaining} blocks left</Text>
          </View>
        )}
      </View>
      <View style={s.card}>
        <Text style={s.h}>This wallet</Text>
        <Text style={s.dim}>Send and Receive are separate screens. Backup and the previous address stay here.</Text>
        <Btn label="Send ALPHA" onPress={() => onNavigate && onNavigate("send")} />
        <Btn label="Receive ALPHA" ghost onPress={() => onNavigate && onNavigate("receive")} />
        <Btn label="Refresh balance" ghost onPress={refresh} />
        <Btn label="Move previous coins here" ghost onPress={moveOld} />
        {!!status && <Text style={s.status}>{status}</Text>}
      </View>
      <View style={s.card}>
        <Text style={s.h}>Backup</Text>
        <Text style={s.dim}>These 12 words open the same wallet on the website. Keep them offline.</Text>
        {showSeed ? <Text style={s.wif} selectable>{key_.mnemonic}</Text> : null}
        <Btn label={showSeed ? "Hide 12 words" : "Show 12 words"} ghost onPress={async () => {
          if (showSeed) {
            setShowSeed(false);
          } else {
            if (await requireAuth()) {
              setShowSeed(true);
            }
          }
        }} />
        <Btn label={showImport ? "Hide restore" : "Open old wallet with 12 words"} ghost onPress={() => setShowImport((v) => !v)} />
        {showImport && (
          <View>
            <Text style={s.dim}>This replaces the wallet currently on this phone. The old wallet opens again only with its own 12 words.</Text>
            <TextInput
              style={[s.in, { minHeight: 88 }]}
              placeholder="twelve words, spaces or new lines are fine"
              placeholderTextColor="#5a6478"
              value={wordsIn}
              onChangeText={setWordsIn}
              autoCapitalize="none"
              autoCorrect={false}
              multiline
            />
            <TextInput
              style={s.in}
              placeholder="Passphrase, if you set one (usually blank)"
              placeholderTextColor="#5a6478"
              value={passIn}
              onChangeText={setPassIn}
              autoCapitalize="none"
              autoCorrect={false}
              secureTextEntry
            />
            <Btn label={opening ? "Opening wallet…" : "Open this wallet"} onPress={importSeed} disabled={opening} />
            {opening ? <Text style={s.status}>Opening the wallet from these 12 words. Keep the app open.</Text> : null}
          </View>
        )}
        <TouchableOpacity onPress={wipe} style={s.textBtn}>
          <Text style={s.dangerTxt}>Remove wallet from this phone</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

async function mempoolSpentOutpoints() {
  const spent = new Set();
  try {
    const mp = await api.mempool();
    if (Array.isArray(mp && mp.spent)) {
      for (const id of mp.spent) if (id) spent.add(id);
      return spent;
    }
    const ids = (mp && mp.txids) || [];
    for (let i = 0; i < ids.length; i += 8) {
      const rows = await Promise.all(ids.slice(i, i + 8).map((tid) => api.tx(tid).catch(() => null)));
      for (const t of rows) {
        for (const vin of (t && t.vin) || []) if (vin.txid) spent.add(vin.txid + ":" + vin.vout);
      }
    }
  } catch (e) {}
  return spent;
}

async function broadcastWithRetry(hex) {
  let last = null;
  const started = Date.now();
  for (let a = 0; a < 40; a++) {
    last = await api.broadcast(hex);
    const limited = last && last.error && String(last.error).includes("rate limited");
    if (limited && Date.now() - started < 120000) {
      await new Promise((s) => setTimeout(s, Math.min(8000, 1200 * (a + 1))));
      continue;
    }
    return last;
  }
  return last;
}

function SendScreen({ key_, biometricEnabled, onNavigate }) {
  const [to, setTo] = useState("");
  const [amt, setAmt] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async () => {
    if (!key_) {
      setStatus("Create a wallet first");
      return;
    }
    if (biometricEnabled) {
      const ok = await authenticate("Confirm this send");
      if (!ok) {
        setStatus("Authentication failed");
        return;
      }
    }
    if (busy) return;
    setBusy(true);
    setStatus("Preparing send…");
    try {
      const sats = Math.round(parseFloat(amt) * 1e8);
      if (!sats || sats <= 0) throw new Error("Enter an amount");
      const dest = addrToSpk(to.trim());
      setStatus("Reading spendable coins…");
      const spent = await mempoolSpentOutpoints();
      const u = await api.utxos(key_.addr);
      const hdUtxos = (u.utxos || []).filter((x) => !spent.has(x.txid + ":" + x.vout));
      let raws = [];
      try {
        setStatus("Signing…");
        raws = buildSegwitSends(hdUtxos, key_, dest, sats, u.height || 0);
      } catch (e) {
        if (!key_.hybrid) throw e;
        setStatus("Reading quantum coins…");
        const q = await api.utxos(key_.hybrid);
        setStatus("Signing with the quantum key…");
        raws = buildHybridSends(q.utxos || [], key_, dest, sats, q.height || 0, 8000, spent);
      }
      for (let i = 0; i < raws.length; i++) {
        setStatus(raws.length > 1 ? ("Broadcasting " + (i + 1) + " of " + raws.length + "…") : "Broadcasting…");
        const r = await broadcastWithRetry(raws[i]);
        if (r.error) throw new Error(typeof r.error === "string" ? r.error : (r.error.message || "send failed"));
      }
      setStatus(raws.length > 1
        ? "Sent in " + raws.length + " transactions. Waiting for the next block."
        : "Sent. Waiting for the next block.");
      setAmt("");
    } catch (e) {
      const m = String(e.message || e);
      if (m.includes("replacement fee must exceed")) setStatus("A previous send is still unconfirmed. Wait for it to confirm, then try again.");
      else setStatus(m);
    }
    setBusy(false);
  };

  return (
    <View>
      <TouchableOpacity onPress={() => onNavigate("portfolio")} activeOpacity={0.8}>
        <Text style={s.backLink}>Back to home</Text>
      </TouchableOpacity>
      <View style={s.hero}>
        <Text style={s.kicker}>SEND</Text>
        <Text style={s.h1}>Pay ALPHA</Text>
        <Text style={s.dim}>Enter the destination alpha1 address and the amount. Large quantum sends split automatically.</Text>
      </View>
      {!key_ ? (
        <View style={s.card}>
          <Text style={s.dim}>Create or restore a wallet before sending.</Text>
          <Btn label="Open wallet" onPress={() => onNavigate("wallet")} />
        </View>
      ) : (
        <View style={s.card}>
          <TextInput style={s.in} placeholder="To address" placeholderTextColor="#5a6478"
            value={to} onChangeText={setTo} autoCapitalize="none" autoCorrect={false} />
          <TextInput style={s.in} placeholder="Amount" placeholderTextColor="#5a6478"
            value={amt} onChangeText={setAmt} keyboardType="decimal-pad" />
          <Btn label={busy ? "Sending…" : "Send ALPHA"} onPress={send} disabled={busy} />
          {!!status && <Text style={s.status}>{status}</Text>}
        </View>
      )}
    </View>
  );
}

function ReceiveScreen({ key_, onNavigate }) {
  const [status, setStatus] = useState("");
  const addr = key_ ? (key_.hybrid || key_.addr) : "";

  const copyAddr = async () => {
    if (!addr) return;
    await Clipboard.setStringAsync(addr);
    const back = await Clipboard.getStringAsync();
    setStatus(back === addr ? "Address copied" : "Copy failed. Long-press the address.");
  };

  return (
    <View>
      <TouchableOpacity onPress={() => onNavigate("portfolio")} activeOpacity={0.8}>
        <Text style={s.backLink}>Back to home</Text>
      </TouchableOpacity>
      <View style={s.hero}>
        <Text style={s.kicker}>RECEIVE</Text>
        <Text style={s.h1}>Your address</Text>
        <Text style={s.dim}>Share this quantum address to receive ALPHA. Mining also pays this address.</Text>
      </View>
      {!key_ ? (
        <View style={s.card}>
          <Text style={s.dim}>Create or restore a wallet to receive coins.</Text>
          <Btn label="Open wallet" onPress={() => onNavigate("wallet")} />
        </View>
      ) : (
        <View style={s.card}>
          <View style={s.qrWrap}>
            <QRCode value={addr} size={196} backgroundColor="#ffffff" color="#07090f" />
          </View>
          <Text style={s.addr} selectable>{addr}</Text>
          <Btn label="Copy address" onPress={copyAddr} />
          <Btn label="Share address" ghost onPress={() => Share.share({ message: addr })} />
          {!!key_.addr && key_.hybrid ? (
            <View>
              <Text style={s.fine}>Previous address, still spendable</Text>
              <Text style={s.addr} selectable>{key_.addr}</Text>
            </View>
          ) : null}
          {!!status && <Text style={s.status}>{status}</Text>}
        </View>
      )}
    </View>
  );
}

function DevicesScreen() {
  const [agents, setAgents] = useState([]);
  const [status, setStatus] = useState({});
  const [busy, setBusy] = useState({});
  const [showAdd, setShowAdd] = useState(false);
  const [nameIn, setNameIn] = useState("");
  const [urlIn, setUrlIn] = useState("");
  const [tokenIn, setTokenIn] = useState("");
  const [codeIn, setCodeIn] = useState("");
  const [msg, setMsg] = useState("");
  const [scanning, setScanning] = useState(false);
  const [permission, requestPermission] = useCameraPermissions();
  const scanLock = React.useRef(false);

  const refresh = async () => {
    const list = await loadAgents();
    setAgents(list);
    const out = {};
    await Promise.all(list.map(async (a) => {
      try { out[a.id] = await agentApi.status(a); }
      catch (e) { out[a.id] = { error: e.message }; }
    }));
    setStatus(out);
  };

  useEffect(() => {
    refresh();
    const id = setInterval(refresh, 8000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    const onBack = () => {
      if (scanning) {
        setScanning(false);
        return true;
      }
      if (showAdd) {
        setShowAdd(false);
        return true;
      }
      return false;
    };
    const sub = BackHandler.addEventListener("hardwareBackPress", onBack);
    return () => sub.remove();
  }, [scanning, showAdd]);

  const pair = async (forced) => {
    setMsg("Checking agent…");
    try {
      const baseUrl = ((forced && forced.url) || urlIn).trim().replace(/\/+$/, "");
      const code = ((forced && forced.code) || codeIn).trim();
      const label = ((forced && forced.name) || nameIn).trim();
      let token = tokenIn.trim();
      if (!baseUrl) throw new Error("Enter the agent URL from the PC dashboard");
      await probeAgent(baseUrl);
      if (!token && code) {
        const paired = await pairWithCode(baseUrl, code);
        token = paired.token;
      }
      if (!token) throw new Error("Enter the 6-digit pairing code");
      const probe = { baseUrl, token };
      await agentApi.status(probe);
      await addAgent(label, probe.baseUrl, probe.token);
      setNameIn(""); setUrlIn(""); setTokenIn(""); setCodeIn(""); setShowAdd(false); setScanning(false); setMsg("");
      refresh();
    } catch (e) {
      const text = e.message || "agent unreachable";
      if (/unreachable|timed out|Network request failed|Failed to fetch/i.test(text)) {
        setMsg("Phone cannot reach the PC. Use the same Wi-Fi, keep the agent open, and allow port 8787.");
      } else {
        setMsg("Pairing failed: " + text);
      }
    }
  };

  const startScan = async () => {
    const current = permission && permission.granted ? permission : await requestPermission();
    if (!current || !current.granted) {
      setMsg("Camera permission is needed to scan the agent QR.");
      return;
    }
    scanLock.current = false;
    setScanning(true);
    setShowAdd(true);
  };

  const onScan = async ({ data }) => {
    if (scanLock.current) return;
    scanLock.current = true;
    try {
      const parsed = parsePairPayload(data);
      setNameIn(parsed.name || "");
      setUrlIn(parsed.url);
      setCodeIn(parsed.code);
      setScanning(false);
      await pair(parsed);
    } catch (e) {
      scanLock.current = false;
      setMsg(e.message);
    }
  };

  const ctl = async (agent, module, action) => {
    setBusy((b) => ({ ...b, [agent.id + module]: true }));
    try {
      const r = await agentApi.control(agent, module, action);
      setMsg(`${MODULE_LABELS[module]} ${action}: ${r.ok ? "done" : (r.message || "failed")}`);
      setTimeout(refresh, 1500);
    } catch (e) { setMsg(e.message); }
    setBusy((b) => ({ ...b, [agent.id + module]: false }));
  };

  const unpair = (a) => Alert.alert("Remove device?", a.name, [
    { text: "Cancel", style: "cancel" },
    { text: "Remove", style: "destructive", onPress: async () => { await removeAgent(a.id); refresh(); } },
  ]);

  return (
    <View>
      <View style={s.hero}>
        <Text style={s.kicker}>DEVICE TRACKER</Text>
        <Text style={s.h1}>Your agents</Text>
        <Text style={s.dim}>Pair a PC or Mac running the ALPHA Node Agent to see live node, miner and validator status — and start or stop each one.</Text>
        <Btn label={showAdd ? "Close" : "Pair a device"} ghost={!showAdd} onPress={() => { setShowAdd((v) => !v); setScanning(false); }} />
        <Btn label={scanning ? "Stop scan" : "Scan QR"} ghost={!scanning} onPress={() => scanning ? setScanning(false) : startScan()} />
        {scanning && (
          <View style={{ height: 260, marginTop: 12, borderRadius: 12, overflow: "hidden" }}>
            <CameraView
              style={{ flex: 1 }}
              facing="back"
              barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
              onBarcodeScanned={onScan}
            />
          </View>
        )}
        {showAdd && (
          <View>
            <TextInput style={s.in} placeholder="Name (e.g. Home PC)" placeholderTextColor="#5a6478"
              value={nameIn} onChangeText={setNameIn} autoCapitalize="none" />
            <TextInput style={s.in} placeholder="Agent URL (http://192.168.1.5:8787)" placeholderTextColor="#5a6478"
              value={urlIn} onChangeText={setUrlIn} autoCapitalize="none" autoCorrect={false} />
            <TextInput style={s.in} placeholder="Pairing code from the PC dashboard" placeholderTextColor="#5a6478"
              value={codeIn} onChangeText={setCodeIn} autoCapitalize="none" autoCorrect={false} keyboardType="number-pad" />
            <TextInput style={s.in} placeholder="Legacy token (optional)" placeholderTextColor="#5a6478"
              value={tokenIn} onChangeText={setTokenIn} autoCapitalize="none" autoCorrect={false} secureTextEntry />
            <Text style={s.fine}>Scan the QR on the agent dashboard, or type the URL and 6-digit pairing code.</Text>
            <Btn label="Pair" onPress={() => pair()} />
          </View>
        )}
        {!!msg && <Text style={s.status}>{msg}</Text>}
      </View>
      {agents.length === 0 && (
        <View style={s.card}>
          <Text style={s.h}>No devices paired</Text>
          <Text style={s.dim}>Install the ALPHA Node Agent on the mining PC. Scan the QR on its dashboard, or pair with the URL and pairing code.</Text>
        </View>
      )}
      {agents.map((a) => {
        const st = status[a.id];
        const err = st && st.error;
        return (
          <View key={a.id} style={s.card}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
              <View style={{ flex: 1 }}>
                <Text style={s.h}>{a.name}</Text>
                <Text style={s.fine}>{a.baseUrl}</Text>
              </View>
              <TouchableOpacity onPress={() => unpair(a)} style={s.textBtn}>
                <Text style={s.dangerTxt}>Remove</Text>
              </TouchableOpacity>
            </View>
            {err ? (
              <Text style={s.dangerTxt}>Offline — {err}</Text>
            ) : st ? (
              <View>
                {Object.keys(MODULE_LABELS).map((m) => {
                  const mod = st.modules && st.modules[m];
                  const met = st.metrics && st.metrics[m];
                  const on = !!(mod && mod.active);
                  const bkey = a.id + m;
                  return (
                    <View key={m} style={s.devRow}>
                      <View style={[s.devDot, { backgroundColor: on ? "#34e0a1" : "#5a6478" }]} />
                      <Text style={s.devName}>{MODULE_LABELS[m]}</Text>
                      <Text style={s.devMeta} numberOfLines={1}>
                        {on ? "running" : "stopped"}
                        {m === "node" && met && met.height != null ? ` · h${met.height} · ${met.connections ?? 0}p` : ""}
                        {m === "miner" && met && met.hashrate ? ` · ${(Number(met.hashrate) / 1000).toFixed(1)} kH/s` : ""}
                        {m === "miner" && met && met.cpu != null ? ` · ${Number(met.cpu).toFixed(0)}% cpu` : ""}
                        {m === "miner" && met && met.threads != null ? ` · ${met.threads} thr` : ""}
                        {m === "miner" && met && met.pending_alpha != null ? ` · ${Number(met.pending_alpha).toFixed(1)} pend` : ""}
                        {m === "validator" && met && met.validators != null ? ` · ${met.validators} val` : ""}
                        {m === "web" && met && met.http_status ? ` · http ${met.http_status}` : ""}
                      </Text>
                      <TouchableOpacity
                        style={[s.devBtn, on && s.devBtnStop]}
                        disabled={!!busy[bkey]}
                        onPress={() => ctl(a, m, on ? "stop" : "start")}
                      >
                        <Text style={s.devBtnTxt}>{on ? "Stop" : "Start"}</Text>
                      </TouchableOpacity>
                    </View>
                  );
                })}
                {st.network && st.network.height != null && (
                  <Text style={s.fine}>Chain height {st.network.height} · hashrate {((st.network.hashrate || 0) / 1000).toFixed(0)} kH/s</Text>
                )}
              </View>
            ) : <ActivityIndicator color="#5ee6ff" />}
          </View>
        );
      })}
    </View>
  );
}

function SettingsScreen({ biometricEnabled, onBiometric, autoLockMinutes, onAutoLock }) {
  const [pinEnabled, setPinEnabled] = useState(false);
  const [showPinSetup, setShowPinSetup] = useState(false);
  const [newPin, setNewPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");

  useEffect(() => {
    SecureStore.getItemAsync("alpha_pin").then((pin) => setPinEnabled(!!pin)).catch(() => {});
  }, []);

  const setupPin = async () => {
    if (newPin.length < 4) {
      Alert.alert("Invalid PIN", "PIN must be at least 4 digits");
      return;
    }
    if (newPin !== confirmPin) {
      Alert.alert("PIN mismatch", "PINs do not match");
      return;
    }
    await SecureStore.setItemAsync("alpha_pin", newPin);
    setPinEnabled(true);
    setShowPinSetup(false);
    setNewPin("");
    setConfirmPin("");
    Alert.alert("PIN enabled", "Alpha will ask for this PIN when the app opens.");
  };

  const clearPin = async () => {
    await SecureStore.deleteItemAsync("alpha_pin");
    setPinEnabled(false);
    Alert.alert("PIN removed", "The wallet will open without a PIN.");
  };

  return (
    <View>
      <View style={s.hero}>
        <Text style={s.kicker}>SETTINGS</Text>
        <Text style={s.h1}>Preferences</Text>
      </View>
      <View style={s.card}>
        <Text style={s.h}>Security</Text>
        <TouchableOpacity onPress={onBiometric} style={s.row}>
          <Text style={s.rowText}>Enable biometric authentication</Text>
          <Text style={s.rowVal}>{biometricEnabled ? "On" : "Off"}</Text>
        </TouchableOpacity>
        <TouchableOpacity onPress={() => pinEnabled ? clearPin() : setShowPinSetup(!showPinSetup)} style={s.row}>
          <Text style={s.rowText}>{pinEnabled ? "Remove PIN protection" : "PIN protection"}</Text>
          <Text style={s.rowVal}>{pinEnabled ? "On" : "Off"}</Text>
        </TouchableOpacity>
        {showPinSetup && (
          <View style={s.pinSetup}>
            <TextInput
              style={s.in}
              placeholder="Enter new PIN (4+ digits)"
              placeholderTextColor="#5a6478"
              value={newPin}
              onChangeText={setNewPin}
              keyboardType="number-pad"
              secureTextEntry
              maxLength={6}
            />
            <TextInput
              style={s.in}
              placeholder="Confirm PIN"
              placeholderTextColor="#5a6478"
              value={confirmPin}
              onChangeText={setConfirmPin}
              keyboardType="number-pad"
              secureTextEntry
              maxLength={6}
            />
            <Btn label="Set PIN" onPress={setupPin} />
          </View>
        )}
        <View style={s.row}>
          <Text style={s.rowText}>Auto-lock after</Text>
          <View style={s.rowValRight}>
            {[1, 5, 15, 30].map((m) => (
              <TouchableOpacity
                key={m}
                style={[s.autoLockBtn, autoLockMinutes === m && s.autoLockBtnActive]}
                onPress={() => onAutoLock && onAutoLock(m)}
              >
                <Text style={[s.autoLockBtnTxt, autoLockMinutes === m && s.autoLockBtnTxtActive]}>
                  {m}m
                </Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>
      </View>
      <View style={s.card}>
        <Text style={s.h}>About</Text>
        <Text style={s.dim}>ALPHA Blockchain — Proof-of-Work + Proof-of-Stake hybrid blockchain with post-quantum signatures, on-chain DEX/AMM, tokens, and device monitoring.</Text>
        <Text style={s.fine}>Version 1.4.6</Text>
      </View>
    </View>
  );
}

const MODULE_LABELS = { node: "Node", miner: "Miner", validator: "Validator", web: "Website" };

function Btn({ label, onPress, ghost, danger, disabled }) {
  return (
    <TouchableOpacity
      onPress={onPress}
      disabled={disabled}
      activeOpacity={0.85}
      style={[s.btn, ghost && s.btnGhost, danger && s.btnDanger, disabled && { opacity: 0.6 }]}
    >
      <Text style={[s.btnTxt, ghost && s.btnGhostTxt, danger && s.btnDangerTxt]}>{label}</Text>
    </TouchableOpacity>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: "#0d1117" },
  header: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    paddingHorizontal: 20, paddingTop: 8, paddingBottom: 12,
  },
  brand: { color: "#e8edf7", fontSize: 22, fontWeight: "700", letterSpacing: -0.3 },
  brandSub: { color: "#8b96ab", fontSize: 12, marginTop: 1 },
  pill: {
    flexDirection: "row", alignItems: "center",
    backgroundColor: "#131a26", borderRadius: 999, paddingHorizontal: 10, paddingVertical: 6,
    borderWidth: 1, borderColor: "#22304a",
  },
  dot: { width: 7, height: 7, borderRadius: 4, backgroundColor: "#34e0a1", marginRight: 6 },
  pillTxt: { color: "#8b96ab", fontSize: 12, fontWeight: "600" },
  scroll: { padding: 16, paddingBottom: 120 },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  hero: {
    backgroundColor: "#131a26", borderRadius: 20, padding: 20, borderWidth: 1, borderColor: "#22304a",
  },
  kicker: { color: "#5ee6ff", fontSize: 11, fontWeight: "700", letterSpacing: 1.2 },
  h1: { color: "#e8edf7", fontSize: 32, fontWeight: "700", marginTop: 6, letterSpacing: -0.6 },
  h: { color: "#e8edf7", fontSize: 16, fontWeight: "700", marginBottom: 6 },
  dim: { color: "#8b96ab", fontSize: 14, lineHeight: 21, marginTop: 6 },
  fine: { color: "#5a6478", fontSize: 12, marginTop: 4 },
  balance: { color: "#e8edf7", fontSize: 42, fontWeight: "800", letterSpacing: -1, marginTop: 4 },
  unit: { color: "#5ee6ff", fontSize: 13, fontWeight: "700", letterSpacing: 1 },
  card: {
    backgroundColor: "#131a26", borderRadius: 20, padding: 18, marginTop: 12,
    borderWidth: 1, borderColor: "#22304a",
  },
  addr: { color: "#e8edf7", fontSize: 13, lineHeight: 20 },
  qrWrap: {
    alignSelf: "center", backgroundColor: "#fff", padding: 12, borderRadius: 16, marginVertical: 14,
  },
  in: {
    backgroundColor: "#07090f", borderWidth: 1, borderColor: "#22304a", borderRadius: 12,
    color: "#e8edf7", paddingHorizontal: 14, paddingVertical: 14, marginTop: 10, fontSize: 15,
  },
  btn: {
    backgroundColor: "#5ee6ff", borderRadius: 14, minHeight: 52,
    alignItems: "center", justifyContent: "center", marginTop: 12, paddingHorizontal: 16,
  },
  btnGhost: { backgroundColor: "transparent", borderWidth: 1, borderColor: "#22304a" },
  btnDanger: { backgroundColor: "#2a1218", borderWidth: 1, borderColor: "#ff5d6c" },
  btnTxt: { color: "#071018", fontSize: 16, fontWeight: "700" },
  btnGhostTxt: { color: "#e8edf7" },
  btnDangerTxt: { color: "#ff5d6c" },
  textBtn: { marginTop: 14, paddingVertical: 8 },
  addrChip: {
    flexDirection: "row", alignItems: "center", backgroundColor: "#0d1117",
    borderWidth: 1, borderColor: "#22304a", borderRadius: 999,
    paddingHorizontal: 14, paddingVertical: 8, marginTop: 12, maxWidth: "100%",
  },
  addrChipTxt: { color: "#8b96ab", fontSize: 13, fontFamily: "monospace" },
  addrChipCopy: { color: "#5ee6ff", fontSize: 14, marginLeft: 8 },
  dangerTxt: { color: "#ff5d6c", fontSize: 14, fontWeight: "600" },
  status: { color: "#5ee6ff", marginTop: 10, fontSize: 13, lineHeight: 18 },
  backLink: { color: "#5ee6ff", fontSize: 14, fontWeight: "700", marginBottom: 10 },
  lockWrap: { flex: 1, justifyContent: "center", padding: 24 },
  wif: {
    color: "#e8edf7", fontSize: 13, lineHeight: 20, marginTop: 10,
    backgroundColor: "#07090f", padding: 12, borderRadius: 12,
  },
  devRow: {
    flexDirection: "row", alignItems: "center", paddingVertical: 9,
    borderBottomWidth: 1, borderBottomColor: "#22304a",
  },
  devDot: { width: 9, height: 9, borderRadius: 5, marginRight: 10 },
  devName: { color: "#e8edf7", fontSize: 14, fontWeight: "700", width: 76 },
  devMeta: { color: "#8b96ab", fontSize: 12, flex: 1 },
  devBtn: {
    backgroundColor: "#1f6f43", borderRadius: 10, paddingHorizontal: 14,
    paddingVertical: 7, marginLeft: 8,
  },
  devBtnStop: { backgroundColor: "#8f2d2d" },
  devBtnTxt: { color: "#fff", fontSize: 13, fontWeight: "700" },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: "#22304a",
  },
  rowText: { color: "#e8edf7", fontSize: 14 },
  rowVal: { color: "#8b96ab", fontSize: 14 },
  rowValRight: { flexDirection: "row" },
  pinSetup: { marginTop: 12 },
  autoLockBtn: {
    backgroundColor: "#07090f",
    borderWidth: 1,
    borderColor: "#22304a",
    borderRadius: 8,
    paddingHorizontal: 12,
    paddingVertical: 6,
    marginLeft: 6,
  },
  autoLockBtnActive: {
    backgroundColor: "#5ee6ff",
    borderColor: "#5ee6ff",
  },
  autoLockBtnTxt: {
    color: "#8b96ab",
    fontSize: 12,
    fontWeight: "600",
  },
  autoLockBtnTxtActive: {
    color: "#071018",
  },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    paddingVertical: 16,
    borderBottomWidth: 1,
    borderBottomColor: "#22304a",
  },
  rowText: { color: "#e8edf7", fontSize: 14 },
  rowVal: { color: "#8b96ab", fontSize: 14 },
  tabs: {
    flexDirection: "row", borderTopWidth: 1, borderColor: "#22304a", backgroundColor: "#0d1119",
    paddingTop: 6, paddingHorizontal: 4,
  },
  tab: { flex: 1, minHeight: 58, alignItems: "center", justifyContent: "center", paddingHorizontal: 2, borderRadius: 12 },
  tabOn: { backgroundColor: "#132033" },
  tabIcon: { color: "#8b96ab", fontSize: 16, fontWeight: "700", marginBottom: 2 },
  tabTxt: { color: "#8b96ab", fontSize: 11, fontWeight: "700" },
  tabTxtOn: { color: "#5ee6ff" },
  modalWrap: {
    position: "absolute", left: 0, right: 0, top: 0, bottom: 0,
    backgroundColor: "rgba(7,9,15,0.88)", justifyContent: "center", padding: 20,
  },
  modal: {
    backgroundColor: "#131a26", borderRadius: 20, padding: 20, borderWidth: 1, borderColor: "#5ee6ff",
  },
});
