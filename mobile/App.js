import "react-native-get-random-values";
import React, { useEffect, useState } from "react";
import {
  SafeAreaView, View, Text, TextInput, TouchableOpacity, ScrollView,
  StyleSheet, Alert, StatusBar, Share, ActivityIndicator,
} from "react-native";
import * as Clipboard from "expo-clipboard";
import * as SecureStore from "expo-secure-store";
import QRCode from "react-native-qrcode-svg";
import { api } from "./src/api";
import { saveSeed, loadSeed, clearSeed } from "./src/store";
import { buildSegwitSend } from "./src/alphacrypto";
import { newMnemonic, addrToSpk } from "./src/hd";
import { hybridFromMnemonic, buildHybridSend } from "./src/pqwallet";
import {
  subscribe, loadSession, loadThreads, setThreads, loadPool, setPool, startMining, stopMining, formatLeft, rateText,
} from "./src/mineService";
import { CameraView, useCameraPermissions } from "expo-camera";
import { loadAgents, addAgent, removeAgent, agentApi, pairWithCode, parsePairPayload } from "./src/devices";
import { subscribeToTopics } from "./src/notifications";
import { authenticate, requestBiometric } from "./src/biometric";
import PortfolioScreen from "./src/portfolio";
import HistoryScreen from "./src/history";
import NodeMonitorScreen from "./src/nodeMonitor";
import MiningDashboardScreen from "./src/miningDashboard";

export default function App() {
  const [tab, setTab] = useState("portfolio");
  const [key, setKey] = useState(null);
  const [ready, setReady] = useState(false);
  const [height, setHeight] = useState(null);
  const [freshWords, setFreshWords] = useState(null);
  const [biometricEnabled, setBiometricEnabled] = useState(false);

  useEffect(() => {
    loadSeed().then((saved) => {
      if (saved) {
        try { setKey(hybridFromMnemonic(saved.mnemonic, saved.pass)); } catch (e) {}
      }
      setReady(true);
    });
    loadSession();
    loadThreads();
    loadPool();
    // Setup notifications
    subscribeToTopics().catch(console.error);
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

  const create = async () => {
    const phrase = newMnemonic();
    const k = hybridFromMnemonic(phrase, "");
    await saveSeed(k.mnemonic, "");
    setKey(k);
    setFreshWords(k.mnemonic);
  };

  const handleBiometric = async () => {
    const ok = await requestBiometric();
    if (ok) {
      setBiometricEnabled(true);
      Alert.alert("Biometric enabled", "You can now use fingerprint or face to unlock the wallet.");
    }
  };

  return (
    <SafeAreaView style={s.root}>
      <StatusBar barStyle="light-content" backgroundColor="#07090f" />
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
      ) : (
        <ScrollView style={{ flex: 1 }} contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
          {tab === "portfolio" && <PortfolioScreen key_={key} onNavigate={setTab} />}
          {tab === "wallet" && <WalletScreen key_={key} setKey={setKey} onCreate={create} biometricEnabled={biometricEnabled} />}
          {tab === "mining" && <MiningDashboardScreen key_={key} />}
          {tab === "devices" && <DevicesScreen />}
          {tab === "node" && <NodeMonitorScreen />}
          {tab === "history" && <HistoryScreen key_={key} />}
          {tab === "settings" && <SettingsScreen biometricEnabled={biometricEnabled} onBiometric={handleBiometric} />}
        </ScrollView>
      )}
      <View style={s.tabs}>
        <Tab id="portfolio" label="Portfolio" on={tab === "portfolio"} press={() => setTab("portfolio")} />
        <Tab id="wallet" label="Wallet" on={tab === "wallet"} press={() => setTab("wallet")} />
        <Tab id="mining" label="Mining" on={tab === "mining"} press={() => setTab("mining")} />
        <Tab id="devices" label="Devices" on={tab === "devices"} press={() => setTab("devices")} />
        <Tab id="node" label="Node" on={tab === "node"} press={() => setTab("node")} />
        <Tab id="history" label="History" on={tab === "history"} press={() => setTab("history")} />
        <Tab id="settings" label="Settings" on={tab === "settings"} press={() => setTab("settings")} />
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
    </SafeAreaView>
  );
}

