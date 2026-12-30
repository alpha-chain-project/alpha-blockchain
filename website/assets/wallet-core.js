
const K=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2];
const H0=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
const rotr=(x,n)=>(x>>>n)|(x<<(32-n));
function sha256(bytes){
  const l=bytes.length,pl=((l+9+63)>>6)<<6,b=new Uint8Array(pl);b.set(bytes);b[l]=0x80;
  const dv=new DataView(b.buffer);dv.setUint32(pl-4,l*8>>>0);
  const H=H0.slice(),w=new Uint32Array(64);
  for(let i=0;i<pl;i+=64){
    for(let j=0;j<16;j++)w[j]=dv.getUint32(i+j*4);
    for(let j=16;j<64;j++){
      const s0=rotr(w[j-15],7)^rotr(w[j-15],18)^(w[j-15]>>>3),s1=rotr(w[j-2],17)^rotr(w[j-2],19)^(w[j-2]>>>10);
      w[j]=(w[j-16]+s0+w[j-7]+s1)>>>0;
    }
    let a=H[0],b2=H[1],c=H[2],d=H[3],e=H[4],f=H[5],g=H[6],h=H[7];
    for(let j=0;j<64;j++){
      const t1=(h+(rotr(e,6)^rotr(e,11)^rotr(e,25))+((e&f)^(~e&g))+K[j]+w[j])>>>0;
      const t2=((rotr(a,2)^rotr(a,13)^rotr(a,22))+((a&b2)^(a&c)^(b2&c)))>>>0;
      h=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b2;b2=a;a=(t1+t2)>>>0;
    }
    H[0]=(H[0]+a)>>>0;H[1]=(H[1]+b2)>>>0;H[2]=(H[2]+c)>>>0;H[3]=(H[3]+d)>>>0;
    H[4]=(H[4]+e)>>>0;H[5]=(H[5]+f)>>>0;H[6]=(H[6]+g)>>>0;H[7]=(H[7]+h)>>>0;
  }
  const o=new Uint8Array(32),od=new DataView(o.buffer);
  for(let i=0;i<8;i++)od.setUint32(i*4,H[i]);return o;
}
function sha256d(b){return sha256(sha256(b));}

/* RIPEMD-160 (for hash160) — spec tables, verified against test vectors */
function ripemd160(msg){
  const rl=[0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,
            7,4,13,1,10,6,15,3,12,0,9,5,2,14,11,8,
            3,10,14,4,9,15,8,1,2,7,0,6,13,11,5,12,
            1,9,11,10,0,8,12,4,13,3,7,15,14,5,6,2,
            4,0,5,9,7,12,2,10,14,1,3,8,11,6,15,13];
  const rr=[5,14,7,0,9,2,11,4,13,6,15,8,1,10,3,12,
            6,11,3,7,0,13,5,10,14,15,8,12,4,9,1,2,
            15,5,1,3,7,14,6,9,11,8,12,2,10,0,4,13,
            8,6,4,1,3,11,15,0,5,12,2,13,9,7,10,14,
            12,15,10,4,1,5,8,7,6,2,13,14,0,3,9,11];
  const sl=[11,14,15,12,5,8,7,9,11,13,14,15,6,7,9,8,
            7,6,8,13,11,9,7,15,7,12,15,9,11,7,13,12,
            11,13,6,7,14,9,13,15,14,8,13,6,5,12,7,5,
            11,12,14,15,14,15,9,8,9,14,5,6,8,6,5,12,
            9,15,5,11,6,8,13,12,5,12,13,14,11,8,5,6];
  const sr=[8,9,9,11,13,15,15,5,7,7,8,11,14,14,12,6,
            9,13,15,7,12,8,9,11,7,7,12,7,6,15,13,11,
            9,7,15,11,8,6,6,14,12,13,5,14,13,13,7,5,
            15,5,8,11,14,14,6,14,6,9,12,9,12,5,15,8,
            8,5,12,9,12,5,14,6,8,13,6,5,15,13,11,11];
  const f=(j,x,y,z)=>j<16?(x^y^z):j<32?((x&y)|(~x&z)):j<48?((x|~y)^z):j<64?((x&z)|(y&~z)):(x^(y|~z));
  const kl=[0,0x5a827999,0x6ed9eba1,0x8f1bbcdc,0xa953fd4e];
  const kr=[0x50a28be6,0x5c4dd124,0x6d703ef3,0x7a6d76e9,0];
  const l=msg.length,pl=((l+9+63)>>6)<<6;
  const b=new Uint8Array(pl);b.set(msg);b[l]=0x80;
  const dv=new DataView(b.buffer);dv.setUint32(pl-8,l*8>>>0,true);
  let h0=0x67452301,h1=0xefcdab89,h2=0x98badcfe,h3=0x10325476,h4=0xc3d2e1f0;
  const rotl=(x,n)=>((x<<n)|(x>>>(32-n)))>>>0;
  for(let i=0;i<pl;i+=64){
    const X=new Uint32Array(16);
    for(let j=0;j<16;j++)X[j]=dv.getUint32(i+j*4,true);
    let al=h0,bl=h1,cl=h2,dl=h3,el=h4,ar=h0,br=h1,cr=h2,dr=h3,er=h4;
    for(let j=0;j<80;j++){
      let t=(rotl((al+f(j,bl,cl,dl)+X[rl[j]]+kl[j>>4])>>>0,sl[j])+el)>>>0;
      al=el;el=dl;dl=rotl(cl,10);cl=bl;bl=t;
      t=(rotl((ar+f(79-j,br,cr,dr)+X[rr[j]]+kr[j>>4])>>>0,sr[j])+er)>>>0;
      ar=er;er=dr;dr=rotl(cr,10);cr=br;br=t;
    }
    const t=(h1+cl+dr)>>>0;
    h1=(h2+dl+er)>>>0;h2=(h3+el+ar)>>>0;h3=(h4+al+br)>>>0;
    h4=(h0+bl+cr)>>>0;h0=t;
  }
  const o=new Uint8Array(20),od=new DataView(o.buffer);
  [h0,h1,h2,h3,h4].forEach((x,i)=>od.setUint32(i*4,x,true));return o;
}
function hash160(b){return ripemd160(sha256(b));}

/* Base58Check */
const B58="123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz";
function b58encCheck(payload){
  const data=new Uint8Array(payload.length+4);data.set(payload);
  data.set(sha256d(payload).slice(0,4),payload.length);
  let n=0n;for(const x of data)n=n*256n+BigInt(x);
  let s="";while(n>0n){s=B58[Number(n%58n)]+s;n/=58n;}
  for(const x of data){if(x===0)s="1"+s;else break;}return s;
}
function b58decCheck(s){
  let n=0n;for(const ch of s)n=n*58n+BigInt(B58.indexOf(ch));
  let hex=n.toString(16);if(hex.length%2)hex="0"+hex;
  const a=[];for(let i=0;i<hex.length;i+=2)a.push(parseInt(hex.substr(i,2),16));
  for(const ch of s){if(ch==="1")a.unshift(0);else break;}
  const u=new Uint8Array(a);
  const chk=sha256d(u.slice(0,-4));
  for(let i=0;i<4;i++)if(u[u.length-4+i]!==chk[i])throw new Error("bad checksum");
  return u.slice(0,-4);
}

/* secp256k1 (BigInt) */
const P=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2Fn;
const N=0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141n;
const Gx=0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798n;
const Gy=0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8n;
const mod=(a)=>((a%P)+P)%P;   // BigInt % keeps sign — wrap to [0,P)
const modN=(a)=>((a%N)+N)%N;  // wrap to [0,N) — group order (for ECDSA)
const _invm=(x,m)=>{let a=((x%m)+m)%m,b=m,u=1n,v=0n;while(b){const q=a/b;[a,b]=[b,a%b];[u,v]=[v,u-q*v];}return ((u%m)+m)%m;};
const inv=(x)=>_invm(x,P);     // field inverse (point math)
const invN=(x)=>_invm(x,N);    // scalar inverse mod n (ECDSA)
function padd(p,q){
  if(!p)return q;if(!q)return p;
  const[x1,y1]=p,[x2,y2]=q;
  if(x1===x2)return mod(y1+y2)===0n?null:pdouble(p);
  const m=mod(mod(y2-y1)*inv(x2-x1)),x3=mod(m*m-x1-x2);
  return[x3,mod(m*(x1-x3)-y1)];
}
function pdouble(p){
  if(!p)return null;const[x,y]=p;
  const m=mod(3n*x*x*inv(2n*y)),x3=mod(m*m-2n*x);
  return[x3,mod(m*(x-x3)-y)];
}
function pmult(k,p=[Gx,Gy]){
  let r=null;while(k){if(k&1n)r=padd(r,p);p=pdouble(p);k>>=1n;}return r;
}
const b2hex=b=>[...b].map(x=>x.toString(16).padStart(2,"0")).join("");
function hexToBytes(h){const a=new Uint8Array(h.length/2);for(let i=0;i<a.length;i++)a[i]=parseInt(h.substr(i*2,2),16);return a;}
const n2b=(n,len)=>{const a=new Uint8Array(len);for(let i=len-1;i>=0;i--){a[i]=Number(n&255n);n>>=8n;}return a;};
const b2n=b=>{let n=0n;for(const x of b)n=(n<<8n)+BigInt(x);return n;};
function privToPub(priv,compressed=true){
  const[x,y]=pmult(priv);
  if(!compressed)return Uint8Array.from([4,...n2b(x,32),...n2b(y,32)]);
  return Uint8Array.from([y&1n?3:2,...n2b(x,32)]);
}
function ecdsaSign(z,priv){
  let k,r,s;
  do{
    const rb=crypto.getRandomValues(new Uint8Array(32));
    k=(b2n(rb)% (N-1n))+1n;
    [r]=pmult(k);r=r%N;
  }while(r===0n);
  s=(invN(k)*modN(b2n(z)+r*priv))%N;
  if(s>N/2n)s=N-s;
  // DER
  const der=v=>{let b=n2b(v,32);let i=0;while(i<31&&b[i]===0&&!(b[i+1]&0x80))i++;b=b.slice(i);if(b[0]&0x80)b=Uint8Array.from([0,...b]);return b;};
  const dr=der(r),ds=der(s);
  return Uint8Array.from([0x30,4+dr.length+ds.length,2,dr.length,...dr,2,ds.length,...ds]);
}

/* address + WIF (legacy P2PKH — "1…" prefix) */
function wifEncode(priv){
  return b58encCheck(Uint8Array.from([0x80,...n2b(priv,32),1]));
}
function wifDecode(w){
  const d=b58decCheck(w);
  // accept WIF from every network prefix: 0x80 main/private, 0xEF test,
  // 0x9E regtest — the payload (key) is identical regardless of prefix
  if(![0x80,0xEF,0x9E].includes(d[0]))throw new Error("not a valid WIF");
  return b2n(d.slice(1,33));
}
function addrFromPub(pub){           // P2PKH
  return b58encCheck(Uint8Array.from([0,...hash160(pub)]));
}
/* bech32 (BIP173) — "alpha1…" segwit addresses, same key as P2PKH */
const B32="qpzry9x8gf2tvdw0s3jn54khce6mua7l";
function b32pm(v){let c=1;for(const d of v){const c0=c>>25;c=((c&0x1ffffff)<<5)^d;
  for(let i=0;i<5;i++)if(c0&(1<<i))c^=[0x3b6a57b2,0x26508e6d,0x1ea119fa,0x3d4233dd,0x2a1462b3][i];}return c;}
function b32hrp(h){return[...h].map(c=>c.charCodeAt(0)>>5).concat(0,[...h].map(c=>c.charCodeAt(0)&31));}
function b32chk(h,d){const v=b32hrp(h).concat(d,[0,0,0,0,0,0]);const p=b32pm(v)^1;
  return[0,1,2,3,4,5].map(i=>(p>>5*(5-i))&31);}
function b32enc(h,d){return h+"1"+[...d,...b32chk(h,d)].map(x=>B32[x]).join("");}
function c8to5(d){let a=0,b=0,o=[];for(const v of d){a=(a<<8)|v;b+=8;
  while(b>=5){b-=5;o.push((a>>b)&31);}}if(b)o.push((a<<(5-b))&31);return o;}
function segwitAddr(pub){return b32enc("alpha",[0,...c8to5(hash160(pub))]);}
function bech32ToSpk(a){   // alpha1 v0/v1/v2 → witness script
  const s=a.toLowerCase(),pos=s.lastIndexOf("1");
  if(pos<1)throw new Error("bad bech32 address");
  const hrp=s.slice(0,pos);
  const d=[...s.slice(pos+1)].map(c=>B32.indexOf(c));
  if(d.some(x=>x<0))throw new Error("bad bech32 character");
  const chk=b32pm(b32hrp(hrp).concat(d));
  const d5=d.slice(0,-6);
  const ver=d5[0];
  if(ver===0){if(chk!==1)throw new Error("bad bech32 checksum");}
  else if(chk!==0x2bc830a3)throw new Error("bad bech32m checksum");
  let acc=0,bits=0,prog=[];
  for(const v of d5.slice(1)){acc=(acc<<5)|v;bits+=5;
    if(bits>=8){bits-=8;prog.push((acc>>bits)&255);}}
  if(ver===0){
    if(prog.length!==20)throw new Error("bad witness program");
    return Uint8Array.from([0x00,0x14,...prog]);
  }
  if((ver===1||ver===2)&&prog.length===32)
    return Uint8Array.from([0x50+ver,0x20,...prog]);
  throw new Error("unsupported witness address");
}
function anyAddrToSpk(a){
  if(a.startsWith("alpha1"))return bech32ToSpk(a);
  return spkP2pkh(addrToPkh(a));
}

