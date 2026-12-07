# The device story: gpu tools in the registry and the pool

Updated 2026-12-06 06:57 MST

**Status:** spec, written 2026-09-14 at phase 7 open, before any
kernel code exists, per the spec-before-code rule and the phase 7
handoff's step 1. **Implemented 2026-09-14, same day**: the
`[device]` table and its refusals in `scripts/codegen.py`, the
registry field and `--describe` object, `gbcli_device_select` with
its probe seam in `src/cli/gbcli.c`, the pool's gpu budget and
leases in `gabbro.flow` (`detect_gpus`, `LocalExecutor` and
`DispatchExecutor` capacity, `gb run --gpus`), and the gates
(`make device`, the select and describe checks in `test_cli`, the
budget, lease, and plan-time checks in `tests/flow/
test_resources.py`), all in ci. Gate 3, the cpu/gpu agreement run,
lands with the first device-capable tool, as sect. 3 says. It implements the maintainer's local-GPU
directive of 2026-09-13 (recorded in the handoff's standing
rulings): a GPU tool runs on any machine with a card through the
local pool, never assumes SLURM, and never falls back silently.

*Amended 2026-10-20 19:35 MDT: `LocalExecutor`, named above and in sect. 2, was
removed on 2026-10-20 (`a4d9285`, the outside review of 2026-10-15,
N8). The cli's `DispatchExecutor` (`python/gabbro/flow/cli.py`) is
the local pool and carries the gpu budget and leases sect. 2
describes; its capacity is `DispatchExecutor(flow, jobs=None,
gpus=None)` with the same meaning of `None`.*

