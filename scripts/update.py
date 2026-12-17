"""Redraws the profile README from live GitHub data. Run daily by .github/workflows/readme.yml.

GitHub strips CSS from READMEs, so each row is a small SVG. Every SVG comes in
dark/light and desktop/phone versions. Icons are Octicons (MIT, github.com/primer/octicons).

    GH_TOKEN=... python3 scripts/update.py      python3 scripts/update.py --test
"""
import json, os, re, sys, urllib.request
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path

USER = "ninadvyas"
ROOT = Path(__file__).resolve().parent.parent
ICONS = json.loads((ROOT / "scripts/icons.json").read_text())

# Edit this list by hand: icon, linked name, its drawn width, text, link.
BUILDING = [
    ("pulse", "effect-scan", 69, "see why every React useEffect runs", "https://effect-scan.makerhouse.in"),
    ("unmute", "", 0, "A Mac app that adds keyboard sounds", ""),
    ("apps", "", 0, "A library of React components", ""),
    ("credit-card", "", 0, "A tool that wins back failed subscription payments", ""),
    ("rocket", "Night Boat", 65, "a 3D boat game that runs in the browser", "https://boat.ninad.wtf"),
]
LINKS = [
    ("Website", 52, "https://ninad.wtf"),
    ("X", 10, "https://x.com/ninadtwt"),
    ("LinkedIn", 53, "https://www.linkedin.com/in/ninadvyas/"),
    ("Mail", 26, "mailto:remoteninad@gmail.com"),
]

LEVELS = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
THEMES = {
    "dark": dict(text="#9198a1", strong="#f0f6fc", title="#4493f8", open="#3fb950", merged="#ab7df8",
                 days=["#2d333b", "#0e4429", "#006d32", "#26a641", "#39d353"]),
    "light": dict(text="#6e7781", strong="#1f2328", title="#0366d6", open="#1a7f37", merged="#8250df",
                  days=["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"]),
}
# Units are the same on both; `scale` turns them into pixels.
# `gap` is the space above a section title, `after` runs from the title to its first row.
SIZES = {
    "": dict(scale=0.93, row=21.5, gap=16.25, after=26.25, width=454, chars=60),
    "-phone": dict(scale=0.82, row=30, gap=22, after=24, width=350, chars=46),
}


# ---- data ----