/* ---------- tx build/sign (legacy P2PKH, SIGHASH_ALL) ---------- */
function varint(n){
  if(n<0xfd)return[n];if(n<=0xffff)return[0xfd,n&255,n>>8];
  if(n<=0xffffffff)return[0xfe,n&255,(n>>8)&255,(n>>16)&255,(n>>24)&255];
  throw new Error("varint too big");
}
function push(d){return varint(d.length).concat([...d]);}
function serTx(ins,outs,forSighash=false,sigIdx=-1,spk=null){
  const b=[2,0,0,0,...varint(ins.length)];
  for(let i=0;i<ins.length;i++){
    const x=ins[i];
    b.push(...x.txid.slice().reverse());
    b.push(x.vout&255,(x.vout>>8)&255,(x.vout>>16)&255,(x.vout>>24)&255);
    const ss=forSighash?(i===sigIdx?spk:[]):x.scriptSig;
    b.push(...varint(ss.length),...ss);
    b.push(0xfd,0xff,0xff,0xff);   // nSequence 0xfffffffd → signals RBF (Bitcoin rule)
  }
  b.push(...varint(outs.length));
  for(const o of outs){
    const v=BigInt(Math.round(o.value));
    for(let i=0;i<8;i++)b.push(Number((v>>BigInt(8*i))&255n));
    b.push(...varint(o.spk.length),...o.spk);
  }
  b.push(0,0,0,0);
  if(forSighash)b.push(1,0,0,0);
  return new Uint8Array(b);
}
function spkP2pkh(pkh){return Uint8Array.from([0x76,0xa9,0x14,...pkh,0x88,0xac]);}
function addrToPkh(addr){
  const d=b58decCheck(addr);
  if(d.length!==21||d[0]!==0)throw new Error("only legacy (1…) addresses can be spent to/from in web wallet v1");
  return d.slice(1);
}

/* ---------- QR generator (byte mode, minimal) ---------- */
function qrGen(text){
  // minimal QR: version 3 (29x29), EC level M, byte mode
  const V=3,size=29,cap=44; // byte-mode capacity v3-M ≈ 44
  if(text.length>cap)return null;
  const data=[0x40| (text.length>>4), ((text.length&15)<<4)];
  for(let i=0;i<text.length;i++){const c=text.charCodeAt(i);data.push((data.pop()&0xf0)|(c>>4),((c&15)<<4));}
  data[data.length-1]|=0; // last nibble
  // terminate + pad
  while(data.length%2)data.push(0xec,0x11);
  data.splice(cap);
  while(data.length<cap)data.push(data.length%4===0?0xec:0x11);
  // RS ECC — gf(256) poly 285, 10 ec codewords (v3-M has 10 ec in 1 block)
  const gfexp=new Uint8Array(512),gflog=new Uint8Array(256);
  let x=1;for(let i=0;i<255;i++){gfexp[i]=x;gflog[x]=i;x<<=1;if(x&0x100)x^=0x11d;}
  for(let i=255;i<512;i++)gfexp[i]=gfexp[i-255];
  const gen=[0xd4,0xf9,0x43,0x77,0x77,0xeb,0xde,0x0f,0xbf,0x01]; // degree 10
  const ec=new Uint8Array(10);
  for(let i=0;i<cap;i++){
    const f=data[i]^ec[0];
    ec.copyWithin(0,1);ec[9]=0;
    for(let j=0;j<10;j++)ec[j]^=f?gfexp[(gflog[f]+gflog[gen[j]])%255]:0;
  }
  const all=[...data,...ec];
  const M=Array.from({length:size},()=>new Uint8Array(size));
  const R=Array.from({length:size},()=>new Uint8Array(size));
  const finder=(r,c)=>{for(let i=-1;i<8;i++)for(let j=-1;j<8;j++){
    const rr=r+i,cc=c+j;if(rr<0||cc<0||rr>=size||cc>=size)continue;
    M[rr][cc]=(i>=0&&i<7&&j>=0&&j<7&&(i===0||i===6||j===0||j===6||(i>1&&i<5&&j>1&&j<5)))?1:0;R[rr][cc]=1;}};
  finder(0,0);finder(0,size-7);finder(size-7,0);
  for(let i=8;i<size-8;i++){M[6][i]=M[i][6]=i%2?0:1;R[6][i]=R[i][6]=1;}
  // alignment pattern (v3: center 22)
  for(let i=-2;i<=2;i++)for(let j=-2;j<=2;j++){M[22+i][22+j]=Math.max(Math.abs(i),Math.abs(j))!==1?1:0;R[22+i][22+j]=1;}
  // format info (M, mask 0) = 101010000010010
  const fmt=[1,0,1,0,1,0,0,0,0,1,0,0,1,0,0];
  for(let i=0;i<6;i++){M[8][i]=fmt[i];R[8][i]=1;}
  M[8][7]=fmt[6];M[8][8]=fmt[7];M[7][8]=fmt[8];R[8][7]=R[8][8]=R[7][8]=1;
  for(let i=9;i<15;i++){M[14-i][8]=fmt[i];R[14-i][8]=1;}
  for(let i=0;i<8;i++){M[8][size-1-i]=fmt[i];R[8][size-1-i]=1;}
  for(let i=8;i<15;i++){M[size-15+i][8]=fmt[i];R[size-15+i][8]=1;}
  M[size-8][8]=1;
  // data bits (zigzag)
  const bits=[];for(const byte of all)for(let i=7;i>=0;i--)bits.push((byte>>i)&1);
  let bi=0,up=true;
  for(let col=size-1;col>0;col-=2){
    if(col===6)col--;
    for(let i=0;i<size;i++){
      const r=up?size-1-i:i;
      for(let c=0;c<2;c++){const cc=col-c;
        if(!R[r][cc]){M[r][cc]=bi<bits.length?bits[bi++]:0;}}
    }up=!up;
  }
  // mask 0: (r+c)%2==0 → flip
  for(let r=0;r<size;r++)for(let c=0;c<size;c++)if(!R[r][c]&&(r+c)%2===0)M[r][c]^=1;
  return M;
}
/* ---------- QR v5-M encoder (byte mode, spec-correct) ---------- */
const _gfE=new Uint8Array(512),_gfL=new Uint8Array(256);
{let x=1;for(let i=0;i<255;i++){_gfE[i]=x;_gfL[x]=i;x<<=1;if(x&0x100)x^=0x11d;}for(let i=255;i<512;i++)_gfE[i]=_gfE[i-255];}
const _gfm=(a,b)=>a&&b?_gfE[(_gfL[a]+_gfL[b])%255]:0;
function _rsGen(d){let g=[1];for(let i=0;i<d;i++){const ng=new Array(g.length+1).fill(0);
  for(let j=0;j<g.length;j++){ng[j]^=g[j];ng[j+1]^=_gfm(g[j],_gfE[i]);}g=ng;}return g;}
const _RSGEN=_rsGen(24);
function _rsEnc(data){ // data: array of cw → returns 24 ec cw
  const res=new Array(24).fill(0);
  for(const b of data){const f=b^res[0];res.copyWithin(0,1);res[23]=0;
    for(let j=0;j<24;j++)res[j]^=f?_gfm(f,_RSGEN[j+1]):0;}
  return res;
}
function qrGen5(text){
  // version 5, EC level M, byte mode — 86 data cw, 2 blocks ×(43 data + 24 ec)
  const size=37,DATA_CW=86,BLOCKS=2,DBC=43,EC=24;
  const bytes=[...new TextEncoder().encode(text)];
  if(bytes.length>84)return null;
  // bit stream: 0100 mode | 8-bit count | data | terminator | pad
  const bits=[];
  const put=(v,n)=>{for(let i=n-1;i>=0;i--)bits.push((v>>i)&1);};
  put(4,4);put(bytes.length,8);
  for(const b of bytes)put(b,8);
  put(0,Math.min(4,DATA_CW*8-bits.length));
  while(bits.length%8)bits.push(0);
  const cw=[];for(let i=0;i<bits.length;i+=8){let v=0;for(let j=0;j<8;j++)v=(v<<1)|bits[i+j];cw.push(v);}
  const pads=[0xec,0x11];let pi=0;
  while(cw.length<DATA_CW)cw.push(pads[pi++&1]);
  // split + EC + interleave
  const b0=cw.slice(0,DBC),b1=cw.slice(DBC);
  const e0=_rsEnc(b0),e1=_rsEnc(b1),all=[];
  for(let i=0;i<DBC;i++){all.push(b0[i],b1[i]);}
  for(let i=0;i<EC;i++){all.push(e0[i],e1[i]);}
  // final bit stream + 7 remainder bits
  const fbits=[];for(const b of all)for(let i=7;i>=0;i--)fbits.push((b>>i)&1);
  while(fbits.length<1079)fbits.push(0);
  // function-pattern mask
  const R=Array.from({length:size},()=>new Uint8Array(size).fill(1));
  const M=Array.from({length:size},()=>new Uint8Array(size));
  const finder=(r,c)=>{for(let i=-1;i<8;i++)for(let j=-1;j<8;j++){
    const rr=r+i,cc=c+j;if(rr<0||cc<0||rr>=size||cc>=size)continue;
    const inF=i>=0&&i<7&&j>=0&&j<7;
    M[rr][cc]=(inF&&(i===0||i===6||j===0||j===6||(i>1&&i<5&&j>1&&j<5)))?1:0;R[rr][cc]=0;}};
  finder(0,0);finder(0,size-7);finder(size-7,0);
  for(let i=8;i<size-8;i++){if(R[6][i]){M[6][i]=i%2?0:1;R[6][i]=0;}if(R[i][6]){M[i][6]=i%2?0:1;R[i][6]=0;}}
  // alignment centers [6,30] — skip (6,6)
  for(const[ar,ac]of[[6,30],[30,6],[30,30]]){
    for(let i=-2;i<=2;i++)for(let j=-2;j<=2;j++){M[ar+i][ac+j]=Math.max(Math.abs(i),Math.abs(j))!==1?1:0;R[ar+i][ac+j]=0;}}
  // format-info areas reserved (R stays 1)
  for(let i=0;i<9;i++){if(i!==6)R[8][i]=1,R[i][8]=1;}
  for(let i=0;i<8;i++){R[8][size-1-i]=1;R[size-1-i][8]=1;}
  R[8][8]=1;R[size-8][8]=0;M[size-8][8]=1; // dark module
  // zigzag data placement (record data-module positions for masking)
  const dpos=[];
  let bi=0,up=true;
  for(let col=size-1;col>0;col-=2){
    if(col===6)col--;
    for(let i=0;i<size;i++){
      const r=up?size-1-i:i;
      for(let c=0;c<2;c++){const cc=col-c;
        if(R[r][cc]){M[r][cc]=bi<fbits.length?fbits[bi++]:0;R[r][cc]=0;dpos.push([r,cc]);}}
    }up=!up;
  }
  // format info: ec=M(00), mask=0 → 5-bit 00000 → BCH + 0x5412
  let v=0x00<<10;for(let i=14;i>=10;i--)if(v&(1<<i))v^=0x537<<(i-10);
  const fmt=((0x00)<<10|v)^0x5412;
  const fb=[...Array(15)].map((_,i)=>(fmt>>(14-i))&1);
  for(let i=0;i<6;i++){M[8][i]=fb[i];M[i][8]=fb[i];}
  M[8][7]=fb[6];M[8][8]=fb[7];M[7][8]=fb[8];
  for(let i=9;i<15;i++){M[14-i][8]=fb[i];M[8][size-15+i]=fb[i];}
  for(let i=0;i<8;i++){M[8][size-1-i]=fb[i];M[size-15+i][8]=fb[i];}
  // mask 0 on data modules only: (r+c)%2==0 → flip
  for(const[r,c]of dpos)if((r+c)%2===0)M[r][c]^=1;
  return M;
}
function drawQRInto(el,text){
  if(!el)return;
  const m=qrGen5(text);if(!m)return;
  const cv=document.createElement("canvas"),px=6;
  cv.width=cv.height=m.length*px;
  const ctx=cv.getContext("2d");
  ctx.fillStyle="#fff";ctx.fillRect(0,0,cv.width,cv.height);
  ctx.fillStyle="#000";
  m.forEach((row,r)=>row.forEach((v,c)=>{if(v)ctx.fillRect(c*px,r*px,px,px);}));
  el.innerHTML="";el.appendChild(cv);
}
function drawQR(text){
  drawQRInto(document.getElementById("qrc"),text);
}
/* ============================ wallet logic ============================ */
/* ---- BIP39 mnemonic (12 words) → 64-byte seed via PBKDF2 ---- */
function mnemonicFromEntropy(ent){ // ent: Uint8Array(16)
  return sha256(ent); // reuse node sha256? need sync — use crypto.subtle instead
}
async function sha256b(b){const d=await crypto.subtle.digest("SHA-256",b);return new Uint8Array(d);}
async function genMnemonic(){
  const ent=crypto.getRandomValues(new Uint8Array(16));
  const cs=(await sha256b(ent))[0]>>4; // 4-bit checksum
  const bits=[];const push=(v,n)=>{for(let i=n-1;i>=0;i--)bits.push((v>>i)&1);};
  for(const b of ent)push(b,8);push(cs,4);
  const words=[];
  for(let i=0;i<12;i++){let v=0;for(let j=0;j<11;j++)v=(v<<1)|bits[i*11+j];words.push(BIP39[v]);}
  return words.join(" ");
}
async function mnemonicToSeed(mn,pass){
  const key=await crypto.subtle.importKey("raw",te.encode(mn),"PBKDF2",false,["deriveBits"]);
  const bits=await crypto.subtle.deriveBits({name:"PBKDF2",hash:"SHA-512",salt:te.encode("mnemonic"+(pass||"")),iterations:2048},key,512);
  return new Uint8Array(bits);
}
async function seedFromInput(s,pass){ // accepts 12 words OR 128-hex seed
  s=s.trim().toLowerCase();
  if(/^[0-9a-f]{128}$/.test(s.replace(/\s+/g,"")))return hexToB(s.replace(/\s+/g,""));
  const words=s.split(/\s+/);
  if(words.length!==12||words.some(w=>!BIP39.includes(w)))throw new Error("invalid 12-word seed");
  return mnemonicToSeed(words.join(" "),pass);
}
let KEY=null,ADDR=null,ADDR2=null,HD=null;   // HD={seed,index,addrs[],mnemonic}
/* wallet-core also loads on non-wallet pages (e.g. trade.html) purely so
   orders can auto-send — when the wallet UI elements are absent we skip
   every DOM update and run "headless" */
const WALLET_UI=!!document.getElementById("setup");
/* ---- BIP32 HD (m/44'/0'/0'/0/i) — one seed → unlimited segwit addresses ---- */
const te=new TextEncoder();
async function hmac512(key,data){
  const k=await crypto.subtle.importKey("raw",key,{name:"HMAC",hash:"SHA-512"},false,["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC",k,data));
}
async function bip32Master(seed){
  const I=await hmac512(te.encode("Bitcoin seed"),seed);
  return{priv:b2n(I.slice(0,32)),cc:I.slice(32)};
}
async function ckd(k,i){
  const hard=i>=0x80000000;
  const data=hard?catArr([[0],n2b(k.priv,32),u32(i)]):catArr([privToPub(k.priv,true),u32(i)]);
  const I=await hmac512(k.cc,data);
  return{priv:modN(b2n(I.slice(0,32))+k.priv),cc:I.slice(32)};
}
/* Passphrase envelope: PBKDF2-SHA-256 (310k iter, OWASP 2023) + AES-256-GCM
   with a per-wallet random salt. Legacy entries (no "kdf" field) were
   encrypted with raw SHA-256(pass) — still decryptable for backward compat,
   but every NEW save uses the KDF. */
