# Flow engine perturbation suite

Updated 2026-12-19 08:34 MST

The Phase 3 exit criterion from `PLAN.md` sect. 8, written as an
executable specification **before** the engine it judges. The engine is
built against this, not the other way round, because the invariant at
stake is release-blocking and retrofitting tests to code tends to
produce tests that agree with the code.

```
python3 tests/flow/run_scenarios.py                          # the engine
python3 tests/flow/run_scenarios.py --jobs 2                 # the same, pooled
python3 tests/flow/run_scenarios.py --engine mutant-never    # prove it can fail
python3 tests/flow/run_scenarios.py --engine bespoke-spike   # the old spike
python3 tests/flow/run_adversarial.py                        # the hostile cases
python3 tests/flow/run_adversarial.py --engine mutant-never  # prove those can fail
python3 tests/flow/run_adversarial.py --only a15b            # one of them, by id
python3 tests/flow/bench.py                                  # the timing budget
python3 tests/flow/test_real_tool.py --build build-make      # engine drives real tools
python3 tests/flow/test_cli.py       --build build-make      # the verbs through gb
python3 tests/flow/test_pipeline.py  --build build-make      # the pipeline DSL
python3 tests/flow/test_recovery.py  --build build-make      # gb orphans, gb lineage
python3 tests/flow/test_remote.py    --build build-make      # a task on another host
```

Stdlib only. No pytest, no engine import at the top level, so it runs
on a machine with nothing installed. The suites are runners, not
pytest tests: `pytest tests/flow` collects nothing by design, and the
`conftest.py` here says so (one skipped module) rather than reporting
an empty green run; `make check` runs every suite the project gates
on, the flow suites through `make scenarios` to `make flowbench`.
Every runner in this folder but `bench.py`, `test_resources.py`,
`test_slurm.py` and `test_remote.py` takes `--workdir`, a directory
the run keeps. Without it each makes a fresh directory under the temp
root (`TMPDIR`), as `bench.py` and `test_remote.py` always do, and
removes it when the suite passes; when a check fails, the run leaves
it for inspection and names it.
`test_resources.py` and `test_slurm.py` make theirs the same way but
remove it when they end, passed or failed. The directory the tools
write their binaries to (`GB_DATAPATH`), where a suite makes one, is
made under the temp root and goes the same way, so a passing run
leaves nothing there. A run of `test_pipeline.py`, `test_recovery.py`,
`test_repro.py` or `test_slurm_real.py` given `--workdir` keeps it
too, since outputs in the work directory read their binaries from it,
and names it; `test_cli.py` and `test_real_tool.py` write their
outputs' data into the work directory, so with `--workdir` theirs goes
the same way as without (issue #207, 2026-12-02 23:12 MST; amended
2026-12-03 00:58 MST and 2026-12-03 03:05 MST).

## Layout

| file | what it is |
|---|---|
| `spec.py` | the vocabulary: what a flow is, the reference flow, defaults, the env allowlist |
| `scenarios.py` | the perturbations and their expected rebuild sets |
| `adapters.py` | the interface an engine must satisfy, plus adapters |
| `run_scenarios.py` | the runner |
| `adversarial.py` | the hostile perturbations, engine-direct (see below) |
| `run_adversarial.py` | its runner |
| `test_real_tool.py` | the engine driving the built binaries, end to end |
| `test_cli.py` | `gb plan / why / run / clean` through the built launcher |
| `test_pipeline.py` | the pipeline DSL (PLAN sect. 6.3) at the engine level |
| `test_recovery.py` | `gb orphans` and `gb lineage` through the built launcher (ADR 0013) |
| `test_repro.py` | `gb repro` through the built launcher: a rerun in a scratch tree, held to the sidecars (ADR 0021) |
| `test_remote.py` | a task on another host (ADR 0081) against a stand-in for ssh and the real rsync: inputs out, outputs back, the key a run here would take, failures, refusals, `gb status`, `gb cancel` and a driver killed outright; with `--build`, tools and a pipeline on a host with and without them |
| `bench.py` | the planning-time budgets, printed and asserted |

Nothing in `spec.py` or `scenarios.py` imports an engine. The same
suite can judge the bespoke core, the doit-backed alternative in
`spikes/flow_doit/`, or whatever supersedes either.

## Outcomes

**pass** the exact expected rebuild set came back. Exact, not "at
least": rebuilding too much is a performance defect and is reported as
a failure.

