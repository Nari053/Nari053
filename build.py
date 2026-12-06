#!/usr/bin/env python3
"""
Build Narendra Kotti's animated GitHub profile README.

Run:  python build.py
Everything below is regenerated from the dot assets (or me.jpg, when present),
the public GitHub API and the public contribution calendar. No external assets
are referenced by the SVGs.
"""
from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
DATA_DIR = ROOT / "data"
ME = ROOT / "me.jpg"
CACHE = DATA_DIR / "github.json"

PROFILE = {
    "name": "Narendra Kotti",
    "username": "Nari053",
    "role": "Full-Stack Developer, AI integration, Software Engineer",
    "extra": "JNTU Narasaraopet",
    "phrases": [
        "Leveraging modern web technologies to reimagine STEM education.",
        "Software Engineer passionate about creating interactive, AI-powered learning experiences.",
        "Engineer with expertise in React, Python, TypeScript.",
    ],
    "tagline": "Code. Innovate. Educate.",
    "links": [
        ("GitHub", "https://github.com/Nari053"),
        ("LinkedIn", "https://www.linkedin.com/in/narendra-kotti/"),
    ],
}

# Palette
INK = "#030812"
DEEP = "#041426"
BLUE = "#3b82f6"
CYAN = "#22d3ee"
ICE = "#a5f3fc"
TEXT = "#e8f7ff"
MUTED = "#7f9fb5"
PALE = "#c7ecf8"
# Okabe-Ito colour-blind-safe trio
CHART = ["#56B4E9", "#E69F00", "#009E73"]

FONT_STACK = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif"
FONT_CANDIDATES = [
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
]
FONT_BOLD_CANDIDATES = [
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]

_font_cache: dict[tuple[int, bool], ImageFont.FreeTypeFont] = {}


def _font_path(bold: bool) -> str | None:
    for p in FONT_BOLD_CANDIDATES if bold else FONT_CANDIDATES:
        if Path(p).exists():
            return p
    return None


def measure(text: str, size: float, bold: bool = False) -> float:
    key = (int(round(size * 4)), bold)
    f = _font_cache.get(key)
    if f is None:
        path = _font_path(bold)
        if path:
            f = ImageFont.truetype(path, max(4, int(round(size * 4))))
        else:
            f = ImageFont.load_default()
        _font_cache[key] = f
    if not text:
        return 0.0
    return f.getlength(text) / 4.0


def fit_size(text: str, size: float, max_w: float, bold: bool = False, floor: float = 11) -> float:
    while size > floor and measure(text, size, bold) > max_w:
        size -= 0.5
    return size


def text_length_attr(text: str, size: float, max_w: float, bold: bool = False) -> str:
    if measure(text, size, bold) > max_w + 0.5:
        return f' textLength="{max_w:.1f}" lengthAdjust="spacingAndGlyphs"'
    return ""


def wrap_text(text: str, size: float, max_w: float, bold: bool = False, max_lines: int = 2) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        trial = word if not cur else cur + " " + word
        if measure(trial, size, bold) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and measure(last + "\u2026", size, bold) > max_w:
            last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
        lines[-1] = (last.rstrip() + "\u2026") if last else "\u2026"
    return lines


def fit_wrapped(text: str, size: float, max_w: float, bold: bool = False,
                max_lines: int = 2, floor: float = 11) -> tuple[float, list[str]]:
    s = size
    while s > floor:
        lines = wrap_text(text, s, max_w, bold, max_lines=max_lines)
        if len(lines) <= max_lines and all(measure(l, s, bold) <= max_w for l in lines):
            return s, lines
        s -= 0.5
    return s, wrap_text(text, s, max_w, bold, max_lines=max_lines)


def esc(value) -> str:
    return html.escape(str(value), quote=True)


def fmt(n: int | float) -> str:
    return f"{int(n):,}"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# GitHub data
# ---------------------------------------------------------------------------

def _token() -> str | None:
    for key in ("GITHUB_TOKEN", "GH_TOKEN"):
        if os.environ.get(key):
            return os.environ[key].strip()
    try:
        out = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=8)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except Exception:
        pass
    return None


TOKEN = _token()


def api_headers() -> dict:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Nari053-profile-readme-builder",
    }
    if TOKEN:
        h["Authorization"] = f"Bearer {TOKEN}"
    return h


def api_get(url: str, raw: bool = False):
    last = None
    for attempt in range(3):
        try:
            headers = api_headers()
            if raw:
                headers["Accept"] = "application/vnd.github.raw"
            r = requests.get(url, headers=headers, timeout=30)
            if r.status_code == 403 and "rate limit" in r.text.lower():
                time.sleep(2 + attempt * 3)
                continue
            r.raise_for_status()
            return r.text if raw else r.json()
        except Exception as exc:  # keep the last error for the message
            last = exc
            time.sleep(1.5 + attempt)
    raise RuntimeError(f"GitHub request failed: {url}: {last}")


def parse_contributions_html(text: str) -> dict[str, int]:
    """Read the public contribution calendar.  Counts come from its tooltips."""
    ids = re.findall(r'<td[^>]*\bdata-date="([^"]+)"[^>]*\bid="([^"]+)"', text)
    if not ids:
        ids = re.findall(r'<td[^>]*\bid="([^"]+)"[^>]*\bdata-date="([^"]+)"', text)
        ids = [(d, i) for i, d in ids]
    tips = dict(re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>(.*?)</tool-tip>', text, re.S))
    out: dict[str, int] = {}
    for day, ident in ids:
        msg = tips.get(ident, "")
        m = re.search(r'(\d[\d,]*)\s+contribution', msg, re.I)
        out[day] = int(m.group(1).replace(",", "")) if m else 0
    return out


def fetch_contributions() -> tuple[int, dict[str, int]]:
    """Return (last-year total, {date: count}). GraphQL first, public HTML fallback."""
    today = now_utc().date()
    start = today - timedelta(days=364)
    if TOKEN:
        query = """
        query($login:String!, $from:DateTime!, $to:DateTime!) {
          user(login:$login) {
            contributionsCollection(from:$from, to:$to) {
              contributionCalendar {
                totalContributions
                weeks { contributionDays { date contributionCount } }
              }
            }
          }
        }"""
        try:
            r = requests.post(
                "https://api.github.com/graphql",
                headers=api_headers(),
                json={"query": query, "variables": {
                    "login": PROFILE["username"],
                    "from": start.isoformat() + "T00:00:00Z",
                    "to": today.isoformat() + "T23:59:59Z",
                }},
                timeout=30,
            )
            r.raise_for_status()
            payload = r.json()
            if payload.get("errors"):
                raise RuntimeError(str(payload["errors"])[:200])
            cal = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]
            days = {}
            for week in cal["weeks"]:
                for d in week["contributionDays"]:
                    days[d["date"]] = int(d["contributionCount"])
            return int(cal["totalContributions"]), days
        except Exception as exc:
            print(f"  GraphQL contributions unavailable ({exc}); using public calendar")
    r = requests.get(
        f"https://github.com/users/{PROFILE['username']}/contributions",
        headers={"User-Agent": "Mozilla/5.0 (profile-readme-builder)"},
        timeout=30,
    )
    r.raise_for_status()
    return sum(parse_contributions_html(r.text).values()), parse_contributions_html(r.text)


def fetch_forks(login: str, repo: str, total: int) -> list[str]:
    dates: list[str] = []
    page = 1
    while page <= 3:
        rows = api_get(f"https://api.github.com/repos/{login}/{repo}/forks?per_page=100&page={page}&sort=newest")
        if not isinstance(rows, list):
            break
        dates.extend(r.get("created_at", "") for r in rows)
        if len(rows) < 100 or len(dates) >= total:
            break
        page += 1
    return [d for d in dates if d]


def describe_repo(repo: dict) -> str:
    """Use the API description, else read the README/repo files and write one line."""
    desc = (repo.get("description") or "").strip()
    if desc:
        desc = re.sub(r"\s+", " ", desc)
        # Keep a clean single sentence where the description provides one.
        head = re.split(r"\s+(?:Objective|Guidelines)\s*:", desc, flags=re.I)[0].strip()
        if len(head) < 18:
            head = desc
        if len(head) > 104:
            cut = head[:101].rsplit(" ", 1)[0]
            head = cut.rstrip(" ,.;:-") + "\u2026"
        return head

    login = PROFILE["username"]
    name = repo["name"]
    readme = ""
    try:
        readme = api_get(f"https://api.github.com/repos/{login}/{name}/readme", raw=True)
    except Exception:
        pass
    # First real sentence after the title.
    text = re.sub(r"```.*?```", " ", readme, flags=re.S)
    text = re.sub(r"[#>*_`\[\]()!-]+", " ", text)
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text).strip())
    for s in sentences:
        s = s.strip()
        if len(s) > 24 and name.lower().replace("-", " ") not in s.lower():
            return s[:104].rstrip() + ("\u2026" if len(s) > 104 else "")

    try:
        tree = api_get(f"https://api.github.com/repos/{login}/{name}/git/trees/HEAD?recursive=1")
        files = {t["path"] for t in tree.get("tree", [])}
    except Exception:
        files = set()
    pkg = {}
    if "package.json" in files:
        try:
            pkg = json.loads(api_get(f"https://api.github.com/repos/{login}/{name}/contents/package.json", raw=True))
        except Exception:
            pkg = {}
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    if pkg.get("description"):
        return str(pkg["description"]).strip()
    if "ws" in deps or "socket.io" in deps or "websocket" in readme.lower():
        return "Multi-room real-time chat powered by a Node.js WebSocket server."
    if {"about.html", "projects.html", "contact.html"} & files:
        return "Personal portfolio with about, project and contact pages, built in HTML, CSS and JavaScript."
    if "server.js" in files:
        return "Node.js web application with a browser front end and a small server."
    lang = repo.get("language") or "code"
    return f"{lang} project exploring {name.replace('-', ' ')}."


