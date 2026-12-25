#!/usr/bin/env python3
"""Draws the GitHub profile card. Python 3.11+, standard library only.

    python3 card/build.py            redraw the card
    python3 card/build.py --stats    refresh the GitHub numbers, then redraw

The portrait is a real hex dump: portrait.txt gives the light (0 to F, a dot
is empty), message.txt gives the bytes. Decode it with:

    grep -oE '[0-9A-F]{76}' card.svg | xxd -r -p
"""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
from html import escape
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
API = "https://api.github.com"

# ------------------------------------------------------------------ identity
BUILD, BREAK, SECURE = "#2f7bff", "#ff3d5a", "#a35bff"
LIGHT = {"build": "#7dadff", "break": "#ff8b9c", "secure": "#c59bff", "plain": "#8a8a93"}
FULL = {"build": BUILD, "break": BREAK, "secure": SECURE, "plain": "#5c5c66"}

MONO = "M,Menlo,'DejaVu Sans Mono','Liberation Mono','Lucida Console',monospace"
SANS = "S,-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"
HEXA = "X," + MONO

# Hex cells: 9px digits on a 5.4 x 7.4 grid (hex digits have no descender)
CELL_W, CELL_H, CELL_FS = 5.4, 7.4, 9
TONES, HUES = 16, 9

# How much ink each digit holds in this font. A 7 is lighter than a B, so its
# colour is lifted a little: without this the face looks grainy.
INK = dict(zip("0123456789ABCDEF", (
    1.17, 0.79, 1.00, 0.94, 0.94, 1.02, 1.13, 0.68, 1.16, 1.13, 0.98, 1.20, 0.93, 1.09, 1.01, 0.83)))

SCAN, START = 2.4, 0.35                       # seconds: the scan, and its delay
GLITCHES = (5.5, 14, 29, 52, 90, 150, 240)    # then the card stays still
GLITCH_ROWS = {"k1": (24, 29), "k2": (34, 38), "k3": (50, 57), "k4": (12, 15)}


# ------------------------------------------------------------------- numbers
CODE = set(
    ".py .rs .ts .tsx .js .jsx .mjs .cjs .c .h .cpp .hpp .ino .go .java .kt .swift "
    ".lua .sql .sh .ps1 .css .scss .html .vue .svelte .php .rb .tf .yml .yaml .toml".split()
)
NOT_MINE = re.compile(
    r"(^|/)(node_modules|dist|build|vendor|\.next|coverage|generated)/"
    r"|(-lock|\.lock|\.min)\.|lock\.ya?ml$",
    re.I,
)


def list_repos(user, token, private):
    """Clone URLs of every repository the user owns (forks and this one excluded)."""
    path = "/user/repos?affiliation=owner" if private else f"/users/{user}/repos?type=owner"
    urls, page = [], 1
    while True:
        req = urllib.request.Request(f"{API}{path}&per_page=100&page={page}")
        req.add_header("Accept", "application/vnd.github+json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=30) as res:
            batch = json.load(res)
        urls += [
            r["clone_url"] for r in batch
            if not r["fork"] and r["size"] and r["name"].lower() != user.lower()
        ]
        if len(batch) < 100:
            return urls
        page += 1


def count(urls, authors, token=None):
    """Commits and lines written by `authors`, read from the git history itself.

    Prints nothing about the repositories: Actions logs are public.
    """
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {basic}",
        )
    me = {a.lower() for a in authors}
    commits = added = deleted = 0
    for url in urls:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                ["git", "clone", "--quiet", "--bare", "--single-branch", "--", url, tmp],
                check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            log = subprocess.run(
                ["git", "-C", tmp, "log", "--no-renames", "--numstat", "--format=%x01%an"],
                check=True, env=env, capture_output=True,
            ).stdout.decode("utf-8", "replace")
        for block in log.split("\x01")[1:]:
            author, _, changes = block.partition("\n")
            if author.strip().lower() not in me:
                continue
            commits += 1
            for line in changes.splitlines():
                cols = line.split("\t")
                if len(cols) != 3 or cols[0] == "-":
                    continue
                if os.path.splitext(cols[2])[1].lower() in CODE and not NOT_MINE.search(cols[2]):
                    added += int(cols[0])
                    deleted += int(cols[1])
    return {"repos": len(urls), "commits": commits, "added": added, "deleted": deleted}


