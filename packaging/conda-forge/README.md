# The conda-forge recipe

Updated 2026-12-13 23:34 MST

`recipe.yaml` packages the python distribution for conda-forge, in the
v1 recipe format (rattler-build) that staged-recipes accepts. It builds
the one noarch package from the sdist on PyPI, so it is submitted once
the release workflow has published that version
([release checklist](../../docs/release-checklist.md), sect. 2,
step 7). The C command-line tools are a separate build and are not in
it, as they are not in the wheel.

## Submitting it

1. `sha256:` holds the sum PyPI gives for the 0.1.0 sdist
   (2026-12-13, issue #472). The GitHub release's sums file carries
   the same number, and it is checked again before submitting:
   `curl -sL https://pypi.org/packages/source/g/gabbro/gabbro-0.1.0.tar.gz | shasum -a 256`.
2. Fork `conda-forge/staged-recipes`, copy `recipe.yaml` to
   `recipes/gabbro/recipe.yaml` on a branch, and open the pull
   request from the maintainer's account. Its linter and builds run
   on the pull request; a conda-forge reviewer merges it. The two
   maintainers of `extra.recipe-maintainers`, the repository's code
   owners, each say on the pull request that they are willing to be
   listed.
3. The merge creates `conda-forge/gabbro-feedstock`, with the
   maintainers of `extra.recipe-maintainers` as its owners. From then
   on, its bot opens a pull request for each new PyPI release; the
   recipe kept here records the first one.

## Keeping it true

- `run` holds exactly `dependencies` of `pyproject.toml`, and
  `python_min` its `requires-python`.
- `license` is Apache-2.0, as `pyproject.toml` declares; the MIT
  notice of the seislib translation the package carries (`NOTICE`)
  travels in `license_file`, which lists the `license-files` of
  `pyproject.toml` that the version's sdist holds. The 0.1.0 sdist
  holds three; from the next release it also carries the licence and
  notice of `third_party/m8r_specfem2d` and `third_party/sem3d_bridge`
  (issue #472), and `license_file` lists all seven.
- The tests import the package and compare `gabbro.__version__` with
  the recipe's version.
