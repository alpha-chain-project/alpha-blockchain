"""Render Alpha brand social/OG assets.

Produces self-contained SVG masters under brand/renders/:
  - og-image.svg      1200x630  (link previews / Twitter-Card / OG)
  - social-avatar.svg 800x800   (profile avatar, safe-zone padding)
  - social-banner.svg 1500x500  (profile header / cover)

If cairosvg is importable (Linux CI or a machine with cairo), PNG
exports @1x/@2x/@3x are written alongside. On Windows without cairo
the script still emits the SVG masters and prints the PNG command.

Usage:  python tools/render_brand.py
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BRAND = os.path.join(ROOT, "brand")
OUT = os.path.join(BRAND, "renders")

BG = "#0a0f1e"
BG2 = "#0e1526"
CYAN = "#5ee6ff"
VIOLET = "#7c6cff"
TEXT = "#e8eefc"
MUTED = "#8b96b8"


def inner_svg(path):
    """Return the inner XML of an SVG file (without its root element)."""
    with open(path, encoding="utf-8") as f:
        data = f.read()
    m = re.search(r"<svg[^>]*>(.*)</svg>", data, re.S)
    if not m:
        raise ValueError(f"no svg root in {path}")
    return m.group(1)


def grid_pattern():
    return f"""
  <defs>
    <pattern id="bggrid" width="48" height="48" patternUnits="userSpaceOnUse">
      <path d="M48 0H0V48" fill="none" stroke="#1b2745" stroke-width="1"/>
    </pattern>
    <radialGradient id="bgglow" cx="50%" cy="38%" r="70%">
      <stop offset="0%" stop-color="#16204a" stop-opacity=".9"/>
      <stop offset="100%" stop-color="{BG}" stop-opacity="0"/>
    </radialGradient>
  </defs>"""


def mark_svg(x, y, w, h, scale_defs=""):
    return (f'<svg x="{x}" y="{y}" width="{w}" height="{h}" '
            f'viewBox="0 0 512 512">{inner_svg(os.path.join(BRAND, "logo-mark.svg"))}</svg>')


def lockup_svg(x, y, w, h):
    return (f'<svg x="{x}" y="{y}" width="{w}" height="{h}" '
            f'viewBox="0 0 1200 320">'
            f'{inner_svg(os.path.join(BRAND, "logo-horizontal.svg"))}</svg>')


TEMPLATES = {
    "og-image.svg": (1200, 630, f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 630" width="1200" height="630">
{grid_pattern()}
  <rect width="1200" height="630" fill="{BG}"/>
  <rect width="1200" height="630" fill="url(#bggrid)"/>
  <rect width="1200" height="630" fill="url(#bgglow)"/>
  <rect x="0" y="0" width="1200" height="6" fill="url(#edgegrad)"/>
  <defs><linearGradient id="edgegrad" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0%" stop-color="{CYAN}"/><stop offset="55%" stop-color="{VIOLET}"/>
    <stop offset="100%" stop-color="#b48cff"/></linearGradient></defs>
  {lockup_svg(180, 60, 840, 224)}
  <text x="600" y="430" text-anchor="middle" font-family="Segoe UI, Inter, Arial, sans-serif"
        font-size="44" font-weight="600" fill="{TEXT}" letter-spacing="4">PROOF-OF-STAKE BLOCKCHAIN</text>
  <text x="600" y="490" text-anchor="middle" font-family="Segoe UI, Inter, Arial, sans-serif"
        font-size="26" fill="{MUTED}" letter-spacing="2">FAST &#183; SECURE &#183; DECENTRALIZED</text>
</svg>"""),
    "social-avatar.svg": (800, 800, f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 800" width="800" height="800">
  <defs><radialGradient id="avg" cx="50%" cy="40%" r="75%">
    <stop offset="0%" stop-color="#141d38"/><stop offset="100%" stop-color="{BG}"/></radialGradient></defs>
  <rect width="800" height="800" rx="176" fill="url(#avg)"/>
  {mark_svg(144, 144, 512, 512)}
</svg>"""),
    "social-banner.svg": (1500, 500, f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1500 500" width="1500" height="500">
{grid_pattern()}
  <rect width="1500" height="500" fill="{BG}"/>
  <rect width="1500" height="500" fill="url(#bggrid)"/>
  <rect width="1500" height="500" fill="url(#bgglow)"/>
  <rect x="0" y="498" width="1500" height="2" fill="{CYAN}" opacity=".5"/>
  {mark_svg(60, 60, 380, 380)}
  <text x="500" y="215" font-family="Segoe UI, Inter, Arial, sans-serif"
        font-size="96" font-weight="800" fill="{TEXT}" letter-spacing="6">ALPHA</text>
  <text x="505" y="285" font-family="Segoe UI, Inter, Arial, sans-serif"
        font-size="40" font-weight="500" fill="{MUTED}" letter-spacing="10">BLOCKCHAIN</text>
  <text x="505" y="360" font-family="Segoe UI, Inter, Arial, sans-serif"
        font-size="26" fill="{CYAN}" letter-spacing="3">Proof-of-Stake &#183; 21M ALPHA &#183; ASIC-Resistant</text>
</svg>"""),
}


def export_pngs():
    try:
        import cairosvg  # noqa: F401
    except Exception:
        print("cairosvg/cairo not available — SVG masters only. "
              "On Linux: pip install cairosvg && python tools/render_brand.py")
        return
    for name, (w, h, _) in TEMPLATES.items():
        svg_path = os.path.join(OUT, name)
        stem = os.path.splitext(name)[0]
        for scale in (1, 2, 3):
            png = os.path.join(OUT, f"{stem}@{scale}x.png")
            cairosvg.svg2png(url=svg_path, write_to=png,
                            output_width=w * scale, output_height=h * scale)
            print("wrote", png)


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, (_, _, content) in TEMPLATES.items():
        path = os.path.join(OUT, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        print("wrote", path)
    export_pngs()


if __name__ == "__main__":
    sys.exit(main())
