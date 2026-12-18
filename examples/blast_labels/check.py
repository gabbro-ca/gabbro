#!/usr/bin/env python3
# the blast-labels example's claims, checked on the flow's outputs.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the blast-labels example's claims, checked on the flow's outputs.

stalta finds the two events and no other; firstmotion labels the
explosion a blast and the strike-slip not a blast, with up=-1, the
sense the record was written in; with up=1 the explosion would read
not a blast, which is why up= has no default. The same picks read on
the noise alone leave both events unknown, with at most half nmin=
first motions each, the rule nmin= is set by. hypoloc places the
explosion within 20 m of where it was put and the slip within one
node of the cube. Run after gb run, in the flow's directory; exits 1
when any claim fails.
'''
import sys

import numpy as np

import gabbro

sys.dont_write_bytecode = True
from flow import CFG                                          # noqa: E402

NEAR = {'blast': 20.0, 'slip': CFG['dx']}   # [m] each event's place, from the truth


def table(path, n1):
    '''an rsf table as rows of n1 columns.'''
    return np.asarray(gabbro.open(path).array, dtype=np.float64).reshape(-1, n1)


def main():
    '''hold the outputs to the claims; 0 when every one holds.'''
    bad = []
    ev  = table('events.rsf', 3)
    lab = table('labels.rsf', 6)
    nse = table('noise.rsf', 6)
    pl  = table('places.rsf', 13)
    if len(ev) != len(CFG['events']):
        bad.append(f'{len(ev)} events found, {len(CFG["events"])} were put in')
        ev = ev[:0]
    for k, (t, x, y, z, kind) in enumerate(CFG['events'][:len(ev)]):
        want = 1 if kind == 'blast' else 0
        got  = int(lab[k, 2])
        miss = float(np.linalg.norm(pl[k, :3] - [x, y, z]))
        print(f'event {k} at {lab[k, 1]:.3f} s ({kind}): label {got}, '
              f'{int(lab[k, 3])} up, {int(lab[k, 4])} down, frac {lab[k, 5]:.3f}; '
              f'placed at {pl[k, 0]:.0f} {pl[k, 1]:.0f} {pl[k, 2]:.0f} m, '
              f'put at {x:.0f} {y:.0f} {z:.0f} m, {miss:.1f} m away')
        print(f'  on the noise alone: label {int(nse[k, 2])}, '
              f'{int(nse[k, 3] + nse[k, 4])} first motions')
        if got != want:
            bad.append(f'event {k} ({kind}) labelled {got}, not {want}')
        if not t <= lab[k, 1] <= t + 1.0:
            bad.append(f'event {k} starts at {lab[k, 1]:.3f} s, not within '
                       f'a second after {t} s')
        if miss > NEAR[kind]:
            bad.append(f'event {k} ({kind}) is placed {miss:.0f} m from the '
                       f'truth, more than {NEAR[kind]:g} m')
        if int(nse[k, 2]) != -1:
            bad.append(f'event {k} on the noise alone labelled {int(nse[k, 2])}, '
                       f'not unknown')
        if kind == 'blast':
            ## with up=1 every first motion of an explosion turns over
            flip = lab[k, 4] / (lab[k, 3] + lab[k, 4])
            print(f'  with up=1 its fraction upward would be {flip:.3f}')
            if flip >= 0.5:
                bad.append('with up=1 the explosion would still read upward')
    most = int((nse[:, 3] + nse[:, 4]).max())
    print(f'the noise alone gives an event at most {most} first motions; '
          f'nmin={CFG["motion"]["nmin"]}')
    if 2 * most > CFG['motion']['nmin']:
        bad.append(f'the noise alone gives {most} first motions, more than '
                   f'half nmin={CFG["motion"]["nmin"]}')
    for b in bad:
        print('FAIL: ' + b)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
