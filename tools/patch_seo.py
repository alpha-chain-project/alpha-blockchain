import html
import json
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1] / "website"
OLD_IMG = 'content="/assets/logo-mark.svg"'
NEW_IMG = 'content="https://alphacoin.network/assets/logo-mark.svg"'
BASE = "https://alphacoin.network/"

for p in sorted(root.glob("*.html")):
    text = p.read_text(encoding="utf-8").replace(OLD_IMG, NEW_IMG)
    m = re.search(r"<title>(.*?)</title>", text, re.I | re.S)
    title = re.sub(r"\s+", " ", m.group(1)).strip() if m else "Alpha Blockchain"
    dm = re.search(r'<meta name="description" content="(.*?)"', text, re.I | re.S)
    desc = dm.group(1) if dm else title
    text = re.sub(
        r'<link rel="canonical" href="/(.*?)"',
        lambda mm: '<link rel="canonical" href="%s%s"' % (BASE, mm.group(1)),
        text,
        count=1,
    )
    canon = BASE if p.name == "index.html" else BASE + p.name
    if p.name == "index.html":
        text = text.replace(
            'href="%sindex.html"' % BASE,
            'href="%s"' % (BASE.rstrip("/") + "/"),
        )
    extras = []
    if 'rel="canonical"' not in text:
        extras.append(
            '<link rel="canonical" href="%s">' % html.escape(canon, quote=True)
        )
    if 'property="og:title"' not in text:
        extras.append(
            '<meta property="og:title" content="%s">'
            % html.escape(title, quote=True)
        )
    if 'property="og:description"' not in text:
        extras.append(
            '<meta property="og:description" content="%s">'
            % html.escape(desc, quote=True)
        )
    if 'property="og:url"' not in text:
        extras.append(
            '<meta property="og:url" content="%s">' % html.escape(canon, quote=True)
        )
    if 'property="og:image"' not in text:
        extras.append(
            '<meta property="og:image" content="%sassets/logo-mark.svg">' % BASE
        )
    if 'property="og:type"' not in text:
        extras.append('<meta property="og:type" content="website">')
    if 'name="twitter:card"' not in text:
        extras.append('<meta name="twitter:card" content="summary">')
    if 'name="twitter:title"' not in text:
        extras.append(
            '<meta name="twitter:title" content="%s">'
            % html.escape(title, quote=True)
        )
    if 'name="twitter:description"' not in text:
        extras.append(
            '<meta name="twitter:description" content="%s">'
            % html.escape(desc, quote=True)
        )
    if 'name="robots"' not in text:
        extras.append('<meta name="robots" content="index, follow">')
    if 'name="theme-color"' not in text:
        extras.append('<meta name="theme-color" content="#07090f">')
    text = text.replace(
        "width=device-width, initial-scale=1.0",
        "width=device-width, initial-scale=1, viewport-fit=cover",
    )
    text = text.replace(
        'width=device-width, initial-scale=1"',
        'width=device-width, initial-scale=1, viewport-fit=cover"',
    )
    if extras:
        text = text.replace("</head>", "\n".join(extras) + "\n</head>", 1)
    if not re.search(r"<h1[\s>]", text, re.I):
        text = re.sub(r"<h2", "<h1", text, count=1)
        text = re.sub(r"</h2>", "</h1>", text, count=1)
    if "WebPage" not in text:
        ld = (
            '<script type="application/ld+json">'
            + json.dumps(
                {
                    "@context": "https://schema.org",
                    "@type": "WebPage",
                    "name": title,
                    "url": canon,
                    "description": html.unescape(desc),
                    "inLanguage": "en",
                    "isPartOf": {
                        "@type": "WebSite",
                        "name": "Alpha Blockchain",
                        "url": BASE,
                    },
                },
                ensure_ascii=False,
            )
            + "</script>\n"
        )
        text = text.replace("</head>", ld + "</head>", 1)
    p.write_text(text, encoding="utf-8", newline="\n")
    print(p.name, "ok")