def fetch_github() -> dict:
    login = PROFILE["username"]
    print(f"Fetching GitHub data for {login} ...")
    user = api_get(f"https://api.github.com/users/{login}")
    repos: list[dict] = []
    page = 1
    while True:
        rows = api_get(f"https://api.github.com/users/{login}/repos?per_page=100&page={page}&sort=updated")
        if not isinstance(rows, list) or not rows:
            break
        repos.extend(rows)
        if len(rows) < 100:
            break
        page += 1
    repos = [r for r in repos if not r.get("fork") and not r.get("private")]

    for r in repos:
        try:
            r["languages"] = api_get(r["languages_url"])
        except Exception:
            r["languages"] = {r["language"]: 1} if r.get("language") else {}
        r["display_description"] = describe_repo(r)
        r["updated_pretty"] = datetime.strptime(
            r["updated_at"], "%Y-%m-%dT%H:%M:%SZ").strftime("%b %d, %Y").replace(" 0", " ")

    repos.sort(key=lambda r: (-int(r.get("stargazers_count", 0)),
                              -datetime.strptime(r["updated_at"], "%Y-%m-%dT%H:%M:%SZ").timestamp(),
                              r["name"].lower()))
    top = repos[:4]

    total, days = fetch_contributions()
    today = now_utc().date()
    last30 = []
    for i in range(29, -1, -1):
        d = today - timedelta(days=i)
        last30.append({"date": d.isoformat(), "count": int(days.get(d.isoformat(), 0))})

    # Cumulative forks over the last 30 days, from real fork creation dates.
    fork_dates: list[str] = []
    for r in repos:
        try:
            fork_dates.extend(fetch_forks(login, r["name"], int(r.get("forks_count", 0))))
        except Exception:
            pass
    total_forks = sum(int(r.get("forks_count", 0)) for r in repos)
    window_start = today - timedelta(days=29)
    in_window = sum(1 for d in fork_dates if d[:10] >= window_start.isoformat())
    baseline = max(0, total_forks - in_window)
    cumulative = []
    for i in range(30):
        d = window_start + timedelta(days=i)
        cumulative.append({
            "date": d.isoformat(),
            "count": baseline + sum(1 for f in fork_dates if f[:10] <= d.isoformat()),
        })

    languages: dict[str, int] = {}
    for r in repos:
        for lang, n in (r.get("languages") or {}).items():
            languages[lang] = languages.get(lang, 0) + int(n)
    total_lang = sum(languages.values()) or 1
    lang_rows = [{"name": k, "bytes": v, "pct": v / total_lang * 100}
                 for k, v in sorted(languages.items(), key=lambda kv: -kv[1])]

    star_rows = [{"name": r["name"], "stars": int(r.get("stargazers_count", 0)),
                  "url": r["html_url"]} for r in repos]
    star_total = sum(s["stars"] for s in star_rows)

    data = {
        "fetched_at": now_utc().isoformat(timespec="seconds"),
        "source": "GitHub GraphQL" if TOKEN else "GitHub public REST + contribution calendar",
        "user": {
            "login": user["login"],
            "name": user.get("name") or PROFILE["name"],
            "followers": int(user.get("followers", 0)),
            "public_repos": int(user.get("public_repos", len(repos))),
            "html_url": user["html_url"],
            "avatar_url": user.get("avatar_url"),
        },
        "repos": repos,
        "top_repos": top,
        "contributions": {"total": total, "days": days, "last30": last30},
        "forks": {"total": total_forks, "cumulative30": cumulative, "dates": fork_dates},
        "languages": lang_rows,
        "stars_by_repo": star_rows,
        "tiles": {
            "stars": sum(int(r.get("stargazers_count", 0)) for r in repos),
            "forks": total_forks,
            "followers": int(user.get("followers", 0)),
            "contributions": total,
            "repos": len(repos),
        },
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def normalize_data(data: dict) -> dict:
    """Keep the profile repository itself out of the work and language stats."""
    login = (data.get("user") or {}).get("login") or PROFILE["username"]
    profile_repo = f"{login}/{login}".lower()
    repos = [r for r in (data.get("repos") or [])
             if (r.get("full_name") or "").lower() != profile_repo]
    data["repos"] = repos
    ordered = sorted(repos, key=lambda r: (
        -int(r.get("stargazers_count", 0)),
        -datetime.strptime(r["updated_at"], "%Y-%m-%dT%H:%M:%SZ").timestamp(),
        r["name"].lower()))
    data["top_repos"] = ordered[:4]

    languages: dict[str, int] = {}
    for r in repos:
        for lang, n in (r.get("languages") or {}).items():
            languages[lang] = languages.get(lang, 0) + int(n)
    if languages:
        total_lang = sum(languages.values()) or 1
        data["languages"] = [{"name": k, "bytes": v, "pct": v / total_lang * 100}
                             for k, v in sorted(languages.items(), key=lambda kv: -kv[1])]
    data["stars_by_repo"] = [{"name": r["name"], "stars": int(r.get("stargazers_count", 0)),
                              "url": r["html_url"]} for r in repos]

    tiles = data.setdefault("tiles", {})
    tiles["stars"] = sum(int(r.get("stargazers_count", 0)) for r in repos)
    tiles["repos"] = int((data.get("user") or {}).get("public_repos") or len(repos))
    tiles["forks"] = sum(int(r.get("forks_count", 0)) for r in repos)
    if data.get("forks"):
        data["forks"]["total"] = tiles["forks"]
    return data


def load_data() -> dict:
    try:
        data = fetch_github()
    except Exception as exc:
        print(f"WARNING: live GitHub fetch failed: {exc}")
        if not CACHE.exists():
            raise
        print("Using the last cached real data.")
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    data = normalize_data(data)
    CACHE.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


# ---------------------------------------------------------------------------
# Photo -> soft-light dot portrait
# ---------------------------------------------------------------------------

MODEL_DIR = DATA_DIR / "models"
FACE_PROTO = MODEL_DIR / "deploy.prototxt"
FACE_MODEL = MODEL_DIR / "res10.caffemodel"


def ensure_face_model() -> bool:
    if FACE_PROTO.exists() and FACE_MODEL.exists():
        return True
    try:
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        if not FACE_PROTO.exists():
            r = requests.get(
                "https://raw.githubusercontent.com/opencv/opencv/master/"
                "samples/dnn/face_detector/deploy.prototxt", timeout=30)
            r.raise_for_status()
            FACE_PROTO.write_bytes(r.content)
        if not FACE_MODEL.exists():
            r = requests.get(
                "https://github.com/opencv/opencv_3rdparty/raw/"
                "dnn_samples_face_detector_20170830/res10_300x300_ssd_iter_140000.caffemodel",
                timeout=120)
            r.raise_for_status()
            FACE_MODEL.write_bytes(r.content)
        return True
    except Exception as exc:
        print(f"  face model unavailable ({exc}); using head heuristic")
        return False


def clean_mask(alpha: np.ndarray) -> np.ndarray:
    """Threshold -> remove specks -> fill small holes -> feathered edge."""
    from scipy import ndimage

    mask = alpha > 127
    lbl, _ = ndimage.label(mask, structure=np.ones((3, 3)))
    if lbl.max() == 0:
        return np.zeros_like(alpha, dtype=np.float32)
    sizes = np.bincount(lbl.ravel())
    sizes[0] = 0
    biggest = sizes.max()
    keep = np.where(sizes >= max(64, biggest * 0.02))[0]
    mask = np.isin(lbl, keep)

    # Fill only small holes; keep real gaps (e.g. space under an arm).
    holes = ndimage.binary_fill_holes(mask) & ~mask
    hl, hn = ndimage.label(holes)
    if hn:
        hs = np.bincount(hl.ravel())
        small = np.where(hs <= max(64, mask.sum() * 0.002))[0]
        small = small[small != 0]
        mask |= np.isin(hl, small)

    soft = ndimage.gaussian_filter(mask.astype(np.float32), sigma=1.7)
    soft = np.clip((soft - 0.42) / 0.36, 0.0, 1.0)
    return soft


def cut_subject() -> tuple[np.ndarray, np.ndarray]:
    """Return resized RGB and a soft alpha matte cut from the plain background."""
    img = Image.open(ME).convert("RGB")
    img.thumbnail((1500, 1500), Image.LANCZOS)
    rgb = np.asarray(img).astype(np.float32)
    alpha = None
    try:
        from rembg import new_session, remove
        session = new_session(os.environ.get("REMBG_MODEL", "u2netp"))
        cut = remove(img, session=session, post_process_mask=False)
        alpha = np.asarray(cut)[:, :, 3].astype(np.uint8)
        print("  subject matte: rembg u2netp")
    except Exception as exc:
        print(f"  rembg unavailable ({exc}); using colour threshold")

    if alpha is None or (alpha > 127).mean() < 0.04 or (alpha > 127).mean() > 0.92:
        # Fallback: model the white wall and the dark lower background, then
        # keep the central connected component.
        h, w = rgb.shape[:2]
        white = np.array([252, 252, 252])
        dark = np.median(np.concatenate([rgb[-40:, :80].reshape(-1, 3),
                                         rgb[-40:, -80:].reshape(-1, 3)]), axis=0)
        d_white = np.linalg.norm(rgb - white, axis=2)
        d_dark = np.linalg.norm(rgb - dark, axis=2)
        fg = (d_white > 34) & ~((np.arange(h)[:, None] > h * 0.52) & (d_dark < 44))
        from scipy import ndimage
        lbl, _ = ndimage.label(fg)
        sizes = np.bincount(lbl.ravel())
        sizes[0] = 0
        if sizes.max():
            fg = lbl == sizes.argmax()
        alpha = (fg * 255).astype(np.uint8)

    soft = clean_mask(alpha)
    # Final light feather, still a crisp but soft silhouette.
    from scipy import ndimage
    soft = ndimage.gaussian_filter(soft, sigma=1.0)
    return rgb, soft


def subject_box(alpha: np.ndarray) -> tuple[int, int, int, int]:
    ys, xs = np.where(alpha > 0.35)
    if not len(xs):
        raise RuntimeError("No subject found in me.jpg")
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def detect_face_box(rgb: np.ndarray) -> tuple[int, int, int, int] | None:
    if not ensure_face_model():
        return None
    try:
        import cv2
        h, w = rgb.shape[:2]
        img = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2BGR)
        net = cv2.dnn.readNetFromCaffe(str(FACE_PROTO), str(FACE_MODEL))
        blob = cv2.dnn.blobFromImage(cv2.resize(img, (300, 300)), 1.0, (300, 300),
                                     (104.0, 177.0, 123.0))
        net.setInput(blob)
        det = net.forward()
        best = None
        for i in range(det.shape[2]):
            conf = float(det[0, 0, i, 2])
            if conf < 0.35:
                continue
            x1, y1, x2, y2 = (det[0, 0, i, 3:7] * np.array([w, h, w, h])).astype(int)
            area = (x2 - x1) * (y2 - y1)
            if best is None or area > best[0]:
                best = (area, x1, y1, x2, y2)
        if best is None:
            return None
        _, x1, y1, x2, y2 = best
        bw, bh = x2 - x1, y2 - y1
        side = int(max(bw * 1.15, bh * 1.02))
        cx = (x1 + x2) // 2
        top = int(y1 - bh * 0.16)
        box = (cx - side // 2, top, cx + side // 2, top + side)
        return box
    except Exception as exc:
        print(f"  face detector failed ({exc})")
        return None


def theme_mix(col: np.ndarray, strength: float) -> np.ndarray:
    lum = float(0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2])
    t = min(1.0, max(0.0, lum / 255.0))
    theme = np.array([59 + (34 - 59) * t, 130 + (211 - 130) * t, 246 + (238 - 246) * t])
    return col * (1.0 - strength) + theme * strength


