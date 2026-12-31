/* EVM (BSC/Ethereum) support for the Alpha wallet — fully self-contained.
   - Derives the BSC address from the wallet seed at m/44'/60'/0'/0/i
     (standard BIP32/BIP44 — same 0x address in MetaMask / Trust Wallet).
   - Signs + broadcasts BSC transactions (EIP-1559) entirely in-browser.
   - No dependency on wallet-core.js — safe to load on any page. */

/* ===================== secp256k1 + hashes (self-contained) ================= */
const _eP=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2Fn;
const _eN=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
const _eGx=0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798n;
const _eGy=0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8n;
const _eMod=(a)=>((a%_eP)+_eP)%_eP;
const _eModN=(a)=>((a%_eN)+_eN)%_eN;
const _eInvM=(x,m)=>{let a=((x%m)+m)%m,b=m,u=1n,v=0n;while(b){const q=a/b;[a,b]=[b,a%b];[u,v]=[v,u-q*v];}return ((u%m)+m)%m;};
const _eInv=x=>_eInvM(x,_eP);
const _eInvN=x=>_eInvM(x,_eN);
function _ePadd(p,q){
  if(!p)return q;if(!q)return p;
  const[x1,y1]=p,[x2,y2]=q;
  if(x1===x2)return _eMod(y1+y2)===0n?null:_ePdouble(p);
  const m=_eMod(_eMod(y2-y1)*_eInv(x2-x1)),x3=_eMod(m*m-x1-x2);
  return[x3,_eMod(m*(x1-x3)-y1)];
}
function _ePdouble(p){
  if(!p)return null;const[x,y]=p;
  const m=_eMod(3n*x*x*_eInv(2n*y)),x3=_eMod(m*m-2n*x);
  return[x3,_eMod(m*(x-x3)-y)];
}
function _ePmult(k,p=[_eGx,_eGy]){
  let r=null;while(k){if(k&1n)r=_ePadd(r,p);p=_ePdouble(p);k>>=1n;}return r;
}
const _eB2hex=b=>[...b].map(x=>x.toString(16).padStart(2,"0")).join("");
function _eHexToB(h){const a=new Uint8Array(h.length/2);for(let i=0;i<a.length;i++)a[i]=parseInt(h.substr(i*2,2),16);return a;}
const _eB2n=b=>{let n=0n;for(const x of b)n=(n<<8n)+BigInt(x);return n;};
const _eN2b=(n,len)=>{const a=new Uint8Array(len);for(let i=len-1;i>=0;i--){a[i]=Number(n&255n);n>>=8n;}return a;};
function _ePrivToPub(priv,compressed=true){
  const[x,y]=_ePmult(priv);
  if(!compressed)return Uint8Array.from([4,..._eN2b(x,32),..._eN2b(y,32)]);
  return Uint8Array.from([y&1n?3:2,..._eN2b(x,32)]);
}
async function _eHmac512(key,data){
  const k=await crypto.subtle.importKey("raw",key,{name:"HMAC",hash:"SHA-512"},false,["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC",k,data));
}
async function _eBip32Master(seed){
  const I=await _eHmac512(new TextEncoder().encode("Bitcoin seed"),seed);
  return{priv:_eB2n(I.slice(0,32)),cc:I.slice(32)};
}
function _eCatArr(list){const o=[];for(const a of list)o.push(...a);return new Uint8Array(o);}
const _eU32be=i=>new Uint8Array([(i>>>24)&255,(i>>>16)&255,(i>>>8)&255,i&255]);
async function _eCkd(k,i){
  const hard=i>=0x80000000;
  const data=hard?_eCatArr([new Uint8Array([0]),_eN2b(k.priv,32),_eU32be(i)])
                 :_eCatArr([_ePrivToPub(k.priv,true),_eU32be(i)]);
  const I=await _eHmac512(k.cc,data);
  return{priv:_eModN(_eB2n(I.slice(0,32))+k.priv),cc:I.slice(32)};
}

/* ---- Keccak-256 (Ethereum variant, pad 0x01) ---- */
const _KRC = [
  0x0000000000000001n,0x0000000000008082n,0x800000000000808an,
  0x8000000080008000n,0x000000000000808bn,0x0000000080000001n,
  0x8000000080008081n,0x8000000000008009n,0x000000000000008an,
  0x0000000000000088n,0x0000000080008009n,0x000000008000000an,
  0x000000008000808bn,0x800000000000008bn,0x8000000000008089n,
  0x8000000000008003n,0x8000000000008002n,0x8000000000000080n,
  0x000000000000800an,0x800000008000000an,0x8000000080008081n,
  0x8000000000008080n,0x0000000080000001n,0x8000000080008008n];
