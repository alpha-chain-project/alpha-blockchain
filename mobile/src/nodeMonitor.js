// nodeMonitor.js — Node Monitoring screen (CPU/RAM/Sync/Alerts with historical graphs)
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, ActivityIndicator } from "react-native";
import { loadAgents, agentApi } from "./devices";
import { LineChart } from "./charts";

export default function NodeMonitorScreen() {
  const [agents, setAgents] = useState([]);
  const [status, setStatus] = useState({});
  const [loading, setLoading] = useState(true);
  const [cpuHistory, setCpuHistory] = useState({});
  const [ramHistory, setRamHistory] = useState({});

  useEffect(() => {
    loadDevices();
    const id = setInterval(loadDevices, 10000);
    return () => clearInterval(id);
  }, []);

  const loadDevices = async () => {
    const list = await loadAgents();
    setAgents(list);
    const out = {};
    await Promise.all(list.map(async (a) => {
      try {
        const st = await agentApi.status(a);
        out[a.id] = st;

        // Update historical data (keep last 30 points)
        if (st.host) {
          const cpu = st.host.local_cpu || 0;
          const ram = st.host.local_ram_pct || 0;

          setCpuHistory(prev => {
            const history = prev[a.id] || [];
            const updated = [...history, cpu];
            return { ...prev, [a.id]: updated.length > 30 ? updated.slice(-30) : updated };
          });

          setRamHistory(prev => {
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

  return (
    <View style={s.root}>
      <View style={s.header}>
        <Text style={s.title}>Node Monitor</Text>
        <Text style={s.sub}>Real-time agent status</Text>
      </View>
      {loading ? (
        <ActivityIndicator color="#5ee6ff" />
      ) : (
        <ScrollView style={s.scroll}>
          {agents.length === 0 ? (
            <Text style={s.empty}>No devices paired yet</Text>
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
                    <Text style={s.ip}>{a.baseUrl || "relay"}</Text>
                  </View>
                  {err ? (
                    <Text style={s.error}>Offline — {err}</Text>
                  ) : (
                    <>
                      {mods && (
                        <View style={s.mods}>
                          {Object.keys(mods).map((m) => {
                            const active = mods[m].active;
                            return (
                              <View key={m} style={s.modRow}>
                                <View style={[s.dot, { backgroundColor: active ? "#34e0a1" : "#5a6478" }]} />
                                <Text style={s.modName}>{m}</Text>
                                <Text style={s.modStatus}>{active ? "Running" : "Stopped"}</Text>
                              </View>
                            );
                          })}
                        </View>
                      )}
                      {host && (
                        <View style={s.metrics}>
                          <Metric label="CPU" value={host.local_cpu ? host.local_cpu.toFixed(0) + "%" : "—"} />
                          <Metric label="RAM" value={host.local_ram_pct ? host.local_ram_pct.toFixed(0) + "%" : "—"} />
                          <Metric label="Disk" value={host.local_disk_pct ? host.local_disk_pct.toFixed(0) + "%" : "—"} />
                        </View>
                      )}
                      {cpuHistory[a.id] && cpuHistory[a.id].length > 1 && (
                        <View style={s.chartContainer}>
                          <Text style={s.chartTitle}>CPU History</Text>
                          <LineChart data={cpuHistory[a.id]} color="#34e0a1" height={100} width={280} />
                        </View>
                      )}
                      {ramHistory[a.id] && ramHistory[a.id].length > 1 && (
                        <View style={s.chartContainer}>
                          <Text style={s.chartTitle}>RAM History</Text>
                          <LineChart data={ramHistory[a.id]} color="#f0883e" height={100} width={280} />
                        </View>
                      )}
                    </>
                  )}
                </View>
              );
            })
          )}
        </ScrollView>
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
  root: { flex: 1, backgroundColor: "#0d1117" },
  header: { padding: 20, paddingTop: 40, backgroundColor: "#131a26" },
  title: { color: "#e8edf7", fontSize: 18, fontWeight: "700" },
  sub: { color: "#8b96ab", fontSize: 13, marginTop: 4 },
  scroll: { flex: 1 },
  empty: {
    color: "#8b96ab",
    fontSize: 16,
    textAlign: "center",
    marginTop: 40,
  },
  card: {
    backgroundColor: "#161b22",
    margin: 16,
    padding: 16,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#22304a",
  },
  cardHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    marginBottom: 12,
  },
  name: { color: "#e8edf7", fontSize: 16, fontWeight: "700" },
  ip: { color: "#8b96ab", fontSize: 12 },
  error: { color: "#ff5d6c", fontSize: 13 },
  mods: { marginBottom: 12 },
  modRow: {
    flexDirection: "row",
    alignItems: "center",
    paddingVertical: 6,
  },
  dot: { width: 8, height: 8, borderRadius: 4, marginRight: 8 },
  modName: { color: "#e8edf7", fontSize: 14, width: 80 },
  modStatus: { color: "#8b96ab", fontSize: 12 },
  metrics: {
    flexDirection: "row",
    flexWrap: "wrap",
    paddingTop: 8,
    borderTopWidth: 1,
    borderTopColor: "#22304a",
  },
  metric: {
    width: "33%",
    paddingVertical: 8,
  },
  metricLabel: { color: "#8b96ab", fontSize: 11 },
  metricValue: { color: "#e8edf7", fontSize: 14, fontWeight: "600" },
  chartContainer: {
    marginTop: 12,
    paddingTop: 12,
    borderTopWidth: 1,
    borderTopColor: "#22304a",
  },
  chartTitle: { color: "#8b96ab", fontSize: 12, marginBottom: 8 },
});
