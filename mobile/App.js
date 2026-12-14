import "react-native-get-random-values";
import React, { useEffect, useState } from "react";
import {
  SafeAreaView, View, Text, TextInput, TouchableOpacity, ScrollView,
  StyleSheet, Alert, StatusBar, Share, ActivityIndicator,
} from "react-native";
import * as Clipboard from "expo-clipboard";
import QRCode from "react-native-qrcode-svg";
import { api } from "./src/api";
import { saveWif, loadWif, clearWif } from "./src/store";
import {
  randomPriv, privToPub, hash160, addrFromPub, wifEncode, wifDecode,
  addrToPkh, b2hex, buildSendTx, spkP2pkh,
} from "./src/alphacrypto";
import {
  subscribe, loadSession, startMining, stopMining, formatLeft, rateText,
} from "./src/mineService";

const keyFromWif = (wif) => {
  const priv = wifDecode(wif);
  const pub = privToPub(priv);
  return { priv, pub, pkh: hash160(pub), addr: addrFromPub(pub), wif };
};

export default function App() {
  const [tab, setTab] = useState("wallet");
  const [key, setKey] = useState(null);
  const [ready, setReady] = useState(false);
  const [height, setHeight] = useState(null);
  const [freshKey, setFreshKey] = useState(null);

  useEffect(() => {
    loadWif().then((w) => {
      if (w) {
        try { setKey(keyFromWif(w)); } catch (e) {}
      }
      setReady(true);
    });
    loadSession();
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
    const k = keyFromWif(wifEncode(randomPriv()));
    await saveWif(k.wif);
    setKey(k);
    setFreshKey(k.wif);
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
            : <MineScreen key_={key} onNeedWallet={() => setTab("wallet")} />}
        </ScrollView>
      )}
      <View style={s.tabs}>
        <Tab id="wallet" label="Wallet" on={tab === "wallet"} press={() => setTab("wallet")} />
        <Tab id="mine" label="Mining" on={tab === "mine"} press={() => setTab("mine")} />
      </View>
      {!!freshKey && (
        <View style={s.modalWrap}>
          <View style={s.modal}>
            <Text style={s.h}>Save this backup key</Text>
            <Text style={s.dim}>This is the only way back into the wallet. Write it down. Anyone with this key can spend the coins.</Text>
            <Text style={s.wif} selectable>{freshKey}</Text>
            <Btn label="Copy key" onPress={() => Clipboard.setStringAsync(freshKey)} ghost />
            <Btn label="I have saved it" onPress={() => setFreshKey(null)} />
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
  const [wifIn, setWifIn] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [bal, setBal] = useState(null);
  const [showKey, setShowKey] = useState(false);
  const [to, setTo] = useState("");
  const [amt, setAmt] = useState("");
  const [sendOpen, setSendOpen] = useState(false);
  const [status, setStatus] = useState("");

  const refresh = async () => {
    if (!key_) return;
    try {
      const u = await api.utxos(key_.addr);
      const myspk = b2hex(spkP2pkh(key_.pkh));
      const mine = (u.utxos || []).filter((x) => x.scriptPubKey === myspk);
      setBal(mine.reduce((a, x) => a + x.amount, 0));
    } catch (e) { setBal(null); }
  };
  useEffect(() => { refresh(); }, [key_]);

  const importKey = async () => {
    try {
      const k = keyFromWif(wifIn.trim());
      await saveWif(k.wif);
      setKey(k);
      setWifIn("");
      setShowImport(false);
    } catch (e) { Alert.alert("That key could not be read", e.message); }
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
      const dest = addrToPkh(to.trim());
      const u = await api.utxos(key_.addr);
      const raw = buildSendTx(u.utxos || [], key_, dest, sats);
      const r = await api.broadcast(raw);
      if (r.error) throw new Error(r.error.message || r.error);
      setStatus("Sent");
      setAmt("");
      setTimeout(refresh, 4000);
    } catch (e) { setStatus(e.message); }
  };

  const wipe = () => Alert.alert(
    "Remove this wallet from the phone?",
    "Mining stops using this address. The backup key is the only way to restore it.",
    [{ text: "Cancel", style: "cancel" }, {
      text: "Remove", style: "destructive",
      onPress: async () => { await clearWif(); setKey(null); setBal(null); setShowKey(false); },
    }]
  );

  if (!key_) {
    return (
      <View>
        <View style={s.hero}>
          <Text style={s.kicker}>ON THIS PHONE</Text>
          <Text style={s.h1}>Create a wallet</Text>
          <Text style={s.dim}>The key is made here and stays here. Mining pays this address.</Text>
          <Btn label="Create wallet" onPress={onCreate} />
          <Btn label={showImport ? "Hide import" : "I already have a key"} ghost onPress={() => setShowImport((v) => !v)} />
          {showImport && (
            <View>
              <TextInput
                style={s.in}
                placeholder="Backup key"
                placeholderTextColor="#5a6478"
                value={wifIn}
                onChangeText={setWifIn}
                autoCapitalize="none"
                autoCorrect={false}
                secureTextEntry
              />
              <Btn label="Import wallet" onPress={importKey} />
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
        <Text style={s.dim}>Keep the key offline. The phone can be lost.</Text>
        {showKey ? <Text style={s.wif} selectable>{key_.wif}</Text> : null}
        <Btn label={showKey ? "Hide backup key" : "Show backup key"} ghost onPress={() => setShowKey((v) => !v)} />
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

  if (!key_) {
    return (
      <View style={s.hero}>
        <Text style={s.kicker}>MINING</Text>
        <Text style={s.h1}>A wallet comes first</Text>
        <Text style={s.dim}>Shares and coins are credited to the address this phone creates.</Text>
        <Btn label="Open wallet" onPress={onNeedWallet} />
      </View>
    );
  }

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

  return (
    <View>
      <View style={s.hero}>
        <Text style={s.kicker}>POOL MINING</Text>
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
        <Step n="1" t="Create the wallet and save the backup key." />
        <Step n="2" t="Tap Start. Android shows an Alpha mining notification." />
        <Step n="3" t="The screen can turn off. Leave that notification. Swiping the app away stops mining." />
        <Step n="4" t="After 24 hours, open the app and tap again." />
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
});
