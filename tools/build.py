#!/usr/bin/env python3
"""Build index.html for the Dev-gu portfolio.

    python3 tools/build.py [--clones DIR] [--repos-json FILE] [--capture]

* Reads projects.json (sections + hand-written details for known repos).
* Asks the GitHub API for every public repo of the owner. Any repo with a live
  link (GitHub Pages, a homepage, or releases) that isn't in projects.json is
  added automatically and sorted into a section from its README/description.
* Renders each README to HTML at build time (from --clones if given, else
  fetched from raw.githubusercontent.com).
* --capture takes a title-screen screenshot (Playwright) for new web projects
  that don't have one yet in assets/shots/.

Runs in GitHub Actions on a schedule (see .github/workflows/rebuild.yml).
Requires: pip install markdown  (and playwright for --capture)
"""
import argparse
import datetime as dt
import hashlib
import html
import json
import os
import re
import urllib.request
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
SHOTS = ROOT / "assets" / "shots"
PALETTE = ["#ff8a3d", "#e0315c", "#f4c24f", "#3aa5b0", "#8f7cf7", "#4c8dff", "#4fbf86", "#f29aa8", "#c9a66b"]

# ----------------------------------------------------------------- network

def http_get(url, token=None, accept=None):
    req = urllib.request.Request(url, headers={"User-Agent": "dev-gu-site-builder"})
    if token and "api.github.com" in url:
        req.add_header("Authorization", f"Bearer {token}")
    if accept:
        req.add_header("Accept", accept)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def fetch_repos(owner, token):
    repos, page = [], 1
    while True:
        data = json.loads(http_get(f"https://api.github.com/users/{owner}/repos?per_page=100&page={page}&type=owner", token))
        repos += data
        if len(data) < 100:
            return repos
        page += 1


def has_release(owner, repo, token):
    try:
        http_get(f"https://api.github.com/repos/{owner}/{repo}/releases/latest", token)
        return True
    except Exception:
        return False


def fetch_readme(owner, repo, clones):
    if clones:
        p = Path(clones) / repo / "README.md"
        if p.exists():
            return p.read_text(encoding="utf-8")
    for name in ("README.md", "readme.md", "Readme.md"):
        try:
            return http_get(f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{name}").decode("utf-8")
        except Exception:
            pass
    return ""

# ----------------------------------------------------------------- helpers

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pretty_name(repo):
    words = re.split(r"[-_]+", repo)
    return " ".join(w if w.isupper() else w[:1].upper() + w[1:] for w in words if w)


def first_paragraph(md):
    for block in re.split(r"\n\s*\n", md):
        b = block.strip()
        if not b or b.startswith(("#", "!", "|", "```", "<", ">", "-", "*")):
            continue
        b = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", b)
        b = re.sub(r"[*_`]", "", b)
        return " ".join(b.split())[:220]
    return ""


GAME_RE = re.compile(r"\b(game|roguelike|roguelite|platformer|tower defen[cs]e|shooter|puzzle|boss(es)?|enemies|arcade|rpg)\b", re.I)
APP_RE = re.compile(r"\b(installer|\.exe|windows|macos|desktop app|download)\b", re.I)
TOOL_RE = re.compile(r"\b(tool|editor|simulator|generator|converter|visuali[sz]er|calculator|sandbox|utility)\b", re.I)


def auto_section(text, has_web):
    t = text.lower()
    if GAME_RE.search(t):
        if "freebuff" in t or "codebuff" in t:
            return "freebuff"
        if re.search(r"\bclaude\b", t):
            return "claude"
        return "games"
    if TOOL_RE.search(t) and has_web:
        return "tools"
    if APP_RE.search(t) and not has_web:
        return "apps"
    if TOOL_RE.search(t):
        return "tools"
    return "other"


def render_md(text, owner, repo):
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "toc"])
    raw = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/"
    blob = f"https://github.com/{owner}/{repo}/blob/HEAD/"

    def fix(m):
        attr, url = m.group(1), m.group(2)
        if re.match(r"^(https?:|mailto:|#|data:)", url):
            return m.group(0)
        return f'{attr}="{(raw if attr == "src" else blob)}{url.lstrip("./")}"'

    body = re.sub(r'(src|href)="([^"]*)"', fix, body)
    body = re.sub(r'<a href="(https?:[^"]*)"', r'<a href="\1" target="_blank" rel="noopener"', body)
    body = body.replace("<img ", '<img loading="lazy" ')
    body = body.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    # ids from the toc extension can collide with page ids; namespace them
    body = re.sub(r'<(h[1-6]) id="([^"]+)"', lambda m: f'<{m.group(1)} id="md-{slugify(repo)}-{m.group(2)}"', body)
    body = re.sub(r'href="#([^"]+)"', lambda m: f'href="#md-{slugify(repo)}-{m.group(1)}"', body)
    return body


