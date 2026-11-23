# Brand Identity Plan — Alpha Blockchain (NEW — no reuse of old assets)

Mandate: completely original identity. The old gold-coin "W" logo, navy/gold
theme, and Bitcoin-orange accents are retired. Nothing below copies existing
crypto branding or trademarks.

---

## 1. Brand concept

**"Alpha — the finality layer."** Positioning: a secure hybrid PoW+PoS network —
*proof-of-work security + proof-of-stake finality.* The mark should evoke:
security, layered consensus, upward alpha, precision engineering.

### Logo concept (proposal — to be refined with a designer/3D tool)

**Primary mark: "AΛ / Alpha-Prime monogram inside a hexagonal shield-node."**
- A bold, geometric **alpha (α)** whose crossbar extends into a horizontal
  "finality bar" — visually suggesting both the letter and a confirmed/
  finalized block.
- The alpha sits inside a **hexagonal node/lattice** (6 connection nodes =
  distributed network) rendered with subtle 3D extrusion and a soft inner
  glow — premium, technical, secure.
- Two-tone metallic: deep graphite body + electric cyan→violet gradient edge
  light (see palette). Reads at 16px (favicon) and on billboards.
- Motion idea (optional): the hex nodes pulse sequentially = blocks
  finalizing; the alpha "locks" = finality.

**Coin mark (ALPHA coin):** a circular coin whose face carries the alpha
monogram (no letter "A" coin cliché — the α glyph itself), rimmed with a
fine proof-of-work "hash ring" (subtle binary/dot texture), same palette.
Distinct from the chain logo: coin = currency, hex-alpha = network/brand.

### Deliverables (asset list)

Chain logo:
1. Primary 3D render (PNG/GLB preview + high-res PNG/WebP).
2. Flat vector master (`logo.svg`) — clean silhouette, gradient-safe.
3. Minimal icon (hex + alpha only).
4. Monochrome (single-color) version.
5. Light-bg and dark-bg variants.
6. Favicon set (16/32/48/180 apple-touch, ICO, SVG).
7. Social/OG image (1200×630) + avatar crops.

Coin logo:
8. 3D coin render + flat icon + wallet icon + explorer icon.
9. Exchange/listing artwork (square + banner).
10. Transparent + light/dark variants.

Formats: SVG master, PNG @1x/2x/3x, WebP for web, optional GLB for 3D viewers.

## 2. Design tokens (proposal)

| Token | Value (proposal) |
|---|---|
| `--bg-0` | `#07090f` (near-black, cool) |
| `--bg-1` | `#0d1117`-ish graphite |
| `--surface` | `#131a26` glass cards |
| `--ink` | `#e8edf7` primary text |
| `--ink-dim` | `#8b96ab` secondary |
| `--accent` | `#5ee6ff`→`#7c6cff` cyan-violet gradient |
| `--finality` | `#34e0a1` (confirmed/finality green) |
| `--warn` | `#ffb454` · `--danger` `#ff5d6c` |
| Display font | geometric sans ("Sora"/"Space Grotesk") |
| Data font | mono ("JetBrains Mono") |
| Radius | 14–20px cards; 999px pills |
| Motion | subtle 3D parallax, node-pulse, gradient shifts; `prefers-reduced-motion` respected |

*(Palette is a starting proposal — finalize with contrast checks ≥ WCAG AA.)*

## 3. Voice & guidelines (`BRAND_GUIDELINES.md` deliverable)

- Voice: precise, secure, engineering-confident; no hype superlatives.
- Terminology: "finalized" (PoS checkpoints) vs "confirmed" (PoW depth) —
  used consistently and honestly.
- Logo clearspace = 1× mark height; min size 24px digital / 10mm print.
- Don't recolor the gradient, don't outline, don't place on busy imagery.
- Coin vs chain logo usage rules (coin = currency/ticker contexts only).

## 4. Production approach

- Create vector master in SVG (hand-authored or Figma→SVG), then render 3D
  versions via Blender/three.js for premium hero/OG assets.
- All raster assets optimized (WebP/AVIF), sized, lazy-loaded.
- Store masters in `brand/` (source SVG/PSD/BLEND) + web-ready exports in
  `website/assets/brand/`.

## 5. Deliverables checklist

- [ ] `brand/BRAND_GUIDELINES.md`
- [ ] Chain logo: 3D render, SVG master, icon, mono, light/dark, favicon set, OG image
- [ ] Coin logo: 3D render, icon set (wallet/explorer/listing), variants
- [ ] Design tokens (`tokens.css`/`tokens.json`)
- [ ] Component library preview (buttons/cards/status badges)
- [ ] Social avatar/banner set
- [ ] Updated `website/` referencing only new assets

## 6. Open questions

- Do you have a designer/3D artist, or should I produce the SVG masters +
  CSS-3D approximations and flag where a pro render would elevate it?
- Any colors/words to avoid (besides not copying old theme)?
- Coin ticker display: "ALPHA" text inside coin, or pure α glyph?
