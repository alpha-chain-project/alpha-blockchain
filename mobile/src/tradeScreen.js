// tradeScreen.js — ALPHA/USDT swap inside the app.
// Buy spends platform USDT balance and pays ALPHA to the wallet address.
// Sell creates an order; the wallet sends ALPHA to the treasury address
// shown, and the desk credits platform USDT. Deposit/withdraw open the
// full web desk (BSC-side flows).
import React, { useEffect, useRef, useState } from "react";
import {
  View, Text, StyleSheet, TouchableOpacity, TextInput,
  ActivityIndicator, ScrollView, Clipboard,
} from "react-native";
import { tradeApi } from "./trade";
import { PriceChart } from "./priceChart";

const MIN_SWAP = 1;
const TFS = ["1m", "5m", "15m", "30m", "1h"];

function fmtUsd(n, d = 2) {
  return Number(n || 0).toLocaleString("en-US",
    { minimumFractionDigits: d, maximumFractionDigits: d });
}
function fmtAlpha(n) {
  return Number(n || 0).toLocaleString("en-US", { maximumFractionDigits: 4 });
}
function fmtPrice(n) {
  return "$" + fmtUsd(n, 6);
}
const ACT_LABEL = { buy: "Buy", sell: "Sell", deposit: "Deposit", withdraw: "Withdraw" };

