#!/usr/bin/env python3
"""Build index.html for the Dev-gu portfolio.

    python3 tools/build.py [--clones DIR --repos-json FILE] [--capture]

* Asks the GitHub API for every public repo of the owner.
* Sorts each one into a type section (games, mods, add-ons, ...) by scoring its
  topics, name, description, README and files against "types" in projects.json.
  A section exists only while something is in it. The GitHub topic
  "section-<name>" makes a section of its own, no code needed.
* Works out the tech stack of each repo from its files ("stacks").
* Counts commits by hour for the chart in the about section.
* --capture takes a screenshot of web projects that have no picture yet.
* --clones/--repos-json build offline from local clones and a saved API answer.

Runs in GitHub Actions (see .github/workflows/rebuild.yml).
Requires: pip install markdown pillow  (and playwright for --capture)
"""
import argparse
import collections
import datetime as dt
import hashlib
import html
import io
import json
import os
import random
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, urljoin

import markdown
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "assets" / "shots"
PALETTE = ["#ff8f70", "#8fb4ff", "#f4c24f", "#5fc4c9", "#b59cff", "#f29aa8", "#7fd0a0"]
SKY = ["#0c1a40", "#142a5e", "#213a70", "#363f76"]  # project bands, midnight to almost dawn
E = html.escape

# ----------------------------------------------------------------- GitHub


