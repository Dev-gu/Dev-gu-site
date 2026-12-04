# Dev-gu-site

**Live site: https://dev-gu.github.io/Dev-gu-site/**

The portfolio of Aiden (Dev-gu): every playable game, browser tool and downloadable app from [github.com/Dev-gu](https://github.com/Dev-gu), each with its full README in a slide-out panel, plus a suggestion box for new game ideas.

## Sections

| Section | What goes there |
|---|---|
| Made with Claude | Last Wick, shown as the big spotlight at the top |
| Made with Freebuff | VESPERMOURN, CARAPACE, HOGWALL, Island Survival |
| Tools | Shatterbond |
| Applications | SpaceManage, Terrarium |
| More games / Other | New repos that the builder sorts automatically |

## It updates itself

- **Every 6 hours** (and on every push to `main`) the [Rebuild workflow](.github/workflows/rebuild.yml) asks GitHub for all your public repos. Any repo with a live link (GitHub Pages, a homepage URL, or a release) is added to the site with its README, sorted into a section, and given a screenshot of its title screen. It then publishes to the `gh-pages` branch.
- **Live in the browser:** the page also checks GitHub when someone visits. A brand-new repo with a GitHub Pages site appears straight away in a "Fresh off GitHub" section, and every card's "Updated …" time is live.
- To rebuild right now: **Actions → Rebuild site from GitHub → Run workflow**.

### Sorting new projects

New repos are sorted automatically: a game whose README or description mentions **Claude** goes to *Made with Claude*, one that mentions **Freebuff** goes to *Made with Freebuff*, other games go to *More games*, and so on. To place a project yourself, or change its title, tagline, colour or tags, add it to the `projects` list in [`projects.json`](projects.json), for example:

```json
{"repo": "My-New-Game", "title": "My New Game", "section": "claude",
 "tagline": "One line that sells it.", "accent": "#ff7a2f"}
```

To hide a repo, add its name to `exclude`. Gameplay screenshots go in `assets/shots/<repo-name-lowercase>-play.webp`; the card shows it on hover.

## Suggestion box

Suggestions are sent by [FormSubmit](https://formsubmit.co) to the address in `suggest_endpoint` in `projects.json`. The very first submission triggers a one-time "Activate Form" email from FormSubmit; click it and every suggestion after that lands in the inbox. After activating, FormSubmit gives you a random alias you can put in `suggest_endpoint` instead of the email address so it isn't visible in the page source.

## Build locally

```bash
pip install markdown pillow playwright
python3 tools/build.py            # uses the GitHub API
python3 tools/build.py --clones ../   # read READMEs from local clones instead
```

Page design and scripts live in `tools/template.html`; the builder is `tools/build.py`.
