# the hypoloc tool: absolute earthquake locations in 3D travel-time fields, from one start or several.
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
# Algorithm:  after Girard (2026), Kilauea_ambient REV3 r3_reloc loc_lib.py
#             and the MTUQ script reloc_multistart.py, a maintainer's
#             program; Gauss-Newton location after Geiger (1912),
#             Bulletin of Saint Louis University 8:60-71; the biweight
#             after Beaton and Tukey (1974), Technometrics 16(2):147-185,
#             doi:10.1080/00401706.1974.10489171.
'''
the hypoloc tool: docs/specs/earthquake-location-v1.md sect. 4.

run() is the tool: typed arguments in, the locations and each pick's
residual out as stores held in memory (ADR 0046, the amendment of
2026-12-01). main(argv) is its command line, which the C shim
(tools/hypoloc) execs after validating the call against the registry:
it parses, calls run() and writes. Every event is located at once by
weighted Gauss-Newton on its P and S travel times in the fields
ttfield wrote, its origin-time shift free, the weights reweighted by
Tukey's biweight from the third iteration, each step capped, halved
where the misfit grows, and kept below the ground and on the grid of
the fields. With zstarts= it runs from several start depths and keeps
per event the converged start of lowest median absolute residual; the
depths of the starts that fit about as well bound a systematic depth
error. numpy only.

The arithmetic (hypocore) opens its inputs by path, so run() hands it
the path of an input given as a path or as an rsf file opened for
reading, and writes an input held elsewhere (in memory, a chunk
store) to a temporary folder of the call's own first; the refusals of
the arithmetic are the tool's ToolError.
'''
import contextlib
import os
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import hypocore as hc
from . import vref

PROG    = 'hypoloc'
NCOL    = 13
OUTPUTS = ('residout',)

## the numbers of the command line, in the order it always read them
NUMBERS = (('air', 'f'), ('maxiter', 'i'), ('steptol', 'f'), ('rwfrom', 'i'), ('biweight', 'f'),
           ('below', 'f'), ('maxstep', 'f'), ('madfloor', 'f'), ('tol', 'f'))


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            hc.fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        hc.fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default):
    if name not in opt:
        return default
    try:
        return int(opt[name])
    except ValueError:
        hc.fail(f'{name}= takes an integer, not {opt[name]!r}')


def typed(opt, name, default=None):
    '''the getf of open_model for run(): a typed value, the default when
    it is not there'''
    return opt.get(name, default)


def loc_par(maxiter=20, steptol=5.0, rwfrom=3, biweight=4.685, below=25.0, maxstep=500.0,
            madfloor=0.1):
    '''the absolute location's constants, sect. 4'''
    par = dict(max_iter=int(maxiter), step_tol_m=float(steptol), rw_from=int(rwfrom),
               biweight_c=float(biweight), below_m=float(below), max_step_m=float(maxstep),
               mad_floor=float(madfloor))
    if par['max_iter'] < 1 or par['rw_from'] < 1:
        hc.fail('need maxiter and rwfrom at least 1')
    if not np.isfinite(par['below_m']):
        hc.fail('below= must be finite')
    if not (par['step_tol_m'] > 0 and par['biweight_c'] > 0 and par['max_step_m'] > 0
            and par['mad_floor'] > 0):
        hc.fail('need steptol, biweight, maxstep and madfloor positive')
    return par


@contextlib.contextmanager
def refusals(prog):
    '''within the block, a refusal of the arithmetic (hypocore.fail,
    an rsf.RsfError) is the tool's ToolError, in the same words'''
    try:
        yield
    except rsf.RsfError as e:
        raise ToolError(prog, str(e)) from None


def input_paths(stack, prog):
    '''
    The paths the arithmetic opens, for inputs given as paths or
    stores: a path as it is, an rsf file opened for reading by the
    path it was read from, and any other store written as one packed
    rsf file to a temporary folder, made on first need and removed when
    stack closes.

    Args:
        stack (contextlib.ExitStack): the call's
        prog  (str):                  the tool, the folder's prefix

    Returns:
        (callable): path(src, name), None for a src of None
    '''
    tmp = []

    def path(src, name):
        if src is None or isinstance(src, (str, os.PathLike)):
            return src
        if isinstance(src, rsf.RsfFile) and rsf.open(src.path).binary_path == src.binary_path:
            return str(src.path)
        if not tmp:
            tmp.append(stack.enter_context(tempfile.TemporaryDirectory(prefix=f'gb-{prog}-')))
        out = os.path.join(tmp[0], f'{name}.rsf')
        store.write(out, store.as_store(src), pack=True)
        return out
    return path


