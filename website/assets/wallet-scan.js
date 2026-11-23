
/* QR scan — camera + image upload via html5-qrcode (lazy-loaded CDN) */
let _qrScanner=null,_qrTarget=null;
function _loadQR(cb){
  if(window.Html5QrcodeScanner){cb();return;}
  const s=document.createElement("script");
  s.src="https://unpkg.com/html5-qrcode@2.3.8/html5-qrcode.min.js";
  s.onload=cb;s.onerror=()=>alert("Scanner library failed to load — check internet");
  document.head.appendChild(s);
}
function scanQR(targetId){
  _qrTarget=targetId;
  const m=document.getElementById("qrmodal");m.classList.remove("hidden");m.style.display="flex";
  _loadQR(()=>{
    if(_qrScanner){try{_qrScanner.clear();}catch(e){}_qrScanner=null;}
    document.getElementById("qrreader").innerHTML="";
    const sc=new Html5QrcodeScanner("qrreader",{fps:10,qrbox:{width:240,height:240},rememberLastUsedCamera:true});
    _qrScanner=sc;
    sc.render(t=>{document.getElementById(targetId).value=t;closeQR();},e=>{});
  });
}
function closeQR(){
  const m=document.getElementById("qrmodal");m.classList.add("hidden");m.style.display="none";
  if(_qrScanner){try{_qrScanner.clear();}catch(e){}_qrScanner=null;}
  document.getElementById("qrreader").innerHTML="";
}