def hex_lattice(rgb: np.ndarray, alpha: np.ndarray, spacing: float, margin: int,
                margin_frac: float = 1.0) -> tuple[list[dict], tuple[int, int]]:
    """Collect hex-grid dots.  Returns dots in image coordinates + canvas size."""
    from scipy import ndimage
    h, w = rgb.shape[:2]
    W = int(round(w + 2 * margin))
    H = int(round(h + 2 * margin))
    dist = ndimage.distance_transform_edt(alpha > 0.5)
    dist_out = ndimage.distance_transform_edt(alpha <= 0.5)
    rng = random.Random(53)
    dots = []
    row = 0
    yy = margin + spacing * 0.55
    while yy < margin + h - spacing * 0.2:
        xx = margin + (spacing * 0.5 if row % 2 else 0.0) + spacing * 0.35
        while xx < margin + w - spacing * 0.2:
            sx = int(round(xx - margin))
            sy = int(round(yy - margin))
            if 0 <= sx < w and 0 <= sy < h:
                a = float(alpha[sy, sx])
                if a > 0.5:
                    y0, y1 = max(0, sy - 1), min(h, sy + 2)
                    x0, x1 = max(0, sx - 1), min(w, sx + 2)
                    col = rgb[y0:y1, x0:x1].reshape(-1, 3).mean(axis=0)
                    col = 255.0 * np.power(np.clip(col, 0, 255) / 255.0, 0.92) * 1.03 + 5
                    strength = 0.24 + 0.10 * (1.0 - a)
                    col = theme_mix(np.clip(col, 0, 255), strength)
                    edge = dist[sy, sx]
                    r = spacing * (0.385 + 0.07 * (1.0 - a))
                    if edge < spacing * 0.95:
                        col = col * 0.50 + np.array([34, 211, 238]) * 0.50
                        r *= 1.08
                    dots.append({"x": float(xx), "y": float(yy), "r": float(r),
                                 "c": tuple(int(v) for v in np.clip(col, 0, 255)), "a": a,
                                 "edge": bool(edge < spacing * 1.15)})
                elif a > 0.02 and dist_out[sy, sx] < spacing * 1.6 and rng.random() < 0.16:
                    dots.append({"x": float(xx), "y": float(yy), "r": float(spacing * 0.26),
                                 "c": (56, 189, 248), "a": 0.18, "edge": False})
            xx += spacing
        yy += spacing * 0.866
        row += 1
    return dots, (W, H)


