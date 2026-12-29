// portfolio.js — Home: balance, send, receive, mining, recent activity
import React, { useEffect, useState } from "react";
import { View, Text, StyleSheet, TouchableOpacity, ActivityIndicator } from "react-native";
import { api } from "./api";
import { subscribe, rateText } from "./mineService";
import { formatWhen, loadWalletHistory } from "./txfmt";

export default function PortfolioScreen({ key_, onNavigate }) {
  const [loading, setLoading] = useState(true);
  const [totalBalance, setTotalBalance] = useState(null);
  const [recentTxs, setRecentTxs] = useState([]);
  const [mine, setMine] = useState(null);
  const [note, setNote] = useState("");

  useEffect(() => {
    loadPortfolio();
    const id = setInterval(loadPortfolio, 20000);
    return () => clearInterval(id);
  }, [key_]);

  useEffect(() => subscribe(setMine), []);

  const loadPortfolio = async () => {
    if (!key_) {
      setLoading(false);
      setTotalBalance(null);
      setRecentTxs([]);
      return;
    }
    if (totalBalance == null) setLoading(true);
    try {
      const addrs = [key_.addr, key_.hybrid].filter(Boolean);
      const b = await api.balances(addrs.join(","));
      if (!b || b.error) throw new Error("balance unavailable");
      let bal = 0;
      for (const ad of addrs) {
        const row = b[ad] || b[ad.toLowerCase()];
        if (!row) throw new Error("balances incomplete");
        bal += Number(row.balance || 0);
      }
      setTotalBalance(bal);
      setLoading(false);
      const txs = await loadWalletHistory(api, key_);
      setRecentTxs(txs.slice(0, 5));
      setNote("");
    } catch (e) {
      setNote(totalBalance == null ? "Balance will appear when the phone is online." : "Showing the last known balance.");
    } finally {
      setLoading(false);
    }
  };

  const go = (id) => onNavigate && onNavigate(id);
  const miningOn = !!(mine && mine.running);

  return (
    <View style={s.root}>
      <View style={s.hero}>
        <Text style={s.kicker}>AVAILABLE BALANCE</Text>
        <Text style={s.total}>{totalBalance == null ? "—" : totalBalance.toFixed(4)}</Text>
        <Text style={s.unit}>ALPHA</Text>
        {!!note && <Text style={s.note}>{note}</Text>}
      </View>

      {!key_ ? (
        <View style={s.card}>
          <Text style={s.cardTitle}>Wallet required</Text>
          <Text style={s.dim}>Create or restore a wallet before sending, receiving or mining.</Text>
          <TouchableOpacity style={s.primary} onPress={() => go("wallet")} activeOpacity={0.85}>
            <Text style={s.primaryTxt}>Open wallet</Text>
          </TouchableOpacity>
        </View>
      ) : (
        <>
          <View style={s.actions}>
            <TouchableOpacity style={s.action} onPress={() => go("send")} activeOpacity={0.85}>
              <Text style={s.actionTitle}>Send</Text>
              <Text style={s.actionSub}>Pay an alpha1 address</Text>
            </TouchableOpacity>
            <TouchableOpacity style={s.action} onPress={() => go("receive")} activeOpacity={0.85}>
              <Text style={s.actionTitle}>Receive</Text>
              <Text style={s.actionSub}>Show QR and copy</Text>
            </TouchableOpacity>
          </View>

          <TouchableOpacity style={s.mineCard} onPress={() => go("mining")} activeOpacity={0.85}>
            <View style={s.mineLeft}>
              <Text style={s.cardTitle}>{miningOn ? "Mining is running" : "Phone mining"}</Text>
              <Text style={s.dim}>
                {miningOn
                  ? ((mine.pool === false ? "Solo" : "Pool") + " · " + rateText(mine.rate) + " · " + (mine.threads || 1) + " threads")
                  : "Pool mining is the default. Open Mine to start a 24-hour session."}
              </Text>
            </View>
            <Text style={s.chev}>›</Text>
          </TouchableOpacity>

          <View style={s.card}>
            <View style={s.cardHead}>
              <Text style={s.cardTitle}>Recent activity</Text>
              <TouchableOpacity onPress={() => go("history")} activeOpacity={0.8}>
                <Text style={s.link}>View all</Text>
              </TouchableOpacity>
            </View>
            {loading && recentTxs.length === 0 ? (
              <ActivityIndicator color="#5ee6ff" />
            ) : recentTxs.length === 0 ? (
              <Text style={s.dim}>No transactions yet. Mining rewards and payments will show here.</Text>
            ) : (
              recentTxs.map((tx) => (
                <View key={tx.txid} style={s.txRow}>
                  <View style={s.txLeft}>
                    <Text style={s.txType}>{tx.kind}</Text>
                    <Text style={s.txTime}>{formatWhen(tx.time)}{tx.height ? "  ·  #" + tx.height : ""}</Text>
                  </View>
                  <Text style={[s.txAmount, tx.sent ? s.txSent : s.txRecv]}>{tx.amountText}</Text>
                </View>
              ))
            )}
          </View>
        </>
      )}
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
  total: { color: "#e8edf7", fontSize: 40, fontWeight: "800", letterSpacing: -1, marginTop: 6 },
  unit: { color: "#5ee6ff", fontSize: 13, fontWeight: "700", letterSpacing: 1, marginTop: 2 },
  note: { color: "#8b96ab", fontSize: 12, marginTop: 8, lineHeight: 18 },
  actions: { flexDirection: "row", marginTop: 12 },
  action: {
    flex: 1, backgroundColor: "#131a26", borderRadius: 16, padding: 16,
    borderWidth: 1, borderColor: "#22304a", minHeight: 84, justifyContent: "center",
    marginRight: 8,
  },
  actionTitle: { color: "#e8edf7", fontSize: 18, fontWeight: "700" },
  actionSub: { color: "#8b96ab", fontSize: 12, marginTop: 4, lineHeight: 16 },
  mineCard: {
    marginTop: 12, backgroundColor: "#131a26", borderRadius: 16, padding: 16,
    borderWidth: 1, borderColor: "#22304a", flexDirection: "row",
    alignItems: "center", justifyContent: "space-between",
  },
  mineLeft: { flex: 1, paddingRight: 12 },
  chev: { color: "#5ee6ff", fontSize: 28, fontWeight: "300" },
  card: {
    backgroundColor: "#131a26", borderRadius: 16, padding: 16, marginTop: 12,
    borderWidth: 1, borderColor: "#22304a",
  },
  cardHead: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 8,
  },
  cardTitle: { color: "#e8edf7", fontSize: 16, fontWeight: "700" },
  dim: { color: "#8b96ab", fontSize: 13, lineHeight: 19, marginTop: 4 },
  link: { color: "#5ee6ff", fontSize: 13, fontWeight: "700" },
  primary: {
    backgroundColor: "#5ee6ff", borderRadius: 14, minHeight: 52,
    alignItems: "center", justifyContent: "center", marginTop: 14,
  },
  primaryTxt: { color: "#071018", fontSize: 16, fontWeight: "700" },
  txRow: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: "#22304a",
  },
  txLeft: { flex: 1, paddingRight: 10 },
  txType: { color: "#e8edf7", fontSize: 14, fontWeight: "700" },
  txTime: { color: "#8b96ab", fontSize: 12, marginTop: 3 },
  txAmount: { fontSize: 13, fontWeight: "700" },
  txSent: { color: "#ffb4bc" },
  txRecv: { color: "#34e0a1" },
});
