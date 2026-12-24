# vamsi-kommineni.github.io

Source of my personal site, https://vamsi-kommineni.github.io: a static portfolio
(about, research, projects, publications, CV, talks, contact) rendered by a small
Python generator from YAML content and Jinja2 templates. No JavaScript frameworks,
no external requests at runtime (fonts are self-hosted).

## Layout

```
data/          all reader-facing content, one YAML file per page (edit these)
templates/     Jinja2 page templates and partials (layout, icons, SVG diagram)
assets/        CSS, JS, self-hosted fonts, generated images
build.py       renders data + templates into dist/
serve.py       local preview server for dist/
gen_assets.py  regenerates the avatar, favicons and the social card (needs Pillow)
tests/         pytest checks that run against a fresh build
CV_Kommineni.pdf  the downloadable CV (copied to dist/Vamsi-Kommineni-CV.pdf)
```

## Working on the site

```bash
make setup      # once: creates .venv with the pinned dependencies
make serve      # build + preview at http://localhost:8000
make check      # what CI runs: tests, then a real build into dist/
```

Without make: `python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`,
then `python build.py`, `python serve.py`, `python -m pytest`.

The tests build the site into a temporary directory and check, among other things,
that every internal link and `#anchor` resolves, every page has one `h1`, the JSON-LD
and sitemap are well-formed, and that the text style rules below hold (no en or em
dashes, American spelling). `build.py` also refuses to
run when a YAML file contains a common authoring mistake, such as an unquoted
`sentence: with a colon` that YAML would silently turn into a mapping.

Work happens on a branch and goes through a pull request. CI runs the tests and a
build for every pull request; only a push to `main` deploys.

## Editing content

- **A publication:** add a block to `data/publications.yaml` with a `type` from the
  `types` list at the top and a BibTeX entry under `bibtex:`. Groups sort newest
  first automatically; same-year items keep their order in the file.
- **A project:** add a block to `data/projects.yaml`. `id` becomes the anchor
  (`/projects/#id`), `repo` is the "Code" link, extra `links` follow it.
- **The CV page** mirrors the PDF: `data/experience.yaml`, `education.yaml`,
  `skills.yaml` and `cv.yaml` (summary, selected projects). Update the PDF and the
  YAML together.
- **Page descriptions** (meta / Open Graph) are the `meta_description` keys; the home
  page uses `description` in `data/site.yaml`.
- **Timeline** on the home page: `data/news.yaml`, newest first.

Style rules for all text: American spelling, no en or em dashes (write `2020 - 2024`),
publication and talk titles exactly as published.

## Regenerating images

`gen_assets.py` needs Pillow (in `requirements-dev.txt`) and two TTF fonts in the
gitignored folder `build_fonts_ttf/`:

- `SpaceGrotesk.ttf`: the variable font `SpaceGrotesk[wght].ttf` from
  https://github.com/google/fonts/tree/main/ofl/spacegrotesk
- `IBMPlexSans.ttf`: `IBMPlexSans[wdth,wght].ttf` from
  https://github.com/google/fonts/tree/main/ofl/ibmplexsans

Then `python gen_assets.py og` rebuilds the social card from the name, role and
`og_card` lines in `data/site.yaml`; `python gen_assets.py` rebuilds everything from
`profile.png`. If a font file is missing, the script stops before writing anything.
Both fonts are OFL-licensed (see `assets/fonts/LICENSES.md`).

## Deployment

Pushing to `main` runs `.github/workflows/deploy.yml`: tests, build, then
`actions/deploy-pages`. The site is served from the `dist/` artifact, so `dist/` is
never committed.
