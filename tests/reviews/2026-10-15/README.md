# The outside review of 2026-10-15: engine findings, one script each

Updated 2026-10-20 11:14 MDT

The hands-on review by Nicholas Dorogy of gabbro `a4ef5ca` and
gabbro-passive `f5bb07d` (2026-10-15) reported five must-fix and
twelve nice-to-have findings; `docs/design/reviews/2026-10-15-outside-review-response.md`
records what was done with each. The scripts here cover the engine
findings fixed in the core. Each takes the worktree root as its first
argument (default: the tree it sits in), exits 1 while its defect is
present and 0 once it is fixed, and prints one line of evidence.
`tests/reviews/run_closed.py` runs all three, so `make reviews` and
`make check` hold them.

| script | finding |
|---|---|
| `m02_add_duplicate_name.py` | M2: `Flow.add()` took a second task under a taken name and dropped one from the plan |
| `n06_slurm_verbs_unguarded.py` | N6: `gb status` and `gb cancel` without the slurm client tools ended in a traceback |
| `n07_unhashable_binary_dropped.py` | N7: a tool binary that could not be hashed left the task key without its identity |

The sibling's findings (M1, M3, M4, N11, N12) are held by checks in
gabbro-passive's own suites, which its ci runs; the documentation and
citation findings need no script.
