# Website Redesign Plan — Alpha Blockchain

Mandate: **complete redesign.** No reuse of the old theme, layout, color
scheme, or logo. The current site (dark navy + gold, "3D coin" CSS hero,
Bitcoin-orange accent `#f7931a`) is replaced wholesale. Only *content* and the
`/api/*` data layer are reused where technically accurate.

Current site: `website/` — 15 static HTML pages + `style.css` + `app.js` +
SVG assets + service worker, served by `alphaweb.py` (static + `/api/*`
proxy to node RPC, per-route rate limits). Pages today: index, api, app,
ausd, explorer, guide, mine, referral, roadmap, stake, support, tokens,
wallet, whitepaper.

---

## 1. Technical approach (decision needed — see questions at end)

| Option | Pros | Cons |
|---|---|---|
| **A. Static site + build step** (recommended) | SEO-perfect (pre-rendered HTML), fast, cheap, fits `alphaweb.py` static serving; can add SSG later | Slightly more tooling |
| B. Keep hand-written HTML, new CSS/JS | Zero build deps | 15+ pages of duplicated markup — hard to keep consistent |
| C. SPA (React/Vite) | Rich interactivity | SEO requires SSR/prerender; heavier |

**Recommendation:** Option A — a small static site with a shared template
partials approach (e.g., 11ty/Astro or a lightweight build script emitting
static HTML), deployed as static files behind `alphaweb.py` (or nginx). All
pages pre-rendered → SEO-friendly without JS. Progressive-enhancement JS for
live stats/explorer tables.

## 2. New information architecture (required pages)

Map old → new:

| New page | Route | Content source |
|---|---|---|
| Home | `/` | New hero (3D logo), live stats from `/api/stats`, latest blocks/txs, products, CTAs |
| Technology | `/technology` | Consensus overview (PoW+PoS), honest status labels |
| Architecture | `/architecture` | L0–L4 diagram (from TARGET_ARCHITECTURE) |
| ALPHA Coin | `/alpha` | Supply, emission, addresses, explorer links |
| Tokenomics | `/tokenomics` | Emission schedule table (from real params), vesting/reserve disclosure |
| Mining | `/mining` | Guides, getwork/stratum docs, pool info, "Coming soon" where true |
| Validators | `/validators` | PoS docs — **label "In development" until L2 ships** |
| Explorer | `/explorer` | Blocks/txs/addresses — reuse `/api/*` |
| Wallet | `/wallet` | Download links + docs; web wallet only if hardened |
| DEX | `/dex` | AMM/orderbook docs + live pools when real |
| Ecosystem | `/ecosystem` | Product grid with honest status badges |
| Developers | `/developers` | RPC/REST docs, SDK, testnet faucet |
| API docs | `/api` | Generated from real endpoints |
| Whitepaper | `/whitepaper` | Updated (new economics, hybrid consensus, 21M) |
| Roadmap | `/roadmap` | Phases 1–15 from DEVELOPMENT_ROADMAP |
| Security | `/security` | Threat models, audit status (honest: "pre-audit"), disclosure policy |
| Downloads | `/downloads` | Signed binaries (existing release flow) |
| News | `/news` | Article list w/ schema.org Article markup |
| About | `/about` | Team/mission — user to supply content |
| Community | `/community` | Telegram/Discord/Reddit links |
| Contact | `/contact` | Support form (existing `/api/support`) |

Old pages `ausd.html`, `referral.html`, `stake.html`, `app.html`, `guide.html`,
`t.js`, `bip39.js` → removed or folded (AUSD postponed, referral removed,
stake → validators page when L2 exists, guide → developers/docs).

## 3. Design system (new — from BRAND_IDENTITY_PLAN.md)

- New palette (not navy+gold, not Bitcoin orange): proposal — deep-space
  indigo/graphite base, electric cyan→violet gradient accent, "finality
  green" for confirmed states. Final palette set in branding phase.
- Typography: a distinctive geometric sans for display + mono for data
  (e.g., "Space Grotesk"/"Sora" + "JetBrains Mono" — subject to license).
- 3D logo assets drive hero, favicon, OG image, loading states.
- Components: glass cards, gradient borders, animated network/chain visuals,
  live-data widgets with skeleton loaders and "node offline" fallbacks.

## 4. Responsive + accessibility (mandatory)

- `<meta name="viewport" content="width=device-width, initial-scale=1.0">`
  on every page; mobile-first CSS; fluid `clamp()` type; CSS grid/flex;
  responsive tables → card lists on mobile; touch targets ≥44px.
- Test at 360/390/768/1024/1440/2560px widths — real rendering checks, not
  just CSS claims. Use browser preview tooling during build.
- Keyboard nav, focus states, ARIA labels, color-contrast ≥ WCAG AA,
  `prefers-reduced-motion` support, semantic HTML (`header/nav/main/article`).

## 5. SEO (mandatory)

- Unique `<title>` + meta description per page; canonical URLs on the real
  domain (not the raw IP); Open Graph + Twitter cards with new logo;
  JSON-LD: Organization, WebSite (+SearchAction), breadcrumb, Article for
  news, TechArticle for whitepaper/papers.
- `sitemap.xml` (all indexable pages, `<lastmod>`), `robots.txt` (disallow
  staging/testnet paths), clean URLs via `alphaweb.py` rewrites or static
  `*.html`→clean mapping.
- SSR/static HTML for all content; JS only for live widgets → content
  crawlable without JS.
- `noindex` on testnet/staging subdomains; Search Console verification file
  ready; privacy-conscious analytics (e.g., self-hosted/Umami or none by
  default).
- Deliverables: `SEO_AUDIT.md`, `SEO_METADATA_MAP.md`, `SITEMAP.xml`,
  `robots.txt`.

## 6. Data honesty rules (hard requirement)

- Every statistic on the site comes from `/api/stats` (or labeled "unavailable").
- Features not live get badges: **LIVE / TESTNET / IN DEVELOPMENT / COMING SOON**.
- No fabricated prices, TPS, hashrate, user counts, audit badges, or
  "milestone" claims. AUSD/referral pages removed → no dead claims.
- "Core network LIVE" only while a synced public node actually serves data.

## 7. Performance

- Static assets: minified CSS/JS, hashed filenames, `Cache-Control` for
  immutable assets, lazy-loaded images, `<picture>`/AVIF+WebP for the 3D
  renders, font `display=swap`, defer non-critical JS.
- Target: fast LCP on mid-tier mobile; measure with Lighthouse during build.

## 8. Phasing

1. Design tokens + components (after BRAND_IDENTITY_PLAN approved).
2. Logo/3D assets → wire into header/hero/OG/favicon.
3. Build new templates page-by-page, wire `/api/*`.
4. SEO pass + sitemap/robots + metadata map.
5. Responsive + a11y audit at required widths.
6. Replace `website/` wholesale; update `alphaweb.py` static root if needed.
7. `WEBSITE_SECURITY_REPORT.md` after launch-readiness review.

## 9. Open questions for you

- Domain name for canonical URLs / SSL (currently raw IP `68.178.163.58`)?
- Preferred stack constraint: pure static (no build) vs. static-site generator?
- Who supplies About/News/Contact content and the Telegram/Discord links?
- Should the web wallet remain (hardened) or be replaced by download-only?