**FAIL** the wrong set. A failure that *under*-rebuilds is marked
**CRITICAL**, because that is stale output surviving a run, which
`PLAN.md` sect. 10 calls the defect that destroys the project's reason
to exist.

**gap** the engine cannot express the perturbation at all. Reported
separately because "cannot answer" and "answered wrongly" are different
findings. The gap list is the work remaining.

## The suite must be able to fail

Two deliberately broken engines are included, and running them is part
of trusting the result:

| engine | behaviour | expected |
|---|---|---|
| `flow` | the engine | 28 pass, 0 fail, 0 gaps |
| `mutant-never` | always reports up to date | 21 fail, most CRITICAL |
| `mutant-always` | always rebuilds everything | fails every zero-rebuild scenario |
| `bespoke-spike` | the throwaway spike | 21 pass, 1 fail, 3 gaps |

The mutants wrap the **real** engine, so what they prove is that the
suite can fail against the thing being shipped, not against a stand-in.

`mutant-never` is the fatal defect in its purest form. If a change ever
makes it pass, the suite has stopped testing anything.

This exists because a parity check earlier in this project counted two
empty outputs as agreement and reported a clean result for weeks' worth
of confidence it had not earned. A test that cannot fail is worse than
no test, because it is believed.

## Twenty-eight, not twenty

`PLAN.md` asks for twenty. There are twenty-eight, because the seven
categories it names (param change, input touch, input content change,
tool rebuild, env change, output deleted, output corrupted) leave gaps
between them where caching bugs actually live. The extras:

- **03** input rewritten with identical bytes, so a new inode and mtime
  but no content change.
- **06** input changed with size *and* mtime preserved. A stat-tiered
  cache is designed to miss this; the contract is that `verify=hash`
  must not. This documents the limit of the guarantee rather than
  pretending there isn't one.
- **12** a parameter stated explicitly at its own default value. PLAN
  sect. 6.4 requires this to hash identically to omitting it.
- **23** the ABA case: change a parameter, run, change it back. The
  cache holds an entry for the original key whose output exists, but
  the bytes on disk are from the second run. An engine trusting the key
  alone reports up to date and leaves the wrong file there forever.
- **24** cache deleted. Losing the cache may cost time; it may never
  cost correctness.
- **26 to 28** the criterion also says `why` must explain each. An
  explanation that says "the key did not match" is true and useless, so
  these require the specific cause to appear, and require the chain to
  be walked back to a cause four stages upstream.

## The adversarial suite

The exit criterion says zero false-negative rebuilds is
release-blocking and says to test it adversarially. The 28 scenarios
above check the polite failure modes; `adversarial.py` attacks the way
an unlucky filesystem or a hostile user would:

- **a01 to a05** rsf header/binary semantics: a binary
  edited behind an unchanged header, the same with size and mtime_ns
  preserved, an intermediate binary corrupted, a final binary
  deleted, an input binary missing. When first run, five of these
  were CRITICAL failures: the engine hashed only the file a task
  names, and an rsf file is two files. The fix is
  `Cache.file_digest()`, which resolves the `in=` binding and folds
  the binary into every input and output digest.
- **a06** a same-size swap with the mtime set into the past, which
  catches an engine comparing mtimes by ordering instead of equality.
- **a07** the tool binary replaced in place, size and mtime preserved,
  version string untouched. Same contract as scenario 06:
  `verify=hash` must catch what the stat tier is designed to miss.
- **a08, a09** the cache database corrupted, and deleted mid-run.
  Losing the cache may cost time; it may never cost correctness and it
  may never be fatal. When first run, a08 crashed the engine; the
  cache now moves a corrupt db aside and starts empty, which is a full
  rebuild.
- **a10 to a13** what makes a file a header (2026-08-31). **a10**
  text that binds `in=` but no axis is not a header: editing the file
  it merely mentions rebuilds nothing, and editing the text itself
  rebuilds. **a11** a header without `esize` and **a12** one without
  `data_format` are still headers, so a binary edit behind either
  rebuilds. **a13** a binary truncated behind an intact header
  rebuilds; classification tightens on structure only, never on the
  binary's state (the phase 3 gate's size-equality ruling).
- **a14** a renamed target (2026-08-31, found by the phase 4
  orphan-clean test): the new name does not exist, so the plan must
  not answer up to date, and the run builds it. The recorded result
  must be for this task's output, not merely for its key.