const HD_KDF_ITER=310000;
async function _kdfKey(pass,salt,iter,usage){
  const km=await crypto.subtle.importKey("raw",new TextEncoder().encode(pass),"PBKDF2",false,["deriveBits"]);
  const bits=await crypto.subtle.deriveBits({name:"PBKDF2",hash:"SHA-256",salt,iterations:iter||HD_KDF_ITER},km,256);
  return crypto.subtle.importKey("raw",bits,"AES-GCM",false,[usage]);
}
async function _encPass(payload,pass){
  const salt=crypto.getRandomValues(new Uint8Array(16));
  const key=await _kdfKey(pass,salt,HD_KDF_ITER,"encrypt");
  const iv=crypto.getRandomValues(new Uint8Array(12));
  const ct=await crypto.subtle.encrypt({name:"AES-GCM",iv},key,new TextEncoder().encode(payload));
  return{iv:b2hex(iv),ct:b2hex(new Uint8Array(ct)),kdf:"pbkdf2",iter:HD_KDF_ITER,salt:b2hex(salt)};
}
async function _decPass(obj,pass){
  let key;
  if(obj.kdf==="pbkdf2")key=await _kdfKey(pass,hexToB(obj.salt),obj.iter,"decrypt");
  else key=await crypto.subtle.importKey("raw",await crypto.subtle.digest("SHA-256",new TextEncoder().encode(pass)),"AES-GCM",false,["decrypt"]);
  return crypto.subtle.decrypt({name:"AES-GCM",iv:hexToB(obj.iv)},key,hexToB(obj.ct));
}
async function deriveAddr(seed,index){
  let k=await bip32Master(seed);
  for(const i of [0x80000054,0x80000000,0x80000000,0,index])k=await ckd(k,i); // BIP84 m/84'/0'/0'/0/i
  const pub=privToPub(k.priv,true);
  return{priv:k.priv,pub,addr:segwitAddr(pub),leg:addrFromPub(pub)};
}
async function hdSave(){
  const payload=JSON.stringify({seed:HD.seed,mnemonic:HD.mnemonic||null,pass:HD.pass||null,index:HD.index,addrs:HD.addrs});
  if(HD.pass){   // AES-256-GCM + PBKDF2 passphrase envelope — required to open
    const e=await _encPass(payload,HD.pass);
    localStorage.setItem("alpha_hd_enc",JSON.stringify(e));
    localStorage.removeItem("alpha_hd");
  }else{
    localStorage.setItem("alpha_hd",payload);
    localStorage.removeItem("alpha_hd_enc");
  }
}
async function hdLoad(){
  let d=null;
  const enc=localStorage.getItem("alpha_hd_enc");
  if(enc){
    const pass=prompt("Wallet passphrase:");
    if(pass===null)return null;
    try{
      const pt=await _decPass(JSON.parse(enc),pass);
      d=JSON.parse(new TextDecoder().decode(pt));
    }catch(e){alert("Wrong passphrase");return null;}
  }else{
    const s=localStorage.getItem("alpha_hd");
    if(!s)return null;
    d=JSON.parse(s);
  }
  const seedB=hexToB(d.seed);
  const a=await deriveAddr(seedB,d.index);
  let addrs=Array.isArray(d.addrs)?d.addrs.filter(Boolean):[];
  if(addrs.length!==d.index+1){
    addrs=[];
    for(let i=0;i<=d.index;i++)addrs.push(i===d.index?a.addr:(await deriveAddr(seedB,i)).addr);
  }else{
    addrs[d.index]=a.addr;
  }
  return{seed:d.seed,mnemonic:d.mnemonic||null,pass:d.pass||null,index:d.index,addrs,cur:a};
}
async function hdNewAddr(){
  HD.index++;
  const a=await deriveAddr(hexToB(HD.seed),HD.index);
  HD.addrs.push(a.addr);HD.keymap[a.addr]={priv:a.priv,pub:a.pub,leg:a.leg};
  hdSave();
  return a;
}
async function hdKeys(){   // derive priv/pub for every used address (small N)
  if(!HD.keymap)HD.keymap={};
  for(let i=0;i<HD.addrs.length;i++){
    const ad=HD.addrs[i];
    if(!HD.keymap[ad]){const a=await deriveAddr(hexToB(HD.seed),i);HD.keymap[ad]={priv:a.priv,pub:a.pub,leg:a.leg};}
  }
  return HD.keymap;
}
async function saveKey(){
  const wif=wifEncode(KEY.priv);
  const pass=document.getElementById("pass").value;
  if(!pass){localStorage.setItem("alpha_wif",wif);return;}
  const e=await _encPass(wif,pass);
  localStorage.setItem("alpha_wif_enc",JSON.stringify(e));
  localStorage.removeItem("alpha_wif");
}
async function createHD(){
  const mn=await genMnemonic();
  HD={mnemonic:mn,pass:"",pending:true};
  // show professional seed-backup card (12 words like Bitcoin)
  document.getElementById("seedtext").innerHTML=
    mn.split(" ").map((w,i)=>`<span style="display:inline-block;min-width:90px;margin:3px;padding:6px 8px;background:var(--card2);border-radius:8px;text-align:center"><b style="color:var(--dim);font-size:11px">${i+1}</b> ${w}</span>`).join("");
  document.getElementById("setup").classList.add("hidden");
  document.getElementById("seedcard").classList.remove("hidden");
  window.scrollTo({top:0,behavior:"smooth"});
}
function copySeed(){
  const t=HD.mnemonic||HD.seed;
  navigator.clipboard.writeText(t).then(()=>alert("Seed copied — store it safely"));
}
async function proceedHD(){
  try{
  const pass=(document.getElementById("hdpass")||{}).value||"";
  const seedB=HD.pending?await mnemonicToSeed(HD.mnemonic,pass):null;
  if(HD.pending){
    HD.pending=false;HD.pass=pass;
    HD.seed=b2hex(seedB);
    const a=await deriveAddr(seedB,0);HD.addrs=[a.addr];HD.keymap={[a.addr]:{priv:a.priv,pub:a.pub,leg:a.leg}};HD.cur=a;HD.index=0;
    await hdSave();
  }
  document.getElementById("seedcard").classList.add("hidden");
  await useHD();
  }catch(e){alert("Wallet setup failed: "+(e.message||e));console.error(e);}
}
async function useHD(){
  // wallet identity changed (create/restore/unlock) — drop cached
  // balance + tx list so the previous wallet's data never shows
  _lastGoodBal=null;_lastTxs=[];
  KEY={priv:HD.cur.priv,pub:HD.cur.pub};
  ADDR=ADDR2=HD.addrs[HD.addrs.length-1];
  if(WALLET_UI){
    document.getElementById("setup").classList.add("hidden");
    const opening=document.getElementById("opening");if(opening)opening.classList.add("hidden");
    document.getElementById("wallet").classList.remove("hidden");
    document.getElementById("myaddr").innerHTML=
      "<div style='font-size:11px;color:var(--dim);letter-spacing:.5px'>HD WALLET</div><b style='color:var(--gold);font-size:15px;word-break:break-all'>"+ADDR2+"</b>";
    drawQR(ADDR2);checkMintParams();pokeIdle();updSecBadge();
    const sb=document.getElementById("seedbtn");if(sb)sb.style.display="";
    const secb=document.getElementById("securebtn");if(secb)secb.style.display=(HD&&!HD.pass)?"":"none";
  }
  restoreCachedBalance();
  if(!WALLET_UI)return;
  const up=await waitForUpgrade();
  if(up)await up();
  else refresh();
}
function restoreCachedBalance(){
  try{
    const raw=localStorage.getItem("alpha_last_bal");
    if(!raw)return;
    const o=JSON.parse(raw);
    if(!o||typeof o.bal!=="number")return;
    // never show a cached balance that belongs to a different wallet —
    // after a seed restore the old wallet's funds must not appear here
    const sameSeed=HD&&o.hdseed&&o.hdseed===HD.seed;
    const sameAddr=o.addr&&o.addr===(walletAddress()||"");
    if(!sameSeed&&!sameAddr){localStorage.removeItem("alpha_last_bal");return;}
    _lastGoodBal=o.bal;
    const balEl=document.getElementById("bal");
    if(balEl)balEl.textContent=o.bal.toFixed(4);
  }catch(e){}
}
function saveCachedBalance(bal){
  try{localStorage.setItem("alpha_last_bal",JSON.stringify({
    bal,addr:walletAddress()||"",hdseed:(window.HD&&HD.seed)||null,t:Date.now()}));}catch(e){}
}
async function waitForUpgrade(ms){
  const t0=Date.now();
  while(!window.alphaShowUpgrade&&Date.now()-t0<(ms||4000))
    await new Promise(r=>setTimeout(r,20));
  return window.alphaShowUpgrade||null;
}
async function loadKey(){
  const enc=localStorage.getItem("alpha_wif_enc");
  if(enc){
    const pass=prompt("Wallet passphrase:");
    const pt=await _decPass(JSON.parse(enc),pass||"");
    return wifDecode(new TextDecoder().decode(pt));
  }
  const w=localStorage.getItem("alpha_wif");
  return w?wifDecode(w):null;
}
const hexToB=h=>{const a=new Uint8Array(h.length/2);for(let i=0;i<a.length;i++)a[i]=parseInt(h.substr(i*2,2),16);return a;};

function useKey(priv){
  _lastGoodBal=null;_lastTxs=[];
  KEY={priv,pub:privToPub(priv)};
  ADDR=addrFromPub(KEY.pub);
  ADDR2=segwitAddr(KEY.pub);
  if(!WALLET_UI)return;
  document.getElementById("setup").classList.add("hidden");
  const opening=document.getElementById("opening");if(opening)opening.classList.add("hidden");
  document.getElementById("wallet").classList.remove("hidden");
  document.getElementById("myaddr").innerHTML=
    "<b style='color:var(--gold)'>"+ADDR2+"</b>";
  drawQR(ADDR2);
  refresh();checkMintParams();pokeIdle();updSecBadge();
}
async function createWallet(){
  const priv=(b2n(crypto.getRandomValues(new Uint8Array(32)))%(N-1n))+1n;
  KEY={priv,pub:null};await saveKey();useKey(priv);
  alert("Wallet created! Copy your WIF (Show WIF) and keep it SAFE — it's the only backup.");
}
function showImport(){
  document.getElementById("restore").classList.add("hidden");
  document.getElementById("import").classList.toggle("hidden");
}
function showRestore(){
  document.getElementById("import").classList.add("hidden");
  document.getElementById("restore").classList.toggle("hidden");
}
async function restoreHD(){
  const s=document.getElementById("seedin").value;
  if(!s.trim()){alert("Paste your seed phrase (12 words) or hex seed");return;}
  try{
    const pass=(document.getElementById("restpass")||{}).value||"";
    const seedB=await seedFromInput(s,pass);
    const seedHex=b2hex(seedB);
    const mn=/^[0-9a-f]{128}$/.test(s.trim().toLowerCase().replace(/\s+/g,""))?null:s.trim().toLowerCase().replace(/\s+/g," ");
    const a=await deriveAddr(seedB,0);
    if(!confirm("Ye NEW wallet banega is seed se — naya address:\n\n"+a.addr+"\n\nAgar ye aapka sahi wallet address nahi hai toh CANCEL dabao (galat seed/passphrase se funds nahi milenge).\n\nContinue?"))return;
    HD={seed:seedHex,mnemonic:mn,pass,index:0,addrs:[a.addr],keymap:{},cur:a};
    HD.keymap[a.addr]={priv:a.priv,pub:a.pub,leg:a.leg};
    hdSave();useHD();   // wallet opens instantly — scan runs in background
    // gap-limit scan (background): restore ALL addresses that held funds
    (async()=>{
      try{
        const cands=[];for(let i=0;i<60;i++){const d=await deriveAddr(seedB,i);cands.push({i,...d});}
        const q=cands.map(c=>encodeURIComponent(c.addr)).join(",");
        const bmap=await(await fetch("/api/balances?addrs="+q)).json();
        let maxU=-1;
        for(const c of cands){const e=bmap[c.addr]||{};
          if((e.balance||0)>0||(e.utxo_count||0)>0||(e.tokens||[]).length>0)maxU=c.i;}
        if(maxU>=0){
          HD.addrs=[];HD.keymap={};
          for(let i=0;i<=maxU;i++){const c=cands[i];
            HD.addrs.push(c.addr);HD.keymap[c.addr]={priv:c.priv,pub:c.pub,leg:c.leg};}
          HD.index=maxU;HD.cur=cands[maxU];
          ADDR=ADDR2=HD.addrs[HD.addrs.length-1];
          document.getElementById("myaddr").innerHTML=
            "<div style='font-size:11px;color:var(--dim);letter-spacing:.5px'>HD WALLET</div><b style='color:var(--gold);font-size:15px;word-break:break-all'>"+ADDR2+"</b>";
          drawQR(ADDR2);hdSave();refresh();
        }
      }catch(e){}
    })();
  }catch(e){alert("Could not restore: "+e.message);}
}
async function importWif(){
  try{const priv=wifDecode(document.getElementById("wifin").value.trim());
    KEY={priv};await saveKey();useKey(priv);}
  catch(e){alert("Invalid WIF: "+e.message);}
}
function walletAddress(){
  if(window.HD&&HD.hybrid&&HD.hybrid.addr)return HD.hybrid.addr;
  const box=document.getElementById("myaddr");
  const shown=box&&box.querySelector("b");
  if(shown&&shown.textContent.trim())return shown.textContent.trim();
  return ADDR2||ADDR||"";
}
function copyNote(msg,ok){
  const el=document.getElementById("copystatus");
  const btn=document.getElementById("copybtn");
  if(el){el.textContent=msg;el.style.color=ok?"var(--green,#34e0a1)":"var(--warn,#ffb454)";}
  if(btn){btn.textContent=ok?"✓ Copied":"⧉ Copy address";if(ok)setTimeout(()=>{btn.textContent="⧉ Copy address";},1600);}
}
async function copyAddr(){
  const t=walletAddress();
  if(!t){copyNote("Address is not ready yet",false);return;}
  try{
    if(navigator.clipboard&&navigator.clipboard.writeText){
      await navigator.clipboard.writeText(t);
      copyNote("Address copied",true);
      return;
    }
  }catch(e){}
  fallbackCopy(t);
}
function fallbackCopy(t){
  const ta=document.createElement("textarea");
  ta.value=t;ta.setAttribute("readonly","");
  ta.style.position="fixed";ta.style.left="-9999px";
  document.body.appendChild(ta);ta.focus();ta.select();ta.setSelectionRange(0,t.length);
  let ok=false;
  try{ok=document.execCommand("copy");}catch(e){ok=false;}
  document.body.removeChild(ta);
  if(ok)copyNote("Address copied",true);
  else{copyNote("Copy failed — select the address and copy it",false);prompt("Copy this address:",t);}
}
function showWif(){
  const el=document.getElementById("wifout");
  el.classList.toggle("hidden");
  el.innerHTML="WIF (secret — never share): <b class='wif'>"+wifEncode(KEY.priv)+"</b>";
}
function updSecBadge(){
  const el=document.getElementById("secstate");if(!el)return;
  let enc=false,kind="";
  if(HD){enc=!!HD.pass;kind="HD wallet · BIP39 seed";}
  else{enc=!!localStorage.getItem("alpha_wif_enc");kind="imported key (WIF)";}
  el.innerHTML=enc
    ?'<span class="sec-badge" style="border-color:var(--green,#34e0a1)">🔐 '+kind+' · AES-256-GCM + PBKDF2-310k</span>'
    :'<span class="sec-badge" style="border-color:var(--warn,#ffb454)">⚠ '+kind+' · unencrypted on this device — set a passphrase</span>';
}
function showSeed(){
  if(!HD){alert("Not an HD wallet");return;}
  prompt("YOUR WALLET SEED — write down these 12 words, it's the ONLY backup:\n\n",HD.mnemonic||HD.seed);
}
/* ---- session lock: hide wallet without deleting keys ---- */
let _idleT=null;
function pokeIdle(){clearTimeout(_idleT);_idleT=setTimeout(lockWallet,15*60*1000);}
["mousemove","keydown","click","touchstart"].forEach(e=>document.addEventListener(e,pokeIdle,{passive:true}));
function lockWallet(){
  KEY=null;ADDR=ADDR2=null;HD=null;selCoins.clear();
  try{localStorage.removeItem("alpha_id");}catch(e){}
  clearTimeout(_idleT);
  document.getElementById("wallet").classList.add("hidden");
  const opening=document.getElementById("opening");if(opening)opening.classList.add("hidden");
  document.getElementById("setup").classList.remove("hidden");
  window.scrollTo({top:0});
}
async function unlockWallet(){
  try{const h=await hdLoad();
    if(h){HD=h;HD.cur=h.cur||await deriveAddr(hexToB(h.seed),h.index);await useHD();return;}
  }catch(e){}
  loadKey().then(p=>{if(p){KEY={priv:p};useKey(p);}else alert("No wallet found on this device");}).catch(()=>alert("No wallet found on this device"));
}
function logout(){ /* legacy name — now a session lock, keys are NOT deleted */ lockWallet(); }
/* Encrypt an existing HD wallet that has no passphrase — addresses unchanged */
async function secureWallet(){
  if(!HD){alert("HD wallet only");return;}
  if(HD.pass){alert("Wallet already has a passphrase");return;}
  const p1=prompt("Choose a wallet passphrase (encrypts your seed — DON'T lose it):");
  if(!p1)return;
  const p2=prompt("Confirm passphrase:");
  if(p1!==p2){alert("Passphrases don't match");return;}
  HD.pass=p1;
  await hdSave();
  document.getElementById("securebtn").style.display="none";
  updSecBadge();
  alert("Wallet secured — seed is now AES-256-GCM encrypted (PBKDF2-310k). You'll need this passphrase to unlock.");
}

