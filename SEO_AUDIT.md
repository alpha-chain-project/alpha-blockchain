# SEO Audit — Alpha Blockchain Website

Date: 2026-11-24 · Scope: `website/` static site served by `alphaweb.py`

## Implemented

| Requirement | Status | Where |
|---|---|---|
| Unique `<title>` per page | ✅ | all 22 pages |
| Meta descriptions | ✅ | all pages, unique text |
| Canonical URLs | ✅ | `<link rel="canonical">` on every page |
| Viewport meta | ✅ | `width=device-width, initial-scale=1.0` everywhere |
| Open Graph / Twitter cards | ⚠️ partial | og:title/description on key pages; image assets pending (brand PNG exports) |
| XML sitemap | ✅ | `website/sitemap.xml` — 22 URLs |
| robots.txt | ✅ | allows all, disallows `/api/` |
| Semantic HTML | ✅ | `<main>`, `<section>`, `<nav>`, `<table>` |
| Heading hierarchy | ✅ | single h1-equivalent h2 per page, logical order |
| Image alt text | ✅ | all `<img>` have alt |
| Internal linking | ✅ | shared nav + contextual links |
| SSR/static content | ✅ | fully static HTML — indexable without JS |
| No fabricated claims | ✅ | live stats only via `/api/*`; Coming Soon labels |

## Gaps / next steps

1. **OG image** — need a 1200×630 brand PNG (blocked on raster export of
   `brand/logo-horizontal.svg`).
2. **Structured data** — add `Organization` + `WebSite` JSON-LD to index;
   `Article` schema when news posts exist.
3. **Breadcrumbs** — currently nav-only; add BreadcrumbList markup on
   deep pages (api, whitepaper, tokens).
4. **Analytics** — privacy-conscious option (e.g. self-hosted Plausible)
   pending domain decision.
5. **Search Console** — verification meta tag ready to add once domain
   is chosen; canonical host not yet final (currently relative `/path`).
6. **hreflang** — English only for now.
7. **Performance** — CSS/JS are single small files; add `loading="lazy"`
   to below-fold images when raster art lands; font is system stack
   (no webfont payload — already fast).
8. **Testnet staging** — when a testnet domain exists, add
   `X-Robots-Tag: noindex` on non-production deploys.

## Verdict

Indexable, honest, fast baseline is in place. Remaining items are
asset/domain-dependent, not code-blocked.
