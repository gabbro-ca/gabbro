# the ddreloc tool: double-difference relocation in 3D travel-time fields, the cluster's mean tied to the absolute one.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc loc_lib.py,
#             a maintainer's program; the double difference after
#             Waldhauser and Ellsworth (2000), Bulletin of the
#             Seismological Society of America 90(6):1353-1368,
#             doi:10.1785/0120000006; the biweight after Beaton and Tukey
#             (1974), Technometrics 16(2):147-185,
#             doi:10.1080/00401706.1974.10489171.
'''
the ddreloc tool: docs/specs/earthquake-location-v1.md sect. 5.

The C shim (tools/ddreloc) validates the call against the registry and
execs this module. From the absolute locations of hypoloc, each event
is paired with its nearest neighbours that share enough station-phase
picks, every shared pick a differential time, and the events are moved
together by damped least squares on those differences through the
travel-time fields, four weighted rows tying the mean change of the
events in the system to zero, the weights cut and then reweighted
by Tukey's biweight. An event left with too few differences keeps its
absolute position. numpy only.
'''
import sys

import numpy as np

from .. import cliargs
from ..io import rsf
from . import hypocore as hc
from .hypoloc import getf, geti, loc_par

PROG = 'ddreloc'
NCOL = 6


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=hc.fail, doc=__doc__)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        verb  = opt.get('verbose', 'n').lower() in ('y', '1', 'true')
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            hc.fail('one picks table, named: the input is read whole')
        if out in (None, '-', ''):
            hc.fail('the relocations are written to a named file: out=dd.rsf or a second positional')
        if 'hypo' not in opt:
            hc.fail('hypo= must be given, the absolute locations of hypoloc')
        air = getf(opt, 'air', 0.0)
        pl  = loc_par(opt)
        par = dict(max_sep_km=getf(opt, 'maxsep', 2000.0) / 1e3, max_ngh=geti(opt, 'maxngh', 10),
                   min_lnk=geti(opt, 'minlnk', 8), n_iter=geti(opt, 'niter', 10),
                   cut_abs_s=getf(opt, 'cut', 0.5), iter_c6=geti(opt, 'iterc6', 4),
                   iter_c4=geti(opt, 'iterc4', 7), c6=getf(opt, 'c6', 6.0), c4=getf(opt, 'c4', 4.0),
                   w_con=getf(opt, 'wcon', 100.0), damp=getf(opt, 'damp', 0.01),
                   min_dt=geti(opt, 'mindt', 8), mad_floor=pl['mad_floor'],
                   dense_max=geti(opt, 'densemax', 6000))
        if not (par['max_sep_km'] > 0 and par['cut_abs_s'] > 0 and par['c6'] > 0 and par['c4'] > 0
                and par['w_con'] > 0 and par['damp'] >= 0):
            hc.fail('need maxsep, cut, c6, c4 and wcon positive and damp not negative')
        if par['max_ngh'] < 1 or par['min_lnk'] < 1 or par['n_iter'] < 1 or par['min_dt'] < 1:
            hc.fail('need maxngh, minlnk, niter and mindt at least 1')

        boot  = geti(opt, 'boot', -1) if opt.get('boot') not in (None, '') else None
        if boot is not None and boot < 0:
            hc.fail('boot= takes a seed, 0 or more')

        model = hc.open_model(opt, getf, air)
        picks = hc.read_picks(files[0], model)
        tab   = hc.read_table(opt['hypo'], 4, 'hypo=')
        n_ev  = len(tab)
        if picks['iev'].max() >= n_ev:
            hc.fail(f'the picks name event {picks["iev"].max()}, beyond the {n_ev} of hypo=')
        pos0  = np.stack([tab[:, 0], tab[:, 1], -tab[:, 2]], -1)
        tau0  = tab[:, 3]
        if opt.get('pairs') and opt.get('pairhypo'):
            hc.fail('give pairs= or pairhypo=, not both')
        if opt.get('pairs'):
            ## the rows as given (cross-correlation times, rows of another run)
            pairs = hc.given_pairs(opt['pairs'], picks)
        else:
            ## the pairs are found from pairhypo='s positions when given (the full-data run of a bootstrap)
            if opt.get('pairhypo'):
                ptab = hc.read_table(opt['pairhypo'], 3, 'pairhypo=')
                if len(ptab) != n_ev:
                    hc.fail(f'pairhypo= holds {len(ptab)} events, hypo= {n_ev}')
                ppos = np.stack([ptab[:, 0], ptab[:, 1], -ptab[:, 2]], -1)
            else:
                ppos = pos0
            pairs = hc.make_pairs(ppos, picks, n_ev, par)
        mult  = None if boot is None else hc.boot_mult(picks['iev'], n_ev, boot)
        if pairs['n_pairs'] == 0:
            hc.fail('no event pair shares minlnk= picks within maxsep=: nothing to relocate')

        def say(h):
            print(f'{PROG}: iteration {h["it"]}, {h["n_act"]} events, {h["n_rows"]} rows, '
                  f'rms {h["rms_s"]:.4f} s, median step {h["step_med_m"]:.1f} m', file=sys.stderr)

        dc  = hc.relocate_dd(model, picks, pos0, tau0, pairs, par, pl, verbose=say if verb else None, mult=mult)
        act = dc['active']
        ps  = np.where(act[:, None], dc['pos'], pos0)
        ts  = np.where(act, dc['tau'], tau0)
        row = np.stack([ps[:, 0], ps[:, 1], -ps[:, 2], ts, act, dc['n_dt']], -1)
        line = cliargs.stamp(PROG, opt, files)
        axes = [rsf.Axis(NCOL, 1.0, 0.0, None, None), rsf.Axis(n_ev, 1.0, 0.0, 'Event', None)]
        keys = {'ddreloc_columns': 'x,y,depth,tau,active,ndt',
                'ddreloc_rms': f'{dc["rms_dt"]:.6g}', 'ddreloc_pairs': str(pairs['n_pairs'])}
        if boot is not None:
            keys['ddreloc_boot'] = str(boot)
        with rsf.create(out, axes, dtype='float32', keys=keys, history=line, pack=pack) as g:
            g.array[:] = row.astype('=f4')
        if opt.get('pairsout'):
            if len(picks['iev']) >= 2 ** 24:
                hc.fail('pairsout= holds pick indices as float32: at most 2^24 picks')
            rows = np.stack([pairs['ka'], pairs['kb']], -1)
            with rsf.create(opt['pairsout'], [rsf.Axis(2, 1.0, 0.0, None, None),
                                              rsf.Axis(len(rows), 1.0, 0.0, 'Row', None)],
                            dtype='float32', history=line, pack=pack) as g:
                g.array[:] = rows.astype('=f4')
        print(f'{PROG}: {int(act.sum())} of {n_ev} events relocated from {pairs["n_pairs"]} pairs and '
              f'{len(pairs["ka"])} differential times, weighted rms {dc["rms_dt"]:.4f} s', file=sys.stderr)
        return 0
    except (OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