const _KR = [
  [0n,36n,3n,41n,18n],[1n,44n,10n,45n,2n],[62n,6n,43n,15n,61n],[28n,55n,25n,21n,56n],
  [27n,20n,39n,8n,14n]];
const _M64 = (1n<<64n)-1n;
function _keccakF(s){
  for(let r=0;r<24;r++){
    const c=[],d=[];
    for(let x=0;x<5;x++)c[x]=s[x]^s[x+5]^s[x+10]^s[x+15]^s[x+20];
    for(let x=0;x<5;x++)d[x]=c[(x+4)%5]^((_eM64rot(c[(x+1)%5],1n))&_M64);
    for(let x=0;x<5;x++)for(let y=0;y<5;y++)s[x+5*y]^=d[x];
    const b=new Array(25);
    for(let x=0;x<5;x++)for(let y=0;y<5;y++)
      b[y+5*((2*x+3*y)%5)]=((_eRotl(s[x+5*y],_KR[x][y]))&_M64);
    for(let x=0;x<5;x++)for(let y=0;y<5;y++)
      s[x+5*y]=b[x+5*y]^((_M64^b[(x+1)%5+5*y])&b[(x+2)%5+5*y]);
    s[0]^=_KRC[r];
  }
}
const _eRotl=(v,n)=>((v<<n)|(v>>(64n-n)))&_M64;
const _eM64rot=(v,n)=>((v<<n)|(v>>(64n-n)))&_M64;
function keccak256(data){
  const rate=136, s=new Array(25).fill(0n);
  const bytes=data instanceof Uint8Array?data:new Uint8Array(data);
  const absorb=(blk)=>{
    for(let i=0;i<rate;i++)s[i>>3]^=BigInt(blk[i])<<BigInt(8*(i&7));
    _keccakF(s);
  };
  let off=0;
  while(bytes.length-off>=rate){absorb(bytes.slice(off,off+rate));off+=rate;}
  const tail=new Uint8Array(rate);
  tail.set(bytes.slice(off));
  tail[bytes.length-off]=0x01;
  tail[rate-1]|=0x80;
  absorb(tail);
  const out=new Uint8Array(32);
  for(let i=0;i<32;i++)out[i]=Number((s[i>>3]>>BigInt(8*(i&7)))&255n);
  return out;
}

/* ---- EVM address (BIP44 coin type 60, standard big-endian CKD) ---- */
function evmAddressFromPub(pub65){
  const h=keccak256(pub65.slice(1));   // strip 0x04 → X||Y
  return "0x"+_eB2hex(h.slice(12));
}
function evmChecksum(addr){
  const a=addr.toLowerCase().slice(2);
  const h=_eB2hex(keccak256(new TextEncoder().encode(a)));
  let out="0x";
  for(let i=0;i<40;i++)out+=parseInt(h[i],16)>=8?a[i].toUpperCase():a[i];
  return out;
}
async function deriveEvm(seedBytes,index=0){
  let k=await _eBip32Master(seedBytes);
  for(const i of [0x8000002c,0x8000003c,0x80000000,0,index])k=await _eCkd(k,i); // m/44'/60'/0'/0/i
  const pub=_ePrivToPub(k.priv,false);
  const raw=evmAddressFromPub(pub);
  return{priv:_eN2b(k.priv,32),privBig:k.priv,addr:evmChecksum(raw),raw};
}

/* ---- BSC JSON-RPC (browser → public endpoint, CORS-enabled) ---- */
const BSC_RPCS=[
  "https://bsc-dataseed.binance.org",
  "https://bsc-dataseed1.defibit.io",
  "https://bsc.publicnode.com"];
async function bscRpc(method,params){
  let last=null;
  for(const url of BSC_RPCS){
    try{
      const r=await fetch(url,{method:"POST",
        headers:{"Content-Type":"application/json"},
        body:JSON.stringify({jsonrpc:"2.0",id:1,method,params})});
      const j=await r.json();
      if(j&&j.result!==undefined)return j.result;
      last=new Error(j&&j.error?JSON.stringify(j.error):"rpc error");
    }catch(e){last=e;}
  }
  throw last||new Error("BSC RPC unreachable");
}
const _hexQty=h=>BigInt(h);
const USDT_BSC="0x55d398326f99059fF775485246999027B3197955";

