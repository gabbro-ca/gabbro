#!/usr/bin/env python3
# check_no_m8r: greps the tree for madagascar identifier patterns and
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_no_m8r: greps the tree for madagascar identifier patterns and
selfdoc-style prose that should not appear in our sources.

not a hard fail on its own; every hit is a review flag that a human
must clear. see PLAN.md sect. 7.4 gate 6 and gate 10.

exempt: PLAN.md, CLEANROOM.md, and anything under docs/ that
legitimately discusses the relationship (adrs, migration guide); and
the chunks of a zarr store, compressed samples (its zarr.json is read).

in a git checkout only the files git tracks are read, so the rsf and
png outputs of an in-place run, whose bytes can spell an identifier,
are never swept; outside one, the tree is walked as before.

    scripts/check_no_m8r.py [--root DIR]
    scripts/check_no_m8r.py --self-test
'''
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

## identifier patterns and file-name fragments that hint at m8r, in
## any case: the api's sf_ prefix and its SF_ macros, a program name
## (sf followed by letters, so sfin and sfgetint alike), the rsf_
## prefix, the library, the build system, and the project's own
## names, which are review flags wherever they appear in code.
patterns = [
    r'\bsf_\w+',                # sf_getpar, sf_error, SF_GETPAR
    r'\bsf[a-z]\w*',            # sfin, sfwindow, sfgetint, sfin_like
    r'\brsf_\w+',               # rsf_input
    r'\blibrsf\b',
    r'\brsf\.proj\b',
    r'\bvplot\b',
    r'\blibvplot\b',
    r'\bSConstruct\b',
]
regex = re.compile('|'.join(patterns), re.IGNORECASE)

## the project's names in prose: a comment saying the grammar is
## m8r-style names the relationship, which is not copying. these are
## printed as review notes and never fail the gate (PLAN.md sect. 7.4
## gate 6: a review flag, not necessarily a failure).
prose = re.compile(r'\b(madagascar|m8r|ahay)\b', re.IGNORECASE)

## identifiers of our own that the patterns would otherwise flag, each
## a review decision recorded beside it (the 2026-09-26 review, g01).
allow_identifiers = {
    'rsf_shape':            'our reader: the on-disk axis order of the format',
    'rsf_binary':           'the engine: the binary an rsf header names',
    'rsf_to_segy':          'the converter: one direction by name',
    'rsf_to_su':            'the converter: one direction by name',
    'rsf_to_zarr':          'the converter: one direction by name',
    'rsf_io':               'the outside reader crosscheck loads, named by its author',
    'rsf_io_ref':           'the module name crosscheck gives that reader',
    'rsf_reader_prototype': 'the phase 0 prototype, scripts/rsf_reader_prototype.py',
    'rsf_reldatapath':      "gb's --rsf-reldatapath output option, named by Joe Capriotti",
    'rsf_absdatapath':      "gb's --rsf-absdatapath output option, named by Joe Capriotti",
    'rsf_form':             "gb's --rsf-form output option (how RSF spells its samples), named by Joe Capriotti",
    'rsf_datapaths':        "gb's roundtrip tests: the scratch folder of those options",
    'rsf_datapath_splits_under_the_directory_it_names':
                            "gb's roundtrip tests: a test of those options",
    'rsf_datapaths_are_only_for_rsf_and_named_outputs':
                            "gb's roundtrip tests: a test of those options",
    'sfs':                  'SEG-Y rev 1 trace header: sweep frequency at start',
    'sfe':                  'SEG-Y rev 1 trace header: sweep frequency at end',
    'sflow':                'test_map.py: the flow of the stat tier',
    'sfld':                 'dip: the smoothed field',
    'sfspecfem3d':          'the RSF command of sem3d_bridge, named by its author (issue #194)',
}

## files where these strings are legitimate (discussing what we do NOT do,
## or intentionally invoking m8r binaries as a black box).
allow_files = {
    'PLAN.md',
    'CLEANROOM.md',
    'CONTRIBUTING.md',
    'PROVENANCE.md',
    'README.md',
    'HISTORY.md',
    'scripts/check_no_m8r.py',
    'scripts/rsf_probe.py',
    'scripts/generate_corner_cases.sh',
    'scripts/probe_m8r_formatting.sh',
    'scripts/probe_m8r_tools.py',
    'scripts/parity_in.py',
    'scripts/rsf_reader_prototype.py',
    '.github/workflows/ci.yml',
    'NOTICE',
    '.gitignore',
}
## docs, and the review records, which discuss the relationship and
## probe this gate with m8r-shaped strings by design.
allow_dirs = {'docs', '.git', 'tests/reviews'}
skip_dirs  = {'.git', '.claude', '.ruff_cache', '.venv', 'venv', '__pycache__',
              'node_modules', 'build', 'dist', '.hypothesis',
              '.pytest_cache', '.mypy_cache'}

## an out-of-source build tree can be named anything; catch the
## conventional spellings so that generated artefacts and scratch data
## are never scanned.
skip_dir_prefixes = ('build', 'cmake-build')

def is_skipped(path) -> bool:
    for part in path.parts:
        if part in skip_dirs or part.startswith(skip_dir_prefixes):
            return True
        if part.endswith('.egg-info'):
            return True
    return False

def is_zarr_chunk(rel: str) -> bool:
    '''a chunk of a zarr v3 store (<store>.zarr/c/...): compressed
    samples, whose bytes read as text can spell anything (the Lalor test
    cut's do, ADR 0077); the store's zarr.json is still read.'''
    head, sep, _ = rel.partition('/c/')
    return bool(sep) and head.endswith('.zarr')


def is_allowed(rel: str) -> bool:
    if rel in allow_files or is_zarr_chunk(rel):
        return True
    for d in allow_dirs:
        if rel == d or rel.startswith(d + '/'):
            return True
    return False

def candidates(root):
    '''the files to read: those git tracks under root, or, outside a
    git checkout, every file the walk finds.'''
    p = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'],
                       capture_output=True, text=True)
    if p.returncode == 0:
        return [root / f for f in p.stdout.split('\0') if f]
    return list(root.rglob('*'))


def sweep(root):
    '''(hits, notes) over the files under root.'''
    hits, notes = [], []
    for path in candidates(root):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if is_skipped(path.relative_to(root)):
            continue
        if is_allowed(rel):
            continue
        try:
            text = path.read_text(errors='ignore')
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for m in regex.finditer(line):
                if m.group(0) in allow_identifiers:
                    continue
                hits.append(f'{rel}:{i}: [{m.group(0)}] {line.strip()}')
                break
            m = prose.search(line)
            if m:
                notes.append(f'{rel}:{i}: [{m.group(0)}] {line.strip()}')
    return hits, notes


def self_test() -> int:
    '''a throwaway tree: an untracked run output that spells an
    identifier passes in a git checkout, a tracked source that does
    fails, and outside git the walk still finds the output.'''
    work = Path(tempfile.mkdtemp(prefix='gb-no-m8r-'))

    def git(*args):
        subprocess.run(['git', '-c', 'core.hooksPath=/dev/null',
                        '-c', 'commit.gpgsign=false', *args], cwd=work,
                       check=True, capture_output=True)

    (work / 'src').mkdir()
    (work / 'src/clean.c').write_text('int clean(void) { return 0; }\n')
    (work / 'out.rsf').write_bytes(b'n1=4\n\x0c\x0c\x04sf_q\x01\x02')
    git('init', '-q')
    git('add', 'src/clean.c')
    untracked = not sweep(work)[0]
    (work / 'src/bad.c').write_text('int sf_getpar(void);\n')
    git('add', 'src/bad.c')
    tracked = [h.split(':')[0] for h in sweep(work)[0]] == ['src/bad.c']
    (work / 'd.zarr/c/0').mkdir(parents=True)
    (work / 'd.zarr/c/0/0').write_bytes(b'\x28\xb5sfq\x01')
    (work / 'd.zarr/zarr.json').write_text('{"note": "sf_getpar"}\n')
    git('add', 'd.zarr')
    zarr = sorted(h.split(':')[0] for h in sweep(work)[0]) == ['d.zarr/zarr.json', 'src/bad.c']
    shutil.rmtree(work / '.git')
    walked = sorted(h.split(':')[0] for h in sweep(work)[0]) == ['d.zarr/zarr.json', 'out.rsf', 'src/bad.c']
    shutil.rmtree(work, ignore_errors=True)
    cases = [('an untracked run output is not read in a git checkout', untracked),
             ('a tracked source that spells an identifier fails', tracked),
             ('a zarr store\'s chunks are not read, its zarr.json is', zarr),
             ('outside git the walk reads every file', walked)]
    for name, ok in cases:
        print(f'{"ok  " if ok else "FAIL"} {name}')
    return 0 if all(ok for _, ok in cases) else 1


def main() -> int:
    ## --root: sweep a sibling tree with this same gate (ADR 0014:
    ## the script grows an argument, never a fork in the sibling).
    root = repo_root
    argv = sys.argv[1:]
    if argv == ['--self-test']:
        return self_test()
    if argv and argv[0] == '--root':
        if len(argv) < 2:
            print('usage: check_no_m8r.py [--root DIR]', file=sys.stderr)
            return 2
        root = Path(argv[1]).resolve()

    hits, notes = sweep(root)
    if notes:
        print('review notes (prose naming the relationship; not failures):',
              file=sys.stderr)
        for n in notes:
            print('  ' + n, file=sys.stderr)
    if hits:
        print('m8r-shaped identifier or filename fragments found:', file=sys.stderr)
        for h in hits:
            print('  ' + h, file=sys.stderr)
        print('', file=sys.stderr)
        print('these are review flags, not necessarily failures. a human must', file=sys.stderr)
        print('confirm each is either intentional (in a docs/adr file discussing', file=sys.stderr)
        print('the relationship) or must be removed.', file=sys.stderr)
        return 1

    print('ok: no m8r-shaped identifiers found in code paths.')
    return 0

if __name__ == '__main__':
    sys.exit(main())