const sentKey=()=>"alpha_sent_"+(ADDR2||ADDR||"w");
const pendingKey=()=>"alpha_pending_"+(walletAddress()||ADDR2||ADDR||"w");
let _refreshSeq=0;
let _lastGoodBal=null;
let _lastActivityHtml="";
let _lastTxs=[];
let _walletWatchOn=false;
let _pendingWatch=null;
let _lastMature=null;
function formatLockCountdown(seconds){
  seconds=Math.max(0, Number(seconds)||0);
  const days=Math.floor(seconds/86400);
  const hours=Math.floor((seconds%86400)/3600);
  const mins=Math.floor((seconds%3600)/60);
  if(days>0)return days+" day"+(days===1?"":"s")+" "+hours+" hr left";
  if(hours>0)return hours+" hr "+mins+" min left";
  return mins+" min left";
}
function groupLockedBatches(batches){
  const dayBlocks=720;
  const groups=[];
  let cur=null;
  (batches||[]).forEach(b=>{
    const unlock=Number(b.unlock_height)||0;
    const day=Math.floor(unlock/dayBlocks);
    if(!cur||cur.day!==day){
      cur={day, amount:0, outputs:0, batches:[], first:b, last:b};
      groups.push(cur);
    }
    cur.amount+=Number(b.amount)||0;
    cur.outputs+=Number(b.outputs)||0;
    cur.batches.push(b);
    cur.last=b;
  });
  return groups;
}
async function refreshLockedCoins(addrs){
  const box=document.getElementById("lockedcoins");
  if(!box)return;
  if(!addrs||!addrs.length){
    box.innerHTML='<div class="txrow" style="color:var(--dim)">No locked coins</div>';
    return;
  }
  try{
    const q=addrs.map(encodeURIComponent).join(",");
    const data=await(await fetch("/api/locked?addrs="+q)).json();
    if(!data||data.error)throw new Error((data&&data.error)||"locked coins unavailable");
    const batches=data.batches||[];
    if(!batches.length){
      box.innerHTML='<div class="txrow" style="color:var(--dim)">No locked coins</div>';
      return;
    }
    const total=Number(data.locked_amount)||0;
    const first=batches[0];
    const last=batches[batches.length-1];
    const groups=groupLockedBatches(batches);
    const schedule=groups.map(g=>{
      const left=formatLockCountdown(g.first.seconds_remaining);
      const range=Number(g.first.unlock_height)===Number(g.last.unlock_height)
        ? String(Number(g.first.unlock_height))
        : Number(g.first.unlock_height)+"–"+Number(g.last.unlock_height);
      return '<div class="txrow lockday">'+g.amount.toFixed(4)
        +' ALPHA · '+g.batches.length+' batch'+(g.batches.length===1?"":"es")
        +' · unlock '+range+' · '+Number(g.first.blocks_remaining)+' blocks · '+left+'</div>';
    }).join("");
    box.innerHTML='<div class="locksum"><b>'+total.toFixed(4)+' ALPHA</b> · 6-month locking period</div>'
      +'<div class="txrow">'+batches.length+' batches · next unlock height '+Number(first.unlock_height)
      +' · '+Number(first.blocks_remaining)+' blocks · '+formatLockCountdown(first.seconds_remaining)+'</div>'
      +'<div class="txrow">Last unlock height '+Number(last.unlock_height)
      +' · '+Number(last.blocks_remaining)+' blocks · '+formatLockCountdown(last.seconds_remaining)+'</div>'
      +'<details class="locksched"><summary>Unlock schedule by day</summary><div class="lockscroll">'+schedule+'</div></details>';
  }catch(e){
    box.innerHTML='<div class="txrow" style="color:var(--dim)">Locked coins unavailable</div>';
  }
}
function walletBalanceAddrs(){
  const addrs=[];
  const push=(a)=>{if(a&&!addrs.includes(a))addrs.push(a);};
  if(HD&&HD.addrs)HD.addrs.forEach(push);
  if(HD&&HD.hybrid&&HD.hybrid.addr)push(HD.hybrid.addr);
  push(ADDR);push(ADDR2);
  return addrs;
}
function setWalletNote(text){
  const el=document.getElementById("walletnote");
  if(el)el.textContent=text||"";
}
function loadPending(){
  try{return JSON.parse(localStorage.getItem(pendingKey())||"[]");}catch(e){return [];}
}
function savePending(list){
  try{localStorage.setItem(pendingKey(),JSON.stringify((list||[]).slice(0,200)));}catch(e){}
}
function rememberBroadcast(txid,amount){
  if(!txid)return;
  try{
    const log=JSON.parse(localStorage.getItem(sentKey())||"[]");
    if(!log.some(x=>x.txid===txid))
      log.unshift({txid,height:0,time:Math.floor(Date.now()/1000),sent:true,amount:Number(amount)||0,pending:true});
    localStorage.setItem(sentKey(),JSON.stringify(log.slice(0,50)));
  }catch(e){}
  const pending=loadPending().filter(x=>x.txid!==txid);
  pending.unshift({txid,amount:Number(amount)||0,time:Math.floor(Date.now()/1000)});
  savePending(pending.slice(0,200));
  watchPending();
}
async function txStatus(txid){
  let missing=false;
  try{
    const t=await(await fetch("/api/tx/"+txid)).json();
    if(t&&t.txid&&(t.confirmations>0||t.blockhash))return {state:"confirmed",confirmations:t.confirmations||1};
    if(t&&t.txid)return {state:"pending",confirmations:0};
    if(t&&t.error)missing=true;
  }catch(e){}
  try{
    const mp=await(await fetch("/api/mempool")).json();
    if((mp.txids||[]).includes(txid))return {state:"pending",confirmations:0};
    if(missing&&Array.isArray(mp.txids))return {state:"missing",confirmations:0};
  }catch(e){}
  return {state:"unknown",confirmations:0};
}
async function syncPending(){
  const list=loadPending();
  if(!list.length)return [];
  const still=[];
  for(const p of list){
    const st=await txStatus(p.txid);
    if(st.state!=="confirmed"&&st.state!=="missing")still.push({...p,state:st.state});
  }
  savePending(still);
  return still;
}
function watchPending(){
  if(_pendingWatch)return;
  const tick=async()=>{
    const before=loadPending().length;
    const left=await syncPending();
    if(left.length){
      const pendingAmt=left.reduce((s,p)=>s+(Number(p.amount)||0),0);
      setWalletNote(left.length+" transaction"+(left.length>1?"s":"")+" pending"
        +(pendingAmt?" · "+pendingAmt.toFixed(4)+" ALPHA":"")
        +" · usually confirms in 1–3 minutes");
      renderActivity(_lastTxs,left);
    }
    if(left.length<before)await refresh({quiet:true,skipPending:true});
    if(!left.length){
      clearInterval(_pendingWatch);_pendingWatch=null;
      const st=document.getElementById("sendstatus");
      if(st&&/waiting|pending|next block/i.test(st.textContent||""))
        st.innerHTML='<span style="color:var(--green)">Confirmed. Balance updated.</span>';
      if(!before)return;
      await refresh({quiet:true,skipPending:true});
    }
  };
  tick();
  _pendingWatch=setInterval(tick,8000);
}
let _refreshInFlight=false;
function startWalletWatch(){
  if(_walletWatchOn)return;
  _walletWatchOn=true;
  setInterval(()=>{if(!document.hidden)refresh({quiet:true});},10000);
  document.addEventListener("visibilitychange",()=>{if(!document.hidden)refresh({quiet:true});});
  if(loadPending().length)watchPending();
}
function _txTimeHtml(t){
  let ts=Number(t&&(t.time||t.ts))||0;
  if(ts>1e12)ts/=1000;                    // tolerate ms epochs
  if(!ts)return'<span class="tx-time"></span>';
  const d=new Date(ts*1000);
  const s=d.toLocaleDateString("en-GB",{day:"2-digit",month:"short"})+" "+
          d.toLocaleTimeString("en-GB",{hour:"2-digit",minute:"2-digit"});
  return'<span class="tx-time" title="'+d.toLocaleString()+'">'+s+"</span>";
}
function renderActivity(txs0,pending){
  const txs=document.getElementById("txs");
  if(!txs)return;
  let sent=[];try{sent=JSON.parse(localStorage.getItem(sentKey())||"[]");}catch(e){}
  const seen=new Set((txs0||[]).map(t=>t.txid));
  const pendingIds=new Set((pending||[]).map(p=>p.txid));
  const rows=[];
  const kindBadge=(k,cls)=>'<span class="tx-kind '+cls+'">'+k+'</span>';
  for(const p of pending||[]){
    rows.push(`<div class="txrow">${kindBadge("Pending","pend")}<a class="tx-link" href="explorer.html">${(p.txid||"").slice(0,18)}…</a>`+
      `<span class="tx-amt">${p.amount?Number(p.amount).toFixed(4)+" α":"—"}</span>${_txTimeHtml(p)}</div>`);
  }
  const merged=[...(txs0||[]),
    ...sent.filter(s=>!seen.has(s.txid)&&!pendingIds.has(s.txid)).map(s=>({txid:s.txid,height:s.height,time:s.time,sent:true,amount:-s.amount}))];
  merged.sort((a,b)=>(b.height||0)-(a.height||0));
  const sentRows=merged.filter(t=>t.sent).slice(0,8);
  const recvRows=merged.filter(t=>!t.sent).slice(0,12);
  const shown=[...sentRows,...recvRows].sort((a,b)=>(b.height||0)-(a.height||0));
  for(const t of shown){
    const amt=(t.sent?"-":"+")+Math.abs(Number(t.amount||0)).toFixed(4)+" α";
    rows.push(`<div class="txrow">${kindBadge(t.sent?"Sent":"Received",t.sent?"sent":"recv")}`+
      `<a class="tx-link" href="explorer.html#tx/${t.txid}">${(t.txid||"").slice(0,18)}…</a>`+
      `<span class="tx-amt ${t.sent?"tx-sent":"tx-recv"}">${amt}</span>${_txTimeHtml(t)}</div>`);
  }
  const html=rows.length?rows.join(""):'<div class="txrow" style="color:var(--dim)">no activity yet</div>';
  if(html!==_lastActivityHtml){txs.innerHTML=html;_lastActivityHtml=html;}
}
async function updateSendHint(){
  const hint=document.getElementById("sendhint");
  if(!hint)return;
  const addr=(HD&&HD.hybrid&&HD.hybrid.addr)||walletAddress();
  if(!addr){hint.textContent="Spendable amount appears after the wallet opens.";return;}
  // same watermark rule as Send USDT — own address as ghost text
  const ta=document.getElementById("toaddr");
  if(ta)ta.placeholder=addr.slice(0,10)+"••••"+addr.slice(-4)+" — your wallet";
  try{
    const u=await(await fetch("/api/utxos/"+addr)).json();
    const tip=u.height||0;
    let mature=0,immature=0;
    for(const x of u.utxos||[]){
      if(x.coinbase&&(tip-x.height)<100)immature+=Number(x.amount)||0;
      else mature+=Number(x.amount)||0;
    }
    _lastMature=mature;
    hint.textContent="You can send up to "+mature.toFixed(4)+" ALPHA now"
      +(immature?(" · "+immature.toFixed(4)+" ALPHA still maturing"):"")
      +". Large sends split into several transactions automatically. Confirmation usually takes 1–3 minutes.";
  }catch(e){
    if(_lastMature!=null)hint.textContent="You can send up to "+_lastMature.toFixed(4)+" ALPHA now. Confirmation usually takes 1–3 minutes.";
  }
}
async function refresh(opts){
  opts=opts||{};
  if(_refreshInFlight&&opts.quiet)return;
  const quiet=_lastGoodBal!==null&&opts.quiet!==false;
  const seq=++_refreshSeq;
  const txs=document.getElementById("txs");
  const balEl=document.getElementById("bal");
  const btn=document.getElementById("refreshbtn");
  _refreshInFlight=true;
  if(btn)btn.disabled=true;
  if(!quiet){
    if(_lastGoodBal===null&&balEl)balEl.textContent="…";
    if(txs&&!_lastActivityHtml)txs.innerHTML='<div class="txrow" style="color:var(--dim)">loading…</div>';
  }
  setWalletNote(quiet?"Updating…":"Loading wallet…");
  try{
  const addrs=walletBalanceAddrs();
  let bal=0,txs0=[],tokAll=[],balOk=false;
  const histAddrs=[...new Set([walletAddress(),ADDR2,...addrs].filter(Boolean))];
  const balP=(async()=>{
    if(!addrs.length)throw new Error("address not ready");
    const q=addrs.map(encodeURIComponent).join(",");
    const resp=await fetch("/api/balances?addrs="+q);
    if(!resp.ok)throw new Error("balances API "+resp.status);
    const bmap=await resp.json();
    if(!bmap||bmap.error)throw new Error((bmap&&bmap.error)||"balances unavailable");
    return bmap;
  })();
  const histP=Promise.all(histAddrs.map(ad=>fetch("/api/address/"+ad).then(r=>r.json()).catch(()=>null)));
  try{
    const bmap=await balP;
    for(const ad of addrs){
      const e=bmap[ad]||bmap[ad.toLowerCase()];
      if(!e||typeof e!=="object")throw new Error("balances incomplete");
      bal+=Number(e.balance)||0;
      for(const t of e.tokens||[])tokAll.push(t);
    }
    balOk=true;
    if(seq===_refreshSeq){
      _lastGoodBal=bal;
      if(balEl)balEl.textContent=bal.toFixed(4);
      saveCachedBalance(bal);
      if(window.alphaRenderAddrs)window.alphaRenderAddrs(bmap);
    }
  }catch(e){console.warn("balances fetch:",e);}
  if(seq!==_refreshSeq)return;
  try{
    const pages=await histP;
    const seen=new Set();
    txs0=[];
    for(const j of pages||[]){
      for(const t of (j&&j.transactions)||[]){
        if(!t||!t.txid||seen.has(t.txid))continue;
        seen.add(t.txid);
        txs0.push(t);
      }
    }
    if(txs0.length)_lastTxs=txs0;
    else txs0=_lastTxs;
  }catch(e){txs0=_lastTxs;}
  if(seq!==_refreshSeq)return;
  const pending=opts.skipPending?loadPending():await syncPending();
  if(seq!==_refreshSeq)return;
  if(balOk){_lastGoodBal=bal;if(balEl)balEl.textContent=bal.toFixed(4);saveCachedBalance(bal);}
  else if(_lastGoodBal!==null&&balEl)balEl.textContent=_lastGoodBal.toFixed(4);
  else if(balEl)balEl.textContent="—";
  const mt=document.getElementById("mytokens");
  const tc=document.getElementById("tokcard");
  if(tokAll.length){
    tc.classList.remove("hidden");
    const seen=new Set();
    mt.innerHTML=tokAll.filter(t=>{const k=t.token_id||t.id;if(seen.has(k))return false;seen.add(k);return true;})
      .map(t=>{const bv=t.display_balance??t.balance??t.amount??0;
        return `<div class="txrow"><a href="tokens.html" style="color:var(--accent)">${esc((t.name||t.token_id||"").slice(0,24))}</a> <span style="color:var(--green)">bal ${typeof bv==="number"?bv.toFixed(4):bv}</span></div>`;}).join("");
  }else if(tc)tc.classList.add("hidden");
  renderActivity(txs0,pending);
  const pendingAmt=(pending||[]).reduce((s,p)=>s+(Number(p.amount)||0),0);
  if(pending.length)
    setWalletNote(pending.length+" transaction"+(pending.length>1?"s":"")+" pending"
      +(pendingAmt?" · "+pendingAmt.toFixed(4)+" ALPHA":"")
      +" · usually confirms in 1–3 minutes");
  else
    setWalletNote(balOk?"Updated just now · auto-refresh on":"Showing last known balance");
  if(!quiet||_lastMature===null)updateSendHint();
  refreshLockedCoins(addrs);
  startWalletWatch();
  }catch(e){
    if(txs&&!_lastActivityHtml)txs.innerHTML='<div class="txrow" style="color:#ff7b72">refresh failed: '+e.message+'</div>';
    setWalletNote("Could not refresh. Showing last known balance.");
  }
  finally{if(seq===_refreshSeq)_refreshInFlight=false;if(btn)btn.disabled=false;}
}
/* Coins already spent by an unconfirmed tx still appear in /api/utxos.
   Spending them again rebuilds a replacement with the same 1000-sat fee,
   and the node rejects it: "replacement fee must exceed conflicting tx fee". */
