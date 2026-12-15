# A tool's identity from what it is built from (issue #240)

Updated 2026-12-13 23:34 MST

**Status:** design, written before the code as the maintainer's
ruling of 2026-12-04 14:16 MST on #240 asks; ADR 0076, accepted
2026-12-04 23:18 MST, is the decision it serves.

## 1. The problem

Every tool of the core is a name of the one `gb` binary. A task's key
carries each of its tools' identity, and that identity is today the
BLAKE2b digest of the binary that runs (`ToolInfo.identity_hash` in
`python/gabbro/flow/graph.py`). So:

- an edit to one tool changes `gb`, and every tool task of every
  finished flow plans to run with `tool changed`, although only the
  tasks of the edited tool can give other bytes;
- any rebuild that moves `gb`'s bytes without a change to the code
  does the same. The object times in the macOS debug map were one
  such cause (the first half of #240, fixed by linking with
  `ZERO_AR_DATE=1`); a build of the same tree in another directory
  is another, since the debug map holds each object's path.

The ruling: hash each tool from what it is built from, not from the
whole `gb` binary, so that a change to one tool reruns only the tasks
that use it.

## 2. What a tool is built from

A tool of the core is one `tools/<name>/main.c` compiled with the
launcher and libgb into `gb`. Its bytes and its behaviour can depend
on:

1. its own folder `tools/<name>/`: `main.c`, `tool.toml` (its
   parameters, defaults and manual, through the registry), and any
   helper header or source beside them;
2. code shared by every tool: all of `src/libgb` (with its public
   headers), all of `src/cli` (the parser, the launcher, the
   registry `tools.c` that codegen writes from every `tool.toml`),
   the vendored fft in `third_party/pocketfft` that libgb archives,
   and `meta/project.toml` (the name and prefix compiled in);
3. a header in another tool's folder: `tools/eikonal/main.c`
   includes `../ftan/ftan_core.h` today;
4. how it is compiled and linked: the compiler and its version and
   target, the preprocessor, compile and link flags, and the build
   file that states them (the `Makefile`, or the cmake files and the
   cmake cache values that choose flags).

The design is conservative by the ruling: it does not read the
compiler's dependency output, nor guess which shared file a tool
includes. Items 2 and 3 are hashed into every tool whole. A tool's
hash therefore moves with

- any file of its own folder;
- any file of `src/libgb`, `src/cli`, `third_party/pocketfft`, or
  `meta/project.toml` (every tool moves);
- any header under `tools/` (every tool moves);
- the compiler, its version or target, any flag, or the build file
  (every tool moves).

