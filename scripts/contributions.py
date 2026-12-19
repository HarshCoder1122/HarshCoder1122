"""Draw the last year of GitHub contributions as an animated SVG.

A snake eats the contribution grid. Every day it eats is added to that week's
bar above, so the grid turns into a waveform.

Usage: GITHUB_TOKEN=... python scripts/contributions.py LOGIN OUTPUT_DIR
Standard library only. Text is drawn from outlines in glyphs.json.
"""
import json
import math
import os
import sys
import urllib.request
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
GLYPHS = json.loads((HERE / "glyphs.json").read_text())
THEMES = {
    "dark": dict(ink="#F0F3F6", mut="#8B949E", dim="#21262D", acc="#FF5C4D"),
    "light": dict(ink="#14171A", mut="#59636E", dim="#E4E8EC", acc="#E0301E"),
}
STEP = 0.075  # seconds the snake takes per cell
LENGTH = 6
W, CELL = 1000, 14
WAVE_Y, WAVE_H = 130, 96
GRID_Y = 204
QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{totalContributions weeks{contributionDays{date contributionCount weekday}}}}}}"""


def fetch(login, token):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        body = json.load(res)
    if body.get("errors") or not (body.get("data") or {}).get("user"):
        raise SystemExit(f"GitHub API error: {body.get('errors') or 'user not found'}")
    cal = body["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(d["date"], d["weekday"], d["contributionCount"]) for d in w["contributionDays"]] for w in cal["weeks"]]
    return cal["totalContributions"], weeks


def text(x, y, s, size, fill, weight=400, anchor="start"):
    table, k = GLYPHS["w"][str(weight)], size / GLYPHS["upem"]
    width = sum(table[c][0] for c in s) * k
    x -= width if anchor == "end" else 0
    out, pen = [], 0
    for c in s:
        adv, d = table[c]
        if d:
            out.append(f'<path transform="translate({pen})" d="{d}"/>')
        pen += adv
    return f'<g fill="{fill}" transform="translate({x:.1f} {y}) scale({k:.5f} {-k:.5f})">{"".join(out)}</g>', width


def route(cells):
    """Greedy path over the grid: always head for the closest food, favouring the left."""
    left, pos, path, last = set(cells), (-1, 3), [(-1, 3)], (1, 0)

    def move(p):
        nonlocal pos, last
        last = (p[0] - pos[0], p[1] - pos[1])
        pos = p
        path.append(p)
        left.discard(p)

    while left:
        edge = min(c for c, _ in left)
        goal = min(left, key=lambda p: (abs(p[0] - pos[0]) + abs(p[1] - pos[1]) + 1.2 * (p[0] - edge), p))
        while pos != goal:
            dx, dy = goal[0] - pos[0], goal[1] - pos[1]
            options = []
            if dx:
                options.append((int(math.copysign(1, dx)), 0))
            if dy:
                options.append((0, int(math.copysign(1, dy))))
            options = [o for o in options if o != (-last[0], -last[1])]
            if not options:  # goal is straight behind: step sideways first
                side = [(0, 1), (0, -1)] if last[0] else [(1, 0), (-1, 0)]
                options = [o for o in side if 0 <= pos[1] + o[1] <= 6 and pos[0] + o[0] >= 0][:1]
            options.sort(key=lambda o: ((pos[0] + o[0], pos[1] + o[1]) not in left, o != last))
            move((pos[0] + options[0][0], pos[1] + options[0][1]))
    end = max(c for c, _ in cells) if cells else 0
    while pos[0] < max(end, 53) + LENGTH + 1:
        if last == (-1, 0):
            move((pos[0], pos[1] + (1 if pos[1] < 6 else -1)))
        move((pos[0] + 1, pos[1]))
    return path


def draw(total, weeks, theme):
    c = THEMES[theme]
    pitch = (W + 5) / len(weeks)
    cell = min(CELL, pitch - 4)
    count = {(x, wd): n for x, w in enumerate(weeks) for _, wd, n in w}
    food = {p for p, n in count.items() if n}
    path = route(food)
    eaten = {}
    for i, p in enumerate(path):
        if p in food:
            eaten.setdefault(p, i * STEP + 0.8)
    run = len(path) * STEP + 0.8
    T = run + 3.6
    back = run + 1.8
    css, body = [], []
    pct = lambda t: f"{min(t, T) / T * 100:.2f}%"

    def anim(name, stops, extra=""):
        css.append(f"@keyframes {name}{{{''.join(f'{pct(t)}{{{v}}}' for t, v in stops)}}}"
                   f".{name}{{animation:{name} {T:.2f}s linear infinite{extra}}}")

    # header
    g, w = text(0, 44, f"{total:,}", 52, c["ink"], 600)
    body.append(g)
    body.append(text(w + 14, 44, "contributions in the last year", 24, c["mut"])[0])
    best = max(count.values(), default=0)
    active = len(food)
    body.append(text(W, 44, f"{active} active days, best day {best}", 24, c["mut"], anchor="end")[0])

    # weekly waveform, grown by what the snake has eaten
    sums = [sum(n for _, _, n in w) for w in weeks]
    top = math.sqrt(max(sums) or 1)
    for x, w in enumerate(weeks):
        cx = x * pitch + cell / 2
        full = max(5, WAVE_H * math.sqrt(sums[x]) / top)
        got, stops = 0, [(0, f"transform:scaleY({5 / full:.3f})")]
        for t, n in sorted((eaten[(x, wd)], n) for _, wd, n in w if n):
            stops.append((t, f"transform:scaleY({max(5 / full, math.sqrt(got / sums[x])):.3f})"))
            got += n
            stops.append((t + 0.22, f"transform:scaleY({max(5 / full, math.sqrt(got / sums[x])):.3f})"))
        cls = ""
        if len(stops) > 1:
            clean = [stops[0]]
            for t, v in stops[1:]:
                clean.append((max(t, clean[-1][0] + 0.01), v))
            d = back + x * 0.015
            clean += [(d, "transform:none"), (d + 0.6, stops[0][1]), (T, stops[0][1])]
            anim(f"b{x}", clean, f";transform-origin:0 {WAVE_Y}px")
            cls = f' class="b{x}"'
        body.append(f'<rect{cls} x="{cx - 2.5:.1f}" y="{WAVE_Y - full / 2:.1f}" width="5" height="{full:.1f}" fill="{c["ink"]}"/>')

    # grid
    ranked = sorted(count[p] for p in food)
    for (x, wd), n in sorted(count.items()):
        px, py = x * pitch, GRID_Y + wd * pitch
        body.append(f'<rect x="{px:.1f}" y="{py:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="{c["dim"]}"/>')
        if n:
            level = (0.35, 0.55, 0.78, 1)[min(3, sum(r < n for r in ranked) * 4 // len(ranked))]
            t, d = eaten[(x, wd)], back + x * 0.015 + wd * 0.02
            anim(f"c{x}_{wd}", [(0, f"opacity:{level}"), (t, f"opacity:{level}"), (t + 0.06, "opacity:0"),
                                (d, "opacity:0"), (d + 0.4, f"opacity:{level}"), (T, f"opacity:{level}")])
            body.append(f'<rect class="c{x}_{wd}" x="{px:.1f}" y="{py:.1f}" width="{cell:.1f}" height="{cell:.1f}" fill="{c["ink"]}" opacity="{level}"/>')

    # snake: one path, replayed by each segment a step later
    at = lambda p: f"transform:translate({p[0] * pitch:.1f}px,{GRID_Y + p[1] * pitch:.1f}px)"
    stops = [(0, at(path[0])), (0.8, at(path[0]))]
    for i in range(1, len(path)):
        if i + 1 < len(path):
            a, b, e = path[i - 1], path[i], path[i + 1]
            if (b[0] - a[0], b[1] - a[1]) == (e[0] - b[0], e[1] - b[1]):
                continue
        stops.append((0.8 + i * STEP, at(path[i])))
    stops.append((T, at(path[-1])))
    anim("s", stops)
    for k in reversed(range(LENGTH)):
        size = cell + 1.5 - k * 1.4
        off = (cell - size) / 2
        body.append(f'<g class="s mo" style="animation-delay:{k * STEP:.3f}s" transform="translate(-60 {GRID_Y})">'
                    f'<rect x="{off:.2f}" y="{off:.2f}" width="{size:.2f}" height="{size:.2f}" fill="{c["acc"]}"/></g>')

    # months
    label_y = round(GRID_Y + 7 * pitch + 20)
    seen, last_x = None, -99
    for x, w in enumerate(weeks):
        m = date.fromisoformat(w[0][0])
        if m.month != seen:
            if seen is not None and x * pitch - last_x > 50 and x * pitch < W - 36:
                body.append(text(x * pitch, label_y, m.strftime("%b"), 18, c["mut"])[0])
                last_x = x * pitch
            seen = m.month
    alt = f"{total:,} GitHub contributions in the last year. A snake eats the contribution grid and turns it into a weekly waveform."
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{label_y + 8}" viewBox="0 0 {W} {label_y + 8}" role="img" aria-label="{alt}">\n'
            f"<title>{alt}</title>\n<style>\n" + "\n".join(css) +
            "\n@media (prefers-reduced-motion:reduce){*{animation:none!important}.mo{display:none}}\n</style>\n" + "\n".join(body) + "\n</svg>\n")


def main():
    login, out = sys.argv[1], Path(sys.argv[2])
    if os.environ.get("CONTRIBUTIONS_JSON"):  # offline preview
        total, weeks = json.loads(Path(os.environ["CONTRIBUTIONS_JSON"]).read_text())
    else:
        total, weeks = fetch(login, os.environ["GITHUB_TOKEN"])
    out.mkdir(parents=True, exist_ok=True)
    for theme in THEMES:
        svg = draw(total, weeks, theme)
        (out / f"contributions-{theme}.svg").write_text(svg)
        print(theme, len(svg) // 1024, "KB")


if __name__ == "__main__":
    main()
