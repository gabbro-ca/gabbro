# The tool schema: `gabbro.tool/1`

Updated 2026-12-06 14:41 MST

The json a tool emits for `--describe`, and that `gb doc`, `--help`,
the manuals, the python wrappers, and the flow engine's plan-time
validation all read from the same registry. Normative: a consumer
may rely on every field below; a producer may add fields, never
remove or retype one, without bumping the version.

```json
{
  "schema":      "gabbro.tool/1",
  "name":        "window",
  "version":     "0.0.0",
  "build_hash":  "9ca7e36e83dfbfa8264d5c4f48051fcb",
  "summary":     "Keep a portion of a hypercube.",
  "open":        false,
  "description": "Each output axis starts at o+f*d ...\n",
  "usage":       ["gbwindow [n1=...] [f1=...] [j1=...] in.rsf out.rsf", "..."],
  "inputs":      [{"name": "in.rsf", "count": "one", "format": "any",
                   "doc": "the data, any element type; stdin when no file is named"}],
  "examples":    [{"title": "...", "cmd": "gbspike ... | gbin",
                   "expect": "n1=3 ...", "refuses": false, "needs": []}],
  "references":  [],
  "params":      [{"name": "n1", "type": "int", "default": "all that remain",
                   "doc": "samples to keep on axis 1"}],
  "universal":   [{"name": "input", "type": "string"}, "..."]
}
```

- `name` is the bare tool name; the binary is the cli prefix plus
  the name (`meta/project.toml`).
- `build_hash`, present only on a tool whose launcher links the
  table the build writes (every tool of the core), is 32 hex digits
  of a digest of what the tool is built from: its own folder, all of
  the shared C code, the compiler and the flags
  (`docs/design/per-tool-hash.md`, ADR 0076; added 2026-12-04). The
  flow engine keys the tool by it, and by the binary's digest when it
  is absent.
- `open` is true for a tool that accepts keys it does not declare
  (`put`, `math`); a validator defers unknown keys to the tool then
  and refuses them otherwise.
- `description` is prose, newline-terminated paragraphs, as `--help`
  prints it.
- `usage` lines and example commands carry the cli prefix already
  expanded; the toml they come from writes it as `{gb}`.
- `inputs[].count` is one of `none`, `one`, `one or none`,
  `one or more`, `two or more`, `any number`. `format` is prose:
  `float`, `any`, `int or float`, and what several inputs must
  share. A generator has one input with count `none`.
- `inputs[].name` says how the input reaches the tool. A name of the
  form `key=file` (`vel=vrms.rsf`, `name=file.rsf`) is read through
  that parameter; any other is read by position. The counts of the
  positional ones say how many positionals the tool takes as inputs
  before its output, and the flow engine holds the first tool of a
  pipeline to that number: `one` and `one or none` are one each,
  `none` is none, and the other counts set no limit. Until 1.1 a
  file read through a parameter may be declared by its parameter
  alone, with no entry here: five tools list such a file among their
  inputs (`nmo`, `inmo`, `pwd`, `pwsmooth`, `math`) and the others
  do not (issue #306).
- `examples[]` are executed by `scripts/test_examples.py`: `cmd` runs
  under `bash -c` in an empty directory with the tools on PATH and a
  private `GB_DATAPATH`, and `expect` must occur in its stdout, or
  in its stderr with a nonzero exit when `refuses` is true.
  `needs` lists the optional python modules the example needs (a
  `needs = [...]` in its `tool.toml`); the runner skips the example
  out loud where one is absent, and `gb doc` and the manual page
  print it above the command with how to install it.
- `params[].type` is one of `int`, `float`, `string`, `bool`, `enum`;
  `default` is text, `null` when the default is derived from the
  input.
- `params[].alias`, present only on a parameter that is another name
  for one declared beside it, names that parameter (added
  2026-09-26, for `dispersion`'s `side=`, now `offsets=`). The alias
  carries its target's `type`, a `null` `default`, and its own
  `doc`; the tool binds the two names as one key, so a call that
  gives both gives one parameter twice and is refused. In a
  `tool.toml` an alias is a `[[param]]` with `name`, `alias`, and
  `doc`, and no `type` or `default`.
- `params[].file`, present only on a parameter that names a file,
  is `in` for a file the tool reads and `out` for one it writes
  (added 2026-12-06, issue #306). The parameter's `type` is `string`
  and its value is a path. The command line holds these files to the
  same-file rule, in C and in python alike: a destination that is the
  value of an `in` parameter is refused, as one that is a positional
  input is, and the value of an `out` parameter may be no input, not
  the output, not the file on standard input and not the value of
  another `out` parameter of the call (two names of a file that does
  not exist yet are one file when they are spelled alike, since only
  a file that exists can be told by where its name leads). In a `tool.toml` it
  is the key `file = "in"` or `file = "out"` of the `[[param]]`;
  `scripts/codegen.py` refuses any other value, and the key on a
  parameter of another type. An alias reports the `file` of the
  parameter it stands for. The same key is on the entries of
  `universal` that name a file (`input`, `output`, `out`), which the
  grammar itself routes. Every parameter of the tree that names a
  file its tool writes carries the key. Of the files read through a
  parameter, those carry it that a call could empty before the tool
  has read them: `vel=` of `nmo` and `inmo`, `dip=` of `pwd` and
  `pwsmooth`, and `curves=` and `ref=` of `pickheatmap`. The others
  are read whole before their tool opens an output, and carry none:
  a call that names one as its output is not refused. The key has
  two values, so a parameter read by one call and written by another
  has none: `hdr=`, `text=` and `xtext=` of `convert`, which holds
  `hdr=` to a rule of its own and does not compare the other two.
  `scripts/check_docs.py` reads each tool's source and fails a
  parameter it opens as a file that has neither the key of that
  direction nor a line in that script's table of the files read
  whole.
- `universal` lists the options every tool accepts; `pack` among
  them tells the flow engine the tool honours the layout knob.

The source of every field is `tools/<name>/tool.toml`;
`scripts/codegen.py` generates the registry and `--check` fails ci
when the two differ. The `file` keys are generated a second time,
into the python table `python/gabbro/fileparams.py`, which the
command line of a python-backed tool reads. `CONTRIBUTING.md` sect. 3 says what a tool
author writes.
