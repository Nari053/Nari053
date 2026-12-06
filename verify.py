#!/usr/bin/env python3
"""
Scripted acceptance checks for the profile build.

Run: python verify.py
- validates every SVG (parse, size, no script/SMIL/external URL)
- checks hero circles + name tspans + embedded portrait
- checks repo cards / stats / chart series against data/github.json
- checks README image references
- screenshots every section and a long-name/long-role variant at t=9s,
  then checks text/image bounds and text overlaps in the DOM
"""
from __future__ import annotations

import base64
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import build

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
SHOTS = ROOT / "screenshots"
TESTS = ROOT / "tests"
NS = "{http://www.w3.org/2000/svg}"
URL_OK = {"http://www.w3.org/2000/svg"}

errors: list[str] = []
notes: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        errors.append(msg)


def parse(path: Path) -> ET.Element:
    try:
        return ET.parse(path).getroot()
    except Exception as exc:
        errors.append(f"{path.name}: XML parse failed: {exc}")
        return ET.Element("svg")


def itertext(el: ET.Element) -> str:
    return "".join(el.itertext())


def node_texts(root: ET.Element) -> list[str]:
    return [itertext(t) for t in root.iter(NS + "text")]


def verify_svgs() -> dict[str, ET.Element]:
    roots: dict[str, ET.Element] = {}
    for path in sorted(ASSETS.glob("*.svg")):
        raw = path.read_text(encoding="utf-8")
        size = path.stat().st_size
        check(size < 2_500_000, f"{path.name}: {size/1024:.0f} KB is over 2.5 MB")
        check(len(raw) > 200, f"{path.name}: suspiciously empty")
        root = parse(path)
        roots[path.name] = root
        if root.tag != NS + "svg":
            errors.append(f"{path.name}: root is not <svg>")
            continue
        check(re.search(r"<title[ >]", raw) is not None, f"{path.name}: missing <title>")
        check(re.search(r"<desc[ >]", raw) is not None, f"{path.name}: missing <desc>")
        title_el = root.find(NS + "title")
        desc_el = root.find(NS + "desc")
        check(title_el is not None and bool((title_el.text or "").strip()),
              f"{path.name}: empty <title>")
        check(desc_el is not None and bool((desc_el.text or "").strip()),
              f"{path.name}: empty <desc>")
        check(root.get("width") == "1000", f"{path.name}: width is {root.get('width')}, expected 1000")
        check(re.search(r"<script\b", raw, re.I) is None, f"{path.name}: contains <script>")
        check(re.search(r"<animate\b|<set\b|<animateTransform\b", raw, re.I) is None,
              f"{path.name}: contains SMIL")
        urls = [u for u in re.findall(r"https?://[^\s\"'<>]+", raw) if u not in URL_OK]
        check(not urls, f"{path.name}: external URL(s) {urls[:3]}")
        hrefs = re.findall(r"(?:href|src)\s*=\s*\"([^\"]+)\"", raw)
        bad_refs = [h for h in hrefs if not (h.startswith("#") or h.startswith("data:image/"))]
        check(not bad_refs, f"{path.name}: non-embedded href {bad_refs[:3]}")
        text = " ".join(node_texts(root))
        check(re.search(r"lorem|placeholder|todo|tbd|your[-_ ]name|example\.com|coming soon", text, re.I) is None,
              f"{path.name}: placeholder-looking text")
    return roots


