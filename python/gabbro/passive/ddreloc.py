# the ddreloc tool: double-difference relocation in 3D travel-time fields, the cluster's mean tied to the absolute one.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated January 2027.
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

run() is the tool: typed arguments in, the relocations and the rows
used out as stores held in memory (ADR 0046, the amendment of
2026-12-01). main(argv) is its command line, which the C shim
(tools/ddreloc) execs after validating the call against the registry:
it parses, calls run() and writes. From the absolute locations of
hypoloc, each event is paired with its nearest neighbours that share
enough station-phase picks, every shared pick a differential time, and
the events are moved together by damped least squares on those
differences through the travel-time fields, four weighted rows for
each connected cluster of the events in the system tying its mean
change to zero, the weights cut and then reweighted by Tukey's
biweight. An event left with too few
differences keeps its absolute position. No event in the system leaves
the grid of the fields; what a face or the ground limit cuts from the
steps of a cluster is given back, in equal shares, to its events whose
step was not cut (issue #229). An event that hypo= gives off the grid,
or over a column of ground= with no ground, is left out and written as
given. With pairs= the rows are given, in place of finding them. numpy
only.

run() reports each iteration on the logger at DEBUG and the summary
at INFO; the command line prints the first with verbose=y, and the
second always. The summary counts the events relocated, those of
hypo= left out, and those relocated onto a face of the grid of the
fields, onto the ground limit or onto the face of a column of ground=
with no ground (issue #470), which are held there and written as
relocated, and those relocated that start or end beside a column of
ground= with no ground, where a time or a difference reads nodes that
hold no travel time, as hypoloc counts them (issue #229). It counts the
clusters too when there is more than one,
the events in the system that the rows in use at the last iteration
join, no pair between two of them: each has its own tie and is
written as it is when run alone (issue #429). Its inputs reach the
arithmetic (hypocore) as hypoloc's do: by path, a store held
elsewhere written to a temporary folder of the call's own first.
'''
import contextlib
import logging
import sys

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import hypocore as hc
from . import vref
from .hypoloc import data_type, getf, geti, input_paths, loc_par, refusals, typed

PROG    = 'ddreloc'
NCOL    = 6
OUTPUTS = ('pairsout',)

## the numbers of the command line, in the order it always read them
NUMBERS = (('air', 'f'), ('below', 'f'), ('maxstep', 'f'), ('madfloor', 'f'), ('maxsep', 'f'),
           ('maxngh', 'i'), ('minlnk', 'i'), ('niter', 'i'), ('cut', 'f'), ('iterc6', 'i'),
           ('iterc4', 'i'), ('c6', 'f'), ('c4', 'f'), ('wcon', 'f'), ('damp', 'f'), ('mindt', 'i'),
           ('densemax', 'i'))


def run(picks, *, ttp=None, tts=None, vpvs=None, ground=None, hypo=None, maxsep=2000.0, maxngh=10,
        minlnk=8, niter=10, cut=0.5, iterc6=4, iterc4=7, c6=6.0, c4=4.0, wcon=100.0, damp=0.01,
        mindt=8, densemax=6000, madfloor=0.1, below=25.0, maxstep=500.0, h=50.0, air=0.0, boot=None,
        pairhypo=None, pairs=None):
    '''
    Double-difference relocation in 3D travel-time fields, the
    cluster's mean tied to the absolute one.

    Args:
        picks    (str or Store): the picks: n1 = 5 (event, station, phase 0 P or 1 S, travel time [s], uncertainty [s]), n2 = picks
        ttp      (str or Store): the P travel-time fields ttfield wrote: depth, x, y, station on axes 1 to 4
        tts      (str or Store): the S travel-time fields, the grid and stations of ttp; none when None
        vpvs     (float):        S times as this times the P times when there is no tts; off when None
        ground   (str or Store): the velocity cube the fields were made from, for its ground surface
        hypo     (str or Store): the absolute locations: n1 at least 4 (x, y, depth [m], origin shift [s]), one column per event, as hypoloc writes
        maxsep   (float):        a neighbour farther than this is not paired [m]
        maxngh   (int):          the nearest neighbours paired with each event at most
        minlnk   (int):          the station-phase picks two events must share to be paired
        niter    (int):          the iterations of the relocation
        cut      (float):        before iterc6, a differential time whose residual is larger than this is left out [s]
        iterc6   (int):          the first iteration reweighted by the biweight with cutoff c6
        iterc4   (int):          the first iteration reweighted with cutoff c4
        c6       (float):        the biweight's first cutoff in normalised median absolute deviations
        c4       (float):        the biweight's later cutoff in normalised median absolute deviations
        wcon     (float):        the weight of the four rows that hold the mean change of each cluster at zero, in median row weights
        damp     (float):        the damping, in median row weights
        mindt    (int):          an event with fewer weighted rows leaves the system and keeps its absolute position
        densemax (int):          unknowns (four an event) up to which the normal equations are solved dense
        madfloor (float):        the floor on the normalised median absolute deviation of the weighted residuals
        below    (float):        the least depth below the ground surface an event may take [m]; the last node of the fields where they end above it, and refused when deeper than the fields under every column
        maxstep  (float):        a longer step is shortened to this [m]
        h        (float):        the central-difference step of the travel-time gradient [m]
        air      (float):        a node of ground whose velocity is at most this, or not finite, is air [m/s]
        boot     (int):          a bootstrap replicate: the picks drawn as hypoloc's boot with the same seed, a row weighed by the root of its two counts (sect. 5 item 5); the full data when None
        pairhypo (str or Store): an event table (n1 at least 3: x, y, depth [m]) the pairs are found from in place of hypo, the full-data positions of a bootstrap; hypo when None
        pairs    (str or Store): the rows as given in place of finding them: float, n1 = 2 (pick a, pick b, indices into the picks table), one row each (sect. 5 item 6); maxsep, maxngh, minlnk and pairhypo unused; found when None

    Returns:
        (dict): out, the relocations, float32, n1 = 6 (x, y, depth, tau, active, ndt), events on axis 2, ddreloc_columns naming them, ddreloc_rms and ddreloc_pairs, and ddreloc_boot the seed of a replicate; then pairsout, the rows used, found or given, float32, n1 = 2 (pick a, pick b), rows on axis 2, the layout of pairs, left out when the picks are 2^24 or more, beyond the indices float32 holds exactly; both float64 when picks, ttp, tts or hypo is double (ground, pairhypo and pairs do not decide), pairsout then for any count of picks

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(ttp=None if ttp is None else cliargs.name_of(ttp),
                tts=None if tts is None else cliargs.name_of(tts), vpvs=vpvs,
                ground=None if ground is None else cliargs.name_of(ground),
                hypo=None if hypo is None else cliargs.name_of(hypo), maxsep=maxsep, maxngh=maxngh,
                minlnk=minlnk, niter=niter, cut=cut, iterc6=iterc6, iterc4=iterc4, c6=c6, c4=c4,
                wcon=wcon, damp=damp, mindt=mindt, densemax=densemax, madfloor=madfloor, below=below,
                maxstep=maxstep, h=h, air=air, boot=boot,
                pairhypo=None if pairhypo is None else cliargs.name_of(pairhypo),
                pairs=None if pairs is None else cliargs.name_of(pairs))
    with refusals(PROG), contextlib.ExitStack() as stack:
        path = input_paths(stack, PROG)
        if hypo is None:
            hc.fail('hypo= must be given, the absolute locations of hypoloc')
        air = float(air)
        pl  = loc_par(below=below, maxstep=maxstep, madfloor=madfloor)
        par = dict(max_sep_km=float(maxsep) / 1e3, max_ngh=int(maxngh), min_lnk=int(minlnk),
                   n_iter=int(niter), cut_abs_s=float(cut), iter_c6=int(iterc6), iter_c4=int(iterc4),
                   c6=float(c6), c4=float(c4), w_con=float(wcon), damp=float(damp), min_dt=int(mindt),
                   mad_floor=pl['mad_floor'], dense_max=int(densemax))
        if not (par['max_sep_km'] > 0 and par['cut_abs_s'] > 0 and par['c6'] > 0 and par['c4'] > 0
                and par['w_con'] > 0 and par['damp'] >= 0):
            hc.fail('need maxsep, cut, c6, c4 and wcon positive and damp not negative')
        if par['max_ngh'] < 1 or par['min_lnk'] < 1 or par['n_iter'] < 1 or par['min_dt'] < 1:
            hc.fail('need maxngh, minlnk, niter and mindt at least 1')
        if boot is not None:
            boot = int(boot)
            if boot < 0:
                hc.fail('boot= takes a seed, 0 or more')

        opt = {k: path(v, k) for k, v in (('ttp', ttp), ('tts', tts), ('ground', ground))
               if v is not None}
        if vpvs is not None:
            opt['vpvs'] = float(vpvs)
        opt['h'] = float(h)
        model = hc.open_model(opt, typed, air)
        pk    = hc.read_picks(path(picks, 'picks'), model)
        tab   = hc.read_table(path(hypo, 'hypo'), 4, 'hypo=')
        ## what the depths are counted from: the tables that say must agree, and the output says it (#713)
        ref   = vref.gather([('ground', ground), ('ttp', ttp), ('tts', tts), ('hypo', hypo), ('pairhypo', pairhypo)],
                            hc.fail)
        n_ev  = len(tab)
        if pk['iev'].max() >= n_ev:
            hc.fail(f'the picks name event {pk["iev"].max()}, beyond the {n_ev} of hypo=')
        pos0  = np.stack([tab[:, 0], tab[:, 1], -tab[:, 2]], -1)
        tau0  = tab[:, 3]
        if pairs is not None and pairhypo is not None:
            hc.fail('give pairs= or pairhypo=, not both')
        if pairs is not None:
            ## the rows as given (cross-correlation times, rows of another run)
            prs = hc.given_pairs(path(pairs, 'pairs'), pk)
        else:
            ## the pairs are found from pairhypo's positions when given (the full-data run of a bootstrap)
            if pairhypo is not None:
                ptab = hc.read_table(path(pairhypo, 'pairhypo'), 3, 'pairhypo=')
                if len(ptab) != n_ev:
                    hc.fail(f'pairhypo= holds {len(ptab)} events, hypo= {n_ev}')
                ppos = np.stack([ptab[:, 0], ptab[:, 1], -ptab[:, 2]], -1)
            else:
                ppos = pos0
            ## an event that hypo= gives off the grid or over a column with no ground is in no pair
            prs = hc.make_pairs(ppos, pk, n_ev, par, np.logical_or(*hc.left_out(model, pos0)))
        mult  = None if boot is None else hc.boot_mult(pk['iev'], n_ev, boot)
        ## where the only pairs were those of such events, relocate_dd refuses in a line that counts them
        if prs['n_pairs'] == 0 and not prs.get('n_out'):
            hc.fail('no event pair shares minlnk= picks within maxsep=: nothing to relocate')

        def say(st):
            log.debug(f'iteration {st["it"]}, {st["n_act"]} events, {st["n_rows"]} rows, '
                      f'rms {st["rms_s"]:.4f} s, median step {st["step_med_m"]:.1f} m')
        odt = data_type(picks, ttp, tts, hypo)
        dc  = hc.relocate_dd(model, pk, pos0, tau0, prs, par, pl, verbose=say, mult=mult)
        act = dc['active']
        ps  = np.where(act[:, None], dc['pos'], pos0)
        ts  = np.where(act, dc['tau'], tau0)
        row = np.stack([ps[:, 0], ps[:, 1], -ps[:, 2], ts, act, dc['n_dt']], -1)
        hc.finite_rows(row)
    line = cliargs.stamp_call(PROG, call, [picks])
    axes = [rsf.Axis(NCOL, 1.0, 0.0, None, None), rsf.Axis(n_ev, 1.0, 0.0, 'Event', None)]
    keys = {'ddreloc_columns': 'x,y,depth,tau,active,ndt', 'ddreloc_rms': f'{dc["rms_dt"]:.6g}', 'ddreloc_pairs': str(prs['n_pairs']),
            'vertical': 'depth', **vref.keys(ref)}
    if boot is not None:
        keys['ddreloc_boot'] = str(boot)
    n_off = int(dc['off'].sum())
    gone  = f'; {n_off} of hypo= off the grid of the fields, written as given' if n_off else ''
    if dc['void'].any():
        gone += f'; {int(dc["void"].sum())} of hypo= over a column with no ground, written as given'
    ## an event relocated onto a face of the grid, onto the ground limit or onto the face of a column with no ground
    ## is held there, and counted (#229, #470)
    for n, where in ((int(dc['face'].sum()), 'a face of the grid of the fields'),
                     (int(dc['limit'].sum()), 'the ground limit'),
                     (int(dc['vface'].sum()), 'the face of a column with no ground')):
        gone += f'; {n} held on {where}' if n else ''
    ## an event relocated that starts or ends beside a column with no ground, counted as hypoloc counts it (#229)
    if dc['side'].any():
        gone += f'; {int(dc["side"].sum())} beside a column with no ground, relocated'
    ## the clusters that no row in use joins, counted when there is more than one: each has its own tie
    if dc['n_clu'] > 1:
        gone += f'; {dc["n_clu"]} clusters that no pair joins'
    log.info(f'{int(act.sum())} of {n_ev} events relocated from {prs["n_pairs"]} pairs and '
             f'{len(prs["ka"])} differential times, weighted rms {dc["rms_dt"]:.4f} s{gone}')
    if odt == '=f4':
        res = {'out': store.MemoryStore(row.astype('=f4'), axes, header=keys, history=[line])}
        ## the rows as float32 pick indices, exact below 2^24 picks
        if len(pk['iev']) < 2 ** 24:
            rows = np.stack([prs['ka'], prs['kb']], -1).astype('=f4')
            res['pairsout'] = store.MemoryStore(rows, [rsf.Axis(2, 1.0, 0.0, None, None),
                                                       rsf.Axis(len(rows), 1.0, 0.0, 'Row', None)],
                                                history=[line])
        return res
    ## a double input (issue #195): the relocations and the rows in double, every pick index exact. the
    ## float lines above keep their text and their line numbers, so that a warning numpy prints for float
    ## input is as before
    rows = np.stack([prs['ka'], prs['kb']], -1).astype('=f8')
    return {'out': store.MemoryStore(row, axes, header=keys, history=[line]),
            'pairsout': store.MemoryStore(rows, [rsf.Axis(2, 1.0, 0.0, None, None),
                                                 rsf.Axis(len(rows), 1.0, 0.0, 'Row', None)],
                                          history=[line])}


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=hc.fail, doc=__doc__, tool=PROG)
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
        kw = {k: opt[k] for k in ('ttp', 'tts', 'ground', 'hypo') if k in opt}
        kw.update({k: opt[k] for k in ('pairhypo', 'pairs') if opt.get(k)})
        kw.update({k: (getf(opt, k) if how == 'f' else geti(opt, k, None))
                   for k, how in NUMBERS if k in opt})
        if opt.get('boot') not in (None, ''):
            kw['boot'] = geti(opt, 'boot', None)
        kw.update({k: getf(opt, k) for k in ('vpvs', 'h') if k in opt})
        with cliargs.notes_on_stderr(PROG) as log:
            ## the line of each iteration, when asked
            if verb:
                log.setLevel(logging.DEBUG)
                for hd in log.handlers:
                    hd.setLevel(logging.DEBUG)
            res = run(files[0], **kw)
        if opt.get('pairsout') and 'pairsout' not in res:
            hc.fail('pairsout= holds pick indices as float32: at most 2^24 picks')
        line = cliargs.stamp(PROG, opt, files)
        store.write(out, res['out'], history=line, pack=pack)
        if opt.get('pairsout'):
            store.write(opt['pairsout'], res['pairsout'], history=line, pack=pack)
        return 0
    except (OSError, ToolError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
