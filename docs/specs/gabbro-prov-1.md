# The provenance sidecar schema: `gabbro.prov/1`

Updated 2026-12-19 08:34 MST

Normative. Written 2026-08-28, Phase 3. PLAN.md sect. 6.7 is the
sketch this descends from; the flow engine (`gabbro.flow.graph`) is
the writer, `gb status` amends (phase 4, below), and the schema is
versioned so it can grow without lying about what an old sidecar
contains.

## Placement

For every target a flow builds, the engine writes one sidecar beside
it, named by appending `.prov.json` to the target's path:

    out.rsf
    out.rsf@
    out.rsf.prov.json

A sidecar describes the run that produced the bytes currently beside
it. A task that fails removes the target, its binary, and its
sidecar together: a `.prov.json` must never describe a result that no
longer exists.

## Content

A single JSON object. Keys, all required:

| key | type | meaning |
|---|---|---|
| `schema` | string | literally `"gabbro.prov/1"` |
| `target` | string | the output path as the flow named it |
| `task` | string | the task's name in the flow |
| `key` | string | the six-component task key (PLAN sect. 6.4; the output path joined on 2026-09-26, sect. Rules for growth) |
| `tool` | string | tool name |
| `tool_id` | string | name plus version, e.g. `"window@0.3.1"` |
| `tool_hash` | string or null | the tool's identity: for a tool that reports a `build_hash` in its `--describe` (every tool of the core, since 2026-12-04, ADR 0076), `build-` and that hash, a digest of what the tool is built from; for any other tool, the digest of its binary; for a tool that runs the python package through the launcher (`PYTHON_SEAM` in `python/gabbro/flow/graph.py`), that identity, `+py-`, and a digest of the package's python source (2026-10-09); for a task backed by a python callable and no binary, the callable's code identity, `py-` and a digest (2026-09-25); null when neither |
| `params` | object | canonical parameters: declared defaults resolved and included |
| `inputs` | array | one `{"path": ..., "hash": ...}` per input, in task order |
| `output_hash` | string | digest of the output, binary included |
| `env` | object | the allowlisted environment subset the key saw; a variable whose name looks like a secret's (`TOKEN`, `KEY`, `PASSW` and the like) holds `blake2b-` and a digest of its value, never the value (2026-10-09) |
| `engine_version` | string | the engine version component of the key |
| `started` | string | UTC start time, `YYYY-MM-DDTHH:MM:SSZ` |
| `elapsed_s` | number | wall time of the task |

Digests are the engine's content digests (currently BLAKE2b-128 hex;
an rsf header digest and its binary digest are joined with `+`). The
digest algorithm is an engine property, not a schema property: two
sidecars are comparable when their `engine_version` matches.

## Pipeline tasks

A pipeline task (PLAN sect. 6.3: several tools run as one shell
pipe, one node) adds one key:

| key | type | meaning |
|---|---|---|
| `stages` | array | one `{"tool", "tool_id", "tool_hash", "params"}` per stage, in pipe order |

For such a task the single-tool keys keep their types and defer to
`stages`: `tool` and `tool_id` are the stage names joined with `|`,
`tool_hash` is null, `params` is `{}`. A consumer that wants the
truth of a pipeline output reads `stages`; the flat keys exist so
that a reader of plain tasks never needs a type switch.

## Phase 4 additions

Optional keys, added 2026-09-01 (ADR 0012); a consumer treats an
absent one as unknown:

| key | type | meaning |
|---|---|---|
| `host` | string | the node the task ran on; written by the engine on every sidecar since phase 4 |
| `slurm_job` | string | the slurm id that ran the task, as `sacct` names it: `A_i` for an array element, `J.S` for an srun step, `J` for a plain job; only under slurm |
| `max_rss_mb` | number | peak resident set size in MB, scraped from `sacct` by `gb status` after the job finished; the input to `gb resources suggest` |

`gb status` is the first consumer, and the only writer besides the
engine: it amends `max_rss_mb` (and `slurm_job`, `host` when a
sidecar predates them) in place and touches nothing else.

## A task on another host (added 2026-12-18 22:34 MST)

A task whose `Resources` name a host runs there by ssh (issue #550,
ADR 0081). Its sidecar is the engine's as for any task, written here
once the output is back, with `host` the host's own name (as
`socket.gethostname()` gives it there) and one optional key more:

| key | type | meaning |
|---|---|---|
| `remote` | object | the run on the host: `ssh` (the destination the engine reached it by), `name` (the `Host`'s name in the flow), `platform`, `python` and `executable` (the interpreter that ran the task there), `gpus` (each card `nvidia-smi` names, `"name, driver"`; empty without one), and for a python action `packages` (each package of the environment it imported, by its version, or null when none is known), for a tool's task `tools` (each program by name: its `path` on the host and, from its `--describe`, `tool_id`, `build_hash` and `version`) |

`key`, `tool_hash` and the rest are those of the run as this machine
keys it: the task key does not depend on where the task ran. `gb
repro` does not compare `remote`.

## gb repro (added 2026-09-26 08:16 MDT)

`gb repro` (ADR 0021) is a consumer and never a writer of the
sidecars beside a flow's outputs. It reads the sidecars of the
targets it is given and of everything upstream of them, reruns the
flow in a scratch tree, and compares each fresh sidecar with the
recorded one: by `output_hash`, then by `key` and the keys that make
it up (`tool_id`, `tool_hash`, `params`, `stages`, `inputs`, `env`,
`engine_version`). The fresh sidecars are the engine's own, written
only inside the scratch tree. `host`, `started`, `elapsed_s`, the
phase 4 fields and `remote` are not compared.

## Rules for growth

- Adding a key is allowed within `gabbro.prov/1`; consumers must
  ignore keys they do not know.
- Changing the meaning or type of an existing key requires
  `gabbro.prov/2`.
- The phase 4 fields above (slurm job id, host, peak rss, per PLAN
  sect. 6.5) landed as additions, not changes, which is the rule.
- The task key gained a sixth component on 2026-09-26, the output
  path (`target`), so that two tasks with one computation and two
  outputs (a duplicate element in `f.map`) are two keys and two
  records (review 2026-09-25, 2.6); `engine_version` moved to `2`
  so a record made under `1` misses cleanly. `key` keeps its type
  and its meaning, the key of the run that produced the bytes; no
  key of the sidecar changed, and `params` values are the engine's
  canonical forms (a set sorted under `__set__`, an ndarray as its
  dtype, shape and digest under `__ndarray__`, and so on), which
  are additions inside an existing object.
- `tool_hash` of a tool of the core became its build hash on
  2026-12-04 (#240, ADR 0076): `build-` and a 128-bit digest of the
  tool's own folder, the shared C code, the compiler and the flags,
  which the tool reports as `build_hash` in its `--describe`. It was
  the digest of the whole `gb` binary, which moved for every tool
  with any change to one. The key keeps its type and its meaning,
  the tool part of the task key, and gains a form told apart by its
  prefix, as `py-` and `+py-` were added; a tool that reports no
  `build_hash` keeps the binary's digest. `engine_version` moved to
  `3`, so a record made under `2` misses cleanly.
- The code identity of a task backed by a python callable (`tool_hash`
  `py-...`) folds, since 2026-12-14, the values of a class body
  outside its methods and of a module taken whole as they are in the
  process taking the key, beside their text (issue #424), so a
  session that holds a value older than its file keys what it ran.
  The key keeps its type and its meaning; `engine_version` moved to
  `4`, so a record made under `3` misses cleanly.