/* ---- RLP ---- */
function _rlpLen(n){const a=[];while(n>0){a.unshift(n&255);n>>=8;}return a;}
function _rlpItem(b){
  if(b.length===1&&b[0]<0x80)return b;
  if(b.length<=55)return Uint8Array.from([0x80+b.length,...b]);
  const l=_rlpLen(b.length);
  return Uint8Array.from([0xb7+l.length,...l,...b]);
}
function rlp(x){
  if(x instanceof Uint8Array)return _rlpItem(x);
  if(typeof x==="bigint"||typeof x==="number"){
    const n=BigInt(x);
    if(n===0n)return _rlpItem(new Uint8Array(0));
    const bytes=[];let m=n;
    while(m>0n){bytes.unshift(Number(m&255n));m>>=8n;}
    return _rlpItem(Uint8Array.from(bytes));
  }
  const payload=[];
  for(const it of x)payload.push(...rlp(it));
  const pl=Uint8Array.from(payload);
  if(pl.length<=55)return Uint8Array.from([0xc0+pl.length,...pl]);
  const l=_rlpLen(pl.length);
  return Uint8Array.from([0xf7+l.length,...l,...pl]);
}
const _addrBytes=a=>_eHexToB(a.replace(/^0x/,""));
const _pad32=n=>_eN2b(n,32);
const _addrToInt=a=>_eB2n(_addrBytes(a));
const _b2hex=b=>_eB2hex(b);

/* ---- secp256k1 sign → {r,s,recid} ---- */
function evmSign(hashBytes,privBig){
  const h=_eB2n(hashBytes);
  let k,r,s,recid;
  for(;;){
    k=_eModN(_eB2n(crypto.getRandomValues(new Uint8Array(32))));
    if(k===0n)continue;
    const R=_ePmult(k);if(!R)continue;
    r=_eModN(R[0]);if(r===0n)continue;
    s=_eModN((_eInvN(k)*_eModN(h+r*privBig))%_eN);
    if(s===0n)continue;
    recid=Number(R[1]&1n)|(R[0]>=_eN?2:0);
    if(s>_eN/2n){s=_eN-s;recid^=1;}
    break;
  }
  return{r,s,recid};
}

/* ---- EIP-1559 transaction ---- */
const BSC_CHAIN=56n;
async function evmSendTx({to,value=0n,data=new Uint8Array(0),gasLimit,signer}){
  const acct=signer||await _evmAccount();
  if(!acct)throw new Error("wallet key unavailable");
  const from=acct.addr.toLowerCase();
  const [nonceH,balH,gasH]=await Promise.all([
    bscRpc("eth_getTransactionCount",[from,"pending"]),
    bscRpc("eth_getBalance",[from,"latest"]),
    bscRpc("eth_gasPrice",[])]);
  const nonce=_hexQty(nonceH),bal=_hexQty(balH),gp=_hexQty(gasH)||1000000000n;
  // BSC rejects transactions below ~0.05 gwei — floor both fee fields
  const MIN_FEE=50000000n;
  const fee=gp>MIN_FEE?gp:MIN_FEE;
  const priority=fee/10n>MIN_FEE?fee/10n:MIN_FEE;
  const maxFee=fee+priority;
  const gl=BigInt(gasLimit);
  const cost=gl*maxFee+value;
  if(bal<cost)throw new Error("insufficient BNB for gas — send a little BNB to "+acct.addr.slice(0,10)+"… first");
  const fields=[BSC_CHAIN,nonce,priority,maxFee,gl,_addrBytes(to),value,data,[]];
  const sigh=keccak256(Uint8Array.from([2,...rlp(fields)]));
  const sig=evmSign(sigh,acct.privBig);
  const signed=Uint8Array.from([2,...rlp([...fields,sig.recid&1,sig.r,sig.s])]);
  let raw="0x";for(const b of signed)raw+=b.toString(16).padStart(2,"0");
  return await bscRpc("eth_sendRawTransaction",[raw]);
}
function _parseTokenAmount(str){           // decimal string → 18 decimals BigInt
  str=String(str).trim();
  if(!/^\d+(\.\d{1,18})?$/.test(str))throw new Error("invalid amount");
  const[i,f=""]=str.split(".");
  return BigInt(i)*10n**18n+BigInt((f+"0".repeat(18)).slice(0,18)||"0");
}
async function evmSendUsdt(to,amountUsdt,signer){
  const amt=_parseTokenAmount(amountUsdt);
  const data=Uint8Array.from([0xa9,0x05,0x9c,0xbb,
    ..._pad32(_addrToInt(to)),..._pad32(amt)]);
  return await evmSendTx({to:USDT_BSC,value:0n,data,gasLimit:90000,signer});
}
/* read the BEP-20 USDT balance of any 0x address (public RPC, no key) */
async function evmUsdtBalance(addr){
  const h=await bscRpc("eth_call",[{to:USDT_BSC,
    data:"0x70a08231"+_b2hex(_pad32(_addrToInt(addr)))},"latest"]);
  return Number(_hexQty(h))/1e18;
}
async function evmBnbBalance(addr){
  return Number(_hexQty(await bscRpc("eth_getBalance",[addr,"latest"])))/1e18;
}
async function evmSendBnb(to,amountBnb){
  return await evmSendTx({to,value:_parseTokenAmount(amountBnb),gasLimit:21000});
}