async function walletApi(url){
  let last="";
  for(let a=0;a<6;a++){
    const resp=await fetch(url);
    let j={};
    try{j=await resp.json();}catch(e){}
    const limited=resp.status===429||(j&&j.error&&String(j.error).includes("rate limited"));
    if(limited){
      last=(j&&j.error)||"rate limited";
      await new Promise(s=>setTimeout(s,800*(a+1)));
      continue;
    }
    if(!resp.ok||(j&&j.error&&!j.utxos&&!j.txids&&j.balance===undefined))
      throw new Error((j&&j.error)||("API "+resp.status));
    return j;
  }
  throw new Error(last||"rate limited");
}
async function mempoolSpentOutpoints(){
  const spent=new Set();
  try{
    const mp=await walletApi("/api/mempool");
    if(Array.isArray(mp.spent)){
      for(const id of mp.spent)if(id)spent.add(id);
      return spent;
    }
    const ids=mp.txids||[];
    for(let i=0;i<ids.length;i+=8){
      const batch=ids.slice(i,i+8);
      const rows=await Promise.all(batch.map(tid=>walletApi("/api/tx/"+tid).catch(()=>null)));
      for(const t of rows){
        for(const vin of (t&&t.vin)||[])if(vin.txid)spent.add(vin.txid+":"+vin.vout);
      }
    }
  }catch(e){}
  return spent;
}
function sendErrorText(e){
  const m=String((e&&(e.message||e.stack))||e||"");
  if(m.includes("replacement fee must exceed"))
    return "Previous send is still unconfirmed. Wait for that transaction to confirm, then try again. Do not click Send twice.";
  if(m.includes("already in mempool"))
    return "This transaction was already broadcast. Wait for confirmation.";
  if(m.includes("ancestor package too large")||m.includes("tx too large"))
    return "This send needs too many coins in one transaction. Refresh the wallet and send again — it will split automatically.";
  if(m.includes("rate limited"))
    return "The node asked the wallet to slow down. Wait a few seconds and send again.";
  return m;
}
async function broadcastRaw(raw){
  let r, last;
  const started=Date.now();
  for(let a=0;a<40;a++){
    try{
      const resp=await fetch("/api/broadcast",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},body:"hex="+raw});
      r=await resp.json();
      const limited=resp.status===429||(r&&r.error&&String(r.error).includes("rate limited"));
      if(limited&&Date.now()-started<120000){
        await new Promise(s=>setTimeout(s,Math.min(8000,1200*(a+1))));
        continue;
      }
      return r;
    }catch(e){last=e;if(a>=8)throw e;await new Promise(s=>setTimeout(s,2000));}
  }
  if(last)throw last;
  return r;
}
function paintSoon(){
  return new Promise(resolve=>requestAnimationFrame(()=>setTimeout(resolve,0)));
}
let _sendBusy=false;
function setSendBusy(on){
  _sendBusy=on;
  const btn=document.getElementById("sendbtn");
  if(btn){
    btn.disabled=on;
    btn.textContent=on?"Sending…":"Send";
  }
}
/* ---- HD send: spends from any derived address, change → fresh address ---- */
async function hdSend(o){
  o=o||{};
  const st=o.st||document.getElementById("sendstatus")||{textContent:"",innerHTML:""};
  if(_sendBusy){if(st)st.textContent="send already in progress…";return;}
  setSendBusy(true);
  if(st)st.textContent="Preparing send…";
  await paintSoon();
  try{
    const toRaw=o.to!==undefined?o.to:document.getElementById("toaddr").value.trim();
    const toM=String(toRaw).match(/alpha1[0-9a-z]{20,}/i);
    const to=toM?toM[0]:toRaw;
    const amt=o.amt!==undefined?o.amt:parseFloat(document.getElementById("amount").value);
    if(!amt||amt<=0)throw new Error("enter amount");
    const sats=Math.round(amt*1e8);
    st.textContent="Reading spendable coins…";
    let fee=1000;const toSpk=anyAddrToSpk(to);
    const km=await hdKeys();
    const spent=await mempoolSpentOutpoints();
    // gather mature segwit utxos across ALL used HD addresses
    const cands=[];let tip=0;
    for(const ad of HD.addrs){
      try{
        const u=await walletApi("/api/utxos/"+ad);
        tip=Math.max(tip,u.height||0);
        const pkh2=hash160(km[ad].pub);
        const segHex=b2hex(Uint8Array.from([0x00,0x14,...pkh2]));
        const mature=x=>!(x.coinbase&&(tip-x.height)<100);
        for(const x of u.utxos||[]){
          const lock=parseMinerLock(x.scriptPubKey||"");
          const owned=x.scriptPubKey===segHex||(lock&&!lock.quantum&&lock.owner.length===20&&b2hex(lock.owner)===b2hex(pkh2)&&tip>=lock.unlock);
          if(owned&&(tip-x.height)>=0&&mature(x)&&!spent.has(x.txid+":"+x.vout))
            cands.push({...x,addr:ad,key:km[ad],sc:spkP2pkh(pkh2),lock});
        }
      }catch(e){
        if(String((e&&e.message)||e).includes("rate limited"))throw e;
      }
    }
    cands.sort((a,b)=>b.amount-a.amount);
    const picked=selCoins.size?cands.filter(x=>selCoins.has(x.txid+":"+x.vout)):cands;
    // One segwit transaction stays under MAX_TX_WEIGHT (400000).
    // A large send from many small coins is split into independent txs
    // that can confirm together in the next blocks.
    const MAX_IN=350, DUST=546;
    const pool=picked.slice();
    const chunks=[];
    let remaining=sats;
    while(remaining>0){
      const ins=[];let sum=0;
      while(pool.length&&ins.length<MAX_IN&&sum<remaining+fee){
        const x=pool.shift();
        ins.push(x);
        sum+=Math.round(x.amount*1e8);
      }
      if(!ins.length||sum<=fee)throw new Error(selCoins.size?"selected coins insufficient — pick more":(spent.size?"previous send still confirming — wait, then try again":"insufficient mature funds"));
      let pay=remaining;
      if(sum<remaining+fee){
        pay=sum-fee;
        if(pay<DUST)throw new Error("insufficient mature funds");
      }
      let change=sum-pay-fee;
      if(change>0&&change<DUST){change=0;}
      chunks.push({ins,pay,change});
      remaining-=pay;
    }
    if(o.confirm!==false&&!o._confirmed){
      const feeAl=(chunks.length*1000/1e8);
      const ok=confirm("Confirm send\n\nTo:      "+to+"\nAmount:  "+amt+" ALPHA\n"
        +(chunks.length>1?("Parts:   "+chunks.length+" transactions\n"):"")
        +"Fee:     ~"+feeAl.toFixed(8)+" ALPHA\n\nBroadcast this transaction?");
      if(!ok)return;
      o._confirmed=true;
    }
    const na=chunks.some(c=>c.change>0)?await hdNewAddr():null;
    const chgSpk=na?Uint8Array.from([0x00,0x14,...hash160(na.pub)]):null;
    const memo=o.memo!==undefined?o.memo:((document.getElementById("memo")||{}).value||"").trim();
    const txids=[];
    for(let ci=0;ci<chunks.length;ci++){
      const c=chunks[ci];
      const outs=[{value:c.pay,spk:toSpk}];
      if(c.change>0)outs.push({value:c.change,spk:chgSpk});
      if(memo&&ci===0)outs.push({value:0,spk:spkOpReturn(memo.startsWith("0x")?hexToBytes(memo.slice(2)):new TextEncoder().encode(memo))});
      st.textContent=chunks.length>1?("signing "+(ci+1)+"/"+chunks.length+"…"):"signing…";
      const locktime=c.ins.reduce((m,x)=>x.lock?Math.max(m,x.lock.unlock):m,0);
      if(c.ins.some(x=>x.lock&&x.lock.custody)){
        const info=await(await fetch("/api/locked?addrs="+encodeURIComponent(walletAddress()||""))).json();
        const blocks=Number(info&&info.lock_blocks)||131400;
        const unlock=tip+1+blocks+12;
        rewriteCustodyOuts(outs,c.ins,unlock);
      }
      const txins=c.ins.map(x=>({txid:hexToB(x.txid),vout:x.vout,type:x.lock?0:1,spk:x.sc,sc:x.sc,
        amount:Math.round(x.amount*1e8),scriptSig:[],witSig:null,witPub:x.key.pub,kpriv:x.key.priv,
        lockSpk:x.lock?hexToLockBytes(x.scriptPubKey):null,seq:x.lock?0xfffffffe:0xfffffffd}));
      for(let i=0;i<txins.length;i++){
        const x=txins[i];
        if(x.lockSpk){
          const sig=Uint8Array.from([...ecdsaSign(legacyLockSighash(txins,outs,i,locktime),x.kpriv),1]);
          x.scriptSig=Uint8Array.from(push(sig).concat(push(privToPub(x.kpriv))));
        }else{
          const sig=Uint8Array.from([...ecdsaSign(sha256d(bip143Preimage(txins,outs,i,locktime)),x.kpriv),1]);
          x.witSig=sig;x.witPub=privToPub(x.kpriv);
        }
      }
      const raw=b2hex(serTxWit(txins,outs,locktime));
      try{localStorage.setItem("alpha_lastraw",raw);}catch(e){}
      st.textContent=chunks.length>1?("broadcasting "+(ci+1)+"/"+chunks.length+"…"):"broadcasting…";
      const r=await broadcastRaw(raw);
      if(r.error)throw new Error(r.error);
      const txid=(r.result||r).toString();
      txids.push(txid);
      try{const log=JSON.parse(localStorage.getItem(sentKey())||"[]");
        log.unshift({txid,height:tip,time:Math.floor(Date.now()/1000),sent:true,amount:c.pay/1e8});
        localStorage.setItem(sentKey(),JSON.stringify(log.slice(0,50)));
      }catch(e){}
      rememberBroadcast(txid,c.pay/1e8);
    }
    ADDR=ADDR2=HD.addrs[HD.addrs.length-1];
    if(WALLET_UI){
      document.getElementById("myaddr").innerHTML="<div style='font-size:11px;color:var(--dim);letter-spacing:.5px'>HD WALLET</div><b style='color:var(--gold);font-size:15px;word-break:break-all'>"+ADDR2+"</b>";
      drawQR(ADDR2);
      st.innerHTML='<span style="color:var(--green)">'
        +(txids.length>1?("Sent in "+txids.length+" transactions. "):"Sent. ")
        +"Waiting for the next block.</span>";
      refresh({quiet:true});
    }else{
      st.textContent="Sent — waiting for the next block.";
    }
    return txids;
  }catch(e){if(o.headless)throw e;st.innerHTML='<span style="color:#ff7b72">'+sendErrorText(e).replace(/\n/g,"<br>")+"</span>";}
  finally{setSendBusy(false);}
}
async function send(o){
  if(HD)return hdSend(o);
  o=o||{};
  const st=o.st||document.getElementById("sendstatus")||{textContent:"",innerHTML:""};
  if(_sendBusy){if(st)st.textContent="send already in progress…";return;}
  setSendBusy(true);
  if(st)st.textContent="Preparing send…";
  await paintSoon();
  try{
    const toRaw=o.to!==undefined?o.to:document.getElementById("toaddr").value.trim();
    // tolerate QR payloads — pull the alpha1… address out of URIs/text
    const toM=String(toRaw).match(/alpha1[0-9a-z]{20,}/i);
    const to=toM?toM[0]:toRaw;
    const amt=o.amt!==undefined?o.amt:parseFloat(document.getElementById("amount").value);
    if(!amt||amt<=0)throw new Error("enter amount");
    const sats=Math.round(amt*1e8);
    st.textContent="Reading spendable coins…";
    let fee=1000,toSpk=anyAddrToSpk(to);
    // gather mature UTXOs from BOTH own addresses (legacy + segwit)
    const u1=await walletApi("/api/utxos/"+ADDR);
    const u2=await walletApi("/api/utxos/"+ADDR2).catch(()=>({utxos:[],height:0}));
    const tip=Math.max(u1.height||0,u2.height||0);
    // exclude coins already spent by mempool txs (avoids conflict errors)
    const spent=await mempoolSpentOutpoints();
    const pkh=addrToPkh(ADDR),pkh2=hash160(KEY.pub);
    const spkLeg=spkP2pkh(pkh),spkSeg=Uint8Array.from([0x00,0x14,...pkh2]);
    const legHex=b2hex(spkLeg),segHex=b2hex(spkSeg);
    const cands=[];
    const mature=x=>!(x.coinbase&&(tip-x.height)<100);
    for(const x of u1.utxos||[])if(x.scriptPubKey===legHex&&(tip-x.height)>=0&&mature(x)&&!spent.has(x.txid+":"+x.vout))cands.push({...x,type:0,spk:spkLeg});
    for(const x of u2.utxos||[])if(x.scriptPubKey===segHex&&(tip-x.height)>=0&&mature(x)&&!spent.has(x.txid+":"+x.vout))cands.push({...x,type:1,spk:spkSeg});
    cands.sort((a,b)=>b.amount-a.amount);
    const picked=selCoins.size?cands.filter(x=>selCoins.has(x.txid+":"+x.vout)):cands;
    const ins=[];let sum=0;
    for(const x of picked){ins.push(x);sum+=Math.round(x.amount*1e8);if(sum>=sats+fee)break;}
    if(sum<sats+fee)throw new Error(selCoins.size?"selected coins insufficient — pick more":(spent.size?"previous send still confirming — wait, then try again":"insufficient mature funds"));
    if(ins.length>350)throw new Error(`transaction too large (${ins.length} inputs) — split into smaller sends or consolidate UTXOs first`);
    // Core-style: avoid creating a change output smaller than dust (546) —
    // fold it into the fee instead of making an unspendable-dust UTXO
    const DUST=546;
    let change=sum-sats-fee;
    if(change>0&&change<DUST){fee+=change;change=0;}
    const memo=o.memo!==undefined?o.memo:((document.getElementById("memo")||{}).value||"").trim();
    const outs=[{value:sats,spk:toSpk}];
    if(change>0)outs.push({value:change,spk:spkSeg});  // segwit change = cheaper future spends
    if(memo)outs.push({value:0,spk:spkOpReturn(memo.startsWith("0x")?hexToBytes(memo.slice(2)):new TextEncoder().encode(memo))});
    if(o.confirm!==false&&!o._confirmed){
      const ok=confirm("Confirm send\n\nTo:     "+to+"\nAmount: "+amt+" ALPHA\nFee:    ~"+(fee/1e8).toFixed(8)+" ALPHA\n\nBroadcast this transaction?");
      if(!ok)return;
      o._confirmed=true;
    }
    st.textContent="signing…";
    const txins=ins.map(x=>({txid:hexToB(x.txid),vout:x.vout,type:x.type,spk:x.spk,
      sc:x.type===1?spkP2pkh(pkh2):x.spk,
      amount:Math.round(x.amount*1e8),scriptSig:[],witSig:null,witPub:null}));
    const hasSeg=txins.some(x=>x.type===1);
    for(let i=0;i<txins.length;i++){
      const x=txins[i];
      if(x.type===1){
        const sig=Uint8Array.from([...ecdsaSign(sha256d(bip143Preimage(txins,outs,i)),KEY.priv),1]);
        x.witSig=sig;x.witPub=KEY.pub;
      }else{
        const sighash=sha256d(serTx(txins,outs,true,i,x.spk));
        const sig=Uint8Array.from([...ecdsaSign(sighash,KEY.priv),1]);
        x.scriptSig=Uint8Array.from(push(sig).concat(push(KEY.pub)));
      }
    }
    const raw=b2hex(hasSeg?serTxWit(txins,outs):serTx(txins,outs));
    try{localStorage.setItem("alpha_lastraw",raw);}catch(e){}
    // double-send guard: if this exact tx already hit the network, don't resend
    const txidGuess=b2hex(Uint8Array.from(sha256d(hexToB(raw))).reverse());
    try{const ex=await(await fetch("/api/tx/"+txidGuess)).json();
      if(ex&&(ex.txid||ex.result)){st.innerHTML='<span style="color:var(--gold)">⚠ This transaction was already broadcast — txid '+txidGuess.slice(0,20)+'… (check Activity)</span>';return;}
    }catch(e){}
    st.textContent="broadcasting…";
    let r;
    r=await broadcastRaw(raw);
    if(r.error)throw new Error(r.error);
    const txid=(r.result||r).toString();
    try{const log=JSON.parse(localStorage.getItem(sentKey())||"[]");
      log.unshift({txid,height:tip,time:Math.floor(Date.now()/1000),sent:true,amount:sats/1e8});
      localStorage.setItem(sentKey(),JSON.stringify(log.slice(0,50)));
    }catch(e){}
    rememberBroadcast(txid,sats/1e8);
    if(WALLET_UI){
      st.innerHTML='<span style="color:var(--green)">Sent. Waiting for the next block, usually 1–3 minutes.</span>';
      refresh({quiet:true});
    }else{
      st.textContent="Sent — waiting for the next block.";
    }
    return [txid];
  }catch(e){if(o.headless)throw e;st.innerHTML='<span style="color:#ff7b72">'+sendErrorText(e).replace(/\n/g,"<br>")+"</span>";}
  finally{setSendBusy(false);}
}
/* ---- coin control: manual UTXO selection (Bitcoin Core "coins" tab) ---- */
const selCoins=new Set();
async function loadCoins(){
  const box=document.getElementById("coinctl");
  try{
    const addrs=HD?[...HD.addrs,...(HD.hybrid&&HD.hybrid.addr?[HD.hybrid.addr]:[])]:[ADDR,ADDR2];
    let all=[];
    await Promise.all(addrs.map(async ad=>{
      try{const u=await(await fetch("/api/utxos/"+ad)).json();
        for(const x of u.utxos||[])all.push({...x,address:ad});}catch(e){}
    }));
    all.sort((a,b)=>b.amount-a.amount);
    const LIM=40,shown=all.slice(0,LIM);
    box.innerHTML='<div style="font-size:11.5px;color:var(--dim);margin-bottom:6px"><b style="color:var(--text)">'+all.length+' UTXOs</b> · total '+all.reduce((s,x)=>s+x.amount,0).toFixed(2)+' α — tick coins to spend ONLY those'+(selCoins.size?' · <b style="color:var(--gold)">'+selCoins.size+' selected</b>':'')+'</div>'+
      shown.map(x=>{
        const id=x.txid+":"+x.vout,ck=selCoins.has(id)?"checked":"";
        return `<label style="display:flex;gap:8px;font-size:12px;padding:3px 0;color:var(--dim)">
          <input type="checkbox" ${ck} onchange="coinToggle('${id}',this.checked)">
          ${x.amount.toFixed(2)} α · ${x.address.slice(0,14)}… · h${x.height}</label>`;
      }).join("")+(all.length>LIM?'<div style="font-size:11px;color:var(--dim);margin-top:4px">…+'+(all.length-LIM)+' more UTXOs — use ⛏ Consolidate to merge them</div>':"")+
      (selCoins.size?'<button class="btn btn-ghost" onclick="selCoins.clear();loadCoins()" style="width:100%;margin-top:6px">Clear selection</button>':"");
  }catch(e){box.innerHTML='<div style="color:#ff7b72">load failed</div>';}
}
function coinToggle(id,on){on?selCoins.add(id):selCoins.delete(id);}
document.addEventListener("DOMContentLoaded",()=>{const d=document.querySelector("#coinctl")?.parentElement;if(d)d.addEventListener("toggle",()=>{if(d.open)loadCoins();});});
/* delegate-stake helper: list live validators so the delegator can pick
   one instead of pasting an address. Runs once on page load. */
