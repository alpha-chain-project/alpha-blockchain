const { Resvg } = require("@resvg/resvg-js");
const fs = require("fs");
const src = fs.readFileSync("D:/test ok/blockchain/website/assets/logo-mark.svg", "utf8");

function render(size, pad, out) {
  const p = Math.round(512 * pad);
  const vb = [-p, -p, 512 + 2 * p, 512 + 2 * p].join(" ");
  let s = src.replace(
    'viewBox="0 0 512 512" width="512" height="512"',
    'width="' + size + '" height="' + size + '" viewBox="' + vb + '"'
  );
  s = s.replace(
    "<defs>",
    '<rect x="' + (-p) + '" y="' + (-p) + '" width="' + (512 + 2 * p) + '" height="' + (512 + 2 * p) + '" fill="#07090f"/><defs>'
  );
  const png = new Resvg(s, { fitTo: { mode: "width", value: size } }).render().asPng();
  fs.writeFileSync(out, png);
  console.log(out, png.length);
}

const root = "D:/test ok/blockchain/mobile";
render(1024, 0.04, root + "/assets/icon.png");
const dens = { mdpi: 48, hdpi: 72, xhdpi: 96, xxhdpi: 144, xxxhdpi: 192 };
const fg = { mdpi: 108, hdpi: 162, xhdpi: 216, xxhdpi: 324, xxxhdpi: 432 };
for (const k of Object.keys(dens)) {
  const dir = root + "/android/app/src/main/res/mipmap-" + k;
  render(dens[k], 0.04, dir + "/ic_launcher.png");
  render(dens[k], 0.04, dir + "/ic_launcher_round.png");
  render(fg[k], 0.2, dir + "/ic_launcher_foreground.png");
}
