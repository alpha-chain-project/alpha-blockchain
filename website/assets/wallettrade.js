/* Wallet page — USDT deposit/withdraw for the trade desk.
   Deposit: send USDT (BEP-20) on BSC to the treasury → platform balance.
   Withdraw: platform balance USDT → sent on BSC to any address. */
(function () {
  const $ = id => document.getElementById(id);
  let minDep = 0.01, minWd = 0.01;   // from trade/market — no practical minimum
  let wt = "deposit";
  let wallet = null;          // {bsc, alpha} from the on-device wallet
  let acct = "";              // alpha address actually used for orders
  let pending = null;
  let poll = null;
  let usdtBal = 0;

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
  const BSC_RE = /^0x[0-9a-fA-F]{40}$/;

  async function refreshMarket() {
    try {
      const m = await jget("trade/market");
      const t = $("wttreasury"), c = $("wtusdtcontract");
      if (t && m.bsc_treasury && !t.value) t.value = m.bsc_treasury;
      if (c && m.usdt_contract) c.textContent = m.usdt_contract;
      if (m.min_deposit_usdt) minDep = Number(m.min_deposit_usdt) || 0.01;
      if (m.min_withdraw_usdt) minWd = Number(m.min_withdraw_usdt) || 0.01;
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

  async function detect() {
    if (typeof evmAddrFromStoredWallet !== "function") { paintState(false); return; }
    try { wallet = await evmAddrFromStoredWallet(); } catch (e) { wallet = null; }
    acct = "";
    try { acct = (typeof walletAddress === "function" && walletAddress()) || ""; } catch (e) {}
    if (!acct && wallet && wallet.alpha) acct = wallet.alpha;
    paintState(!!acct);
    if (acct) {
      // withdraw destination pre-fills from the connected BSC wallet;
      // deposit sender stays empty — it is optional now (unique-amount
      // matching credits by amount alone, exchanges included)
      if (wallet && wallet.bsc) {
        const wd = $("wtwdbsc");
        if (wd && !wd.value.trim()) wd.value = wallet.bsc;
      }
      refreshBal();
    }
  }
  function paintState(ok) {
    const st = $("wtstate"), rv = $("wtreview");
    if (ok) {
      if (st) st.innerHTML = `<span style="color:var(--finality,#34e0a1)">✓ Wallet connected · ` +
        `<span class="mono">${acct.slice(0, 12)}…${acct.slice(-4)}</span></span>`;
      if (rv) rv.disabled = false;
    } else {
      if (st) st.innerHTML = `<a href="#wallet" style="color:var(--accent,#5ee6ff)">🔓 Open your wallet above to deposit / withdraw USDT →</a>`;
      if (rv) rv.disabled = true;
    }
  }

  function showWt(t) {
    wt = t;
    document.querySelectorAll("#wttabs button").forEach(b =>
      b.classList.toggle("on", b.dataset.wt === t));
    $("wt-deposit").classList.toggle("hidden", t !== "deposit");
    $("wt-withdraw").classList.toggle("hidden", t !== "withdraw");
    $("wtconfirm").classList.add("hidden");
    $("wtresult").classList.add("hidden");
    setMsg("");
  }

  function validate() {
    if (!acct) throw new Error("Open your wallet first — deposit/withdraw needs your ALPHA address.");
    if (wt === "deposit") {
      const amt = Number($("wtdepamt").value);
      if (!(amt >= minDep)) throw new Error("Minimum deposit is " + fmt(minDep) + " USDT.");
      return { path: "trade/deposit",
               body: { alpha_address: acct, bsc_address: "", usdt: String(amt) },
               confirm: "" };   // filled by review() once the unique amount is known
    }
    const bsc = $("wtwdbsc").value.trim();
    const amt = Number($("wtwdamt").value);
    if (!BSC_RE.test(bsc)) throw new Error("Enter a valid BSC address (0x + 40 hex).");
    if (!(amt >= minWd)) throw new Error("Minimum withdrawal is " + fmt(minWd) + " USDT.");
    if (amt > usdtBal + 1e-9)
      throw new Error("Not enough USDT on the platform — you have " + fmt(usdtBal) + " USDT.");
    return { path: "trade/withdraw",
             body: { alpha_address: acct, bsc_address: bsc, usdt: String(amt) },
             confirm: `Withdraw ${fmt(amt)} USDT to ${bsc} on the BSC network. USDT leaves your platform balance and is sent to that address. No BNB or gas needed from you — the platform covers BSC network fees.` };
  }

  async function review() {
    setMsg("");
    $("wtresult").classList.add("hidden");
    try {
      const v = validate();
      const quoteAmt = v.body.usdt;
      if (wt === "deposit") {
        // reserve the unique 4-decimal amount now so the review screen shows
        // exactly what the user must send — confirm uses it verbatim
        const prev = await jget("trade/deposit-amount?amount=" +
          encodeURIComponent(v.body.usdt) +
          "&alpha=" + encodeURIComponent(acct) +
          "&bsc=" + encodeURIComponent(wallet && wallet.bsc ? wallet.bsc : ""));
        v.body.usdt = prev.usdt;
        v.confirm = `Deposit ${prev.usdt} USDT (BEP-20, BSC network) — includes a ` +
          `1 USDT buffer over your ${quoteAmt} USDT entry. Send ` +
          `exactly ${prev.usdt} USDT to the treasury address on this page ` +
          `— the unique tail identifies your deposit automatically. Works from ` +
          `Binance, MetaMask, Trust Wallet or any exchange — no BNB or BSC ` +
          `address needed. No USDT balance is required — this order is how you ` +
          `add USDT to your platform balance.`;
      }
      await jget("trade/quote?side=" + wt + "&amount=" + encodeURIComponent(quoteAmt));
      pending = v;
      $("wtconfirmtxt").textContent = v.confirm +
        (wt === "deposit" ? " Minimum is " + fmt(minDep) + " USDT."
                          : " Minimum is " + fmt(minWd) + " USDT.");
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
      let pay = "";
      if (wt === "deposit" && order.pay_to) {
        pay = `<div class="note-sm"><b>Send EXACTLY</b> <span class="mono" style="font-size:14px;color:var(--finality,#34e0a1)">${order.pay_amount} ${order.pay_asset}</span> (BEP-20) to:<br>` +
          `<span class="mono" style="word-break:break-all">${order.pay_to}</span> ` +
          `<button class="btn btn-ghost" id="wtcopypay" type="button" style="padding:2px 8px;font-size:12px">⧉ Copy</button>` +
          `<div style="margin-top:4px">⚠ The amount has a unique tail — send <b>exactly</b> ${order.pay_amount}, not a rounded amount. Works from Binance, MetaMask, Trust Wallet — no BNB needed.</div></div>`;
      } else if (wt === "withdraw") {
        pay = `<div class="note-sm">USDT will be sent on BSC to <span class="mono" style="word-break:break-all">${order.bsc_address || ""}</span> once the withdrawal settles.</div>`;
      }
      $("wtresult").innerHTML =
        `<div class="okbox">${wt === "deposit" ? "Deposit" : "Withdrawal"} ${order.id} is ${order.status}.</div>` + pay +
        `<div class="note-sm" id="wtordstat">Waiting for settlement…</div>`;
      const cp = $("wtcopypay");
      if (cp) cp.onclick = () => {
        navigator.clipboard && navigator.clipboard.writeText(order.pay_to);
        cp.textContent = "Copied ✓";
      };
      watch(order.id);
      refreshBal();
    } catch (e) {
      $("wtresult").classList.remove("hidden");
      $("wtresult").innerHTML = `<div class="errbox">${e.message}</div>`;
    } finally {
      $("wtconfirmbtn").disabled = false;
    }
  }

  function watch(id) {
    if (poll) clearInterval(poll);
    poll = setInterval(async () => {
      try {
        const o = await jget("trade/order/" + id);
        const el = $("wtordstat");
        if (!el) return;
        el.innerHTML = `Status: ${o.status}` + explorer(o) +
          (o.error ? " · " + o.error : "");
        if (["paid", "expired", "review", "cancelled"].includes(o.status)) {
          clearInterval(poll); poll = null;
          refreshBal();
        }
      } catch (e) {}
    }, 8000);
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
  document.querySelectorAll("#usdtcard .qchip").forEach(b => b.onclick = () => {
    const inp = $(b.dataset.target);
    if (!inp) return;
    inp.value = b.dataset.pct !== undefined
      ? Math.max(0, usdtBal * Number(b.dataset.pct) / 100).toFixed(2)
      : b.dataset.v;
    inp.dispatchEvent(new Event("input"));
  });

  refreshMarket();
  detect();
  setInterval(detect, 8000);          // wallet open/lock changes
  setInterval(refreshBal, 15000);
})();