A `tool.toml` edit regenerates `src/cli/tools.c`, which is shared, so
it moves every tool. That is the price of hashing `src/cli` whole,
accepted for 1.0 (the maintainer's ruling of 2026-12-04 23:18 MST);
a finer rule (each tool's slice of the registry) would be a later
refinement, not a guess made now.

Not hashed: the tests folders of `src/libgb` and `src/cli` (they are
not compiled into `gb`), names beginning with a dot (editor and
system files), the build directory, and the python package. A python
change reaches the tools that run it through the python seam, as
today (sect. 5).

## 3. Where the hash is made, and where it is read

The hash is made when `gb` is built, by a small C program of the
tree, `src/toolhash/toolhash.c`, compiled first with the same
compiler. It needs no python, so the transportable build (a compiler
and make, nothing else) keeps that property, and the cmake build runs
the same program, so the two routes cannot drift.

A cmake cross build (`CMAKE_CROSSCOMPILING`, with no emulator) cannot
run the copy it compiles for the target, so it compiles one for the
build machine with `GB_BUILD_CC` (`CC_FOR_BUILD` of the environment,
else `cc`) and runs that (issue #472, 2026-12-13 23:34 MST). The
program reads files and writes text, so the table is the one the
target's own copy writes: an arm64 copy and an x86_64 copy run under
Rosetta write the same bytes from the same tree and configuration.

- `toolhash` is given the tree's root, the shared folders and files,
  the tool names, and a configuration file the build writes (the
  compiler, `cc --version`, `cc -dumpmachine`, and every flag). It
  digests each file with SHA-256 and writes `tool_hashes.c` in the
  build folder: one table of `{name, hash}`.
- It writes that file only when its text changes, so a rebuild with no
  change recompiles and relinks nothing on its account. It runs on
  every build, which costs the reading of about two hundred source
  files.
- `src/cli/main.c` (the core's launcher, not compiled by a sibling)
  points a hook of `gbcli.c` at the table. `--describe` then reports
  the tool's `build_hash`. A sibling that compiles `gbcli.c` with a
  launcher of its own (gabbro-passive) leaves the hook unset, links
  nothing new, and its tools report no `build_hash`.
- The table's object is built beside the cli's own objects
  (`build-make/src/cli/tool_hashes.o`), so a program that links the
  core's cli objects with tools of its own, as
  `docs/guide/writing-a-tool.md` shows, takes the table with `main.o`,
  which names it. Its own tools are not in the table, so they report no
  `build_hash` and are keyed by their binary's digest.

Each tool's hash is SHA-256, cut to 128 bits as hex, over this text,
one line each:

```text
gabbro.toolhash/1
config <sha256 of the configuration file>
<path> <sha256 of the file>        one per file, sorted by path
tool <name>
```

with every path relative to the root. The tool's own files appear by
path, so no two tools share a hash. The paths are relative and the
build folder is not hashed, so two checkouts of one tree in two
directories, built with one compiler and flags, give the same hashes
(the binary differs, the identity does not).

## 4. How the engine uses it

`describe()` reads `build_hash` into `ToolInfo.build_hash`. A tool's
identity, in order:

1. a digest supplied outright (`ToolInfo.binary_hash`, which tests
   and hand-built tools use): as today;
2. `build-<build_hash>` when the tool reports one;
3. the binary's digest, as today, when it does not: a sibling's tool,
   a third party's, an older `gb`, a stub. The fallback is never to
   nothing: a binary that is there is always hashed.

A tool that runs the python package (`PYTHON_SEAM`) keeps its suffix,
`<identity>+py-<package digest>`, so an edit to the package moves it
whichever identity comes first.

`tool_hash` in the sidecar is that identity. The prefix tells a
reader which kind it is: `build-` for a build hash, bare hex for a
binary's digest, `py-` for a python action.

The key's meaning changes, so `ENGINE_VERSION` goes from 2 to 3 and
every record made before misses once.

## 5. What does not change

- The tool's name and version (`tool_id`) are still in the key.
- A python action's identity (the code walk) is unchanged.
- The python seam's package digest is unchanged.
- `gb repro` compares `tool_id` and `tool_hash` as before; its note on
  a moved `tool_hash` says the tool's build changed (its source, the
  compiler or the flags) when the hash is a build hash, and that the
  binary changed when it is a binary's digest.

## 6. What it does not catch

- A shared or system library `gb` loads at run time (libc, libm, the
  OpenMP runtime) is not hashed, as it was not before: the binary's
  digest did not see it either.
- A file outside the hashed folders that a tool reaches by an
  include path of its own (none does today; `scripts/check_build_lists.py`
  and review keep tools to their folder and the shared code).
- An edit made to a source file after `gb` was built and before the
  flow runs: the hash describes the build, and the build describes
  what was compiled. Rebuild after editing, as before.
- An edit in the same second as the last build, under make 3.81
  (macOS's), which compares file times in whole seconds: make then
  leaves the edited file's object and `gb` as they were, as it always
  has for every object of the tree. The hash stays true to the `gb`
  that runs, since the table is part of the same link: the Makefile
  compiles the table in the link's own recipe, so every link takes
  the table as it is, and the cmake build removes the table's object
  and `gb` whenever the table changes (`toolhash -d`), so its next
  step makes both again. A table compiled by a rule of its own was
  once taken to be current in that second, and `gb` linked new code
  with the old hashes (the first ci run of the change, on macOS).

## 7. Tests

`tests/flow/test_tool_hash.py` (`make flowtoolhash`, in `make check`)
builds the tools from a scratch copy of the tree and holds:

1. every tool of the core reports a `build_hash`, and no two are the
   same;
2. an edit to one tool's `main.c` moves its hash and no other;
3. an edit to a shared file (`src/libgb`, `src/cli`) moves every
   hash; so does another flag;
4. a rebuild with no change keeps every hash;
5. a finished flow with one task per tool reruns only the task of the
   edited tool (and what is downstream of it);
6. a python-backed tool's identity moves with an edit to its module;
7. a tool that reports no `build_hash` is keyed by its binary's
   digest, never by nothing.
