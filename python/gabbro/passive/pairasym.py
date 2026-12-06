# the pairasym tool: causal against acausal energy, peak lag and apparent velocity of every station pair.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
# Algorithm:  after Girard (2026), Kilauea_ambient SRCTEST script
#             src_asym.py, a maintainer's program; the causal and
#             acausal energy after Stehly, Campillo and Shapiro (2006),
#             Journal of Geophysical Research 111:B10306,
#             doi:10.1029/2005JB004237.
'''
the pairasym tool: docs/specs/source-location-v1.md sect. 3 items 1
to 4.

run() is the tool: typed arguments in, the table out as a store held
in memory (ADR 0046, the amendment of 2026-12-01). main(argv) is its
command line, which the C shim (tools/pairasym) execs after
validating the call against the registry: it parses, calls run() and
writes. Per station pair the correlation is band passed, its envelope
formed, and the envelope energy on each side of zero lag inside a
velocity window compared; the largest envelope peak inside either
window gives the peak lag and the apparent velocity, and its ratio to
the rms of the band-passed trace beyond the window the
signal-to-noise ratio. A diffuse field scatters the asymmetries about
zero; a dominant source makes pairs one-sided, the sign following its
direction. numpy only.

run() reports the pairs it drops and the summary on the logger at
INFO, and its progress at DEBUG; the command line prints the first
always, the summary once the table is written, and the second with
verbose=y or on a terminal.
'''
import sys
import tempfile

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io import store
from . import corrpairs as cp

PROG   = 'pairasym'
FIELDS = ('master', 'receiver', 'distance', 'asymmetry', 'peak lag',
          'apparent velocity', 'snr', 'causal energy', 'acausal energy')
EDGE   = 1e-9       # [samples] a window edge this near a sample is on it (D8)
FLOATS = ('flo', 'fhi', 'vlo', 'vhi', 'taper', 'dmin', 'dmax', 'guard')

fail = cp.refusal(PROG)


def getf(opt, name, default=None):
    if name not in opt:
        if default is None:
            fail(f'{name}= must be given')
        return default
    try:
        return float(opt[name])
    except ValueError:
        fail(f'{name}= takes a number, not {opt[name]!r}')


def geti(opt, name, default):
    if name not in opt:
        return default
    try:
        return int(opt[name])
    except ValueError:
        fail(f'{name}= takes an integer, not {opt[name]!r}')


## ---- the numerics, a pure function the reference test repeats ----------

def windows(r, lag, dt, vlo, vhi):
    '''
    The causal and acausal windows of sect. 3 item 3 as masks over the
    lag samples, each the mirror of the other about the centre: the
    sample, or the half sample, nearest zero lag.

    Args:
        r   (array): pair distances [npair], metres
        lag (array): lags [n1], seconds
        dt  (float): lag interval [s]
        vlo (float): slow edge of the window [m/s]
        vhi (float): fast edge of the window [m/s]

    Returns:
        tuple: causal, acausal (bool) [npair, n1]
    '''
    ## samples from the centre: whole or half numbers, exact, so that
    ## -j is the mirror sample's and both masks see the same edges
    j   = (np.arange(len(lag)) - 0.5 * np.rint(-2.0 * lag[0] / dt))[None, :]
    klo = (r / (vhi * dt))[:, None] - EDGE
    khi = (r / (vlo * dt))[:, None] + EDGE
    wp  = (j >= klo) & (j <= khi)
    wn  = (-j >= klo) & (-j <= khi)
    return wp, wn


def measure(x, r, lag, dt, win, nfft, vlo, vhi, guard, nnoise):
    '''
    The measurements of sect. 3 items 3 and 4 for the pairs of one master.

    Args:
        x      (array): correlations [npair, n1], float64
        r      (array): pair distances [npair], metres
        lag    (array): lags [n1], seconds
        dt     (float): lag interval [s]
        win    (array): band window, cp.band_window
        nfft   (int):   transform length, cp.nfft_of
        vlo    (float): slow edge of the window [m/s]
        vhi    (float): fast edge of the window [m/s]
        guard  (float): gap beyond the window's slow edge before the noise [s]
        nnoise (int):   fewest noise samples for a ratio

    Returns:
        tuple: npos, nneg (samples of the volume in the causal and in
               the acausal window), asym, tpk [s], vapp [m/s], snr,
               epos, eneg
    '''
    xb, env = cp.band_envelope(x, nfft, win)
    e2      = env ** 2
    thi     = (r / vlo)[:, None]
    wp, wn  = windows(r, lag, dt, vlo, vhi)
    epos    = (e2 * wp).sum(1)
    eneg    = (e2 * wn).sum(1)
    both    = wp | wn
    ipk     = np.where(both, env, -1.0).argmax(1)
    tpk     = lag[ipk]
    pk      = env[np.arange(len(r)), ipk]
    far     = np.abs(lag[None, :]) > thi + guard
    nfar    = far.sum(1)
    noise   = np.sqrt((xb ** 2 * far).sum(1) / np.maximum(nfar, 1))
    snr     = np.where(nfar >= nnoise, cp.ratio(pk, noise), 0.0)
    asym    = cp.ratio(epos - eneg, epos + eneg)
    vapp    = r / np.maximum(np.abs(tpk), dt)
    return wp.sum(1), wn.sum(1), asym, tpk, vapp, snr, epos, eneg


