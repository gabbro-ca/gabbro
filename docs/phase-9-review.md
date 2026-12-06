# Phase 9 review: built, not public

Updated 2026-12-05 21:27 MST

**Phase 9 is built and is not closed.** The website builds from
`docs/` and passes every exit clause that can be met while the site
stays private. Two things stand between it and its close: its first ci
runs, which need the branch pushed, and the public deploy, which the
maintainer has held back until the discussions with authors and
counsel are done. It opened beside phase 8 by the maintainer's ruling
of 2026-10-09 and does not close before phase 8 does (`PLAN.md`
sect. 8, the dated amendment under phase 9).

*Refreshed 2026-10-13 21:06 MDT: the first of those two is done. Pull request #11
merged the site to `main` on 2026-10-10 (`f9a08ba`) and #12 the
tutorials' figures (`0469bca`); `site.yml` has run on every push to
`main` since, every run green, the latest on `0ba371e`. What stands
between phase 9 and its close is now phase 8, a human review of this
file, and the deploy clause, which the private site meets only in a
scratch clone (sect. 6).*

## 1. The exit, clause by clause

| clause | verdict | evidence |
|---|---|---|
| the site builds from a clean checkout in under 3 minutes | **met**; ci measures it on every run | a fresh `git clone` in scratch, a new venv, `pip install '.[plot,docs]'`, `make tools`, `make site`: 51 s on the maintainer's laptop, pip's cache warm. `.github/workflows/site.yml` times checkout to built site and fails over 180 s; *by 2026-10-13 21:06 MDT it has, on every push: about 48 s on agirard-gpu, 142 to 158 s on wendian001, where the fresh venv takes 62 to 67 s and the build with the gallery and the tutorials' figures 72 to 77 s (sect. 5)*; *since 2026-12-05 21:27 MST it warns over 180 s and fails at 360 s, the time split in the summary (#414)* |
| a broken docs build fails CI | **met** | `mkdocs.yml` is strict with every link validation at warn, so a link to nothing aborts the build (shown: "Aborted with 1 warnings in strict mode!"); `site.yml` builds on every push to main and every pull request, whatever paths changed, since ci.yml's push filter leaves most of `docs/` out; *it has built on every push since 2026-10-10* |
| the tool index search finds `window` from the query "crop" | **met** | `scripts/check_site.py`: "crop" finds window; `tool-index.js` itself, run under JavaScriptCore, agrees with the python restatement of its rule on every synonym and eight more queries; in headless Chrome, `tools/?find=crop` shows one row, gbwindow, "1 of 67 tools" |
| `stable` and `latest` both deploy | **met in a scratch clone**; the real deploy is off by ruling | `mike deploy --alias-type copy --update-aliases dev latest` and `... 0.0.0 stable` into the clone's local `gh-pages`: `versions.json` lists both, `latest/` and `stable/` are directories of the built site, the root redirects to `latest/`. Nothing was pushed. `site.yml`'s deploy job runs only when the repository variable `SITE_DEPLOY` is `true` |
| no page on the site is absent from `git` | **met** | `scripts/check_site.py`: 107 pages, each mapped by the hooks' manifest to a file `git ls-files` lists; a stray page and an untracked source each fail it |

`PLAN.md` sect. 8 also asks for a human review of this file.

## 2. What was built

| piece | where | held by |
|---|---|---|
| the site | `mkdocs.yml` (Material, strict), `scripts/site_hooks.py` | `make site`; the strict build |
| the landing page | `docs/index.md`, `docs/theme/overrides/home.html` | the four questions of sect. 7.6.3, in order, and nothing else |
| the brand | `meta/project.toml` `[brand]` (a `hero_alt` key added), `docs/theme/hero.svg`, `docs/theme/palette.css` | `scripts/check_brand.py`, gate 9c: a blank hero and the tagline "x" build, link, and show "x" once, and the old tagline is on no page |
| the tool index | `docs/tools/tools.json` from `scripts/codegen.py`, `docs/theme/tool-index.js`, `docs/theme/synonyms.json` | `codegen.py --check`; `check_site.py` holds every entry to its binary's `--describe` (67 of 67) |
| the Python API | `docs/api/python.md`, mkdocstrings over the docstrings | the strict build |
| the C API | `docs/api/c.md`, rendered by `codegen.py` from `src/libgb/include/gb/*.h` | `codegen.py --check` |
| the example gallery | `scripts/build_gallery.py`: each flow run in scratch and held to its own `check.py`; the figures of a passing run published beside its page | 10 of 10 pass, 7 figures, about 9 s |
| the tutorials' figures | `tests/docs/run_tutorials.py --figures`: the tutorials that mark a figure (`<!-- figure: NAME -->`) run in scratch as `make tutorials` runs them; each marked figure must exist, and the site shows it in place, beside its page (added 2026-10-10 on the maintainer's request) | the runner's check that the figure was drawn; 3 tutorials, 4 figures, about 35 s |
| the "last verified" stamp | `docs/theme/overrides/partials/gb-stamp.html` | names the commit; says "last verified" only when ci passed on that commit (the deploy job asks), "not verified by ci" otherwise. This is the stamp `docs/phase-8-review.md` sect. 5 found nothing emitted |
| the link gate | `scripts/check_site.py` | sect. 7.5.3 gate 9, offline: 6196 relative links and fragments resolve |
| the workflow | `.github/workflows/site.yml` | build, the clock, both gates, a pull request's site kept as its preview artefact for 14 days |
| install and licence pages | `docs/install.md`, `docs/license.md` | the strict build (`license.md` includes `NOTICE` and `LICENSE` by snippet, so neither is copied) |