def verify_data(roots: dict[str, ET.Element], data: dict) -> None:
    hero = roots.get("hero.svg")
    about = roots.get("about.svg")
    stats = roots.get("stats.svg")
    check(hero is not None and about is not None and stats is not None, "missing a main SVG")

    # Hero: 3,000+ intro circles, one tspan per character of the name.
    circles = [c for c in hero.iter(NS + "circle") if "intro-dot" in (c.get("class") or "")]
    check(len(circles) >= 3000, f"hero: only {len(circles)} intro circles")
    notes.append(f"hero intro circles: {len(circles)}")
    name_el = next((t for t in hero.iter(NS + "text") if t.get("id") == "hero-name"), None)
    check(name_el is not None, "hero: #hero-name missing")
    if name_el is not None:
        tspans = list(name_el.iter(NS + "tspan"))
        check(len(tspans) == len(build.PROFILE["name"]),
              f"hero: {len(tspans)} name tspans for {len(build.PROFILE['name'])} characters")
        joined = "".join(itertext(t) for t in tspans).replace("\xa0", " ")
        check(joined == build.PROFILE["name"], f"hero: name tspans read {joined!r}")
        notes.append(f"name characters: {len(tspans)}")
    for ident, expected in (("hero-hi", "HI, I'M"), ("hero-extra", build.PROFILE["extra"]),
                            ("hero-tagline", build.PROFILE["tagline"])):
        el = next((t for t in hero.iter(NS + "text") if t.get("id") == ident), None)
        check(el is not None, f"hero: #{ident} missing")
        if el is not None:
            parts = list(el.iter(NS + "tspan"))
            text = "".join(itertext(t) for t in parts).replace("\xa0", " ")
            check(len(parts) == len(expected),
                  f"hero: {ident} has {len(parts)} tspans for {len(expected)} characters")
            check(text == expected, f"hero: {ident} reads {text!r}")
    role_el = next((t for t in hero.iter(NS + "text") if t.get("id") == "hero-role"), None)
    check(role_el is not None, "hero: #hero-role missing")
    if role_el is not None:
        text = "".join(itertext(t) for t in role_el.iter(NS + "tspan")).replace("\xa0", " ")
        check(re.sub(r"\s+", "", text) == re.sub(r"\s+", "", build.PROFILE["role"]),
              f"hero: role reads {text!r}")
    phrases = [g for g in hero.iter(NS + "g") if "ph" in (g.get("class") or "").split()]
    check(len(phrases) == 3, f"hero: {len(phrases)} phrase groups, expected 3")
    phrase_text = " ".join(node_texts(hero))
    for phrase in build.PROFILE["phrases"]:
        check(phrase in phrase_text, f"hero: phrase missing: {phrase[:50]}")
        check("> " + phrase in phrase_text, f"hero: phrase is not prefixed with '> ': {phrase[:50]}")
    embedded = [i for i in hero.iter(NS + "image")
                if (i.get("href") or "").startswith("data:image/webp;base64,")]
    check(bool(embedded), "hero: portrait WebP is not embedded")
    if embedded:
        payload = embedded[0].get("href").split(",", 1)[1]
        check(len(base64.b64decode(payload)) > 10_000, "hero: embedded portrait looks empty")

    # Portrait assets: real RGBA WebP, and 6,000-9,000 coarse intro dots.
    from PIL import Image
    portrait = Image.open(ASSETS / "portrait.webp")
    check(portrait.mode == "RGBA", f"portrait.webp: mode is {portrait.mode}, expected RGBA")
    check(portrait.width >= 500 and portrait.height >= 700, "portrait.webp: suspiciously small")
    alpha = portrait.getchannel("A")
    check(alpha.getextrema() == (0, 255), f"portrait.webp: alpha range {alpha.getextrema()}")
    face = Image.open(ASSETS / "face.webp")
    check(face.mode == "RGBA", f"face.webp: mode is {face.mode}, expected RGBA")
    intro = json.loads((ROOT / "data/intro_dots.json").read_text(encoding="utf-8"))
    check(6_000 <= len(intro) <= 9_000, f"intro dots: {len(intro)} is outside 6,000-9,000")
    check(all(0.0 <= d["x"] <= 1.0 and 0.0 <= d["y"] <= 1.0 for d in intro),
          "intro dots: coordinate outside the portrait box")
    check(all(d["r"] > 0 for d in intro), "intro dots: non-positive radius")
    notes.append(f"portrait {portrait.width}x{portrait.height} RGBA · face {face.width}x{face.height} · "
                 f"intro dots {len(intro)}")

    # Repo cards against the fetched data.
    cards = [g for g in about.iter(NS + "g") if g.get("data-repo")]
    check(len(cards) == len(data["top_repos"]),
          f"about: {len(cards)} repo cards, expected {len(data['top_repos'])}")
    stars_order = [int(r.get("stargazers_count", 0)) for r in data["top_repos"]]
    check(stars_order == sorted(stars_order, reverse=True),
          f"about: repositories are not most-starred first: {stars_order}")
    check(all(not r.get("fork") for r in data["top_repos"]),
          "about: a forked repository is in the card list")
    profile_repo = f"{data['user']['login']}/{data['user']['login']}".lower()
    check(all((r.get("full_name") or "").lower() != profile_repo for r in data["top_repos"]),
          "about: the profile repository is in the selected work")
    check(all((r.get("full_name") or "").lower() != profile_repo for r in data["repos"]),
          "stats: the profile repository is included in repository stats")
    check(data["tiles"]["repos"] == data["user"]["public_repos"],
          "stats: PUBLIC REPOS tile does not match the API total")
    about_images = [i for i in about.iter(NS + "image")
                    if (i.get("href") or "").startswith("data:image/webp;base64,")]
    check(bool(about_images), "about: headshot WebP is not embedded")
    for expected, card in zip(data["top_repos"], cards):
        e = expected
        checks = {
            "repo": e["name"],
            "stars": str(int(e["stargazers_count"])),
            "forks": str(int(e["forks_count"])),
            "language": e.get("language") or "—",
            "updated": e["updated_pretty"],
        }
        for attr, want in checks.items():
            got = card.get(f"data-{attr}")
            check(got == want, f"about: {e['name']} data-{attr}={got!r}, expected {want!r}")
        card_text = " ".join(node_texts(card))
        check(e["name"] in card_text, f"about: {e['name']} title text missing")
        check(f"Updated {e['updated_pretty']}" in card_text,
              f"about: {e['name']} update date text missing")
        check(bool(e.get("display_description")), f"about: {e['name']} has no description")
        check(card.get("data-description") == e.get("display_description"),
              f"about: {e['name']} description mismatch")

    # Tiles.
    tile_map = {
        "STARS EARNED": data["tiles"]["stars"],
        "FORKS": data["tiles"]["forks"],
        "FOLLOWERS": data["tiles"]["followers"],
        "CONTRIBUTIONS · 1Y": data["tiles"]["contributions"],
        "PUBLIC REPOS": data["tiles"]["repos"],
    }
    tiles = [g for g in stats.iter(NS + "g") if g.get("data-stat")]
    check(len(tiles) == 5, f"stats: {len(tiles)} tiles, expected 5")
    for g in tiles:
        label = (g.get("data-stat") or "").upper()
        check(label in tile_map, f"stats: unknown tile {g.get('data-stat')!r}")
        if label in tile_map:
            check(g.get("data-value") == str(tile_map[label]),
                  f"stats: {label} value {g.get('data-value')} != {tile_map[label]}")
            check(fmt(tile_map[label]) in " ".join(node_texts(g)),
                  f"stats: {label} display number missing")
    notes.append(f"tiles: {tile_map}")

    # Charts.
    daily = [d["count"] for d in data["contributions"]["last30"]]
    cum = [d["count"] for d in data["forks"]["cumulative30"]]
    charts = {g.get("data-chart"): g for g in stats.iter(NS + "g") if g.get("data-chart")}
    check(charts.get("daily") is not None, "stats: daily chart missing")
    check(charts.get("forks") is not None, "stats: forks chart missing")
    if charts.get("daily") is not None:
        got = [int(x) for x in charts["daily"].get("data-values", "").split(",") if x != ""]
        check(got == daily, f"stats: daily series mismatch ({len(got)} vs {len(daily)})")
        check(len(daily) == 30, "stats: daily series is not 30 days")
    if charts.get("forks") is not None:
        got = [int(x) for x in charts["forks"].get("data-values", "").split(",") if x != ""]
        check(got == cum, f"stats: fork series mismatch ({len(got)} vs {len(cum)})")
        check(len(cum) == 30, "stats: fork series is not 30 days")
    draw_paths = [p for p in stats.iter(NS + "path") if "draw" in (p.get("class") or "").split()]
    check(len(draw_paths) == 2, f"stats: {len(draw_paths)} drawing lines, expected 2")
    stats_raw = (ASSETS / "stats.svg").read_text(encoding="utf-8")
    for color in build.CHART:
        check(color in stats_raw, f"stats: chart colour {color} is missing")
    notes.append(f"30-day contributions: {sum(daily)} · cumulative forks: {cum[-1] if cum else '?'}")

    # Donuts.
    donuts = {g.get("data-donut"): g for g in stats.iter(NS + "g") if g.get("data-donut")}
    check(donuts.get("languages") is not None, "stats: language donut missing")
    check(donuts.get("stars") is not None, "stats: star donut missing")
    langs = data["languages"]
    ltop = langs[:2]
    lother = sum(r["bytes"] for r in langs[2:])
    want = [f"{r['name']}:{r['bytes']}" for r in ltop] + ([f"Other:{lother}"] if lother else [])
    if donuts.get("languages") is not None:
        got = donuts["languages"].get("data-slices", "").split("|")
        check(got == want, f"stats: language slices {got} != {want}")
    star_pos = [r for r in data["stars_by_repo"] if r["stars"] > 0]
    star_other = sum(r["stars"] for r in star_pos[2:])
    star_want = [f"{r['name']}:{r['stars']}" for r in star_pos[:2]]
    if star_other:
        star_want.append(f"Other:{star_other}")
    if donuts.get("stars") is not None:
        got = donuts["stars"].get("data-slices", "").split("|")
        check(got == star_want, f"stats: star slices {got} != {star_want}")
        check(sum(int(x.split(":")[1]) for x in got) == data["tiles"]["stars"],
              "stats: star slices do not add up to the STARS tile")

    # No unwrapped external-looking URLs in the SVGs (README badges are separate).
    for name, root in roots.items():
        raw = (ASSETS / name).read_text(encoding="utf-8")
        check("http" not in raw.replace("http://www.w3.org/2000/svg", ""),
              f"{name}: still contains an http URL")
    check(any("refreshed" in t.lower() for t in node_texts(stats)), "stats: refresh date missing")