def capture(url, dest):
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": 1280, "height": 720})
            pg.goto(url, wait_until="load", timeout=45000)
            pg.wait_for_timeout(5000)
            tmp = dest.with_suffix(".png")
            pg.screenshot(path=str(tmp))
            b.close()
        try:
            from PIL import Image
            Image.open(tmp).convert("RGB").save(dest, "WEBP", quality=82, method=6)
            tmp.unlink()
        except Exception:
            tmp.rename(dest.with_suffix(".png"))
        print("  captured", url)
    except Exception as e:
        print("  capture failed", url, e)

# ----------------------------------------------------------------- build

def build_projects(cfg, args):
    owner = cfg["owner"]
    token = os.environ.get("GITHUB_TOKEN")
    curated = {p["repo"].lower(): dict(p) for p in cfg["projects"]}
    exclude = {e.lower() for e in cfg.get("exclude", [])}

    repos = None
    if args.repos_json:
        repos = json.loads(Path(args.repos_json).read_text())
    else:
        try:
            repos = fetch_repos(owner, token)
        except Exception as e:
            print("GitHub API unavailable, using projects.json only:", e)

    projects = []
    if repos is None:
        projects = [dict(p) for p in cfg["projects"]]
    else:
        for r in repos:
            name = r["name"]
            if r.get("fork") or r.get("private") or r.get("archived") or name.lower() in exclude:
                continue
            p = curated.get(name.lower())
            pages = f"https://{owner.lower()}.github.io/{name}/" if r.get("has_pages") else None
            homepage = (r.get("homepage") or "").strip() or None
            if p is None:
                link = homepage or pages
                label = "Play"
                if not link and has_release(owner, name, token):
                    link, label = f"https://github.com/{owner}/{name}/releases/latest", "Download"
                if not link:
                    continue  # nothing to play or download
                p = {"repo": name, "auto": True, "play": link, "play_label": label}
            p["repo"] = name
            p["_meta"] = r
            p.setdefault("play", homepage or pages)
            if not p.get("play"):
                continue
            projects.append(p)

    for p in projects:
        meta = p.get("_meta", {})
        p["slug"] = slugify(p["repo"])
        readme = ""
        if p.get("readme_fallback"):
            readme = fetch_readme(owner, p["repo"], args.clones)
            if len(readme.strip()) < 200:
                readme = (ROOT / p["readme_fallback"]).read_text(encoding="utf-8")
        else:
            readme = fetch_readme(owner, p["repo"], args.clones)
        p["readme_html"] = render_md(readme or f"# {p.get('title') or p['repo']}\n\nNo README yet.", owner, p["repo"])
        p.setdefault("title", pretty_name(p["repo"]))
        desc = meta.get("description") or ""
        p.setdefault("tagline", desc or first_paragraph(readme) or "A project by " + cfg.get("author", owner) + ".")
        p.setdefault("blurb", first_paragraph(readme) if desc else "")
        if p.get("blurb") == p["tagline"]:
            p["blurb"] = ""
        p.setdefault("tags", (meta.get("topics") or [])[:3])
        p.setdefault("lang", meta.get("language") or "")
        if not p["lang"]:
            p["lang"] = "Project"
        p.setdefault("accent", PALETTE[int(hashlib.md5(p["repo"].encode()).hexdigest(), 16) % len(PALETTE)])
        p.setdefault("play_label", "Play")
        if not p.get("section"):
            p["section"] = auto_section(" ".join([desc, readme, " ".join(meta.get("topics") or [])]),
                                        p["play_label"] != "Download")
        p["updated"] = meta.get("pushed_at", "")
        # screenshots
        title_shot = SHOTS / f"{p['slug']}.webp"
        if not title_shot.exists() and args.capture and p["play_label"] != "Download" and "github.com" not in p["play"]:
            capture(p["play"], title_shot)
        p["shot"] = f"assets/shots/{p['slug']}.webp" if title_shot.exists() else None
        play_shot = SHOTS / f"{p['slug']}-play.webp"
        p["shot2"] = f"assets/shots/{p['slug']}-play.webp" if play_shot.exists() else None
    return projects

