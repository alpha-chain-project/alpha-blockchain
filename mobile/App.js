import "react-native-get-random-values";
import React, { useEffect, useState } from "react";
import {
  SafeAreaView, View, Text, TextInput, TouchableOpacity, ScrollView,
  StyleSheet, Alert, StatusBar, Share, ActivityIndicator,
} from "react-native";
import * as Clipboard from "expo-clipboard";
import QRCode from "react-native-qrcode-svg";
import { api } from "./src/api";
import { saveSeed, loadSeed, clearSeed } from "./src/store";
import { buildSegwitSend } from "./src/alphacrypto";
import { newMnemonic, walletFromMnemonic, addrToSpk } from "./src/hd";
import {
  subscribe, loadSession, loadThreads, setThreads, loadPool, setPool, startMining, stopMining, formatLeft, rateText,
} from "./src/mineService";
import { loadAgents, addAgent, removeAgent, agentApi } from "./src/devices";

export default function App() {
  const [tab, setTab] = useState("wallet");
  const [key, setKey] = useState(null);
  const [ready, setReady] = useState(false);
  const [height, setHeight] = useState(null);
  const [freshWords, setFreshWords] = useState(null);

  useEffect(() => {
    loadSeed().then((saved) => {
      if (saved) {
        try { setKey(walletFromMnemonic(saved.mnemonic, saved.pass)); } catch (e) {}
      }
      setReady(true);
    });
    loadSession();
    loadThreads();
    loadPool();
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
    const k = walletFromMnemonic(phrase, "");
    await saveSeed(k.mnemonic, "");
    setKey(k);
    setFreshWords(k.mnemonic);
  };

  return (
    <SafeAreaView style={s.root}>
      <StatusBar barStyle="light-content" backgroundColor="#07090f" />
      <View style={s.header}>
        <View>
          <Text style={s.brand}>Alpha</Text>
          <Text style={s.brandSub}>Wallet and mining</Text>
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
          {tab === "wallet"
            ? <WalletScreen key_={key} setKey={setKey} onCreate={create} />
            : tab === "devices"
              ? <DevicesScreen />
              : <MineScreen key_={key} onNeedWallet={() => setTab("wallet")} />}
        </ScrollView>
      )}
      <View style={s.tabs}>
        <Tab id="wallet" label="Wallet" on={tab === "wallet"} press={() => setTab("wallet")} />
        <Tab id="mine" label="Mining" on={tab === "mine"} press={() => setTab("mine")} />
        <Tab id="devices" label="Devices" on={tab === "devices"} press={() => setTab("devices")} />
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

function WalletScreen({ key_, setKey, onCreate }) {
  const [wordsIn, setWordsIn] = useState("");
  const [passIn, setPassIn] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [bal, setBal] = useState(null);
  const [showSeed, setShowSeed] = useState(false);
  const [to, setTo] = useState("");
  const [amt, setAmt] = useState("");
  const [sendOpen, setSendOpen] = useState(false);
  const [status, setStatus] = useState("");

  const refresh = async () => {
    if (!key_) return;
    try {
      const b = await api.balances(key_.addr);
      const row = b[key_.addr] || b[key_.addr.toLowerCase()] || {};
      setBal(Number(row.balance || 0));
    } catch (e) { setBal(null); }
  };
  useEffect(() => { refresh(); }, [key_]);

  const importSeed = async () => {
    try {
      const k = walletFromMnemonic(wordsIn, passIn);
      await saveSeed(k.mnemonic, passIn.trim());
      setKey(k);
      setWordsIn("");
      setPassIn("");
      setShowImport(false);
    } catch (e) { Alert.alert("Those words could not be read", e.message); }
  };

  const copyAddr = async () => {
    await Clipboard.setStringAsync(key_.addr);
    setStatus("Address copied");
  };

  const send = async () => {
    setStatus("Building the transaction…");
    try {
      const sats = Math.round(parseFloat(amt) * 1e8);
      if (!sats || sats <= 0) throw new Error("Enter an amount");
      const dest = addrToSpk(to.trim());
      const u = await api.utxos(key_.addr);
      const raw = buildSegwitSend(u.utxos || [], key_, dest, sats, u.height || 0);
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
        <Text style={s.addr} selectable>{key_.addr}</Text>
        <View style={s.qrWrap}>
          <QRCode value={key_.addr} size={168} backgroundColor="#ffffff" color="#07090f" />
        </View>
        <Btn label="Copy address" onPress={copyAddr} />
        <Btn label="Share address" ghost onPress={() => Share.share({ message: key_.addr })} />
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
        <Btn label={showSeed ? "Hide 12 words" : "Show 12 words"} ghost onPress={() => setShowSeed((v) => !v)} />
        <TouchableOpacity onPress={wipe} style={s.textBtn}>
          <Text style={s.dangerTxt}>Remove wallet from this phone</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

function MineScreen({ key_, onNeedWallet }) {
  const [mine, setMine] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);

  useEffect(() => subscribe(setMine), []);
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);

  const pool = !mine || mine.pool !== false;

  const running = !!(mine && mine.running);
  const until = mine ? mine.until : 0;
  const left = until > now ? until - now : 0;
  const sessionOpen = until > now;
  const primary = running ? "Stop mining" : (sessionOpen ? "Resume mining" : "Start 24-hour mining");

  const press = async () => {
    if (running) { await stopMining(); return; }
    setBusy(true);
    try { await startMining(key_.addr); }
    catch (e) { Alert.alert("Mining did not start", e.message); }
    setBusy(false);
  };

  if (!key_) {
    return (
      <View>
        <ModePicker pool={pool} />
        <View style={s.hero}>
          <Text style={s.kicker}>MINING</Text>
          <Text style={s.h1}>A wallet comes first</Text>
          <Text style={s.dim}>Coins are paid to the same alpha1 address as the website wallet. Pool mining is the way a phone earns.</Text>
          <Btn label="Open wallet" onPress={onNeedWallet} />
        </View>
      </View>
    );
  }

  return (
    <View>
      <ModePicker pool={pool} />
      <View style={s.hero}>
        <Text style={s.kicker}>{pool ? "POOL MINING" : "SOLO"}</Text>
        <Text style={s.h1}>{running ? rateText(mine.rate) : "Ready"}</Text>
        <Text style={s.dim}>
          {running
            ? "This session ends in " + formatLeft(left) + ". One tap each day keeps it going."
            : sessionOpen
              ? "This session is still open for " + formatLeft(left) + "."
              : "One tap runs the phone for 24 hours. When that ends, tap again."}
        </Text>
        <Btn label={busy ? "Starting…" : primary} onPress={press} danger={running} disabled={busy} />
      </View>
      <ThreadCard mine={mine} />
      <View style={s.meters}>
        <Meter k="Hashrate" v={mine ? rateText(mine.rate) : "—"} />
        <Meter k="Hashes" v={mine ? Number(mine.hashes).toLocaleString() : "0"} />
        <Meter k="Shares ok" v={mine ? String(mine.shares) : "0"} />
        <Meter k="Blocks" v={mine ? String(mine.blocks) : "0"} />
      </View>
      <View style={s.card}>
        <Text style={s.h}>Pool pending</Text>
        <Text style={s.pending}>{(mine && mine.pending ? mine.pending : 0).toFixed(8)} ALPHA</Text>
        <Text style={s.dim}>Shares are tickets for this round. Coins appear here after the pool finds a block, then on the wallet once they are paid.</Text>
        <Text style={s.status}>{mine ? mine.status : ""}</Text>
      </View>
      <View style={s.card}>
        <Text style={s.h}>Paying</Text>
        <Text style={s.addr} selectable>{key_.addr}</Text>
      </View>
      <View style={s.card}>
        <Text style={s.h}>On this phone</Text>
        <Step n="1" t="Create the wallet, or open it with the same 12 words as the website. Write them down." />
        <Step n="2" t="Leave Pool mining selected. Set threads, then tap Start." />
        <Step n="3" t="The screen can turn off. Leave that notification. Swiping the app away stops mining." />
        <Step n="4" t="After 24 hours, open the app and tap again." />
      </View>
    </View>
  );
}

const MODULE_LABELS = { node: "Node", miner: "Miner", validator: "Validator", web: "Website" };

function DevicesScreen() {
  const [agents, setAgents] = useState([]);
  const [status, setStatus] = useState({});   // agentId -> status payload | {error}
  const [busy, setBusy] = useState({});
  const [showAdd, setShowAdd] = useState(false);
  const [nameIn, setNameIn] = useState("");
  const [urlIn, setUrlIn] = useState("");
  const [tokenIn, setTokenIn] = useState("");
  const [msg, setMsg] = useState("");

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

  const pair = async () => {
    setMsg("Checking agent…");
    try {
      const probe = { baseUrl: urlIn.trim().replace(/\/+$/, ""), token: tokenIn.trim() };
      await agentApi.info(probe);
      await addAgent(nameIn.trim(), probe.baseUrl, probe.token);
      setNameIn(""); setUrlIn(""); setTokenIn(""); setShowAdd(false); setMsg("");
      refresh();
    } catch (e) { setMsg("Could not reach agent: " + e.message); }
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
        <Btn label={showAdd ? "Close" : "Pair a device"} ghost={!showAdd} onPress={() => setShowAdd((v) => !v)} />
        {showAdd && (
          <View>
            <TextInput style={s.in} placeholder="Name (e.g. Home PC)" placeholderTextColor="#5a6478"
              value={nameIn} onChangeText={setNameIn} autoCapitalize="none" />
            <TextInput style={s.in} placeholder="Agent URL (http://192.168.1.5:8787)" placeholderTextColor="#5a6478"
              value={urlIn} onChangeText={setUrlIn} autoCapitalize="none" autoCorrect={false} />
            <TextInput style={s.in} placeholder="Pairing token" placeholderTextColor="#5a6478"
              value={tokenIn} onChangeText={setTokenIn} autoCapitalize="none" autoCorrect={false} secureTextEntry />
            <Text style={s.fine}>Find these in the agent app → Settings → Mobile pairing.</Text>
            <Btn label="Pair" onPress={pair} />
          </View>
        )}
        {!!msg && <Text style={s.status}>{msg}</Text>}
      </View>
      {agents.length === 0 && (
        <View style={s.card}>
          <Text style={s.h}>No devices paired</Text>
          <Text style={s.dim}>Install the ALPHA Node Agent on your PC or Mac, then pair it here with the URL and token from its Settings tab.</Text>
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
                        {m === "node" && met ? `h${met.height} · ${met.connections}p` : ""}
                        {m === "miner" && met ? `${(met.pending_alpha || 0).toFixed(1)} pend` : ""}
                        {m === "validator" && met ? `${met.validators ?? "?"} val` : ""}
                        {m === "web" && met ? `http ${met.http_status}` : ""}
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

function ModePicker({ pool }) {
  return (
    <View style={s.card}>
      <Text style={s.h}>Choose mining</Text>
      <TouchableOpacity style={[s.mode, pool && s.modeOn]} onPress={() => setPool(true)} activeOpacity={0.85}>
        <Text style={s.modeTitle}>{pool ? "● Pool mining" : "Pool mining"}</Text>
        <Text style={s.dim}>Share with the pool. This is how a phone gets coins. Your own block can take many days.</Text>
      </TouchableOpacity>
      <TouchableOpacity style={[s.mode, !pool && s.modeOn]} onPress={() => setPool(false)} activeOpacity={0.85}>
        <Text style={s.modeTitle}>{pool ? "Solo" : "● Solo"}</Text>
        <Text style={s.dim}>No pool. Only a full block pays this phone.</Text>
      </TouchableOpacity>
    </View>
  );
}

function ThreadCard({ mine }) {
  const threads = mine && mine.threads ? mine.threads : 1;
  const cores = mine && mine.cores ? mine.cores : 1;
  const [draft, setDraft] = useState(String(threads));
  useEffect(() => { setDraft(String(threads)); }, [threads]);
  return (
    <View style={s.card}>
      <Text style={s.h}>Threads</Text>
      <Text style={s.dim}>
        How hard this phone should mine. It has {cores} {cores === 1 ? "core" : "cores"}. 1 stays cool. {cores > 1 ? "Up to " + Math.min(cores, 8) + " uses more of the phone." : ""}
      </Text>
      <View style={s.threadRow}>
        <TouchableOpacity style={s.stepBtn} onPress={() => setThreads(threads - 1)} activeOpacity={0.8}>
          <Text style={s.stepBtnTxt}>−</Text>
        </TouchableOpacity>
        <TextInput
          style={s.threadIn}
          value={draft}
          onChangeText={setDraft}
          onEndEditing={() => setThreads(draft)}
          keyboardType="number-pad"
          maxLength={1}
          selectTextOnFocus
        />
        <TouchableOpacity style={s.stepBtn} onPress={() => setThreads(threads + 1)} activeOpacity={0.8}>
          <Text style={s.stepBtnTxt}>+</Text>
        </TouchableOpacity>
      </View>
    </View>
  );
}

function Meter({ k, v }) {
  return (
    <View style={s.meter}>
      <View style={s.meterIn}>
        <Text style={s.meterV}>{v}</Text>
        <Text style={s.meterK}>{k}</Text>
      </View>
    </View>
  );
}

function Step({ n, t }) {
  return (
    <View style={s.step}>
      <Text style={s.stepN}>{n}</Text>
      <Text style={s.stepT}>{t}</Text>
    </View>
  );
}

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
  root: { flex: 1, backgroundColor: "#07090f" },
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
  meters: { flexDirection: "row", flexWrap: "wrap", marginTop: 12, marginHorizontal: -4 },
  meter: { width: "50%", padding: 4 },
  meterIn: {
    backgroundColor: "#131a26", borderRadius: 16, padding: 14,
    borderWidth: 1, borderColor: "#22304a", minHeight: 78, justifyContent: "center",
  },
  meterV: {
    color: "#e8edf7", fontSize: 18, fontWeight: "700",
  },
  meterK: { color: "#8b96ab", fontSize: 12, marginTop: 2 },
  pending: { color: "#e8edf7", fontSize: 22, fontWeight: "700" },
  mode: {
    marginTop: 10, borderRadius: 14, borderWidth: 1, borderColor: "#22304a",
    backgroundColor: "#07090f", padding: 14,
  },
  modeOn: { borderColor: "#5ee6ff", backgroundColor: "#102028" },
  modeTitle: { color: "#e8edf7", fontSize: 18, fontWeight: "700" },
  threadRow: { flexDirection: "row", alignItems: "center", marginTop: 14 },
  stepBtn: {
    width: 52, height: 52, borderRadius: 14, backgroundColor: "#07090f",
    borderWidth: 1, borderColor: "#22304a", alignItems: "center", justifyContent: "center",
  },
  stepBtnTxt: { color: "#5ee6ff", fontSize: 28, fontWeight: "600", lineHeight: 32 },
  threadIn: {
    flex: 1, marginHorizontal: 10, height: 52, borderRadius: 14,
    backgroundColor: "#07090f", borderWidth: 1, borderColor: "#22304a",
    color: "#e8edf7", fontSize: 22, fontWeight: "700", textAlign: "center",
  },
  step: { flexDirection: "row", marginTop: 10, alignItems: "flex-start" },
  stepN: {
    width: 22, height: 22, borderRadius: 11, backgroundColor: "#1a2334", color: "#5ee6ff",
    textAlign: "center", lineHeight: 22, fontWeight: "700", fontSize: 12, marginRight: 10,
  },
  stepT: { color: "#8b96ab", fontSize: 14, lineHeight: 20, flex: 1 },
  tabs: {
    flexDirection: "row", borderTopWidth: 1, borderColor: "#22304a", backgroundColor: "#0d1119",
    paddingBottom: 4,
  },
  tab: { flex: 1, minHeight: 56, alignItems: "center", justifyContent: "center" },
  tabOn: { borderTopWidth: 2, borderTopColor: "#5ee6ff" },
  tabTxt: { color: "#5a6478", fontSize: 15, fontWeight: "700" },
  tabTxtOn: { color: "#5ee6ff" },
  modalWrap: {
    position: "absolute", left: 0, right: 0, top: 0, bottom: 0,
    backgroundColor: "rgba(7,9,15,0.88)", justifyContent: "center", padding: 20,
  },
  modal: {
    backgroundColor: "#131a26", borderRadius: 20, padding: 20, borderWidth: 1, borderColor: "#5ee6ff",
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
});
