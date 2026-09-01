# Phase 4 workstation handover (temporary)

**Consumed 2026-09-01.** Everything sect. 2 asks for is done and
recorded in `docs/phase-4-slurm-handover.md` sect. 0, which is the
prompt for the next cluster session. This file stays only until the
phase 4 packet commit deletes it.

**This file is a machine handover, not project documentation.** It
exists so a Claude Code session on the workstation can pick phase 4
back up after the SLURM-machine session (2026-09-01) pushed the
cluster half. Delete it in the same commit that closes the phase 4
packet. The prompt for the new session: read this file, then
`docs/phase-4-slurm-handover.md` sect. 2.1 and 2.2 (that machine's
progress record and the items future steps must not lose), then
`docs/phase-4-handoff.md` sect. 4 (still binding). The user's
global CLAUDE.md lives on the workstation and applies as usual.

## 1. What the SLURM machine landed (all pushed, ci green unverified)

At `9d23932`, in order:

- `4b5517d` Resources and cpu-weighted pool admission.
- `903a2b2` SlurmSubmitExecutor: submit-and-exit, workers never
  open the shared cache.db, atomic pending records absorbed
  driving-side (ADR 0011).
- `a5105c3` u64 device/inode overflow fix (found by the first real
  cluster run on Lustre scratch).
- `db3cb92`, `edf2eee` boxy edge drawing: adjacent-layer
  connectors, then margin lanes for layer-skipping edges.
- `9f67e94` docs: ADR 0008's 2 kLOC line ruled soft; handover notes.
- `16fa7dc` f.map, f.fetch + --trust-inputs (one shared trust set),
  SlurmArrayExecutor (manifests, chunking at 1000, --throttle,
  dense renumbering on resume, whole-array afterok).
- `d01324f` the 2,000-task criterion run record: 2041 tasks as 4
  sbatch submissions on geop, the 2000-element map as exactly 2,
  mid-run absorption with no driver alive, final replan 0 of 2041,
  stack mean exact.
- `9d23932` the ci `slurm` job: the runner becomes a one-node
  slurm-wlm cluster (ruled docker-free by the maintainer) and runs
  `tests/flow/test_slurm_real.py`, which also passed on geop and
  was mutation-verified against the real queue.

Suite counts now: flowcli 104, flowpipe 28, flowmap 14, flowres 19,
flowslurm 54, realtool 25, adversarial 14, scenarios 28 (serial and
--jobs 2), tools_smoke 293. The flow package is 2316 lines; ADR
0008's rescope line is soft per its 2026-09-01 amendment.

## 2. First moves on the workstation

1. `git pull`. Note both machines pushed to main today; if the
   SLURM session is still active, pull before every work block.
   The HISTORY.md post-commit hook fights `git pull --rebase`
   (it dirties the tree mid-pick); prefer merging or stash the
   pending HISTORY line around the pull.
2. **Verify ci for the day's pushes** (`gh run list`, then
   `gh run watch` or per-run `gh run view --log-failed`), the
   run for `9d23932` above all: its new job "real slurm end to
   end" has never executed, because the SLURM machine has no gh
   and cannot run ubuntu's apt/systemctl steps. If the slurm
   install step fails it is runner packaging, fix in the ci yaml
   (slurm.conf is generated from `slurmd -C` in the job); if the
   test step fails, the log ends with the failing checks and the
   daemon logs are dumped by the step after.
3. **Run the workstation-only battery** against the new tree:
   `make asan` (no ASAN runtime existed on the cluster machine),
   `make crosscheck CORPUS=~/dispersion_picker`, `make corpus
   CORPUS=~/dispersion_picker`, and `scripts/parity_in.py`. The
   engine changes should not touch gbin parity, which is exactly
   why they get run.
4. `make test WERROR=1` and the local flow suites for a clean
   sanity pass on that machine's toolchain.

## 3. What remains of phase 4, and where it wants to run

- **Ladder item 4, `SrunExecutor`** and **item 5, `gb status`,
  `gb cancel`, sacct scraping into prov sidecars, `gb resources
  suggest`, with `f.result`**: these need a real queue to develop
  against, so they belong on the SLURM machine (geop, account
  2506251314 for tests). The workstation's part is review and ci.
- **`--cas`** (PLAN sect. 6.4): phase 4 scope, not critical path.
- **The phase 4 review packet** (shape of
  `docs/phase-3-review.md`): written when the ladder is done; the
  criterion evidence for the 2,000-task run and the docker-free
  ci substitution are already recorded in the slurm handover for
  it, and both temporary handover files die with the packet.
- The sect. 2.2 obligations in the slurm handover bind items 4
  and 5 too: multi-output tasks stay noted (no silent
  single-output assumptions), high fan-in is the norm.
