# ADR 0010: The flow verbs are gb subcommands that exec the python engine

**Status:** accepted
**Date:** 2026-08-29
**Updated:** 2026-12-28 18:52 MST
**Deciders:** aaronjgirard
**Related:** PLAN.md sect. 6.6, sect. 8 (Phase 3 exit criterion 3),
ADR 0008, `docs/phase-3-handoff.md` sect. 3

## Context

The Phase 3 exit criterion requires `gb plan`, `gb why`, `gb run`,
and `gb clean` to exist as commands. The engine they front is python
(`gabbro.flow`, stdlib-only by ADR 0008); the `gb` binary is C. The
handoff constrains the answer: whatever the shape, the verbs must
work from a clean checkout with stdlib python only.

Three shapes were considered:

1. **Reimplement the verbs in C.** Rejected outright: the engine's
   value is the task-key semantics and the `why` chain, and a second
   implementation of either is a second place for the release-blocking
   invariant to break.
2. **Ship a separate `gb-flow` python entry point** and tell users to
   call it. Rejected: the exit criterion and PLAN sect. 6.6 name the
   verbs as `gb` subcommands, and a second front door is the kind of
   seam that becomes permanent.
3. **`gb <verb>` execs the python module.** Accepted.

## Decision

`plan`, `why`, `run`, and `clean` are subcommands of the multicall
`gb` binary, dispatched before tool lookup. Each execs

    python3 -B -m gabbro.flow.cli <verb> [args...]

replacing the process, so exit codes and streams pass through
untouched.

**Interpreter:** `$GB_PYTHON` if set, else `python3` from `PATH`. No
python means the flow verbs fail with a clear message and exit 127;
every other part of `gb` keeps working, and `make test` remains
c99-and-make only.

**Finding the package:** `$GB_PYTHONPATH`, if set, is prepended to
`PYTHONPATH`. Otherwise the binary resolves its own real path and
walks up at most four directories looking for
`python/gabbro/flow/cli.py` (a checkout) or
`lib/gabbro/python/gabbro/flow/cli.py` (an installed prefix, where
`make install` and `cmake --install` put the package); the first hit
prepends that package directory. This makes a clean checkout work
from any build directory (`build-make/gb`, cmake's nested layouts)
with nothing installed, and an installed tree work with PATH alone.
If neither finds it, the exec proceeds anyway and a pip-installed
`gabbro` package serves; failing that, python's own import error is
the message.

**The flow file:** a user python file, `flow.py` by default,
`-f/--file` to override, defining

    def build(f):    # f is a gabbro.flow.Flow
        ...

as `tests/flow/README.md` and the realtool test show: `f.tool()` with
`describe(<binary>)`, `f.add(Task(...))`. The engine's python API is
the DSL; the CLI adds nothing to it. The richer `f.run(pipeline=...)`
surface of PLAN sect. 6.3 is Phase 4+ work and orthogonal to the verb
shape.

**State:** the cache lives in `.gabbro/` beside the flow file
(`--workdir` to override), per PLAN sect. 6.4's naming.

**Reserved names:** a tool may never take the name of a `gb`
subcommand (`plan`, `why`, `run`, `clean`, `list`, `doc`, `find`).
`scripts/codegen.py` rejects a `tool.toml` that tries, so the
collision is a failed build, not a shadowed verb.

## Consequences

- The verbs work from a clean checkout with a stock python3 and no
  installation, which is the constraint that ruled everything else.
- Flow files are ordinary python: importable, testable, no magic
  globals (PLAN sect. 6.3's first commitment).
- `gb plan --dot`, `gb status`, `gb cancel`, `gb lock`, `gb repro`
  (PLAN sect. 6.6) are additions inside `gabbro.flow.cli`, invisible
  to the C dispatch, which forwards argv wholesale.
- Windows needs a different exec story; that is already ADR 0007's
  problem, not a new one.

## Addendum (2026-09-02): `gb lineage`

`gb lineage FILE [--tree|--boxy|--dot]` joins the verbs. It walks
the provenance sidecars from one file back to the raw data and
draws the result with `viz`, the same renderers `gb plan` uses; a
file with no sidecar contributes its header history lines. It needs
no flow file and loads none. `gbin --tree|--boxy|--dot FILE` is the
same call from the tool side: the launcher routes it to the verb.
There is no run-together spelling for any verb (`gblineage`, like
`gbplan`, does not exist).

## Addendum (2026-09-26 11:34 MDT): the reserved names are every verb

The reserved-name rule above lists the verbs of 2026-08-29. The verbs
added since are reserved on the same terms, since the launcher
dispatches every one of them before it looks for a tool: `status`,
`cancel` and `resources` (ADR 0012), `lineage` and `orphans` (ADR
0013 and the addendum above), and `repro` (ADR 0021).
`scripts/codegen.py` holds the one list (`FLOW_VERBS` and
`DISCOVERY_VERBS`), checks `src/cli/main.c` against it, and rejects a
`tool.toml` that takes any of them.

## Addendum (2026-12-01 11:40 MST): the working directory is left off python's path

The launcher no longer execs the module with `-m`. Under `-m` python
puts the working directory first on `sys.path`, ahead of the standard
library and of everything installed, so a `gabbro/` folder or a
`numpy.py` lying in a data directory was imported and run by any
flow verb or python-backed tool used there (outside review of
2026-12-01, Joseph Capriotti). The launcher now execs

    python3 -B -c <five lines> gabbro.flow.cli <verb> [args...]

where the five lines (`PY_BOOT` in `src/cli/gbutil.c`) take the
working directory off the front of `sys.path` and run the module
through `runpy`, which is what `-m` calls: the same module, run as
`__main__` with the same `sys.argv`. `-P` and `PYTHONSAFEPATH` do the
same from python 3.11 only: an older interpreter dies on the option
with nothing a user can act on and ignores the variable, and the
variable would also reach every program a flow starts. The
python-backed tools go through the same call.

`load_flow` puts the flow file's own directory, then the working
directory, back on `sys.path`, last. A flow's helper modules import
as before, after the standard library and everything installed: a
helper named like an installed module now gives way to it, where it
used to hide it. A flow named by `-f` from another directory now
finds a helper beside it, which it did not.

The SLURM worker and step (ADR 0011, ADR 0012) are this package's own
interpreter run on `-m`, and take `-P` when it is 3.11 or later.
`python3 -m gabbro.flow.cli plan` by hand is unchanged: there the
working directory is on the path because the user ran python in it.

Accepted by the maintainer, 2026-12-01 13:46 MST.

## Addendum (2026-12-28 18:52 MST): no directory on `PYTHONPATH` holds `:`

`PYTHONPATH` is split at `:`, so a package directory whose path holds
one is never imported from: a `GB_PYTHONPATH` naming such a directory,
or a checkout or install prefix in one, ended in a python traceback
(`No module named ...`), or ran another copy of the package that pip
had installed (issue #668). The launcher (`refuse_split` in
`src/cli/gbutil.c`) and the flow engine (`unsplit` in
`python/gabbro/flow/graph.py`) now refuse such a directory in one
line that names it, before python starts. A `GB_PYTHONPATH` that is a
list keeps working whenever one of its entries holds the package; it
is refused only when its colons are a path's, that is when no entry
holds the package and two or more of them, joined back, do.