def refresh_stats(profile):
    """STATS_TOKEN (optional, read-only) adds private repositories to the totals."""
    private = os.environ.get("STATS_TOKEN") or None
    token = private or os.environ.get("GITHUB_TOKEN") or None
    try:
        urls = list_repos(profile["user"], token, bool(private))
        stats = count(urls, profile["authors"], private)
    except (OSError, subprocess.CalledProcessError) as err:
        # Never replace good numbers with partial ones, never print a repository name
        sys.exit(f"Could not refresh the numbers ({type(err).__name__}). The card was left as it is.")
    stats["scope"] = "all" if private else "public"
    (HERE / "stats.json").write_text(json.dumps(stats, indent=2) + "\n")
    print("Numbers refreshed:", json.dumps(stats))


# -------------------------------------------------------------------- colour
def rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def mix(a, b, t):
    return [x + (y - x) * t for x, y in zip(a, b)]


def tint(tone, hue):
    """tone 0..1 = light, hue 0..1 = Build (left) to Break (right), through Secure."""
    b, s, r = rgb(BUILD), rgb(SECURE), rgb(BREAK)
    base = mix(b, s, hue * 2) if hue < 0.5 else mix(s, r, hue * 2 - 1)
    if tone < 0.62:
        out = [v * (0.17 + 0.83 * (tone / 0.62) ** 1.1) for v in base]
    else:
        out = mix(base, [255, 255, 255], ((tone - 0.62) / 0.38) ** 1.25 * 0.88)
    return "#" + "".join(f"{round(v):02x}" for v in out)