/* ---- cached EVM account {privBig, addr} — only inside #wallet ---- */
async function _evmAccount(){
  const host=document.getElementById("wallet");
  if(!host||host.classList.contains("hidden"))return null;
  try{
    if(typeof HD!=="undefined"&&HD&&HD.seed){
      const d=await deriveEvm(_eHexToB(HD.seed),0);
      return{privBig:d.privBig,addr:d.addr};
    }
    if(typeof KEY!=="undefined"&&KEY&&KEY.priv){
      const pub=_ePrivToPub(KEY.priv,false);
      return{privBig:KEY.priv,addr:evmChecksum(evmAddressFromPub(pub))};
    }
  }catch(e){}
  return null;
}

/* ---- read the on-device Alpha wallet (same origin → shared localStorage) ----
   The wallet page publishes its PRIMARY receive address (the quantum
   hybrid address when upgraded, else the last HD address) plus the BSC
   address into "alpha_id" while the wallet is unlocked — addresses are
   not secret, and this is the only way trade pages can see the right
   account for passphrase-encrypted wallets (alpha_hd is not stored then). */
async function evmAddrFromStoredWallet(){
  try{
    const idRaw=localStorage.getItem("alpha_id");
    if(idRaw){
      const id=JSON.parse(idRaw);
      if(id&&id.alpha&&id.bsc)return{bsc:id.bsc,alpha:id.alpha};
    }
    const raw=localStorage.getItem("alpha_hd");
    if(!raw)return null;
    const d=JSON.parse(raw);
    if(!d||!d.seed)return null;
    const seedB=_eHexToB(d.seed.replace(/\s+/g,""));
    const bsc=(await deriveEvm(seedB,0)).addr;
    const alpha=(d.addrs&&d.addrs.length)?d.addrs[d.addrs.length-1]:"";
    return{bsc,alpha};
  }catch(e){return null;}
}
/* publish the live wallet identity for other pages (trade desk). Only
   runs while the wallet is unlocked on this device — lockWallet()
   removes alpha_id so a locked wallet reads as disconnected. */
async function _evmPublishIdentity(){
  try{
    const acct=await _evmAccount();
    if(!acct)return;
    const alpha=(typeof walletAddress==="function"&&walletAddress())||"";
    if(!alpha)return;
    localStorage.setItem("alpha_id",
      JSON.stringify({alpha,bsc:acct.addr,t:Date.now()}));
  }catch(e){}
}

/* ---- signing from stored wallet on NON-wallet pages (trade desk) ----
   alpha_hd holds the raw seed (no passphrase); alpha_hd_enc is the
   AES-256-GCM + PBKDF2-310k envelope — same format wallet-core.js writes.
   The passphrase is asked once per page session and never stored. */
