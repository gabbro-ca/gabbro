# T4: deburst and eventmask crash on pct=nan (and deburst on pct=nan in domain=freq), through the percentile index.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
T4: deburst and eventmask crash on pct=nan (and deburst on pct=nan
in domain=freq), through the percentile index.

tools/deburst/main.c and tools/eventmask/main.c: the range check
`pct <= 0.0 || pct >= 100.0` is false for nan, and percentile() then
computes `lo = (int)floor(nan)`, undefined, INT_MIN on x86-64, and
reads sorted[lo]. gbcli_parse accepts nan for every float parameter
(4.10), so the tool's own range check is the only guard, and it
lets nan through. a refusal would be correct.
'''
import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't04')
    v = common.rsfw.float_ramp((8, 4))
    src = e.path('in.rsf')
    common.rsfw.write_packed(src, common.rsfw.base_keys((8, 4)), v.tobytes())
    bad = 0
    cases = [
        ('deburst domain=time pct=nan',   'deburst',   ['domain=time', 'pct=nan']),
        ('deburst domain=freq pct=nan',   'deburst',   ['domain=freq', 'pct=nan']),
        ('eventmask pct=nan',             'eventmask', ['len=0', 'pct=nan', 'ramp=0']),
        ('eventmask ramp=nan',            'eventmask', ['len=0', 'pct=25', 'ramp=nan']),
    ]
    for label, tool, args in cases:
        rc, _, err = e.run([e.gb(tool)] + args + [src, e.path('out.rsf'), 'pack=y'])
        bad += common.verdict(common.crashed(rc),
                              f'{label}: rc={rc} stderr={common.first_line(err)!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
