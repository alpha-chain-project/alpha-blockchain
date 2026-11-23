# Alpha Blockchain — Brand Guidelines (v1.0, NEW identity)

This identity **replaces** the previous gold-coin theme entirely. Do not reuse
old logo files, colors, or layouts.

## 1. Brand essence

- **Name:** Alpha Blockchain — coin ticker **ALPHA** (α).
- **Positioning:** secure hybrid PoW + PoS network — *proof-of-work security,
  proof-of-stake finality.*
- **Personality:** precise, secure, engineered, premium — never hype.

## 2. Logo system

### Chain logo (network / product brand)
`brand/logo-mark.svg` — hexagonal lattice of 6 nodes (distributed network)
containing an **alpha monogram**: bowl + stem + a crossbar extended right —
the "finality bar."

Rules:
- Clearspace = height of the alpha bowl on all sides.
- Minimum digital size: 24 px; print: 10 mm.
- Use `logo-mark-mono.svg` (currentColor) for single-color contexts —
  stamps, embroidery, fax, low-contrast.
- `logo-horizontal.svg` for headers/docs (wordmark text — outline before
  production use).
- `favicon.svg` for app icons (rounded-square safe area).

### Coin logo (currency)
`brand/coin.svg` — circular coin: gradient rim, reeded edge, proof-of-work
hash-ring dots, alpha monogram face.

Rules:
- Coin = ALPHA the currency (wallets, tickers, listings, payments).
- Chain mark = the network/ecosystem (site header, docs, brand).
- Never use the coin where the network brand is meant, and vice versa.
- Provide transparent + light/dark background variants for listings.

## 3. Color palette

| Token | Hex | Use |
|---|---|---|
| bg-0 | `#07090f` | page background (dark) |
| bg-1 | `#0d1119` | raised background |
| surface | `#131a26` | cards |
| ink | `#e8edf7` | primary text |
| ink-dim | `#8b96ab` | secondary text |
| accent | `#5ee6ff → #7c6cff → #b48cff` | gradient accent, CTAs, active states |
| finality | `#34e0a1` | confirmed/finalized status ONLY |
| warn | `#ffb454` | warnings |
| danger | `#ff5d6c` | errors/destructive |

- Never use Bitcoin orange `#f7931a` or the old gold `#f5c542`.
- Accent gradient direction: top-left → bottom-right.
- Status colors are semantic and never decorative.

## 4. Typography

- **Display:** Space Grotesk / Sora (geometric sans) — headings, wordmark.
- **Body:** Inter / Segoe UI — paragraphs, UI.
- **Data:** JetBrains Mono — hashes, amounts, code, stats.
- Scale: `clamp()` fluid type; body ≥16 px; mono for any on-chain value.

## 5. Components

- Cards: `surface` bg, 1 px `line` border, 18 px radius, subtle top-edge
  accent glow on hover.
- Buttons: pill radius; primary = accent gradient + dark text; ghost =
  1.5 px `line` border.
- Status badges: LIVE (finality green), TESTNET (info blue),
  IN DEVELOPMENT / COMING SOON (ink-dim) — always honest labels.
- Tables on mobile → stacked cards; hashes always truncated `0x1234…abcd`
  with copy button.

## 6. Voice

- Precise and confident; no superlatives ("revolutionary", "moon").
- Say "finalized" for PoS checkpoints, "confirmed" for PoW depth.
- Never claim audits, prices, TPS, or uptime that don't exist.

## 7. Asset inventory (`brand/`)

| File | Use |
|---|---|
| `logo-mark.svg` | primary chain mark (dark surfaces) |
| `logo-mark-mono.svg` | single-color contexts |
| `logo-horizontal.svg` | header lockup |
| `favicon.svg` | favicon/app icon |
| `coin.svg` | ALPHA coin (wallets, listings) |
| `tokens.css` | design tokens (import into site) |

**TODO (production):** 3D renders (Blender/three.js) for hero + OG image;
PNG/WebP exports @1x/2x/3x; outlined wordmark; social avatar/banner set;
exchange listing banner. SVG masters are the source of truth.
