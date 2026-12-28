#!/usr/bin/env python3
# run_closed: the review scripts whose findings are closed, run as a gate.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
run_closed: the review scripts whose findings are closed, run as a gate.

The 2026-09-26 review left one script per finding under
tests/reviews/2026-09-26/, each exiting 1 while its defect is present
and 0 once it is fixed. Nothing ran them after the fixes landed, so
the bugs they found were regressions waiting to happen (the
2026-10-10 review, T11). This runner lists the scripts that pass on
the tree as it is, runs each one unchanged with the arguments its
own README gives it, and fails if any exits nonzero. `make reviews`
runs it; `make check` includes it. The outside review of 2026-10-15
adds one script per engine finding it closed, under
tests/reviews/2026-10-15/, run the same way. Each script runs with a
temp root of its own inside this run's, and what a script that passes
made is removed with it; a failing run leaves the run's folder and
names it (#207).

Left out, and why (the 2026-10-10 triage, on macOS 15 and the full
test venv):

    open findings, the script still exits 1
        numerics/n03_hvsr_stalta_blind.py, n04_xcorr_sym_coincident.py,
        n05_hvsr_dpss_leak.py, n06_hvsr_ko_edge.py,
        n09_xcorr_header_count_maxlag.py, n10_hvsr_lnstd_centre.py,
        n12_xcorr_rotate_coincident_azimuth.py  (sibling tools too)
        tools2/u03_nan_param_crash.py  (velan rect= near INT_MAX)
        tools2/u04_shape_overflow.py   (spike, math, pad: an overflowing
                                        shape is written, not refused)
    need the sibling repository, which the core's ci does not have
        boundary/c03_passive_gates_missing.py, c04_core_pin_is_movable.py
        numerics/f18_xcorr_lag_axis.py, f19_ellipticity_contract.py,
        f20_hvsr_flat_combine.py
    reversed by a later ruling
        boundary/f07_zarr_missing_chunk_silent.py  (a chunk never
                                        written reads as the fill
                                        value, as zarr has it;
                                        chunkstore-v1.md, 2026-12-23)
    need a package no extra installs
        numerics/n07_pickdisp_cycle_walk.py  (scipy)
    helpers, not findings
        tools1/common.py, mem_probe.py, omp_determinism.py, rsfw.py,
        sweep.py; tools2/codegen_scratch.py, contract_audit.py,
        scratch_tree.py, sweep.py

Three tools2 scripts drive the tools through GNU `timeout`, which
macOS does not ship; they are skipped out loud where it is absent
and run on every linux leg. One boundary script needs zarr, one
needs matplotlib, and one reads ci.yml with pyyaml; those skip out
loud, as the zarr and plot suites do, where the module is absent. The whole suite skips out loud without
numpy, as every other suite needing it does.

Two scripts need what macOS does not do and are skipped out loud
there: tools1/t10_whole_cube_memory.py sets RLIMIT_AS in a
preexec_fn, which macOS refuses, and tools2/u22_parity.py reads
${PIPESTATUS[-2]}, a negative index bash 3.2 lacks. Both ran green
on rocky 9 (gcc 11.5, bash 5.1, python 3.9) on 2026-11-30 before
they joined the list (issue 75), and run on every linux leg.

    tests/reviews/run_closed.py --build build-make [--only NAME]
'''
import argparse
import importlib.util
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

## one script. under the coverage build on a loaded runner e20 met a
## limit of 600 s twice (2026-12-06), which failed the coverage run for
## no fault of the tree, when it ran the whole adversarial suite for
## each of its five variants to read one scenario; it runs only that
## scenario now, in seconds (issue #445). a script that hangs is still
## stopped.
TIMEOUT = 1800          # [s] one script

## each closed script with the argument form its README gives it:
## 'root' and 'build' are --root DIR and --build DIR, 'pos' is the
## worktree root as the first positional argument (the engine
## scripts), and 'sh' runs the script with sh instead of python.
## needs names the optional python modules or commands a script
## cannot run without, or a thing of PROBE the machine must do; it is
## skipped out loud when one is absent.
ROOT_ONLY  = ('c02_docs_only_push_skips_codegen_check', 'c05_pip_into_runner_site', 'd01_cmake_install_no_links',
              'd04_cla_drafted_claim', 'd05_parity_marker_claim',
              'f10_su_endian_tie_list', 'f15_py_regex_quadratic',
              'g01_no_m8r_blind_spots', 'g02_provenance_second_line',
              'g03_third_party_notice_substring', 'g04_check_docs_gbps',
              'g05_stamp_purpose_truncation', 'p03_version_sources_agree')
BUILD_ONLY = ('crosscheck_hostile', 'f01_ibm_default_lossy', 'f02_hdr_clobbers_cube',
              'f03_su_dt_silent_zero', 'f04_o1_submillisecond_lost',
              'f05_d1_nonpositive_unreadable', 'f06_endian_notice_absent',
              'f11_py_size_guard_one_sided', 'f12_nul_in_header',
              'f13_py_splitlines', 'f14_header_cap', 'f16_ascii_short_body',
              'f17_gbin_json_latin1', 'f18_symlink_unknown_tool',
              'f19_no_double_dash_terminator')
ENGINE     = ('e01_container_repr_address', 'e02_set_constant_hash_order',
              'e03_callable_instance_and_bound_method', 'e04_module_attr_constant',
              'e05_nonplain_constants', 'e06_wraps_decorator_body',
              'e07_defaults_not_hashed', 'e08_helper_outside_tree',
              'e09_source_edited_after_load', 'e10_param_numpy_abbreviated',
              'e11_param_mixed_dict_keys_crash', 'e12_param_object_repr',
              'e13_trusted_input_sbatch_key_disagrees',
              'e14_orphans_moved_header_removed', 'e15_orphans_in_value_parsing',
              'e16_same_output_two_tasks', 'e17_why_task_name_with_space',
              'e18_lock_dead_takeover_race', 'e19_plan_writes_files',
              'e21_worker_keys_before_run', 'e22_worker_killed_mid_write',
              'e25_worker_reglobs_fetch', 'e28_pool_failure_marks_downstream')
NUMERICS   = ('f01_taper_window', 'f02_bandpass_filter_tone', 'f03_detrend_polynomial',
              'f04_agc_step', 'f05_smooth_triangle', 'f06_deburst_eventmask_event',
              'f07_winselect_stalta_hand', 'f08_moveout_hyperbola', 'f09_slant_line',
              'f10_psd_tone_parseval', 'f11_dispersion_ricker', 'f12_beamsteer_ricker',
              'f13_fft_edges', 'f14_convolve_correlate_short',
              'f15_envelope_dc_nyquist', 'f16_deco_whitening', 'f17_pwd_dip_plane',
              'f21_resamp_stretch', 'f22_raytomo_geometry', 'f23_gain_mutter_dix',
              'n01_histogram_nan', 'n02_quantile_nan', 'n08_pickdisp_zero_distance',
              'n11_stack_dead_traces_rms', 'n13_dispersion_dead_traces')
TOOLS1     = ('t01_histogram_nan', 't02_inmo_o1_nan', 't03_rect_overflow', 't04_pct_nan',
              't05_secondary_output_clobber', 't06_attr_percent_g',
              't07_partial_output', 't08_in_negative_shape', 't09_header_cap',
              't11_toml_parity')
TOOLS2     = ('u05_window_zero_axis', 'u06_stack_zero_axis', 'u07_window_minmax_d0',
              'u09_partial_output_left', 'u10_short_pipe_members', 'u11_esize_raw_copy',
              'u13_python_grammar', 'u14_exponent_messages', 'u18_example_gate',
              'u20_python_stamp_pack', 'u21_cli_grammar_gaps')
TOOLS2_ROOT = ('u12_python_header_quadratic', 'u15_codegen_reserved',
               'u16_codegen_param_names', 'u17_docs_table_pipe', 'u19_wrapper_types')
TOOLS2_TIMEOUT = ('u01_nan_axis_crash', 'u02_zero_axis_sigfpe', 'u08_smooth_rect_hang')

CLOSED_0926 = (
    [(f'boundary/{s}.py', 'root', ()) for s in ROOT_ONLY]
    + [(f'boundary/{s}.py', 'build', ()) for s in BUILD_ONLY]
    + [('boundary/c01_mutant_step_any_failure.py',   'root',  ('yaml',)),
       ('boundary/f08_zarr_foreign_traceback.py',    'build', ('zarr',)),
       ('boundary/f09_plot_nan_clip.py',             'root',  ('matplotlib',))]
    + [(f'engine/{s}.py', 'pos', ()) for s in ENGINE]
    + [('engine/e20_broken_variants_pass_a15_a18.sh', 'sh', ())]
    + [(f'numerics/{s}.py', 'build', ()) for s in NUMERICS]
    + [(f'tools1/{s}.py', 'build', ()) for s in TOOLS1]
    + [(f'tools2/{s}.py', 'build', ()) for s in TOOLS2]
    + [(f'tools2/{s}.py', 'root', ()) for s in TOOLS2_ROOT]
    + [(f'tools2/{s}.py', 'build', ('timeout',)) for s in TOOLS2_TIMEOUT]
    + [('tools1/t10_whole_cube_memory.py', 'build', ('rlimit_as',)),
       ('tools2/u22_parity.py',            'build', ('bash4.3',))]
)

## the outside review of 2026-10-15: each script takes the worktree
## root as its first positional argument, as the engine scripts do
OUTSIDE_1015 = ('m02_add_duplicate_name', 'n06_slurm_verbs_unguarded',
                'n07_unhashable_binary_dropped')

CLOSED = ([(f'2026-09-26/{rel}', form, needs) for rel, form, needs in CLOSED_0926]
          + [(f'2026-10-15/{s}.py', 'pos', ()) for s in OUTSIDE_1015])


def argv_for(script, form, build):
    '''the command line one script takes.'''
    if form == 'sh':
        return ['sh', str(script), str(ROOT)]
    head = [sys.executable, '-B', str(script)]
    if form == 'pos':
        return head + [str(ROOT)]
    if form == 'root':
        return head + ['--root', str(ROOT)]
    return head + ['--build', str(build)]


def cap_as():
    b = 4 << 30
    resource.setrlimit(resource.RLIMIT_AS, (b, b))


def does(argv, **kw):
    '''whether the command runs and exits 0 on this machine.'''
    try:
        return subprocess.run(argv, capture_output=True, **kw).returncode == 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


## a need that is neither a module nor a command: what the machine
## must do, tried once, and how its absence reads.
PROBE = {
    'rlimit_as': (lambda: does(['true'], preexec_fn=cap_as),
                  'no RLIMIT_AS before exec on this system'),
    'bash4.3':   (lambda: does(['bash', '-c', 'true | true; test "${PIPESTATUS[-2]}" = 0']),
                  'bash older than 4.3'),
}


def missing(needs):
    '''what this machine lacks of needs, each as a phrase.'''
    out = []
    for n in needs:
        if n in PROBE:
            have, why = PROBE[n][0](), PROBE[n][1]
        else:
            have = (shutil.which(n) is not None if n == 'timeout'
                    else importlib.util.find_spec(n) is not None)
            why  = f'{n} not installed'
        if not have:
            out.append(why)
    return out


def tail(text, nlines=6):
    lines = text.strip().splitlines()[-nlines:]
    return '\n'.join(f'    {x}' for x in lines) if lines else '    (no output)'


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default='build-make')
    ap.add_argument('--only', default=None, metavar='NAME',
                    help='only the script whose file name holds NAME')
    ap.add_argument('--verbose', action='store_true',
                    help='show each script\'s last line')
    args  = ap.parse_args()
    build = Path(args.build).resolve()
    if not (build / 'gb').exists():
        print(f'no gb in {build}; run make first', file=sys.stderr)
        return 77
    if importlib.util.find_spec('numpy') is None:
        print('reviews: SKIPPED (numpy not installed; the review scripts '
              'write their inputs with it: pip install numpy)')
        return 0

    todo = [c for c in CLOSED if args.only is None or args.only in c[0]]
    if not todo:
        print(f'no closed review script named like {args.only!r}',
              file=sys.stderr)
        return 1

    ## each script runs with a temp root of its own inside this run's,
    ## removed when the script passes; the run's is removed when none
    ## failed and named when one did (#207). the scripts that replay ci
    ## steps read RUNNER_TEMP as the runner sets it; outside a runner a
    ## folder of this run's stands in for it.
    top = Path(tempfile.mkdtemp(prefix='gb-reviews-'))
    env = dict(os.environ)
    if 'RUNNER_TEMP' not in env:
        env['RUNNER_TEMP'] = tempfile.mkdtemp(prefix='runner-temp-', dir=top)
    width  = max(len(rel) for rel, _, _ in todo)
    failed = skipped = run = 0
    t0 = time.monotonic()
    for rel, form, needs in todo:
        script = HERE / rel
        lack   = missing(needs)
        if lack:
            skipped += 1
            print(f'SKIP {rel:<{width}}  ({" and ".join(lack)})')
            continue
        run += 1
        tmp = tempfile.mkdtemp(prefix=f'{script.stem}-', dir=top)
        t1  = time.monotonic()
        try:
            p = subprocess.run(argv_for(script, form, build), cwd=ROOT,
                               env=dict(env, TMPDIR=tmp), capture_output=True,
                               text=True, timeout=TIMEOUT)
            rc, out = p.returncode, p.stdout + p.stderr
        except subprocess.TimeoutExpired as exc:
            rc  = 124
            out = f'{exc.stdout or ""}{exc.stderr or ""}\n(timed out after {TIMEOUT} s)'
        dt = time.monotonic() - t1
        if rc != 0:
            failed += 1
            print(f'FAIL {rel:<{width}}  exit {rc} in {dt:5.1f} s\n{tail(out)}')
            continue
        shutil.rmtree(tmp, ignore_errors=True)
        if args.verbose:
            last = out.strip().splitlines()[-1][:100] if out.strip() else ''
            print(f'ok   {rel:<{width}}  {dt:5.1f} s  {last}')
    print(f'reviews: {run} closed scripts run, {failed} failed'
          + (f', {skipped} skipped' if skipped else '')
          + f', {time.monotonic() - t0:.1f} s'
          + (f'; left in {top}' if failed else ''))
    if not failed:
        shutil.rmtree(top, ignore_errors=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