def fmt(n) -> str:
    return f"{int(n):,}"


def verify_readme() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    check(re.search(r"<script\b|<style\b|javascript:", readme, re.I) is None,
          "README: contains JavaScript or CSS")
    srcs = re.findall(r'src="([^"]+)"', readme)
    local = [s for s in srcs if not s.startswith("http")]
    check(bool(local), "README: no local images")
    for s in local:
        check((ROOT / s).exists(), f"README: missing local image {s}")
    for s in (s for s in srcs if s.startswith("https://img.shields.io/")):
        check("style=for-the-badge" in s, f"README: badge is not for-the-badge: {s}")
    missing_alt = re.findall(r'<img\s+(?![^>]*\balt=)[^>]*>', readme)
    check(not missing_alt, f"README: {len(missing_alt)} image(s) without alt text")
    check('alt=""' not in readme, "README: an image has empty alt text")
    for s in local:
        tag = re.search(r'<img\s+[^>]*src="' + re.escape(s) + r'"[^>]*>', readme)
        check(tag is not None and 'width="100%"' in tag.group(0),
              f"README: {s} is not displayed at width=100%")
    for required in ("assets/hero.svg", "assets/about.svg", "assets/stats.svg",
                     "assets/divider.svg", "assets/header-about.svg",
                     "assets/header-stats.svg", "assets/footer.svg"):
        check(required in local, f"README: {required} is not stacked")
    check("https://github.com/Nari053" in readme, "README: GitHub link missing")
    check("https://www.linkedin.com/in/narendra-kotti/" in readme, "README: LinkedIn link missing")
    check("Narendra Kotti" in readme, "README: name missing")
    notes.append(f"README images: {len(local)} local + {len(srcs)-len(local)} badges")


