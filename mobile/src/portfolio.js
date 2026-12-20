// portfolio.js — Portfolio Dashboard screen with quick actions
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator } from "react-native";
import { api } from "./api";

export default function PortfolioScreen({ key_, onNavigate }) {
  const [loading, setLoading] = useState(true);
  const [totalBalance, setTotalBalance] = useState(0);
  const [assets, setAssets] = useState([]);
  const [recentTxs, setRecentTxs] = useState([]);

  useEffect(() => {
    loadPortfolio();
  }, [key_]);

  const loadPortfolio = async () => {
    if (!key_) return;
    try {
      const addrs = [key_.addr, key_.hybrid].filter(Boolean);
      const b = await api.balances(addrs.join(","));
      let bal = 0;
      for (const ad of addrs) {
        const row = b[ad] || b[ad.toLowerCase()] || {};
        bal += Number(row.balance || 0);
      }
      setTotalBalance(bal);
      // For ALPHA only for now, will expand to tokens when implemented
      setAssets([
        { symbol: "ALPHA", name: "ALPHA", balance: bal, change24h: 0 },
      ]);

      // Load recent transactions
      const addrData = await api.address(key_.hybrid || key_.addr);
      const txs = addrData.transactions || [];
      setRecentTxs(txs.slice(0, 3)); // Show last 3 transactions
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={s.root}>
      <View style={s.header}>
        <Text style={s.title}>Portfolio</Text>
        <Text style={s.total}>{totalBalance.toFixed(4)}</Text>
        <Text style={s.sub}>ALPHA Balance</Text>
      </View>
      {loading ? (
        <ActivityIndicator color="#5ee6ff" />
      ) : (
        <ScrollView style={s.scroll}>
          {/* Quick Actions */}
          <View style={s.actionsGrid}>
            <TouchableOpacity style={s.actionBtn} onPress={() => onNavigate && onNavigate("wallet")}>
              <Text style={s.actionIcon}>📤</Text>
              <Text style={s.actionLabel}>Send</Text>
            </TouchableOpacity>
            <TouchableOpacity style={s.actionBtn} onPress={() => onNavigate && onNavigate("wallet")}>
              <Text style={s.actionIcon}>📥</Text>
              <Text style={s.actionLabel}>Receive</Text>
            </TouchableOpacity>
            <TouchableOpacity style={s.actionBtn} onPress={() => onNavigate && onNavigate("mining")}>
              <Text style={s.actionIcon}>⛏️</Text>
              <Text style={s.actionLabel}>Mining</Text>
            </TouchableOpacity>
            <TouchableOpacity style={s.actionBtn} onPress={() => onNavigate && onNavigate("devices")}>
              <Text style={s.actionIcon}>📱</Text>
              <Text style={s.actionLabel}>Devices</Text>
            </TouchableOpacity>
          </View>

          {/* Asset List */}
          {assets.map((asset, i) => (
            <View key={i} style={s.card}>
              <View style={s.cardLeft}>
                <Text style={s.symbol}>{asset.symbol}</Text>
                <Text style={s.name}>{asset.name}</Text>
              </View>
              <View style={s.cardRight}>
                <Text style={s.balance}>{asset.balance.toFixed(4)}</Text>
                <Text style={s.change}>
                  {asset.change24h >= 0 ? "+" : ""}{asset.change24h.toFixed(2)}%
                </Text>
              </View>
            </View>
          ))}

          {/* Activity Summary */}
          <View style={s.card}>
            <Text style={s.cardTitle}>Recent Activity</Text>
            {recentTxs.length === 0 ? (
              <Text style={s.dim}>No recent transactions</Text>
            ) : (
              recentTxs.map((tx, i) => (
                <View key={i} style={s.txRow}>
                  <Text style={s.txType}>{tx.sent ? "Sent" : (tx.is_coinbase ? "Mining" : "Received")}</Text>
                  <Text style={s.txAmount}>
                    {tx.amount ? (tx.amount > 0 ? "+" : "") + tx.amount.toFixed(4) : "—"}
                  </Text>
                </View>
              ))
            )}
            <TouchableOpacity onPress={() => onNavigate && onNavigate("history")} style={s.viewAllBtn}>
              <Text style={s.viewAllBtnTxt}>View All →</Text>
            </TouchableOpacity>
          </View>
        </ScrollView>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: "#0d1117" },
  header: { padding: 20, paddingTop: 40, backgroundColor: "#131a26" },
  title: { color: "#8b96ab", fontSize: 14 },
  total: { color: "#e8edf7", fontSize: 32, fontWeight: "700", marginTop: 8 },
  sub: { color: "#5ee6ff", fontSize: 13, marginTop: 4 },
  scroll: { flex: 1 },
  actionsGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    paddingHorizontal: 16,
    paddingVertical: 12,
  },
  actionBtn: {
    width: "48%",
    backgroundColor: "#161b22",
    borderWidth: 1,
    borderColor: "#22304a",
    borderRadius: 12,
    padding: 16,
    alignItems: "center",
    marginRight: "2%",
    marginBottom: 8,
  },
  actionIcon: { fontSize: 24, marginBottom: 6 },
  actionLabel: { color: "#e8edf7", fontSize: 13, fontWeight: "600" },
  card: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    backgroundColor: "#161b22",
    padding: 16,
    marginHorizontal: 16,
    marginTop: 12,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#22304a",
  },
  cardLeft: {},
  symbol: { color: "#e8edf7", fontSize: 16, fontWeight: "700" },
  name: { color: "#8b96ab", fontSize: 13, marginTop: 4 },
  cardRight: { alignItems: "flex-end" },
  balance: { color: "#e8edf7", fontSize: 18, fontWeight: "700" },
  change: { color: "#34e0a1", fontSize: 13, marginTop: 4 },
  cardTitle: { color: "#e8edf7", fontSize: 14, fontWeight: "700", marginBottom: 8 },
  txRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: "#22304a",
  },
  txType: { color: "#8b96ab", fontSize: 13 },
  txAmount: { color: "#e8edf7", fontSize: 13, fontWeight: "600" },
  viewAllBtn: { marginTop: 8, alignItems: "flex-end" },
  viewAllBtnTxt: { color: "#5ee6ff", fontSize: 13, fontWeight: "600" },
});