const _EVM_KDF_ITER=310000;
async function _evmKdfKey(pass,saltHex,iter,usage){
  const salt=_eHexToB(saltHex);
  const km=await crypto.subtle.importKey("raw",
    new TextEncoder().encode(pass),"PBKDF2",false,["deriveBits"]);
  const bits=await crypto.subtle.deriveBits({name:"PBKDF2",
    hash:"SHA-256",salt,iterations:iter||_EVM_KDF_ITER},km,256);
  return crypto.subtle.importKey("raw",bits,"AES-GCM",false,[usage]);
}
async function _evmDecPass(obj,pass){
  let key;
  if(obj.kdf==="pbkdf2")key=await _evmKdfKey(pass,obj.salt,obj.iter,"decrypt");
  else key=await crypto.subtle.importKey("raw",
    await crypto.subtle.digest("SHA-256",
      new TextEncoder().encode(pass)),"AES-GCM",false,["decrypt"]);
  return crypto.subtle.decrypt({name:"AES-GCM",
    iv:_eHexToB(obj.iv)},key,_eHexToB(obj.ct));
}
let _tradeSigner=null,_tradeSignerT=0;
async function evmTradeSigner(pass){
  // cached for 10 min so a multi-step swap doesn't re-prompt
  if(_tradeSigner&&Date.now()-_tradeSignerT<600000)return _tradeSigner;
  let seedB=null,wantPass=false;
  const raw=localStorage.getItem("alpha_hd");
  if(raw){
    try{const d=JSON.parse(raw);if(d&&d.seed)
      seedB=_eHexToB(String(d.seed).replace(/\s+/g,""));}catch(e){}
  }else{
    const enc=localStorage.getItem("alpha_hd_enc");
    if(enc){
      wantPass=true;
      const p=pass!==undefined?pass:prompt("Wallet passphrase (needed once to sign the USDT send):");
      if(p===null||p===undefined||p==="")return null;
      try{
        const pt=await _evmDecPass(JSON.parse(enc),p);
        const d=JSON.parse(new TextDecoder().decode(pt));
        if(d&&d.seed)seedB=_eHexToB(String(d.seed).replace(/\s+/g,""));
      }catch(e){throw new Error("wrong passphrase");}
    }
  }
  if(!seedB)return null;
  const d=await deriveEvm(seedB,0);
  _tradeSigner={privBig:d.privBig,addr:d.addr};
  _tradeSignerT=Date.now();
  return _tradeSigner;
}

