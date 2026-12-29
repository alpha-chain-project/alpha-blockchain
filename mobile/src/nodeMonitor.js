// nodeMonitor.js — Live status from paired Node Agents
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ActivityIndicator, TouchableOpacity } from "react-native";
import { loadAgents, agentApi } from "./devices";
import { LineChart } from "./charts";

export default function NodeMonitorScreen({ onNavigate }) {
  const [agents, setAgents] = useState([]);
  const [status, setStatus] = useState({});
  const [loading, setLoading] = useState(true);
  const [cpuHistory, setCpuHistory] = useState({});
  const [ramHistory, setRamHistory] = useState({});
  const [chartW, setChartW] = useState(280);

  const loadDevices = async () => {
    const list = await loadAgents();
    setAgents(list);
    const out = {};
    await Promise.all(list.map(async (a) => {
      try {
        const st = await agentApi.status(a);
        out[a.id] = st;
        if (st.host) {
          const cpu = st.host.local_cpu || 0;
          const ram = st.host.local_ram_pct || 0;
          setCpuHistory((prev) => {
            const history = prev[a.id] || [];
            const updated = [...history, cpu];
            return { ...prev, [a.id]: updated.length > 30 ? updated.slice(-30) : updated };
          });
          setRamHistory((prev) => {
            const history = prev[a.id] || [];
            const updated = [...history, ram];
            return { ...prev, [a.id]: updated.length > 30 ? updated.slice(-30) : updated };
          });
        }
      } catch (e) {
        out[a.id] = { error: e.message };
      }
    }));
    setStatus(out);
    setLoading(false);
  };

  useEffect(() => {
    loadDevices();
    const id = setInterval(loadDevices, 10000);
    return () => clearInterval(id);
  }, []);

  return (
    <View style={s.root}>
      <View style={s.hero}>
        <Text style={s.kicker}>NODE MONITOR</Text>
        <Text style={s.title}>Paired computers</Text>
        <Text style={s.sub}>CPU, RAM and module status refresh every 10 seconds.</Text>
      </View>
      {loading ? (
        <ActivityIndicator color="#5ee6ff" style={{ marginTop: 24 }} />
      ) : agents.length === 0 ? (
        <View style={s.card}>
          <Text style={s.dim}>No computer is paired yet. Open Devices, tap Scan QR, and scan the code on the Node Agent dashboard.</Text>
          <TouchableOpacity style={s.btn} onPress={() => onNavigate && onNavigate("devices")} activeOpacity={0.85}>
            <Text style={s.btnTxt}>Open Devices</Text>
          </TouchableOpacity>
        </View>
      ) : (
        agents.map((a) => {
          const st = status[a.id];
          const err = st && st.error;
          const mods = st && st.modules;
          const host = st && st.host;
          return (
            <View key={a.id} style={s.card}>
              <View style={s.cardHeader}>
                <Text style={s.name}>{a.name}</Text>
                <Text style={s.ip}>{err ? "Offline" : "Online"}</Text>
              </View>
              {err ? (
                <Text style={s.error}>{err}</Text>
              ) : (
                <>
                  {mods && Object.keys(mods).map((m) => {
                    const active = mods[m].active;
                    return (
                      <View key={m} style={s.modRow}>
                        <View style={[s.dot, { backgroundColor: active ? "#34e0a1" : "#5a6478" }]} />
                        <Text style={s.modName}>{m}</Text>
                        <Text style={s.modStatus}>{active ? "Running" : "Stopped"}</Text>
                      </View>
                    );
                  })}
                  {host && (
                    <View style={s.metrics}>
                      <Metric label="CPU" value={host.local_cpu != null ? host.local_cpu.toFixed(0) + "%" : "—"} />
                      <Metric label="RAM" value={host.local_ram_pct != null ? host.local_ram_pct.toFixed(0) + "%" : "—"} />
                      <Metric label="Disk" value={host.local_disk_pct != null ? host.local_disk_pct.toFixed(0) + "%" : "—"} />
                    </View>
                  )}
                  <View onLayout={(e) => setChartW(Math.max(220, e.nativeEvent.layout.width))}>
                    {cpuHistory[a.id] && cpuHistory[a.id].length > 1 && (
                      <View style={s.chartContainer}>
                        <Text style={s.chartTitle}>CPU</Text>
                        <LineChart data={cpuHistory[a.id]} color="#34e0a1" height={100} width={chartW} />
                      </View>
                    )}
                    {ramHistory[a.id] && ramHistory[a.id].length > 1 && (
                      <View style={s.chartContainer}>
                        <Text style={s.chartTitle}>RAM</Text>
                        <LineChart data={ramHistory[a.id]} color="#f0883e" height={100} width={chartW} />
                      </View>
                    )}
                  </View>
                </>
              )}
            </View>
          );
        })
      )}
    </View>
  );
}

function Metric({ label, value }) {
  return (
    <View style={s.metric}>
      <Text style={s.metricLabel}>{label}</Text>
      <Text style={s.metricValue}>{value}</Text>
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
  title: { color: "#e8edf7", fontSize: 26, fontWeight: "800", marginTop: 6 },
  sub: { color: "#8b96ab", fontSize: 13, marginTop: 6, lineHeight: 19 },
  card: {
    backgroundColor: "#131a26", marginTop: 12, padding: 16, borderRadius: 16,
    borderWidth: 1, borderColor: "#22304a",
  },
  dim: { color: "#8b96ab", fontSize: 14, lineHeight: 20 },
  btn: {
    backgroundColor: "#5ee6ff", borderRadius: 14, minHeight: 52,
    alignItems: "center", justifyContent: "center", marginTop: 14,
  },
  btnTxt: { color: "#071018", fontSize: 16, fontWeight: "700" },
  cardHeader: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 12 },
  name: { color: "#e8edf7", fontSize: 16, fontWeight: "700", flex: 1, paddingRight: 8 },
  ip: { color: "#8b96ab", fontSize: 12, fontWeight: "700" },
  error: { color: "#ff5d6c", fontSize: 13 },
  modRow: { flexDirection: "row", alignItems: "center", paddingVertical: 8, justifyContent: "space-between" },
  dot: { width: 8, height: 8, borderRadius: 4, marginRight: 8 },
  modName: { color: "#e8edf7", fontSize: 14, flex: 1, textTransform: "capitalize" },
  modStatus: { color: "#8b96ab", fontSize: 12, fontWeight: "700" },
  metrics: {
    flexDirection: "row", justifyContent: "space-between",
    paddingTop: 8, borderTopWidth: 1, borderTopColor: "#22304a", marginTop: 8,
  },
  metric: { flex: 1 },
  metricLabel: { color: "#8b96ab", fontSize: 11 },
  metricValue: { color: "#e8edf7", fontSize: 16, fontWeight: "700", marginTop: 2 },
  chartContainer: { marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: "#22304a" },
  chartTitle: { color: "#8b96ab", fontSize: 12, marginBottom: 8 },
});
