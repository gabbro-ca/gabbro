# The CUDA toolchain: pinned to the 12.x line

**Status:** pinned 2026-09-14, when ADR 0015 made phase 7 GPU-first
and the toolkit install stopped being deferrable. This document
records which toolkit gabbro builds against, why the choice is not
free, and what has to be true before it changes.

## The decision

**gabbro's CUDA kernels are built with the 12.x toolkit line.**
Moving to 13.x is a decision to drop V100 as a target, not a
routine version bump, and is taken deliberately or not at all.

## Why, in one fact

CUDA 13 removed Maxwell, Pascal, and Volta. Turing (`sm_75`) is its
minimum supported architecture, so **a 13.x `nvcc` cannot emit
`sm_70` at all.** The multi-arch target set this project wants is
V100 `sm_70`, A100 `sm_80`, and H100 `sm_90` through fat binaries or
embedded PTX. One of those three is unreachable from 13.x.

12.9 is the last release of the 12.x line and already warns on the
way through:

    nvcc warning : Support for offline compilation for architectures
    prior to '<compute/sm/lto>_75' will be removed in a future release

So the pin has a shelf life measured in NVIDIA releases, not in
gabbro's convenience. The trigger for revisiting it is dropping V100
from the target set as an actual intent, and nothing else. A routine
"the box was tidied up and upgraded" is exactly the failure this
document exists to prevent.

## What is installed and measured

On `agirard-gpu` (ubuntu 24.04, Quadro RTX 4000, 8 GB, compute 7.5
Turing, driver 580.173.02), installed from NVIDIA's `ubuntu2404`
repo as `cuda-toolkit-12-9`, toolkit only, driver untouched:

| item | value |
|---|---|
| `nvcc` release | 12.9, V12.9.86 (built 2025-05-27) |
| install prefix | `/usr/local/cuda` |
| runtime library | `libcudart.so.12`, resolved by ldconfig from `/usr/local/cuda/targets/x86_64-linux/lib` |

Every target in the intended set compiles, verified rather than
assumed, 2026-09-14:

| arch | device | result |
|---|---|---|
| `sm_70` | V100 | compiles, with the deprecation warning above |
| `sm_75` | Quadro RTX 4000 (the local card) | compiles |
| `sm_80` | A100 | compiles |
| `sm_90` | H100 | compiles |

## Installing it elsewhere

**Never install the bare `cuda` metapackage.** It pulls
`cuda-drivers` and can replace a working driver. Always name the
versioned package:

    sudo apt install cuda-toolkit-12-9

Ubuntu's own `nvidia-cuda-toolkit` package is an alternative, but it
delivers CUDA 12.0 and puts `nvcc` in `/usr/bin` with no
`/usr/local/cuda` prefix, which breaks the runner path convention
below. Prefer NVIDIA's repo.

## The ci runner integration

CI cannot see `nvcc` unless `/usr/local/cuda/bin` is on the runner's
pinned `.path`. On `agirard-gpu` it now leads that file, ahead of
the dedicated ci venv:

    /usr/local/cuda/bin:/home/agirard/actions-runner/ci-venv/bin:...

Two rules apply when touching it, both learned the hard way and
recorded at length in that box's `README-runner-notes.md`:

- **Never run `./config.sh` or `./env.sh` to do it.** `env.sh` ends
  with `echo $PATH>.path` and `config.sh` calls it even for
  `--help`, so either silently overwrites the pinned path with the
  calling shell's. Edit the file directly.
- **Verify against the running process, not the file.**
  `runsvc.sh` reads `.path` only at service start, so a changed
  file is latent until the next restart and a clobbered one is
  latent until the next reboot:

        pid=$(pgrep -f Runner.Listener | head -1)
        tr '\0' '\n' < /proc/$pid/environ | grep ^PATH

## Open

- **No ci job compiles CUDA yet.** The pin is recorded ahead of the
  code, but the gate that would catch a broken toolchain lands with
  the first GPU kernel commit, per the build-the-gate-first rule.
  That gate should compile for all four architectures above, so a
  silent loss of `sm_70` fails ci rather than surfacing on the
  cluster.
- The 8 GB compute-7.5 card suits correlator development and the
  CPU/GPU agreement gate. It cannot produce a roofline number; that
  needs Wendian.