def check_starts(model, tab, zs, cat):
    '''
    Refuse a start the fields hold no time for, sect. 4 item 8: an x or
    y off the grid of ttp=, a depth below its last node, a column of
    ground= with no ground. A coordinate within the rounding of the
    float table of a face is on it. A start above the ground is not
    refused: it is put on the ground limit.

    Args:
        model (Model): travel times, with the ground top
        tab   (array): (n_ev, >= 3) hypo=, x, y and depth [m]
        zs    (list):  the depths of zstarts= [m]
        cat   (bool):  whether hypo='s own depths are a start
    '''
    lo, hi = model.fp.box()
    eps    = np.spacing(np.abs(np.r_[lo, hi]).astype('=f4')).reshape(2, 3).max(0)
    for a, name in ((0, 'x'), (1, 'y')):
        off = (tab[:, a] < lo[a] - eps[a]) | (tab[:, a] > hi[a] + eps[a])
        if off.any():
            k = int(np.argmax(off))
            hc.fail(f'event {k} of hypo= starts off the grid of ttp= in {name}: {tab[k, a]:g} m is not within '
                    f'{lo[a]:g} to {hi[a]:g} m')
    zb   = -lo[2]                                           # [m] depth of the last node
    deep = [z for z in zs if z > zb + eps[2]]
    if deep:
        hc.fail(f'zstarts= holds a start off the grid of ttp= in depth: {deep[0]:g} m is below its last node '
                f'at {zb:g} m')
    off = tab[:, 2] > zb + eps[2]
    if cat and off.any():
        k = int(np.argmax(off))
        hc.fail(f'event {k} of hypo= starts off the grid of ttp= in depth: {tab[k, 2]:g} m is below its last '
                f'node at {zb:g} m')
    gone = ~np.isfinite(model.z_top(tab[:, 0], tab[:, 1]))
    if gone.any():
        k = int(np.argmax(gone))
        hc.fail(f'event {k} of hypo= starts over a column of ground= with no ground, at x = {tab[k, 0]:g} m '
                f'and y = {tab[k, 1]:g} m')


