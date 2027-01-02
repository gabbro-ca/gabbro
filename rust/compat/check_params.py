#!/usr/bin/env python3
# each ported tool's clap options against its tool.toml params, while both exist (ADR 0078).
#
# Written by Joseph Capriotti, Terra AI,
# December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
each ported tool's clap options against its tool.toml params, while
both exist (ADR 0078).

    python3 rust/compat/check_params.py [--gb <rust gb>]

for each tool the shim (rust/compat/gb) sends to rust, every [[param]]
of its tool.toml is mapped to the rust option the shim would give it
(n1= to --n, squeeze= to --no-squeeze), and has to be one of the options
`gb <tool> --help` lists. every option the help lists has to come from a
param too, apart from the ones every tool has (--out, --format, the RSF
datapaths, --verbose and --help), and the few in PORT_ONLY, which the
port takes on purpose where C has no param. a tool.toml that gains a
param the port lacks, or a port that gains an option tool.toml doesn't
document and PORT_ONLY doesn't list, fails the run. the Rust gb is
GB_RUST, as for the shim, or --gb.
'''
import argparse
import re
import subprocess
import sys
import tomllib

from check_reference import HERE, shim

TOOLS = HERE.parent.parent / 'tools'
EVERY_TOOL = {'--out', '--format', '--rsf-reldatapath', '--rsf-absdatapath', '--rsf-form', '--verbose', '--help'}
## options the port takes where the C tool has no param, each on purpose:
## (tool, option) and why
PORT_ONLY = {
    ('bandpass', '--mem'): 'the --pad transform is held to it, where C capped the length at an int',
    ('filter', '--mem'): 'the --pad transform is held to it, where C capped the length at an int',
    ('fft1', '--mem'): 'each thread\'s transform buffers are held to it, where C takes no mem=',
    ('fft3', '--mem'): 'the slabs and each thread\'s line and scratch are held to it, where C takes no mem=',
    ('convolve', '--filter'): 'the filter, for a step of gb chain or a call from python, which name no positional',
    ('correlate', '--with'): 'the second input, for a step of gb chain or a call from python, which name no positional',
    ('math', '--bind'): 'a file bound to a name, which C takes as any key it does not declare (open params)',
    ('add', '--with'): 'an input after the positionals, for a step of gb chain or a call from python, which name no positional',
}
OPTION = re.compile(r'^\s+(?:-\w, )?(--[a-z0-9][a-z0-9-]*)')


def options(gb, tool):
    '''the long options `gb <tool> --help` lists'''
    p = subprocess.run([gb, tool, '--help'], capture_output=True, text=True, check=True)
    return {m.group(1) for m in map(OPTION.match, p.stdout.splitlines()) if m}


def mapped(gbm, tool, param):
    '''the options the shim gives a param, taking it as on and as off'''
    out = set()
    for val in ('y', 'n'):
        for word in gbm.translate(tool, [f'{param}={val}']):
            out.add(word.split('=', 1)[0])
    return out


def main():
    gbm = shim()
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--gb', default=gbm.RUST, help='the rust gb (default: GB_RUST, or target/release/gb)')
    args = ap.parse_args()
    bad = 0
    for tool in sorted(gbm.PORTED):
        rows = tomllib.loads((TOOLS / tool / 'tool.toml').read_text(encoding='utf-8')).get('param', [])
        have = options(args.gb, gbm.TOOL_NAMES.get(tool, tool))
        reached, before = set(), bad
        for row in rows:
            got = mapped(gbm, tool, row['name'])
            reached |= got
            missing = got - have
            if not got or missing:
                print(f'check_params: {tool}: {row["name"]}= in tool.toml has no rust option'
                      + (f' ({", ".join(sorted(missing))} is not one)' if missing else ''))
                bad += 1
        own = {opt for (t, opt) in PORT_ONLY if t == tool}
        for opt in sorted(have - reached - EVERY_TOOL - own):
            print(f'check_params: {tool}: {opt} has no [[param]] in tool.toml')
            bad += 1
        if bad == before:
            mine = f', and {", ".join(sorted(own))} the port\'s own' if own else ''
            print(f'check_params: {tool}: {len(rows)} params, {len(have - EVERY_TOOL - own)} options, the same{mine}')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