document.addEventListener("DOMContentLoaded",()=>{(async()=>{try{
  const inp=document.getElementById("dval");if(!inp)return;
  const pj=await(await fetch("/api/pos")).json();
  const vals=(pj.validators||[]).filter(v=>v.active&&!v.slashed);
  if(!vals.length)return;
  const dl=document.createElement("datalist");dl.id="dvallist";
  const addrOf=v=>segwitAddr(Uint8Array.from([...hexToBytes(v.pubkey)].reverse()));
  for(const v of vals){
    const o=document.createElement("option");
    o.value=addrOf(v);o.label=(v.bond_alpha||0)+" ALPHA bonded · "+v.pkh.slice(0,10)+"…";
    dl.appendChild(o);
  }
  inp.setAttribute("list","dvallist");inp.parentNode.appendChild(dl);
  if(vals.length===1&&!inp.value)inp.value=addrOf(vals[0]);
}catch(e){}})();});
/* ---- auto-consolidate: merge small UTXOs into one segwit output ---- */
async function consolidate(){
  const st=document.getElementById("sendstatus");
  try{
    st.textContent="fetching utxos…";
    const u1=(await(await fetch("/api/utxos/"+ADDR)).json());
    const u2=await fetch("/api/utxos/"+ADDR2).then(r=>r.json()).catch(()=>({utxos:[],height:0}));
    const tip=Math.max(u1.height||0,u2.height||0);
    const pkh=addrToPkh(ADDR),pkh2=hash160(KEY.pub);
    const spkLeg=spkP2pkh(pkh),spkSeg=Uint8Array.from([0x00,0x14,...pkh2]);
    const legHex=b2hex(spkLeg),segHex=b2hex(spkSeg);
    const cands=[];
    const mature=x=>!(x.coinbase&&(tip-x.height)<100);
    for(const x of u1.utxos||[])if(x.scriptPubKey===legHex&&(tip-x.height)>=0&&mature(x))cands.push({...x,type:0,spk:spkLeg});
    for(const x of u2.utxos||[])if(x.scriptPubKey===segHex&&(tip-x.height)>=0&&mature(x))cands.push({...x,type:1,spk:spkSeg});
    if(cands.length<3){st.textContent="nothing to consolidate ("+cands.length+" utxos)";return;}
    cands.sort((a,b)=>b.amount-a.amount);
    // split into batches of ~350 inputs (safely under tx weight limit)
    const BATCH=350,fee=1000,dust=546;
    const batches=[];
    for(let i=0;i<cands.length;i+=BATCH)batches.push(cands.slice(i,i+BATCH));
    st.textContent=`consolidating ${cands.length} utxos in ${batches.length} txs…`;
    let done=0;
    for(const batch of batches){
      const sum=batch.reduce((a,x)=>a+Math.round(x.amount*1e8),0);
      if(sum<dust+fee+1000)continue;              // skip dust batches
      const change=sum-dust-fee;
      const outs=[{value:dust,spk:spkSeg}];
      if(change>546)outs.push({value:change,spk:spkSeg});
      else {outs[0].value=sum-fee;}               // tiny remainder → all to self, no change
      const txins=batch.map(x=>({txid:hexToB(x.txid),vout:x.vout,type:x.type,spk:x.spk,
        sc:x.type===1?spkP2pkh(pkh2):x.spk,amount:Math.round(x.amount*1e8),scriptSig:[],witSig:null,witPub:null}));
      const hasSeg=txins.some(x=>x.type===1);
      for(let i=0;i<txins.length;i++){
        const x=txins[i];
        if(x.type===1){
          const sig=Uint8Array.from([...ecdsaSign(sha256d(bip143Preimage(txins,outs,i)),KEY.priv),1]);
          x.witSig=sig;x.witPub=KEY.pub;
        }else{
          const sighash=sha256d(serTx(txins,outs,true,i,x.spk));
          const sig=Uint8Array.from([...ecdsaSign(sighash,KEY.priv),1]);
          x.scriptSig=Uint8Array.from(push(sig).concat(push(KEY.pub)));
        }
      }
      const raw=b2hex(hasSeg?serTxWit(txins,outs):serTx(txins,outs));
      let r;
      for(let a=0;a<3;a++){try{r=await(await fetch("/api/broadcast",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},body:"hex="+raw})).json();break;}catch(e){if(a==2)throw e;await new Promise(s=>setTimeout(s,3000));}}
      if(r.error)throw new Error("batch "+done+": "+r.error);
      done++;
      st.textContent=`consolidating… ${done}/${batches.length} txs sent`;
      await new Promise(s=>setTimeout(s,1500));   // pace broadcasts
    }
    st.innerHTML='<span style="color:var(--green)">✓ consolidation done — UTXOs merged! Refresh in ~2 min</span>';
    setTimeout(refresh,5000);
  }catch(e){st.innerHTML='<span style="color:#ff7b72">'+(e.message||e)+'</span>';}
}
/* ---- CPFP: child tx spending unconfirmed outputs with high fee ---- */
async function cpfp(){
  const st=document.getElementById("sendstatus");
  try{
    st.textContent="scanning mempool…";
    const mp=await(await fetch("/api/mempool")).json();
    const mine=new Set(HD?HD.addrs:[ADDR,ADDR2]);
    const km=HD?await hdKeys():{[ADDR2]:{priv:KEY.priv,pub:KEY.pub},[ADDR]:{priv:KEY.priv,pub:KEY.pub}};
    const ins=[];let sum=0;
    for(const tid of (mp.txids||[]).slice(0,100)){
      try{
        const t=await(await fetch("/api/tx/"+tid)).json();
        (t.vout||[]).forEach((o,vi)=>{
          if(o.address&&mine.has(o.address)){
            const kk=km[o.address]||km[ADDR2];
            ins.push({txid:hexToB(t.txid||tid),vout:vi,type:1,
              sc:Uint8Array.from([0x00,0x14,...hash160(kk.pub)]),
              amount:Math.round(o.value*1e8),scriptSig:[],witSig:null,witPub:null,
              _addr:o.address});
          }
        });
      }catch(e){}
      if(ins.length>=50)break;
    }
    if(!ins.length){st.textContent="no unconfirmed wallet outputs found";return;}
    // spend all unconfirmed outputs back to self, high fee = CPFP
    const fee=50000,toSpk=anyAddrToSpk(ADDR2);
    const total=ins.reduce((a,x)=>a+x.amount,0);
    if(total<=fee){st.textContent="outputs too small to bump";return;}
    const outs=[{value:total-fee,spk:toSpk}];
    st.textContent="signing CPFP…";
    for(let i=0;i<ins.length;i++){
      const x=ins[i],k=km[x._addr]||{priv:KEY.priv,pub:KEY.pub};
      const sig=Uint8Array.from([...ecdsaSign(sha256d(bip143Preimage(ins,outs,i)),k.priv),1]);
      x.witSig=sig;x.witPub=k.pub;
    }
    const raw=b2hex(serTxWit(ins,outs));
    st.textContent="broadcasting CPFP…";
    const r=await(await fetch("/api/broadcast",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},body:"hex="+raw})).json();
    if(r.error)throw new Error(r.error);
    st.innerHTML='<span style="color:var(--green)">✓ CPFP sent — parent tx should confirm soon</span>';
  }catch(e){st.innerHTML='<span style="color:#ff7b72">'+(e.message||e)+'</span>';}
}
function checkMintParams(){
  const q=new URLSearchParams(location.search);
  if(q.get("mint")!=="1")return;
  // inject a temporary create-token card (only when arriving from tokens page)
  const card=document.createElement("div");card.className="card";card.id="mintcard";
  card.innerHTML=`<h3>Create Token (ALP)</h3>
    <input id="tname" class="field" placeholder="Token name" maxlength="64" value="${(q.get("n")||"").replace(/"/g,"&quot;")}">
    <input id="tdec" class="field" placeholder="Decimals (0-8)" type="number" min="0" max="8" value="${q.get("d")||0}">
    <input id="tsupply" class="field" placeholder="Total supply" type="number" step="any" min="1" value="${q.get("s")||""}">
    <button class="btn btn-gold" onclick="createToken()" style="width:100%">Create token</button>
    <div id="tstatus" style="margin-top:10px;font-size:13px;color:var(--dim)"></div>`;
  const w=document.getElementById("wallet");
  w.parentNode.insertBefore(card,w.nextSibling);
  card.scrollIntoView({behavior:"smooth"});
}
function pushdata(d){return d.length<76?[d.length,...d]:(d.length<256?[0x4c,d.length,...d]:[0x4d,d.length&255,(d.length>>8)&255,...d]);}
function spkOpReturn(data){return Uint8Array.from([0x6a,...pushdata(data)]);}
/* ---- segwit (BIP143/144) spend support ---- */
function u32(n){return[n&255,(n>>8)&255,(n>>16)&255,(n>>24)&255];}
function catArr(list){const o=[];for(const a of list)o.push(...a);return new Uint8Array(o);}
function outPointSer(x){return catArr([x.txid.slice().reverse(),u32(x.vout)]);}
function outSer(o){const v=BigInt(Math.round(o.value));
  const b=[];for(let i=0;i<8;i++)b.push(Number((v>>BigInt(8*i))&255n));
  return catArr([b,varint(o.spk.length),o.spk]);}
