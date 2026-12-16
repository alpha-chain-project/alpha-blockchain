// history.js — Transaction History screen
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, ScrollView, TouchableOpacity, ActivityIndicator } from "react-native";
import { api } from "./api";

export default function HistoryScreen({ key_ }) {
  const [loading, setLoading] = useState(true);
  const [txs, setTxs] = useState([]);
  const [selectedTx, setSelectedTx] = useState(null);

  useEffect(() => {
    loadHistory();
  }, [key_]);

  const loadHistory = async () => {
    if (!key_) return;
    try {
      const addr = key_.addr;
      // Use address API to get history
      const data = await api.address(addr);
      const history = data.transactions || [];
      setTxs(history);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  return (
    <View style={s.root}>
      <View style={s.header}>
        <Text style={s.title}>Transactions</Text>
      </View>
      {loading ? (
        <ActivityIndicator color="#5ee6ff" />
      ) : selectedTx ? (
        <TxDetail tx={selectedTx} onBack={() => setSelectedTx(null)} />
      ) : (
        <ScrollView style={s.scroll}>
          {txs.length === 0 ? (
            <Text style={s.empty}>No transactions yet</Text>
          ) : (
            txs.map((tx, i) => (
              <TouchableOpacity
                key={i}
                style={s.card}
                onPress={() => setSelectedTx(tx)}
              >
                <View style={s.cardLeft}>
                  <Text style={s.type}>{tx.sent ? "Sent" : "Received"}</Text>
                  <Text style={s.time}>{tx.time || "—"}</Text>
                </View>
                <View style={s.cardRight}>
                  <Text style={s.amount}>
                    {tx.amount ? (tx.amount > 0 ? "+" : "") + tx.amount.toFixed(4) : "—"}
                  </Text>
                  <Text style={s.status}>{tx.height ? "Confirmed" : "Pending"}</Text>
                </View>
              </TouchableOpacity>
            ))
          )}
        </ScrollView>
      )}
    </View>
  );
}

function TxDetail({ tx, onBack }) {
  return (
    <View style={s.root}>
      <View style={s.header}>
        <TouchableOpacity onPress={onBack}>
          <Text style={s.back}>← Back</Text>
        </TouchableOpacity>
        <Text style={s.title}>Transaction Details</Text>
      </View>
      <ScrollView style={s.scroll}>
        <View style={s.detailCard}>
          <DetailRow label="Transaction ID" value={tx.txid || "—"} />
          <DetailRow label="Type" value={tx.sent ? "Sent" : "Received"} />
          <DetailRow label="Amount" value={tx.amount ? tx.amount.toFixed(4) + " ALPHA" : "—"} />
          <DetailRow label="Status" value={tx.height ? "Confirmed" : "Pending"} />
          <DetailRow label="Block Height" value={tx.height ? "#" + tx.height : "—"} />
          <DetailRow label="Time" value={tx.time || "—"} />
        </View>
      </ScrollView>
    </View>
  );
}

function DetailRow({ label, value }) {
  return (
    <View style={s.row}>
      <Text style={s.label}>{label}</Text>
      <Text style={s.value} numberOfLines={1}>{value}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: "#0d1117" },
  header: {
    flexDirection: "row",
    alignItems: "center",
    padding: 20,
    paddingTop: 40,
    backgroundColor: "#131a26",
  },
  back: { color: "#5ee6ff", fontSize: 16, marginRight: 16 },
  title: { color: "#e8edf7", fontSize: 18, fontWeight: "700" },
  scroll: { flex: 1 },
  empty: {
    color: "#8b96ab",
    fontSize: 16,
    textAlign: "center",
    marginTop: 40,
  },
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
  type: { color: "#e8edf7", fontSize: 14, fontWeight: "600" },
  time: { color: "#8b96ab", fontSize: 12, marginTop: 4 },
  cardRight: { alignItems: "flex-end" },
  amount: { color: "#e8edf7", fontSize: 16, fontWeight: "700" },
  status: { color: "#34e0a1", fontSize: 12, marginTop: 4 },
  detailCard: {
    backgroundColor: "#161b22",
    margin: 16,
    padding: 20,
    borderRadius: 12,
    borderWidth: 1,
    borderColor: "#22304a",
  },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: "#22304a",
  },
  label: { color: "#8b96ab", fontSize: 14 },
  value: { color: "#e8edf7", fontSize: 14, flex: 1, textAlign: "right" },
});
