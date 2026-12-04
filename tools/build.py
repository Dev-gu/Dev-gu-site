#!/usr/bin/env python3
"""Builds index.html from project data, a template and each repo's README.

Usage:  python3 tools/build.py /path/to/folder/with/repo/clones
Each project's README.md is read from <clones>/<repo>/README.md and rendered
to HTML at build time, so the published site needs no runtime fetches.
Requires: pip install markdown
"""
import html
import json
import re
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
CLONES = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent
OWNER = "Dev-gu"

PROJECTS = [
    # ---------------- Games ----------------
    dict(repo="VESPERMOURN", title="VESPERMOURN", section="games",
         tagline="A dark-gothic arena roguelite. The city is dreaming; you are the only one awake.",
         blurb="Descend twelve layers of a dream across 120 waves. Relics fire on their own, so every bit of focus goes into movement, dashes and reading telegraphs.",
         tags=["Roguelite", "Arena", "Gamepad"], lang="JavaScript", accent="#d0254f",
         play="https://dev-gu.github.io/VESPERMOURN/", shot="vespermourn.webp", featured=True),
    dict(repo="Last-Wick", title="Last Wick", section="games",
         tagline="A gothic, creepy-cute roguelike about a little wax candle carrying the last flame.",
         blurb="Eight haunted chapters, 32 creatures and 8 bosses, with a Dread system that scales the dead to your build. Every sound and note of music is synthesized live.",
         tags=["Roguelike", "Campaign", "Gamepad"], lang="JavaScript", accent="#f2a446",
         play="https://dev-gu.github.io/Last-Wick/", shot="last-wick.webp"),
    dict(repo="CARAPACE", title="CARAPACE", section="games",
         tagline="A beetle knight. A hoard of crumbs. An entire ecosystem that wants both.",
         blurb="Bug-themed arena survival across twenty waves. The Molt turns your shell into a risk window: break a layer, detonate outward, then play SOFT for a few seconds.",
         tags=["Arena survival", "Roguelite", "26 relics"], lang="JavaScript", accent="#f4c24f",
         play="https://dev-gu.github.io/CARAPACE/", shot="carapace.webp"),
    dict(repo="Hog-wall-Tower-defence", title="HOGWALL", section="games",
         tagline="Hold the Hollow: a sticker-art tower defence about very serious pigs.",
         blurb="Twelve hand-built campaign levels across three regions, six pig towers with four tiers each, sixteen Bramblekin, two commander abilities and an endless mode.",
         tags=["Tower defence", "Campaign", "Endless"], lang="JavaScript", accent="#f29aa8",
         play="https://dev-gu.github.io/Hog-wall-Tower-defence/", shot="hog-wall-tower-defence.webp"),
    dict(repo="Island-Survival-Roguelike", title="Island Survival", section="games",
         tagline="One island. One raft. Every run reshuffles the shore, the storms and the things in the trees.",
         blurb="A procedurally generated castaway roguelike: gather, craft, build and survive the night, then escape on a raft. Seeded islands and unlockable starting kits.",
         tags=["Survival", "Crafting", "Procedural"], lang="JavaScript", accent="#3aa5b0",
         play="https://dev-gu.github.io/Island-Survival-Roguelike/", shot="island-survival-roguelike.webp",
         readme_fallback="""# Island Survival Roguelike

*This repository has no README yet, so this summary was written from the game itself.*

**[Play Island Survival in your browser](https://dev-gu.github.io/Island-Survival-Roguelike/)**

One island. One raft. Every run reshuffles the shore, the storms and the things that come out of the trees.

A procedurally generated island survival roguelike built with plain ES modules and HTML5 Canvas, with no build step. Gather resources, craft tools and weapons, build shelter and survive the night.

## What's in it
- **Seeded islands:** every run generates a new island from a seed you can type in and share.
- **Survival vitals:** health, hunger, thirst, stamina, warmth and wetness. Shelter stabilises temperature and rain carries the chill.
- **Day and night:** a full clock with weather. Night brings waves of enemies out of the trees.
- **Crafting and building:** 39 recipes, 19 weapons across tiers with ammo and repairs, and a build menu for shelter.
- **Perks and progression:** 30 perks, plus Survivor Pearls that unlock starting kits (the Botanist, the Shipwright, the Berserker).
- **Escape:** build the raft and leave.

## Controls
- **Move:** WASD / arrow keys, hold to sprint
- **Attack / interact:** mouse
- **Build menu:** B
- **Mute:** M
- **Pause:** Esc

## Run it locally
ES modules don't load from `file://`, so serve the folder:

```bash
python -m http.server 8000
```
"""),
    # ---------------- Tools ----------------
    dict(repo="Shatterbond", title="Shatterbond", section="tools",
         tagline="A 3D molecular ragdoll simulator and animation editor that runs in the browser.",
         blurb="Bodies made of bonded particles bend, tear and shatter. A Blender-style editor with keyframes, cameras, depth of field, emitters, 24 demo scenes and video export.",
         tags=["Physics sandbox", "3D editor", "three.js"], lang="HTML / JS", accent="#8f7cf7",
         play="https://dev-gu.github.io/Shatterbond/", shot="shatterbond.webp", play_label="Open", wide=True),
    # ---------------- Applications ----------------
    dict(repo="SpaceManage", title="SpaceManage", section="apps",
         tagline="A Windows 11 style disk space cleaner.",
         blurb="Scans for cache, temp and log files that Windows and your apps recreate, shows what each takes, and deletes only what you pick. Also finds your largest files.",
         tags=["Windows 10/11", "Desktop app", ".NET 8"], lang="C#", accent="#4c8dff",
         play="https://github.com/Dev-gu/SpaceManage/releases/latest", play_label="Download",
         icon="disk"),
    dict(repo="terrarium-updates", title="Terrarium", section="apps",
         tagline="Downloads and automatic updates for the Terrarium desktop app.",
         blurb="The public release channel for Terrarium. Grab the latest build from Releases; the app keeps itself up to date from here. The source code is private.",
         tags=["Desktop app", "Auto-updates"], lang="Releases", accent="#4fbf86",
         play="https://github.com/Dev-gu/terrarium-updates/releases/latest", play_label="Download",
         icon="leaf"),
]

