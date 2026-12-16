// miningDashboard.js — Mining Dashboard with pool stats and worker list
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, ActivityIndicator, TouchableOpacity } from "react-native";
import { api } from "./api";
import {
  subscribe, loadSession, loadThreads, setThreads, loadPool, setPool, startMining, stopMining, formatLeft, rateText,
} from "./mineService";

export default function MiningDashboardScreen({ key_ }) {
  const [loading, setLoading] = useState(true);
  const [poolStats, setPoolStats] = useState(null);
  const [networkStats, setNetworkStats] = useState(null);
  const [mine, setMine] = useState(null);
  const [now, setNow] = useState(Date.now());
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    loadStats();
    const id = setInterval(loadStats, 15000);
    return () => clearInterval(id);
  }, []);

  useEffect(() => {
    subscribe(setMine);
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
    catch (e) { alert("Mining did not start: " + e.message); }
    setBusy(false);
  };

  const loadStats = async () => {
    try {
      const [pool, net] = await Promise.all([api.poolinfo(), api.stats()]);
      setPoolStats(pool);
      setNetworkStats(net);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={s.root}>
      <View style={s.header}>
        <Text style={s.title}>Mining Dashboard</Text>
        <Text style={s.sub}>Pool & network statistics</Text>
      </View>
      {loading ? (
        <ActivityIndicator color="#5ee6ff" />
      ) : (
        <ScrollView style={s.scroll}>
          {!key_ ? (
            <View style={s.card}>
              <Text style={s.cardTitle}>Wallet Required</Text>
              <Text style={s.dim}>Create or restore a wallet to start mining.</Text>
              <TouchableOpacity style={s.btn} onPress={() => alert("Go to Wallet tab")}>
                <Text style={s.btnTxt}>Open Wallet</Text>
              </TouchableOpacity>
            </View>
          ) : (
            <>
              <View style={s.card}>
                <Text style={s.cardTitle}>Mining Status</Text>
                <Text style={s.status}>{running ? rateText(mine.rate) : "Ready"}</Text>
                <Text style={s.dim}>
                  {running
                    ? "This session ends in " + formatLeft(left) + "."
                    : sessionOpen
                      ? "This session is still open for " + formatLeft(left) + "."
                      : "One tap runs the phone for 24 hours."}
                </Text>
                <TouchableOpacity
                  style={[s.btn, running && s.btnStop]}
                  onPress={press}
                  disabled={busy}
                >
                  <Text style={s.btnTxt}>{busy ? "Starting…" : primary}</Text>
                </TouchableOpacity>
              </View>

              <View style={s.card}>
                <Text style={s.cardTitle}>Pool Statistics</Text>
                {poolStats ? (
                  <>
                    <StatRow label="Miners in Round" value={poolStats.miners_in_round} />
                    <StatRow label="Round Shares" value={poolStats.round_shares_total} />
                    <StatRow label="Pending ALPHA" value={poolStats.pending_alpha?.toFixed(2)} />
                    <StatRow label="Vested ALPHA" value={poolStats.vested_alpha?.toFixed(2)} />
                    <StatRow label="Paid ALPHA" value={poolStats.paid_alpha?.toFixed(2)} />
                  </>
                ) : (
                  <Text style={s.error}>Pool stats unavailable</Text>
                )}
              </View>

              <View style={s.card}>
                <Text style={s.cardTitle}>Network Statistics</Text>
                {networkStats ? (
                  <>
                    <StatRow label="Height" value={networkStats.height} />
                    <StatRow label="Difficulty" value={networkStats.difficulty?.toFixed(2)} />
                    <StatRow label="Hashrate" value={(networkStats.hashrate / 1000).toFixed(2) + " kH/s"} />
                    <StatRow label="Peers" value={networkStats.connections} />
                    <StatRow label="Mempool" value={networkStats.mempool} />
                  </>
                ) : (
                  <Text style={s.error}>Network stats unavailable</Text>
                )}
              </View>

              <View style={s.card}>
                <Text style={s.cardTitle}>Settings</Text>
                <Text style={s.dim}>Threads: {mine ? mine.threads : 1}</Text>
                <View style={s.threadRow}>
                  <TouchableOpacity style={s.stepBtn} onPress={() => setThreads((mine?.threads || 1) - 1)} activeOpacity={0.8}>
                    <Text style={s.stepBtnTxt}>−</Text>
                  </TouchableOpacity>
                  <TouchableOpacity onPress={() => setThreads((mine?.threads || 1) + 1)} activeOpacity={0.8}>
                    <Text style={s.stepBtnTxt}>+</Text>
                  </TouchableOpacity>
                </View>
              </View>
            </>
          )}
        </ScrollView>
      )}
    </View>
  );
}

function StatRow({ label, value }) {
  return (
    <View style={s.row}>
      <Text style={s.label}>{label}</Text>
      <Text style={s.value}>{String(value)}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: "#0d1117" },
  header: { padding: 20, paddingTop: 40, backgroundColor: "#131a26" },
  title: { color: "#e8edf7", fontSize: 18, fontWeight: "700" },
  sub: { color: "#8b96ab", fontSize: 13, marginTop: 4 },
  scroll: { flex: 1 },
  card: {
    backgroundColor: "#161b22",
    margin: 16,
    padding: 16,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#22304a",
  },
  cardTitle: { color: "#e8edf7", fontSize: 16, fontWeight: "700", marginBottom: 12 },
  status: { color: "#e8edf7", fontSize: 16, fontWeight: "700", marginBottom: 8 },
  dim: { color: "#8b96ab", fontSize: 13, lineHeight: 18 },
  btn: {
    backgroundColor: "#5ee6ff", borderRadius: 10, paddingVertical: 12,
    alignItems: "center", marginTop: 12,
  },
  btnStop: { backgroundColor: "#8f2d2d" },
  btnTxt: { color: "#071018", fontSize: 14, fontWeight: "700" },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: "#22304a",
  },
  label: { color: "#8b96ab", fontSize: 14 },
  value: { color: "#e8edf7", fontSize: 14, fontWeight: "600" },
  error: { color: "#ff5d6c", fontSize: 13 },
  threadRow: {
    flexDirection: "row",
    alignItems: "center",
    marginTop: 12,
  },
  stepBtn: {
    width: 48, height: 48, borderRadius: 10, backgroundColor: "#07090f",
    borderWidth: 1, borderColor: "#22304a", alignItems: "center", justifyContent: "center",
  },
  stepBtnTxt: { color: "#5ee6ff", fontSize: 24, fontWeight: "600", lineHeight: 32 },
});

