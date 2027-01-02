# Dev-gu-site

**Live site: https://dev-gu.github.io/Dev-gu-site/**

Aiden's (Dev-gu) portfolio: every public project from [github.com/Dev-gu](https://github.com/Dev-gu), sorted into sections by itself.

## How the sections work

Every 6 hours, and on every push to `main`, the [Rebuild workflow](.github/workflows/rebuild.yml) asks GitHub for all public repos and sorts each one into Games, Mods, Add-ons, Tools, Apps, Frameworks, Websites or Everything else. It looks at the repo's topics, name, description, README and files. A section is on the page only while something is in it.

The page also checks GitHub when somebody visits, so a brand-new repo shows up straight away if it has a description, homepage or GitHub Pages site.

To steer it:

| I want to... | Do this |
|---|---|
| Put a repo in a certain section | Give it a topic on GitHub, such as `mod`, `tool` or `game` |
| Make a completely new section | Give the repo the topic `section-<name>`. `section-music` makes a Music section |
| Change a title, text, colour or button | Add the repo to `projects` in [`projects.json`](projects.json). `"type": "mods"` there beats everything else |
| Show a repo in two sections | Add `also` to it in `projects.json`, as Liminal does. A game that contains a Blender add-on is listed under Add-ons by itself |
| Hide a repo | Add its name to `exclude` |
| Change what counts as a mod, tool and so on | Edit `types` in `projects.json` |

## What else fills itself in

- **Stack:** languages and tech, read from each repo's files. The rules are `stacks` in `projects.json`.
- **Pictures:** `cover` in `projects.json`, then `assets/shots/<repo-name-lowercase>.webp` (add `-play` for a second one on hover), then the first picture in the README, then a screenshot of the live page. Blank screenshots are thrown away.
- **Claude usage:** [`tools/tracker/tracker.py`](tools/tracker/tracker.py) runs every 5 minutes on Aiden's PC and pushes totals, and nothing but totals, to the `status` branch. The page reads them live. `usage.json` is the fallback. To stop it, disable the task "Dev-gu Claude tracker" in Windows Task Scheduler.
- **Tip button:** put a link in `tip.url` in `projects.json` and the button appears.
- **Clock on the desk:** shows your current time to everyone. It takes the time zone from your newest commit, so it follows your computer.
- **About:** the words, skills, jobs and facts are `about` in `projects.json`. `{tokens}` and `{hour}` are filled in by the build. The chart counts commits by hour on the clock of the computer they were made on. Commits stamped in UTC come from cloud machines and are left out. `commit_names` says whose commits count.

## Build locally

```bash
pip install markdown pillow
python3 tools/build.py
```

The design is `tools/template.html`, the builder is `tools/build.py`. Don't edit `index.html`, it is overwritten by every build.
