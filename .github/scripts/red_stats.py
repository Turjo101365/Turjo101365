"""Generate red-themed GitHub stat cards (SVG) for the profile README.

Reads public data for one user through the GitHub GraphQL API and writes:
  assets/stats/overview.svg   - totals card
  assets/stats/languages.svg  - donut chart of languages (bytes, owned public repos)
  assets/stats/hours.svg      - bar chart of commits by hour of day (local time)
  assets/stats/monthly.svg    - bar chart of contributions per month (last 12 months)

Usage: GITHUB_TOKEN=... python red_stats.py <login> [utc_offset_hours]
       python red_stats.py --demo            (renders sample data, no network)
"""
import json
import math
import os
import sys
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

BG = "#131211"
CARD = "#1a1918"
LINE = "#2b2927"
TEXT = "#ecebe9"
MUTED = "#a9a5a0"
DIM = "#6e6a65"
RED = "#ef4444"
REDS = ["#ef4444", "#b91c1c", "#f87171", "#7f1d1d", "#fca5a5", "#dc2626", "#991b1b", "#fecaca"]
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"
MONO = "'JetBrains Mono', 'Fira Code', Consolas, monospace"
OUT = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "stats")


# ─────────────────────────────── data ───────────────────────────────
def gql(token, query, variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "User-Agent": "red-stats"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.load(r)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]


USER_Q = """
query($login:String!){
  user(login:$login){
    id name login
    followers{totalCount}
    repositories(ownerAffiliations:OWNER, privacy:PUBLIC, first:100, isFork:false){
      totalCount
      nodes{ name stargazerCount
        languages(first:10, orderBy:{field:SIZE, direction:DESC}){ edges{ size node{ name } } } }
    }
    repositoriesContributedTo(first:1, contributionTypes:[COMMIT,PULL_REQUEST,ISSUE,REPOSITORY]){totalCount}
    pullRequests{totalCount}
    issues{totalCount}
    contributionsCollection{
      totalCommitContributions
      contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount } } }
    }
  }
}"""

HIST_Q = """
query($login:String!, $repo:String!, $author:ID!, $cursor:String){
  repository(owner:$login, name:$repo){
    defaultBranchRef{ target{ ... on Commit{
      history(first:100, after:$cursor, author:{id:$author}){
        pageInfo{ hasNextPage endCursor } nodes{ committedDate } } } } }
  }
}"""


def collect(login, token, offset):
    u = gql(token, USER_Q, {"login": login})["user"]
    repos = u["repositories"]["nodes"]
    langs = Counter()
    for r in repos:
        for e in r["languages"]["edges"]:
            langs[e["node"]["name"]] += e["size"]
    hours = [0] * 24
    tz = timezone(timedelta(hours=offset))
    for r in repos:
        cursor = None
        for _ in range(10):  # up to 1000 commits per repo
            d = gql(token, HIST_Q, {"login": login, "repo": r["name"], "author": u["id"], "cursor": cursor})
            ref = (d["repository"] or {}).get("defaultBranchRef")
            if not ref:
                break
            h = ref["target"]["history"]
            for n in h["nodes"]:
                t = datetime.fromisoformat(n["committedDate"].replace("Z", "+00:00")).astimezone(tz)
                hours[t.hour] += 1
            if not h["pageInfo"]["hasNextPage"]:
                break
            cursor = h["pageInfo"]["endCursor"]
    months = defaultdict(int)
    for w in u["contributionsCollection"]["contributionCalendar"]["weeks"]:
        for day in w["contributionDays"]:
            months[day["date"][:7]] += day["contributionCount"]
    return {
        "name": u["name"] or u["login"],
        "totals": [
            ("Contributions (last year)", u["contributionsCollection"]["contributionCalendar"]["totalContributions"]),
            ("Commits (last year)", u["contributionsCollection"]["totalCommitContributions"]),
            ("Pull requests", u["pullRequests"]["totalCount"]),
            ("Issues", u["issues"]["totalCount"]),
            ("Public repositories", u["repositories"]["totalCount"]),
            ("Contributed to", u["repositoriesContributedTo"]["totalCount"]),
            ("Stars earned", sum(r["stargazerCount"] for r in repos)),
            ("Followers", u["followers"]["totalCount"]),
        ],
        "langs": langs.most_common(),
        "hours": hours,
        "months": sorted(months.items())[-12:],
        "offset": offset,
    }