def run(picks, *, ttp=None, tts=None, vpvs=None, ground=None, hypo=None, zstarts=None,
        catalog=True, tol=0.002, maxiter=20, steptol=5.0, rwfrom=3, biweight=4.685,
        madfloor=0.1, below=25.0, maxstep=500.0, h=50.0, air=0.0, boot=None):
    '''
    Absolute earthquake locations in 3D travel-time fields, from one
    start or several.

    Args:
        picks    (str or Store): the picks: n1 = 5 (event, station, phase 0 P or 1 S, travel time [s], uncertainty [s]), n2 = picks
        ttp      (str or Store): the P travel-time fields ttfield wrote: depth, x, y, station on axes 1 to 4
        tts      (str or Store): the S travel-time fields, the grid and stations of ttp; none when None
        vpvs     (float):        S times as this times the P times when there is no tts; off when None
        ground   (str or Store): the velocity cube the fields were made from, for its ground surface
        hypo     (str or Store): the start positions: n1 at least 3 (x, y, depth [m]), one column per event, or
                                 one column for every event, said in one line
        zstarts  (list):         start depths [m]; none when None
        catalog  (bool):         with zstarts, also start from hypo's own depths, the last start
        tol      (float):        with zstarts, the misfit within which of the best a start bounds the depth range [s]
        maxiter  (int):          Gauss-Newton iterations at most
        steptol  (float):        an event has converged when its full step is shorter than this after the reweighting began [m]
        rwfrom   (int):          the iteration from which the biweight reweights the picks
        biweight (float):        the biweight's cutoff in normalised median absolute deviations
        madfloor (float):        the floor on the normalised median absolute deviation of the weighted residuals
        below    (float):        the least depth below the ground surface an event may take [m]; the last node of the fields where they end above it, and refused when deeper than the fields under every column
        maxstep  (float):        a longer step is shortened to this [m]
        h        (float):        the step of the travel-time gradient's differences [m]
        air      (float):        a node of ground whose velocity is at most this, or not finite, is air [m/s]
        boot     (int):          a bootstrap replicate: each event's picks drawn with replacement under this seed, each pick weighed by its count (sect. 4 item 9); the full data when None

    Returns:
        (dict): out, the locations, float32, n1 = 13 (x, y, depth, tau, rms, misfit, nused, niter, conv, clamped, start, zshallow, zdeep), events on axis 2, hypoloc_columns naming them and hypoloc_boot the seed of a replicate; then residout, each pick's residual at its event's kept solution [s], float32, picks on axis 1; both float64 when picks, ttp or tts is double (ground and hypo do not decide)

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(ttp=None if ttp is None else cliargs.name_of(ttp),
                tts=None if tts is None else cliargs.name_of(tts), vpvs=vpvs,
                ground=None if ground is None else cliargs.name_of(ground),
                hypo=None if hypo is None else cliargs.name_of(hypo),
                zstarts=None if zstarts is None else [float(z) for z in np.atleast_1d(zstarts)],
                catalog=bool(catalog), tol=tol, maxiter=maxiter, steptol=steptol, rwfrom=rwfrom,
                biweight=biweight, madfloor=madfloor, below=below, maxstep=maxstep, h=h, air=air,
                boot=boot)
    with refusals(PROG), contextlib.ExitStack() as stack:
        path = input_paths(stack, PROG)
        if hypo is None:
            hc.fail('hypo= must be given, the start positions')
        air = float(air)
        par = loc_par(maxiter, steptol, rwfrom, biweight, below, maxstep, madfloor)
        tol = float(tol)
        cat = bool(catalog)
        zs  = [] if zstarts is None else list(call['zstarts'])
        if not zs and not cat:
            hc.fail('catalog=n needs zstarts=: there would be no start')
        if not tol >= 0:
            hc.fail('tol= must not be negative')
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
        ## next to the ground surface the vertical derivative is read from the ground, sect. 4 item 1
        model.onesided = True
        pk    = hc.read_picks(path(picks, 'picks'), model)
        tab   = hc.read_table(path(hypo, 'hypo'), 3, 'hypo=')
        ## what the depths are counted from: the tables that say must agree, and the output says it (#713)
        ref   = vref.gather([('ground', ground), ('ttp', ttp), ('tts', tts), ('hypo', hypo)], hc.fail)
        ## one start serves every event the picks name: a flow knows how
        ## many events stalta found only once it has run (#505)
        if len(tab) == 1 and pk['iev'].max() >= 1:
            tab = np.repeat(tab, int(pk['iev'].max()) + 1, axis=0)
            cliargs.notes(PROG).info(f'hypo= holds one start, taken for each of the {len(tab)} events '
                                     f'the picks name')
        n_ev  = len(tab)
        if pk['iev'].max() >= n_ev:
            hc.fail(f'the picks name event {pk["iev"].max()}, beyond the {n_ev} of hypo=')
        npk  = np.bincount(pk['iev'], minlength=n_ev)
        if (npk < 4).any():
            k = int(np.argmax(npk < 4))
            hc.fail(f'event {k} has {npk[k]} pick{"" if npk[k] == 1 else "s"}: every event of hypo= needs four, '
                    'one for each unknown')
        ## two stations give two distances and leave a circle, whatever the count of their picks
        nst  = np.bincount(np.unique(pk['iev'] * model.fp.nsta + pk['ista']) // model.fp.nsta, minlength=n_ev)
        if (nst < 3).any():
            k = int(np.argmax(nst < 3))
            hc.fail(f'event {k} has picks at {nst[k]} station{"" if nst[k] == 1 else "s"}: every event of hypo= needs '
                    'three')
        check_starts(model, tab, zs, cat)
        xy     = tab[:, :2]
        starts = [np.full(n_ev, -z) for z in zs] + ([-tab[:, 2]] if cat else [])
        mult   = None if boot is None else hc.boot_mult(pk['iev'], n_ev, boot)
        res    = hc.locate_multi(model, pk, xy, starts, par, n_ev, tol, mult)
        odt    = data_type(picks, ttp, tts)
        p   = res['pos']
        row = np.stack([p[:, 0], p[:, 1], -p[:, 2], res['tau'], res['rms_s'], res['misfit_s'],
                        res['n_used'], res['n_iter'], res['conv'], res['clamped'], res['start'],
                        -res['z_hi'], -res['z_lo']], -1)
        hc.finite_rows(row)
        ## a solution on the face of a column with no ground, on neither a face of the grid nor the ground limit,
        ## is held there: counted as ddreloc counts it (#470, #489)
        blo, bhi, eps = hc.grid_box(model)
        zl   = hc.ground_limit(model, p[:, 0], p[:, 1], par['below_m'])
        face = (((np.abs(p[:, :2] - blo[:2]) <= eps[:2]) | (np.abs(p[:, :2] - bhi[:2]) <= eps[:2])).any(axis=1)
                | (np.abs(p[:, 2] - blo[2]) <= eps[2]))
        lim  = ~face & np.isfinite(zl) & (p[:, 2] >= zl - eps[2])
        vfac = ~face & ~lim & model.on_face(p[:, 0], p[:, 1])
    line = cliargs.stamp_call(PROG, call, [picks])
    axes = [rsf.Axis(NCOL, 1.0, 0.0, None, None), rsf.Axis(n_ev, 1.0, 0.0, 'Event', None)]
    keys = {'hypoloc_columns': 'x,y,depth,tau,rms,misfit,nused,niter,conv,clamped,start,zshallow,zdeep',
            'vertical': 'depth', **vref.keys(ref)}
    if boot is not None:
        keys['hypoloc_boot'] = str(boot)
    rng  = -res['z_lo'] - -res['z_hi']
    msg  = (f'{n_ev} events, {len(pk["tt"])} picks, {len(starts)} start{"s" if len(starts) > 1 else ""}; converged {int(res["conv"].sum())}, '
            f'median misfit {np.median(res["misfit_s"]):.4f} s')
    if res['void'].any():
        msg += f'; {int(res["void"].sum())} beside a column with no ground, not marked converged'
    if vfac.any():
        msg += f'; {int(vfac.sum())} held on the face of a column with no ground'
    if len(starts) > 1:
        msg += f'; systematic depth range median {np.median(rng):.0f} m, over 100 m for {int((rng > 100).sum())}'
    log.info(msg)
    if odt == '=f4':
        return {'out': store.MemoryStore(row.astype('=f4'), axes, header=keys, history=[line]),
                'residout': store.MemoryStore(res['resid'].astype('=f4'),
                                              [rsf.Axis(len(pk['tt']), 1.0, 0.0, 'Pick', None)],
                                              history=[line])}
    ## a double input (issue #195): both outputs in double. the float lines above keep their text and
    ## their line numbers, so that a warning numpy prints for float input is as before
    return {'out': store.MemoryStore(row, axes, header=keys, history=[line]),
            'residout': store.MemoryStore(res['resid'], [rsf.Axis(len(pk['tt']), 1.0, 0.0, 'Pick', None)],
                                          history=[line])}


def data_type(*srcs):
    '''
    The type the outputs are written in (issue #195): float64 when any
    data input given, a path or a store, holds double, float32
    otherwise, as corrpairs.out_type judges a store. A table is not
    passed: it does not decide.

    Args:
        srcs (str or Store): the data inputs, None for one not given

    Returns:
        (str): '=f8' or '=f4'
    '''
    dts = [rsf.open(s).dtype if isinstance(s, (str, os.PathLike))
           else np.dtype(s.dtype) if hasattr(s, 'dtype') else np.asarray(s.array).dtype
           for s in srcs if s is not None]
    return '=f8' if any(d.kind == 'f' and d.itemsize == 8 for d in dts) else '=f4'


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=hc.fail, doc=__doc__, tool=PROG)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) != 1:
            hc.fail('one picks table, named: the input is read whole')
        if out in (None, '-', ''):
            hc.fail('the locations are written to a named file: out=hypo.rsf or a second positional')
        kw = {k: opt[k] for k in ('ttp', 'tts', 'ground', 'hypo') if k in opt}
        kw.update({k: (getf(opt, k) if how == 'f' else geti(opt, k, None))
                   for k, how in NUMBERS if k in opt})
        if opt.get('boot') not in (None, ''):
            kw['boot'] = geti(opt, 'boot', None)
        if 'catalog' in opt:
            kw['catalog'] = opt['catalog'].lower() in ('y', '1', 'true', 'yes')
        if opt.get('zstarts'):
            try:
                kw['zstarts'] = [float(v) for v in opt['zstarts'].split(',')]
            except ValueError:
                hc.fail(f'zstarts= takes a comma list of depths, not {opt["zstarts"]!r}')
        kw.update({k: getf(opt, k) for k in ('vpvs', 'h') if k in opt})
        with cliargs.notes_on_stderr(PROG):
            res = run(files[0], **kw)
        line = cliargs.stamp(PROG, opt, files)
        store.write(out, res['out'], history=line, pack=pack)
        if opt.get('residout'):
            store.write(opt['residout'], res['residout'], history=line, pack=pack)
        return 0
    except (OSError, ToolError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
