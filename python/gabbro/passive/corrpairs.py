# the station pairs of a correlation volume, their band and envelope, shared by pairasym and backproject.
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
# Algorithm:  after Girard (2026), Kilauea_ambient SRCTEST scripts
#             src_asym.py and backproject.py, a maintainer's program.
'''
the station pairs of a correlation volume, docs/specs/source-location-v1.md
sect. 2, and the band and envelope of sect. 3 items 1 and 2, shared by
pairasym and backproject; the source grid of sect. 2, shared by
srclocate and backproject; and the progress line of a long run. numpy
only.
'''
import os
import sys
import time
from pathlib import Path

import numpy as np

from ..io import rsf


def open_input(name, scratch, fail):
    '''the named file, or stdin spooled to a file in scratch; real data only.'''
    if name not in (None, '-'):
        f = rsf.open(name)
        real_data(f, name, fail)
        return f
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    spool = Path(scratch) / 'stdin.rsf'
    spool.write_bytes(sys.stdin.buffer.read())
    f = rsf.open(spool)
    real_data(f, 'stdin', fail)
    return f


def real_data(f, name, fail):
    '''refuse a complex file, whose imaginary part a cast to real would drop (D16).'''
    if f.data_format == 'native_complex':
        fail(f'{name} holds complex data; the tool reads real data (float, double or int)')


def read_block(vol, opt, fail):
    '''
    One block of a time-domain correlation volume, as pickdisp reads it.

    Args:
        vol  (rsf file): lag, receiver, master, block axes
        opt  (dict):     the parsed options, for block=
        fail (callable): raises the tool's error

    Returns:
        tuple: data [master, receiver, lag], o1 [s], d1 [s]
    '''
    ax = vol.axes
    if len(ax) < 3:
        fail('the volume needs lag, receiver, and master axes')
    n1, n2, n3 = ax[0].n, ax[1].n, ax[2].n
    nblk = int(np.prod([a.n for a in ax[3:]])) if len(ax) > 3 else 1
    if n3 != n2:
        fail(f'every station must be a master: n3={n3} but n2={n2}')
    if ax[0].d <= 0 or ax[0].o >= 0:
        fail('axis 1 must be lag with o1 < 0 and d1 > 0, as xcorr domain=time writes')
    names = vol.header.get('xcorr_blocks')
    names = [s.strip() for s in names.split(',')] if names else None
    blk   = opt.get('block', 'ZZ' if names else '0')
    if names and blk in names:
        ib = names.index(blk)
    else:
        try:
            ib = int(blk)
        except ValueError:
            fail(f'block={blk} is not among {names}')
    if not (0 <= ib < nblk):
        fail(f'block index {ib} outside {nblk} blocks')
    data = np.asarray(vol.array).reshape(nblk, n3, n2, n1)[ib]
    return data, float(ax[0].o), float(ax[0].d)


def as_pairs(f, key, name, fail):
    '''
    The values of a table of pairs, recs= or ref=, as [n, 2] in the
    file's own type (D14): a table of two axes or more has n1 = 2, one
    pair per column, and one axis of an even count is read as pairs in
    order. Trailing axes of one sample do not count.

    Args:
        f    (rsf file): the table
        key  (str):      its parameter, recs or ref
        name (str):      the file as given
        fail (callable): raises the tool's error

    Returns:
        array: the pairs [n, 2]
    '''
    shp = list(f.rsf_shape)
    while len(shp) > 1 and shp[-1] == 1:
        shp.pop()
    if len(shp) > 1 and shp[0] != 2:
        fail(f'{key}={name} has n1={shp[0]}, where a table of two axes takes n1 = 2, '
             f'one pair per column')
    if len(shp) == 1 and shp[0] % 2:
        fail(f'{key}={name} holds {shp[0]} values on one axis, an odd count, which is not '
             f'a list of pairs')
    return np.asarray(f.array).reshape(-1, 2)


def read_recs(path, nrec, fail):
    '''station coordinates [nrec, 2] in metres from recs=, float64.'''
    recs = rsf.open(path)
    real_data(recs, f'recs={path}', fail)
    xy   = np.asarray(as_pairs(recs, 'recs', path, fail), dtype='=f8')
    if nrec is not None and xy.shape[0] != nrec:
        fail(f'recs= holds {xy.shape[0]} stations for {nrec} receivers')
    return xy


def finite_recs(xy, path, fail):
    '''refuse a station whose coordinates are not finite, which no grid holds (D15).'''
    bad = np.nonzero(~np.isfinite(xy).all(axis=1))[0]
    if len(bad):
        k    = int(bad[0])
        more = f', and {len(bad) - 1} more station(s) are not either' if len(bad) > 1 else ''
        fail(f'station {k} of recs={path} is at ({xy[k, 0]:g}, {xy[k, 1]:g}), not a finite '
             f'place{more}')