# ----------------------------------------------------------------- html

ICONS = {
    "play": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>',
    "download": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 19.5h14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "open": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 5h5v5M19 5l-8 8M17 14v4.5a.5.5 0 0 1-.5.5h-11a.5.5 0 0 1-.5-.5v-11a.5.5 0 0 1 .5-.5H10" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "book": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h9.5a3 3 0 0 1 3 3V20H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h9.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
    "code": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 7-5 5 5 5m6-10 5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "disk": '<svg viewBox="0 0 64 64" aria-hidden="true"><rect x="8" y="14" width="48" height="36" rx="7" fill="none" stroke="currentColor" stroke-width="3.5"/><path d="M8 36h48" stroke="currentColor" stroke-width="3.5"/><circle cx="46" cy="43" r="2.6" fill="currentColor"/><path d="M16 26h18" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/></svg>',
    "leaf": '<svg viewBox="0 0 64 64" aria-hidden="true"><path d="M14 50C14 26 28 12 52 12c0 24-14 38-38 38z" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linejoin="round"/><path d="M14 50 38 26" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/></svg>',
    "spark": '<svg viewBox="0 0 64 64" aria-hidden="true"><path d="M32 8v48M8 32h48M15 15l34 34M49 15 15 49" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/></svg>',
}
LABEL_ICON = {"Play": "play", "Download": "download", "Open": "open"}
E = html.escape


def ago_text(iso):
    if not iso:
        return ""
    d = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return "Updated " + d.strftime("%b %-d, %Y")


def cover(p, eager=False):
    load = "eager" if eager else "lazy"
    if p["shot"]:
        imgs = f'<img class="shot shot--a" src="{p["shot"]}" alt="{E(p["title"])} title screen" loading="{load}" width="1280" height="720">'
        if p["shot2"]:
            imgs += f'<img class="shot shot--b" src="{p["shot2"]}" alt="{E(p["title"])} gameplay" loading="lazy" width="1280" height="720">'
        return imgs
    return (f'<div class="cover-art"><span class="cover-icon">{ICONS[p.get("icon", "spark")]}</span>'
            f'<span class="cover-name">{E(p["title"])}</span></div>')


def actions(p):
    label = p["play_label"]
    src = f"https://github.com/{CFG['owner']}/{p['repo']}"
    return (f'<a class="btn btn--primary" href="{E(p["play"])}" target="_blank" rel="noopener">{ICONS[LABEL_ICON.get(label, "play")]}{label}</a>'
            f'<button class="btn" type="button" data-readme="{p["slug"]}">{ICONS["book"]}README</button>'
            f'<a class="btn btn--ghost" href="{src}" target="_blank" rel="noopener">{ICONS["code"]}Source</a>')