# ----------------------------------------------------------------------- svg
def num(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


class Card:
    def __init__(self, w, h, title):
        self.w, self.h, self.title = w, h, title
        self.css, self.defs, self.body = [], [], []

    def when(self, y):
        """The scan line decodes whatever it passes over."""
        return f'style="animation-delay:{num(START + SCAN * min(max(y / self.h, 0), 1))}s"'

    def add(self, s):
        self.body.append(s)

    def text(self, x, y, inner, cls="", cols=None, adv=None):
        fit = f' textLength="{num(cols * adv)}"' if cols else ""
        self.add(f'<text class="on {cls}" x="{num(x)}" y="{num(y)}"{fit} {self.when(y)}>{inner}</text>')

    # -- portrait -------------------------------------------------------------
    def portrait(self, x0, y0, first, last, glitch):
        light = (HERE / "portrait.txt").read_text().split()
        cols, rows = len(light[0]), len(light)
        raw = (HERE / "message.txt").read_text().encode("ascii", "replace")
        size = cols * rows // 2
        if len(raw) > size:
            print(f"message.txt is {len(raw) - size} bytes too long: the end will be cut.")
        filler = b"\nBuild. Break. Secure."
        raw = (raw + filler * (size // len(filler) + 1))[:size]
        digits = raw.hex().upper()

        used, dump, offsets = set(), [], []
        bands = {k: [] for k in ("", *glitch)}
        for r in range(first, last):
            y = y0 + (r - first) * CELL_H
            row = digits[r * cols:(r + 1) * cols]
            dump.append(f'<text x="{num(x0)}" y="{num(y)}">{row}</text>')
            if (r - first) % 4 == 0:
                offsets.append(f'<text x="{num(x0 - 30)}" y="{num(y)}">{r * cols // 2:04X}</text>')
            runs, gap = [], True
            for c, ch in enumerate(light[r]):
                if ch == ".":
                    gap = True
                    continue
                hue = min(max(c / (cols - 1) * 1.15 - 0.08 + (r / (rows - 1) - 0.45) * 0.12, 0), 1)
                tone = (0.12 + 0.88 * int(ch, 16) / 15) / INK[row[c]] ** 0.45
                cls = "abcdefghi"[round(hue * (HUES - 1))] + f"{min(round(tone * 15), 15):X}"
                used.add(cls)
                if gap or runs[-1][0] != cls:
                    runs.append([cls, c if gap else None, ""])
                runs[-1][2] += row[c]
                gap = False
            if runs:
                spans = "".join(
                    f'<tspan{"" if at is None else f""" x="{num(x0 + at * CELL_W)}" """.rstrip()} class="{cls}">{s}</tspan>'
                    for cls, at, s in runs
                )
                band = next((k for k, (a, b) in glitch.items() if a <= r < b), "")
                bands[band].append(f'<text y="{num(y)}" {self.when(y)}>{spans}</text>')
        for cls in sorted(used):
            self.css.append(f".{cls}{{fill:{tint(int(cls[1], 16) / (TONES - 1), 'abcdefghi'.index(cls[0]) / (HUES - 1))}}}")
        self.add('<g class="hx dim">' + "\n".join(dump) + "</g>")
        self.add('<g class="hx off">' + "".join(offsets) + "</g>")
        self.add('<g class="hx lit">' + "\n".join(
            f'<g class="{k}">' + "\n".join(v) + "</g>" if k else "\n".join(v) for k, v in bands.items() if v
        ) + "</g>")

    # -- words ----------------------------------------------------------------
    def name(self, x, y, size, name):
        n = escape(name)
        cuts = ((-0.80, 0.36), (-0.46, 0.22), (-0.26, 0.55))
        for i, (top, h) in enumerate(cuts):
            self.defs.append(
                f'<clipPath id="c{i}"><rect x="{num(x - 40)}" y="{num(y + top * size)}" '
                f'width="{num(self.w)}" height="{num(h * size)}"/></clipPath>'
            )
        parts = [f'<text class="nm nb" x="{num(x)}" y="{num(y)}">{n}</text>',
                 f'<text class="nm nr" x="{num(x)}" y="{num(y)}">{n}</text>']
        parts += [f'<g class="n{i}"><text class="nm" x="{num(x)}" y="{num(y)}" clip-path="url(#c{i})">{n}</text></g>'
                  for i in range(3)]
        self.add(f'<g class="on" {self.when(y - size * 0.4)}>' + "".join(parts) + "</g>")

    def heading(self, x0, x1, y, title, color, start):
        self.add(
            f'<g class="on" {self.when(y)}><text class="hd" x="{num(x0)}" y="{num(y)}" style="fill:{FULL[color] if color != "plain" else "#d9d9de"}">'
            f'{escape(title)}</text><path d="M{num(x0 + start)} {num(y - 5.5)}H{num(x1)}" stroke="{FULL[color]}" stroke-opacity=".45"/></g>'
        )

    def beam(self):
        self.defs.append(
            f'<linearGradient id="bx"><stop stop-color="{BUILD}"/><stop offset=".5" stop-color="{SECURE}"/><stop offset="1" stop-color="{BREAK}"/></linearGradient>'
            f'<linearGradient id="by" x2="0" y2="1"><stop stop-color="{SECURE}" stop-opacity="0"/><stop offset="1" stop-color="{SECURE}" stop-opacity=".26"/></linearGradient>'
        )
        self.add(
            f'<g class="bm"><rect y="-90" width="{self.w}" height="90" fill="url(#by)"/>'
            f'<rect y="-1" width="{self.w}" height="2" fill="url(#bx)"/>'
            f'<rect y="-.5" width="{self.w}" height="1" fill="#fff" fill-opacity=".7"/></g>'
        )

    # -- file -----------------------------------------------------------------
    def render(self, base_css):
        def font(name, file, weight):
            data = base64.b64encode((HERE / "fonts" / file).read_bytes()).decode()
            return f"@font-face{{font-family:{name};font-weight:{weight};src:url(data:font/woff2;base64,{data}) format('woff2')}}"

        n = len(GLITCHES)
        delays = ",".join(f"{g}s" for g in GLITCHES)

        def shake(cls, steps):
            frames = "".join(f"{p}%{{transform:translateX({x}px)}}" for p, x in steps)
            return (f"@keyframes {cls}{{{frames}}}.{cls}{{animation-name:{','.join([cls] * n)};"
                    f"animation-delay:{delays};animation-duration:.5s;animation-timing-function:steps(1,end)}}")

        css = [
            font("M", "geist-mono.woff2", 500), font("S", "geist.woff2", 700), font("X", "hex.woff2", 700),
            base_css,
            f".hx text{{font:700 {CELL_FS}px {HEXA}}}.dim text{{fill:#1b1c25}}.off text{{fill:#4a4b58}}",
            f".hd{{font:700 19px {SANS};letter-spacing:-.02em}}",
            *self.css,
            # The finished card is the default state: motion only ever hides it for a moment
            "@keyframes on{from{opacity:0}}",
            ".on{animation:on .12s steps(2) backwards}.lit text{animation:on .22s linear backwards}",
            f"@keyframes bm{{from{{opacity:1;transform:translateY(0)}}97%{{opacity:1}}to{{opacity:0;transform:translateY({self.h}px)}}}}",
            f".bm{{opacity:0;animation:bm {SCAN}s linear {START}s}}",
            shake("k1", ((0, -26), (22, 18), (40, -9), (58, 0), (76, 12), (90, 0))),
            shake("k2", ((0, 0), (12, 30), (34, -14), (56, 7), (78, 0))),
            shake("k3", ((0, 14), (18, -28), (44, 10), (62, 0), (80, -8), (92, 0))),
            shake("k4", ((0, 0), (28, -20), (50, 22), (70, 0))),
            shake("n0", ((0, 5), (24, -7), (48, 0))),
            shake("n1", ((0, -9), (20, 12), (44, -4), (62, 0))),
            shake("n2", ((0, 0), (16, -6), (40, 8), (60, 0))),
            shake("nb", ((0, -9), (24, -14), (48, -5), (66, -2))),
            shake("nr", ((0, 9), (20, 13), (46, 6), (66, 2))),
            f".nb{{fill:{BUILD};transform:translateX(-2px)}}.nr{{fill:{BREAK};transform:translateX(2px)}}",
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}}",
        ]
        r = 10
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-labelledby="t">\n'
            f'<title id="t">{escape(self.title)}</title>\n<style>{"".join(css)}</style>\n'
            f'<defs><clipPath id="card"><rect width="{self.w}" height="{self.h}" rx="{r}"/></clipPath>{"".join(self.defs)}</defs>\n'
            f'<g clip-path="url(#card)"><rect width="{self.w}" height="{self.h}"/>\n' + "\n".join(self.body) +
            f'\n</g>\n<rect x=".5" y=".5" width="{self.w - 1}" height="{self.h - 1}" rx="{r - .5}" fill="none" stroke="#2c2c31"/>\n</svg>\n'
        )