JS_COMMON = r"""
() => {
  const svg = document.documentElement;
  const vb = svg.viewBox.baseVal;
  const W = vb.width, H = vb.height;
  const issues = [];
  const bbox = el => { try { return el.getBBox(); } catch(e) { return null; } };
  const effOpacity = el => {
    let o = 1, n = el;
    while (n && n.nodeType === 1) {
      try { o *= parseFloat(getComputedStyle(n).opacity || '1'); } catch(e) {}
      n = n.parentNode;
    }
    return o;
  };
  const texts = [...svg.querySelectorAll('text')];
  const boxes = [];
  for (const t of texts) {
    const b = bbox(t);
    if (!b) continue;
    if (b.x < -0.6 || b.y < -0.6 || b.x + b.width > W + 0.6 || b.y + b.height > H + 0.6)
      issues.push('cutoff: ' + (t.id || t.textContent.slice(0,28)) + ' bbox ' +
                  [b.x,b.y,b.width,b.height].map(v=>v.toFixed(1)).join(','));
    if (effOpacity(t) > 0.06 && b.width > 0 && b.height > 0) boxes.push({t, b});
  }
  for (let i=0;i<boxes.length;i++) for (let j=i+1;j<boxes.length;j++) {
    const A=boxes[i].b, B=boxes[j].b;
    const ix = Math.min(A.x+A.width,B.x+B.width)-Math.max(A.x,B.x);
    const iy = Math.min(A.y+A.height,B.y+B.height)-Math.max(A.y,B.y);
    if (ix > 1.5 && iy > 1.5 && ix*iy > 8)
      issues.push('overlap: ' + (boxes[i].t.id||boxes[i].t.textContent.slice(0,20)) + ' / ' +
                  (boxes[j].t.id||boxes[j].t.textContent.slice(0,20)) + ' = ' + (ix*iy).toFixed(1));
  }
  for (const img of svg.querySelectorAll('image')) {
    const b = bbox(img); if (!b) continue;
    if (b.x < -0.6 || b.y < -0.6 || b.x+b.width > W+0.6 || b.y+b.height > H+0.6)
      issues.push('cutoff image');
  }
  return {issues, W, H};
}
"""


