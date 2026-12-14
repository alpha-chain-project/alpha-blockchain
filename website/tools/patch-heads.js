const fs = require("fs");
const path = require("path");
const dir = "D:/test ok/blockchain/website";

const icons = `
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png">
<link rel="icon" type="image/png" sizes="192x192" href="/assets/favicon-192.png">
<link rel="apple-touch-icon" sizes="180x180" href="/assets/apple-touch-icon.png">
<meta name="theme-color" content="#07090f">
<meta property="og:site_name" content="Alpha Blockchain">
<meta property="og:locale" content="en_US">
<meta property="og:image" content="https://alphacoin.network/assets/og.png">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Alpha Blockchain">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image" content="https://alphacoin.network/assets/og.png">
`.trim();

for (const name of fs.readdirSync(dir)) {
  if (!name.endsWith(".html")) continue;
  let html = fs.readFileSync(path.join(dir, name), "utf8");
  html = html.replace(/<link rel="icon"[^>]*>\s*/g, "");
  html = html.replace(/<link rel="apple-touch-icon"[^>]*>\s*/g, "");
  html = html.replace(/<meta property="og:image(?::[^"]*)?"[^>]*>\s*/g, "");
  html = html.replace(/<meta property="og:site_name"[^>]*>\s*/g, "");
  html = html.replace(/<meta property="og:locale"[^>]*>\s*/g, "");
  html = html.replace(/<meta name="twitter:card"[^>]*>\s*/g, "");
  html = html.replace(/<meta name="twitter:image"[^>]*>\s*/g, "");
  html = html.replace(/<meta name="theme-color"[^>]*>\s*/g, "");
  html = html.replace(/assets\/site\.css(?:\?v=\d+)?/g, "assets/site.css?v=5");
  html = html.replace(/https:\/\/alphacoin\.network\/assets\/logo-mark\.svg/g, "https://alphacoin.network/assets/icon-512.png");
  const canon = html.match(/rel="canonical" href="([^"]+)"/);
  if (canon && !/property="og:url"/.test(html)) {
    html = html.replace("</head>", '<meta property="og:url" content="' + canon[1] + '">\n</head>');
  }
  if (!/property="og:type"/.test(html)) {
    html = html.replace("</head>", '<meta property="og:type" content="website">\n</head>');
  }
  html = html.replace("</head>", icons + "\n</head>");
  fs.writeFileSync(path.join(dir, name), html);
  const ok = html.includes("og.png") && html.includes("favicon-32.png") && html.includes('name="description"');
  console.log(name, ok ? "ok" : "MISSING description");
}