function Tab({ label, on, press }) {
  return (
    <TouchableOpacity style={[s.tab, on && s.tabOn]} onPress={press} activeOpacity={0.8}>
      <Text style={[s.tabTxt, on && s.tabTxtOn]}>{label}</Text>
    </TouchableOpacity>
  );
}

function WalletScreen({ key_, setKey, onCreate, biometricEnabled }) {
  const [wordsIn, setWordsIn] = useState("");
  const [passIn, setPassIn] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [bal, setBal] = useState(null);
  const [showSeed, setShowSeed] = useState(false);
  const [to, setTo] = useState("");
  const [amt, setAmt] = useState("");
  const [sendOpen, setSendOpen] = useState(false);
  const [status, setStatus] = useState("");
  const [authRequired, setAuthRequired] = useState(false);

  const refresh = async () => {
    if (!key_) return;
    try {
      const addrs = [key_.addr, key_.hybrid].filter(Boolean).join(",");
      const b = await api.balances(addrs);
      let sum = 0;
      for (const ad of [key_.addr, key_.hybrid]) {
        const row = (ad && (b[ad] || b[ad.toLowerCase()])) || {};
        sum += Number(row.balance || 0);
      }
      setBal(sum);
    } catch (e) { setBal(null); }
  };
  useEffect(() => { refresh(); }, [key_]);

  const importSeed = async () => {
    try {
      const k = hybridFromMnemonic(wordsIn, passIn);
      await saveSeed(k.mnemonic, passIn.trim());
      setKey(k);
      setWordsIn("");
      setPassIn("");
      setShowImport(false);
    } catch (e) { Alert.alert("Those words could not be read", e.message); }
  };

  const copyAddr = async () => {
    await Clipboard.setStringAsync(key_.hybrid || key_.addr);
    setStatus("Address copied");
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
      const fee = 1000;
      const sats = Math.round(Number(row.balance || 0) * 1e8) - fee;
      if (sats <= 0) throw new Error("No coins on the previous address");
      const u = await api.utxos(key_.addr);
      const raw = buildSegwitSend(u.utxos || [], key_, addrToSpk(key_.hybrid), sats, u.height || 0, fee);
      const r = await api.broadcast(raw);
      if (r.error) throw new Error(typeof r.error === "string" ? r.error : "move failed");
      setStatus("Moved to the quantum address");
      setTimeout(refresh, 4000);
    } catch (e) { setStatus(e.message); }
  };

  const send = async () => {
    if (!(await requireAuth())) return;

    setStatus("Building the transaction…");
    try {
      const sats = Math.round(parseFloat(amt) * 1e8);
      if (!sats || sats <= 0) throw new Error("Enter an amount");
      const dest = addrToSpk(to.trim());
      const u = await api.utxos(key_.addr);
      let raw;
      try {
        raw = buildSegwitSend(u.utxos || [], key_, dest, sats, u.height || 0);
      } catch (e) {
        if (!key_.hybrid) throw e;
        const q = await api.utxos(key_.hybrid);
        raw = buildHybridSend(q.utxos || [], key_, dest, sats, q.height || 0, 8000);
      }
      const r = await api.broadcast(raw);
      if (r.error) throw new Error(typeof r.error === "string" ? r.error : (r.error.message || "send failed"));
      setStatus("Sent");
      setAmt("");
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
          <Btn label="Create wallet" onPress={onCreate} />
          <Btn label={showImport ? "Hide restore" : "I already have 12 words"} ghost onPress={() => setShowImport((v) => !v)} />
          {showImport && (
            <View>
              <TextInput
                style={[s.in, { minHeight: 88 }]}
                placeholder="twelve words from the website wallet"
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
              <Btn label="Open wallet" onPress={importSeed} />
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
        <Text style={s.fine}>{bal === null ? "Could not reach the network" : bal.toFixed(8) + " ALPHA"}</Text>
      </View>
      <View style={s.card}>
        <Text style={s.h}>Receive</Text>
        <Text style={s.fine}>Quantum address</Text>
        <Text style={s.addr} selectable>{key_.hybrid || key_.addr}</Text>
        <View style={s.qrWrap}>
          <QRCode value={key_.hybrid || key_.addr} size={168} backgroundColor="#ffffff" color="#07090f" />
        </View>
        <Text style={s.fine}>Previous address, still spendable</Text>
        <Text style={s.addr} selectable>{key_.addr}</Text>
        <Btn label="Copy quantum address" onPress={copyAddr} />
        <Btn label="Share address" ghost onPress={() => Share.share({ message: key_.hybrid || key_.addr })} />
        <Btn label="Move previous coins here" ghost onPress={moveOld} />
        {!!status && <Text style={s.status}>{status}</Text>}
      </View>
      <View style={s.card}>
        <Text style={s.h}>Send</Text>
        {!sendOpen ? <Btn label="Send ALPHA" ghost onPress={() => setSendOpen(true)} /> : (
          <View>
            <TextInput style={s.in} placeholder="To address" placeholderTextColor="#5a6478"
              value={to} onChangeText={setTo} autoCapitalize="none" autoCorrect={false} />
            <TextInput style={s.in} placeholder="Amount" placeholderTextColor="#5a6478"
              value={amt} onChangeText={setAmt} keyboardType="decimal-pad" />
            <Btn label="Send" onPress={send} />
          </View>
        )}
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
        <TouchableOpacity onPress={wipe} style={s.textBtn}>
          <Text style={s.dangerTxt}>Remove wallet from this phone</Text>
        </TouchableOpacity>
      </View>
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

  const pair = async (forced) => {
    setMsg("Checking agent…");
    try {
      const baseUrl = ((forced && forced.url) || urlIn).trim().replace(/\/+$/, "");
      const code = ((forced && forced.code) || codeIn).trim();
      const label = ((forced && forced.name) || nameIn).trim();
      let token = tokenIn.trim();
      if (!token && code) {
        const paired = await pairWithCode(baseUrl, code);
        token = paired.token;
      }
      const probe = { baseUrl, token };
      await agentApi.info(probe);
      await addAgent(label, probe.baseUrl, probe.token);
      setNameIn(""); setUrlIn(""); setTokenIn(""); setCodeIn(""); setShowAdd(false); setScanning(false); setMsg("");
      refresh();
    } catch (e) { setMsg("Could not reach agent: " + e.message); }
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
                        {m === "miner" && met && met.cpu != null ? ` · ${Number(met.cpu).toFixed(0)}% cpu` : ""}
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

function SettingsScreen({ biometricEnabled, onBiometric }) {
  const [pinEnabled, setPinEnabled] = useState(false);
  const [autoLockMinutes, setAutoLockMinutes] = useState(5);
  const [showPinSetup, setShowPinSetup] = useState(false);
  const [newPin, setNewPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");

  const setupPin = () => {
    if (newPin.length < 4) {
      Alert.alert("Invalid PIN", "PIN must be at least 4 digits");
      return;
    }
    if (newPin !== confirmPin) {
      Alert.alert("PIN mismatch", "PINs do not match");
      return;
    }
    // Save PIN to secure storage
    SecureStore.setItemAsync("alpha_pin", newPin);
    setPinEnabled(true);
    setShowPinSetup(false);
    setNewPin("");
    setConfirmPin("");
    Alert.alert("PIN enabled", "Your wallet is now protected with a PIN");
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
        <TouchableOpacity onPress={() => setShowPinSetup(!showPinSetup)} style={s.row}>
          <Text style={s.rowText}>PIN protection</Text>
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
                onPress={() => setAutoLockMinutes(m)}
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
        <Text style={s.fine}>Version 1.3.0</Text>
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
  scroll: { padding: 16, paddingBottom: 28 },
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
  dangerTxt: { color: "#ff5d6c", fontSize: 14, fontWeight: "600" },
  status: { color: "#5ee6ff", marginTop: 10, fontSize: 13, lineHeight: 18 },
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
    paddingBottom: 4,
  },
  tab: { flex: 1, minHeight: 48, alignItems: "center", justifyContent: "center" },
  tabOn: { borderTopWidth: 2, borderTopColor: "#5ee6ff" },
  tabTxt: { color: "#5a6478", fontSize: 11, fontWeight: "700" },
  tabTxtOn: { color: "#5ee6ff" },
  modalWrap: {
    position: "absolute", left: 0, right: 0, top: 0, bottom: 0,
    backgroundColor: "rgba(7,9,15,0.88)", justifyContent: "center", padding: 20,
  },
  modal: {
    backgroundColor: "#131a26", borderRadius: 20, padding: 20, borderWidth: 1, borderColor: "#5ee6ff",
  },
});