def pair_list(xy, dmin, dmax):
    '''
    Every pair (m, r) with r > m and dmin <= d <= dmax, in (master,
    receiver) order, pickdisp's.

    Args:
        xy   (array): station coordinates [n, 2], metres
        dmin (float): shortest distance kept [m]
        dmax (float): longest distance kept [m]

    Returns:
        tuple: master, receiver (int arrays), distance [m]
    '''
    im, ir = np.triu_indices(len(xy), 1)
    d      = np.hypot(xy[ir, 0] - xy[im, 0], xy[ir, 1] - xy[im, 1])
    keep   = (d >= dmin) & (d <= dmax)
    return im[keep], ir[keep], d[keep]


def band_window(nfft, dt, flo, fhi, taper):
    '''
    The cosine-tapered band of sect. 3 item 1 on the rfft frequency axis.

    Args:
        nfft  (int):   transform length
        dt    (float): sample interval [s]
        flo   (float): low corner [Hz]
        fhi   (float): high corner [Hz]
        taper (float): fractional width of each corner's taper

    Returns:
        array: window [nfft // 2 + 1]
    '''
    f      = np.fft.rfftfreq(nfft, dt)
    w      = np.zeros_like(f)
    lo, hi = flo * (1 - taper), fhi * (1 + taper)
    w[(f >= flo) & (f <= fhi)] = 1.0
    m      = (f >= lo) & (f < flo)
    w[m]   = 0.5 * (1 - np.cos(np.pi * (f[m] - lo) / (flo - lo)))
    m      = (f > fhi) & (f <= hi)
    w[m]   = 0.5 * (1 + np.cos(np.pi * (f[m] - fhi) / (hi - fhi)))
    return w


def band_check(win, nfft, dt, flo, fhi, taper, fail):
    '''refuse a band whose window is zero at every frequency of the transform (D12).'''
    if not win.any():
        fail(f'the band flo={flo:g} to fhi={fhi:g} Hz, taper={taper:g}, holds no frequency of the '
             f'transform, which has one every {1.0 / (nfft * dt):g} Hz: there is nothing to measure')


def nfft_of(n1):
    '''the smallest power of two not below 2 n1.'''
    return 1 << int(np.ceil(np.log2(2 * n1)))


def band_envelope(x, nfft, win):
    '''
    The band-passed traces and their envelopes, sect. 3 items 1 and 2.

    Args:
        x    (array): traces [ntr, n1], float64
        nfft (int):   transform length
        win  (array): band window from band_window

    Returns:
        tuple: band-passed traces, envelopes, both [ntr, n1]
    '''
    n1  = x.shape[1]
    xb  = np.fft.irfft(np.fft.rfft(x, nfft, axis=1) * win, nfft, axis=1)[:, :n1]
    spc = np.fft.fft(xb, nfft, axis=1)
    spc[:, 1:nfft // 2] *= 2.0
    spc[:, nfft // 2 + 1:] = 0.0
    env = np.abs(np.fft.ifft(spc, axis=1)[:, :n1])
    return xb, env


def ratio(num, den):
    '''
    num over den with no floor under den, so that the quotient is the
    same at every scale of the volume; zero where den is zero (sect. 3
    items 3, 4 and 7, D7).

    Args:
        num (array): numerators, float64
        den (array): divisors, never negative, broadcast against num

    Returns:
        array: the quotients, float64
    '''
    num, den = np.broadcast_arrays(num, den)
    out      = np.zeros(num.shape)
    np.divide(num, den, out=out, where=den != 0)
    return out


def source_grid(xy, dx, dy, margin, fail):
    '''the grid nodes of sect. 2: the stations' extent plus margin=, np.arange.'''
    gx = np.arange(xy[:, 0].min() - margin, xy[:, 0].max() + margin, dx)
    gy = np.arange(xy[:, 1].min() - margin, xy[:, 1].max() + margin, dy)
    if gx.size == 0 or gy.size == 0:
        fail('the grid holds no node: the stations span no width along '
             'one axis; give margin=')
    return gx, gy


def signs_of(opt, fail):
    '''sign= as the list of lag signs to scan, +1 first.'''
    s = opt.get('sign', '1')
    if s in ('1', '+1'):
        return [1.0]
    if s == '-1':
        return [-1.0]
    if s == 'both':
        return [1.0, -1.0]
    fail(f'sign={s} is not 1, -1, or both')


class Progress:
    '''
    The progress of a long run on stderr: a line per step under
    verbose=, one updating line when stderr is a terminal, nothing
    otherwise (arraybeam's rule). A fraction of the run is reported
    at most once a second.
    '''

    def __init__(self, prog, unit, total, verbose):
        self.prog  = prog
        self.unit  = unit
        self.total = total
        self.mode  = 1 if verbose else (2 if os.isatty(2) else 0)
        self.t0    = time.monotonic()
        self.last  = -1.0

    def step(self, done):
        if self.mode == 0:
            return
        now = time.monotonic()
        if done < self.total and self.last >= 0 and now - self.last < 1.0:
            return
        self.last = now
        took = now - self.t0
        left = took * (self.total - done) / done if done > 0 else 0.0
        head = '\r' if self.mode == 2 else ''
        tail = '      ' + ('\n' if done >= self.total else '') if self.mode == 2 else '\n'
        sys.stderr.write(f'{head}{self.prog}: {done} of {self.total} {self.unit}, '
                         f'{took:.0f} s elapsed, about {left:.0f} s left{tail}')
        sys.stderr.flush()
