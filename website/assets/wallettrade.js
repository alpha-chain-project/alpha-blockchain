/* Wallet page — Buy/Sell ALPHA with USDT (trade desk) + platform cash-out.
   Buy:    send USDT (BEP-20) to the treasury → platform credits → ALPHA is
           bought automatically at the live price and sent to the wallet.
   Sell:   ALPHA is sent to the treasury automatically → USDT (BEP-20) is
           paid straight to the BSC address. Gas is platform-sponsored.
   Platform: leftover platform USDT (failed payouts, unspent deposits)
           can still be cashed out to any BSC address. */
(function () {
  const $ = id => document.getElementById(id);
  let minDep = 0.01, minWd = 0.01, minSwap = 0.01;
  let wt = "buy";
  let wallet = null;          // {bsc, alpha} from the on-device wallet
  let acct = "";              // alpha address actually used for orders
  let pending = null;
  let poll = null;
  let usdtBal = 0;
  let alphaMature = null;     // spendable ALPHA (from wallet-core _lastMature)
  let quoteTimer = null;

  async function jget(p) {
    const r = await fetch("/api/" + p, { cache: "no-store" });
    const j = await r.json();
    if (!r.ok || j.error) throw new Error(j.error || "request failed");
    return j;
  }
  async function jpost(p, b) {
    const r = await fetch("/api/" + p, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(b) });
    const j = await r.json();
    if (!r.ok || j.error) throw new Error(j.error || "request failed");
    return j;
  }
  function setMsg(t, bad) {
    const m = $("wtmsg");
    if (!m) return;
    m.textContent = t || "";
    m.className = "note-sm " + (bad ? "errbox" : "");
  }
  function fmt(n) {
    return Number(n || 0).toLocaleString("en-US",
      { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }
  function fmtAlpha(n) {
    return Number(n || 0).toLocaleString("en-US",
      { maximumFractionDigits: 8 });
  }
  const BSC_RE = /^0x[0-9a-fA-F]{40}$/;
  const floor2 = n => Math.floor(Number(n) * 100) / 100;

  async function refreshMarket() {
    try {
      const m = await jget("trade/market");
      const t = $("wttreasury"), c = $("wtusdtcontract");
      if (t && m.bsc_treasury && !t.value) t.value = m.bsc_treasury;
      if (c && m.usdt_contract) c.textContent = m.usdt_contract;
      if (m.min_deposit_usdt) minDep = Number(m.min_deposit_usdt) || 0.01;
      if (m.min_withdraw_usdt) minWd = Number(m.min_withdraw_usdt) || 0.01;
      if (m.min_swap_usdt) minSwap = Number(m.min_swap_usdt) || 0.01;
    } catch (e) {}
  }
  async function refreshBal() {
    const el = $("wtwdbal");
    if (!acct) { if (el) el.textContent = "Platform balance: open wallet first"; return; }
    try {
      const b = await jget("trade/balance?account=" + encodeURIComponent(acct));
      usdtBal = Number(b.usdt) || 0;
      if (el) el.textContent = "Platform balance: " + fmt(usdtBal) + " USDT";
    } catch (e) {
      if (el) el.textContent = "Platform balance: unavailable";
    }
  }
  function refreshAlpha() {
    try { alphaMature = (typeof _lastMature !== "undefined") ? _lastMature : null; }
    catch (e) { alphaMature = null; }
    const el = $("wtsellbal");
    if (el) el.textContent = alphaMature != null
      ? "Your ALPHA (spendable): " + fmtAlpha(alphaMature) + " α"
      : "Your ALPHA (spendable): —";
  }
  // live ≈ quote under the amount field of the visible tab
  function paintQuote() {
    if (quoteTimer) { clearTimeout(quoteTimer); quoteTimer = null; }
    quoteTimer = setTimeout(async () => {
      const side = wt === "sell" ? "sell" : "buy";
      const inp = wt === "sell" ? $("wtseltamt") : $("wtdepamt");
      const out = wt === "sell" ? $("wtsellquote") : $("wtbuyquote");
      if (!inp || !out) return;
      const amt = Number(inp.value);
      if (!(amt > 0)) { out.textContent = ""; return; }
      try {
        const q = await jget("trade/quote?side=" + side +
          "&amount=" + encodeURIComponent(String(amt)));
        out.innerHTML = side === "buy"
          ? "≈ <b>" + fmtAlpha(q.alpha) + " ALPHA</b> at $" + fmt(q.price) +
            " / ALPHA (incl. fee)"
          : "≈ <b>" + fmt(q.usdt) + " USDT</b> at $" + fmt(q.price) +
            " / ALPHA (incl. fee)";
      } catch (e) {
        out.textContent = e.message || "quote unavailable";
      }
    }, 350);
  }

  async function detect() {
    if (typeof evmAddrFromStoredWallet !== "function") { paintState(false); return; }
    try { wallet = await evmAddrFromStoredWallet(); } catch (e) { wallet = null; }
    acct = "";
    try { acct = (typeof walletAddress === "function" && walletAddress()) || ""; } catch (e) {}
    if (!acct && wallet && wallet.alpha) acct = wallet.alpha;
    paintState(!!acct);
    if (acct) {
      // sell / cash-out destination pre-fills from the connected BSC wallet;
      // deposit sender stays empty — it is optional now (unique-amount
      // matching credits by amount alone, exchanges included)
      if (wallet && wallet.bsc) {
        ["wtwdbsc", "wtbscsell"].forEach(id => {
          const el = $(id);
          if (el && !el.value.trim()) el.value = wallet.bsc;
        });
      }
      refreshBal();
      refreshAlpha();
    }
  }
  function paintState(ok) {
    const st = $("wtstate"), rv = $("wtreview");
    if (ok) {
      if (st) st.innerHTML = `<span style="color:var(--finality,#34e0a1)">✓ Wallet connected · ` +
        `<span class="mono">${acct.slice(0, 12)}…${acct.slice(-4)}</span></span>`;
      if (rv) rv.disabled = false;
    } else {
      if (st) st.innerHTML = `<a href="#wallet" style="color:var(--accent,#5ee6ff)">🔓 Open your wallet above to buy / sell ALPHA →</a>`;
      if (rv) rv.disabled = true;
    }
  }

  function showWt(t) {
    wt = t;
    document.querySelectorAll("#wttabs button").forEach(b =>
      b.classList.toggle("on", b.dataset.wt === t));
    $("wt-buy").classList.toggle("hidden", t !== "buy");
    $("wt-sell").classList.toggle("hidden", t !== "sell");
    $("wt-platform").classList.toggle("hidden", t !== "platform");
    $("wtconfirm").classList.add("hidden");
    $("wtresult").classList.add("hidden");
    setMsg("");
    paintQuote();
  }

  function validate() {
    if (!acct) throw new Error("Open your wallet first — trading needs your ALPHA address.");
    if (wt === "buy") {
      const amt = Number($("wtdepamt").value);
      if (!(amt >= minDep)) throw new Error("Minimum is " + fmt(minDep) + " USDT.");
      return { kind: "buy",
               path: "trade/deposit",
               body: { alpha_address: acct, bsc_address: "", usdt: String(amt),
                       for_swap: true },
               confirm: "" };   // filled by review() once the unique amount is known
    }
    if (wt === "sell") {
      const bsc = $("wtbscsell").value.trim();
      const amt = Number($("wtseltamt").value);
      if (!BSC_RE.test(bsc)) throw new Error("Enter a valid BSC address (0x + 40 hex).");
      if (!(amt > 0)) throw new Error("Enter an ALPHA amount to sell.");
      if (alphaMature != null && amt > alphaMature + 1e-9)
        throw new Error("Not enough spendable ALPHA — you have " +
          fmtAlpha(alphaMature) + " α.");
      return { kind: "sell",
               path: "trade/sell",
               body: { alpha_address: acct, amount: String(amt),
                       alpha_amount: String(amt), bsc_address: bsc },
               confirm: "" };
    }
    // platform cash-out — leftover platform USDT → BSC
    const bsc = $("wtwdbsc").value.trim();
    const amt = Number($("wtwdamt").value);
    if (!BSC_RE.test(bsc)) throw new Error("Enter a valid BSC address (0x + 40 hex).");
    if (!(amt >= minWd)) throw new Error("Minimum is " + fmt(minWd) + " USDT.");
    if (amt > usdtBal + 1e-9)
      throw new Error("Not enough USDT on the platform — you have " + fmt(usdtBal) + " USDT.");
    return { kind: "platform",
             path: "trade/withdraw",
             body: { alpha_address: acct, bsc_address: bsc, usdt: String(amt) },
             confirm: `Cash out ${fmt(amt)} USDT to ${bsc} on the BSC network. USDT leaves your platform balance and is sent to that address. No BNB or gas needed from you — the platform covers BSC network fees.` };
  }

  async function review() {
    setMsg("");
    $("wtresult").classList.add("hidden");
    try {
      const v = validate();
      const quoteAmt = wt === "sell" ? v.body.amount : v.body.usdt;
      if (wt === "buy") {
        // reserve the unique 4-decimal amount now so the review screen shows
        // exactly what the user must send — confirm uses it verbatim
        const prev = await jget("trade/deposit-amount?amount=" +
          encodeURIComponent(v.body.usdt) +
          "&alpha=" + encodeURIComponent(acct) +
          "&bsc=" + encodeURIComponent(wallet && wallet.bsc ? wallet.bsc : ""));
        v.body.usdt = prev.usdt;
        let est = "";
        try {
          const q = await jget("trade/quote?side=buy&amount=" +
            encodeURIComponent(quoteAmt));
          est = ` Estimated ~${fmtAlpha(q.alpha)} ALPHA at $${fmt(q.price)} / ALPHA.`;
        } catch (e) {}
        v.confirm = `Buy ALPHA: send EXACTLY ${prev.usdt} USDT (BEP-20, BSC ` +
          `network) — includes a 1 USDT buffer over your ${quoteAmt} USDT ` +
          `entry.${est} Once the deposit confirms, the platform buys ` +
          `ALPHA automatically and sends it to your wallet — nothing else ` +
          `to do. Works from Binance, MetaMask, Trust Wallet or any ` +
          `exchange — no BNB or BSC address needed.`;
      } else if (wt === "sell") {
        let q = null;
        try {
          q = await jget("trade/quote?side=sell&amount=" +
            encodeURIComponent(quoteAmt));
        } catch (e) {}
        const est = q ? ` Estimated ~${fmt(q.usdt)} USDT at $${fmt(q.price)} / ALPHA.` : "";
        v.confirm = `Sell ${v.body.amount} ALPHA → receive ~${q ? fmt(q.usdt) : "—"} ` +
          `USDT on the BSC network to ${v.body.bsc_address}.${est} ` +
          `Your ALPHA is sent to the treasury automatically — USDT is ` +
          `paid straight to that BSC address once it confirms. Gas is ` +
          `covered by the platform; no BNB needed.`;
      } else {
        // platform cash-out — quote endpoint has no "platform" side; the
        // balance + minimum checks in validate() are enough
        pending = v;
        $("wtconfirmtxt").textContent = v.confirm +
          " Minimum is " + fmt(minWd) + " USDT.";
        $("wtconfirm").classList.remove("hidden");
        return;
      }
      await jget("trade/quote?side=" + (wt === "sell" ? "sell" : "buy") +
        "&amount=" + encodeURIComponent(quoteAmt));
      pending = v;
      $("wtconfirmtxt").textContent = v.confirm +
        (wt === "platform" ? " Minimum is " + fmt(minWd) + " USDT."
                           : " Minimum is " + fmt(minDep) + " USDT.");
      $("wtconfirm").classList.remove("hidden");
    } catch (e) { setMsg(e.message, true); }
  }

  function explorer(order) {
    const h = order.payout_txid || order.txhash;
    if (!h) return "";
    return String(h).startsWith("0x")
      ? ` <a href="https://bscscan.com/tx/${h}" target="_blank" rel="noopener">BSC tx</a>`
      : ` <a href="explorer.html#tx/${h}">ALPHA tx</a>`;
  }

  async function confirm() {
    if (!pending) return;
    $("wtconfirmbtn").disabled = true;
    try {
      const order = await jpost(pending.path, pending.body);
      $("wtconfirm").classList.add("hidden");
      $("wtresult").classList.remove("hidden");
      let pay = "", note = "";
      if (pending.kind === "buy" && order.pay_to) {
        pay = `<div class="note-sm"><b>Send EXACTLY</b> <span class="mono" style="font-size:14px;color:var(--finality,#34e0a1)">${order.pay_amount} ${order.pay_asset}</span> (BEP-20) to:<br>` +
          `<span class="mono" style="word-break:break-all">${order.pay_to}</span> ` +
          `<button class="btn btn-ghost" id="wtcopypay" type="button" style="padding:2px 8px;font-size:12px">⧉ Copy</button>` +
          `<div style="margin-top:4px">⚠ The amount has a unique tail — send <b>exactly</b> ${order.pay_amount}, not a rounded amount. Once it confirms, ALPHA is bought automatically. Any sub-cent dust stays as platform balance (cash-out tab).</div></div>`;
      } else if (pending.kind === "sell" && order.pay_to) {
        pay = `<div class="note-sm"><b>Auto-send:</b> ${order.pay_amount} ALPHA → treasury ` +
          `<span class="mono" style="word-break:break-all">${order.pay_to}</span>. ` +
          `USDT is paid to your BSC address once the deposit confirms.</div>`;
      } else if (pending.kind === "platform") {
        pay = `<div class="note-sm">USDT will be sent on BSC to <span class="mono" style="word-break:break-all">${order.bsc_address || ""}</span> once the withdrawal settles.</div>`;
      }
      $("wtresult").innerHTML =
        `<div class="okbox">${pending.kind === "buy" ? "Buy" : pending.kind === "sell" ? "Sell" : "Withdrawal"} order ${order.id} is ${order.status}.</div>` + pay +
        `<div class="note-sm" id="wtordstat">Waiting for settlement…</div>`;
      const cp = $("wtcopypay");
      if (cp) cp.onclick = () => {
        navigator.clipboard && navigator.clipboard.writeText(order.pay_to);
        cp.textContent = "Copied ✓";
      };
      /* sells are fully automatic: the review Confirm above was the approval,
         so broadcast the ALPHA deposit straight from this wallet — same as
         the trade desk. Falls back to manual instructions on error. */
      if (pending.kind === "sell" && typeof send === "function") {
        const st = $("wtordstat");
        try {
          if (window.HD && !window.HD.hybrid && window.alphaShowUpgrade)
            await window.alphaShowUpgrade();
          if (st) st.textContent = `Sending ${order.pay_amount} ALPHA to the treasury…`;
          const txids = await send({ to: order.pay_to, amt: Number(order.pay_amount),
                       confirm: true, headless: true });
          if (!txids) {
            if (st) st.textContent = "Send cancelled — the order stays open; send " +
              "manually from Send ALPHA or cancel the order.";
          } else if (st) {
            st.textContent = "✓ ALPHA sent — waiting for block confirmation…";
          }
        } catch (e) {
          if (st) st.innerHTML = `Auto-send failed: ${e.message} — send ` +
            `${order.pay_amount} ALPHA manually via Send ALPHA to ` +
            `<span class="mono">${order.pay_to}</span> before the order expires.`;
        }
      }
      watch(order.id, pending.kind);
      refreshBal();
      refreshAlpha();
    } catch (e) {
      $("wtresult").classList.remove("hidden");
      $("wtresult").innerHTML = `<div class="errbox">${e.message}</div>`;
    } finally {
      $("wtconfirmbtn").disabled = false;
    }
  }

  let chainBuyTried = false;
  function watch(id, kind) {
    if (poll) clearInterval(poll);
    chainBuyTried = false;
    poll = setInterval(async () => {
      try {
        const o = await jget("trade/order/" + id);
        const el = $("wtordstat");
        if (!el) return;
        el.innerHTML = `Status: ${o.status}` + explorer(o) +
          (o.error ? " · " + o.error : "");
        /* buy chain: deposit paid → platform balance credited → buy ALPHA
           automatically at the live price (2-decimal amount; sub-cent dust
           stays withdrawable on the platform tab) */
        if (kind === "buy" && o.status === "paid" && !chainBuyTried) {
          chainBuyTried = true;
          // the settler auto-buys for_swap deposits server-side — reuse
          // that order if it already exists instead of double-buying
          if (o.buy_id) {
            el.innerHTML = `Deposit confirmed — ALPHA buy order ${o.buy_id} placed. ` +
              `<span class="note-sm">Waiting for settlement…</span>`;
            watch(o.buy_id, "order");
            return;
          }
          const buyAmt = floor2(o.usdt);
          el.innerHTML = `Deposit received — buying ALPHA with ${fmt(buyAmt)} USDT…`;
          try {
            const bo = await jpost("trade/buy",
              { alpha_address: acct, usdt: String(buyAmt) });
            el.innerHTML = `✓ Deposit confirmed — ALPHA buy order ${bo.id} placed. ` +
              `<span class="note-sm">Waiting for settlement…</span>`;
            watch(bo.id, "order");
            return;
          } catch (e) {
            el.innerHTML = `Deposit received, but the ALPHA buy failed: ${e.message} — ` +
              `the USDT is in your platform balance; buy on the trade desk or ` +
              `cash out on the platform tab.`;
          }
        }
        if (["paid", "expired", "review", "cancelled"].includes(o.status)) {
          clearInterval(poll); poll = null;
          refreshBal();
          refreshAlpha();
        }
      } catch (e) {}
    }, 4000);
  }

  /* ---------------- wiring ---------------- */
  document.querySelectorAll("#wttabs button").forEach(b =>
    b.onclick = () => showWt(b.dataset.wt));
  $("wtreview") && ($("wtreview").onclick = review);
  $("wtconfirmbtn") && ($("wtconfirmbtn").onclick = confirm);
  $("wtcancelbtn") && ($("wtcancelbtn").onclick = () => $("wtconfirm").classList.add("hidden"));
  $("wtcopytreasury") && ($("wtcopytreasury").onclick = () => {
    const t = $("wttreasury").value;
    if (navigator.clipboard && t) {
      navigator.clipboard.writeText(t);
      $("wtcopytreasury").textContent = "Copied ✓";
      setTimeout(() => { $("wtcopytreasury").textContent = "⧉ Copy"; }, 1200);
    }
  });
  document.querySelectorAll(".wtpaste").forEach(b => b.onclick = async () => {
    const inp = $(b.dataset.paste);
    if (!inp) return;
    try {
      const t = await navigator.clipboard.readText();
      if (t && t.trim()) {
        inp.value = t.trim();
        b.textContent = "Pasted ✓";
        setTimeout(() => { b.textContent = "Paste"; }, 1200);
      }
    } catch (e) { inp.focus(); }
  });
  ["wtdepamt", "wtseltamt"].forEach(id => {
    const inp = $(id);
    if (inp) inp.addEventListener("input", paintQuote);
  });
  document.querySelectorAll("#usdtcard .qchip").forEach(b => b.onclick = () => {
    const inp = $(b.dataset.target);
    if (!inp) return;
    if (inp.id === "wtseltamt") {
      // sell chips are % of spendable ALPHA (MAX keeps a fee buffer)
      const p = Number(b.dataset.pct) / 100;
      inp.value = alphaMature != null
        ? String(Math.floor(alphaMature * (p >= 1 ? 0.999 : p) * 1e8) / 1e8)
        : "";
    } else {
      inp.value = b.dataset.pct !== undefined
        ? Math.max(0, usdtBal * Number(b.dataset.pct) / 100).toFixed(2)
        : b.dataset.v;
    }
    inp.dispatchEvent(new Event("input"));
  });

  refreshMarket();
  detect();
  showWt("buy");
  setInterval(detect, 8000);          // wallet open/lock changes
  setInterval(refreshBal, 15000);
  setInterval(refreshAlpha, 15000);
})();
