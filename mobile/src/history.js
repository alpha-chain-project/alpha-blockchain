// history.js — Incoming and outgoing ALPHA, one row per transaction
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, TouchableOpacity, ActivityIndicator, TextInput } from "react-native";
import { api } from "./api";
import { formatWhen, loadWalletHistory } from "./txfmt";

export default function HistoryScreen({ key_ }) {
  const [loading, setLoading] = useState(true);
  const [txs, setTxs] = useState([]);
  const [filteredTxs, setFilteredTxs] = useState([]);
  const [selectedTx, setSelectedTx] = useState(null);
  const [filter, setFilter] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [error, setError] = useState("");

  const loadHistory = async () => {
    if (!key_) {
      setTxs([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const history = await loadWalletHistory(api, key_);
      setTxs(history);
      setError("");
    } catch (e) {
      setError("History could not be loaded. Check the internet and try again.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { loadHistory(); }, [key_]);

  useEffect(() => {
    let filtered = [...txs];
    if (filter === "sent") filtered = filtered.filter((tx) => tx.sent);
    else if (filter === "received") filtered = filtered.filter((tx) => !tx.sent);
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      filtered = filtered.filter((tx) =>
        (tx.txid && tx.txid.toLowerCase().includes(q)) ||
        (tx.amountText && tx.amountText.toLowerCase().includes(q))
      );
    }
    setFilteredTxs(filtered);
  }, [txs, filter, searchQuery]);

  if (selectedTx) {
    return <TxDetail tx={selectedTx} onBack={() => setSelectedTx(null)} />;
  }

  return (
    <View style={s.root}>
      <View style={s.hero}>
        <Text style={s.kicker}>HISTORY</Text>
        <Text style={s.title}>Transactions</Text>
        <Text style={s.sub}>Incoming rewards and outgoing payments for this wallet.</Text>
      </View>
      {!key_ ? (
        <View style={s.card}><Text style={s.dim}>Create or restore a wallet to see history.</Text></View>
      ) : loading ? (
        <ActivityIndicator color="#5ee6ff" style={{ marginTop: 24 }} />
      ) : (
        <View>
          <TextInput
            style={s.searchInput}
            placeholder="Search by transaction id"
            placeholderTextColor="#5a6478"
            value={searchQuery}
            onChangeText={setSearchQuery}
            autoCapitalize="none"
            autoCorrect={false}
          />
          <View style={s.filterContainer}>
            {["all", "sent", "received"].map((f) => (
              <TouchableOpacity
                key={f}
                style={[s.filterBtn, filter === f && s.filterBtnActive]}
                onPress={() => setFilter(f)}
                activeOpacity={0.8}
              >
                <Text style={[s.filterBtnTxt, filter === f && s.filterBtnTxtActive]}>
                  {f.charAt(0).toUpperCase() + f.slice(1)}
                </Text>
              </TouchableOpacity>
            ))}
            <TouchableOpacity style={s.filterBtn} onPress={loadHistory} activeOpacity={0.8}>
              <Text style={s.filterBtnTxt}>Refresh</Text>
            </TouchableOpacity>
          </View>
          {!!error && <Text style={s.error}>{error}</Text>}
          {filteredTxs.length === 0 ? (
            <Text style={s.empty}>{txs.length === 0 ? "No transactions yet" : "No transactions match this filter"}</Text>
          ) : (
            filteredTxs.map((tx) => (
              <TouchableOpacity key={tx.txid} style={s.card} onPress={() => setSelectedTx(tx)} activeOpacity={0.85}>
                <View style={s.cardLeft}>
                  <Text style={s.type}>{tx.kind}</Text>
                  <Text style={s.time}>{formatWhen(tx.time)}</Text>
                </View>
                <View style={s.cardRight}>
                  <Text style={[s.amount, tx.sent ? s.sentAmt : s.recvAmt]}>{tx.amountText}</Text>
                  <Text style={s.status}>{tx.height ? "Confirmed · #" + tx.height : "Pending"}</Text>
                </View>
              </TouchableOpacity>
            ))
          )}
        </View>
      )}
    </View>
  );
}

function TxDetail({ tx, onBack }) {
  return (
    <View style={s.root}>
      <TouchableOpacity onPress={onBack} style={s.backBtn} activeOpacity={0.8}>
        <Text style={s.back}>Back to history</Text>
      </TouchableOpacity>
      <View style={s.hero}>
        <Text style={s.kicker}>{tx.kind.toUpperCase()}</Text>
        <Text style={s.title}>{tx.amountText}</Text>
        <Text style={s.sub}>{formatWhen(tx.time)}</Text>
      </View>
      <View style={s.detailCard}>
        <DetailRow label="Transaction ID" value={tx.txid || "—"} />
        <DetailRow label="Type" value={tx.kind} />
        <DetailRow label="Status" value={tx.height ? "Confirmed" : "Pending"} />
        <DetailRow label="Block" value={tx.height ? "#" + tx.height : "—"} />
        <DetailRow label="Time" value={formatWhen(tx.time)} />
      </View>
    </View>
  );
}

function DetailRow({ label, value }) {
  return (
    <View style={s.row}>
      <Text style={s.label}>{label}</Text>
      <Text style={s.value} selectable>{value}</Text>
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
  searchInput: {
    backgroundColor: "#131a26", borderWidth: 1, borderColor: "#22304a",
    borderRadius: 12, padding: 14, color: "#e8edf7", fontSize: 14, marginTop: 12,
  },
  filterContainer: { flexDirection: "row", flexWrap: "wrap", marginTop: 10 },
  filterBtn: {
    backgroundColor: "#131a26", borderWidth: 1, borderColor: "#22304a",
    borderRadius: 20, paddingHorizontal: 14, paddingVertical: 8, marginRight: 8, marginBottom: 8,
  },
  filterBtnActive: { backgroundColor: "#5ee6ff", borderColor: "#5ee6ff" },
  filterBtnTxt: { color: "#8b96ab", fontSize: 12, fontWeight: "700" },
  filterBtnTxtActive: { color: "#071018" },
  empty: { color: "#8b96ab", fontSize: 15, textAlign: "center", marginTop: 28 },
  error: { color: "#ff5d6c", fontSize: 13, marginTop: 8 },
  dim: { color: "#8b96ab", fontSize: 14, lineHeight: 20 },
  card: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    backgroundColor: "#131a26", padding: 16, marginTop: 10, borderRadius: 14,
    borderWidth: 1, borderColor: "#22304a",
  },
  cardLeft: { flex: 1, paddingRight: 10 },
  type: { color: "#e8edf7", fontSize: 15, fontWeight: "700" },
  time: { color: "#8b96ab", fontSize: 12, marginTop: 4 },
  cardRight: { alignItems: "flex-end" },
  amount: { fontSize: 14, fontWeight: "700" },
  sentAmt: { color: "#ffb4bc" },
  recvAmt: { color: "#34e0a1" },
  status: { color: "#8b96ab", fontSize: 12, marginTop: 4 },
  backBtn: { marginBottom: 10 },
  back: { color: "#5ee6ff", fontSize: 15, fontWeight: "700" },
  detailCard: {
    backgroundColor: "#131a26", marginTop: 12, padding: 16, borderRadius: 16,
    borderWidth: 1, borderColor: "#22304a",
  },
  row: { paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: "#22304a" },
  label: { color: "#8b96ab", fontSize: 12, marginBottom: 4 },
  value: { color: "#e8edf7", fontSize: 13, lineHeight: 18 },
});
