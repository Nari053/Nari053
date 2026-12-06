# Build notes

Everything here is generated from `me.jpg`, the public GitHub API and the public
contribution calendar.

## Local build

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python build.py
```

`build.py` is the one command that rewrites:

- `README.md`
- `assets/hero.svg`, `assets/about.svg`, `assets/stats.svg`
- the section headers, divider and footer
- `assets/portrait.webp` and `assets/face.webp`
- the cached `data/github.json`, `data/portrait.json` and `data/intro_dots.json`

The GitHub Action in `.github/workflows/build.yml` runs the same build every day
and commits the refreshed README and SVGs. It uses `GITHUB_TOKEN` automatically
when available, which raises the contribution API limit.

## Checks

```powershell
.\.venv\Scripts\python verify.py
```

The verifier checks XML validity, file size limits, absence of scripts/SMIL and
external URLs, the real repository/stat data, the portrait assets, README image
references, and screenshots every section (plus long-name and long-role hero
variants) at the end of the animations. It needs Playwright and a local Chrome
install:

```powershell
.\.venv\Scripts\python -m playwright install chrome
```

Screenshots are written to `screenshots/` and test fixtures to `tests/`; both
are intentionally ignored by git.

## Data and privacy notes

- The SVGs contain no JavaScript, no SMIL and no external URLs. Portrait and
  headshot images are embedded as base64 WebP.
- The stats show the **real** values returned by GitHub. At the time of this
  snapshot the last 30 days contain no public contributions or forks, so those
  charts are flat and labelled honestly.
- The profile repository itself (`Nari053/Nari053`) is excluded from the
  selected-work cards, star chart and language chart, so its generator code
  does not masquerade as project work. The PUBLIC REPOS tile still shows the
  API's real public-repository count.
- Repository one-line descriptions come from the repository API. When a
  repository has no description, the build reads its README/package files and
  writes a single-line summary, stored as `display_description` in the data
  file; descriptions that came from the API keep their original wording.
