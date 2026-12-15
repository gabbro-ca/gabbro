# Pet peeves: what the reference does, what we do instead

Updated 2026-12-13 23:41 MST

Twenty years of "why does it do that", one line each, so none is lost
and each becomes a line in `m8r-differences.md` when it lands. Add
freely; the status column is the only thing that needs to be true.
The reference's behaviour is recorded as observed from its installed
binaries, never from its source (`CLEANROOM.md`).

| # | the reference | gabbro | status |
|---|---|---|---|
| 1 | a named output's binary gets an invented name (`sfwindow349tgiuj5g`) under `DATAPATH`, and every pipe stage leaves one behind; nothing removes them | pipes pack; a named output's binary is `<name>@` at a mirror of the header's own path under `GB_DATAPATH`; `gb orphans` finds what is stale | built, ADR 0013 |
| 2 | `DATAPATH` is shared by every tool that knows the format | `GB_DATAPATH` is ours alone; `DATAPATH` is never read | built |
| 3 | a self-contained file needs `datapath=stdin` | `pack=y` on every tool, `pack=True` in python, `f.pack` in a flow | built |
| 4 | `sfnoise` without `seed=` seeds from the clock; two runs differ | no `seed=` means seed 0, every run; stated in `--help` | built |
| 5 | a header written on scratch is silently at the mercy of the purge | writing a header under `GB_DATAPATH` prints a loud caution | built |
| 6 | an unparseable number is quietly a default | `n1=10.5`, `n1=abc`, an out-of-range `n1` are refused at parse time, naming the value | built |
| 7 | `tool in.rsf in.rsf` overwrites the input | refused before anything opens, by the tools and by the flow engine | built |
| 8 | `n1 = 10` with spaces is three arguments, one of them a file | "'n1' is a parameter, not a file: write n1=value, no spaces" | built |
| 9 | a typo in a parameter name is bound and ignored | refused with the nearest name | built (phase 2) |
| 10 | the header's history line carries a clock, host, and cwd, so identical commands write different bytes | `# tool version params < inputs`, no clock | built (ADR 0006) |
| 11 | binaries placed by the environment are impossible to find again | `gbin` shows `in=`, `gb orphans` walks the root, `gb lineage` draws the ancestry | built |
| 12 | `SConstruct` is the only way to a reproducible flow | `flow.py` with `build(f)`, `gb plan / why / run` | built (ADR 0010) |
| 13 | a math expression naming an unbound variable reads stdin | "'y' is not the input, a coordinate, or pi; bind it with y=file.rsf" | built |
| 14 | a zero-length axis can be written | refused by the C tools and by `rsf.create` | built |
| 15 | two runs on one flow at once race on the cache | refused: `gb run` and `gb clean` take `.gabbro/run.lock` (host, pid, time, command) and a second one names the first; a dead holder on this host is taken over, one on another host is honoured until the file is removed by hand | built |
| 16 | `n1=1e2` for an integer | refused by design: an int parameter takes digits only, never `1e2` or `100.0`; a float parameter takes `10` or `1e-3` and the header gets `0.001` | built |
| 17 | `%g` writes a UTM origin as `5.12346e+05` and a fine interval as `1e-07`, six digits and an exponent, and the digits are gone | every numeric token is written positionally with every digit that round-trips it, and `gbin`, `gbattr`, `gbdisfil` display the same way; exponent form is read from anyone and written by no one | built (ADR 0006 amended) |
| 18 | a second `gb run --executor slurm` while the first batch is still queued resubmits every task | the submitter should consult the queue state `gb status` already reads and skip a task whose job is pending or running; the lock of 15 covers only the submission window | addressed 2026-09-26: ADR 0011's amendment "the plan is read against the queue too" |
| 19 | the reference's own history line (`sfspike n1=... : user@host date`) is not a `# ` line, so a gabbro write drops it; the file's pre-gabbro provenance is gone after the first tool | carry it forward as prose, verbatim, ahead of our own lines? maybe later; ask users whether they want it before building it | later |
| 20 | an origin derived in double arithmetic carries the arithmetic's noise (`o1=0.12000000000000001` after `pad`), which six-digit `%g` used to hide | a derived axis value is snapped to 15 significant digits before it is stored; typed values are never touched | built |
| 21 | the reference's manual is one searchable PDF a user can keep; ours is scattered pages | `make manual` (`scripts/build_manual.py`): the guides, the generated tool pages, the universal options, and the specs as one pdf with a toc and an index of every tool and parameter, stamped with the commit it came from | built |
| 22 | a tool invoked so that it changes nothing (a gain of nothing, a taper of no samples, a clip with no bound) quietly copies input to output, and a flow full of them looks like finished work | a call that changes nothing is refused by name: `gain` with every default, `taper` with no `len=`, `clip` with no bound, `threshold value=0`, `filter` with a constant response, `pwsmooth rect=1` | built (phase 5) |
| 23 | a physics parameter left out quietly becomes a built-in number (a mute line, a scan range), and the output looks plausible without anyone having chosen it | the physics must be named or the tool refuses: `mutter` wants a line, `nmo`/`inmo` a velocity, `velan` its `v0=`/`dv=`/`nv=`, `deco` its `nf=`, `pwd`/`pwsmooth` a slope | built (phase 5) |
| 24 | a frequency past the Nyquist of the sampling is quietly folded back into the band, and the aliased wavelet or filter looks like a real one | refused before anything is written: `wavelet` (`freq=`, ormsby corners), `bandpass` corners, `filter` breakpoints all must sit inside the axis's Nyquist | built (phase 5) |
| 25 | two files that disagree about their axes are combined by sample index and the disagreement is ignored | a companion file must match the axes exactly or the tool refuses: `convolve`'s filter grid, `correlate`'s interval, `nmo`/`inmo`'s `vel=`, `pwd`/`pwsmooth`'s `dip=`; nothing is silently resampled | built (phase 5) |
| 26 | comma lists of unequal length are quietly harmonized by repeating the last entry, which for paired lists silently changes the meaning | the repeat convention stays where a list is one family (`spike`, `add`), but paired lists must match: `filter`'s `f=` and `a=` are refused when their counts differ, naming both counts | built (phase 5) |
| 27 | impossible physics comes out plausible-looking: a velocity profile with no valid Dix inverse, a moveout that crosses itself | refused by name of the place: `dix` names the trace and sample of a negative squared interval velocity, `inmo` the offset and the time at which a moveout turns back past its minimum; neither clamps into something that merely looks right. Amended 2026-12-06 13:45 MST (issue #259): `inmo` no longer refuses the fold that a velocity rising from zero time makes at the start of the map; it zeroes the samples before the turn and counts them on stderr. Changed 2026-12-13 21:45 MST (issue #440, ruled by the maintainer 2026-12-13): `inmo` no longer refuses a map that turns back past its minimum either, as a velocity in blocks makes it at each upward jump; it zeroes each band of samples whose moveout times deeper samples reach again, inverts the rest, and counts the bands on a second line on stderr. Changed 2026-12-13 23:41 MST (issue #440, decided on the maintainer's rules 2026-12-13): `nmo`, which takes such a velocity and writes the input times of each band twice, counts them on one line on stderr; its output does not change | built (phase 5) |
