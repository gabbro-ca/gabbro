# Help, citing, and known limits

Updated 2026-12-03 19:08 MST

Where to ask, where to report, how to cite, where to read what
changed, and what gabbro does not do.

## Asking a question

Questions go to
[Q&A in the repository's Discussions](https://github.com/gabbro-ca/gabbro/discussions/categories/q-a),
and ideas to its Ideas category. A question is answered faster with
the command that was typed, what it printed, and the version:

```sh
gb --version
```

Before asking, the tool's own manual is one command away (`gb doc
window`), `gb find <word>` searches every manual, and a refusal
usually says what to type instead.

## Reporting a bug

A tool, a file or the python package that does something it should
not is [an issue](https://github.com/gabbro-ca/gabbro/issues/new/choose).
The form asks for what happened, what was expected, and the smallest
steps that show it again; `gbspike` or `gbmath` can usually make the
small file a report needs. A security problem is reported privately
instead, as `SECURITY.md` in the repository says.

A wrong number is the report we most want. Every tool is held to an
independent reference in the test suite, and a case that reference
missed is worth more than any other kind of report.

## Citing

The file `CITATION.cff` at the root of the repository holds the
citation, and the repository's page offers it under "Cite this
repository". There is no DOI yet: until the paper that describes
gabbro is published, cite the software by its version and the
repository's address. When the paper has a DOI, that file will name
it as the preferred citation.

A tool that implements a published method prints its references at
the end of its manual (`gb doc velan`, for one). A result that rests
on such a tool should cite those as well: they are the method, and
gabbro is one implementation of it.

For a result made with a flow, `gb repro` and the sidecar beside
every output say what a reader needs in order to make it again
(`docs/tutorials/05-reproducible-result.md`).

## What changed

`HISTORY.md` at the root of the repository opens with a Releases
section, one entry per released version, newest first.
`docs/versioning.md` says what a version number promises: which
changes may come with which part of the number, and how long a
warning precedes a removal.

## Known limits

What gabbro does not do, on purpose:

- **No window is ever opened.** Every picture is a file, and there is
  no viewer, no animation and no plot format of our own
  (`docs/guide/looking-at-data.md`).
- **Not every Madagascar program has a counterpart**, and none is
  promised one for one. `docs/migrating/from-madagascar.md` lists the
  names the two share and the tools here that have no counterpart,
  and `docs/m8r-differences.md` lists where a shared name behaves
  differently.
- **The passive tools with a GPU backend are in a package of their
  own**, `gabbro-passive` (`docs/install.md`).
- **`gb run` brings the whole flow up to date.** It takes no target
  and has no flag that forces a task to run again: a task runs when
  something it was made from has changed, and `gb why <target>` says
  what.
- **A C tool is a program, not a python function.** `gabbro.tools`
  builds the stages of a flow; it does not run a tool on an array in
  memory.

What is wrong and not yet fixed is in the issue tracker, under the
label [bug](https://github.com/gabbro-ca/gabbro/issues?q=is%3Aissue+is%3Aopen+label%3Abug).
Three found while these pages were tested on 2026-12-03 are worth
knowing before a first project:

- A second file listed in `inputs=` of a pipeline whose first tool
  reads one input is written over
  ([issue 232](https://github.com/gabbro-ca/gabbro/issues/232)).
- On a home directory served by NFS, a finished job's result can be
  dropped and `gb run --executor srun` can stop with a traceback
  ([issue 233](https://github.com/gabbro-ca/gabbro/issues/233));
  `docs/tutorials/03-same-flow-on-slurm.md` says how to work around
  both.
- A figure written as a pdf or an svg does not reproduce under `gb
  repro`; a png does (`docs/guide/looking-at-data.md`).
