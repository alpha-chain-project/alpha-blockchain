// portfolio.js — Portfolio Dashboard screen
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator } from "react-native";
import { api } from "./api";

export default function PortfolioScreen({ key_ }) {
  const [loading, setLoading] = useState(true);
  const [totalBalance, setTotalBalance] = useState(0);
  const [assets, setAssets] = useState([]);

  useEffect(() => {
    loadPortfolio();
  }, [key_]);

  const loadPortfolio = async () => {
    if (!key_) return;
    try {
      const b = await api.balances(key_.addr);
      const row = b[key_.addr] || b[key_.addr.toLowerCase()] || {};
      const bal = Number(row.balance || 0);
      setTotalBalance(bal);
      // For ALPHA only for now, will expand to tokens when implemented
      setAssets([
        { symbol: "ALPHA", name: "ALPHA", balance: bal, change24h: 0 },
      ]);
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
        <Text style={s.total}>${totalBalance.toFixed(2)}</Text>
        <Text style={s.sub}>Total Balance</Text>
      </View>
      {loading ? (
        <ActivityIndicator color="#5ee6ff" />
      ) : (
        <ScrollView style={s.scroll}>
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
});
