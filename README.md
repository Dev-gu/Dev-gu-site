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
| Hide a repo | Add its name to `exclude` |
| Change what counts as a mod, tool and so on | Edit `types` in `projects.json` |

## What else fills itself in

- **Stack:** languages and tech, read from each repo's files. The rules are `stacks` in `projects.json`.
- **Pictures:** `cover` in `projects.json`, then `assets/shots/<repo-name-lowercase>.webp` (add `-play` for a second one on hover), then the first picture in the README, then a screenshot of the live page. Blank screenshots are thrown away.
- **Tokens:** the numbers in `usage.json`, measured from the Claude Code logs on Aiden's PC. They are a snapshot and only change when that file does.
- **About:** the words, skills, jobs and facts are `about` in `projects.json`. `{tokens}` and `{hour}` are filled in by the build. The chart counts commits by hour on the clock of the computer they were made on. Commits stamped in UTC come from cloud machines and are left out. `commit_names` says whose commits count.

## Build locally

```bash
pip install markdown pillow
python3 tools/build.py
```

The design is `tools/template.html`, the builder is `tools/build.py`. Don't edit `index.html`, it is overwritten by every build.
