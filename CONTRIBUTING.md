# Contributing

Thank you for considering a contribution. Before you open a PR, please
read `CLEANROOM.md`. It is short and it is binding.

Code is released under the Apache License 2.0 (see `LICENSE`).
Documentation is released under CC-BY-4.0 (see `LICENSE-docs`).

## 1. Developer Certificate of Origin (DCO) and CLA

Two lightweight legal steps are required before your PR can merge:

1. A **DCO sign-off** on every commit (this section).
2. A **Contributor License Agreement (CLA)**, signed once per
   contributor, before your first PR is merged. See sect. 1b.

### 1a. DCO

By adding a `Signed-off-by` line to every commit, you certify the
statement below (the DCO v1.1, verbatim, from
https://developercertificate.org):

```
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.


Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```

Sign off every commit with:

```
git commit -s -m "your message"
```

which appends a line like:

```
Signed-off-by: Your Name <you@example.com>
```

Configure `user.name` and `user.email` in git to match a real identity
you can be reached at. Anonymous or pseudonymous sign-offs are not
accepted.

### 1b. CLA

The DCO alone forecloses future relicensing. We anticipate this project
being adopted broadly, and we want to keep the option of relicensing
open (for example, if a corporate sponsor requires it, or if the
community later chooses a different permissive license). A CLA gives
the project that option while still keeping the code under a
permissive license today.

The CLA is derived from the Apache Individual Contributor License
Agreement (ICLA) and Corporate Contributor License Agreement (CCLA).
Full text will live in `CLA/ICLA.md` and `CLA/CCLA.md` once drafted and
reviewed by counsel. Until it is in place, contributions from anyone
other than the initial maintainers are held in review.

Signing will be handled by a bot (CLA Assistant or EasyCLA) that
blocks PRs from unsigned contributors. Once signed, one signature
covers all future PRs.

## 2. Prior Madagascar exposure

If you have read Madagascar source code in the last 12 months, do not
contribute to `python/gabbro/io/rsf*` or `src/libgb/`. You may
contribute elsewhere. Declare it in your PR:

> I have not read Madagascar source code in the last 12 months.

or

> I have read Madagascar source code within the last 12 months. My
> contribution is confined to <area>, which does not intersect the
> RSF I/O or `libgb` implementation.

This is the practical version of a clean-room protocol. It is not
perfect. It is materially better than nothing.

## 3. How to add a tool

Once the tool framework lands (Phase 2 of `PLAN.md`), adding a tool is
one PR containing:

- `tools/<name>/tool.toml` with `summary`, `description`, `[[param]]`
  blocks, `references`, and at least one `[[example]]`.
- `tools/<name>/main.c` (the implementation) or equivalent.
- `tools/<name>/test_*.py` with an independent reference (analytic or
  SciPy). No parity tests against Madagascar in CI (see PLAN sect. 5.5).

Until Phase 2, contributions are limited to documentation, ADRs, and
Phase 0 deliverables.

## 4. PR checklist

- [ ] Every commit is `Signed-off-by`.
- [ ] Every new source file has an SPDX identifier and a `Provenance:`
      line (once we have source files).
- [ ] Every new dependency has an entry in
      `docs/design/dependency-policy.md` with SPDX and a one-line
      justification. GPL, AGPL, and LGPL are auto-rejected.
- [ ] The prior-Madagascar declaration above is in the PR body.
- [ ] CI is green.

## 5. Governance

Not yet decided. See `PLAN.md` sect. 11.7. Until then, the repository
owner is the arbiter of merges.