- **a15 to a18** the four holes the external review of 2026-09-25
  found in the key (`docs/design/critic-review-2026-09-25.md`, sect.
  2.1 to 2.4), each CRITICAL against the engine as it stood: the tool
  binary rebuilt while its task runs (the key was taken after the
  run); an action's source edited (a callable had no identity); a
  trusted input replaced and `verify=hash` asked (trust beat the
  escape hatch); a binary swapped behind a header over 64 KB (the
  engine's cap was a sixteenth of the library's). The key is now
  taken before the run and recorded as taken, a callable is keyed by
  its source and what it reaches in the flow's own code, `verify=hash`
  beats trust, and the cap is `GB_HDR_MAX`. The internal review of
  2026-09-26 (1.10) found three of the four passing against a broken
  variant of their fix: a18's header now sits one line under
  `GB_HDR_MAX` (a constant of its own, not the engine's), **a15b**
  has the tool binary written by a separate process while the task
  runs with nothing memoized before it, so a key recomputed after
  the run is seen, and **a16b** edits a helper the action reaches
  and not the action. `tests/reviews/2026-09-26/engine/e20` runs
  the broken variants and must find every one caught.
- **a16c** a helper in a sibling directory, outside the flow
  file's own tree, the way two flows share code (internal review
  2026-09-26, E8): the identity walk follows any file that is not
  the environment (an installed package, the standard library,
  gabbro), so editing the shared helper rebuilds the output.
- **a19 to a28** the blind spots of the identity walk the internal
  review of 2026-09-26 found (sect. 1.1 and 1.2), each a two-version
  flow loaded through `cli.load_flow` the way `gb` loads one: a
  dispatch table of functions (keyed by address before, a rebuild
  per process), set constants and a set-valued parameter (keyed by
  hash seed), a callable instance and a bound method (their state
  and the methods they reach), a constant read through a module
  attribute, an ndarray, a dataclass and a set constant, a
  decorator body under `functools.wraps`, function defaults, an
  action's parameters through the same encoder (a 2000-element
  array with one element changed, a dict with mixed keys, an
  object-valued parameter), and a parameter that cannot be folded,
  which is refused at plan time with a sentence naming it. One
  encoder, `keys.canonical`, folds every value the key sees, and
  the walk follows code found inside a value.
- **a29** an edge matched by the file, not its spelling (external
  review 2026-09-25, 2.5): the producer names `work/b.rsf`, the
  consumer `work/./b.rsf`; the consumer rebuilds with its producer,
  `why` walks to it, and a pooled run reads a finished output.
- **a30** `f.map` over inputs with a duplicate (external review
  2026-09-25, 2.6): two elements with one computation and two
  outputs. The output path is a key component (`engine_version` 2),
  so the two have two records, an edit to the shared raw file
  rebuilds both and the stack, and the run after it leaves nothing.
- **a31 to a33** code an action reaches without naming it in a
  global (outside review 2026-10-08, recorded in ADR 0008): an
  import in the action's own body, a submodule reached as an
  attribute (`kit.tools.shift()`), and a helper picked by name with
  `getattr`, whose module is taken whole. Editing the helper, or a
  constant it reads, rebuilds the output.
- **a34, a35** what the reader reads (review 2026-10-10, P1 and P2):
  a header whose unit is not ASCII (the micro sign in utf-8 or
  latin-1) is a header, so a binary edit behind it rebuilds; a
  history line that opens with prose and carries `in=` binds
  nothing, so editing the decoy rebuilds nothing and editing the real
  binary rebuilds everything.