def template_tag(p):
    src = f"https://github.com/{CFG['owner']}/{p['repo']}"
    return (f'<template id="readme-{p["slug"]}" data-title="{E(p["title"])}" data-play="{E(p["play"])}" '
            f'data-play-label="{p["play_label"]}" data-src="{src}">{p["readme_html"]}</template>')


def search_text(p):
    return E(" ".join([p["title"], p["repo"], p["tagline"], " ".join(p["tags"]), p["lang"]]).lower())


def card(p, idx, maker=None):
    tags = "".join(f"<li>{E(t)}</li>" for t in p["tags"])
    host = re.sub(r"^https?://", "", p["play"]).rstrip("/")
    badge = f'<span class="maker maker--{maker}">{ {"freebuff": "Freebuff", "claude": "Claude"}[maker] }</span>' if maker else ""
    hover = " has-b" if p.get("shot2") else ""
    blurb = f'<p class="blurb">{E(p["blurb"])}</p>' if p.get("blurb") else ""
    new = '<span class="new-pill">New</span>' if p.get("auto") else ""
    return f'''
<article class="card{hover}" id="{p['slug']}" style="--accent:{p['accent']}" data-repo="{E(p['repo'])}" data-search="{search_text(p)}">
  <a class="cover" href="{E(p['play'])}" target="_blank" rel="noopener" aria-label="{p['play_label']} {E(p['title'])}" tabindex="-1">
    {cover(p, idx < 2)}
    {badge}
    <span class="cover-cta">{ICONS[LABEL_ICON.get(p['play_label'], 'play')]}<span>{p['play_label']}</span></span>
  </a>
  <div class="card-body">
    <div class="card-head"><h3>{E(p['title'])}{new}</h3><span class="lang">{E(p['lang'])}</span></div>
    <p class="tagline">{E(p['tagline'])}</p>
    {blurb}
    <ul class="tags">{tags}</ul>
    <div class="actions">{actions(p)}</div>
    <p class="meta"><span>{E(host)}</span><span class="updated" data-updated="{p['updated']}">{ago_text(p['updated'])}</span></p>
  </div>
  {template_tag(p)}
</article>'''


def spotlight(p):
    stats = "".join(f'<div class="sstat"><b>{E(a)}</b><span>{E(b)}</span></div>' for a, b in p.get("stats", []))
    tags = "".join(f"<li>{E(t)}</li>" for t in p["tags"])
    return f'''
<article class="spot" id="{p['slug']}" style="--accent:{p['accent']}" data-repo="{E(p['repo'])}" data-search="{search_text(p)}">
  <a class="spot-media" href="{E(p['play'])}" target="_blank" rel="noopener" aria-label="{p['play_label']} {E(p['title'])}" tabindex="-1">
    {cover(p, True)}
    <span class="spot-dots" aria-hidden="true"><i></i><i></i></span>
  </a>
  <div class="spot-body">
    <span class="claude-badge"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5l1.9 6.2 6.1-2.3-3.9 5.1 5.4 3.6-6.5.2.9 6.5L12 16.6l-3.9 5.2.9-6.5-6.5-.2 5.4-3.6L4 6.4l6.1 2.3z" fill="currentColor"/></svg>Built with Claude</span>
    <h3>{E(p['title'])}</h3>
    <p class="tagline">{E(p['tagline'])}</p>
    <p class="blurb">{E(p.get('blurb', ''))}</p>
    <div class="sstats">{stats}</div>
    <ul class="tags">{tags}</ul>
    <div class="actions">{actions(p)}</div>
    <p class="meta"><span>{E(re.sub(r"^https?://", "", p['play']).rstrip("/"))}</span><span class="updated" data-updated="{p['updated']}">{ago_text(p['updated'])}</span></p>
  </div>
  {template_tag(p)}
</article>'''


