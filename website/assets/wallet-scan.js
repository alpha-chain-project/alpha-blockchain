/* QR scan — rear camera first via html5-qrcode (lazy-loaded, vendored). */
let _qrReader=null,_qrTarget=null,_qrBusy=false;
function _loadQR(cb){
  if(window.Html5Qrcode){cb();return;}
  const s=document.createElement("script");
  s.src="assets/html5-qrcode.min.js";
  s.onload=cb;s.onerror=()=>{_qrBusy=false;_qrStatus("Scanner library failed to load",true);};
  document.head.appendChild(s);
}
function _qrStatus(text,bad){
  const el=document.getElementById("qrstatus");if(!el)return;
  el.textContent=text||"";
  el.style.color=bad?"#ff7b72":"var(--dim)";
}
function _camScore(label){
  const s=(label||"").toLowerCase();
  if(/front|user|selfie|facetime/.test(s))return -1;
  if(/back|rear|environment|main|wide|tele/.test(s))return 2;
  return 1;
}
function _pickRear(cams){
  let best=null,bs=-1;
  for(const c of cams||[]){
    const sc=_camScore(c&&c.label);
    if(sc>bs){bs=sc;best=c;}
  }
  return bs>0?best:null;
}
function _errText(e){
  const n=(e&&e.name)||"";
  if(n==="NotAllowedError"||n==="PermissionDeniedError")
    return "Camera permission denied — allow camera access and try again.";
  if(n==="NotFoundError"||n==="DevicesNotFoundError")
    return "No camera found on this device.";
  if(n==="NotReadableError"||n==="TrackStartError")
    return "Camera is busy in another app — close it and try again.";
  return (e&&e.message)||"Camera failed to start.";
}
async function _tryStart(targetId,cfg){
  const qr=new Html5Qrcode("qrreader");
  try{
    await qr.start(cfg,{fps:10,qrbox:{width:240,height:240}},
      t=>{
        if(_qrTarget===targetId){
          const el=document.getElementById(targetId);
          if(el)el.value=t;
        }
        closeQR();
      },()=>{});
    if(_qrTarget!==targetId){
      try{await qr.stop();}catch(e){}
      try{await qr.clear();}catch(e){}
      return null;
    }
    return qr;
  }catch(e){
    try{await qr.clear();}catch(_){}
    throw e;
  }
}
async function _startScanner(targetId){
  if(_qrReader){
    const old=_qrReader;_qrReader=null;
    try{await old.stop();}catch(e){}
    try{await old.clear();}catch(e){}
  }
  document.getElementById("qrreader").innerHTML="";
  const cams=await Html5Qrcode.getCameras().catch(()=>[]);
  const rear=_pickRear(cams);
  const configs=[];
  if(rear)configs.push({deviceId:{exact:rear.id}});
  configs.push({facingMode:"environment"},{facingMode:"user"});
  let last=null;
  for(const cfg of configs){
    try{
      const qr=await _tryStart(targetId,cfg);
      if(!qr)return;                 // closed while starting
      _qrReader=qr;return;
    }catch(e){last=e;}
  }
  try{
    const qr=await _tryStart(targetId,{});
    if(!qr)return;
    _qrReader=qr;return;
  }catch(e){last=e;}
  throw last||new Error("Camera unavailable");
}
function scanQR(targetId){
  if(_qrBusy)return;
  _qrBusy=true;_qrTarget=targetId;
  const m=document.getElementById("qrmodal");
  m.classList.remove("hidden");m.style.display="flex";
  _qrStatus("Starting rear camera…");
  _loadQR(async()=>{
    try{await _startScanner(targetId);_qrStatus("");}
    catch(e){_qrStatus(_errText(e),true);}
    finally{_qrBusy=false;}
  });
}
function closeQR(){
  _qrTarget=null;_qrBusy=false;
  const m=document.getElementById("qrmodal");m.classList.add("hidden");m.style.display="none";
  const r=_qrReader;_qrReader=null;
  if(r){Promise.resolve(r.stop()).catch(()=>{}).then(()=>r.clear()).catch(()=>{});}
  document.getElementById("qrreader").innerHTML="";
  _qrStatus("");
}