def motto(s):
    s = escape(s)
    s = re.sub(r"\[(.+?)\]", rf'<tspan fill="{BUILD}">\1</tspan>', s)
    return re.sub(r"\*(.+?)\*", rf'<tspan fill="{BREAK}">\1</tspan>', s)


def plain(s):
    return re.sub(r"[\[\]*]", "", s)


def wrap(s, width):
    """Break into even lines, after a comma when possible, never leaving a lone word."""
    if len(plain(s)) <= width:
        return [s]
    words, best = s.split(), None
    for i in range(1, len(words)):
        head, rest = " ".join(words[:i]), wrap(" ".join(words[i:]), width)
        if len(plain(head)) > width:
            break
        sizes = [len(plain(x)) for x in (head, *rest)]
        cost = (len(sizes), max(sizes) - min(sizes) - (9 if head.endswith(",") else 0))
        if best is None or cost < best[0]:
            best = cost, [head, *rest]
    return best[1] if best else [s]


def leader(label, value, cols, color, value_html=None):
    dots = cols - len(label) - len(value) - 2
    if dots < 2:
        sys.exit(f'profile.toml: "{label}" is {2 - dots} characters too long for one row.')
    return (
        f'<tspan fill="{LIGHT[color]}">{escape(label)}</tspan>'
        f'<tspan fill="{FULL[color]}" fill-opacity=".5"> {"." * dots} </tspan>{value_html or escape(value)}'
    )


def lines_value(st):
    plus, minus = f"+{st['added']:,}", f"\u2212{st['deleted']:,}"
    total = f"{st['added'] - st['deleted']:,}"
    return (f"{total}  {plus} {minus}",
            f'{total}<tspan fill="{LIGHT["build"]}" dx="{{gap}}">{plus}</tspan> <tspan fill="{LIGHT["break"]}">{minus}</tspan>')


# ------------------------------------------------------------------- layouts
def desktop(p, st):
    fs, cols = 14.5, 54
    adv, x0 = fs * 0.6, 498
    x1 = x0 + cols * adv
    card = Card(1000, 622, f"{p['name']}. {plain(p['motto'])}")
    card.portrait(46, 7, 0, 84, GLITCH_ROWS)

    y = 48
    card.text(x0, y, escape(p["command"]), "mu")
    card.name(x0 - 2, y + 51, 47, p["name"])
    y += 85
    card.text(x0, y, motto(p["motto"]), cols=len(plain(p["motto"])), adv=adv)
    y += 3
    for line in p["about"]:
        y += 20.5
        card.text(x0, y, escape(line), "mu")
    y += 17
    for s in p["section"]:
        y += 27
        card.heading(x0, x1, y, s["title"], s["color"], 76)
        y += 2.5
        for label, value in s["rows"]:
            y += 20.5
            card.text(x0, y, leader(label, value, cols, s["color"]), cols=cols, adv=adv)
        y += 11
    y += 27
    card.heading(x0, x1, y, "GitHub", "plain", 76)
    y += 23
    half = (cols - 3) // 2
    repos = "public repos" if st["scope"] == "public" else "repos"
    card.text(x0, y, leader(repos, f"{st['repos']:,}", half, "plain"), cols=half, adv=adv)
    card.text(x0 + (cols - half) * adv, y, leader("commits", f"{st['commits']:,}", half, "plain"), cols=half, adv=adv)
    y += 20.5
    value, html = lines_value(st)
    card.text(x0, y, leader("lines of code", value, cols, "plain", html.format(gap=num(adv * 2))), cols=None)
    card.beam()
    return card.render(f"text{{font:500 {fs}px {MONO};fill:#ececf1}}.mu{{fill:#8a8a93}}.nm{{font:700 47px {SANS};letter-spacing:-.035em;fill:#fff}}")