/* ===================== wallet UI (only where #wallet exists) ================= */
let _evmFor=null;
function _esc(s){return String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));}
function _copyTxt(t,btn){
  navigator.clipboard&&navigator.clipboard.writeText(t).then(()=>{
    if(btn){const o=btn.textContent;btn.textContent="Copied ✓";
      setTimeout(()=>btn.textContent=o,1200);}
  });
}
function _evmRow(label,hint,qrid,val){
  return "<div style='background:var(--surface-2,rgba(255,255,255,.03));"+
    "border:1px solid var(--line);border-radius:10px;padding:10px'>"+
    "<div style='display:flex;justify-content:space-between;align-items:center'>"+
    "<span style='font-size:11px;color:var(--dim);text-transform:uppercase;"+
    "letter-spacing:.05em'>"+label+"</span>"+
    "<span style='font-size:11px;color:var(--dim)'>"+hint+"</span></div>"+
    "<div class='mono' style='font-family:var(--font-mono,monospace);font-size:12.5px;"+
    "word-break:break-all;margin:4px 0'>"+_esc(val)+"</div>"+
    "<div style='display:flex;gap:6px'>"+
    "<button class='btn btn-ghost' data-copy='"+_esc(val)+"' style='padding:4px 10px;"+
    "font-size:12px'>⧉ Copy</button>"+
    "<button class='btn btn-ghost' data-qr='"+qrid+"' style='padding:4px 10px;"+
    "font-size:12px'>▦ QR</button></div>"+
    "<div id='"+qrid+"' style='display:none;margin-top:8px;text-align:center'></div>"+
    "</div>";
}
function _evmCard(id,cls,anchorSel){
  let card=document.getElementById(id);
  if(card)return card;
  card=document.createElement("div");
  card.className=cls;card.id=id;
  const anchor=document.querySelector(anchorSel);
  if(anchor)anchor.insertAdjacentElement("afterend",card);
  else{const h=document.getElementById("wallet");if(h)h.appendChild(card);}
  return card;
}
async function renderEvmCard(){
  const host=document.getElementById("wallet");
  if(!host||host.classList.contains("hidden"))return;
  const acct=await _evmAccount();
  if(!acct){_evmFor=null;
    ["evmcard","evmsendcard"].forEach(i=>{const c=document.getElementById(i);
      if(c)c.style.display="none";});
    return;}
  _evmPublishIdentity();
  const bsc=acct.addr;
  if(bsc===_evmFor)return;
  _evmFor=bsc;
  // Card 1 — your own BSC wallet (balance + receive address). Full width,
  // parked right after the Deposit/Withdraw card so all platform-USDT UI
  // stays together.
  const card=_evmCard("evmcard","card wspan","#wallet .whero");
  card.style.display="";
  card.innerHTML=
    "<h3>USDT wallet · BSC</h3>"+
    "<div class='evm-bal'><span class='big' id='evmbal'>…</span>"+
    "<span class='gas' id='evmgas'></span></div>"+
    "<div class='walletnote' style='margin-bottom:10px'>BEP-20 · BNB Smart "+
    "Chain — this is your own USDT on BSC. The trade desk spends it "+
    "directly for buys, and sells pay straight back here. Same seed "+
    "restores in MetaMask / Trust Wallet.</div>"+
    "<div class='note-sm' style='margin:0 0 6px'>Deposit USDT here from "+
    "any exchange — or receive from any BSC wallet:</div>"+
    _evmRow("Your BSC address","BEP-20 · BSC network","qr-usdt",bsc)+
    "<div class='note-sm' style='margin-top:10px'>⚡ Gas is sponsored by "+
    "the platform — no BNB needed, ever. The BNB shown is only your "+
    "wallet's spare balance.</div>";
  card.querySelectorAll("[data-copy]").forEach(b=>
    b.onclick=()=>_copyTxt(b.dataset.copy,b));
  card.querySelectorAll("[data-qr]").forEach(b=>b.onclick=()=>{
    const el=document.getElementById(b.dataset.qr);
    const cp=b.parentElement.querySelector("[data-copy]");
    const val=cp?cp.dataset.copy:"";
    if(typeof drawQRInto==="function"){
      if(el.style.display==="none"){drawQRInto(el,val);el.style.display="block";}
      else el.style.display="none";
    }
  });
  // Card 2 — the send form only, paired with Send ALPHA in the grid
  const scard=_evmCard("evmsendcard","card","#sendcard");
  scard.style.display="";
  // same layout as the Send ALPHA card: recipient row with scan button,
  // amount, percent chips, balance line, send, status
  scard.innerHTML=
    "<h3>Send USDT · BSC</h3>"+
    "<input id='bscasset' type='hidden' value='usdt'>"+
    "<div style='display:flex;gap:8px'>"+
    "<input id='bscto' class='field mono' spellcheck='false' style='flex:1'>"+
    "<button class='btn btn-ghost' onclick='scanQR(\"bscto\")' "+
    "style='white-space:nowrap'>📷 Scan</button></div>"+
    "<input id='bscamt' class='field' type='number' min='0' step='any' placeholder='Amount (USDT)'>"+
    "<div class='qchips'>"+
    "<button class='qchip' data-pct='25' type='button'>25%</button>"+
    "<button class='qchip' data-pct='50' type='button'>50%</button>"+
    "<button class='qchip' data-pct='100' type='button'>MAX</button></div>"+
    "<div id='bscbal' class='walletnote'>checking balances…</div>"+
    "<button class='btn btn-primary' id='bscsendbtn' type='button' "+
    "style='width:100%;margin-top:10px'>Send</button>"+
    "<div id='bscstatus' class='walletnote' style='margin-top:8px'></div>"+
    "<div class='note-sm' style='margin-top:10px'>Paid from your BSC "+
    "wallet — gas is sponsored by the platform, no BNB needed.</div>";
  document.getElementById("bscasset").value="usdt";
  // own BSC address as the input watermark (placeholder) — the box stays
  // empty for typing, the ghost text shows whose wallet this is
  const toInp=document.getElementById("bscto");
  if(toInp)toInp.placeholder=
    bsc.slice(0,6)+"••••••••"+bsc.slice(-4)+" — your wallet";
  _evmRefreshBals();
  document.getElementById("bscsendbtn").onclick=evmSendClick;
  scard.querySelectorAll(".qchip").forEach(b=>b.onclick=()=>{
    // floor to cents — toFixed() rounds UP (10.9265 → "10.93") and a
    // rounded-up MAX exceeds the real balance → on-chain revert
    const v=Math.floor((window.__bscUsdtBal||0)*
      (Number(b.dataset.pct)||100)/100*100)/100;
    if(v>0)document.getElementById("bscamt").value=v.toFixed(2);
  });
}
async function _evmRefreshBals(){
  const el=document.getElementById("bscbal");if(!el)return;
  try{
    const acct=await _evmAccount();if(!acct)return;
    const[balH,usdtH]=await Promise.all([
      bscRpc("eth_getBalance",[acct.addr,"latest"]),
      bscRpc("eth_call",[{to:USDT_BSC,
        data:"0x70a08231"+_b2hex(_pad32(_addrToInt(acct.addr)))},"latest"])]);
    const bnb=Number(_hexQty(balH))/1e18;
    const usdt=Number(_hexQty(usdtH))/1e18;
    window.__bscUsdtBal=usdt;
    const big=document.getElementById("evmbal");
    if(big)big.innerHTML=usdt.toFixed(2)+"<small>USDT</small>";
    const gas=document.getElementById("evmgas");
    if(gas)gas.textContent="gas sponsored";
    el.textContent="Balance: "+usdt.toFixed(2)+" USDT · "+bnb.toFixed(5)+" BNB";
  }catch(e){
    const big=document.getElementById("evmbal");
    if(big)big.textContent="—";
    el.textContent="BSC balances unavailable";
  }
}
setInterval(()=>{try{_evmRefreshBals();}catch(e){}},15000);
/* ask the platform to sponsor BNB gas for a direct USDT send — the user
   never needs to hold BNB. Waits for the top-up to land, then returns. */