def main():
    global CFG
    ap = argparse.ArgumentParser()
    ap.add_argument("--clones")
    ap.add_argument("--repos-json")
    ap.add_argument("--capture", action="store_true")
    args = ap.parse_args()
    CFG = json.loads((ROOT / "projects.json").read_text(encoding="utf-8"))
    projects = build_projects(CFG, args)
    order = {p["repo"].lower(): i for i, p in enumerate(CFG["projects"])}
    projects.sort(key=lambda p: (order.get(p["repo"].lower(), 999), -(dt.datetime.fromisoformat(p["updated"].replace("Z", "+00:00")).timestamp() if p["updated"] else 0)))

    out, nav, n = [], [], 0
    sec_num = 0
    for s in CFG["sections"]:
        items = [p for p in projects if p["section"] == s["id"]]
        if not items:
            continue
        sec_num += 1
        if s["layout"] == "spotlight":
            body = "".join(spotlight(p) for p in items[:1]) + (
                f'<div class="grid">{"".join(card(p, n + j, "claude") for j, p in enumerate(items[1:]))}</div>' if len(items) > 1 else "")
        else:
            maker = s["id"] if s["id"] in ("freebuff",) else None
            layout = "wide" if (s["layout"] == "wide" and len(items) == 1) else "grid"
            body = f'<div class="grid grid--{layout}">{"".join(card(p, n + j, maker) for j, p in enumerate(items))}</div>'
        n += len(items)
        nav.append(f'<a href="#{s["id"]}">{E(s["title"].replace("Made with ", ""))}</a>')
        out.append(f'''
<section class="section section--{s['id']}" id="{s['id']}" aria-labelledby="h-{s['id']}">
  <header class="section-head">
    <span class="section-num">{sec_num:02d} · {E(s['kicker'])}</span>
    <h2 id="h-{s['id']}">{E(s['title'])}</h2>
    <p>{E(s['desc'])}</p>
  </header>
  {body}
</section>''')

    games = sum(1 for p in projects if p["section"] in ("claude", "freebuff", "games"))
    shots = [p for p in projects if p["shot"]]
    marquee_items = "".join(
        f'<a class="mq-item" href="#{p["slug"]}" style="--accent:{p["accent"]}"><img src="{p["shot2"] or p["shot"]}" alt="" loading="lazy" width="320" height="180"><span>{E(p["title"])}</span></a>'
        for p in shots)
    data = {"owner": CFG["owner"], "known": [p["repo"] for p in projects] + CFG.get("exclude", []),
            "endpoint": CFG.get("suggest_endpoint", "")}
    first = next((p for p in projects if p["section"] == "claude"), projects[0])
    built = dt.datetime.now(dt.timezone.utc).strftime("%b %-d, %Y")
    tpl = (ROOT / "tools" / "template.html").read_text(encoding="utf-8")
    page = (tpl.replace("{{SECTIONS}}", "".join(out))
               .replace("{{NAV}}", "".join(nav))
               .replace("{{MARQUEE}}", marquee_items)
               .replace("{{N_GAMES}}", str(games))
               .replace("{{N_TOOLS}}", str(sum(1 for p in projects if p["section"] == "tools")))
               .replace("{{N_APPS}}", str(sum(1 for p in projects if p["section"] == "apps")))
               .replace("{{N_TOTAL}}", str(len(projects)))
               .replace("{{FIRST_PLAY}}", E(first["play"]))
               .replace("{{FIRST_TITLE}}", E(first["title"]))
               .replace("{{OWNER}}", E(CFG["owner"]))
               .replace("{{AUTHOR}}", E(CFG.get("author", CFG["owner"])))
               .replace("{{BUILT}}", built)
               .replace("{{DATA}}", json.dumps(data).replace("</", "<\\/")))
    (ROOT / "index.html").write_text(page, encoding="utf-8")
    print(f"wrote index.html ({len(page)} bytes, {len(projects)} projects)")
    for p in projects:
        print(f"  {p['section']:9} {p['repo']}{'  [auto]' if p.get('auto') else ''}")


if __name__ == "__main__":
    main()
