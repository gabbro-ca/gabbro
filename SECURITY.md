# Security

Updated 2026-11-09 17:51 MST

## Reporting a vulnerability

Report it privately, through GitHub's private vulnerability
reporting: the repository's **Security** tab, then **Report a
vulnerability**. Please do not open a public issue for it. There is
no security email address.

The maintainers (`GOVERNANCE.md`) acknowledge a report within 7 days.
The fix goes out in a release, and an advisory follows that credits
the reporter, unless they ask not to be named.

## Supported versions

Only the latest release receives fixes, as a new patch release
(`docs/versioning.md`). Before the first release, the fix goes to the
main branch.

## What counts

gabbro reads files and runs commands on the user's own machine and
cluster. A vulnerability is a way for input the user did not write to
do something the user did not ask for, for example:

- a header or binary that makes a tool read or write outside the
  files it names, or corrupts memory;
- a flow or a cached result that runs a command its author did not
  write;
- a dependency or a release artifact that is not what its manifest
  says.

A tool doing what its manual says with input the user chose is not a
vulnerability; a crash on a malformed file is a bug, reported as an
ordinary issue.