def demo():
    return {
        "name": "Demo User",
        "totals": [("Contributions (last year)", 490), ("Commits (last year)", 353), ("Pull requests", 84), ("Issues", 9),
                   ("Public repositories", 14), ("Contributed to", 27), ("Stars earned", 3), ("Followers", 1)],
        "langs": [("JavaScript", 900000), ("TypeScript", 420000), ("Python", 300000), ("C#", 120000), ("PHP", 60000), ("CSS", 50000), ("HTML", 20000)],
        "hours": [17, 12, 13, 7, 0, 0, 0, 7, 1, 4, 12, 27, 47, 18, 6, 10, 24, 24, 26, 17, 13, 20, 13, 9],
        "months": [(f"2026-{m:02d}", v) for m, v in zip(range(1, 13), [2, 5, 18, 60, 8, 3, 2, 40, 170, 70, 55, 30])],
        "offset": 6,
    }


# ─────────────────────────────── svg ───────────────────────────────
def frame(w, h, title, body, sub=""):
    sub_svg = f'<text x="{w-24}" y="38" text-anchor="end" font-family="{MONO}" font-size="11" fill="{DIM}">{escape(sub)}</text>' if sub else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(title)}">
<style>.f{{font-family:{FONT}}} .m{{font-family:{MONO}}} .in{{opacity:0;animation:in .8s ease-out forwards}} @keyframes in{{to{{opacity:1}}}} .grow{{transform-box:fill-box;transform-origin:bottom;animation:grow 1s cubic-bezier(.16,1,.3,1) both}} @keyframes grow{{from{{transform:scaleY(0)}}}}</style>
<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="10" fill="{BG}" stroke="{LINE}"/>
<rect x="24" y="24" width="4" height="18" fill="{RED}"/>
<text x="38" y="39" class="f" font-size="17" font-weight="700" fill="{TEXT}">{escape(title)}</text>{sub_svg}
<line x1="24" y1="56" x2="{w-24}" y2="56" stroke="{LINE}"/>
{body}
</svg>"""


def overview(d):
    w, h = 495, 230
    rows = []
    for i, (label, val) in enumerate(d["totals"]):
        col, row = i % 2, i // 2
        x, y = 30 + col * 232, 88 + row * 36
        rows.append(
            f'<g class="in" style="animation-delay:{i*0.07:.2f}s"><circle cx="{x+4}" cy="{y-5}" r="3.5" fill="{REDS[i % 3]}"/>'
            f'<text x="{x+16}" y="{y}" class="f" font-size="13" fill="{MUTED}">{escape(label)}</text>'
            f'<text x="{x+210}" y="{y}" text-anchor="end" class="m" font-size="14" font-weight="700" fill="{TEXT}">{val:,}</text></g>'
        )
    return frame(w, h, "GitHub Stats", "\n".join(rows), "live · public data")


def languages(d):
    w, h = 495, 230
    langs = d["langs"][:7]
    total = sum(v for _, v in d["langs"]) or 1
    other = total - sum(v for _, v in langs)
    if other > 0:
        langs = langs + [("Other", other)]
    cx, cy, r, rin = 385, 140, 70, 44
    a0 = -math.pi / 2
    arcs, legend = [], []
    for i, (name, v) in enumerate(langs):
        frac = v / total
        a1 = a0 + frac * 2 * math.pi
        large = 1 if a1 - a0 > math.pi else 0
        p = (f"M{cx+r*math.cos(a0):.2f},{cy+r*math.sin(a0):.2f} A{r},{r} 0 {large} 1 {cx+r*math.cos(a1):.2f},{cy+r*math.sin(a1):.2f} "
             f"L{cx+rin*math.cos(a1):.2f},{cy+rin*math.sin(a1):.2f} A{rin},{rin} 0 {large} 0 {cx+rin*math.cos(a0):.2f},{cy+rin*math.sin(a0):.2f} Z")
        color = "#3a3734" if name == "Other" else REDS[i % len(REDS)]
        arcs.append(f'<path d="{p}" fill="{color}" stroke="{BG}" stroke-width="2" class="in" style="animation-delay:{i*0.08:.2f}s"/>')
        y = 84 + i * 18
        a0 = a1
        legend.append(f'<g class="in" style="animation-delay:{i*0.08:.2f}s"><rect x="30" y="{y-9}" width="10" height="10" rx="2" fill="{color}"/>'
                      f'<text x="48" y="{y}" class="f" font-size="12.5" fill="{TEXT}">{escape(name)}</text>'
                      f'<text x="250" y="{y}" text-anchor="end" class="m" font-size="12" fill="{MUTED}">{frac*100:.1f}%</text></g>')
    centre = f'<text x="{cx}" y="{cy+5}" text-anchor="middle" class="m" font-size="13" font-weight="700" fill="{TEXT}">{len(d["langs"])} langs</text>'
    return frame(w, h, "Languages", "\n".join(legend + arcs) + centre, "by code size · own repos")


def bars(w, h, title, sub, labels, values, label_every=1):
    x0, x1, y0, y1 = 48, w - 24, 76, h - 34
    vmax = max(values) or 1
    raw = vmax / 4
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    tick = next(m * mag for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * mag >= raw)
    top = tick * 4
    n = len(values)
    bw = (x1 - x0) / n
    out = []
    for k in range(5):
        v = top * k / 4
        y = y1 - (y1 - y0) * k / 4
        out.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x1}" y2="{y:.1f}" stroke="{LINE}"/>'
                   f'<text x="{x0-8}" y="{y+4:.1f}" text-anchor="end" class="m" font-size="10" fill="{DIM}">{v:g}</text>')
    peak = values.index(vmax)
    for i, v in enumerate(values):
        bh = (y1 - y0) * v / top
        x = x0 + i * bw + bw * 0.15
        color = RED if i == peak else "#b91c1c"
        out.append(f'<rect class="grow" style="animation-delay:{i*0.03:.2f}s" x="{x:.1f}" y="{y1-bh:.1f}" width="{bw*0.7:.1f}" height="{max(bh,0):.1f}" rx="2" fill="{color}"><title>{escape(labels[i])}: {v}</title></rect>')
        if i % label_every == 0:
            out.append(f'<text x="{x+bw*0.35:.1f}" y="{y1+16}" text-anchor="middle" class="m" font-size="10" fill="{MUTED}">{escape(labels[i])}</text>')
    return frame(w, h, title, "\n".join(out), sub)


def hours_card(d):
    labels = [str(i) for i in range(24)]
    sign = "+" if d["offset"] >= 0 else "-"
    return bars(495, 230, "Commits by Hour", f"UTC{sign}{abs(d['offset'])} · own repos", labels, d["hours"], 3)


def monthly_card(d):
    labels = [datetime.strptime(m, "%Y-%m").strftime("%b") for m, _ in d["months"]]
    return bars(1000, 240, "Contributions per Month", "last 12 months", labels, [v for _, v in d["months"]])


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--demo":
        d = demo()
    else:
        login = sys.argv[1]
        offset = int(sys.argv[2]) if len(sys.argv) > 2 else 0
        d = collect(login, os.environ["GITHUB_TOKEN"], offset)
    os.makedirs(OUT, exist_ok=True)
    for name, svg in [("overview", overview(d)), ("languages", languages(d)), ("hours", hours_card(d)), ("monthly", monthly_card(d))]:
        with open(os.path.join(OUT, f"{name}.svg"), "w", encoding="utf-8") as f:
            f.write(svg)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