def api(path, body=None):
    request = urllib.request.Request(
        "https://api.github.com/" + path,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"], "User-Agent": "profile-readme"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch():
    result = api("graphql", {"query": """
      query($user: String!, $merged: String!, $recent: String!) {
        user(login: $user) {
          createdAt
          followers { totalCount }
          issues { totalCount }
          issueComments { totalCount }
          pullRequests { totalCount }
          repositories(ownerAffiliations: OWNER) { totalCount }
          repositoriesContributedTo(includeUserRepositories: true) { totalCount }
          contributionsCollection { contributionCalendar {
            totalContributions
            weeks { contributionDays { contributionCount contributionLevel } }
          } }
        }
        merged: search(type: ISSUE, query: $merged) { issueCount }
        recent: search(type: ISSUE, query: $recent, first: 50) {
          nodes { ... on PullRequest { title url state repository { nameWithOwner isPrivate } } }
        }
      }""", "variables": {
        "user": USER,
        "merged": f"author:{USER} is:pr is:merged is:public -user:{USER}",
        "recent": f"author:{USER} is:pr is:public -user:{USER} sort:created-desc",
    }})
    if result.get("errors"):
        raise SystemExit(f"GitHub returned an error: {result['errors']}")
    data, user = result["data"], result["data"]["user"]
    calendar = user["contributionsCollection"]["contributionCalendar"]
    days = [day for week in calendar["weeks"] for day in week["contributionDays"]]
    pulls = [p for p in data["recent"]["nodes"]
             if p["state"] in ("OPEN", "MERGED") and not p["repository"]["isPrivate"]][:4]
    return dict(
        years=years_since(datetime.fromisoformat(user["createdAt"].replace("Z", "+00:00")).date(),
                          datetime.now(timezone.utc).date()),
        followers=user["followers"]["totalCount"],
        contributed=user["repositoriesContributedTo"]["totalCount"],
        commits=api(f"search/commits?q=author:{USER}&per_page=1")["total_count"],
        contributions=calendar["totalContributions"],
        pulls_opened=user["pullRequests"]["totalCount"],
        merged=data["merged"]["issueCount"],
        issues=user["issues"]["totalCount"],
        streak=best_streak([day["contributionCount"] for day in days]),
        comments=user["issueComments"]["totalCount"],
        repositories=user["repositories"]["totalCount"],
        squares=[LEVELS.index(day["contributionLevel"]) for day in days[-14:]],
        pulls=[(clean(p["title"]), p["url"], p["state"].lower()) for p in pulls],
    )


def years_since(start, today):
    return today.year - start.year - ((today.month, today.day) < (start.month, start.day))


def best_streak(counts):
    best = run = 0
    for count in counts:
        run = run + 1 if count else 0
        best = max(best, run)
    return best


def clean(title):
    """'fix(web): reset the `key`' -> 'Reset the key'"""
    title = re.sub(r"^[\w()/.,-]+!?: ", "", title).replace("`", "").strip()
    return title[:1].upper() + title[1:]


def shorten(text, limit):
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


# ---- drawing ----

def icon(name, color, y=5):
    return f'<g transform="translate(1,{y})" fill="{color}">{ICONS[name]}</g>'


def text(x, y, value, color, extra=""):
    return f'<text x="{x}" y="{y}" fill="{color}"{extra}>{escape(value)}</text>'


def link_text(value, width, color):
    return (text(0, 18, value, color, f' textLength="{width}"')
            + f'<rect y="22" width="{width}" height="1" fill="{color}"/>')


def picture(name, alt, draw):
    """Writes the four versions of one image and returns its README markup.

    draw(theme, size) returns (svg body, width, height) in units.
    Desktop comes first: when someone forces a theme, GitHub uses the first match.
    """
    sources = []
    for suffix, size in SIZES.items():
        for theme, colors in THEMES.items():
            body, width, height = draw(colors, size)
            file = f"assets/{name}-{theme}{suffix}.svg"
            (ROOT / file).write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" width="{width * size["scale"]:.2f}" '
                f'height="{height * size["scale"]:.2f}" viewBox="0 0 {width} {height}" '
                f'font-family="-apple-system,\'Segoe UI\',Helvetica,Arial,sans-serif" font-size="14">{body}</svg>\n')
            screen = "(max-width: 600px)" if suffix else "(min-width: 601px)"
            sources.append(f'<source media="{screen} and (prefers-color-scheme: {theme})" srcset="{file}">')
    return (f'<picture>{"".join(sources)}<img src="assets/{name}-light.svg" '
            f'alt="{escape(alt)}" align="top"></picture>')


def lift(size):
    """How far a row moves up so its icon, text and underline stay inside a short row."""
    return min((size["row"] - 16) / 2, size["row"] - 18.05, 5) - 5


def line(name, alt, draw):
    """One row of content. draw(theme, size) returns (svg body, width)."""
    def shifted(c, s):
        body, width = draw(c, s)
        return f'<g transform="translate(0,{lift(s):.2f})">{body}</g>', width, s["row"]
    return picture(name, alt, shifted)


def anchor(url, content):
    return f'<a href="{escape(url)}">{content}</a>'


def title_body(colors, icon_name, label, top):
    return icon(icon_name, colors["title"], top + 1) + text(26, top + 15, label, colors["title"], ' font-size="16"')


def title(name, icon_name, label, first=False):
    def draw(c, s):
        gap = 0 if first else s["gap"]
        return title_body(c, icon_name, label, gap), s["width"], gap + s["after"]
    return picture(name, label, draw)


def building():
    rows = [title("building", "tools", "Building", first=True)]
    for n, (icon_name, name, width, label, url) in enumerate(BUILDING, 1):
        if not url:
            rows.append(line(f"building-{n}", label, lambda c, s: (
                icon(icon_name, c["text"]) + text(26, 18, label, c["text"]), s["width"])))
            continue
        rows.append(
            line(f"building-{n}-icon", "", lambda c, s: (icon(icon_name, c["text"]), 26))
            + anchor(url, line(f"building-{n}-name", name, lambda c, s: (
                link_text(name, width, c["strong"]), width)))
            + line(f"building-{n}-text", ": " + label, lambda c, s: (
                text(0, 18, ": " + label, c["text"]), 350 - 26 - width)))
    return rows