SECTIONS = [
    ("games", "Games", "Browser games, all drawn and scored in code. Click Play and you're in."),
    ("tools", "Tools", "Creative and technical tools that run right in the browser."),
    ("apps", "Applications", "Desktop software you can download and install."),
]


def render_readme(p):
    path = CLONES / p["repo"] / "README.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    if len(text.strip()) < 200 and p.get("readme_fallback"):
        text = (text.strip() + "\n\n" if text.strip() and "fallback_append" in p else "") + p["readme_fallback"]
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])
    raw = f"https://raw.githubusercontent.com/{OWNER}/{p['repo']}/main/"
    blob = f"https://github.com/{OWNER}/{p['repo']}/blob/main/"

    def fix(m):
        attr, url = m.group(1), m.group(2)
        if re.match(r"^(https?:|mailto:|#|data:)", url):
            return m.group(0)
        base = raw if attr == "src" else blob
        return f'{attr}="{base}{url.lstrip("./")}"'

    body = re.sub(r'(src|href)="([^"]*)"', fix, body)
    body = re.sub(r'<a href="(https?:[^"]*)"', r'<a href="\1" target="_blank" rel="noopener"', body)
    body = body.replace("<img ", '<img loading="lazy" ')
    body = body.replace("<table>", '<div class="tbl"><table>').replace("</table>", "</table></div>")
    return body


ICONS = {
    "play": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5z" fill="currentColor"/></svg>',
    "download": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4v11m0 0-4.5-4.5M12 15l4.5-4.5M5 19.5h14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "open": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 5h5v5M19 5l-8 8M17 14v4.5a.5.5 0 0 1-.5.5h-11a.5.5 0 0 1-.5-.5v-11a.5.5 0 0 1 .5-.5H10" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "book": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h9.5a3 3 0 0 1 3 3V20H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h9.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
    "code": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 7-5 5 5 5m6-10 5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    "disk": '<svg viewBox="0 0 64 64" aria-hidden="true"><rect x="8" y="14" width="48" height="36" rx="7" fill="none" stroke="currentColor" stroke-width="3.5"/><path d="M8 36h48" stroke="currentColor" stroke-width="3.5"/><circle cx="46" cy="43" r="2.6" fill="currentColor"/><path d="M16 26h18" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/><path d="M16 26h9" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" opacity=".35"/></svg>',
    "leaf": '<svg viewBox="0 0 64 64" aria-hidden="true"><path d="M14 50C14 26 28 12 52 12c0 24-14 38-38 38z" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linejoin="round"/><path d="M14 50 38 26" stroke="currentColor" stroke-width="3.5" stroke-linecap="round"/><path d="M8 56h48" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" opacity=".45"/></svg>',
}


