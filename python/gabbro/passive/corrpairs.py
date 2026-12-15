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
srclocate and backproject; and the progress of a long run. numpy
only.

pairasym, srclocate and backproject are functions first (ADR 0046,
the amendment of 2026-12-01): their run() refuses through
refusal(prog), which raises gabbro.ToolError, reads each input and
each table through volume() and read_recs(), which take a path or a
store, and reports its progress on the tool's logger (Progress);
main(argv) hands run() a piped input as a Piped store, which spools
it with open_input() through rsf.spool_stdin when run() first reads
it, and prints the notes and the progress with notes_on_stderr().
'''
import contextlib
import logging
import os
import sys
import time

import numpy as np

from .. import ToolError, cliargs
from ..io import rsf
from ..io.store import Store, as_store


def refusal(prog):
    '''the refusal of a tool's function: fail(msg) raises ToolError
    with the sentence the command line prints after the tool's name.'''
    def fail(msg):
        raise ToolError(prog, msg)
    return fail


def open_input(name, scratch, fail):
    '''the named file, or stdin spooled to a file in scratch; real data only.'''
    if name not in (None, '-'):
        f = rsf.open(name)
        real_data(f, name, fail)
        return f
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    f = rsf.spool_stdin(scratch)
    real_data(f, 'stdin', fail)
    return f


def volume(src, fail):
    '''the store behind a function's input, a path or a store; real data only.'''
    f = as_store(src)
    real_data(f, cliargs.name_of(src), fail)
    return f


class Piped(Store):
    '''
    stdin as main(argv) hands it to run(): a store that opens itself
    with opener() the first time run() reads it. run() checks its
    parameters first, so a bad parameter is refused before a piped
    input is spooled, and an input that is missing is refused after
    the parameters, in the order of the command line before ADR 0046.
    '''

    path = None

    def __init__(self, opener):
        self._opener = opener
        self._file   = None

    def _opened(self):
        if self._file is None:
            self._file = self._opener()
        return self._file

    axes      = property(lambda self: self._opened().axes)
    shape     = property(lambda self: self._opened().shape)
    rsf_shape = property(lambda self: self._opened().rsf_shape)
    header    = property(lambda self: self._opened().header)
    history   = property(lambda self: self._opened().history)
    array     = property(lambda self: self._opened().array)
    dtype     = property(lambda self: self._opened().dtype)


def real_data(f, name, fail):
    '''refuse a complex file, whose imaginary part a cast to real would drop (D16).'''
    if np.dtype(f.dtype).kind == 'c':
        fail(f'{name} holds complex data; the tool reads real data (float, double or int)')