- **a36** one function over two arrays (outside review 2026-12-01,
  issue #163): two tasks, each a partial over a 2000-element array of
  its own, then one array changed in place. The memo of an action's
  identity was keyed by `repr()`, which numpy shortens past 1000
  elements, so the second task took the first's identity. Now an
  edit to either array rebuilds that array's task alone, and its
  output holds the new value.
- **a37** a header with an axis and `in=` and neither `esize` nor
  `data_format` (outside review 2026-12-01, issue #164): both readers
  read it as `native_float`, so the key follows its binary.
- **a38 to a40** rewrites in the second of a whole-second time
  (issue #221, recorded in ADR 0008), simulated on any filesystem by
  giving a file the whole second the clock is in, as HFS+ or BeeGFS
  would. **a38** a raw binary rewritten in place at its own size in
  the second it was fingerprinted, nothing put back: both tasks
  rebuild, from the bytes on disk. **a39** the same with `b.rsf`
  deleted, so its task rebuilds anyway: the run keys it, and its
  sidecar records it, by the raw binary on disk. **a40** the output
  side: an output whose digest was taken as it was written
  (`Cache.remember`) and then rewritten in that second rebuilds.
  Unlike a02 and a07, the stat tier's stated blind spot, nothing is
  put back here, and a fingerprint is kept with a whole-second time
  only once the clock is two seconds past it (`PLAN.md` sect. 6.4,
  amended 2026-12-04).
- **a41 to a44** an action's code and the text of its file (issues
  #333 and #338, recorded in ADR 0008): a flow driven through the
  API from one python session, then the same flow loaded as `gb`
  loads it. **a41** a16 where file times are whole seconds: the
  action's file rewritten at its own size in the second of its last
  write, both writes given the whole second the clock is in, which
  python's `linecache` cannot tell from the file it read; the walk
  reads the file itself, so the task rebuilds, and its run is
  recorded. **a42** a module rewritten at its own size within one
  second and loaded again with `importlib.reload`, which keeps the
  old code from the bytecode cache: the engine holds the text it
  keys against the code object that runs, runs such a task at every
  plan and records nothing for it, no sidecar either, so the flow
  loaded afterwards from the text rebuilds and leaves the new code's
  output. **a42b** the same where times are whole seconds, the two
  at once. **a43** the file edited and the function kept, the same
  record with no bytecode cache. **a44** the other side: code that
  is its text (a decorated function, a callable instance, a bound
  method, a partial, a lambda sharing its line; imported through the
  bytecode cache, run by `runpy`, compiled with a `__future__`
  feature of its caller's; run until python has specialized it) is
  recorded by its run.
- **a45 to a48** a statement python ran once as its module loaded
  (issue #424, recorded in ADR 0008): a session that keeps what it
  loaded, then the same flow loaded as `gb` loads it. **a45** a class
  attribute the action reads, edited; **a46** a module-level value
  read through `getattr`, in a module the walk takes whole, edited.
  In both the session keys the value it holds beside the new text,
  so its record is its own and `gb` rebuilds and leaves the new
  value's output. **a47** a class attribute the key cannot fold (a
  lock): not refused, the task runs at every plan with no record and
  no sidecar, and the plan names the value. **a48** the other side:
  what python and the standard library leave in a class's namespace
  and a module's (abc, enum, dataclass, NamedTuple, protocol,
  property, slots) is keyed alike in every process, and recorded.
- **a49, a50** a builtin name and a module of the environment (issue
  #552). **a49** an action that loads the builtins `str` and `max`
  beside a module under a site-packages directory whose
  `__getattr__` warns, as numpy 2 does on `np.str`: the walk asks
  a module of the environment for no builtin name, so the plan
  warns nothing, `gb why` still names the module's file, and the
  task runs and stays up to date. **a50** the other side: a module
  of the flow's own code is asked for every name, so its helper
  `max` is followed and editing it rebuilds.

Unlike `scenarios.py`, this suite imports the shipped engine directly:
the attacks aim at binary semantics and the sqlite file itself, which
the adapter surface has no vocabulary for. The mutation rule still
binds: `--engine mutant-never` must fail every scenario, and ci runs
that inversion.

## State

The engine passes 28 of 28, with no gaps. The four items that failed
against the throwaway spike were the four components its task key was
missing, and the engine has all five from its first commit:

| component | what it catches |
|---|---|
| `tool_identity` | a rebuilt binary, not just a bumped version string |
| `canonical_params` | declared defaults resolved, so stating one is the same as omitting it |
| `input_digests` | content, tiered through a stat fingerprint |
| `env_subset` | an allowlist, never the whole environment |
| `engine_version` | a blunt instrument for when the key's meaning changes |
| `output` | the path written, since 2026-09-26, so one computation with two outputs is two records |

Timing, from `bench.py`, against a budget of 100 ms and 2 s. The
binary-aware digests bought correctness with about a millisecond over
50 nodes; ci records the numbers of every run in its step summary.

| | measured | budget |
|---|---|---|
| 50-node flow, warm plan | 1.5 ms | 100 ms |
| 5000-node chain, plan | 2.2 ms | 2000 ms |
