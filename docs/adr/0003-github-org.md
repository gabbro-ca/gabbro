# ADR 0003: GitHub organization name

**Status:** accepted, provisional
**Date:** 2026-07-09
**Deciders:** aaronjgirard
**Related:** ADR 0001 (project name)

## Context

Following ADR 0001, the intended GitHub organization is
`github.com/gabbro`. That user/org name is not available: the literal
`gabbro` slot is held by a user account (id 4134672) that joined in
April 2013 and has been dormant since January 2020, with one public
repository and no organizations, sponsorship, or premium plan.

GitHub places user and organization names in the same namespace, so
we cannot create an organization named `gabbro` while that account
exists.

## Options considered

- **(a) Choose a different org name, keep the project name.** Common
  convention in the Python data-tools world (`pandas-dev`, `numpy-dev`,
  `scipy-dev`, `scikit-learn`, `pytorch`). Zero friction.
- **(b) Request release under GitHub's inactive-account policy.**
  Eligible when the account has been inactive over one year (this
  one qualifies) and has no premium plan, contributions, or public
  activity. Support decides. Timeline: weeks to months. May fail.
- **(c) Overturn the project name.** Rejected. ADR 0001 stands.

## Decision

**Adopt `gabbro-ca` as the GitHub organization name.** In parallel,
**file a support ticket for release of the `gabbro` account under
GitHub's inactive-account policy.**

If the ticket succeeds, `gabbro-ca` is renamed to `gabbro`. GitHub
maintains redirects from the old URL, so downstream links do not
break. Package/CLI/domain identifiers are unaffected either way.

## Why `-ca`

- Matches the `.ca` domain we hold, giving a coherent origin story.
- Two characters, easy to type, unambiguous.
- The suffix rule (from ADR 0002) is "boring descriptive". `-ca` is
  boring in the same way `-dev` is: it identifies the org, not the
  project.
- Alternatives considered: `gabbro-dev`, `gabbro-project`, `use-gabbro`.
  Any of these is a valid supersession target if `-ca` reads too
  strongly as "Canadian only" once the project is in use elsewhere.

## Consequences

- All repositories under `github.com/aaronjgirard/gabbro` will be
  transferred to `github.com/gabbro-ca/gabbro` once the org exists
  and the maintainer has verified permissions. GitHub preserves
  redirects from the personal URL for at least one year.
- The `README.md` badge/link block and the `[project.urls]` in each
  package's `pyproject.toml` are the only files that reference the
  URL literally. These are already the templated locations.
- If the inactive-account ticket succeeds, a follow-up ADR records
  the rename from `gabbro-ca` back to `gabbro`. If it fails, this
  ADR becomes final.

## References

- ADR 0001 (project name)
- ADR 0002 (package family naming)
- GitHub inactive account policy:
  https://docs.github.com/en/site-policy/other-site-policies/github-username-policy