def card(p, idx):
    e = html.escape
    slug = p["repo"].lower()
    label = p.get("play_label", "Play")
    icon = {"Play": "play", "Download": "download", "Open": "open"}[label]
    src = f"https://github.com/{OWNER}/{p['repo']}"
    if p.get("shot"):
        cover = f'<img src="assets/shots/{p["shot"]}" alt="{e(p["title"])} title screen" loading="{"eager" if idx < 2 else "lazy"}" width="1280" height="720">'
    else:
        cover = f'<div class="cover-art"><span class="cover-icon">{ICONS[p["icon"]]}</span><span class="cover-name">{e(p["title"])}</span></div>'
    tags = "".join(f"<li>{e(t)}</li>" for t in p["tags"])
    featured = " card--featured" if p.get("featured") else (" card--wide" if p.get("wide") else "")
    host = re.sub(r"^https?://", "", p["play"]).rstrip("/")
    return f'''
<article class="card{featured}" id="{slug}" style="--accent:{p['accent']}" data-section="{p['section']}">
  <a class="cover" href="{p['play']}" target="_blank" rel="noopener" aria-label="{label} {e(p['title'])}">
    {cover}
    <span class="cover-cta">{ICONS[icon]}<span>{label}</span></span>
  </a>
  <div class="card-body">
    <div class="card-head">
      <h3>{e(p['title'])}</h3>
      <span class="lang">{e(p['lang'])}</span>
    </div>
    <p class="tagline">{e(p['tagline'])}</p>
    <p class="blurb">{e(p['blurb'])}</p>
    <ul class="tags">{tags}</ul>
    <div class="actions">
      <a class="btn btn--primary" href="{p['play']}" target="_blank" rel="noopener">{ICONS[icon]}{label}</a>
      <button class="btn" type="button" data-readme="{slug}">{ICONS['book']}README</button>
      <a class="btn btn--ghost" href="{src}" target="_blank" rel="noopener">{ICONS['code']}Source</a>
    </div>
    <p class="url">{e(host)}</p>
  </div>
  <template id="readme-{slug}" data-title="{e(p['title'])}" data-play="{p['play']}" data-play-label="{label}" data-src="{src}">{render_readme(p)}</template>
</article>'''


def main():
    tpl = (ROOT / "tools" / "template.html").read_text(encoding="utf-8")
    out = []
    n = 0
    for i, (key, name, desc) in enumerate(SECTIONS, 1):
        items = [p for p in PROJECTS if p["section"] == key]
        cards = "".join(card(p, n + j) for j, p in enumerate(items))
        n += len(items)
        out.append(f'''
<section class="section" id="{key}" aria-labelledby="h-{key}">
  <header class="section-head">
    <span class="section-num">0{i}</span>
    <h2 id="h-{key}">{name}</h2>
    <p>{desc}</p>
    <span class="section-count">{len(items)} project{"s" if len(items) != 1 else ""}</span>
  </header>
  <div class="grid grid--{key}">{cards}
  </div>
</section>''')
    counts = {k: sum(1 for p in PROJECTS if p["section"] == k) for k, _, _ in SECTIONS}
    page = (tpl.replace("{{SECTIONS}}", "".join(out))
               .replace("{{N_TOTAL}}", str(len(PROJECTS)))
               .replace("{{N_PLAYABLE}}", str(sum(1 for p in PROJECTS if p.get("play_label", "Play") in ("Play", "Open"))))
               .replace("{{N_GAMES}}", str(counts["games"]))
               .replace("{{N_TOOLS}}", str(counts["tools"]))
               .replace("{{N_APPS}}", str(counts["apps"])))
    (ROOT / "index.html").write_text(page, encoding="utf-8")
    print("wrote index.html,", len(page), "bytes")


if __name__ == "__main__":
    main()