def mobile(p, st):
    fs, x0, w = 16, 24, 480
    adv = fs * 0.6
    cols = int((w - 2 * x0) / adv)
    x1 = x0 + cols * adv
    label_w, vcols = 13 * adv, cols - 13

    # First pass measures the height, second pass draws
    height = 100
    for _ in range(2):
        card = Card(w, height, f"{p['name']}. {plain(p['motto'])}")
        card.portrait(46, 7, 5, 73, GLITCH_ROWS)
        card.defs.append('<linearGradient id="fade" x2="0" y2="1"><stop stop-opacity="0"/><stop offset=".72"/></linearGradient>')
        card.add(f'<rect y="370" width="{w}" height="142" fill="url(#fade)"/>')
        y = 500
        card.name(x0 - 2, y, 50, p["name"])
        y += 13
        for line in wrap(p["motto"], cols):
            y += 23
            card.text(x0, y, motto(line))
        y += 6
        for line in p["about"]:
            for part in wrap(line, cols):
                y += 23
                card.text(x0, y, escape(part), "mu")
        y += 16

        def pairs(rows, color):
            nonlocal y
            for label, value in rows:
                y += 25
                card.text(x0, y, f'<tspan fill="{LIGHT[color]}">{escape(label)}</tspan>')
                for i, part in enumerate(wrap(value, vcols)):
                    y += 21 if i else 0
                    card.text(x0 + label_w, y, escape(part))

        for s in p["section"]:
            y += 34
            card.heading(x0, x1, y, s["title"], s["color"], 76)
            y += 3
            pairs(s["rows"], s["color"])
        y += 34
        card.heading(x0, x1, y, "GitHub", "plain", 76)
        y += 3
        repos = "public repos" if st["scope"] == "public" else "repos"
        pairs([[repos, f"{st['repos']:,}"], ["commits", f"{st['commits']:,}"],
               ["code lines", f"{st['added'] - st['deleted']:,}"]], "plain")
        height = round(y + 30)
    card.beam()
    return card.render(f"text{{font:500 {fs}px {MONO};fill:#ececf1}}.mu{{fill:#8a8a93}}.nm{{font:700 50px {SANS};letter-spacing:-.035em;fill:#fff}}")


def button(text, hue):
    """Side by side, the buttons replay the portrait's gradient."""
    fs = 13.5
    tw = len(text) * fs * 0.6
    w, h = round(tw + 32), 36
    data = base64.b64encode((HERE / "fonts" / "geist-mono.woff2").read_bytes()).decode()
    line, ink = tint(0.6, hue), tint(0.86, hue)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{escape(text)}">'
        f"<style>@font-face{{font-family:M;src:url(data:font/woff2;base64,{data}) format('woff2')}}text{{font:500 {fs}px {MONO}}}</style>"
        f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="6" stroke="{line}"/>'
        f'<text x="{num((w - tw) / 2)}" y="22.8" textLength="{num(tw)}" fill="{ink}">{escape(text)}</text></svg>\n'
    )


def main():
    profile = tomllib.loads((HERE / "profile.toml").read_text())
    if "--stats" in sys.argv[1:]:
        refresh_stats(profile)
    stats = json.loads((HERE / "stats.json").read_text())
    (ROOT / "card.svg").write_text(desktop(profile, stats))
    (ROOT / "card-mobile.svg").write_text(mobile(profile, stats))
    links = profile.get("link", [])
    (ROOT / "links").mkdir(exist_ok=True)
    for i, link in enumerate(links):
        hue = i / max(len(links) - 1, 1)
        (ROOT / "links" / f"{link['file']}.svg").write_text(button(link["text"], hue))
    print("Card drawn.")


if __name__ == "__main__":
    main()
