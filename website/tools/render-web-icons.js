const { Resvg } = require("D:/test ok/blockchain/mobile/node_modules/@resvg/resvg-js");
const fs = require("fs");

const root = "D:/test ok/blockchain/website";
const logo = fs.readFileSync(root + "/assets/logo-mark.svg", "utf8");

function logoSvg(size, pad) {
  const p = Math.round(512 * pad);
  const lift = 72;
  const x0 = -p;
  const y0 = -p + lift;
  const side = 512 + 2 * p;
  let s = logo.replace(
    'viewBox="0 0 512 512" width="512" height="512"',
    'width="' + size + '" height="' + size + '" viewBox="' + [x0, y0, side, side].join(" ") + '"'
  );
  s = s.replace(
    "<defs>",
    '<rect x="' + x0 + '" y="' + y0 + '" width="' + side + '" height="' + side + '" fill="#07090f"/><defs>'
  );
  return s;
}

function png(svg, size, out) {
  const buf = new Resvg(svg, { fitTo: { mode: "width", value: size } }).render().asPng();
  fs.writeFileSync(out, buf);
  console.log(out, buf.length);
  return buf;
}

const p32 = png(logoSvg(32, 0.08), 32, root + "/assets/favicon-32.png");
png(logoSvg(180, 0.12), 180, root + "/assets/apple-touch-icon.png");
png(logoSvg(192, 0.1), 192, root + "/assets/favicon-192.png");
png(logoSvg(512, 0.08), 512, root + "/assets/icon-512.png");

const inner = logo.replace(/^[\s\S]*?<svg[^>]*>/, "").replace(/<\/svg>\s*$/, "");
const og = `<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <rect width="1200" height="630" fill="#07090f"/>
  <circle cx="600" cy="250" r="240" fill="#5ee6ff" opacity="0.08"/>
  <g transform="translate(430,28) scale(0.66)">${inner}</g>
  <text x="600" y="520" text-anchor="middle" fill="#e8edf7" font-size="52" font-family="Segoe UI, sans-serif" font-weight="700">Alpha Blockchain</text>
  <text x="600" y="572" text-anchor="middle" fill="#5ee6ff" font-size="26" font-family="Segoe UI, sans-serif">alphacoin.network</text>
</svg>`;
png(og, 1200, root + "/assets/og.png");

function ico(pngBuf) {
  const header = Buffer.alloc(22);
  header.writeUInt16LE(0, 0);
  header.writeUInt16LE(1, 2);
  header.writeUInt16LE(1, 4);
  header.writeUInt8(32, 6);
  header.writeUInt8(32, 7);
  header.writeUInt16LE(1, 10);
  header.writeUInt16LE(32, 12);
  header.writeUInt32LE(pngBuf.length, 14);
  header.writeUInt32LE(22, 18);
  return Buffer.concat([header, pngBuf]);
}
fs.writeFileSync(root + "/favicon.ico", ico(p32));
console.log("favicon.ico", p32.length + 22);