def read_block(vol, block, fail):
    '''
    One block of a time-domain correlation volume, as pickdisp reads it.

    Args:
        vol   (Store):    lag, receiver, master, block axes
        block (str):      the block, by name or index; None for ZZ, the only block, or 0
        fail  (callable): raises the tool's error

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
    ib, _ = block_of(vol, block, nblk, fail)
    data  = np.asarray(vol.array).reshape(nblk, n3, n2, n1)[ib]
    return data, float(ax[0].o), float(ax[0].d)


def transverse_sign(vol, name, log):
    '''
    The sign the block named name takes from the transverse's handedness
    (docs/specs/surface-wave-v1.md D6, issue #69): a block of one T index
    (RT, TR, ZT, TZ, TP, PT) turns sign with T. xcorr takes T clockwise
    from R and says so in xcorr_transverse=; a volume that says
    counterclockwise is read negated, that convention's conversion, and
    one with another value or none is read as clockwise; each but
    clockwise says so in one line.

    Args:
        vol  (Store):  the volume
        name (str):    the block's name in xcorr_blocks=, None when it has no list
        log  (Logger): the tool's notes

    Returns:
        int: 1, or -1 where the block is read negated
    '''
    if name is None or len(name) != 2 or (name[0] == 'T') == (name[1] == 'T'):
        return 1
    val = vol.header.get('xcorr_transverse')
    val = None if val is None else str(val).strip('"')
    src = vol_name(vol)
    if val == 'clockwise':
        return 1
    if val == 'counterclockwise':
        log.info(f'{src} takes T counterclockwise from R (xcorr_transverse=counterclockwise), '
                 f'so block {name}, whose sign turns with T, is read negated, as T clockwise '
                 f'from R gives it')
        return -1
    if val is not None:
        log.info(f'{src} says xcorr_transverse={val}, neither clockwise nor counterclockwise, '
                 f'so block {name}, whose sign turns with T, is read with T clockwise from R, '
                 f'as xcorr writes it')
    else:
        log.info(f'{src} has no xcorr_transverse=, so block {name}, whose sign turns with T, '
                 f'is read with T clockwise from R, as xcorr writes it; a volume xcorr rotated '
                 f'before 2026-11-17 has T counterclockwise, which '
                 f'xcorr_transverse=counterclockwise in its header says')
    return 1


def vol_name(vol):
    '''the volume as a refusal names it: its path, or stdin.'''
    if isinstance(vol, Piped):
        return 'stdin'
    name = cliargs.name_of(vol)
    head, tail = os.path.split(name)
    if tail == 'stdin.rsf' and os.path.basename(head).startswith('gb-'):
        return 'stdin'
    return name


def block_of(vol, block, nblk, fail):
    '''
    The block block= picks, pickdisp's rule: by its name in
    xcorr_blocks= or by index. With no block= it is ZZ where the list
    names it, the only block of a volume of one block whatever its
    name (xcorr's single-component self), and block 0 where there is
    no list; several blocks with no ZZ are refused with the values to
    give (issue #270). A list whose count of names is not the count
    of blocks, as a window of axis 4 leaves, is refused (issue #368).

    Args:
        vol   (Store):    the volume, blocks on axis 4 and up
        block (str):      the block, by name or index; None for ZZ, the only block, or 0
        nblk  (int):      the count of blocks
        fail  (callable): raises the tool's error

    Returns:
        tuple: the block's index, and its name in xcorr_blocks= (None when the volume has no list)
    '''
    names = vol.header.get('xcorr_blocks')
    names = [s.strip() for s in names.split(',')] if names else None
    if names and len(names) != nblk:
        n4 = vol.axes[3].n if len(vol.axes) > 3 else 1
        fail(f'{vol_name(vol)} names {len(names)} blocks in xcorr_blocks= but holds {nblk} '
             f'(n4={n4}): the list no longer matches its blocks, as after a window of axis 4; '
             f'select the block with block= on the whole volume, or put xcorr_blocks= to '
             f'name the blocks kept')
    if block is None and names and 'ZZ' not in names:
        if nblk > 1:
            fail(f'block= is not given and the default ZZ is not among {",".join(names)}: '
                 f'give block= one of those names, or an index from 0 to {nblk - 1}')
        return 0, names[0]
    blk = ('ZZ' if names else '0') if block is None else str(block)
    if names and blk in names:
        ib = names.index(blk)
    else:
        try:
            ib = int(blk)
        except ValueError:
            fail(f'block={blk} is not among {names}')
    if not (0 <= ib < nblk):
        fail(f'block index {ib} outside {nblk} blocks')
    return ib, (names[ib] if names else None)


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
    '''station coordinates [nrec, 2] in metres from recs=, a path or a
    store, float64.'''
    name = cliargs.name_of(path)
    recs = as_store(path)
    real_data(recs, f'recs={name}', fail)
    xy   = np.asarray(as_pairs(recs, 'recs', name, fail), dtype='=f8')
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


def signs_of(sign, fail):
    '''sign= (1, -1 or both) as the list of lag signs to scan, +1 first.'''
    s = str(sign)
    if s in ('1', '+1'):
        return [1.0]
    if s == '-1':
        return [-1.0]
    if s == 'both':
        return [1.0, -1.0]
    fail(f'sign={s} is not 1, -1, or both')


class Progress:
    '''
    The progress of a long run, reported on the tool's logger at DEBUG
    when the logger takes DEBUG, a fraction of the run at most once a
    second (arraybeam's rule); notes_on_stderr() prints it.
    '''

    def __init__(self, prog, unit, total, log):
        self.prog  = prog
        self.unit  = unit
        self.total = total
        self.log   = log
        self.on    = log.isEnabledFor(logging.DEBUG)
        self.t0    = time.monotonic()
        self.last  = -1.0

    def step(self, done):
        if not self.on:
            return
        now = time.monotonic()
        if done < self.total and self.last >= 0 and now - self.last < 1.0:
            return
        self.last = now
        took = now - self.t0
        left = took * (self.total - done) / done if done > 0 else 0.0
        self.log.debug(f'{done} of {self.total} {self.unit}, {took:.0f} s elapsed, '
                       f'about {left:.0f} s left', extra={'last': done >= self.total})


class _Bar(logging.Handler):
    '''the progress as one updating line, for a terminal.'''

    def __init__(self, prog):
        super().__init__(level=logging.DEBUG)
        self.prog = prog
        self.addFilter(lambda r: r.levelno == logging.DEBUG)

    def emit(self, record):
        tail = '      ' + ('\n' if getattr(record, 'last', False) else '')
        sys.stderr.write(f'\r{self.prog}: {record.getMessage()}{tail}')
        sys.stderr.flush()


## the extra= of a closing note: the command line prints it once the
## result is written, and not at all when the write fails
CLOSING = {'closing': True}


@contextlib.contextmanager
def notes_on_stderr(prog, verbose):
    '''
    main(argv)'s wrap of run() and of the write of its result: the
    notes on stderr as the command line always printed them
    (cliargs.notes_on_stderr), a closing note (extra=CLOSING) once the
    block ends without an error; and the progress a line per step
    under verbose=, one updating line when stderr is a terminal,
    nothing otherwise.
    '''
    with cliargs.notes_on_stderr(prog) as log:
        held = []

        def hold(record):
            if getattr(record, 'closing', False):
                held.append(record.getMessage())
                return False
            return True

        for h in log.handlers:
            h.addFilter(hold)
        bar = None
        if verbose:
            log.setLevel(logging.DEBUG)
            for h in log.handlers:
                h.setLevel(logging.DEBUG)
        elif os.isatty(2):
            bar = _Bar(prog)
            log.addHandler(bar)
            log.setLevel(logging.DEBUG)
        try:
            yield log
        finally:
            for h in log.handlers:
                h.removeFilter(hold)
            if bar is not None:
                log.removeHandler(bar)
        for line in held:
            print(f'{prog}: {line}', file=sys.stderr)


def out_type(*srcs):
    '''the type a tool writes its samples in (issue #195): float64 when
    any of its data inputs holds double, float32 otherwise, as before.
    a table (recs=, a fold, a column) is not passed: it does not decide.
    a store that answers only the Store interface, which has no dtype,
    is judged by its array's.'''
    dts = [np.dtype(s.dtype) if hasattr(s, 'dtype') else np.asarray(s.array).dtype for s in srcs]
    return '=f8' if any(d.kind == 'f' and d.itemsize == 8 for d in dts) else '=f4'