function bip143Preimage(ins,outs,idx,locktime){
  const x=ins[idx];
  const hp=sha256d(catArr(ins.map(outPointSer)));
  const hs=sha256d(catArr(ins.map(i=>u32(i.seq||0xfffffffd))));
  const ho=sha256d(catArr(outs.map(outSer)));
  const sc=catArr([[...varint(x.sc.length),...x.sc]]);  // scriptCode (P2PKH form)
  const amt=[];let av=BigInt(x.amount);for(let i=0;i<8;i++)amt.push(Number((av>>BigInt(8*i))&255n));
  // BIP143: version|hp|hs|outpoint|scriptCode|amount|seq|hashOutputs|locktime|hashType
  return catArr([[2,0,0,0],hp,hs,outPointSer(x),sc,amt,u32(x.seq||0xfffffffd),ho,u32(locktime||0),[1,0,0,0]]);
}
function serTxWit(txins,outs,locktime){
  // BIP144: version | marker+flag | vin | vout | witness-stacks | locktime
  const b=[2,0,0,0,0,1,...varint(txins.length)];
  for(const x of txins){
    b.push(...x.txid.slice().reverse(),...u32(x.vout));
    b.push(...varint(x.scriptSig.length),...x.scriptSig);
    b.push(...u32(x.seq||0xfffffffd));
  }
  b.push(...varint(outs.length));
  for(const o of outs)b.push(...outSer(o));
  for(const x of txins){
    if(x.type===1)b.push(2,...push(x.witSig),...push(x.witPub));
    else b.push(0);
  }
  b.push(...u32(locktime||0));
  return new Uint8Array(b);
}
function hexToLockBytes(hex){
  const out=new Uint8Array(hex.length/2);
  for(let i=0;i<out.length;i++)out[i]=parseInt(hex.slice(i*2,i*2+2),16);
  return out;
}
function parseMinerLock(hex){
  if(!hex||hex.length<20)return null;
  const b=hexToLockBytes(hex);
  let i=0;
  const readPush=()=>{
    if(i>=b.length)return null;
    const n=b[i++];
    if(n<1||n>75||i+n>b.length)return null;
    const data=b.slice(i,i+n); i+=n; return data;
  };
  const unlockBytes=readPush();
  if(!unlockBytes||b[i++]!==0xb1||b[i++]!==0x75)return null;
  const marker=readPush();
  if(!marker||b[i++]!==0x75)return null;
  const tag=String.fromCharCode(...marker);
  if(tag!=="MLOC"&&tag!=="MPOL")return null;
  let unlock=0;
  for(let k=unlockBytes.length-1;k>=0;k--)unlock=(unlock<<8)|unlockBytes[k];
  if(unlockBytes.length&& (unlockBytes[unlockBytes.length-1]&0x80))return null;
  if(i===b.length-33&&b[i]===32){
    return {unlock,owner:b.slice(i+1),custody:tag==="MPOL",quantum:true,script:b};
  }
  if(b[i++]!==0x76||b[i++]!==0xa9)return null;
  const owner=readPush();
  if(!owner||owner.length!==20||b[i++]!==0x88||b[i++]!==0xac||i!==b.length)return null;
  return {unlock,owner,custody:tag==="MPOL",quantum:false,script:b};
}
function lockScriptFor(unlock,owner,custody){
  const n=[];
  let v=unlock;
  while(v>0){n.push(v&255);v>>=8;}
  if(!n.length)n.push(0);
  if(n[n.length-1]&0x80)n.push(0);
  const marker=custody?[77,80,79,76]:[77,76,79,67];
  const out=[n.length,...n,0xb1,0x75,marker.length,...marker,0x75];
  if(owner.length===32){out.push(32,...owner);return Uint8Array.from(out);}
  out.push(0x76,0xa9,20,...owner,0x88,0xac);
  return Uint8Array.from(out);
}
function payoutOwner(spk){
  if(!spk||!spk.length)return null;
  if(spk.length===22&&spk[0]===0&&spk[1]===0x14)return spk.slice(2);
  if(spk.length===34&&spk[0]===0x52&&spk[1]===0x20)return spk.slice(2);
  if(spk.length===25&&spk[0]===0x76&&spk[1]===0xa9&&spk[2]===20&&spk[23]===0x88&&spk[24]===0xac)return spk.slice(3,23);
  return null;
}
function rewriteCustodyOuts(outs,ins,unlock){
  for(const o of outs){
    if(o.spk&&o.spk[0]===0x6a)continue;
    const owner=payoutOwner(o.spk);
    if(!owner)throw new Error("locked mining coins can pay only a normal address or a quantum address");
    const same=ins.some(x=>x.lock&&x.lock.custody&&b2hex(x.lock.owner)===b2hex(owner));
    o.spk=lockScriptFor(unlock,owner,same);
  }
}
window.parseMinerLock=parseMinerLock;
window.lockScriptFor=lockScriptFor;
window.payoutOwner=payoutOwner;
function legacyLockSighash(txins,outs,idx,locktime){
  const spk=txins[idx].lockSpk;
  const b=[2,0,0,0,...varint(txins.length)];
  for(let i=0;i<txins.length;i++){
    const x=txins[i];
    b.push(...x.txid.slice().reverse(),...u32(x.vout));
    const ss=i===idx?[...spk]:[];
    b.push(...varint(ss.length),...ss);
    b.push(...u32(x.seq||0xfffffffd));
  }
  b.push(...varint(outs.length));
  for(const o of outs)b.push(...outSer(o));
  b.push(...u32(locktime||0),1,0,0,0);
  return sha256d(Uint8Array.from(b));
}
async function createToken(){
  const st=document.getElementById("tstatus");
  try{
    const name=document.getElementById("tname").value.trim();
    const dec=parseInt(document.getElementById("tdec").value||"0",10);
    const sup=parseFloat(document.getElementById("tsupply").value);
    if(!name)throw new Error("enter a token name");
    if(!(dec>=0&&dec<=8))throw new Error("decimals 0–8");
    if(!sup||sup<=0)throw new Error("enter a supply");
    const base=BigInt(Math.round(sup*(10**dec)));
    const nb=new TextEncoder().encode(name.slice(0,64));
    st.textContent="building ALP issue payload…";
    const payload=[0x41,0x4c,0x50,1,1,nb.length,...nb,dec];
    for(let i=0;i<8;i++)payload.push(Number((base>>BigInt(8*i))&255n));
    st.textContent="fetching utxos…";
    const u=(await(await fetch("/api/utxos/"+ADDR)).json());
    const tip=u.height,pkh=addrToPkh(ADDR);
    const mine=u.utxos.filter(x=>x.scriptPubKey===b2hex(spkP2pkh(pkh))&&(tip-x.height)>=0);
    mine.sort((a,b)=>b.amount-a.amount);
    const fee=2000,value=546;
    const ins=[];let sum=0;
    for(const x of mine){ins.push(x);sum+=Math.round(x.amount*1e8);if(sum>=value+fee)break;}
    if(sum<value+fee)throw new Error("insufficient mature funds (need ~"+((value+fee)/1e8).toFixed(5)+" ALPHA)");
    const change=sum-value-fee;
    const outs=[{value:value,spk:spkP2pkh(pkh)},{value:0,spk:spkOpReturn(payload)}];
    if(change>0)outs.push({value:change,spk:spkP2pkh(pkh)});
    st.textContent="signing…";
    const txins=ins.map(x=>({txid:hexToB(x.txid),vout:x.vout,scriptSig:[]}));
    for(let i=0;i<txins.length;i++){
      const sighash=sha256d(serTx(txins,outs,true,i,spkP2pkh(pkh)));
      const sig=Uint8Array.from([...ecdsaSign(sighash,KEY.priv),1]);
      txins[i].scriptSig=Uint8Array.from(push(sig).concat(push(KEY.pub)));
    }
    st.textContent="broadcasting…";
    const r=await(await fetch("/api/broadcast",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},body:"hex="+b2hex(serTx(txins,outs))})).json();
    if(r.error)throw new Error(r.error);
    const tid=(r.result||r).toString();
    st.innerHTML='<span style="color:var(--green)">✓ token issued! token_id = <b>'+tid.slice(0,32)+'…</b><br>shows on the <a href="tokens.html" style="color:var(--accent)">tokens page</a> after 1 confirmation (~10 min)</span>';
    setTimeout(refresh,3000);
  }catch(e){st.innerHTML='<span style="color:#ff7b72">'+e.message+"</span>";}
}
/* ---- PoS delegation: bond ALPHA to a validator, earn ~80% of rewards ----
   Builds a consensus POSBOND tx entirely client-side: bare-CLTV bond
   output (vout 0 — required) + OP_RETURN bond payload carrying the
   delegate validator's pubkey. No node needed — works from mobile. */