export default function TradeScreen({ key_ }) {
  const alphaAddr = key_ ? (key_.hybrid || key_.addr) : "";
  const [market, setMarket] = useState(null);
  const [candles, setCandles] = useState([]);
  const [activity, setActivity] = useState([]);
  const [usdtBal, setUsdtBal] = useState(0);
  const [alphaBal, setAlphaBal] = useState(0);
  const [tf, setTf] = useState("1m");
  const [ctype, setCtype] = useState("candles");
  const [side, setSide] = useState("buy");
  const [amount, setAmount] = useState("1");
  const [quote, setQuote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const [order, setOrder] = useState(null);
  const timer = useRef(null);
  const quoteTimer = useRef(null);

  const load = async () => {
    try {
      const t = await tradeApi.tick(tf, alphaAddr || undefined);
      setMarket(t.market);
      setCandles(t.candles || []);
      setActivity(t.activity || []);
      if (t.balance) setUsdtBal(Number(t.balance.usdt) || 0);
      if (alphaAddr) {
        try {
          const a = await tradeApi.address(alphaAddr);
          setAlphaBal(Number(a.balance) || 0);
        } catch (e) { /* keep last */ }
      } else setAlphaBal(0);
    } catch (e) { /* keep last good data */ }
  };

  // live poll — chart + price refresh every ~2s
  useEffect(() => {
    load();
    timer.current = setInterval(load, 2000);
    return () => clearInterval(timer.current);
  }, [alphaAddr, tf]);

  // debounced quote
  useEffect(() => {
    clearTimeout(quoteTimer.current);
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) { setQuote(null); return; }
    quoteTimer.current = setTimeout(async () => {
      try {
        setQuote(await tradeApi.quote(side, String(amt)));
        setMsg("");
      } catch (e) { setQuote(null); setMsg(e.message); }
    }, 300);
    return () => clearTimeout(quoteTimer.current);
  }, [amount, side]);

  const price = market ? Number(market.price) : 0;
  const n = candles.length;
  const change = n > 1
    ? (Number(candles[n - 1].c) - Number(candles[0].o)) / Number(candles[0].o) * 100
    : 0;
  const dirUp = change >= 0;

  const pickTf = (t) => { setTf(t); setMsg(""); };
  const pickSide = (sd) => {
    setSide(sd);
    setAmount(sd === "buy" ? "1" : "10");
    setOrder(null);
  };

  const submit = async () => {
    if (!alphaAddr) { setMsg("Open your wallet first — ALPHA needs a destination address."); return; }
    const amt = parseFloat(amount);
    if (!amt || amt <= 0) { setMsg("Enter an amount."); return; }
    setBusy(true); setMsg(""); setOrder(null);
    try {
      if (side === "buy") {
        if (amt < MIN_SWAP) throw new Error("Minimum swap is 1 USDT.");
        const o = await tradeApi.buy({ alpha_address: alphaAddr, usdt: String(amt) });
        setOrder(o);
        setMsg(`Buy order ${o.id} created — ALPHA is being sent to your wallet.`);
      } else {
        if (alphaBal > 0 && amt > alphaBal) {
          throw new Error("Not enough ALPHA — your wallet has " + fmtAlpha(alphaBal) + " ALPHA.");
        }
        const o = await tradeApi.sell({
          alpha_address: alphaAddr,
          alpha_amount: String(amt),
          amount: String(amt),
        });
        setOrder(o);
        setMsg(`Sell order ${o.id} created — send ALPHA to the treasury address to complete.`);
      }
      load();
    } catch (e) {
      setMsg(e.message || "order failed");
    } finally {
      setBusy(false);
    }
  };

  const copyPay = () => {
    if (order && order.pay_to && Clipboard.setString) {
      Clipboard.setString(order.pay_to);
      setMsg("Treasury address copied.");
    }
  };


  const estReceive = quote
    ? (side === "buy" ? fmtAlpha(quote.alpha) + " ALPHA" : fmtUsd(quote.usdt) + " USDT")
    : null;

  return (
    <ScrollView style={s.root} contentContainerStyle={{ paddingBottom: 30 }}>
      {/* price header */}
      <View style={s.hero}>
        <View style={s.heroRow}>
          <View>
            <Text style={s.kicker}>ALPHA / USDT</Text>
            <Text style={s.price}>{price ? fmtPrice(price) : "—"}</Text>
          </View>
          <View style={[s.chgPill, dirUp ? s.chgUp : s.chgDn]}>
            <Text style={[s.chgTxt, dirUp ? s.chgUpTxt : s.chgDnTxt]}>
              {n > 1 ? (dirUp ? "▲" : "▼") + " " + Math.abs(change).toFixed(2) + "%" : "LIVE"}
            </Text>
          </View>
        </View>
        <Text style={s.fine}>Live · updates every 2s</Text>
      </View>

      {/* timeframe bar */}
      <View style={s.tfRow}>
        {TFS.map((t) => (
          <TouchableOpacity key={t} style={[s.tfBtn, tf === t && s.tfOn]}
            onPress={() => pickTf(t)} activeOpacity={0.8}>
            <Text style={[s.tfTxt, tf === t && s.tfTxtOn]}>{t.toUpperCase()}</Text>
          </TouchableOpacity>
        ))}
      </View>

      {/* chart card */}
      <View style={s.card}>
        <PriceChart
          key={tf}
          candles={candles}
          livePrice={price}
          height={230}
          type={ctype}
          onType={setCtype}
        />
        <Text style={s.fine}>Drag to pan · pinch to zoom · ⛶ fullscreen · ‹ › for history</Text>
      </View>

      {/* order ticket */}
      <View style={s.card}>
        {/* side selector */}
        <View style={s.seg}>
          <TouchableOpacity
            style={[s.segBtn, side === "buy" && s.segBuy]}
            onPress={() => pickSide("buy")} activeOpacity={0.85}>
            <Text style={[s.segTxt, side === "buy" && s.segTxtOn]}>Buy ALPHA</Text>
          </TouchableOpacity>
          <TouchableOpacity
            style={[s.segBtn, side === "sell" && s.segSell]}
            onPress={() => pickSide("sell")} activeOpacity={0.85}>
            <Text style={[s.segTxt, side === "sell" && s.segTxtOn]}>Sell ALPHA</Text>
          </TouchableOpacity>
        </View>

        {/* amount */}
        <Text style={s.label}>
          {side === "buy" ? "You pay (USDT)" : "You sell (ALPHA)"}
        </Text>
        <View style={s.amtRow}>
          <TextInput
            style={[s.input, s.amtInput]}
            value={amount}
            onChangeText={setAmount}
            keyboardType="decimal-pad"
            placeholder={side === "buy" ? "0.00" : "0"}
            placeholderTextColor="#5a6478"
          />
          <Text style={s.amtUnit}>{side === "buy" ? "USDT" : "ALPHA"}</Text>
        </View>
        <View style={s.balRow}>
          <Text style={s.dim}>
            {side === "buy"
              ? `Trade balance: ${fmtUsd(usdtBal)} USDT`
              : `Wallet balance: ${fmtAlpha(alphaBal)} ALPHA`}
          </Text>
          {side === "buy" && usdtBal > 0 ? (
            <TouchableOpacity onPress={() => setAmount(usdtBal.toFixed(2))}>
              <Text style={s.maxTxt}>MAX</Text>
            </TouchableOpacity>
          ) : null}
          {side === "sell" && alphaBal > 0 ? (
            <TouchableOpacity onPress={() => setAmount(String(alphaBal))}>
              <Text style={s.maxTxt}>MAX</Text>
            </TouchableOpacity>
          ) : null}
        </View>

        {/* quote panel */}
        <View style={s.quoteBox}>
          <QuoteRow k="Price" v={price ? fmtPrice(price) : "—"} />
          <QuoteRow k="You receive" v={estReceive || "—"} strong />
          {quote && quote.fee_alpha ? (
            <QuoteRow k="Fee" v={fmtAlpha(quote.fee_alpha) + " ALPHA"} />
          ) : null}
          <QuoteRow
            k="Min"
            v={side === "buy" ? "1 USDT" : "1 USDT equiv."}
          />
        </View>

        {/* CTA */}
        <TouchableOpacity
          style={[s.primary, side === "sell" && s.primarySell, busy && { opacity: 0.6 }]}
          onPress={submit} disabled={busy} activeOpacity={0.85}>
          {busy ? <ActivityIndicator color="#0a0d14" /> : (
            <Text style={s.primaryTxt}>
              {side === "buy" ? `Buy ALPHA` : `Sell ALPHA`}
            </Text>
          )}
        </TouchableOpacity>

        {!!msg && <Text style={[s.msg, /fail|error|minimum|enough/i.test(msg) && s.msgBad]}>{msg}</Text>}

        {order ? (
          <View style={s.orderBox}>
            <Text style={s.orderTitle}>Order {order.id}</Text>
            <Text style={s.dim}>Status: {order.status}</Text>
            {order.pay_to ? (
              <View style={{ marginTop: 8 }}>
                <Text style={s.label}>Send {order.pay_amount} {order.pay_asset} to treasury:</Text>
                <Text style={s.payAddr} selectable>{order.pay_to}</Text>
                <TouchableOpacity style={s.copyBtn} onPress={copyPay}>
                  <Text style={s.copyTxt}>⧉ Copy address</Text>
                </TouchableOpacity>
              </View>
            ) : null}
          </View>
        ) : null}
      </View>

      {/* recent activity */}
      {activity.length ? (
        <View style={s.card}>
          <Text style={s.cardTitle}>Recent activity</Text>
          {activity.slice(0, 10).map((a, i) => (
            <View key={i} style={s.actRow}>
              <View style={{ flex: 1 }}>
                <Text style={s.actKind}>{ACT_LABEL[a.kind] || a.kind}</Text>
                <Text style={s.dim}>
                  {new Date(a.ts * 1000).toLocaleString("en-GB", { hour12: false })}
                  {a.addr ? " · " + a.addr : ""}
                </Text>
              </View>
              <View style={{ alignItems: "flex-end" }}>
                <Text style={s.actAmt}>
                  {a.kind === "buy" || a.kind === "sell"
                    ? "$" + fmtUsd(a.usdt)
                    : "$" + fmtUsd(a.usdt)}
                </Text>
                <Text style={s.dim}>{a.status}</Text>
              </View>
            </View>
          ))}
        </View>
      ) : null}

      {/* deposit / withdraw */}
      <View style={s.card}>
        <Text style={s.cardTitle}>USDT Deposit &amp; Withdraw</Text>
        <Text style={s.dim}>
          USDT moves on BSC (BEP-20). To deposit or withdraw platform USDT,
          use the web desk at alphacoin.network/trade.html on a desktop
          browser — minimum 10 USDT per transfer.
        </Text>
      </View>
    </ScrollView>
  );
}