JS_HERO = r"""
() => {
  const issues = [];
  const svg = document.documentElement;
  const name = svg.querySelector('#hero-name');
  const role = svg.querySelector('#hero-role');
  const extra = svg.querySelector('#hero-extra');
  const tagline = svg.querySelector('#hero-tagline');
  const use = svg.querySelector('.portrait-in');
  if (!use) return ['hero: portrait <use> missing'];
  const pb = use.getBBox();
  for (const [label, el] of [['name',name],['role',role],['extra',extra],['tagline',tagline]]) {
    if (!el) { issues.push('hero: ' + label + ' missing'); continue; }
    const b = el.getBBox();
    if (b.x + b.width > pb.x - 8)
      issues.push('hero: ' + label + ' reaches the portrait (' + (b.x+b.width).toFixed(1) + ' > ' + (pb.x-8).toFixed(1) + ')');
    if (b.y + b.height > pb.y + pb.height) issues.push('hero: ' + label + ' below portrait');
  }
  if (role) {
    const glyphs = [...role.querySelectorAll('tspan')];
    const xs = new Set(glyphs.map(g => { const b = g.getBBox(); return Math.round(b.x * 10) / 10; }));
    const rb = role.getBBox();
    if (rb.width < 60) issues.push('hero: role is stacked, bbox width ' + rb.width.toFixed(1));
    if (glyphs.length && xs.size < glyphs.length - 2)
      issues.push('hero: role glyphs are not laid out in a line (' + xs.size + ' x-positions for ' + glyphs.length + ' glyphs)');
  }
  const phrases = [...svg.querySelectorAll('.ph')];
  const visible = phrases.filter(p => parseFloat(getComputedStyle(p).opacity || '0') > 0.1);
  if (visible.length !== 1) issues.push('hero: ' + visible.length + ' visible phrase groups at 9s');
  for (const p of visible) {
    const tb = p.getBBox();
    if (tb.x + tb.width > pb.x - 8) issues.push('hero: phrase reaches portrait');
  }
  return issues;
}
"""