def run(vol, *, recs=None, block=None, flo=None, fhi=None, vlo=None, vhi=None, taper=0.1,
        dmin=0.0, dmax=None, guard=2.0, nnoise=10):
    '''
    Causal against acausal energy, peak lag and apparent velocity of
    every station pair of a correlation volume.

    Args:
        vol    (str or Store): the correlation volume: lag on axis 1 [s], receiver on axis 2, master on axis 3, blocks above, real data
        recs   (str or Store): the stations: x, y [m] per column, n1 = 2
        block  (str):          the block measured, by name from xcorr_blocks= or by index; ZZ, the only block, or 0 when None
        flo    (float):        the low corner of the band [Hz]
        fhi    (float):        the high corner of the band [Hz], below the Nyquist frequency
        vlo    (float):        the slow edge of the velocity window [m/s]
        vhi    (float):        the fast edge of the velocity window [m/s]
        taper  (float):        the fractional width of each corner's cosine taper
        dmin   (float):        the shortest pair distance kept [m]
        dmax   (float):        the longest pair distance kept [m]; no limit when None
        guard  (float):        the gap beyond the window's slow edge before the noise [s]
        nnoise (int):          the fewest noise samples for a signal-to-noise ratio

    Returns:
        (MemoryStore): float32, float64 when the volume is double, n1 = 9 (master, receiver, distance, asymmetry, peak lag, apparent velocity, snr, causal energy, acausal energy), one pair per row

    Raises:
        ToolError: the refusal the command line prints
    '''
    log  = cliargs.notes(PROG)
    call = dict(recs=None if recs is None else cliargs.name_of(recs), block=block, flo=flo,
                fhi=fhi, vlo=vlo, vhi=vhi, taper=taper, dmin=dmin, dmax=dmax, guard=guard,
                nnoise=nnoise)
    for name, val in (('recs', recs), ('flo', flo), ('fhi', fhi), ('vlo', vlo), ('vhi', vhi)):
        if val is None:
            fail(f'{name}= must be given')
    flo, fhi, vlo, vhi = float(flo), float(fhi), float(vlo), float(vhi)
    taper  = float(taper)
    dmin   = float(dmin)
    dmax   = np.inf if dmax is None else float(dmax)
    guard  = float(guard)
    nnoise = int(nnoise)
    if not (0 < flo < fhi):
        fail('need 0 < flo < fhi')
    if not (0 < vlo < vhi):
        fail('need 0 < vlo < vhi: vlo= is the slow edge of the window')
    if not (0 < taper < 1):
        fail('need 0 < taper < 1')
    if dmin < 0 or dmax < dmin or guard < 0 or nnoise < 1:
        fail('need 0 <= dmin <= dmax, guard >= 0 and nnoise >= 1')

    src           = cp.volume(vol, fail)
    data, o1, dt  = cp.read_block(src, block, fail)
    nrec, n1      = data.shape[1], data.shape[2]
    xy            = cp.read_recs(recs, nrec, fail)
    im, ir, d     = cp.pair_list(xy, dmin, dmax)
    ## a station that is not at a finite place has no distance to
    ## measure: its pairs are dropped and counted (D15)
    fin           = np.isfinite(xy).all(axis=1)
    if not fin.all():
        bad    = np.nonzero(~fin)[0]
        i0, i1 = np.triu_indices(len(xy), 1)
        log.info(f'{int((~(fin[i0] & fin[i1])).sum())} pair(s) of '
                 f'station{"s" if len(bad) > 1 else ""} {", ".join(str(k) for k in bad)}, '
                 f'whose coordinates are not finite, dropped')
        keep      = fin[im] & fin[ir]
        im, ir, d = im[keep], ir[keep], d[keep]
    same          = d <= 0
    if same.any():
        log.info(f'{int(same.sum())} pair(s) of stations at one point dropped')
        im, ir, d = im[~same], ir[~same], d[~same]
    if fhi >= 0.5 / dt:
        fail(f'fhi={fhi:g} is not below the Nyquist frequency {0.5 / dt:g} Hz')
    lag  = o1 + dt * np.arange(n1)
    nfft = cp.nfft_of(n1)
    win  = cp.band_window(nfft, dt, flo, fhi, taper)
    cp.band_check(win, nfft, dt, flo, fhi, taper, fail)
    rows = []
    masters = np.unique(im)
    prog = cp.Progress(PROG, 'masters', len(masters), log)
    prog.step(0)
    nempty = 0
    ncut   = 0
    for k, m in enumerate(masters):
        sel = np.nonzero(im == m)[0]
        x   = np.array(data[m, ir[sel], :], dtype='=f8')
        npos, nneg, asym, tpk, vapp, snr, epos, eneg = measure(
            x, d[sel], lag, dt, win, nfft, vlo, vhi, guard, nnoise)
        ## the windows are mirrors, so they hold the same lags of
        ## the volume when they hold as many of its samples (D9)
        nempty += int((npos + nneg == 0).sum())
        ncut   += int((npos != nneg).sum())
        v = np.nonzero((npos == nneg) & (npos > 0))[0]
        rows.append(np.column_stack([
            np.full(len(v), m, dtype='=f8'), ir[sel][v].astype('=f8'), d[sel][v],
            asym[v], tpk[v], vapp[v], snr[v], epos[v], eneg[v]]))
        prog.step(k + 1)
    tab = np.vstack(rows) if rows else np.zeros((0, 9))
    if nempty:
        log.info(f'{nempty} pair(s) whose window holds no lag of the volume dropped')
    if ncut:
        log.info(f'{ncut} pair(s) whose two windows do not hold the same lags of the volume dropped')
    if len(tab) == 0:
        fail('no pair to measure: check dmin=, dmax= and the window')
    axes = [rsf.Axis(9, 1.0, 0.0, None, None), rsf.Axis(len(tab), 1.0, 0.0, 'Pair', None)]
    arr  = tab
    if cp.out_type(src) == '=f4':
        arr  = tab.astype('=f4')
    a    = tab[:, 3]
    log.info(f'{len(tab)} pairs, {flo:g} to {fhi:g} Hz: median |asymmetry| '
             f'{np.median(np.abs(a)):.3f}, {100 * (np.abs(a) >= 0.5).mean():.1f} percent '
             f'with |asymmetry| >= 0.5, median apparent velocity '
             f'{np.median(tab[:, 5]):.0f} m/s', extra=cp.CLOSING)
    line = cliargs.stamp_call(PROG, call, [vol])
    return store.MemoryStore(arr, axes, history=[line])


