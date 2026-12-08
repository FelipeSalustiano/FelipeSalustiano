#!/usr/bin/env python3
"""Generates the animated SVG assets of the GitHub profile README.

Outputs (in ./assets):
  banner.svg        animated terminal with a pixel-art name and the six Infinity Stones
  profile-scan.svg  "profile scan" terminal: dot-matrix avatar + live GitHub stats
  stats-card.svg    aurora glass card with the main numbers
  contrib-graph.svg animated contribution heatmap (needs a token for the GraphQL API)

Environment variables (all optional):
  GH_USER      GitHub login (default: the repository owner)
  GH_TOKEN     token used for the API (in Actions: ${{ secrets.GITHUB_TOKEN }})
  AVATAR_FILE  local image to use instead of downloading the avatar
  PREVIEW=1    use sample numbers instead of calling the API (layout tests)
  STATIC=1     final frame only, no animations (screenshots)

Only the standard library plus Pillow (optional, for the avatar) are used.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
import io
import itertools
import json
import math
import os
import random
import sys
import urllib.request
from collections import Counter
from pathlib import Path

# ------------------------------------------------------------------ config
USER = os.getenv("GH_USER") or os.getenv("GITHUB_REPOSITORY_OWNER") or "FelipeSalustiano"
TOKEN = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
NAME = "Felipe Salustiano Moreira"
SHORT_NAME = "Felipe Salustiano"
BANNER_WORD = "FELIPE"
TAGLINE = "Data Engineer · Marvel Fan · Pipeline Builder"
ROLE = "Junior Data Engineer @ Capgemini"
STATUS = "Building | Learning | Shipping"
DEFAULT_LANGS = ["Python", "SQL", "PySpark"]
PILLS = ["Python", "PySpark", "SQL", "Airflow", "Databricks", "Docker"]

RED, GOLD, DARK_RED = "#E62429", "#F0B90B", "#6b1519"
BG, PANEL, INK, DIM = "#0a0e13", "#0e141b", "#e6edf3", "#8b9bb0"
STONES = ["#2D9CDB", "#F0B90B", "#E62429", "#9B51E0", "#2ECC71", "#F2994A"]  # space, mind, reality, power, time, soul
FONT = "ui-monospace,SFMono-Regular,Menlo,Consolas,'DejaVu Sans Mono','Liberation Mono',monospace"

ANIM = os.getenv("STATIC") != "1"
PREVIEW = os.getenv("PREVIEW") == "1"
OUT = Path(os.getenv("OUT_DIR", "assets"))

_ids = itertools.count(1)


def uid(prefix: str = "i") -> str:
    return f"{prefix}{next(_ids)}"


def esc(s) -> str:
    return html.escape(str(s), quote=True)


# ------------------------------------------------------------------ data
def http(url: str, data: bytes | None = None, auth: bool = True, timeout: int = 20) -> bytes:
    headers = {"User-Agent": "profile-generator", "Accept": "application/vnd.github+json"}
    if auth and TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    if data is not None:
        headers["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers), timeout=timeout) as r:
        return r.read()


def api(path: str):
    return json.loads(http("https://api.github.com" + path))


def sample_calendar() -> list[list[dict]]:
    rnd = random.Random(7)
    today = dt.date.today()
    start = today - dt.timedelta(days=today.weekday() + 1 + 52 * 7)
    weeks = []
    for w in range(53):
        week = []
        for d in range(7):
            day = start + dt.timedelta(days=w * 7 + d)
            if day > today:
                break
            busy = rnd.random() < (0.35 if d in (0, 6) else 0.7)
            week.append({"date": day.isoformat(), "count": rnd.choice([1, 2, 3, 5, 8, 12]) if busy else 0})
        weeks.append(week)
    return weeks


def load_data() -> dict:
    d = {"repos": None, "stars": None, "followers": None, "languages": [], "calendar": None,
         "total": None, "active": None, "avatar": None}
    if PREVIEW:
        d.update(repos=14, stars=9, followers=37, languages=["Python", "Java", "TypeScript", "JavaScript"])
        d["calendar"] = sample_calendar()
    else:
        avatar_url = None
        try:
            u = api(f"/users/{USER}")
            d["repos"], d["followers"], avatar_url = u["public_repos"], u["followers"], u.get("avatar_url")
            repos, page = [], 1
            while True:
                chunk = api(f"/users/{USER}/repos?per_page=100&type=owner&page={page}")
                repos += chunk
                if len(chunk) < 100:
                    break
                page += 1
            own = [r for r in repos if not r["fork"]]
            d["stars"] = sum(r["stargazers_count"] for r in own)
            langs: Counter = Counter()
            for r in own[:40]:
                try:
                    langs.update(json.loads(http(r["languages_url"])))
                except Exception:
                    pass
            d["languages"] = [k for k, _ in langs.most_common(3)]
        except Exception as e:  # rate limit, no network...
            print(f"[warn] REST API failed: {e}", file=sys.stderr)
        if TOKEN:
            try:
                q = {"query": "query($l:String!){user(login:$l){contributionsCollection{contributionCalendar{"
                              "weeks{contributionDays{date contributionCount}}}}}}", "variables": {"l": USER}}
                res = json.loads(http("https://api.github.com/graphql", json.dumps(q).encode()))
                weeks = res["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
                d["calendar"] = [[{"date": x["date"], "count": x["contributionCount"]} for x in w["contributionDays"]] for w in weeks]
            except Exception as e:
                print(f"[warn] GraphQL failed: {e}", file=sys.stderr)
        if avatar_url and not os.getenv("AVATAR_FILE"):
            try:
                d["avatar"] = http(avatar_url + ("&" if "?" in avatar_url else "?") + "s=240", auth=False)
            except Exception as e:
                print(f"[warn] avatar failed: {e}", file=sys.stderr)
    if os.getenv("AVATAR_FILE"):
        d["avatar"] = Path(os.environ["AVATAR_FILE"]).read_bytes()
    if d["calendar"]:
        days = [x["count"] for w in d["calendar"] for x in w]
        d["total"], d["active"] = sum(days), sum(1 for c in days if c > 0)
    return d


def fmt(n) -> str:
    return "—" if n is None else f"{n:,}".replace(",", ".")


# ------------------------------------------------------------------ svg helpers
def fade_g(content: str, begin: float, dur: float = 0.5) -> str:
    if not ANIM:
        return f"<g>{content}</g>"
    return (f'<g opacity="0">{content}<animate attributeName="opacity" from="0" to="1" '
            f'begin="{begin:.2f}s" dur="{dur}s" fill="freeze"/></g>')


def typed(x, y, markup: str, plain: str, fs: float, fill: str, begin: float, speed: float = 0.04,
          weight: str = "normal", cursor: bool = False) -> str:
    n, cw = max(len(plain), 1), fs * 0.6
    w = n * cw
    attrs = (f'x="{x}" y="{y}" font-size="{fs}" fill="{fill}" font-weight="{weight}" '
             f'textLength="{w:.1f}" lengthAdjust="spacing" xml:space="preserve"')
    if not ANIM:
        return f"<text {attrs}>{markup}</text>"
    cid = uid("c")
    values = ";".join(f"{i * cw:.1f}" for i in range(n + 1))
    dur = max(n * speed, 0.1)
    out = (f'<clipPath id="{cid}"><rect x="{x}" y="{y - fs}" width="0" height="{fs * 1.7:.1f}">'
           f'<animate attributeName="width" values="{values}" calcMode="discrete" begin="{begin:.2f}s" '
           f'dur="{dur:.2f}s" fill="freeze"/></rect></clipPath>'
           f'<text {attrs} clip-path="url(#{cid})">{markup}</text>')
    if cursor:
        out += (f'<rect x="{x + w + 3:.1f}" y="{y - fs + 2}" width="{fs * 0.55:.1f}" height="{fs * 1.1:.1f}" fill="{GOLD}" opacity="0">'
                f'<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;0.01;0.5;1" dur="1s" '
                f'begin="{begin + dur:.2f}s" repeatCount="indefinite"/></rect>')
    return out


def window(W: int, H: int, title: str, inner: str, defs: str = "") -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">
<defs>
  <linearGradient id="gw" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{RED}"/><stop offset=".5" stop-color="{GOLD}"/><stop offset="1" stop-color="#9B51E0"/></linearGradient>
  <pattern id="lines" width="4" height="4" patternUnits="userSpaceOnUse"><rect width="4" height="1" fill="#fff" opacity=".035"/></pattern>
  {defs}
</defs>
<rect x="0" y="0" width="{W}" height="{H}" rx="16" fill="{BG}"/>
<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="15" fill="none" stroke="url(#gw)" stroke-opacity=".7" stroke-width="1.4"/>
<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="15" fill="url(#lines)"/>
<line x1="1" y1="40" x2="{W - 1}" y2="40" stroke="#ffffff" stroke-opacity=".08"/>
<circle cx="26" cy="21" r="6" fill="{RED}"/><circle cx="46" cy="21" r="6" fill="{GOLD}"/><circle cx="66" cy="21" r="6" fill="#39414d"/>
<text x="{W / 2}" y="25" text-anchor="middle" font-size="12" fill="{DIM}">{esc(title)}</text>
{inner}
</svg>
'''


# ------------------------------------------------------------------ pixel font (5x7)
GLYPHS = {
    "A": ".###.|#...#|#...#|#####|#...#|#...#|#...#", "B": "####.|#...#|#...#|####.|#...#|#...#|####.",
    "C": ".###.|#...#|#....|#....|#....|#...#|.###.", "D": "####.|#...#|#...#|#...#|#...#|#...#|####.",
    "E": "#####|#....|#....|####.|#....|#....|#####", "F": "#####|#....|#....|####.|#....|#....|#....",
    "G": ".###.|#...#|#....|#.###|#...#|#...#|.####", "H": "#...#|#...#|#...#|#####|#...#|#...#|#...#",
    "I": "#####|..#..|..#..|..#..|..#..|..#..|#####", "J": "..###|...#.|...#.|...#.|...#.|#..#.|.##..",
    "K": "#...#|#..#.|#.#..|##...|#.#..|#..#.|#...#", "L": "#....|#....|#....|#....|#....|#....|#####",
    "M": "#...#|##.##|#.#.#|#.#.#|#...#|#...#|#...#", "N": "#...#|##..#|#.#.#|#..##|#...#|#...#|#...#",
    "O": ".###.|#...#|#...#|#...#|#...#|#...#|.###.", "P": "####.|#...#|#...#|####.|#....|#....|#....",
    "Q": ".###.|#...#|#...#|#...#|#.#.#|#..#.|.##.#", "R": "####.|#...#|#...#|####.|#.#..|#..#.|#...#",
    "S": ".####|#....|#....|.###.|....#|....#|####.", "T": "#####|..#..|..#..|..#..|..#..|..#..|..#..",
    "U": "#...#|#...#|#...#|#...#|#...#|#...#|.###.", "V": "#...#|#...#|#...#|#...#|#...#|.#.#.|..#..",
    "W": "#...#|#...#|#...#|#.#.#|#.#.#|##.##|#...#", "X": "#...#|#...#|.#.#.|..#..|.#.#.|#...#|#...#",
    "Y": "#...#|#...#|.#.#.|..#..|..#..|..#..|..#..", "Z": "#####|....#|...#.|..#..|.#...|#....|#####",
    " ": ".....|.....|.....|.....|.....|.....|.....",
}


# ------------------------------------------------------------------ banner
def svg_banner() -> str:
    W, H = 900, 310
    cell, pitch = 13, 16
    x0, y0 = 52, 96
    word = BANNER_WORD.upper()
    letter_w = 5 * pitch + pitch  # glyph + 1 blank column
    total_w = len(word) * letter_w - pitch
    gx = uid("g")
    cells = []
    for li, ch in enumerate(word):
        rows = GLYPHS.get(ch, GLYPHS[" "]).split("|")
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                if v != "#":
                    continue
                gcol = li * 6 + c
                x, y = x0 + li * letter_w + c * pitch, y0 + r * pitch
                if ANIM:
                    begin = 0.9 + gcol * 0.03 + r * 0.02
                    cells.append(
                        f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" fill="url(#{gx})" opacity="0">'
                        f'<animate attributeName="opacity" from="0" to="1" begin="{begin:.2f}s" dur="0.25s" fill="freeze"/>'
                        f'<animate attributeName="fill-opacity" values="1;.62;1" dur="3.4s" begin="{begin + 1.5 + gcol * 0.05:.2f}s" repeatCount="indefinite"/></rect>')
                else:
                    cells.append(f'<rect x="{x}" y="{y}" width="{cell}" height="{cell}" rx="3" fill="url(#{gx})"/>')
    # Infinity stones: hexagon that slowly rotates, each stone pulsing
    cx, cy, R = 770, 165, 66
    stones = [f'<polygon points="{" ".join(f"{cx + R * math.cos(math.radians(-90 + 60 * i)):.1f},{cy + R * math.sin(math.radians(-90 + 60 * i)):.1f}" for i in range(6))}" '
              f'fill="none" stroke="#fff" stroke-opacity=".13"/>',
              f'<circle cx="{cx}" cy="{cy}" r="{R - 14}" fill="none" stroke="#fff" stroke-opacity=".06" stroke-dasharray="2 6"/>']
    for i, col in enumerate(STONES):
        sx, sy = cx + R * math.cos(math.radians(-90 + 60 * i)), cy + R * math.sin(math.radians(-90 + 60 * i))
        pulse = (f'<animate attributeName="r" values="9;13;9" dur="2.6s" begin="{i * 0.43:.2f}s" repeatCount="indefinite"/>' if ANIM else "")
        stones.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="11" fill="{col}" filter="url(#glow)">{pulse}</circle>'
                      f'<circle cx="{sx - 3:.1f}" cy="{sy - 3:.1f}" r="3" fill="#fff" fill-opacity=".55"/>')
    spin = (f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="48s" repeatCount="indefinite"/>' if ANIM else "")
    stone_g = f'<g>{"".join(stones)}{spin}</g>'
    core = f'<circle cx="{cx}" cy="{cy}" r="5" fill="{GOLD}" filter="url(#glow)"/>'

    prompt = typed(30, 76, f'<tspan fill="{RED}">$</tspan> ./assemble --hero --name "{esc(SHORT_NAME)}"',
                   f'$ ./assemble --hero --name "{SHORT_NAME}"', 15, "#c9d1d9", 0.3, 0.03)
    tag = typed(30, 262, f'<tspan fill="{RED}">&gt;</tspan> {esc(TAGLINE)}', f"> {TAGLINE}", 17, GOLD, 3.9, 0.035, cursor=True)
    status = fade_g(f'<text x="30" y="291" font-size="11" fill="{DIM}">status: <tspan fill="#2ECC71">online</tspan>  ·  six stones loaded  ·  pipelines running</text>', 4.8)
    defs = (f'<linearGradient id="{gx}" gradientUnits="userSpaceOnUse" x1="{x0}" y1="0" x2="{x0 + total_w}" y2="0">'
            f'<stop offset="0" stop-color="{RED}"/><stop offset=".55" stop-color="#ff7a3d"/><stop offset="1" stop-color="{GOLD}"/></linearGradient>'
            '<filter id="glow" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="4" result="b"/>'
            '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>')
    return window(W, H, "felipe@earth-616: ~/assemble", prompt + "".join(cells) + stone_g + core + tag + status, defs)


# ------------------------------------------------------------------ dot-matrix avatar
def dot_avatar(avatar: bytes | None, cx: float, cy: float, R: float, n: int, begin: float) -> str:
    grid = [[0.0] * n for _ in range(n)]
    ok = False
    if avatar:
        try:
            from PIL import Image, ImageOps
            im = ImageOps.autocontrast(ImageOps.fit(Image.open(io.BytesIO(avatar)).convert("L"), (n, n)), cutoff=2)
            px = im.load()
            grid = [[px[i, j] / 255 for i in range(n)] for j in range(n)]
            ok = True
        except Exception as e:
            print(f"[warn] dot avatar failed: {e}", file=sys.stderr)
    step = 2 * R / n
    mid = (n - 1) / 2
    rows = []
    for j in range(n):
        dots = []
        for i in range(n):
            dx, dy = i - mid, j - mid
            dist = math.hypot(dx, dy)
            if dist > n / 2 - 0.3:
                continue
            if ok:
                b = grid[j][i]
            else:  # fallback: radar / ripple pattern
                b = max(0.0, 0.55 + 0.45 * math.sin(dist * 0.9) * (1 - dist / (n / 2)) - 0.12 * (dist / (n / 2)))
            px_, py_ = cx - R + (i + .5) * step, cy - R + (j + .5) * step
            if b < 0.1:
                dots.append(f'<circle cx="{px_:.1f}" cy="{py_:.1f}" r="0.8" fill="{DARK_RED}" fill-opacity=".7"/>')
                continue
            if ok:
                b = b ** 0.85
            r = 0.55 + b * (step / 2 - 0.3)
            t = min(1.0, b * 1.15)
            col = "#%02x%02x%02x" % tuple(int(a + (c - a) * t) for a, c in zip((0x6b, 0x15, 0x19), (0xF0, 0xB9, 0x0B)))
            dots.append(f'<circle cx="{px_:.1f}" cy="{py_:.1f}" r="{r:.2f}" fill="{col}"/>')
        if dots:
            rows.append(fade_g("".join(dots), begin + j * 0.03, 0.4))
    return "".join(rows)


# ------------------------------------------------------------------ profile scan
def svg_scan(d: dict) -> str:
    W, H = 900, 450
    langs = ", ".join(d["languages"] or DEFAULT_LANGS)
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows = [("Subject", NAME), ("Handle", f"@{USER}"), ("Role", ROLE), ("Status", STATUS), ("Languages", langs),
            ("Repositories", fmt(d["repos"])), ("Contributions", f'{fmt(d["total"])} (last year)' if d["total"] is not None else "—"),
            ("Stars", fmt(d["stars"])), ("Followers", fmt(d["followers"])), ("Active days", fmt(d["active"])),
            ("Contact", f"github.com/{USER}")]
    lx, ly, lw, lh = 30, 62, 300, 360
    rx, rw = 350, 520
    inner = []
    # panels
    inner.append(f'<rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="12" fill="{PANEL}" stroke="{GOLD}" stroke-opacity=".28"/>')
    inner.append(f'<rect x="{rx}" y="{ly}" width="{rw}" height="{lh}" rx="12" fill="{PANEL}" stroke="{GOLD}" stroke-opacity=".28"/>')
    inner.append(f'<text x="{lx + 18}" y="{ly + 26}" font-size="11" fill="{GOLD}" letter-spacing="3">VISUAL.MAP</text>')
    inner.append(f'<text x="{rx + 20}" y="{ly + 26}" font-size="11" fill="{GOLD}" letter-spacing="3">SYSTEM.INFO</text>')
    live = (f'<circle cx="{rx + rw - 66}" cy="{ly + 22}" r="4" fill="{RED}">' +
            ('<animate attributeName="opacity" values="1;.15;1" dur="1.4s" repeatCount="indefinite"/>' if ANIM else "") + '</circle>'
            f'<text x="{rx + rw - 56}" y="{ly + 26}" font-size="11" fill="{RED}" letter-spacing="2">LIVE</text>')
    inner.append(live)
    # avatar dots
    inner.append(dot_avatar(d["avatar"], lx + lw / 2, ly + lh / 2 + 10, 122, 42, 0.5))
    # scanline
    if ANIM:
        cid = uid("c")
        inner.append(f'<clipPath id="{cid}"><rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="12"/></clipPath>'
                     f'<g clip-path="url(#{cid})"><rect x="{lx}" y="{ly}" width="{lw}" height="46" fill="url(#scan)" opacity=".9">'
                     f'<animateTransform attributeName="transform" type="translate" values="0,-46;0,{lh}" dur="3.6s" repeatCount="indefinite"/></rect></g>')
    # rows
    for i, (k, v) in enumerate(rows):
        y = ly + 60 + i * 25.5
        b = 0.8 + i * 0.3
        inner.append(fade_g(f'<line x1="{rx + 18}" y1="{y + 9:.1f}" x2="{rx + rw - 18}" y2="{y + 9:.1f}" stroke="#fff" stroke-opacity=".06"/>', b, 0.3))
        inner.append(fade_g(f'<text x="{rx + 20}" y="{y:.1f}" font-size="12" fill="{GOLD}" fill-opacity=".85">{esc(k)}</text>', b, 0.3))
        inner.append(typed(rx + 150, round(y, 1), esc(v), v, 13, INK, b + 0.1, 0.018, weight="bold" if i == 0 else "normal"))
    inner.append(f'<text x="{rx + rw - 20}" y="{ly + lh - 10}" text-anchor="end" font-size="10" fill="{DIM}">last scan: {now}</text>')
    defs = (f'<linearGradient id="scan" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{GOLD}" stop-opacity="0"/>'
            f'<stop offset=".85" stop-color="{GOLD}" stop-opacity=".22"/><stop offset="1" stop-color="{GOLD}" stop-opacity=".6"/></linearGradient>')
    return window(W, H, f"{USER.lower()}@earth-616 ~ $ ./profile-scan --live", "".join(inner), defs)


# ------------------------------------------------------------------ stats card
def blob(cx, cy, r, color, op, dx, dy, dur) -> str:
    anim = (f'<animateTransform attributeName="transform" type="translate" values="0,0;{dx},{dy};0,0" dur="{dur}s" repeatCount="indefinite"/>' if ANIM else "")
    return f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}" fill-opacity="{op}">{anim}</circle>'


def svg_card(d: dict) -> str:
    W, H = 900, 340
    big_value, big_label = (d["total"], "CONTRIBUTIONS · LAST YEAR") if d["total"] is not None else (d["stars"], "TOTAL STARS")
    if d["avatar"]:
        try:
            from PIL import Image, ImageOps
            im = ImageOps.fit(Image.open(io.BytesIO(d["avatar"])).convert("RGB"), (160, 160))
            buf = io.BytesIO(); im.save(buf, "PNG")
            av = (f'<image href="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}" x="56" y="60" width="96" height="96" clip-path="url(#avclip)" preserveAspectRatio="xMidYMid slice"/>')
        except Exception:
            av = ""
    else:
        av = ""
    if not av:
        initials = "".join(w[0] for w in SHORT_NAME.split()[:2]).upper()
        av = (f'<circle cx="104" cy="108" r="48" fill="url(#gw)" fill-opacity=".35"/>'
              f'<text x="104" y="118" text-anchor="middle" font-size="30" font-weight="bold" fill="#fff">{esc(initials)}</text>')
    pills, px = [], 60
    for i, p in enumerate(PILLS):
        w = len(p) * 8.2 + 30
        pills.append(fade_g(f'<rect x="{px:.1f}" y="186" width="{w:.1f}" height="30" rx="15" fill="#fff" fill-opacity=".07" stroke="#fff" stroke-opacity=".22"/>'
                            f'<text x="{px + w / 2:.1f}" y="205" text-anchor="middle" font-size="13" fill="{INK}">{esc(p)}</text>', 0.6 + i * 0.12, 0.4))
        px += w + 12
    tiles = []
    for i, (label, value) in enumerate([("REPOSITORIES", d["repos"]), ("STARS", d["stars"]), ("FOLLOWERS", d["followers"]), ("ACTIVE DAYS", d["active"])]):
        tx = 60 + i * 198
        tiles.append(fade_g(f'<rect x="{tx}" y="238" width="186" height="56" rx="12" fill="#fff" fill-opacity=".05" stroke="#fff" stroke-opacity=".14"/>'
                            f'<text x="{tx + 16}" y="258" font-size="10" fill="{DIM}" letter-spacing="2">{label}</text>'
                            f'<text x="{tx + 16}" y="284" font-size="22" font-weight="bold" fill="{INK}">{fmt(value)}</text>', 1.0 + i * 0.15, 0.5))
    defs = ('<filter id="blur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="46"/></filter>'
            '<clipPath id="card"><rect x="0" y="0" width="900" height="340" rx="22"/></clipPath>'
            '<clipPath id="avclip"><circle cx="104" cy="108" r="46"/></clipPath>'
            f'<linearGradient id="edge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".45"/><stop offset=".5" stop-color="#fff" stop-opacity=".08"/><stop offset="1" stop-color="{GOLD}" stop-opacity=".4"/></linearGradient>'
            f'<linearGradient id="ring" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{RED}"/><stop offset="1" stop-color="{GOLD}"/></linearGradient>')
    body = f'''<g clip-path="url(#card)"><rect width="900" height="340" fill="{BG}"/>
<g filter="url(#blur)">{blob(180, 70, 130, RED, .6, 60, 40, 11)}{blob(700, 280, 150, "#9B51E0", .5, -70, -30, 14)}{blob(470, 40, 110, GOLD, .38, 40, 60, 9)}{blob(830, 60, 110, "#2D9CDB", .4, -50, 50, 12)}</g></g>
<rect x="24" y="24" width="852" height="292" rx="22" fill="#fff" fill-opacity=".045" stroke="url(#edge)" stroke-width="1.4"/>
<circle cx="104" cy="108" r="50" fill="none" stroke="url(#ring)" stroke-width="3"/>{av}
<text x="178" y="92" font-size="30" font-weight="bold" fill="#fff">{esc(SHORT_NAME)}</text>
<text x="178" y="118" font-size="14" fill="{GOLD}">@{esc(USER)}</text>
<text x="178" y="146" font-size="13" fill="#c9d1d9">{esc(ROLE)}</text>
<text x="842" y="94" text-anchor="end" font-size="46" font-weight="bold" fill="{GOLD}">{fmt(big_value)}</text>
<text x="842" y="118" text-anchor="end" font-size="10" fill="{DIM}" letter-spacing="2">{big_label}</text>
{"".join(pills)}{"".join(tiles)}'''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">'
            f'<defs>{defs}</defs>{body}</svg>\n')


# ------------------------------------------------------------------ contribution heatmap
LEVELS = ["#161c24", "#4d1a1f", "#8c1c22", RED, GOLD]


def svg_heatmap(d: dict) -> str:
    W, H = 900, 215
    weeks = d["calendar"] or [[{"date": None, "count": 0} for _ in range(7)] for _ in range(53)]
    cell, pitch, x0, y0 = 12, 15, 56, 70
    mx = max([x["count"] for w in weeks for x in w] + [1])
    out, last_month = [], None
    for ci, week in enumerate(weeks):
        cells = []
        for ri, day in enumerate(week):
            lvl = 0 if day["count"] == 0 else min(4, math.ceil(4 * day["count"] / mx))
            shimmer = ""
            if ANIM and lvl >= 3:
                shimmer = f'<animate attributeName="fill-opacity" values="1;.5;1" dur="3.8s" begin="{2.6 + ci * 0.08:.2f}s" repeatCount="indefinite"/>'
            cells.append(f'<rect x="{x0 + ci * pitch}" y="{y0 + ri * pitch}" width="{cell}" height="{cell}" rx="3" fill="{LEVELS[lvl]}">{shimmer}</rect>')
        out.append(fade_g("".join(cells), 0.3 + ci * 0.035, 0.4))
        if week and week[0]["date"]:
            month = week[0]["date"][5:7]
            if month != last_month:
                name = dt.date.fromisoformat(week[0]["date"]).strftime("%b")
                out.append(f'<text x="{x0 + ci * pitch}" y="{y0 - 10}" font-size="10" fill="{DIM}">{name}</text>')
                last_month = month
    for ri, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        out.append(f'<text x="{x0 - 8}" y="{y0 + ri * pitch + 10}" text-anchor="end" font-size="9" fill="{DIM}">{name}</text>')
    total = f'{fmt(d["total"])} contributions in the last year' if d["total"] is not None else "waiting for the first run of the workflow"
    out.append(f'<text x="{x0}" y="{H - 20}" font-size="11" fill="{INK}">{esc(total)}</text>')
    lx = W - 230
    out.append(f'<text x="{lx - 8}" y="{H - 20}" text-anchor="end" font-size="10" fill="{DIM}">Less</text>')
    for i, col in enumerate(LEVELS):
        out.append(f'<rect x="{lx + i * 17}" y="{H - 30}" width="12" height="12" rx="3" fill="{col}"/>')
    out.append(f'<text x="{lx + 5 * 17 + 4}" y="{H - 20}" font-size="10" fill="{DIM}">More</text>')
    return window(W, H, f"{USER.lower()}@earth-616 ~ $ cat contribution.map", "".join(out))


# ------------------------------------------------------------------ main
def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    data = load_data()
    jobs = {"banner.svg": lambda: svg_banner(), "profile-scan.svg": lambda: svg_scan(data),
            "stats-card.svg": lambda: svg_card(data), "contrib-graph.svg": lambda: svg_heatmap(data)}
    for name, build in jobs.items():
        (OUT / name).write_text(build(), encoding="utf-8")
        print(f"wrote {OUT / name}")


if __name__ == "__main__":
    main()