function QuoteRow({ k, v, strong }) {
  return (
    <View style={s.qRow}>
      <Text style={s.qKey}>{k}</Text>
      <Text style={[s.qVal, strong && s.qValStrong]}>{v}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  root: { backgroundColor: "#0d1117", padding: 14 },
  hero: { paddingVertical: 10 },
  heroRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "flex-start" },
  kicker: { color: "#8b96ab", fontSize: 11, letterSpacing: 1.5 },
  price: { color: "#e8edf7", fontSize: 32, fontWeight: "700", fontFamily: "monospace", marginTop: 2 },
  chgPill: { borderRadius: 999, paddingHorizontal: 10, paddingVertical: 5, marginTop: 6 },
  chgUp: { backgroundColor: "rgba(52,224,161,.12)" },
  chgDn: { backgroundColor: "rgba(255,93,108,.12)" },
  chgTxt: { fontSize: 12, fontWeight: "800", fontFamily: "monospace" },
  chgUpTxt: { color: "#34e0a1" },
  chgDnTxt: { color: "#ff5d6c" },
  fine: { color: "#5a6478", fontSize: 11, marginTop: 4 },
  tfRow: { flexDirection: "row", gap: 6, marginBottom: 10 },
  tfBtn: {
    flex: 1, paddingVertical: 7, borderRadius: 8, alignItems: "center",
    backgroundColor: "#131a26", borderWidth: 1, borderColor: "#1c2333",
  },
  tfOn: { backgroundColor: "#5ee6ff", borderColor: "#5ee6ff" },
  tfTxt: { color: "#8b96ab", fontSize: 11, fontWeight: "800", fontFamily: "monospace" },
  tfTxtOn: { color: "#0a0d14" },
  card: {
    backgroundColor: "#131a26", borderRadius: 14, padding: 14,
    borderWidth: 1, borderColor: "#1c2333", marginBottom: 12,
  },
  seg: {
    flexDirection: "row", backgroundColor: "#0d1117", borderRadius: 12,
    padding: 4, marginBottom: 14, borderWidth: 1, borderColor: "#1c2333",
  },
  segBtn: { flex: 1, paddingVertical: 10, borderRadius: 9, alignItems: "center" },
  segBuy: { backgroundColor: "#34e0a1" },
  segSell: { backgroundColor: "#ff5d6c" },
  segTxt: { color: "#8b96ab", fontWeight: "800", fontSize: 14 },
  segTxtOn: { color: "#0a0d14" },
  label: { color: "#8b96ab", fontSize: 11, marginBottom: 6, textTransform: "uppercase", letterSpacing: 0.6 },
  amtRow: {
    flexDirection: "row", alignItems: "center", backgroundColor: "#0d1117",
    borderRadius: 12, borderWidth: 1, borderColor: "#1c2333", paddingHorizontal: 12,
  },
  amtInput: {
    flex: 1, color: "#e8edf7", fontSize: 24, fontFamily: "monospace",
    paddingVertical: 12, paddingRight: 8,
  },
  amtUnit: { color: "#8b96ab", fontSize: 14, fontWeight: "700", fontFamily: "monospace" },
  input: {},
  balRow: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: 6, marginBottom: 4 },
  dim: { color: "#8b96ab", fontSize: 12 },
  maxTxt: { color: "#5ee6ff", fontSize: 12, fontWeight: "800", letterSpacing: 0.5 },
  quoteBox: {
    backgroundColor: "#0d1117", borderRadius: 12, padding: 12,
    borderWidth: 1, borderColor: "#1c2333", marginVertical: 12,
  },
  qRow: { flexDirection: "row", justifyContent: "space-between", paddingVertical: 4 },
  qKey: { color: "#8b96ab", fontSize: 13 },
  qVal: { color: "#e8edf7", fontSize: 13, fontFamily: "monospace" },
  qValStrong: { color: "#5ee6ff", fontSize: 15, fontWeight: "800" },
  primary: {
    backgroundColor: "#34e0a1", borderRadius: 13, paddingVertical: 14,
    alignItems: "center", marginTop: 4,
  },
  primarySell: { backgroundColor: "#ff5d6c" },
  primaryTxt: { color: "#0a0d14", fontWeight: "900", fontSize: 16, letterSpacing: 0.4 },
  msg: { color: "#ffb454", fontSize: 13, marginTop: 10, textAlign: "center", lineHeight: 18 },
  msgBad: { color: "#ff5d6c" },
  orderBox: {
    marginTop: 12, backgroundColor: "#0d1117", borderRadius: 12, padding: 12,
    borderWidth: 1, borderColor: "#34e0a1",
  },
  orderTitle: { color: "#34e0a1", fontWeight: "800", fontSize: 14, marginBottom: 4 },
  payAddr: { color: "#e8edf7", fontFamily: "monospace", fontSize: 11.5, marginVertical: 6, lineHeight: 17 },
  copyBtn: {
    borderWidth: 1, borderColor: "#5ee6ff", borderRadius: 9,
    paddingVertical: 8, alignItems: "center", marginTop: 4,
  },
  copyTxt: { color: "#5ee6ff", fontWeight: "700", fontSize: 13 },
  cardTitle: { color: "#e8edf7", fontSize: 15, fontWeight: "700", marginBottom: 6 },
  actRow: {
    flexDirection: "row", justifyContent: "space-between", alignItems: "center",
    paddingVertical: 7, borderBottomWidth: 1, borderBottomColor: "#1c2333",
  },
  actKind: { color: "#e8edf7", fontSize: 13, fontWeight: "700" },
  actAmt: { color: "#5ee6ff", fontSize: 13, fontFamily: "monospace", fontWeight: "700" },
});