def run_page(page, path: Path, kind: str) -> list[str]:
    page.goto(path.as_uri())
    page.wait_for_timeout(250)
    page.evaluate("""() => {
      document.getAnimations().forEach(a => { try { a.pause(); a.currentTime = 9000; } catch(e) {} });
    }""")
    page.wait_for_timeout(150)
    issues = page.evaluate(JS_COMMON)["issues"]
    if kind == "hero":
        issues += page.evaluate(JS_HERO)
    return issues


def verify_screenshots() -> None:
    from playwright.sync_api import sync_playwright

    SHOTS.mkdir(exist_ok=True)
    TESTS.mkdir(exist_ok=True)
    data = json.loads((ROOT / "data" / "github.json").read_text(encoding="utf-8"))
    meta = {
        "portrait_w": json.loads((ROOT / "data/portrait.json").read_text())["portrait_w"],
        "portrait_h": json.loads((ROOT / "data/portrait.json").read_text())["portrait_h"],
        "portrait_b64": base64.b64encode((ASSETS / "portrait.webp").read_bytes()).decode("ascii"),
        "intro": json.loads((ROOT / "data/intro_dots.json").read_text(encoding="utf-8")),
    }
    long_name = "Alexandria-Cassandra Montgomery-Wellington"
    long_role = "Principal Full-Stack Developer, AI Integration & Software Engineering Lead"
    long_extra = "JNTU Narasaraopet School of Engineering"
    name_svg = build.render_hero(data, meta, name=long_name, role=build.PROFILE["role"],
                                 extra=build.PROFILE["extra"], tagline=build.PROFILE["tagline"],
                                 phrases=build.PROFILE["phrases"])
    (TESTS / "hero-long-name.svg").write_text(name_svg, encoding="utf-8")
    role_svg = build.render_hero(data, meta, name=build.PROFILE["name"], role=long_role,
                                 extra=long_extra, tagline=build.PROFILE["tagline"],
                                 phrases=build.PROFILE["phrases"])
    (TESTS / "hero-long-role.svg").write_text(role_svg, encoding="utf-8")

    sections = [
        ("hero", ROOT / "assets/hero.svg", 480),
        ("about", ROOT / "assets/about.svg", 540),
        ("stats", ROOT / "assets/stats.svg", 680),
        ("header-about", ROOT / "assets/header-about.svg", 112),
        ("header-stats", ROOT / "assets/header-stats.svg", 112),
        ("divider", ROOT / "assets/divider.svg", 34),
        ("footer", ROOT / "assets/footer.svg", 166),
        ("hero-long-name", TESTS / "hero-long-name.svg", 480),
        ("hero-long-role", TESTS / "hero-long-role.svg", 480),
    ]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for name, path, h in sections:
            ctx = browser.new_context(viewport={"width": 1000, "height": h}, device_scale_factor=2)
            page = ctx.new_page()
            page.set_default_timeout(120000)
            issues = run_page(page, path, "hero" if name.startswith("hero") else "other")
            shot = SHOTS / f"{name}.png"
            page.screenshot(path=str(shot), timeout=120000)
            for issue in issues:
                errors.append(f"{name}.svg visual: {issue}")
            notes.append(f"screenshot {name}.png · {len(issues)} layout issue(s)")
            ctx.close()
            from PIL import Image, ImageStat
            im = Image.open(shot).convert("L")
            check(im.size == (2000, h * 2), f"{name}.png: size {im.size}, expected (2000, {h*2})")
            stat = ImageStat.Stat(im)
            check(stat.stddev[0] > 8, f"{name}.png: looks blank (stddev {stat.stddev[0]:.1f})")

        # The three phrases must loop forever, one at a time, in order.
        ctx = browser.new_context(viewport={"width": 1000, "height": 480})
        page = ctx.new_page()
        page.goto((ROOT / "assets/hero.svg").as_uri())
        page.wait_for_timeout(250)
        seen = []
        for t in (9000, 12500, 19500, 26000, 33500, 40500):
            page.evaluate("t => document.getAnimations().forEach(a => { try { a.pause(); a.currentTime = t; } catch(e) {} })", t)
            page.wait_for_timeout(60)
            state = page.evaluate("""() => [...document.querySelectorAll('.ph')].map(g => ({
                id: g.id,
                opacity: parseFloat(getComputedStyle(g).opacity || '0'),
                text: g.textContent.replace(/\\s+/g, ' ').trim()
            })).filter(p => p.opacity > 0.5)""")
            check(len(state) == 1, f"hero: {len(state)} phrases visible at {t}ms, expected 1")
            if state:
                seen.append(state[0]["id"])
                expected = "> " + build.PROFILE["phrases"][int(state[0]["id"].split("-")[-1])]
                # wrapped lines are separate <text> nodes, so compare without spaces
                check(re.sub(r"\s+", "", state[0]["text"]) == re.sub(r"\s+", "", expected),
                      f"hero: {state[0]['id']} reads {state[0]['text']!r}, expected {expected!r}")
        check(seen == ["phrase-0", "phrase-1", "phrase-2"] * 2,
              f"hero: phrase loop order is {seen}")
        notes.append(f"phrase loop: {' → '.join(seen)}")
        ctx.close()
        browser.close()

    # Long variants must contain exactly the long name in tspans, one per character.
    for fixture, expected in (("hero-long-name", long_name), ("hero-long-role", build.PROFILE["name"])):
        root = ET.parse(TESTS / f"{fixture}.svg").getroot()
        name_el = next((t for t in root.iter(NS + "text") if t.get("id") == "hero-name"), None)
        if name_el is None:
            errors.append(f"{fixture}: #hero-name missing")
        else:
            tspans = list(name_el.iter(NS + "tspan"))
            check(len(tspans) == len(expected), f"{fixture}: wrong tspan count")
            check("".join(itertext(t) for t in tspans).replace("\xa0", " ") == expected,
                  f"{fixture}: name text mismatch")
    # The long-role fixture must keep its long role text inside the hero.
    role_root = ET.parse(TESTS / "hero-long-role.svg").getroot()
    role_el = next((t for t in role_root.iter(NS + "text") if t.get("id") == "hero-role"), None)
    check(role_el is not None, "hero-long-role: #hero-role missing")
    if role_el is not None:
        joined = "".join(itertext(t) for t in role_el.iter(NS + "tspan"))
        # Wrapped lines drop the boundary space, so compare without whitespace.
        check(re.sub(r"\s+", "", joined) == re.sub(r"\s+", "", long_role),
              "hero-long-role: role text mismatch")


def main() -> int:
    if not CACHE_OK():
        return 1
    data = json.loads((ROOT / "data" / "github.json").read_text(encoding="utf-8"))
    roots = verify_svgs()
    verify_data(roots, data)
    verify_readme()
    try:
        verify_screenshots()
    except Exception as exc:
        errors.append(f"screenshot pass failed: {exc}")

    print("\n".join("· " + n for n in notes))
    if errors:
        print("\nFAILED:")
        for e in errors:
            print("  ✗", e)
        return 1
    print("\nALL CHECKS PASSED")
    return 0


def CACHE_OK() -> bool:
    if not (ROOT / "data" / "github.json").exists():
        print("data/github.json missing; run build.py first")
        return False
    return True


if __name__ == "__main__":
    raise SystemExit(main())