The new tools are the `docs` extra of `pyproject.toml`, MkDocs pinned
below 2.0, every one in `docs/design/dependency-policy.md`;
`scripts/check_licenses.py` finds no GPL-family package among the 43
it resolves.

## 3. Mutation tests

Every new check was broken on purpose and seen to fail before it was
trusted: a page removed (its links fail), a fragment renamed, the
"crop" synonym deleted, the sources untracked, a stray page added, the
tagline hardcoded on a page, a second tagline in the hero, the search
rule changed in `tool-index.js` (`> 0` for `>= 0`), and a syntax error
in it. Two holes were found this way and fixed before the first
commit: the hooks turned a link to nothing into text, which hid it
from the strict build; and `mkdocs build -q` counts no warnings, so
strict mode passed a broken link under it. No gate runs mkdocs with
`-q`.

## 4. Deviations from `PLAN.md`

- **Not deployed.** By ruling: no host, no domain pointed, no
  `gh-pages` branch on the remote.
- **Per-pull-request previews are ci artefacts**, downloadable from
  the run, not preview URLs. Cloudflare Pages or Netlify previews
  come with the hosting decision.
- **Algolia DocSearch and the Zenodo DOI wait** for the public site.
  Material's built-in search serves meanwhile.
- **No Doxygen or moxygen.** The headers carry plain comments, and
  Doxygen is GPL-2.0; codegen renders the headers instead.
- **Records kept off the site** (`exclude_docs`): `docs/phase-*.md`,
  `docs/design/`, `docs/adr/`, `docs/paper/`, and the five passive specs
  with open rulings. sect. 7.6.3 lists `/adr/`; it waits until the
  maintainers clear the ADRs for publication. A link to one of these
  from a published page renders as its text.
- **No `/governance` or `/changelog`**: neither file exists; both are
  phase 10's.
- **JupyterLite**, the stretch goal, is not attempted.

## 5. Caveats

- **First ci run, 2026-10-10.** Pull request #11 ran `site.yml` on a
  self-hosted runner (run 38025204566): 35 s from a clean checkout to a
  built site, against the 180 s budget, with a pip download the local
  measurement did not have; 107 pages from tracked files, 6196 links
  and fragments resolving, "crop" finding window, gate 9c passing, and
  the built site kept as the artefact `site-preview-11`. The job took
  1 min 5 s in all. Every leg of `ci.yml` passed on the same pull
  request.
- **The clock's headroom on wendian001** *(added 2026-10-13 21:06 MDT)*: the
  tutorials' figures took the job from 35 s to 142 to 158 s of its
  180 s budget there, the runner's fresh venv alone 62 to 67 s; on
  agirard-gpu the same job is about 48 s. If it crosses the budget,
  pip's cache in `site.yml` or the figures drawn outside the timed
  steps would bring it back.
  *Added 2026-12-05 21:27 MST (#414):* on 2026-12-05 the budget was crossed twice on load,
  not on content: 183 s on gpu2-1 for main `5563c116` (159 s on gpu2-5 for
  the same commit) and 211 s on gpu2-4 for batch E. Over the 57 runs of
  2026-12-04 and 2026-12-05 the job took 50 to 52 s on agirard-gpu (66 s
  with batch D's pages, which took the tutorials from 118 to 194 checks)
  and 93 to 211 s on the six gpu2 runners, which share one machine. The
  step now splits the time (checkout and venv, tools, `make site`), names
  the runner, warns over 180 s and fails at 360 s, which load alone has
  not reached. pip's cache and the tutorials and gallery run in parallel
  remain the ways back if the warning shows on GitHub's own runners.
- **The deploy job has never run.** Its `mike` commands are the ones
  shown in sect. 1, but its "did ci pass on this commit" step, which
  asks `gh` for ci's run, is exercised only when `SITE_DEPLOY` is set.
- **The live tool index is checked in a browser by hand.** ci runs
  the index's rule under node where a runner has it, and the runner of
  the first run had neither node nor jsc, so there it checked the
  python restatement alone; the static table stays for a reader
  without javascript; the DOM half rendered correctly in headless
  Chrome on 2026-10-09 and has no automated check.
- **MathJax comes from a CDN** at view time, so a reader offline sees
  the raw TeX.
- **For the maintainers before anything is public:** the published
  pages were scanned for internal names, data, and records, and three
  things are worth a look. The migration guide's passive section walks
  the WA DNR flow of gabbro-passive and names its configuration, while
  the data are not yet open. The tool pages of the passive tools cite
  the maintainers' published papers, which is intended. And
  `CONTRIBUTING.md` and `CLEANROOM.md`, published as the contributor
  pages, state the CLA and counsel status as it stands.

## 6. What closing it takes

1. Done 2026-10-10: the branch pushed and pull request #11 opened;
   `site.yml` and ci passed, and the clock, both gates, and the
   artefact are on record (sect. 5).
2. Done 2026-10-10: pull request #11 merged to `main` (`f9a08ba`),
   and #12, the tutorials' figures (`0469bca`).
3. A human review of this file.
4. Phase 8 closed (`docs/phase-8-review.md` sect. 7).
5. When the maintainers decide the site is public: the hosting choice,
   `SITE_DEPLOY` set, a first `latest` and a first `stable`, then
   Algolia and the DOI. That is also when `/adr/` is reviewed for
   publication.

## 7. Proposed next, for the maintainer's ruling

Proposed in the session of 2026-10-09 and not ruled: the capabilities
of the Kilauea 2023 chain that gabbro lacks (eikonal tomography with
FTAN picks, the H/V site-peak rule, the refraction stack, the
directional-field diagnostics) as a passive suite II before 1.0, and
gabbro-inversion as its own sibling track that starts with the
forward-model ADR; modal separation stays phase 11.