def main(argv):
    try:
        opt, pos = cliargs.parse_args(argv, fail=fail, doc=__doc__, tool=PROG)
        pack  = True if opt.get('pack', 'n').lower() in ('y', '1', 'true') else None
        verb  = opt.get('verbose', 'n').lower() in ('y', '1', 'true')
        files = [opt['input']] if opt.get('input') else []
        files += pos
        out   = opt.get('out', opt.get('output'))
        if out is None and len(files) > 1:
            out = files.pop()
        if len(files) > 1:
            fail(f'one correlation volume; got {len(files)}')
        if 'recs' not in opt:
            fail('recs= must be given')
        if out in (None, '-', ''):
            fail('the table is written to a named file: out=table.rsf or a '
                 'second positional')
        kw = {name: opt[name] for name in ('recs', 'block') if name in opt}
        kw.update({name: getf(opt, name) for name in FLOATS if name in opt})
        if 'nnoise' in opt:
            kw['nnoise'] = geti(opt, 'nnoise', None)
        with tempfile.TemporaryDirectory(prefix='gb-pairasym-') as scratch, \
                cp.notes_on_stderr(PROG, verb):
            name = files[0] if files else None
            src  = name if name not in (None, '-') else \
                cp.Piped(lambda: cp.open_input(None, scratch, fail))
            res  = run(src, **kw)
            store.write(out, res, history=cliargs.stamp(PROG, opt, files), pack=pack)
        return 0
    except (ToolError, OSError, rsf.RsfError) as e:
        print(f'{PROG}: {e}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
