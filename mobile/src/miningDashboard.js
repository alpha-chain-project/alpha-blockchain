// miningDashboard.js — Pool is the default. Solo stays available.
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ActivityIndicator, TouchableOpacity } from "react-native";
import { api } from "./api";
import {
  subscribe, loadThreads, setThreads, loadPool, setPool, startMining, stopMining, formatLeft, rateText,
} from "./mineService";
import { LineChart } from "./charts";
import { loadAgents, agentApi } from "./devices";

export default function MiningDashboardScreen({ key_ }) {
  const [loading, setLoading] = useState(true);
  const [poolStats, setPoolStats] = useState(null);
  const [networkStats, setNetworkStats] = useState(null);
  const [mine, setMine] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);
  const [hashrateHistory, setHashrateHistory] = useState([0]);
  const [agents, setAgents] = useState([]);
  const [agentStatus, setAgentStatus] = useState({});
  const [chartW, setChartW] = useState(280);

  useEffect(() => {
    loadPool();
    loadThreads();
    loadStats();
    refreshAgents();
    const id = setInterval(loadStats, 15000);
    const agentId = setInterval(refreshAgents, 10000);
    return () => { clearInterval(id); clearInterval(agentId); };
  }, []);

  useEffect(() => {
    const unsub = subscribe(setMine);
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => { unsub(); clearInterval(id); };
  }, []);

  const pool = !mine || mine.pool !== false;
  const running = !!(mine && mine.running);
  const until = mine ? mine.until : 0;
  const left = until > now ? until - now : 0;
  const sessionOpen = until > now;
  const threads = mine ? mine.threads : 1;
  const cores = mine ? mine.cores : 1;
  const primary = running ? "Stop mining" : (sessionOpen ? "Resume mining" : "Start 24-hour mining");

  const press = async () => {
    if (running) { await stopMining(); return; }
    setBusy(true);
    try { await startMining(key_.hybrid || key_.addr); }
    catch (e) { alert("Mining did not start: " + e.message); }
    setBusy(false);
  };

  const choosePool = async (on) => {
    if (running && on !== pool) await stopMining();
    await setPool(on);
  };

  const loadStats = async () => {
    try {
      const [p, net] = await Promise.all([
        api.poolinfo(key_ ? (key_.hybrid || key_.addr) : undefined),
        api.stats(),
      ]);
      setPoolStats(p);
      setNetworkStats(net);
      setHashrateHistory((prev) => {
        const updated = [...prev, net.hashrate || 0];
        return updated.length > 30 ? updated.slice(-30) : updated;
      });
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  const refreshAgents = async () => {
    const list = await loadAgents();
    setAgents(list);
    const out = {};
    await Promise.all(list.map(async (a) => {
      try { out[a.id] = await agentApi.status(a); }
      catch (e) { out[a.id] = { error: e.message }; }
    }));
    setAgentStatus(out);
  };

  return (
    <View style={s.root}>
      <View style={s.hero}>
        <Text style={s.kicker}>PHONE MINING</Text>
        <Text style={s.title}>{running ? rateText(mine.rate) : "Ready"}</Text>
        <Text style={s.sub}>
          {running
            ? ((pool ? "Pool" : "Solo") + " · " + threads + " threads · " + formatLeft(left) + " left")
            : sessionOpen
              ? "Session still open for " + formatLeft(left) + "."
              : "Pool mining is selected. One tap runs for 24 hours."}
        </Text>
      </View>

      {!key_ ? (
        <View style={s.card}>
          <Text style={s.cardTitle}>Wallet required</Text>
          <Text style={s.dim}>Create or restore a wallet before mining. Rewards pay that alpha1 address.</Text>
        </View>
      ) : (
        <>
          <View style={s.card}>
            <Text style={s.cardTitle}>Mining mode</Text>
            <View style={s.modeRow}>
              <TouchableOpacity
                style={[s.modeBtn, pool && s.modeOn]}
                onPress={() => choosePool(true)}
                activeOpacity={0.85}
              >
                <Text style={[s.modeTitle, pool && s.modeTitleOn]}>Pool mining</Text>
                <Text style={[s.modeSub, pool && s.modeSubOn]}>Default. Shares earn ALPHA.</Text>
              </TouchableOpacity>
              <TouchableOpacity
                style={[s.modeBtn, !pool && s.modeOn, { marginRight: 0 }]}
                onPress={() => choosePool(false)}
                activeOpacity={0.85}
              >
                <Text style={[s.modeTitle, !pool && s.modeTitleOn]}>Solo</Text>
                <Text style={[s.modeSub, !pool && s.modeSubOn]}>Pays only if this phone finds a block.</Text>
              </TouchableOpacity>
            </View>
          </View>

          <View style={s.card}>
            <Text style={s.cardTitle}>Threads</Text>
            <Text style={s.dim}>This phone has {cores} CPU cores. More threads raise hashrate and battery use.</Text>
            <View style={s.threadRow}>
              <TouchableOpacity style={s.stepBtn} onPress={() => setThreads(threads - 1)} activeOpacity={0.8}>
                <Text style={s.stepBtnTxt}>−</Text>
              </TouchableOpacity>
              <Text style={s.threadVal}>{threads}</Text>
              <TouchableOpacity style={s.stepBtn} onPress={() => setThreads(threads + 1)} activeOpacity={0.8}>
                <Text style={s.stepBtnTxt}>+</Text>
              </TouchableOpacity>
            </View>
          </View>

          <TouchableOpacity
            style={[s.startBtn, running && s.stopBtn]}
            onPress={press}
            disabled={busy}
            activeOpacity={0.85}
          >
            <Text style={[s.startTxt, running && s.stopTxt]}>{busy ? "Starting…" : primary}</Text>
          </TouchableOpacity>

          {pool && (
            <View style={s.card}>
              <Text style={s.cardTitle}>Your pool account</Text>
              {loading && !poolStats ? <ActivityIndicator color="#5ee6ff" /> : poolStats ? (
                <>
                  <StatRow label="Pending ALPHA" value={Number(poolStats.pending_alpha || 0).toFixed(4)} />
                  <StatRow label="Paid ALPHA" value={Number(poolStats.paid_alpha || 0).toFixed(4)} />
                  <StatRow label="Miners in round" value={poolStats.miners_in_round} />
                  <StatRow label="Round shares" value={poolStats.round_shares_total} />
                </>
              ) : (
                <Text style={s.error}>Pool stats unavailable</Text>
              )}
            </View>
          )}

          <View style={s.card}>
            <Text style={s.cardTitle}>Network</Text>
            {networkStats ? (
              <>
                <StatRow label="Height" value={networkStats.height} />
                <StatRow label="Difficulty" value={Number(networkStats.difficulty || 0).toFixed(2)} />
                <StatRow label="Hashrate" value={(Number(networkStats.hashrate || 0) / 1000).toFixed(2) + " kH/s"} />
                <StatRow label="Peers" value={networkStats.connections} />
              </>
            ) : (
              <Text style={s.error}>Network stats unavailable</Text>
            )}
            <View onLayout={(e) => setChartW(Math.max(220, e.nativeEvent.layout.width))} style={{ marginTop: 12 }}>
              <LineChart data={hashrateHistory} color="#5ee6ff" height={110} width={chartW} />
            </View>
          </View>

          <View style={s.card}>
            <Text style={s.cardTitle}>Paired computers</Text>
            {agents.length === 0 ? (
              <Text style={s.dim}>No computer is paired. Use Devices to scan the Node Agent QR code.</Text>
            ) : (
              agents.map((a) => {
                const st = agentStatus[a.id];
                const err = st && st.error;
                const mods = st && st.modules;
                const minerActive = mods && mods.miner && mods.miner.active;
                return (
                  <View key={a.id} style={s.workerRow}>
                    <View style={[s.workerDot, { backgroundColor: err ? "#ff5d6c" : (minerActive ? "#34e0a1" : "#5a6478") }]} />
                    <View style={s.workerInfo}>
                      <Text style={s.workerName}>{a.name}</Text>
                      <Text style={s.workerMeta}>{err ? "Offline" : (minerActive ? "Mining" : "Idle")}</Text>
                    </View>
                  </View>
                );
              })
            )}
          </View>
        </>
      )}
    </View>
  );
}

function StatRow({ label, value }) {
  return (
    <View style={s.row}>
      <Text style={s.label}>{label}</Text>
      <Text style={s.value}>{String(value == null ? "—" : value)}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  root: { backgroundColor: "#0d1117" },
  hero: {
    backgroundColor: "#131a26", borderRadius: 20, padding: 20,
    borderWidth: 1, borderColor: "#22304a",
  },
  kicker: { color: "#5ee6ff", fontSize: 11, fontWeight: "700", letterSpacing: 1.2 },
  title: { color: "#e8edf7", fontSize: 28, fontWeight: "800", marginTop: 6 },
  sub: { color: "#8b96ab", fontSize: 13, marginTop: 6, lineHeight: 19 },
  card: {
    backgroundColor: "#131a26", marginTop: 12, padding: 16, borderRadius: 16,
    borderWidth: 1, borderColor: "#22304a",
  },
  cardTitle: { color: "#e8edf7", fontSize: 16, fontWeight: "700", marginBottom: 8 },
  dim: { color: "#8b96ab", fontSize: 13, lineHeight: 19 },
  modeRow: { flexDirection: "row", marginTop: 4 },
  modeBtn: {
    flex: 1, borderRadius: 14, borderWidth: 1, borderColor: "#22304a",
    backgroundColor: "#07090f", padding: 14, marginRight: 8, minHeight: 92,
  },
  modeOn: { backgroundColor: "#5ee6ff", borderColor: "#5ee6ff" },
  modeTitle: { color: "#e8edf7", fontSize: 15, fontWeight: "700" },
  modeTitleOn: { color: "#071018" },
  modeSub: { color: "#8b96ab", fontSize: 12, marginTop: 6, lineHeight: 16 },
  modeSubOn: { color: "#123040" },
  threadRow: { flexDirection: "row", alignItems: "center", marginTop: 12 },
  stepBtn: {
    width: 52, height: 52, borderRadius: 14, backgroundColor: "#07090f",
    borderWidth: 1, borderColor: "#22304a", alignItems: "center", justifyContent: "center",
  },
  stepBtnTxt: { color: "#5ee6ff", fontSize: 26, fontWeight: "600" },
  threadVal: { color: "#e8edf7", fontSize: 28, fontWeight: "800", minWidth: 64, textAlign: "center" },
  startBtn: {
    backgroundColor: "#5ee6ff", borderRadius: 14, minHeight: 54,
    alignItems: "center", justifyContent: "center", marginTop: 12,
  },
  stopBtn: { backgroundColor: "#2a1218", borderWidth: 1, borderColor: "#ff5d6c" },
  startTxt: { color: "#071018", fontSize: 16, fontWeight: "700" },
  stopTxt: { color: "#ff5d6c" },
  row: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: "#22304a",
  },
  label: { color: "#8b96ab", fontSize: 14, flex: 1, paddingRight: 12 },
  value: { color: "#e8edf7", fontSize: 14, fontWeight: "700" },
  error: { color: "#ff5d6c", fontSize: 13 },
  workerRow: {
    flexDirection: "row", alignItems: "center", paddingVertical: 10,
    borderBottomWidth: 1, borderBottomColor: "#22304a",
  },
  workerDot: { width: 8, height: 8, borderRadius: 4, marginRight: 10 },
  workerInfo: { flex: 1 },
  workerName: { color: "#e8edf7", fontSize: 14, fontWeight: "600" },
  workerMeta: { color: "#8b96ab", fontSize: 12, marginTop: 2 },
});