class Source:
    """Reads repos from the GitHub API, or from local clones when given."""

    def __init__(self, owner, clones=None):
        self.owner, self.clones = owner, clones and Path(clones)
        self.token = os.environ.get("GITHUB_TOKEN")

    def get(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": "portfolio-builder"})
        if self.token and url.startswith("https://api.github.com/"):
            req.add_header("Authorization", f"Bearer {self.token}")
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()

    def api(self, path):
        """Parsed answer, or None when GitHub says it isn't there."""
        try:
            return json.loads(self.get("https://api.github.com/" + path))
        except urllib.error.HTTPError as e:
            if e.code in (404, 409):  # missing, or an empty repo
                return None
            raise

    def repos(self):
        out, page = [], 1
        while True:
            data = self.api(f"users/{self.owner}/repos?per_page=100&page={page}&type=owner") or []
            out += data
            if len(data) < 100:
                return out
            page += 1

    def release(self, r):
        if self.clones:
            return r.get("_release")
        rel = self.api(f"repos/{self.owner}/{r['name']}/releases/latest")
        return rel and {"tag": rel["tag_name"]}

    def tree(self, repo):
        """{path: (blob sha, size)}"""
        if self.clones:
            out = subprocess.run(["git", "-C", str(self.clones / repo), "ls-tree", "-r", "-l", "HEAD"],
                                 capture_output=True, text=True, check=True).stdout
            rows = (line.split("\t", 1) for line in out.splitlines())
            return {p: (m.split()[2], int(m.split()[3]) if m.split()[3].isdigit() else 0) for m, p in rows}
        t = self.api(f"repos/{self.owner}/{repo}/git/trees/HEAD?recursive=1")
        return {x["path"]: (x["sha"], x.get("size", 0)) for x in (t or {}).get("tree", []) if x["type"] == "blob"}

    def file(self, repo, path):
        if self.clones:
            return (self.clones / repo / path).read_bytes()
        return self.get(f"https://raw.githubusercontent.com/{self.owner}/{repo}/HEAD/{quote(path)}")

    def commit_log(self, repo):
        """[(sha, author, iso date with the author's own UTC offset)]. The API
        turns every date into UTC, so this reads git itself."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            path = self.clones / repo if self.clones else Path(tmp) / "r.git"
            if not self.clones:
                subprocess.run(["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", "clone", "-q", "--bare", "--filter=tree:0",
                                f"https://github.com/{self.owner}/{repo}.git", str(path)],
                               check=True, timeout=180, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            out = subprocess.run(["git", "-C", str(path), "log", "--format=%H%x09%an%x09%aI"],
                                 capture_output=True, text=True, check=True).stdout
        return [line.split("\t") for line in out.splitlines()]

# ----------------------------------------------------------------- text


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pretty_name(repo):
    return " ".join(w if w.isupper() else w[:1].upper() + w[1:] for w in re.split(r"[-_]+", repo) if w)


def first_paragraph(md):
    for block in re.split(r"\n\s*\n", md):
        b = block.strip()
        if not b or b.startswith(("#", "!", "|", "```", "<", ">", "-", "*")):
            continue
        b = " ".join(re.sub(r"[*_`]", "", re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", b)).split())
        if len(b) > 200:
            b = b[:200].rsplit(" ", 1)[0].rstrip(",.;:") + "…"
        return b
    return ""


def render_md(text, owner, repo):
    slug = slugify(repo)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "toc"])
    bases = {"src": f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/",
             "href": f"https://github.com/{owner}/{repo}/blob/HEAD/"}

    def fix(m):
        attr, url = m.groups()
        if url.startswith("#"):
            return f'href="#md-{slug}-{url[1:]}"'
        return f'{attr}="{urljoin(bases[attr], url)}"'

    body = re.sub(r'\b(src|href)="([^"]*)"', fix, body)
    body = re.sub(r'<a href="(https?:[^"]*)"', r'<a href="\1" target="_blank" rel="noopener"', body)
    body = re.sub(r'<(h[1-6]) id="([^"]+)"', rf'<\1 id="md-{slug}-\2"', body)
    body = body.replace("<img ", '<img loading="lazy" ')
    return body.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")

# ----------------------------------------------------------------- sorting


def hit(rule, key, text):
    return bool(rule.get(key) and re.search(rule[key], text, re.I | re.M))


def pick_type(cfg, name, desc, topics, intro="", paths=""):
    """Id of the best matching type. The page's own script sorts brand-new
    repos with the same rules, so keep sortRepo() in template.html in step."""
    for t in topics:
        if t.startswith("section-") and t != "section-":
            return t[8:]
    best, top = "more", 0
    for t in cfg["types"]:
        score = (12 * bool(set(topics) & set(t.get("topics", []))) + 6 * hit(t, "match", re.sub(r"[-_]", " ", name))
                 + 5 * hit(t, "match", desc) + 3 * hit(t, "match", intro) + 3 * hit(t, "paths", paths))
        if score > top:
            best, top = t["id"], score
    return best


SKIP_DIRS = re.compile(r"(^|/)(node_modules|vendor|third[-_]?party|dist|build|external|deps)/|\.min\.js$", re.I)


def find_stack(cfg, tree, readme):
    """Languages that make up at least 8% of the code, then the tech."""
    ext_of = {e: s["name"] for s in cfg["stacks"] for e in s.get("ext", [])}
    sizes = collections.Counter()
    for path, (_, size) in tree.items():
        name = ext_of.get(path.rsplit(".", 1)[-1].lower())
        if name and not SKIP_DIRS.search(path):
            sizes[name] += size
    total = sum(sizes.values())
    langs = [n for n, s in sizes.most_common(3) if s >= total * .08]
    paths = "\n".join(tree)
    return langs + [s["name"] for s in cfg["stacks"]
                    if not s.get("ext") and (hit(s, "match", readme) or hit(s, "paths", paths))]

# ----------------------------------------------------------------- pictures


def save_webp(data, dest):
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((1280, 1280))
    im.save(dest, "WEBP", quality=80, method=6)


def looks_blank(data):
    """True for a screenshot that is nearly all one colour: a game that failed
    to start, or an error line on an empty page."""
    im = Image.open(io.BytesIO(data)).convert("RGB").resize((96, 54)).quantize(16)
    return max(n for n, _ in im.getcolors()) > 96 * 54 * .95


def repo_picture(src, repo, slug, path, tree):
    sha = tree[path][0][:8]
    dest = SHOTS / f"{slug}-{sha}.webp"
    if not dest.exists():
        save_webp(src.file(repo, path), dest)
    return dest


def readme_picture(readme, tree):
    """First picture in the README that lives in the repo."""
    for m in re.finditer(r'!\[[^\]]*\]\(([^)\s]+)|<img[^>]*?src="([^"]+)"', readme):
        path = (m.group(1) or m.group(2)).removeprefix("./")
        if path in tree and path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")) and tree[path][1] > 15000:
            return path
    return None


def capture(url, dest):
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1280, "height": 720})
            pg.goto(url, wait_until="load", timeout=45000)
            pg.wait_for_timeout(5000)
            data = pg.screenshot()
            b.close()
        if looks_blank(data):
            print("  blank screenshot skipped:", url)
            return
        save_webp(data, dest)
        print("  captured", url)
    except Exception as e:
        print("  capture failed", url, e)


def find_pictures(src, p, readme, tree, do_capture):
    slug, repo = p["slug"], p["repo"]
    try:
        paths = [c for c in p.get("cover", []) if c in tree]
        title, play = SHOTS / f"{slug}.webp", SHOTS / f"{slug}-play.webp"
        if paths:
            found = [repo_picture(src, repo, slug, c, tree) for c in paths[:2]]
        elif title.exists():
            found = [title] + [play] * play.exists()
        elif first := readme_picture(readme, tree):
            found = [repo_picture(src, repo, slug, first, tree)]
        else:
            if do_capture and p["web"]:
                capture(p["play"], title)
            found = [title] * title.exists()
    except Exception as e:
        print("  no picture for", repo, e)
        found = []
    for old in SHOTS.glob(f"{slug}-????????.webp"):
        if old not in found and re.fullmatch(r"[0-9a-f]{8}", old.stem[len(slug) + 1:]):
            old.unlink()
    return [f"assets/shots/{f.name}" for f in found]

# ----------------------------------------------------------------- collect


def collect(cfg, src, repos, do_capture):
    owner = cfg["owner"]
    curated = {p["repo"].lower(): p for p in cfg["projects"]}
    skip = {e.lower() for e in cfg.get("exclude", [])} | {owner.lower()}
    projects = []
    for r in repos:
        name = r["name"]
        if r.get("fork") or r.get("private") or r.get("archived") or name.lower() in skip:
            continue
        mine = curated.get(name.lower())
        p = dict(mine or {}, repo=name, slug=slugify(name))
        tree = src.tree(name)
        readme_path = next((f for f in tree if f.lower() == "readme.md"), None)
        readme = src.file(name, readme_path).decode("utf-8", "replace") if readme_path else ""
        if p.get("readme_fallback") and len(readme.strip()) < 200:
            readme = (ROOT / p["readme_fallback"]).read_text(encoding="utf-8")

        release = src.release(r)
        p["version"] = release["tag"] if release and re.match(r"v?\d", release["tag"]) else ""
        p["src"] = f"https://github.com/{owner}/{name}"
        home = (r.get("homepage") or "").strip()
        home = home if re.match(r"https?://", home) else ""
        live = home or (f"https://{owner.lower()}.github.io/{name}/" if r.get("has_pages") else "")
        p["web"] = bool(live) and "github.com/" not in live
        desc, topics = r.get("description") or "", r.get("topics") or []
        if not p.get("type"):
            plain = re.sub(r"<[^>]+>", " ", readme)
            p["type"] = pick_type(cfg, name, desc, topics, plain[:600], "\n".join(tree))
        if not p.get("play"):
            if live:
                p["play"] = live
                p.setdefault("play_label", "Play" if p["type"] == "games" else "Open")
            elif release:
                p["play"] = p["src"] + "/releases/latest"
                p.setdefault("play_label", "Download")
            elif mine or len(readme.strip()) >= 200:
                p["play"], p["play_label"] = p["src"], "View code"
            else:
                print("  skipped, nothing to show yet:", name)
                continue
        p.setdefault("play_label", "Open")
        p.setdefault("title", pretty_name(name))
        if not p.get("tagline"):
            p["tagline"] = desc or first_paragraph(readme) or "Something new. Details soon."
            p.setdefault("blurb", first_paragraph(readme) if desc else "")
        p["stack"] = find_stack(cfg, tree, readme)
        p.setdefault("accent", PALETTE[int(hashlib.md5(name.encode()).hexdigest(), 16) % len(PALETTE)])
        p["readme_html"] = render_md(readme, owner, name) if readme else ""
        p["updated"] = r.get("pushed_at") or ""
        p["pics"] = find_pictures(src, p, readme, tree, do_capture)
        # a second place on the page: written in "also", or found by a type's "also" rule
        second = {a["type"]: a for a in p.pop("also", [])}
        for t in cfg["types"]:
            if hit(t, "also", "\n".join(tree)):
                second.setdefault(t["id"], {"type": t["id"]})
        second.pop(p["type"], None)
        p["more_places"] = []
        for t, own in second.items():
            e = {**p, **own, "home": p["slug"], "slug": f"{p['slug']}-{t}"}
            if own.get("cover"):
                e["pics"] = find_pictures(src, e, readme, tree, False)
            p["more_places"].append(e)
        projects.append(p)
    order = {k: i for i, k in enumerate(curated)}
    projects.sort(key=lambda p: p["updated"], reverse=True)
    projects.sort(key=lambda p: order.get(p["repo"].lower(), 999))
    return projects


def commit_times(cfg, src, projects):
    """Own-clock times of the owner's commits. Ones stamped UTC come from
    cloud machines and say nothing about the hour it really was."""
    seen = {}
    for p in projects:
        try:
            for sha, who, when in src.commit_log(p["repo"]):
                if who in cfg["commit_names"] and not when.endswith(("+00:00", "Z")):
                    seen[sha] = dt.datetime.fromisoformat(when)
        except Exception as e:
            print("  no commit log for", p["repo"], repr(e))
    return sorted(seen.values())

# ----------------------------------------------------------------- html


def updated(iso):
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("Updated %b %-d, %Y") if iso else ""


def project(p, big):
    pics = "".join(f'<img src="{s}" alt="{E(p["title"]) + (" in action" if i else "")}" width="1280" height="720" loading="lazy">'
                   for i, s in enumerate(p["pics"]))
    pics = pics or f'<span class="poster" style="--n:{max(map(len, p["title"].split()))}">{E(p["title"])}</span>'
    facts = [f"<span>{E(p['version'])}</span>" if p["version"] else "",
             f"<span>Made with {E(p['made_with'])}</span>" if p.get("made_with") else "",
             f'<span data-updated="{p["updated"]}">{updated(p["updated"])}</span>']
    stats = "".join(f"<li><b>{E(a)}</b> {E(b)}</li>" for a, b in p.get("stats", [])) if big else ""
    links = f'<a class="btn main" href="{E(p["play"])}" target="_blank" rel="noopener">{E(p["play_label"])}<span class="sr"> {E(p["title"])}</span></a>'
    if p["readme_html"]:
        links += f'<button class="btn" type="button" data-readme="{p.get("home", p["slug"])}">Read more</button>'
    links += "".join(f'<a class="btn" href="{E(u)}" target="_blank" rel="noopener">{E(t)}</a>' for t, u in p.get("links", []))
    if p["play"] != p["src"]:
        links += f'<a class="btn" href="{p["src"]}" target="_blank" rel="noopener">Code</a>'
    find = E(" ".join([p["title"], p["repo"], p["type"], p["tagline"], p.get("made_with", ""), *p["stack"]]).lower())
    return f'''
<article class="item{" big" if big else ""}" id="{p["slug"]}" data-repo="{E(p["repo"])}" data-find="{find}" style="--c:{p["accent"]}">
  <a class="pic{" two" if len(p["pics"]) > 1 else ""}" href="{E(p["play"])}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">{pics}</a>
  <div class="txt">
    <h3>{E(p["title"])}</h3>
    <p class="tag">{E(p["tagline"])}</p>
    {f'<p>{E(p["blurb"])}</p>' if p.get("blurb") else ""}
    {f'<ul class="stats">{stats}</ul>' if stats else ""}
    <p class="facts">{"".join(facts)}</p>
    <div class="btns">{links}</div>
  </div>
  {"" if "home" in p else f'<template id="readme-{p["slug"]}" data-title="{E(p["title"])}" data-src="{p["src"]}">{p["readme_html"]}</template>'}
</article>'''


def mix(t):
    """Colour at t (0..1) along SKY."""
    x = t * (len(SKY) - 1)
    i = min(int(x), len(SKY) - 2)
    a, b = ([int(SKY[j][k:k + 2], 16) for k in (1, 3, 5)] for j in (i, i + 1))
    return "#" + "".join(f"{round(u + (v - u) * (x - i)):02x}" for u, v in zip(a, b))


def sections(cfg, projects):
    types = {t["id"]: t for t in cfg["types"]}
    projects = [e for p in projects for e in (p, *p["more_places"])]
    used = {p["type"] for p in projects}
    for t in sorted(used - set(types)):  # from "section-<name>" topics
        types[t] = {"id": t, "title": t.replace("-", " ").capitalize(), "desc": ""}
    more = types.pop("more")
    shown = [t for t in [*types.values(), more] if t["id"] in used]
    out, nav = "", ""
    for i, t in enumerate(shown):
        items = [p for p in projects if p["type"] == t["id"]]
        lead = len(items) != 2  # two sit side by side, otherwise the first one leads
        body = project(items[0], True) if lead else ""
        rest = items[1:] if lead else items
        body += f'<div class="grid">{"".join(project(p, False) for p in rest)}</div>'
        nav += f'<a href="#{t["id"]}">{E(t["title"])}</a>'
        out += f'''
<section class="band type" id="{t["id"]}" style="--band:{mix(i / max(1, len(shown) - 1))}"><div class="in">
  <header class="head"><h2>{E(t["title"])}</h2><p>{E(t["desc"])}</p></header>{body}
</div></section>'''
    return out, nav


def stack_list(cfg, projects):
    uses = collections.defaultdict(list)
    for p in projects:
        for s in p["stack"]:
            uses[s].append(p)
    return "".join(
        f'<li><button type="button" data-stack="{E(s.lower())}">{E(s)}</button><span>'
        + ", ".join(f'<a href="#{p["slug"]}">{E(p["title"])}</a>' for p in ps) + "</span></li>"
        for s, ps in sorted(uses.items(), key=lambda x: -len(x[1])))


def hour(h):
    return f"{h % 12 or 12} {'am' if h < 12 else 'pm'}"


def busiest(times):
    n = collections.Counter(t.hour for t in times)
    return max(n, key=lambda h: (n[h], h < 6))


def night_chart(times):
    if len(times) < 20:
        return ""
    n = collections.Counter(t.hour for t in times)
    top, most = max(n.values()), busiest(times)
    late = sum(n[h] for h in (22, 23, 0, 1, 2, 3, 4))
    bars = "".join(f'<i class="{"late" if h >= 22 or h < 5 else ""}" style="height:{max(1.5, 100 * n[h] / top):.0f}%" title="{hour(h)}: {n[h]}"></i>'
                   for h in [*range(12, 24), *range(12)])
    return f'''<figure class="chart">
  <figcaption><b>My busiest hour is {hour(most)}</b>{late} of my last {len(times)} commits landed between 10 pm and 5 am.</figcaption>
  <div class="bars" role="img" aria-label="Commits by hour of the day, busiest at {hour(most)}">{bars}</div>
  <div class="axis" aria-hidden="true"><span>noon</span><span>6 pm</span><span>midnight</span><span>6 am</span></div>
</figure>'''


def short(n):
    """6115996254 -> 6.1 billion"""
    for size, word in ((1e9, " billion"), (1e6, " million"), (1e3, "k")):
        if n >= size:
            return f"{n / size:.1f}".removesuffix(".0") + word
    return str(n)


def load_usage(cfg, src):
    """usage.json, or the tracker's newer totals from the status branch."""
    f = ROOT / "usage.json"
    mine = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    try:
        live = json.loads(src.get(cfg["status_url"]))
        if not mine or total(live) >= total(mine):
            return {**live, "covers": (mine or {}).get("covers", "")}
    except Exception as e:
        print("  no live usage yet, using usage.json:", e)
    return mine


def total(u):
    return sum(map(sum, u["models"].values()))


def day(iso):
    return dt.date.fromisoformat(iso).strftime("%b %-d, %Y")


def usage_band(u):
    """Claude usage. Nothing here is estimated. showUsage() in template.html
    draws the stats, the squares and the bars, and keeps it all current."""
    if not u:
        return ""
    _, wrote, reread, _ = (sum(m[i] for m in u["models"].values()) for i in range(4))
    everything = total(u)
    return f'''
<section class="band tokens" id="tokens"><div class="in">
  <p class="huge" data-u="short">{short(everything)}</p>
  <h2>Claude tokens burned</h2>
  <dl class="nums" id="nums"></dl>
  <div class="year" id="year" hidden>
    <p class="read" id="read" aria-live="polite"></p>
    <div class="scroll"><div class="squares" id="squares"></div></div>
    <p class="key"><span>Less</span><i></i><i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="l4"></i><span>More</span></p>
  </div>
  <div class="two-up">
    <div class="hours" id="hours" hidden><p class="now"></p><h3></h3><div class="bars"></div><div class="ends"><span></span><span></span></div></div>
    <div><h3>By model</h3><ul id="models"></ul></div>
  </div>
  <p class="small"><span data-u="exact">{everything:,}</span> tokens from {day(u["since"])} to <span data-u="asof">{day(u["as_of"])}</span>, over <span data-u="sessions">{u["sessions"]}</span> sessions. <span data-u="reread">{100 * reread / everything:.0f}</span>% of that is Claude re-reading the conversation, which it does at every step. It wrote <span data-u="wrote">{short(wrote)}</span>. {E(u["covers"])}</p>
</div></section>'''


def resume(about, projects, fill):
    """Skills, jobs and facts under the about text."""
    def text(t):
        return E(re.sub(r"\{(\w+)\}", lambda m: fill.get(m.group(1), m.group(0)), t))

    names = {E(p["title"]): p["slug"] for p in projects}
    find = re.compile(rf"\b({'|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True))})\b")

    def linked(t):
        """Text with the names of projects on the page turned into links."""
        return find.sub(lambda m: f'<a href="#{names[m[1]]}">{m[1]}</a>', text(t))

    by_repo = {p["repo"]: p for p in projects}
    skills = "".join(f"<li><h4>{text(h)}</h4><p>{linked(t)}</p></li>" for h, t in about.get("good_at", []))
    jobs = "".join(  # a job goes when its repo is no longer public
        f'<li><div><h4>{text(role)}</h4><p><a href="#{by_repo[repo]["slug"]}">{E(by_repo[repo]["title"])}</a>, {text(when)}</p></div><p>{text(t)}</p></li>'
        for role, repo, when, t in about.get("jobs", []) if repo in by_repo)
    facts = "".join(f"<div><dt>{text(k)}</dt><dd>{text(v)}</dd></div>" for k, v in about.get("facts", []))
    return (f'<h3>{text(about["good_at_title"])}</h3><ul class="skills">{skills}</ul>'
            f'<h3>{text(about["jobs_title"])}</h3><ul class="jobs">{jobs}</ul><dl>{facts}</dl>')


def tip_button(tip):
    """Link to the tip page named in projects.json, once there is one."""
    if not tip.get("url"):
        return ""
    return f'<a class="btn" href="{E(tip["url"])}" target="_blank" rel="noopener">{E(tip["label"])}</a>'


def skyline():
    """Two rows of buildings with some lights still on, the same every build."""
    rnd, out = random.Random(3), ""
    for base, color, low, high, lit in ((760, "#1b3268", 120, 330, .10), (830, "#0e1d47", 60, 230, .16)):
        x, blocks, lights = -20, "", ""
        while x < 1620:
            w, h = rnd.randrange(50, 130, 6), rnd.randint(low, high)
            y = base - h
            blocks += f"M{x} 900V{y}h{w}V900z"
            if rnd.random() < .3:
                blocks += f"M{x + w // 2} {y}v-{rnd.randint(18, 46)}h3v60z"
            for wx in range(x + 9, x + w - 12, 15):
                for wy in range(y + 14, 880, 22):
                    if rnd.random() < lit:
                        lights += f"M{wx} {wy}h6v9h-6z"
            x += w + rnd.choice((0, 0, 4, 14))
        out += f'<path fill="{color}" d="{blocks}"/><path fill="#ffd28a" opacity=".8" d="{lights}"/>'
    spots = [(rnd.randint(0, 1600), rnd.randint(0, 560), rnd.choice((1, 1, 1.5, 2.2))) for _ in range(150)]
    stars = "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/>' for x, y, r in spots if y < 190 or x > 990)  # none behind the words
    return f'<g fill="#dfe8ff" opacity=".75">{stars}</g>', out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clones")
    ap.add_argument("--repos-json")
    ap.add_argument("--capture", action="store_true")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "projects.json").read_text(encoding="utf-8"))
    src = Source(cfg["owner"], args.clones)
    repos = json.loads(Path(args.repos_json).read_text()) if args.repos_json else src.repos()
    projects = collect(cfg, src, repos, args.capture)
    if not projects:
        raise SystemExit("GitHub returned no projects; keeping the page as it is.")
    times = commit_times(cfg, src, projects)
    body, nav = sections(cfg, projects)
    stars, city = skyline()
    newest = max(projects, key=lambda p: p["updated"])
    screens = [p for p in projects if p["pics"]]
    first = next((p for p in projects if p["web"]), projects[0])
    clock = f"{times[-1].hour % 12 or 12}:{times[-1].minute:02d}" if times else "3:00"
    usage = load_usage(cfg, src)
    fill = {"tokens": short(total(usage)) if usage else "Too many",
            "hour": hour(busiest(times)) if times else "3 am"}
    data = {"owner": cfg["owner"], "known": [r["name"] for r in repos] + cfg.get("exclude", []),
            "types": cfg["types"], "status": cfg.get("status_url", ""), "usage": usage, "screens": [p["pics"][-1] for p in screens],
            # minutes from UTC on the computer the last commit was made on, for the clock on the desk
            "utc_offset": int(times[-1].utcoffset().total_seconds() // 60) if times else None}
    values = {
        "AUTHOR": E(cfg["author"]), "OWNER": E(cfg["owner"]), "INTRO": E(cfg["intro"]),
        "NAV": nav, "SECTIONS": body, "STACK": stack_list(cfg, projects), "STARS": stars, "CITY": city,
        "SCREEN": screens[0]["pics"][-1] if screens else "", "CLOCK": clock,
        "FIRST_PLAY": E(first["play"]), "FIRST_LABEL": E(first["play_label"]), "FIRST_TITLE": E(first["title"]),
        "NOW_ID": newest["slug"], "NOW": E(f"{newest['title']} {newest['version']}".strip()),
        "ABOUT_TITLE": E(cfg["about"]["title"]), "ABOUT": "".join(f"<p>{E(t)}</p>" for t in cfg["about"]["text"]),
        "ABOUT_LEAD": E(cfg["about"].get("lead", "")), "RESUME": resume(cfg["about"], projects, fill),
        "USAGE": usage_band(usage), "TIP": tip_button(cfg.get("tip") or {}), "NAV_USAGE": '<a href="#tokens">Tokens</a>' if usage else "",
        "CHART": night_chart(times), "BUILT": dt.datetime.now(dt.timezone.utc).strftime("%b %-d, %Y"),
        "DATA": json.dumps(data).replace("<", "\\u003c"),
    }
    page = re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: values[m.group(1)], (ROOT / "tools/template.html").read_text(encoding="utf-8"))
    (ROOT / "index.html").write_text(page, encoding="utf-8")
    print(f"wrote index.html ({len(page)} bytes)")
    for p in projects:
        print(f"  {p['type']:11} {p['repo']:26} {p['version']:9} {', '.join(p['stack'])}")


if __name__ == "__main__":
    main()