def activity(d):
    left = [
        ("clock", f"Joined GitHub {d['years']} years ago"), ("people", f"Followed by {d['followers']} users"),
        ("git-commit", f"{d['commits']} Commits"), ("git-pull-request", f"{d['pulls_opened']} Pull requests opened"),
        ("issue-opened", f"{d['issues']} Issues opened"), ("comment", f"{d['comments']} Issue comments"),
    ]
    right = [
        None, ("repo-push", f"Contributed to {d['contributed']} repositories"),
        ("calendar", f"{d['contributions']} Contributions in a year"),
        ("git-merge", f"{d['merged']} Merged in other projects"),
        ("zap", f"Best streak {d['streak']} days"), ("repo", f"{d['repositories']} Repositories"),
    ]

    def cell(item, x, y, c):
        if item is None:
            squares = "".join(f'<rect x="{1 + n * 15}" y="7.5" width="11" height="11" rx="2" fill="{c["days"][level]}"/>'
                              for n, level in enumerate(d["squares"]))
            return f'<g transform="translate({x},{y})">{squares}</g>'
        label = re.sub(r"(\d+)", rf'<tspan fill="{c["strong"]}">\1</tspan>', escape(item[1]))
        return (f'<g transform="translate({x},{y})">{icon(item[0], c["text"])}'
                f'<text x="26" y="18" fill="{c["text"]}">{label}</text></g>')

    def draw(c, s):
        # Two columns on desktop; on phones the text would be too small, so one.
        columns = [left, right] if s["width"] > 400 else [[None] + left + right[1:]]
        body = title_body(c, "graph", "Activity", s["gap"])
        top = s["gap"] + s["after"]
        for n, column in enumerate(columns):
            body += "".join(cell(item, n * 241, top + lift(s) + k * s["row"], c) for k, item in enumerate(column))
        return body, s["width"], top + len(columns[0]) * s["row"]

    alt = "Activity: " + ", ".join(item[1] for item in left + right[1:])
    return [picture("activity", alt, draw)]


def pull_requests(pulls):
    rows = [title("pulls", "git-pull-request", "Pull requests")]
    for n, (name, url, state) in enumerate(pulls, 1):
        rows.append(anchor(url, line(f"pull-{n}", f"{name} ({state})", lambda c, s: (
            icon("git-merge" if state == "merged" else "git-pull-request", c[state])
            + text(26, 18, shorten(name, s["chars"]), c["text"]), s["width"]))))
    return rows


def links():
    slash = line("slash", "/", lambda c, s: (
        text(10, 18, "/", c["text"], ' text-anchor="middle"'), 20))
    row = slash.join(anchor(url, line(f"link-{name.lower()}", name, lambda c, s: (
        link_text(name, width, c["strong"]), width))) for name, width, url in LINKS)
    return [title("links", "comment-discussion", "Links"),
            line("links-icon", "", lambda c, s: (icon("mention", c["text"]), 26)) + row]


def main():
    data = fetch()  # fails before anything is written, so the last good page stays up
    (ROOT / "assets").mkdir(exist_ok=True)
    rows = building() + activity(data) + pull_requests(data["pulls"]) + links()
    (ROOT / "README.md").write_text(
        "<!-- Made by scripts/update.py. Edit that file, not this one. -->\n"
        # <sub> has no line height on GitHub, so rows can sit closer than 24px.
        "<div><sub><div>" + "<br>\n".join(rows) + "</div></sub></div>\n")
    print(json.dumps(data, indent=1))


def test():
    assert clean("cmd/k8s-operator: clean up HA Ingress") == "Clean up HA Ingress"
    assert clean("fix(web): reset the `key`") == "Reset the key"
    assert clean("Don't encode a function's JSDoc") == "Don't encode a function's JSDoc"
    assert best_streak([0, 1, 2, 0, 3, 1, 1]) == 3
    assert years_since(date(2022, 10, 7), date(2026, 10, 6)) == 3
    assert years_since(date(2022, 10, 7), date(2026, 10, 7)) == 4
    assert shorten("abcdef", 4) == "abc…"
    print("ok")


if __name__ == "__main__":
    test() if "--test" in sys.argv else main()