*Amended 2026-12-06 06:57 MST: `DispatchExecutor` moved from the cli into
the engine on 2026-12-05 (issue #241, `6f1ab37a`); it is the public
`gabbro.flow.DispatchExecutor` (`python/gabbro/flow/proc.py`), with the
same capacity, and `gabbro.flow.cli` still names it.*

Two halves, both core changes that land before the first kernel:
what a device-capable tool declares in `tool.toml`, and how the
local pool admits gpu work.

## 1. The `tool.toml` declaration

A tool that has a CUDA backend declares it:

```toml
[device]
kinds = ["cpu", "cuda"]
```

Absent table means cpu-only, which is every one of the 56
existing tools; nothing changes for them, in codegen or output.
`kinds` must contain `"cpu"`: the cpu backend is not optional,
because it is the reference the agreement gate holds the kernel
to and the path every machine without a card runs. A `tool.toml`
declaring `kinds = ["cuda"]` alone is refused by codegen. Metal
never appears here unless a later ADR admits it.

Declaring the table generates one additional parameter on the
tool, in the tool's own parameter block, not in
`src/cli/universal.toml` (a cpu-only tool should refuse
`device=`, not accept-and-ignore it):

| param | type | default | meaning |
|---|---|---|---|
| `device` | string | `auto` | `auto`: use the gpu if one is usable, else cpu. `cuda`: require the gpu, refuse if unusable. `cpu`: force the cpu path. |

Semantics, in the order they are checked:

- **`device=cpu`** runs the cpu backend, silently. Forcing the
  fallback on purpose is not a fallback.
- **`device=cuda`** requires a usable device; if the build has no
  CUDA or no device is present, the tool refuses before any
  output exists, with the reason, exactly like any other refused
  parameter (the refuse-before-writing rule).
- **`device=auto`** (the default) probes at startup. If a usable
  device is found, the gpu path runs. Otherwise the cpu path
  runs, and the tool prints one line to stderr, once per run,
  before compute starts:

      gbxcorr: device=cpu (no cuda device found)
      gbxcorr: device=cpu (not a cuda build)

  Those are the only two reasons. A silent fallback is a bug, and
  the gate below tests the notice's presence, not just the
  fallback's correctness.

Multi-gpu tools own their own `ngpu=` parameter (`0` meaning all
visible devices); the device story owns selection of the backend,
not how many cards a kernel spreads over. The correlator's spec
states its `ngpu` behavior.

### `--describe` carries both the declaration and the build

`--describe` gains a `device` object with two fields, because the
flow engine needs to distinguish what the tool could do from what
this installed build can do:

```json
"device": {"kinds": ["cpu", "cuda"], "cuda_built": false}
```

`cuda_built` is stamped at build time (`GB_WITH_CUDA`). The
schema version bumps (`gabbro.tool/1` carries no `device` key;
its absence means cpu-only, so existing consumers are
unaffected). Plan-time use: a flow task whose params say
`device=cuda` on a build with `cuda_built: false` fails at plan
time, not at hour six.

### Where the backends live

One `tool.toml`, one tool, two backends: the pattern the hvsr
audit finding set (one core with two backends, never copy-paste
twins). For core tools the CUDA source sits beside the C source
in the tool's directory, compiled only under `GB_WITH_CUDA`. For
`gabbro-passive` tools the same layout holds in the sibling tree;
codegen (run from the core checkout per ADR 0014) treats the
table identically. The shared math that both backends call lives
in one file; the backends are dispatch and memory movement.
Anything else duplicates the eigensolver the way `Mhvsr.c` and
`Mhvsr_gpu.c` did, which is the defect the audit told us not to
reproduce.

## 2. The pool's gpu budget

`Resources` already carries `gpus` (the SLURM executors emit
`--gpus=` from it; nothing there changes). The gap is
`LocalExecutor`, whose admission is a cpu budget only.

The local pool gains a second budget, symmetric with the first:

- **Capacity.** `LocalExecutor(jobs=N, gpus=None)`: `None` means
  probe (count of visible CUDA devices, `0` when none, honoring a
  pre-set `CUDA_VISIBLE_DEVICES`); an integer overrides, and
  `gb run --gpus N` passes it through. Probing shells out
  (`nvidia-smi -L` line count); the flow engine links no CUDA.
- **Admission.** A task takes `Resources.cpus` of the cpu budget
  and `Resources.gpus` of the gpu budget; it runs when both fit.
  A task declaring `gpus` greater than capacity is refused at
  plan time with the capacity in the message, not queued forever.
- **Leases.** The pool leases concrete device indices and exports
  `CUDA_VISIBLE_DEVICES=<lease>` to the task's subprocess, so two
  concurrent gpu tasks never share a card by accident. Inside the
  subprocess the tool sees only its leased devices, which is why
  the tool-level `ngpu=0` (all visible) composes with the pool
  without either knowing the other's arithmetic.
- **The task key is untouched.** `CUDA_VISIBLE_DEVICES` joins
  `GB_DATAPATH` in the excluded set: it moves work, it cannot
  change bytes. `device=` is an ordinary parameter and is already
  in the key, which is correct: a cpu run and a gpu run of the
  same task are the same task only if their outputs agree, and
  the agreement gate is what makes that true; the spec'd
  tolerance is the contract. A flow that must distinguish them
  states `device=` explicitly.

`Resources.gpus` on a machine with no card: the task is refused
at plan time (capacity 0), with the one-line remedy in the
message (`device=cpu` drops the requirement). A gpu-capable tool
run with `device=auto` and `gpus=0` resources is fine: it is a
cpu task that happens to be able to do better elsewhere.

## 3. Verification, gate first

Per the build-the-gate-first rule these land in ci with, or
before, the first kernel commit:

1. **Fallback notice test** (runs everywhere, no card needed): a
   device-capable fixture tool run with `device=auto` on a
   cpu-only build prints exactly one notice line with the right
   reason; with `device=cpu` prints none; with `device=cuda`
   refuses before output exists.
2. **Admission tests** (no card needed, probe faked): budget
   arithmetic, lease disjointness under concurrency, plan-time
   refusal past capacity, `CUDA_VISIBLE_DEVICES` exported and
   excluded from the key.
3. **The agreement gate** (needs a card): cpu and cuda backends
   of every device-capable tool agree on fixtures to the
   tolerance its spec states. Runs on the gpu runner
   (`agirard-gpu`, CUDA 12.x per the toolchain pin) in ci, and on
   any workstation via the same make target, per the directive:
   the gate is runnable anywhere a card exists, the cluster is
   not in the loop.
4. **Codegen refusals**: `kinds` without `"cpu"`, `device` table
   with an unknown kind, a `device=` param declared by hand
   alongside the table.

## 4. What this does not decide

- The correlator's partitioning, `ngpu` semantics, and tolerance:
  its own spec, next.
- Roofline measurement: phase 7's exit states it per kernel
  class, measured on the correlator as built; nothing here.
- Metal, HIP, SYCL: out until an ADR says otherwise; `kinds` is
  the extension point and `cuda` is its only non-cpu value today.
- Whether `gabbro-passive` wheels ship prebuilt kernels
  (`pip install gabbro-passive[cuda]`): a packaging decision for
  the scaffold, PLAN sect. 7.2's pattern is the default.