def render_dot_portrait(rgb: np.ndarray, alpha: np.ndarray, out_h: int,
                        spacing: float, margin_frac: float = 0.12,
                        ss: int = 2) -> tuple[Image.Image, list[dict], tuple[int, int]]:
    h, w = rgb.shape[:2]
    scale = out_h / h
    nw = max(1, int(round(w * scale)))
    rgb_img = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).resize((nw, out_h), Image.LANCZOS)
    a_img = Image.fromarray((alpha * 255).astype(np.uint8)).resize((nw, out_h), Image.LANCZOS)
    rgb_s = np.asarray(rgb_img).astype(np.float32)
    a_s = np.asarray(a_img).astype(np.float32) / 255.0
    margin = int(round(out_h * margin_frac))
    dots, (W, H) = hex_lattice(rgb_s, a_s, spacing, margin)

    canvas = Image.new("RGBA", (W * ss, H * ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    rim = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(rim)
    for d in dots:
        r = max(0.55, d["r"])
        box = ((d["x"] - r) * ss, (d["y"] - r) * ss,
               (d["x"] + r) * ss, (d["y"] + r) * ss)
        color = d["c"]
        if d["edge"]:
            rdraw.ellipse(box, fill=(34, 211, 238, 115))
        draw.ellipse(box, fill=(color[0], color[1], color[2], 255))
    canvas = canvas.resize((W, H), Image.LANCZOS)
    rim = rim.resize((W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(4.5))

    glow = canvas.filter(ImageFilter.GaussianBlur(4.2))
    alpha_ch = glow.getchannel("A").point(lambda v: int(v * 0.42))
    glow.putalpha(alpha_ch)

    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out = Image.alpha_composite(out, glow)
    out = Image.alpha_composite(out, rim)
    out = Image.alpha_composite(out, canvas)
    return out, dots, (W, H)


def cached_photo_assets() -> dict:
    """Reuse the committed dot artwork when the private source photo is absent."""
    needed = [ASSETS / "portrait.webp", ASSETS / "face.webp",
              DATA_DIR / "portrait.json", DATA_DIR / "intro_dots.json"]
    missing = [str(p.relative_to(ROOT)) for p in needed if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "me.jpg is private and not in the repo; cached portrait assets are incomplete: "
            + ", ".join(missing))
    portrait_bytes = (ASSETS / "portrait.webp").read_bytes()
    face_bytes = (ASSETS / "face.webp").read_bytes()
    cache = json.loads((DATA_DIR / "portrait.json").read_text(encoding="utf-8"))
    intro = json.loads((DATA_DIR / "intro_dots.json").read_text(encoding="utf-8"))
    print("me.jpg not present; reusing the committed dot portrait, headshot and intro dots.")
    return {
        "portrait_w": cache["portrait_w"],
        "portrait_h": cache["portrait_h"],
        "portrait_b64": base64.b64encode(portrait_bytes).decode("ascii"),
        "face_b64": base64.b64encode(face_bytes).decode("ascii"),
        "intro": intro,
        "intro_count": len(intro),
    }


def make_assets() -> dict:
    if not ME.exists():
        return cached_photo_assets()
    print("Cutting out the portrait and building dots ...")
    rgb, alpha = cut_subject()
    sx, sy, ex, ey = subject_box(alpha)
    sh = ey - sy
    # A bust crop reads better in the hero than the whole (tall) cutout.
    ey = min(ey, sy + int(sh * 0.80))
    x0, x1 = max(0, sx - 8), min(rgb.shape[1], ex + 8)
    y0, y1 = max(0, sy - 8), min(rgb.shape[0], ey)
    crop_rgb = rgb[y0:y1, x0:x1]
    crop_a = alpha[y0:y1, x0:x1]

    portrait, dots, (PW, PH) = render_dot_portrait(crop_rgb, crop_a, 1000, 6.0, 0.11)
    tmp = io.BytesIO()
    portrait.save(tmp, format="WEBP", lossless=False, quality=90, method=6)
    portrait_bytes = tmp.getvalue()
    ASSETS.mkdir(exist_ok=True)
    (ASSETS / "portrait.webp").write_bytes(portrait_bytes)
    print(f"  portrait.webp {PW}x{PH}, {len(dots)} dots, {len(portrait_bytes)/1024:.0f} KB")

    # Intro dots: 6,000-9,000 coarser points, normalised to the portrait image.
    ds, (DW, DH) = hex_lattice(
        np.asarray(Image.fromarray(np.clip(crop_rgb, 0, 255).astype(np.uint8))
                   .resize((round(crop_rgb.shape[1] * 780 / crop_rgb.shape[0]), 780), Image.LANCZOS)
                   ).astype(np.float32),
        np.asarray(Image.fromarray((crop_a * 255).astype(np.uint8))
                   .resize((round(crop_rgb.shape[1] * 780 / crop_rgb.shape[0]), 780), Image.LANCZOS)
                   ).astype(np.float32) / 255.0,
        4.4, 30)
    intro = []
    for d in ds:
        if d["a"] < 0.5:
            continue
        intro.append({
            "x": round(d["x"] / DW, 5), "y": round(d["y"] / DH, 5),
            "r": round(max(0.0016, d["r"] / DH), 5),
            "c": "#%02x%02x%02x" % d["c"],
        })
    # Tune to the requested 6k-9k band by thinning very slightly if needed.
    if len(intro) > 9000:
        step = len(intro) / 8800
        intro = [intro[int(i * step)] for i in range(8800)]
    print(f"  intro dots: {len(intro)}")

    # Face crop for the ID card.
    fb = detect_face_box(rgb)
    if fb:
        fx0, fy0, fx1, fy1 = fb
        fx0, fy0 = max(0, fx0), max(0, fy0)
        fx1, fy1 = min(rgb.shape[1], fx1), min(rgb.shape[0], fy1)
        frgb = rgb[fy0:fy1, fx0:fx1]
        fa = alpha[fy0:fy1, fx0:fx1]
        print(f"  face crop: {fx1-fx0}x{fy1-fy0}")
    else:
        fw = ex - sx
        side = int(min(fw * 1.5, sh * 0.55))
        cx = (sx + ex) // 2
        fy0 = sy
        frgb = rgb[fy0:fy0 + side, max(0, cx - side // 2):cx + side // 2]
        fa = alpha[fy0:fy0 + side, max(0, cx - side // 2):cx + side // 2]
        print("  face crop: head heuristic")
    face, _, _ = render_dot_portrait(frgb, fa, 420, 2.6, 0.14, ss=2)
    tmpf = io.BytesIO()
    face.save(tmpf, format="WEBP", quality=88, method=6)
    (ASSETS / "face.webp").write_bytes(tmpf.getvalue())
    print(f"  face.webp {face.width}x{face.height}, {len(tmpf.getvalue())/1024:.0f} KB")

    meta = {
        "portrait_w": PW, "portrait_h": PH,
        "portrait_b64": base64.b64encode(portrait_bytes).decode("ascii"),
        "face_b64": base64.b64encode(tmpf.getvalue()).decode("ascii"),
        "intro": intro,
        "intro_count": len(intro),
    }
    (DATA_DIR / "portrait.json").write_text(
        json.dumps({k: meta[k] for k in ("portrait_w", "portrait_h", "intro_count")}), encoding="utf-8")
    (DATA_DIR / "intro_dots.json").write_text(json.dumps(intro, separators=(",", ":")), encoding="utf-8")
    return meta


# ---------------------------------------------------------------------------
# SVG toolkit
# ---------------------------------------------------------------------------

BASE_CSS = """
@keyframes driftA{0%,100%{transform:translate(0,0) scale(1)}50%{transform:translate(46px,26px) scale(1.16)}}
@keyframes driftB{0%,100%{transform:translate(0,0) scale(1.08)}50%{transform:translate(-52px,-22px) scale(.94)}}
@keyframes driftC{0%,100%{transform:translate(0,0) scale(.96)}50%{transform:translate(28px,-30px) scale(1.12)}}
@keyframes float{0%,100%{transform:translate(0,0)}50%{transform:translate(0,-13px)}}
@keyframes twinkle{0%,100%{opacity:.12}50%{opacity:.85}}
@keyframes breathe{0%,100%{opacity:.55}50%{opacity:1}}
.aur{transform-box:fill-box;transform-origin:center;animation:driftA 19s ease-in-out infinite}
.aurB{animation-name:driftB;animation-duration:24s}
.aurC{animation-name:driftC;animation-duration:16s}
.bk{transform-box:fill-box;transform-origin:center;animation:float 9s ease-in-out infinite;animation-duration:var(--fd,9s)}
.tw{animation:twinkle 4.6s ease-in-out infinite;animation-duration:var(--td,4.6s);animation-delay:var(--to,0s)}
@media (prefers-reduced-motion: reduce){*{animation:none!important}}
"""


def common_defs(w: int, h: int, seed: int = 1) -> str:
    rnd = random.Random(seed)
    stars = []
    for _ in range(46):
        x = round(rnd.uniform(12, w - 12), 1)
        y = round(rnd.uniform(12, h - 12), 1)
        r = round(rnd.uniform(0.6, 1.65), 2)
        stars.append(
            f'<circle class="tw" cx="{x}" cy="{y}" r="{r}" fill="#dff8ff" '
            f'style="--td:{rnd.uniform(3.2,7.5):.2f}s;--to:{-rnd.uniform(0,6):.2f}s" opacity=".2"/>')
    bokeh = []
    for _ in range(18):
        x = round(rnd.uniform(0, w), 1)
        y = round(rnd.uniform(0, h), 1)
        r = round(rnd.uniform(2.2, 7.5), 1)
        col = rnd.choice(["#22d3ee", "#3b82f6", "#a5f3fc"])
        op = round(rnd.uniform(0.08, 0.26), 2)
        bokeh.append(
            f'<circle class="bk" cx="{x}" cy="{y}" r="{r}" fill="{col}" opacity="{op}" '
            f'filter="url(#blur6)" style="--fd:{rnd.uniform(7,14):.1f}s;animation-delay:{-rnd.uniform(0,8):.1f}s"/>')
    return f"""<defs>
  <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#02060f"/><stop offset=".52" stop-color="#041224"/>
    <stop offset="1" stop-color="#031a2b"/>
  </linearGradient>
  <radialGradient id="aurBlue" cx=".5" cy=".5" r=".5">
    <stop offset="0" stop-color="#2563eb" stop-opacity=".62"/>
    <stop offset=".55" stop-color="#1d4ed8" stop-opacity=".22"/>
    <stop offset="1" stop-color="#1d4ed8" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="aurCyan" cx=".5" cy=".5" r=".5">
    <stop offset="0" stop-color="#22d3ee" stop-opacity=".5"/>
    <stop offset=".55" stop-color="#0e7490" stop-opacity=".16"/>
    <stop offset="1" stop-color="#0e7490" stop-opacity="0"/>
  </radialGradient>
  <radialGradient id="aurIce" cx=".5" cy=".5" r=".5">
    <stop offset="0" stop-color="#a5f3fc" stop-opacity=".34"/>
    <stop offset="1" stop-color="#a5f3fc" stop-opacity="0"/>
  </radialGradient>
  <linearGradient id="textGrad" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#ffffff"/><stop offset=".58" stop-color="#d8f8ff"/>
    <stop offset="1" stop-color="#67e8f9"/>
  </linearGradient>
  <linearGradient id="lineGrad" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#22d3ee" stop-opacity="0"/>
    <stop offset=".2" stop-color="#22d3ee" stop-opacity=".9"/>
    <stop offset=".8" stop-color="#3b82f6" stop-opacity=".9"/>
    <stop offset="1" stop-color="#3b82f6" stop-opacity="0"/>
  </linearGradient>
  <radialGradient id="fade" cx=".5" cy=".45" r=".72">
    <stop offset="0" stop-color="#fff"/><stop offset=".72" stop-color="#fff" stop-opacity=".5"/>
    <stop offset="1" stop-color="#fff" stop-opacity="0"/>
  </radialGradient>
  <filter id="blur30" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="30"/></filter>
  <filter id="blur14" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="14"/></filter>
  <filter id="blur6" x="-120%" y="-120%" width="340%" height="340%"><feGaussianBlur stdDeviation="3.2"/></filter>
  <filter id="tglow" x="-25%" y="-40%" width="150%" height="180%">
    <feGaussianBlur stdDeviation="4.2" result="b"/>
    <feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
  </filter>
  <pattern id="dotgrid" width="24" height="24" patternUnits="userSpaceOnUse">
    <circle cx="1.1" cy="1.1" r="1" fill="#7dd3fc" opacity=".17"/>
  </pattern>
  <mask id="gridmask" maskUnits="userSpaceOnUse" x="0" y="0" width="{w}" height="{h}">
    <rect x="0" y="0" width="{w}" height="{h}" fill="url(#fade)"/>
  </mask>
  <clipPath id="cardclip"><rect x="0" y="0" width="{w}" height="{h}" rx="26"/></clipPath>
  <style>{BASE_CSS}</style>
  <g id="stars">{''.join(stars)}</g>
  <g id="bokeh">{''.join(bokeh)}</g>
</defs>"""


def bg_layer(w: int, h: int) -> str:
    return f"""<rect x="0" y="0" width="{w}" height="{h}" rx="26" fill="url(#bg)"/>
<g clip-path="url(#cardclip)">
  <g class="aur"><ellipse cx="{w*.16:.0f}" cy="{h*.25:.0f}" rx="{w*.27:.0f}" ry="{h*.36:.0f}" fill="url(#aurBlue)" filter="url(#blur30)"/></g>
  <g class="aur aurB"><ellipse cx="{w*.82:.0f}" cy="{h*.18:.0f}" rx="{w*.22:.0f}" ry="{h*.34:.0f}" fill="url(#aurCyan)" filter="url(#blur30)"/></g>
  <g class="aur aurC"><ellipse cx="{w*.62:.0f}" cy="{h*.9:.0f}" rx="{w*.34:.0f}" ry="{h*.34:.0f}" fill="url(#aurBlue)" filter="url(#blur30)" opacity=".55"/></g>
  <g class="aur aurB" style="animation-duration:28s"><ellipse cx="{w*.95:.0f}" cy="{h*.72:.0f}" rx="{w*.18:.0f}" ry="{h*.24:.0f}" fill="url(#aurIce)" filter="url(#blur30)"/></g>
  <rect x="0" y="0" width="{w}" height="{h}" fill="url(#dotgrid)" mask="url(#gridmask)" opacity=".62"/>
  <use href="#bokeh"/>
</g>
<rect x=".7" y=".7" width="{w-1.4}" height="{h-1.4}" rx="26" fill="none" stroke="#22d3ee" stroke-opacity=".18"/>"""


def stars_and_bokeh() -> str:
    return '<use href="#stars"/>'


def svg_doc(w: int, h: int, title: str, desc: str, defs: str, body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" role="img" aria-labelledby="svgtitle svgdesc">\n'
        f'<title id="svgtitle">{esc(title)}</title>\n'
        f'<desc id="svgdesc">{esc(desc)}</desc>\n'
        f'{defs}\n{body}\n</svg>\n'
    )


def type_tspans(text: str, start: float, step: float,
                x: float | None = None, y: float | None = None) -> str:
    parts = []
    t = start
    pos = ""
    if x is not None:
        pos += f' x="{x:.1f}"'
    if y is not None:
        pos += f' y="{y:.1f}"'
    for i, ch in enumerate(text):
        raw = "&#160;" if ch == " " else esc(ch)
        # x/y position only the first glyph of a line so the rest flow after it
        first = pos if i == 0 else ""
        parts.append(f'<tspan{first} style="--d:{t:.3f}s">{raw}</tspan>')
        t += step
    return "".join(parts)


def text_block(text: str, x: float, y: float, size: float, fill: str, *,
               bold: bool = False, max_w: float | None = None,
               anchor: str = "start", extra: str = "") -> str:
    attrs = ""
    if max_w is not None:
        attrs = text_length_attr(text, size, max_w, bold)
    weight = ' font-weight="700"' if bold else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT_STACK}" font-size="{size:.1f}"'
            f'{weight} fill="{fill}" text-anchor="{anchor}"{attrs}{extra}>{esc(text)}</text>')


# Hero ---------------------------------------------------------------------

def render_hero(data: dict, meta: dict, *, name: str | None = None,
                role: str | None = None, extra: str | None = None,
                tagline: str | None = None, phrases: list[str] | None = None) -> str:
    W, H = 1000, 480
    name = name or PROFILE["name"]
    role = role or PROFILE["role"]
    extra = extra or PROFILE["extra"]
    tagline = tagline or PROFILE["tagline"]
    phrases = phrases or PROFILE["phrases"]

    iw, ih = meta["portrait_w"], meta["portrait_h"]
    ph = 414.0
    pw = ph * iw / ih
    px = 588.0 + (382.0 - pw) / 2.0
    py = 33.0 + (414.0 - ph) / 2.0
    text_x = 62.0
    maxw = max(300.0, px - 30.0 - text_x)

    name_size = fit_size(name, 62, maxw, True, 34)
    role_size, role_lines = fit_wrapped(role, 21, maxw, False, max_lines=2, floor=13)
    extra_size = fit_size(extra, 17, maxw, False, 11)
    tag_size = fit_size(tagline, 19, maxw, False, 12)

    y_hi = 96.0
    y_name = 172.0
    role_start = 212.0
    role_lh = 25.0
    y_extra = role_start + (len(role_lines) - 1) * role_lh + 35.0
    y_tag = y_extra + 34.0
    phrase_y = y_tag + 52.0

    dots = meta["intro"]
    rng = random.Random(8053)
    circles = []
    for d in dots:
        fx = px + d["x"] * pw
        fy = py + d["y"] * ph
        rr = max(0.7, d["r"] * ph)
        sx = rng.uniform(24, 976)
        sy = rng.uniform(20, 458)
        ox, oy = sx - fx, sy - fy
        delay = rng.uniform(0.02, 0.82)
        dur = rng.uniform(1.75, 2.35)
        circles.append(
            f'<circle class="intro-dot" cx="{fx:.1f}" cy="{fy:.1f}" r="{rr:.2f}" '
            f'fill="{d["c"]}" style="--ox:{ox:.0f}px;--oy:{oy:.0f}px;--d:{delay:.2f}s;--t:{dur:.2f}s"/>')

    # phrases
    phrase_svg = []
    delays = [4.2, 11.2, 18.2]
    for idx, phrase in enumerate(phrases[:3]):
        psize, plines = fit_wrapped("> " + phrase, 15.5, maxw - 12, False, max_lines=3, floor=12)
        lines_svg = []
        for li, line in enumerate(plines):
            tx = text_x + (4 if li else 0)
            fill = PALE if li else ICE
            lines_svg.append(
                f'<text x="{tx:.1f}" y="{phrase_y + li*20.5:.1f}" font-family="{FONT_STACK}" '
                f'font-size="{psize:.1f}" fill="{fill}" xml:space="preserve">{esc(line)}</text>')
        last = plines[-1] if plines else ""
        cx = min(text_x + 4 + measure(last, psize) + 7, px - 20)
        cy = phrase_y + (len(plines) - 1) * 20.5
        cursor = (f'<rect class="cursor" x="{cx:.1f}" y="{cy-12:.1f}" width="2.2" height="15" rx="1" '
                  f'fill="#67e8f9"/>')
        phrase_svg.append(
            f'<g class="ph ph{idx}" id="phrase-{idx}" style="animation-delay:{delays[idx]:.1f}s">'
            + "".join(lines_svg) + cursor + "</g>")

    defs = common_defs(W, H, seed=7) + f"""
  <image id="portraitImg" x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}"
         preserveAspectRatio="xMidYMid meet" href="data:image/webp;base64,{meta['portrait_b64']}"/>
  <mask id="portraitMask" maskUnits="userSpaceOnUse" mask-type="alpha" style="mask-type:alpha"
        x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="{ph:.1f}">
    <use href="#portraitImg"/>
  </mask>
  <linearGradient id="sweepGrad" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#ffffff" stop-opacity="0"/>
    <stop offset=".45" stop-color="#e0fbff" stop-opacity=".8"/>
    <stop offset="1" stop-color="#ffffff" stop-opacity="0"/>
  </linearGradient>
  <radialGradient id="halo" cx=".5" cy=".5" r=".5">
    <stop offset="0" stop-color="#22d3ee" stop-opacity=".3"/>
    <stop offset="1" stop-color="#22d3ee" stop-opacity="0"/>
  </radialGradient>
  <style>
  .intro-dot{{animation:fly var(--t) cubic-bezier(.16,.84,.28,1) var(--d) both}}
  @keyframes fly{{0%{{transform:translate(var(--ox),var(--oy));opacity:0}}12%{{opacity:.92}}100%{{transform:translate(0,0);opacity:1}}}}
  .portrait-in{{opacity:0;animation:portraitIn 1.15s ease-out 3.15s both}}
  @keyframes portraitIn{{from{{opacity:0}}to{{opacity:1}}}}
  .sweep{{animation:sweep 1.35s cubic-bezier(.4,0,.2,1) 3.45s both}}
  @keyframes sweep{{0%{{transform:translateX(0);opacity:0}}18%{{opacity:1}}100%{{transform:translateX({pw+130:.0f}px);opacity:0}}}}
  .type tspan{{fill-opacity:0;animation:typeIn .01s linear var(--d) both}}
  @keyframes typeIn{{from{{fill-opacity:0}}to{{fill-opacity:1}}}}
  .ph{{opacity:0;animation:phrase 21s linear infinite both}}
  @keyframes phrase{{0%{{opacity:0}}1.5%,31.5%{{opacity:1}}33.333%,100%{{opacity:0}}}}
  .ph1 .cursor,.ph2 .cursor{{animation-delay:0s}}
  .cursor{{animation:blink 1.05s steps(1,end) infinite}}
  @keyframes blink{{0%,48%{{opacity:1}}49%,100%{{opacity:0}}}}
  </style>"""

    body = f"""<g clip-path="url(#cardclip)">
  {bg_layer(W, H)}
  {stars_and_bokeh()}
  <ellipse cx="{px + pw/2:.0f}" cy="{py + ph*.42:.0f}" rx="{pw*.78:.0f}" ry="{ph*.42:.0f}"
           fill="url(#halo)" filter="url(#blur14)" opacity=".9"/>
  <g aria-hidden="true">{''.join(circles)}</g>
  <g class="portrait-in">
    <use href="#portraitImg"/>
  </g>
  <g mask="url(#portraitMask)" opacity=".9">
    <rect class="sweep" x="{px-130:.0f}" y="{py:.0f}" width="110" height="{ph:.0f}" fill="url(#sweepGrad)"/>
  </g>
  <g class="type">
    <text id="hero-hi" x="{text_x}" y="{y_hi}" font-family="{FONT_STACK}" font-size="13" font-weight="600"
          letter-spacing="6" fill="#67e8f9" filter="url(#tglow)">{type_tspans("HI, I'M", .45, .055)}</text>
    <text id="hero-name" x="{text_x}" y="{y_name}" font-family="{FONT_STACK}" font-size="{name_size:.1f}"
          font-weight="700" fill="url(#textGrad)" filter="url(#tglow)"
          {text_length_attr(name, name_size, maxw, True)} xml:space="preserve">{type_tspans(name, .92, .043)}</text>
    <text id="hero-role" x="{text_x}" y="{role_start}" font-family="{FONT_STACK}" font-size="{role_size:.1f}"
          font-weight="500" fill="#d9f4ff" xml:space="preserve">{''.join(type_tspans(line, 1.7 + i*.18, .016, text_x, role_start + i*role_lh) for i, line in enumerate(role_lines))}</text>
    <text id="hero-extra" x="{text_x}" y="{y_extra}" font-family="{FONT_STACK}" font-size="{extra_size:.1f}"
          fill="#8fd8ec" letter-spacing=".6">{type_tspans(extra, 2.86, .026)}</text>
    <text id="hero-tagline" x="{text_x}" y="{y_tag}" font-family="{FONT_STACK}" font-size="{tag_size:.1f}"
          font-weight="600" fill="#67e8f9" letter-spacing="1.2" filter="url(#tglow)">{type_tspans(tagline, 3.2, .028)}</text>
  </g>
  <g>{''.join(phrase_svg)}</g>
  <g opacity=".8">
    <rect x="{text_x}" y="{y_tag + 15}" width="52" height="1.2" fill="url(#lineGrad)"/>
    <circle cx="{text_x + 58}" cy="{y_tag + 15.6}" r="1.7" fill="#67e8f9"/>
  </g>
</g>"""

    return svg_doc(W, H, f"{name} — animated profile hero",
                   f"Glowing dot portrait of {name}, {role}, with the tagline {tagline}.",
                   defs, body)


# About --------------------------------------------------------------------

def repo_icon(language: str, x: float, y: float) -> str:
    lang = (language or "").lower()
    if lang in ("javascript", "typescript"):
        glyph = "M4 3h8l4 4v10H4z M12 3v4h4 M7 13l2 3 M14 13c-2 0-3 .7-3 1.8 0 2.4 4 1.2 4 3.2 0 1.1-1 1.8-2.6 1.8"
    elif lang == "css":
        glyph = "M4 3h12l-1 15-5 2-5-2z M6.5 7h7 M7 10h6"
    elif lang == "html":
        glyph = "M4 3h12l-1 15-5 2-5-2z M7 8h6 M7 11h6 M9 14h3"
    elif lang == "solidity":
        glyph = "M12 2l7 4v8l-7 4-7-4V6z M12 2v16 M5 6l7 4 7-4"
    else:
        glyph = "M4 4h16v16H4z M4 9h16 M9 9v11"
    return (f'<g transform="translate({x},{y})"><circle r="14" fill="#0b2437" stroke="#22d3ee" '
            f'stroke-opacity=".45"/><path d="{glyph}" fill="none" stroke="#7ee7f7" stroke-width="1.35" '
            f'stroke-linecap="round" stroke-linejoin="round" transform="translate(-10,-10) scale(.9)"/></g>')


def render_about(data: dict, meta: dict) -> str:
    W, H = 1000, 540
    top = data["top_repos"]
    username = PROFILE["username"]
    role_short = PROFILE["role"].split(",")[0].strip()

    defs = common_defs(W, H, seed=11) + f"""
  <clipPath id="faceClip"><rect x="160" y="118" width="104" height="104" rx="26"/></clipPath>
  <linearGradient id="cardbg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#0a2238" stop-opacity=".96"/>
    <stop offset="1" stop-color="#061322" stop-opacity=".96"/>
  </linearGradient>
  <linearGradient id="cardedge" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#67e8f9" stop-opacity=".7"/>
    <stop offset=".55" stop-color="#3b82f6" stop-opacity=".22"/>
    <stop offset="1" stop-color="#22d3ee" stop-opacity=".55"/>
  </linearGradient>
  <filter id="cardGlow" x="-30%" y="-30%" width="160%" height="160%">
    <feGaussianBlur stdDeviation="14"/>
  </filter>
  <style>
  .swing{{transform-box:fill-box;transform-origin:50% 4%;animation:swing 6.5s ease-in-out infinite alternate}}
  @keyframes swing{{from{{transform:rotate(-2.1deg)}}to{{transform:rotate(2.1deg)}}}}
  .repo-card{{opacity:0;animation:cardIn .7s ease-out both}}
  @keyframes cardIn{{from{{opacity:0;transform:translateY(12px)}}to{{opacity:1;transform:translateY(0)}}}}
  .lanyard{{stroke-dasharray:2 5}}
  </style>"""

    # Barcode from the username (deterministic, decorative).
    hsh = hashlib.sha256(username.encode("utf-8")).digest()
    bars = []
    x = 112.0
    for i in range(38):
        wbar = 1.2 + (hsh[i % len(hsh)] % 4) * 0.55
        hbar = 22 + (hsh[(i + 7) % len(hsh)] % 10) * 0.9
        bars.append(f'<rect x="{x:.1f}" y="{384 - hbar:.1f}" width="{wbar:.1f}" height="{hbar:.1f}" '
                    f'rx=".4" fill="#c7f6ff" opacity="{0.55 + (i % 3)*0.15:.2f}"/>')
        x += wbar + 1.3 + (hsh[(i + 3) % len(hsh)] % 3) * 0.4

    card = f"""
  <g class="swing">
    <path d="M212 12 L150 102 M212 12 L274 102" stroke="#67e8f9" stroke-opacity=".55" stroke-width="5" fill="none" class="lanyard"/>
    <path d="M212 12 L150 102 M212 12 L274 102" stroke="#e0fbff" stroke-opacity=".18" stroke-width="1.2" fill="none"/>
    <rect x="190" y="94" width="44" height="19" rx="8" fill="#0d2b40" stroke="#67e8f9" stroke-opacity=".6"/>
    <rect x="205" y="98" width="14" height="5" rx="2.5" fill="#a5f3fc" opacity=".75"/>
    <rect x="66" y="104" width="292" height="408" rx="24" fill="#0ea5e9" opacity=".16" filter="url(#cardGlow)"/>
    <rect id="idcard" x="66" y="104" width="292" height="408" rx="24" fill="url(#cardbg)" stroke="url(#cardedge)" stroke-width="1.2"/>
    <rect x="76" y="114" width="272" height="388" rx="18" fill="none" stroke="#67e8f9" stroke-opacity=".09"/>
    <circle cx="212" cy="170" r="57" fill="none" stroke="#67e8f9" stroke-opacity=".35"/>
    <circle cx="212" cy="170" r="61" fill="none" stroke="#3b82f6" stroke-opacity=".18"/>
    <image x="160" y="118" width="104" height="104" clip-path="url(#faceClip)"
           preserveAspectRatio="xMidYMid slice" href="data:image/webp;base64,{meta['face_b64']}"/>
    <rect x="160" y="118" width="104" height="104" rx="26" fill="none" stroke="#67e8f9" stroke-opacity=".55"/>
    <text x="212" y="258" text-anchor="middle" font-family="{FONT_STACK}" font-size="24" font-weight="700"
          fill="url(#textGrad)" filter="url(#tglow)">{esc(PROFILE['name'])}</text>
    <text x="212" y="282" text-anchor="middle" font-family="{FONT_STACK}" font-size="12.5" font-weight="600"
          fill="#8ee8f6" letter-spacing=".4">{esc(role_short)}</text>
    <text x="212" y="302" text-anchor="middle" font-family="{FONT_STACK}" font-size="11.5"
          fill="{MUTED}">{esc(PROFILE['extra'])}</text>
    <path d="M110 318 H314" stroke="#67e8f9" stroke-opacity=".2" stroke-width="1"/>
    <text x="212" y="338" text-anchor="middle" font-family="{FONT_STACK}" font-size="9.5"
          letter-spacing="2.2" fill="#6fd8ea">PROFILE ID · {esc(username.upper())}</text>
    {''.join(bars)}
    <text x="212" y="400" text-anchor="middle" font-family="{FONT_STACK}" font-size="8.5"
          letter-spacing="3" fill="#8fd8ec">{esc(username.upper())}</text>
    <circle cx="94" cy="484" r="2" fill="#22d3ee" opacity=".7"/>
    <text x="102" y="487" font-family="{FONT_STACK}" font-size="8" letter-spacing="1.6" fill="#5f98ad">PROFILE · 2026</text>
    <circle cx="308" cy="484" r="2" fill="#22d3ee" opacity=".7"/>
  </g>"""

    cards = []
    for i, r in enumerate(top):
        col = i % 2
        row = i // 2
        x = 410 + col * 285
        y = 78 + row * 217
        cw, ch = 265, 198
        delay = 0.15 + i * 0.12
        name = r["name"]
        desc = r.get("display_description") or ""
        dsize, dlines = fit_wrapped(desc, 11.2, cw - 34, False, max_lines=2, floor=9)
        name_size = fit_size(name, 14.5, 150, True, 11)
        lang = r.get("language") or "—"
        stars = int(r.get("stargazers_count", 0))
        forks = int(r.get("forks_count", 0))
        updated = r["updated_pretty"]
        lang_col = {"HTML": "#E69F00", "CSS": "#56B4E9", "JavaScript": "#F0E442",
                    "Solidity": "#009E73", "TypeScript": "#56B4E9"}.get(lang, "#56B4E9")
        desc_svg = "".join(
            f'<text x="{x+17}" y="{y+70+li*15}" font-family="{FONT_STACK}" font-size="{dsize:.1f}" '
            f'fill="#9fc5d6">{esc(line)}</text>' for li, line in enumerate(dlines))
        cards.append(f"""
  <g class="repo-card" data-repo="{esc(name)}" data-stars="{stars}" data-forks="{forks}"
     data-language="{esc(lang)}" data-updated="{esc(updated)}"
     data-description="{esc(desc)}" style="animation-delay:{delay:.2f}s">
    <rect x="{x}" y="{y}" width="{cw}" height="{ch}" rx="18" fill="#071a2b" stroke="#22d3ee" stroke-opacity=".19"/>
    <rect x="{x}" y="{y}" width="{cw}" height="3" rx="1.5" fill="url(#lineGrad)" opacity=".8"/>
    {repo_icon(lang, x+32, y+32)}
    <text x="{x+58}" y="{y+38}" font-family="{FONT_STACK}" font-size="{name_size:.1f}" font-weight="700"
          fill="#e8fbff"{text_length_attr(name, name_size, 150, True)}>{esc(name)}</text>
    {desc_svg}
    <circle cx="{x+21}" cy="{y+124}" r="3.2" fill="{lang_col}"/>
    <text x="{x+31}" y="{y+127.5}" font-family="{FONT_STACK}" font-size="10.5" fill="#b9dce8">{esc(lang)}</text>
    <g transform="translate({x+19},{y+150})">
      <path d="M6 0l1.8 3.7 4.1.6-3 2.9.7 4.1L6 9.4 2.4 11.3 3.1 7.2 0 4.3l4.2-.6z"
            fill="#F0E442" opacity=".9"/>
    </g>
    <text x="{x+41}" y="{y+158}" font-family="{FONT_STACK}" font-size="10.5" fill="#cfeef7">{fmt(stars)}</text>
    <g transform="translate({x+88},{y+145})">
      <circle cx="2" cy="2" r="2.1" fill="none" stroke="#9fe8f4" stroke-width="1.2"/>
      <circle cx="10" cy="2" r="2.1" fill="none" stroke="#9fe8f4" stroke-width="1.2"/>
      <circle cx="6" cy="10" r="2.1" fill="none" stroke="#9fe8f4" stroke-width="1.2"/>
      <path d="M2 4v2c0 2 1.4 3 4 3s4-1 4-3V4 M6 9v1" stroke="#9fe8f4" stroke-width="1" fill="none"/>
    </g>
    <text x="{x+102}" y="{y+158}" font-family="{FONT_STACK}" font-size="10.5" fill="#cfeef7">{fmt(forks)}</text>
    <text x="{x+17}" y="{y+180}" font-family="{FONT_STACK}" font-size="9.5" fill="#6f9cae">Updated {esc(updated)}</text>
  </g>""")

    body = f"""<g clip-path="url(#cardclip)">
  {bg_layer(W, H)}
  {stars_and_bokeh()}
  <text x="44" y="46" font-family="{FONT_STACK}" font-size="13" font-weight="600" letter-spacing="3.2"
        fill="#67e8f9">THE PERSON</text>
  <text x="410" y="46" font-family="{FONT_STACK}" font-size="13" font-weight="600" letter-spacing="3.2"
        fill="#67e8f9">SELECTED WORK</text>
  <text x="410" y="63" font-family="{FONT_STACK}" font-size="10" fill="#6f9cae">Public, non-fork repositories · most-starred first</text>
  {card}
  {''.join(cards)}
</g>"""
    return svg_doc(W, H, "About Narendra Kotti — ID card and repositories",
                   "A swinging student ID card with a dotted headshot, plus Narendra Kotti's four most-starred public repositories.",
                   defs, body)


# GitHub stats -------------------------------------------------------------

def tile_icon(name: str, x: float, y: float) -> str:
    paths = {
        "star": "M9 0l2.6 5.4 5.9.8-4.3 4.1 1 5.9L9 13.4 3.8 16.2l1-5.9L.5 6.2l5.9-.8z",
        "fork": "M3 1a2 2 0 1 0 0 4 2 2 0 0 0 0-4zm12 0a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM9 12a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM3 5v2c0 2 2 3 6 3s6-1 6-3V5M9 10v2",
        "people": "M3 6a3 3 0 1 0 6 0 3 3 0 0 0-6 0zM1 17c0-4 2-6 5-6s5 2 5 6M12 5a3 3 0 1 0 6 0 3 3 0 0 0-6 0zM11 17c0-4 2-6 5-6 2.6 0 4.4 1.6 4.9 4.5",
        "activity": "M1 13h4l3-9 4 13 3-8h2",
        "book": "M2 2h6v15H2zM10 2h6v15h-6zM2 6h6M10 6h6",
    }
    return (f'<g transform="translate({x},{y})"><path d="{paths.get(name, paths["book"])}" '
            f'fill="none" stroke="#67e8f9" stroke-width="1.5" stroke-linecap="round" '
            f'stroke-linejoin="round" opacity=".9"/></g>')


def chart_svg(x: float, y: float, w: float, h: float, *, key: str, title: str, subtitle: str,
              values: list[int], dates: list[str], color: str, empty_note: str,
              value_label: str) -> str:
    px0, px1 = x + 48, x + w - 18
    py0, py1 = y + 72, y + h - 58
    vmax = max(1, max(values) if values else 1)
    n = max(1, len(values) - 1)
    pts = []
    for i, v in enumerate(values):
        xx = px0 + (px1 - px0) * i / n
        yy = py1 - (py1 - py0) * (v / vmax)
        pts.append((xx, yy))
    path = "M" + " L".join(f"{a:.1f} {b:.1f}" for a, b in pts)
    area = path + f" L{px1:.1f} {py1:.1f} L{px0:.1f} {py1:.1f} Z"
    seg = sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1))
    grid = []
    for gi in range(4):
        yy = py0 + (py1 - py0) * gi / 3
        val = vmax * (3 - gi) / 3
        grid.append(f'<line x1="{px0}" y1="{yy:.1f}" x2="{px1}" y2="{yy:.1f}" stroke="#7dd3fc" stroke-opacity=".09"/>')
        label = f"{val:.0f}" if abs(val - round(val)) < 0.001 else f"{val:.2f}".rstrip("0").rstrip(".")
        grid.append(f'<text x="{px0-8}" y="{yy+3:.1f}" text-anchor="end" font-family="{FONT_STACK}" '
                    f'font-size="8.5" fill="#5f8fa3">{label}</text>')
    dots = []
    for i, (a, b) in enumerate(pts):
        if values[i] > 0:
            dots.append(f'<circle class="dot" cx="{a:.1f}" cy="{b:.1f}" r="2.5" fill="{color}" '
                        f'style="animation-delay:{1.4 + i*0.02:.2f}s"/>')
    labels = [(0, dates[0]), (len(dates) // 2, dates[len(dates) // 2]), (len(dates) - 1, dates[-1])]
    xlabels = "".join(
        f'<text x="{px0 + (px1-px0)*i/n:.1f}" y="{py1+17:.1f}" text-anchor="middle" '
        f'font-family="{FONT_STACK}" font-size="8.5" fill="#5f8fa3">{esc(lbl)}</text>'
        for i, lbl in labels)
    return f"""<g data-chart="{esc(key)}" data-values="{','.join(str(v) for v in values)}">
  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="#061626" fill-opacity=".72"
        stroke="#22d3ee" stroke-opacity=".14"/>
  <text x="{x+18}" y="{y+27}" font-family="{FONT_STACK}" font-size="12.5" font-weight="700"
        letter-spacing="1.1" fill="#bdeff9">{esc(title)}</text>
  <text x="{x+18}" y="{y+44}" font-family="{FONT_STACK}" font-size="9" fill="#5f8fa3">{esc(subtitle)}</text>
  {''.join(grid)}
  <path d="{area}" fill="{color}" opacity=".1"/>
  <path d="{path}" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round"
        stroke-linejoin="round" class="draw" style="--len:{seg:.0f}px"/>
  {''.join(dots)}
  {xlabels}
  <text x="{x+w-18}" y="{y+h-14}" text-anchor="end" font-family="{FONT_STACK}" font-size="8.5"
        fill="#7faece">{esc(empty_note)}</text>
  <text x="{x+w-18}" y="{y+27}" text-anchor="end" font-family="{FONT_STACK}" font-size="10"
        fill="{color}" font-weight="600">{esc(value_label)}</text>
</g>"""


def donut_svg(x: float, y: float, w: float, h: float, *, key: str, title: str, rows: list[dict],
              center_top: str, center_sub: str, note: str) -> str:
    cx, cy, r = x + 82, y + 108, 50
    total = sum(row["value"] for row in rows) or 1
    C = 2 * math.pi * r
    offset = 0.0
    slices = []
    legend = []
    for i, row in enumerate(rows):
        frac = row["value"] / total
        col = row["color"]
        if frac > 0:
            slices.append(
                f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="{col}" stroke-width="17" '
                f'stroke-dasharray="{frac*C:.2f} {C-frac*C:.2f}" stroke-dashoffset="{-offset*C:.2f}" '
                f'transform="rotate(-90 {cx} {cy})" stroke-linecap="butt"/>')
        legend.append(
            f'<circle cx="{x+168}" cy="{y+112+i*25:.1f}" r="3.4" fill="{col}"/>'
            f'<text x="{x+178}" y="{y+115.5+i*25:.1f}" font-family="{FONT_STACK}" font-size="10.5" '
            f'fill="#c9ecf6">{esc(row["label"])}</text>'
            f'<text x="{x+w-22}" y="{y+115.5+i*25:.1f}" text-anchor="end" font-family="{FONT_STACK}" '
            f'font-size="10.5" font-weight="600" fill="{col}">{row["pct"]:.0f}%</text>')
        offset += frac
    slices_attr = "|".join(f"{row.get('name', row['label'])}:{row['value']}" for row in rows)
    return f"""<g data-donut="{esc(key)}" data-slices="{esc(slices_attr)}">
  <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="18" fill="#061626" fill-opacity=".72"
        stroke="#22d3ee" stroke-opacity=".14"/>
  <text x="{x+18}" y="{y+27}" font-family="{FONT_STACK}" font-size="12.5" font-weight="700"
        letter-spacing="1.1" fill="#bdeff9">{esc(title)}</text>
  <circle cx="{cx}" cy="{cy}" r="{r}" fill="none" stroke="#0f3a50" stroke-width="17"/>
  {''.join(slices)}
  <text x="{cx}" y="{cy+2}" text-anchor="middle" font-family="{FONT_STACK}" font-size="15" font-weight="700"
        fill="#e8fbff">{esc(center_top)}</text>
  <text x="{cx}" y="{cy+17}" text-anchor="middle" font-family="{FONT_STACK}" font-size="8"
        letter-spacing="1" fill="#6f9cae">{esc(center_sub)}</text>
  {''.join(legend)}
  <text x="{x+w-22}" y="{y+h-14}" text-anchor="end" font-family="{FONT_STACK}" font-size="8.5"
        fill="#5f8fa3">{esc(note)}</text>
</g>"""


def render_stats(data: dict) -> str:
    W, H = 1000, 680
    tiles = data["tiles"]
    daily = data["contributions"]["last30"]
    cumulative = data["forks"]["cumulative30"]
    dvals = [d["count"] for d in daily]
    cvals = [d["count"] for d in cumulative]
    dlabels = [datetime.strptime(d["date"], "%Y-%m-%d").strftime("%b ") + str(datetime.strptime(d["date"], "%Y-%m-%d").day) for d in daily]
    clabels = [datetime.strptime(d["date"], "%Y-%m-%d").strftime("%b ") + str(datetime.strptime(d["date"], "%Y-%m-%d").day) for d in cumulative]

    defs = common_defs(W, H, seed=23) + """
  <style>
  .draw{stroke-dasharray:var(--len);stroke-dashoffset:var(--len);animation:draw 1.7s cubic-bezier(.3,.7,.2,1) .35s forwards}
  @keyframes draw{to{stroke-dashoffset:0}}
  .dot{opacity:0;animation:dotIn .35s ease-out both}
  @keyframes dotIn{from{opacity:0;transform:scale(.2)}to{opacity:1;transform:scale(1)}}
  .tile{opacity:0;animation:tileIn .55s ease-out both}
  @keyframes tileIn{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
  </style>"""

    tile_data = [
        ("Stars earned", tiles["stars"], "star"),
        ("Forks", tiles["forks"], "fork"),
        ("Followers", tiles["followers"], "people"),
        ("Contributions · 1y", tiles["contributions"], "activity"),
        ("Public repos", tiles["repos"], "book"),
    ]
    tile_svg = []
    for i, (label, value, icon) in enumerate(tile_data):
        x = 32 + i * 190
        y = 32
        tile_svg.append(f"""
  <g class="tile" data-stat="{esc(label)}" data-value="{value}" style="animation-delay:{i*.07:.2f}s">
    <rect x="{x}" y="{y}" width="176" height="96" rx="16" fill="#071a2b" fill-opacity=".78"
          stroke="#22d3ee" stroke-opacity=".16"/>
    {tile_icon(icon, x+17, y+18)}
    <text x="{x+44}" y="{y+31}" font-family="{FONT_STACK}" font-size="8.5" letter-spacing="1.1"
          fill="#6f9cae">{esc(label.upper())}</text>
    <text x="{x+17}" y="{y+76}" font-family="{FONT_STACK}" font-size="31" font-weight="700"
          fill="url(#textGrad)">{fmt(value)}</text>
    <circle cx="{x+160}" cy="{y+18}" r="2" fill="#22d3ee" opacity=".55"/>
  </g>""")

    contrib_total_30 = sum(dvals)
    daily_note = (f"{fmt(contrib_total_30)} public contribution{'s' if contrib_total_30 != 1 else ''} in this window"
                  if contrib_total_30 else "A quiet month — no public contributions in this window")
    forks_note = (f"{fmt(data['forks']['total'])} forks across {tiles['repos']} public repos"
                  if data['forks']['total'] else "No forks yet — the flat line is the real data")

    # Donut data: top two + other, using exactly three safe colours.
    langrows = data["languages"]
    ltop = langrows[:2]
    lother = sum(r["bytes"] for r in langrows[2:])
    lang_slices = [{"name": r["name"], "label": f"{r['name']} · {fmt(r['bytes'])} B", "value": r["bytes"],
                    "pct": r["pct"], "color": CHART[i]} for i, r in enumerate(ltop)]
    if lother:
        other_names = ", ".join(r["name"] for r in langrows[2:])
        lang_slices.append({"name": "Other", "label": f"Other ({other_names}) · {fmt(lother)} B",
                            "value": lother,
                            "pct": lother / max(1, sum(r["bytes"] for r in langrows)) * 100,
                            "color": CHART[2]})
    positive_stars = [r for r in data["stars_by_repo"] if r["stars"] > 0]
    star_rows = []
    for i, r in enumerate(positive_stars[:2]):
        star_rows.append({"name": r["name"], "label": r["name"], "value": r["stars"],
                          "pct": (r["stars"] / max(1, tiles["stars"]) * 100), "color": CHART[i]})
    other_stars = sum(r["stars"] for r in positive_stars[2:])
    if other_stars:
        star_rows.append({"name": "Other",
                          "label": f"Other ({len(positive_stars) - 2} repos)",
                          "value": other_stars,
                          "pct": other_stars / max(1, tiles["stars"]) * 100, "color": CHART[2]})
    total_bytes = sum(r["bytes"] for r in langrows)

    body = f"""<g clip-path="url(#cardclip)">
  {bg_layer(W, H)}
  {stars_and_bokeh()}
  {''.join(tile_svg)}
  {chart_svg(32, 150, 458, 272, key="daily", title="DAILY CONTRIBUTIONS", subtitle="Public contributions · last 30 days",
             values=dvals, dates=dlabels, color=CHART[0], empty_note=daily_note,
             value_label=f"{fmt(contrib_total_30)} total")}
  {chart_svg(510, 150, 458, 272, key="forks", title="CUMULATIVE FORKS", subtitle="Forks across public repositories · last 30 days",
             values=cvals, dates=clabels, color=CHART[2], empty_note=forks_note,
             value_label=f"{fmt(data['forks']['total'])} total")}
  {donut_svg(32, 442, 458, 196, key="languages", title="LANGUAGES BY BYTES", rows=lang_slices,
             center_top=fmt(total_bytes), center_sub="BYTES", note="Public, non-fork repositories except this one")}
  {donut_svg(510, 442, 458, 196, key="stars", title="STARS BY REPOSITORY", rows=star_rows,
             center_top=str(tiles["stars"]), center_sub="STARS", note="Most-starred public repositories")}
  <text x="32" y="666" font-family="{FONT_STACK}" font-size="8.5" fill="#5f8fa3">
    Live GitHub data · refreshed {esc(datetime.fromisoformat(data['fetched_at']).strftime('%b %d, %Y'))}
  </text>
  <text x="968" y="666" text-anchor="end" font-family="{FONT_STACK}" font-size="8.5" fill="#5f8fa3">
    {esc(data['source'])}
  </text>
</g>"""
    return svg_doc(W, H, "Narendra Kotti — GitHub statistics",
                   "Five real stat tiles, 30-day contribution and fork line charts, and language and star donuts.",
                   defs, body)


# Headers, divider, footer -------------------------------------------------

def render_header(number: str, title: str, subtitle: str, seed: int) -> str:
    W, H = 1000, 112
    defs = common_defs(W, H, seed=seed) + """
  <style>
  .title-glow{animation:breathe 6s ease-in-out infinite}
  </style>"""
    size = fit_size(title, 30, 700, True, 22)
    body = f"""<g clip-path="url(#cardclip)">
  {bg_layer(W, H)}
  {stars_and_bokeh()}
  <text x="56" y="68" font-family="{FONT_STACK}" font-size="{size:.1f}" font-weight="700"
        fill="url(#textGrad)" filter="url(#tglow)" class="title-glow">{esc(title)}</text>
  <text x="58" y="89" font-family="{FONT_STACK}" font-size="11" letter-spacing="1.2"
        fill="#6f9cae">{esc(subtitle)}</text>
  <rect x="56" y="42" width="26" height="2" rx="1" fill="#67e8f9"/>
  <text x="946" y="86" text-anchor="end" font-family="{FONT_STACK}" font-size="70" font-weight="700"
        fill="#22d3ee" opacity=".08" letter-spacing="-4">{esc(number)}</text>
  <circle cx="900" cy="42" r="2" fill="#67e8f9" opacity=".5"/>
  <circle cx="914" cy="49" r="1.4" fill="#3b82f6" opacity=".55"/>
  <circle cx="891" cy="54" r="1.1" fill="#a5f3fc" opacity=".6"/>
</g>"""
    return svg_doc(W, H, f"{title} — section header", f"Section {number}: {title}. {subtitle}.",
                   defs, body)


def render_divider(seed: int = 5) -> str:
    W, H = 1000, 34
    defs = f"""<defs>
  <linearGradient id="lineGrad" x1="0" y1="0" x2="1" y2="0">
    <stop offset="0" stop-color="#22d3ee" stop-opacity="0"/>
    <stop offset=".2" stop-color="#22d3ee" stop-opacity=".65"/>
    <stop offset=".5" stop-color="#3b82f6" stop-opacity=".85"/>
    <stop offset=".8" stop-color="#22d3ee" stop-opacity=".65"/>
    <stop offset="1" stop-color="#3b82f6" stop-opacity="0"/>
  </linearGradient>
  <radialGradient id="divGlow" cx=".5" cy=".5" r=".5">
    <stop offset="0" stop-color="#22d3ee" stop-opacity=".55"/>
    <stop offset="1" stop-color="#22d3ee" stop-opacity="0"/>
  </radialGradient>
  <filter id="blur6"><feGaussianBlur stdDeviation="3"/></filter>
  <style>
  .runner{{animation:travel 8s linear infinite}}
  @keyframes travel{{0%{{transform:translateX(0);opacity:0}}8%{{opacity:1}}92%{{opacity:1}}100%{{transform:translateX(860px);opacity:0}}}}
  .pulse{{animation:pulse 4.5s ease-in-out infinite}}
  @keyframes pulse{{0%,100%{{opacity:.4}}50%{{opacity:1}}}}
  @media (prefers-reduced-motion: reduce){{*{{animation:none!important}}}}
  </style>
</defs>"""
    body = f"""<rect x="0" y="0" width="{W}" height="{H}" rx="17" fill="#030c18"/>
<rect x="38" y="16" width="924" height="1.4" fill="url(#lineGrad)"/>
<ellipse cx="500" cy="17" rx="70" ry="10" fill="url(#divGlow)" filter="url(#blur6)" class="pulse"/>
<g class="runner"><circle cx="70" cy="16.7" r="2.2" fill="#a5f3fc"/><circle cx="80" cy="16.7" r="1" fill="#22d3ee" opacity=".5"/></g>
<g class="runner" style="animation-delay:-3.1s"><circle cx="120" cy="16.7" r="1.7" fill="#67e8f9"/></g>
<g class="runner" style="animation-delay:-5.7s"><circle cx="60" cy="16.7" r="1.2" fill="#93c5fd"/></g>
<circle cx="500" cy="16.7" r="2.4" fill="#67e8f9" opacity=".85"/>
<circle cx="500" cy="16.7" r="6" fill="none" stroke="#22d3ee" stroke-opacity=".35"/>
<circle cx="42" cy="16.7" r="1.2" fill="#22d3ee" opacity=".6"/>
<circle cx="958" cy="16.7" r="1.2" fill="#3b82f6" opacity=".6"/>"""
    return svg_doc(W, H, "Divider", "A soft glowing divider made of light dots.", defs, body)


def render_footer(data: dict) -> str:
    W, H = 1000, 166
    defs = common_defs(W, H, seed=41)
    tagline = PROFILE["tagline"]
    size = fit_size(tagline, 30, 820, True, 20)
    date = datetime.fromisoformat(data["fetched_at"]).strftime("%b %d, %Y")
    body = f"""<g clip-path="url(#cardclip)">
  {bg_layer(W, H)}
  {stars_and_bokeh()}
  <text x="500" y="58" text-anchor="middle" font-family="{FONT_STACK}" font-size="{size:.1f}"
        font-weight="700" fill="url(#textGrad)" filter="url(#tglow)" letter-spacing="1.4">{esc(tagline)}</text>
  <text x="500" y="90" text-anchor="middle" font-family="{FONT_STACK}" font-size="13"
        fill="#b9eaf6">{esc(PROFILE['name'])} · {esc(PROFILE['role'])}</text>
  <text x="500" y="111" text-anchor="middle" font-family="{FONT_STACK}" font-size="10.5"
        fill="#6f9cae">{esc(PROFILE['extra'])}</text>
  <g opacity=".9">
    <circle cx="330" cy="133" r="2.2" fill="#67e8f9"/>
    <text x="340" y="136.5" font-family="{FONT_STACK}" font-size="9.5"
        fill="#8fd8ec">github.com/Nari053</text>
    <circle cx="512" cy="133" r="2.2" fill="#3b82f6"/>
    <text x="522" y="136.5" font-family="{FONT_STACK}" font-size="9.5" fill="#8fd8ec">linkedin.com/in/narendra-kotti</text>
  </g>
  <text x="500" y="155" text-anchor="middle" font-family="{FONT_STACK}" font-size="7.8"
        letter-spacing="1.1" fill="#477286">REAL GITHUB DATA · REFRESHED {esc(date.upper())}</text>
</g>"""
    return svg_doc(W, H, "Footer — Code. Innovate. Educate.",
                   "A glowing footer with Narendra Kotti's tagline, role, school and profile links.",
                   defs, body)


def render_readme() -> str:
    gh = ("https://img.shields.io/badge/GitHub-Nari053-0e7490"
          "?style=for-the-badge&amp;logo=github&amp;logoColor=white")
    li = ("https://img.shields.io/badge/LinkedIn-Narendra%20Kotti-0891b2"
          "?style=for-the-badge&amp;logo=linkedin&amp;logoColor=white")
    return f"""<!-- Generated by build.py. Do not edit by hand. -->
<div align="center">
  <img src="assets/hero.svg" width="100%" alt="Narendra Kotti — glowing dot portrait, Full-Stack Developer, AI integration, Software Engineer, with the tagline Code. Innovate. Educate.">
</div>

<p align="center">
  <a href="https://github.com/Nari053"><img src="{gh}" alt="GitHub: Nari053"></a>
  <a href="https://www.linkedin.com/in/narendra-kotti/"><img src="{li}" alt="LinkedIn: Narendra Kotti"></a>
</p>

<img src="assets/divider.svg" width="100%" alt="Decorative glowing section divider">

<img src="assets/header-about.svg" width="100%" alt="About">
<img src="assets/about.svg" width="100%" alt="Narendra Kotti's swinging ID card and his four most-starred public repositories">

<img src="assets/divider.svg" width="100%" alt="Decorative glowing section divider">

<img src="assets/header-stats.svg" width="100%" alt="GitHub stats">
<img src="assets/stats.svg" width="100%" alt="Real GitHub statistics: stars, forks, followers, contributions, repositories, 30-day charts and language donuts">

<img src="assets/divider.svg" width="100%" alt="Decorative glowing section divider">

<img src="assets/footer.svg" width="100%" alt="Code. Innovate. Educate. — Narendra Kotti, JNTU Narasaraopet">
"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    data = load_data()
    meta = make_assets()

    files = {
        "hero.svg": render_hero(data, meta),
        "about.svg": render_about(data, meta),
        "stats.svg": render_stats(data),
        "header-about.svg": render_header("01", "About", "The person behind the dots", 31),
        "header-stats.svg": render_header("02", "GitHub Stats", "Real numbers, refreshed daily", 37),
        "divider.svg": render_divider(),
        "footer.svg": render_footer(data),
    }
    for name, content in files.items():
        (ASSETS / name).write_text(content, encoding="utf-8")
        print(f"  {name}: {len(content.encode('utf-8'))/1024:.0f} KB")
    (ROOT / "README.md").write_text(render_readme(), encoding="utf-8")
    print(f"  README.md written · {data['tiles']['repos']} repos · "
          f"{data['tiles']['contributions']} contributions · {meta['intro_count']} intro dots")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