function _scriptNum(v){const o=[];while(v>0){o.push(v&255);v=Math.floor(v/256);}if(o.length&&(o[o.length-1]&128))o.push(0);return o;}
function _pushData(d){
  if(d.length===0)return[0];
  if(d.length===1&&d[0]>=1&&d[0]<=16)return[d[0]];
  if(d.length===1&&d[0]===0x81)return[0x4f];
  return[d.length,...d];
}
function posbondSpk(unlock){return Uint8Array.from([..._pushData(_scriptNum(unlock)),0xb1]);}
function posBondPayload(unlock,ownerPkh,delegatePub){
  return[0x50,0x4f,0x53,1,0x02,...u32(unlock),...ownerPkh,...delegatePub];
}
function addrToPkhAny(a){
  if(a.startsWith("alpha1")){const s=bech32ToSpk(a);if(s.length!==22)throw new Error("only v0 p2wpkh addresses supported");return[...s.slice(2)];}
  return[...addrToPkh(a)];
}
async function delegateStake(){
  const st=document.getElementById("dstatus");
  try{
    const amt=parseFloat(document.getElementById("damt").value);
    const valAddr=document.getElementById("dval").value.trim();
    const blocks=parseInt(document.getElementById("dblocks").value||"1000",10);
    if(!amt||amt<100)throw new Error("minimum delegation is 100 ALPHA");
    if(!valAddr)throw new Error("enter the validator's alpha1… address");
    if(!(blocks>=1&&blocks<=1000000))throw new Error("unlock blocks must be 1–1000000");
    const sats=Math.round(amt*1e8);
    st.textContent="looking up validator…";
    const pj=await(await fetch("/api/pos")).json();
    const tip=pj.info&&pj.info.chain_height||0;
    const vpkh=b2hex(Uint8Array.from(addrToPkhAny(valAddr)));
    const val=(pj.validators||[]).find(x=>x.pkh===vpkh);
    if(!val)throw new Error("that address is not a registered validator");
    if(val.slashed)throw new Error("that validator is slashed — do not delegate to it");
    const dpub=[...hexToBytes(val.pubkey)].reverse();   // hash_to_hex is display-reversed
    if(dpub.length!==33)throw new Error("bad validator pubkey in registry");
    const unlock=tip+blocks;
    // owner pkh: the wallet's own CURRENT address key — the same address
    // posbonds/poswithdraw look up, so the bond stays withdrawable from
    // this wallet UI (fallback: first HD address for older sessions)
    let ownerPkh,km=null;
    if(HD){km=await hdKeys();ownerPkh=[...hash160((km[ADDR]||km[HD.addrs[0]]).pub)];}
    else ownerPkh=[...hash160(KEY.pub)];
    // gather mature UTXOs — same rules as send()
    st.textContent="fetching utxos…";
    const fee=1000,DUST=546,cands=[];
    const mature=x=>!(x.coinbase&&(tip-x.height)<100);
    if(HD){
      for(const ad of HD.addrs){
        try{
          const u=await(await fetch("/api/utxos/"+ad)).json();
          const pkh2=hash160(km[ad].pub);
          const segHex=b2hex(Uint8Array.from([0x00,0x14,...pkh2]));
          const sc=spkP2pkh(pkh2);
          for(const x of u.utxos||[])if(x.scriptPubKey===segHex&&(tip-x.height)>=0&&mature(x))
            cands.push({...x,type:1,spk:Uint8Array.from([0x00,0x14,...pkh2]),sc:sc,key:km[ad]});
        }catch(e){}
      }
    }else{
      const u1=(await(await fetch("/api/utxos/"+ADDR)).json());
      const u2=await fetch("/api/utxos/"+ADDR2).then(r=>r.json()).catch(()=>({utxos:[],height:0}));
      const pkh=addrToPkh(ADDR),pkh2=hash160(KEY.pub);
      const spkLeg=spkP2pkh(pkh),spkSeg=Uint8Array.from([0x00,0x14,...pkh2]);
      const legHex=b2hex(spkLeg),segHex=b2hex(spkSeg);
      for(const x of u1.utxos||[])if(x.scriptPubKey===legHex&&(tip-x.height)>=0&&mature(x))cands.push({...x,type:0,spk:spkLeg,sc:spkLeg});
      for(const x of u2.utxos||[])if(x.scriptPubKey===segHex&&(tip-x.height)>=0&&mature(x))cands.push({...x,type:1,spk:spkSeg,sc:spkP2pkh(pkh2)});
    }
    cands.sort((a,b)=>b.amount-a.amount);
    const picked=selCoins.size?cands.filter(x=>selCoins.has(x.txid+":"+x.vout)):cands;
    const ins=[];let sum=0;
    for(const x of picked){ins.push(x);sum+=Math.round(x.amount*1e8);if(sum>=sats+fee)break;}
    if(sum<sats+fee)throw new Error("insufficient mature funds — need "+((sats+fee)/1e8).toFixed(2)+" ALPHA");
    if(ins.length>800)throw new Error("too many inputs — consolidate UTXOs first");
    let f=fee,change=sum-sats-f;
    if(change>0&&change<DUST){f+=change;change=0;}
    let chgSpk;
    if(change>0){
      if(HD){const na=await hdNewAddr();chgSpk=Uint8Array.from([0x00,0x14,...hash160(na.pub)]);}
      else chgSpk=Uint8Array.from([0x00,0x14,...hash160(KEY.pub)]);
    }
    const outs=[{value:sats,spk:posbondSpk(unlock)},
                {value:0,spk:spkOpReturn(posBondPayload(unlock,ownerPkh,dpub))}];
    if(change>0)outs.push({value:change,spk:chgSpk});
    st.textContent="signing…";
    const txins=ins.map(x=>({txid:hexToB(x.txid),vout:x.vout,type:x.type,spk:x.spk,sc:x.sc,
      amount:Math.round(x.amount*1e8),scriptSig:[],witSig:null,witPub:null,
      kpriv:x.key?x.key.priv:KEY.priv,kpub:x.key?privToPub(x.key.priv):KEY.pub}));
    let raw;
    if(HD||txins.every(x=>x.type===1)){
      for(let i=0;i<txins.length;i++){const x=txins[i];
        const sig=Uint8Array.from([...ecdsaSign(sha256d(bip143Preimage(txins,outs,i)),x.kpriv),1]);
        x.witSig=sig;x.witPub=x.kpub;}
      raw=b2hex(serTxWit(txins,outs));
    }else{
      const hasSeg=txins.some(x=>x.type===1);
      for(let i=0;i<txins.length;i++){const x=txins[i];
        if(x.type===1){
          const sig=Uint8Array.from([...ecdsaSign(sha256d(bip143Preimage(txins,outs,i)),x.kpriv),1]);
          x.witSig=sig;x.witPub=x.kpub;
        }else{
          const sighash=sha256d(serTx(txins,outs,true,i,x.spk));
          const sig=Uint8Array.from([...ecdsaSign(sighash,x.kpriv),1]);
          x.scriptSig=Uint8Array.from(push(sig).concat(push(x.kpub)));
        }}
      raw=b2hex(hasSeg?serTxWit(txins,outs):serTx(txins,outs));
    }
    try{localStorage.setItem("alpha_lastraw",raw);}catch(e){}
    const txidGuess=b2hex(Uint8Array.from(sha256d(hexToB(raw))).reverse());
    try{const ex=await(await fetch("/api/tx/"+txidGuess)).json();
      if(ex&&(ex.txid||ex.result)){st.innerHTML='<span style="color:var(--gold)">⚠ already broadcast — txid '+txidGuess.slice(0,20)+'…</span>';return;}
    }catch(e){}
    st.textContent="broadcasting…";
    let r;
    for(let a=0;a<3;a++){try{r=await(await fetch("/api/broadcast",{method:"POST",headers:{"content-type":"application/x-www-form-urlencoded"},body:"hex="+raw})).json();break;}catch(e){if(a==2)throw e;await new Promise(s=>setTimeout(s,3000));}}
    if(r.error)throw new Error(r.error);
    const txid=(r.result||r).toString();
    st.innerHTML='<span style="color:var(--green)">✓ delegated! txid '+txid.slice(0,24)+"…<br><span style='font-size:12px;color:var(--dim)'>"+amt+" ALPHA bonded to validator · unlocks at block "+unlock+" · rewards ~80% to you via OP_CLAIMD</span></span>";
    setTimeout(refresh,3000);
  }catch(e){st.innerHTML='<span style="color:#ff7b72">'+(e.stack||e.message).replace(/\n/g,"<br>")+"</span>";}
}
/* list bonded stake + withdraw matured positions. POSBOND outputs are
   bare-CLTV anyone-can-spend after unlock — consensus forces the payout
   to the owner's own script, so this is safe to call for any address. */
async function withdrawStake(){
  const st=document.getElementById("dstatus");
  try{
    if(!ADDR)throw new Error("wallet not unlocked");
    st.textContent="checking bonded stake…";
    const r=await(await fetch("/api/posbonds?address="+encodeURIComponent(ADDR))).json();
    if(r.error)throw new Error(r.error);
    const bonds=r.bonds||[];
    if(!bonds.length){st.textContent="no bonded stake found for this wallet";return;}
    const mat=bonds.filter(b=>b.matured&&!b.slashed);
    const locked=bonds.filter(b=>!b.matured);
    let msg=bonds.map(b=>"• "+b.amount_alpha.toFixed(4)+" ALPHA — "+(b.matured?"ready to withdraw":"unlock in "+b.blocks_left+" blocks (~"+Math.ceil(b.blocks_left*2/60)+"h)")).join("<br>");
    if(!mat.length){st.innerHTML=msg;return;}
    st.innerHTML=msg+"<br>withdrawing "+mat.reduce((s,b)=>s+b.amount_alpha,0).toFixed(4)+" ALPHA…";
    const w=await(await fetch("/api/poswithdraw?address="+encodeURIComponent(ADDR))).json();
    if(w.error)throw new Error(w.error);
    st.innerHTML=(w.positions?('<span style="color:var(--green)">✓ withdrew '+w.withdrawn+' ALPHA — tx '+w.txids.join(", ")+"</span>"):"no matured bond positions")+(locked.length?"<br>"+locked.length+" position(s) still locked":"");
    setTimeout(refresh,3000);
  }catch(e){st.innerHTML='<span style="color:#ff7b72">'+e.message+"</span>";}
}
/* OP_CLAIMD payload — delegator reward claim, signed locally with the
   wallet key. The node only ever sees the signature, never the secret;
   it funds the payout from validator-pool UTXOs (alpha/pos.py). */
const CLAIMD_DOMAIN=[...'ALPHA-POS-CLAIMD-v1'].map(c=>c.charCodeAt(0)).concat([0]);
const NET_MAGIC=[0xf9,0xbe,0xb4,0xd9];   // mainnet network_magic LE
function u64(n){const o=new Array(8);for(let i=0;i<8;i++){o[i]=n%256;n=Math.floor(n/256);}return o;}
function claimdPayload(amountSats,priv,pub){
  const pkh=hash160(pub);
  const z=sha256d(Uint8Array.from([...CLAIMD_DOMAIN,...NET_MAGIC,...pub,...u64(amountSats),...pkh]));
  const sig=ecdsaSign(z,priv);
  return Uint8Array.from([0x50,0x4f,0x53,1,0x06,...pub,...u64(amountSats),...pkh,sig.length,...sig]);
}
async function claimStake(){
  const st=document.getElementById("dstatus");
  try{
    if(!ADDR)throw new Error("wallet not unlocked");
    st.textContent="checking rewards…";
    const r=await(await fetch("/api/posbonds?address="+encodeURIComponent(ADDR))).json();
    if(r.error)throw new Error(r.error);
    const sats=r.delegator_rewards_sats||0;
    if(sats<=0){st.textContent="no staking rewards accrued yet";return;}
    st.textContent="claiming "+(sats/1e8).toFixed(4)+" ALPHA…";
    let priv,pub;
    if(HD){const km=await hdKeys();const k=km[ADDR]||km[HD.addrs[0]];priv=k.priv;pub=k.pub;}
    else{priv=KEY.priv;pub=KEY.pub;}
    const payload=b2hex(claimdPayload(sats,priv,pub));
    const w=await(await fetch("/api/posclaimd",{method:"POST",headers:{"content-type":"application/json"},body:JSON.stringify({payload})})).json();
    if(w.error)throw new Error(w.error);
    st.innerHTML='<span style="color:var(--green)">✓ claimed '+w.amount+' ALPHA — tx '+(w.txid||"").slice(0,24)+"…</span>";
    setTimeout(refresh,3000);
  }catch(e){st.innerHTML='<span style="color:#ff7b72">'+e.message+"</span>";}
}
Object.assign(window,{sha256,sha256d,privToPub,b2n,n2b,b2hex,hexToB,bip32Master,ckd,drawQR,drawQRInto,hdSend,anyAddrToSpk,varint,push,B32,b32pm,refresh,send,copyAddr,rememberBroadcast,watchPending,walletAddress,withdrawStake,claimStake});
Object.defineProperty(window,"HD",{configurable:true,get(){return HD;},set(v){HD=v;}});
Object.defineProperty(window,"ADDR2",{configurable:true,get(){return ADDR2;},set(v){ADDR2=v;}});
/* restore on load — a saved wallet must not flash the Create Wallet screen */
function savedWalletOnDevice(){
  try{
    return !!(localStorage.getItem("alpha_hd")||localStorage.getItem("alpha_hd_enc")||localStorage.getItem("alpha_wif")||localStorage.getItem("alpha_wif_enc"));
  }catch(e){return false;}
}
function showSetup(){
  const opening=document.getElementById("opening");if(opening)opening.classList.add("hidden");
  document.getElementById("wallet").classList.add("hidden");
  document.getElementById("setup").classList.remove("hidden");
}
(async()=>{
  if(!WALLET_UI){
    // headless page (trade desk etc.) — load keys silently so orders can
    // auto-send; an encrypted wallet still asks for its passphrase once
    try{
      const h=await hdLoad();
      if(h){HD=h;HD.cur=h.cur||await deriveAddr(hexToB(h.seed),h.index);await useHD();return;}
    }catch(e){}
    try{
      const p=await loadKey();
      if(p){KEY={priv:p};useKey(p);return;}
    }catch(e){}
    return;
  }
  if(savedWalletOnDevice()){
    document.getElementById("setup").classList.add("hidden");
    const opening=document.getElementById("opening");if(opening)opening.classList.remove("hidden");
  }else{
    showSetup();
    return;
  }
  try{
    const h=await hdLoad();
    if(h){HD=h;HD.cur=h.cur||await deriveAddr(hexToB(h.seed),h.index);await useHD();return;}
  }catch(e){}
  try{
    const p=await loadKey();
    if(p){KEY={priv:p};useKey(p);return;}
  }catch(e){}
  showSetup();
})();