async function ensureBnbGas(addr,st){
  const have=async()=>{
    const b=await bscRpc("eth_getBalance",[addr,"latest"]);
    return Number(_hexQty(b))/1e18;
  };
  try{ if(await have()>0.00005) return; }catch(e){}
  if(st)st.textContent="requesting gas sponsorship…";
  try{
    await fetch("/api/trade/gas-request",{method:"POST",
      headers:{"content-type":"application/json"},
      body:JSON.stringify({bsc_address:addr})});
  }catch(e){}
  for(let i=0;i<30;i++){
    await new Promise(r=>setTimeout(r,4000));
    try{ if(await have()>0.00005) return; }catch(e){}
    if(st)st.textContent="waiting for gas top-up ("+((i+1)*4)+"s)…";
  }
  throw new Error("gas top-up is taking longer than usual — try again in a minute");
}
async function evmSendClick(){
  const st=document.getElementById("bscstatus"),btn=document.getElementById("bscsendbtn");
  const asset=document.getElementById("bscasset").value,
        toRaw=(document.getElementById("bscto").value||"").trim(),
        amt=(document.getElementById("bscamt").value||"").trim();
  // accept scanned QR payloads too — pull the 0x address out of
  // ethereum: URIs or plain text
  const toM=toRaw.match(/0x[0-9a-fA-F]{40}/);
  const to=toM?toM[0]:toRaw;
  st.textContent="";btn.disabled=true;
  try{
    if(!toM)throw new Error("enter a valid 0x address");
    if(!(Number(amt)>0))throw new Error("enter an amount");
    st.textContent="signing locally…";
    let signer=null;
    if(asset==="usdt"){
      signer=await evmTradeSigner();
      if(!signer)throw new Error("wallet key unavailable — open the Wallet page once on this device");
      await ensureBnbGas(signer.addr,st);
      st.textContent="checking balance…";
      // pre-flight: never broadcast a transfer the contract will revert —
      // a failed tx still burns the sponsored BNB gas
      const balH=await bscRpc("eth_call",[{to:USDT_BSC,
        data:"0x70a08231"+_b2hex(_pad32(_addrToInt(signer.addr)))},"latest"]);
      const balWei=_hexQty(balH),amtWei=_parseTokenAmount(amt);
      if(amtWei>balWei)
        throw new Error("amount exceeds your USDT balance ("+
          (Number(balWei)/1e18).toFixed(4)+" USDT) — a failed send still "+
          "costs gas, so it was not broadcast");
      st.textContent="sending USDT…";
    }
    const txh=asset==="usdt"?await evmSendUsdt(to,amt,signer):await evmSendBnb(to,amt);
    st.innerHTML="sent — <a href='https://bscscan.com/tx/"+txh+"' target='_blank' rel='noopener'>view on BscScan</a>";
    _evmRefreshBals();
  }catch(e){st.textContent="error: "+e.message;}
  btn.disabled=false;
}
setInterval(()=>{try{renderEvmCard();}catch(e){}},2000);
