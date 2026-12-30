# RSF from Python, with zero-copy arrays.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements RSF v1, see docs/specs/rsf-v1.md
'''
RSF from Python, with zero-copy arrays.

This is a second, independent implementation of the format that
`src/libgb/` implements in C. That is deliberate and it has a price,
both recorded in ADR 0009.

The short version: an RSF file is an ASCII header plus a raw binary
binary, and NumPy already has the fast path for the second half. Going
through C to hand a buffer back to `np.memmap` would add a build
dependency and a compiled artifact per platform without making the
array access any faster. The cost is that the header grammar exists
twice and can drift, which is why `tests/io/crosscheck.py` runs both
implementations over the same files and asserts they agree.

**Axis order is the footgun.** The on-disk convention is that axis 1
varies fastest. NumPy's convention is that the *last* axis varies
fastest. So `shape` is reversed relative to `n1, n2, n3`, and
`rsf_shape` is there for when you want the on-disk order. Getting this
wrong makes every downstream bug a transpose.

    import gabbro.io.rsf as rsf

    f = rsf.open('shots.rsf')
    f.shape            # (n3, n2, n1)  numpy order
    f.rsf_shape        # (n1, n2, n3)  on-disk order
    f.axes[0]          # Axis for n1, whatever the numpy order says
    arr = f[:, :, 100:400]           # a view, no copy
'''
import builtins
import functools
import math
import numbers
import os
import re
import sys
import warnings
import weakref
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from stat import (S_IMODE, S_ISBLK, S_ISCHR, S_ISDIR, S_ISFIFO, S_ISLNK,
                  S_ISREG)

import numpy as np

from ..header import (HEADER_MAX, KEY_MAX, MAX_DIM, SEPARATOR, RsfError,
                      decode, is_bare, parse_header)

INT_MAX    = 1 << 31        # the C reader's int; a count past it is refused
INT64_MAX  = (1 << 63) - 1  # the C reader's int64_t; a shape past it is refused
_INT       = re.compile(r'-?[0-9]+')
_KEY_NAME  = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')   # a key as the grammar binds it
_AXIS_KEY  = re.compile(r'n([1-9][0-9]*)')
_AXIS_OWN  = re.compile(r'(n|d|o|label|unit)([1-9][0-9]*)')  # what an axis writes
_EPOCH     = re.compile(r'([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:'
                        r'[0-9]{2})(?:\.([0-9]{1,9}))?Z')
_EXTRA     = re.compile(r'coord_([A-Za-z0-9_]+?)')

## what this process reads (issue #157): the open readers that have not
## mapped their binary yet, and every live map a reader made, by the
## device and inode of the file it maps. a writer whose target one of
## them reads leaves it the bytes it opened.
_READERS = weakref.WeakSet()
_MAPS    = weakref.WeakValueDictionary()

## data_format to a numpy dtype. '=' is host order, which is what
## native_ means; '>' is big-endian, which is what xdr_ means. the eight
## formats here are the eight the C reader takes (src/libgb/file.c);
## native_double and native_short are the interchange formats of
## docs/specs/rsf-v1.md (2026-11-05).
DTYPES = {
    'native_float':   np.dtype('=f4'),
    'native_int':     np.dtype('=i4'),
    'native_complex': np.dtype('=c8'),
    'native_uchar':   np.dtype('=u1'),
    'native_double':  np.dtype('=f8'),
    'native_short':   np.dtype('=i2'),
    'xdr_float':      np.dtype('>f4'),
    'ascii_float':    np.dtype('=f4'),   # nominal; the binary is text
}


class RsfLayoutWarning(UserWarning):
    '''binary='beside' was asked for, or the output is a terminal
    and its binary is held back; filter this to silence it.'''


@dataclass(frozen=True)
class Axis:
    '''one axis of an RSF file: its samples run from o in steps of d.

    Attributes:
        n (int): the number of samples.
        d (float): the sampling interval.
        o (float): the first sample's coordinate.
        label (str): what the axis is, as `label<i>` of the header.
        unit (str): its unit, as `unit<i>` of the header.
    '''
    n:     int
    d:     float = 1.0
    o:     float = 0.0
    label: str   = None
    unit:  str   = None


def _read_header(path):
    '''header text and the binary offset, when the binary is inline,
    read from the front of the file only as far as the separator
    (review 2026-10-08): opening a packed file costs its header, not
    its size. a header that runs past the cap with no separator in it
    is refused there, without reading on to find where it ends.'''
    raw = bytearray()
    sep = len(SEPARATOR)
    with builtins.open(path, 'rb') as fh:
        while True:
            chunk = fh.read(1 << 16)    # [bytes] one read of the header
            start = max(0, len(raw) - sep + 1)
            raw  += chunk
            idx   = raw.find(SEPARATOR, start)
            if idx >= 0:
                _cap_guard(path, raw, idx + sep)
                return decode(bytes(raw[:idx])), idx + sep
            if not chunk:
                _cap_guard(path, raw, None)
                return decode(bytes(raw)), None
            if len(raw) > HEADER_MAX:
                raise RsfError(f'{path}: the header runs past {HEADER_MAX} '
                               f'bytes, the 1 MiB cap the readers share')


def _cap_guard(path, raw, inline):
    '''the C reader buffers a header in HEADER_MAX bytes: a packed
    header must fit there with its separator, and a split header file
    past it is parsed only up to it. both are refused here by name, so
    no header the C tools cannot read whole reads under python.'''
    used = len(raw) if inline is None else inline
    if used > HEADER_MAX:
        raise RsfError(f'{path}: the header runs {used} bytes, past the '
                       f'{HEADER_MAX}-byte (1 MiB) cap the readers share')


def _int_value(path, key, text):
    '''an integer header value, refused by name when it is not one or
    does not fit the C reader's int; what that reader falls back from
    silently is a typo here, not a shape. leading zeros carry no value
    and count against no range, as that reader has it: the count is
    held to 32 bits, never the token to ten characters.'''
    body = text
    if not _INT.fullmatch(body):
        raise RsfError(f'{path}: {key}={text!r} is not an integer')
    sign   = '-' if body.startswith('-') else ''
    digits = body.lstrip('-').lstrip('0') or '0'
    if len(digits) > 10 or not -INT_MAX <= int(sign + digits) < INT_MAX:
        raise RsfError(f'{path}: {key}={body} does not fit a 32-bit '
                       f'integer')
    return int(sign + digits)


def _width(text):
    '''an esize token as (value, shown): the integer it names and how
    a message shows it, or (None, text) when it is not an integer. one
    past ten digits is the width of no format and is never converted,
    since python refuses the conversion of a string past 4300 digits
    with a bare ValueError: its value here is its first eleven digits,
    which compare unequal to every width, and it is shown as the C
    reader shows it, by its first twenty characters when it is long.
    a coord_<name>_axis token is read the same way (extra_coords):
    eleven digits are past every axis number.'''
    if not _INT.fullmatch(text):
        return None, text
    sign   = '-' if text.startswith('-') else ''
    digits = text.lstrip('-').lstrip('0') or '0'
    if len(digits) <= 10:
        return int(sign + digits), str(int(sign + digits))
    shown = text if len(text) <= 24 else \
        f'{text[:20]}... ({len(text) - len(sign)} digits)'
    return int(sign + digits[:11]), shown


def _num(path, key, text, default):
    '''a d<i> or o<i> value as a float. an absent one reads as its
    default, and so does one that is not a number (d1=0,004, a decimal
    comma; d1=4e-3s, a unit glued on), with a warning that names the
    file, the key, the raw token and the default, as the C reader's
    note does (rsf-v1.md, the two readers on hostile headers; issue
    #373). the warning is given at the caller of open().'''
    if text is None:
        return default
    try:
        return float(text)
    except ValueError:
        warnings.warn(f'{path}: {key}={text} is not a number, so it reads '
                      f'as the default, {key}={default:g}; a number is '
                      f'written like 0.004 or 4e-3, with no comma and no '
                      f'unit', stacklevel=5)
        return default


def _ident(path, stat=os.stat):
    '''(device, inode) of the regular file at path, or None.'''
    try:
        st = stat(path)
    except (OSError, TypeError):
        return None
    return (st.st_dev, st.st_ino) if S_ISREG(st.st_mode) else None


def _no_file(path):
    '''what path names when it is there and is no regular file, in the
    words of a refusal, the C reader's (binary_misfit in
    src/libgb/file.c): "a directory", "a device" or "a named pipe";
    None for a file and for a name nothing holds.'''
    try:
        mode = os.stat(path).st_mode
    except OSError:
        return None
    if S_ISDIR(mode):
        return 'a directory'
    if S_ISCHR(mode) or S_ISBLK(mode):
        return 'a device'
    if S_ISFIFO(mode):
        return 'a named pipe'
    return None


class RsfFile:
    '''an rsf file opened for reading: the header parsed now, the
    binary mapped read-only on first use. public attributes: path,
    header (every binding, last assignment winning, each a str of its
    text; one the header gave bare is written bare again by create),
    history (the "# " stamp lines), data_format and dtype, esize, axes
    (a tuple of Axis in on-disk order, axis 1 first), rsf_shape (n1,
    n2, ...), shape (numpy order, reversed), size, ndim, binary_path
    and binary_offset (where the bytes are), and array (the memmap, or
    the parsed values of an ascii_float file); epochs, coords and
    extra_coords read the interchange keys of docs/specs/rsf-v1.md.
    indexing the file indexes the array; a with block closes the map.
    an open reader keeps reading the bytes it opened when this process
    writes over its file with rsf.create. base is the folder a relative
    in= or coordinate key is resolved against: the header's own folder
    unless given, as for a header spooled from stdin (spool_stdin).'''

    def __init__(self, path, base=None):
        self.path  = Path(path)
        self._base = self.path.parent if base is None else Path(base)
        text, inline = _read_header(self.path)

        self.header = parse_header(text)
        self._text = text
        self.data_format = self.header.get('data_format', 'native_float')
        if self.data_format not in DTYPES:
            raise RsfError(f'{path}: unsupported data_format '
                           f'{self.data_format!r}; the formats both readers '
                           f'take are ' + ', '.join(DTYPES))
        self.dtype = DTYPES[self.data_format]

        ndim   = 0
        counts = {}
        for i in range(1, MAX_DIM + 1):
            v = self.header.get(f'n{i}')
            if v is None:
                continue
            counts[i] = _int_value(path, f'n{i}', v)
            if counts[i] < 0:
                raise RsfError(f'{path}: n{i}={v.strip()} is negative; an '
                               f'axis holds zero or more samples')
            ndim = i
        if ndim == 0:
            try:
                empty = os.path.getsize(path) == 0
            except OSError:
                empty = False
            if empty:
                raise RsfError(f"'{path}' is empty (0 bytes); an output "
                               f'redirected onto its input is the usual cause')
            raise RsfError(f"'{path}' is not an RSF header (no n1= line)")
        past = sorted(int(m.group(1)) for m in map(_AXIS_KEY.fullmatch,
                                                   self.header)
                      if m and int(m.group(1)) > MAX_DIM)
        if past:
            warnings.warn(f'{path}: n{past[0]} is past the {MAX_DIM}-axis '
                          f'limit and is ignored, as the C reader ignores '
                          f'it', stacklevel=3)

        self.axes = tuple(
            Axis(n=counts.get(i, 1),
                 d=_num(path, f'd{i}', self.header.get(f'd{i}'), 1.0),
                 o=_num(path, f'o{i}', self.header.get(f'o{i}'), 0.0),
                 label=self.header.get(f'label{i}'),
                 unit=self.header.get(f'unit{i}'))
            for i in range(1, ndim + 1))

        ## esize is recorded but the format's width is what is read;
        ## an integer esize that disagrees is refused by name, as the C
        ## reader refuses it at open, since a raw copy must not change
        ## it. a value that is not an integer is ignored by both; ascii
        ## has no fixed width and its esize is held to nothing. an
        ## integer is one whatever its length (_width).
        stated, shown = _width(self.header.get('esize', ''))
        if (stated is not None and stated != self.dtype.itemsize
                and self.data_format != 'ascii_float'):
            raise RsfError(f'{path}: esize={shown} disagrees with '
                           f'{self.data_format}, {self.dtype.itemsize} bytes '
                           f'per element')
        if self.data_format == 'ascii_float':
            self.esize = 0
        else:
            self.esize = stated if stated and stated > 0 else self.dtype.itemsize

        ## the C reader's shape guard, at open as there: an element
        ## count past int64 is refused, and so is a byte count for a
        ## format of fixed width (rsf-v1.md, the hostile headers).
        count = 1
        for a in self.axes:
            count *= a.n
        if count > INT64_MAX:
            raise RsfError(f'{path}: the product of n1..n{ndim} overflows '
                           f'int64')
        if count * self.esize > INT64_MAX:
            raise RsfError(f'{path}: the byte count of n1..n{ndim} at '
                           f'{self.esize} bytes per element overflows int64')

        self._inline_offset = inline
        self._binary_path  = None if inline is not None else self._binary_file()
        self._array = None
        _READERS.add(self)

    ## ---- binary location ------------------------------------------

    def _binary_file(self):
        in_val = self.header.get('in')
        if in_val is None:
            raise RsfError(f'{self.path}: header has no in= key')
        if in_val == 'stdin':
            raise RsfError(f'{self.path}: in=stdin but no binary separator')
        p = Path(in_val)
        ## a relative in= is resolved against the header's own
        ## directory, so that moving the pair together keeps it working;
        ## a header spooled from stdin gives the folder of the file
        ## redirected in (issue #129).
        return p if p.is_absolute() else self._base / p

    @property
    def binary_path(self):
        '''the binary, or the header file itself when inline.'''
        return self._binary_path or self.path

    @property
    def binary_offset(self):
        return self._inline_offset or 0

    ## ---- shape ------------------------------------------------------

    @property
    def history(self):
        '''the provenance lines of the header: the lines that start
        with the "# " stamp convention, oldest first. prose to the
        parser, but the part of the header a conversion carries.'''
        return [line.rstrip() for line in self._text.split('\n')
                if line.startswith('# ')]

    @property
    def rsf_shape(self):
        '''(n1, n2, ...) as the file states it, axis 1 fastest.'''
        return tuple(a.n for a in self.axes)

    @property
    def shape(self):
        '''numpy order: reversed, so the last axis is the fast one.'''
        return tuple(a.n for a in reversed(self.axes))

    @property
    def size(self):
        n = 1
        for a in self.axes:
            n *= a.n
        return n

    @property
    def ndim(self):
        return len(self.axes)

    ## ---- interchange keys (rsf-v1.md, 2026-11-05) ------------------

    def _warn(self, msg):
        warnings.warn(f'{self.path}: {msg}', stacklevel=4)

    def _time_axis(self, i, key):
        '''whether axis i (1-based) may carry an epoch: its unit is s.'''
        if self.axes[i - 1].unit == 's':
            return True
        self._warn(f'{key} ignored: unit{i} is '
                   f'{self.axes[i - 1].unit!r}, not "s"')
        return False

    @functools.cached_property
    def epochs(self):
        '''the absolute time of each axis's zero, axis 1 first: a
        numpy datetime64[ns] where epoch<i> is bound on an axis whose
        unit is s, else None. with no epoch<i> on it, the first axis
        labelled time takes the legacy starttime= (float seconds since
        1970 UTC). sample j of axis i is at epochs[i-1] + o + j*d.'''
        out = [None] * self.ndim
        for i in range(1, self.ndim + 1):
            text = self.header.get(f'epoch{i}')
            if text is None or not self._time_axis(i, f'epoch{i}'):
                continue
            m = _EPOCH.fullmatch(text)
            if m is None:
                self._warn(f'epoch{i}={text!r} ignored: not '
                           f'YYYY-MM-DDTHH:MM:SS[.fffffffff]Z')
                continue
            frac = int((m.group(2) or '').ljust(9, '0'))
            out[i - 1] = (np.datetime64(m.group(1), 'ns')
                          + np.timedelta64(frac, 'ns'))
        legacy = self.header.get('starttime')
        if legacy is not None:
            for i, a in enumerate(self.axes, start=1):
                if (a.label or '').lower() != 'time':
                    continue
                if out[i - 1] is None and self._time_axis(i, 'starttime'):
                    try:
                        ns = int(Decimal(legacy) * 1000000000)
                    except (ArithmeticError, ValueError):
                        self._warn(f'starttime={legacy!r} ignored: not '
                                   f'a number')
                        break
                    out[i - 1] = (np.datetime64(0, 'ns')
                                  + np.timedelta64(ns, 'ns'))
                break
        return tuple(out)

    def _coord_file(self, key, n):
        '''the values a coordinate key names, float64, or None with a
        warning when the file is not one axis of n samples.'''
        p = Path(self.header[key])
        p = p if p.is_absolute() else self._base / p
        try:
            c = RsfFile(p)
        except (OSError, RsfError) as exc:
            self._warn(f'{key} ignored: {exc}')
            return None
        if c.ndim != 1 or c.size != n or c.data_format == 'native_complex':
            self._warn(f'{key} ignored: {p} holds {c.rsf_shape} '
                       f'{c.data_format}, not {n} real values')
            return None
        with c:
            return np.array(c.array, dtype=np.float64)

    @functools.cached_property
    def coords(self):
        '''the coordinate of every sample, axis 1 first: a float64
        array read from the file coord<i> names, in unit<i> (relative
        seconds when the axis has an epoch), or None where no coord<i>
        is bound; o + j*d still describes the axis to every tool.'''
        return tuple(
            self._coord_file(f'coord{i}', a.n)
            if f'coord{i}' in self.header else None
            for i, a in enumerate(self.axes, start=1))

    @functools.cached_property
    def extra_coords(self):
        '''the coordinates that are not axes: name to (axis, values),
        from coord_<name> and coord_<name>_axis, axis 1-based.'''
        out = {}
        for key in self.header:
            m = _EXTRA.fullmatch(key)
            if m is None or key.endswith('_axis'):
                continue
            name = m.group(1)
            ## an integer of any length is one (_width): past ten
            ## digits it names no axis and is never converted whole
            text      = self.header.get(f'{key}_axis')
            ax, shown = _width(text or '')
            if ax is None or not 1 <= ax <= self.ndim:
                said = repr(text) if len(text or '') <= 24 else shown
                self._warn(f'{key} ignored: {key}_axis={said} names no '
                           f'axis')
                continue
            vals = self._coord_file(key, self.axes[ax - 1].n)
            if vals is not None:
                out[name] = (ax, vals)
        return out

    ## ---- data --------------------------------------------------------

    @property
    def array(self):
        '''the binary as a numpy array in numpy axis order.

        Memory-mapped and read-only for the fixed-width formats, so
        slicing costs nothing and a file larger than memory is fine.
        ascii_float has no fixed element width, so it is parsed once
        and held; that is not zero-copy and cannot be. a file of no
        samples whose binary is an empty file of its own reads as an
        empty read-only array of its shape and type.
        '''
        if self._array is None:
            self._array = self._load()
            _READERS.discard(self)
            ident = _ident(self.binary_path)
            if isinstance(self._array, np.memmap) and ident is not None:
                self._array._gb_ident = ident
                _MAPS[id(self._array)] = self._array
        return self._array

    def _load(self):
        ## an in= that names no file is said to be what it is, as the
        ## C reader says it: a directory whatever its size and the
        ## format, a device or a named pipe where it would be refused
        ## for its size (a fixed width and bytes declared), and read
        ## as before otherwise.
        kind = None if self._binary_path is None else \
            _no_file(self._binary_path)
        if kind == 'a directory' or (
                kind and self.data_format != 'ascii_float' and self.size):
            raise RsfError(f'{self.path}: in= names {kind}, not a file '
                           f'({self._binary_path})')
        if self.data_format == 'ascii_float':
            with builtins.open(self.binary_path, 'rb') as fh:
                fh.seek(self.binary_offset)
                text = fh.read().decode('latin-1')
            flat = np.array(text.split(), dtype='=f4')
            if flat.size < self.size:
                raise RsfError(f'{self.path}: binary holds {flat.size} '
                               f'elements, header declares {self.size}')
            return flat[:self.size].reshape(self.shape)

        ## exactly the bytes the header declares, as the C guard has
        ## it: a longer binary is a header describing some other file.
        want = self.size * self.dtype.itemsize
        have = os.path.getsize(self.binary_path) - self.binary_offset
        if have != want:
            where = '(inline)' if self._binary_path is None else self.binary_path
            raise RsfError(
                f"{self.path}: binary '{where}' holds {have} bytes, header "
                f'declares {want}')
        ## no samples in a binary of its own: an empty file cannot be
        ## mapped, so the array of its shape and type is made, read-only
        ## like a map (issue #159). a packed one maps as before.
        if want == 0 and self.binary_offset == 0:
            empty = np.empty(self.shape, dtype=self.dtype)
            empty.flags.writeable = False
            return empty

        return np.memmap(self.binary_path, dtype=self.dtype, mode='r',
                         offset=self.binary_offset, shape=self.shape)

    def __getitem__(self, key):
        return self.array[key]

    def __array__(self, dtype=None, copy=None):
        '''numpy's array protocol: the read-only map itself unless a
        dtype or copy=True asks for new memory, which is then
        writable; copy=False refuses a conversion that would copy.'''
        a = self.array
        if dtype is not None and np.dtype(dtype) != a.dtype:
            if copy is False:
                raise ValueError(f'{self.path}: reading {a.dtype} as '
                                 f'{np.dtype(dtype)} needs a copy')
            return a.astype(dtype)
        if copy:
            return np.array(a, copy=True)
        return a

    def close(self):
        arr = self._array
        self._array = None
        _READERS.discard(self)
        if isinstance(arr, np.memmap):
            del arr

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    def __repr__(self):
        return (f'<RsfFile {self.path.name} shape={self.shape} '
                f'{self.data_format}>')


def open(path, base=None):
    '''open an RSF file. the header is read now, the binary lazily.
    base is the folder a relative in= is resolved against, the
    header's own folder unless given.'''
    return RsfFile(path, base=base)


def stdin_folder(fd=0):
    '''
    The folder of the regular file behind a descriptor, found as the
    C reader finds it (fd_path in src/libgb/file.c): fcntl's
    F_GETPATH on macOS, /proc/self/fd/<fd> on Linux. fcntl is
    imported here: where there is none (windows) the answer is None
    and the module still imports.

    Args:
        fd (int): the descriptor, stdin by default

    Returns:
        (Path): the folder of the file redirected in; None for a pipe, a terminal, or anything else with no path to recover
    '''
    try:
        if not S_ISREG(os.fstat(fd).st_mode):
            return None
    except (OSError, ValueError):
        return None
    try:
        import fcntl
    except ImportError:
        fcntl = None
    try:
        if hasattr(fcntl, 'F_GETPATH'):
            raw  = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))   # MAXPATHLEN
            path = os.fsdecode(raw.split(b'\0', 1)[0])
        else:
            path = os.readlink(f'/proc/self/fd/{fd}')
    except OSError:
        return None
    return Path(path).parent if os.path.isabs(path) else None


def spool_stdin(folder):
    '''
    Stdin written to folder/stdin.rsf and opened there, since the
    reader maps a file: how the python-backed tools read stdin. A
    relative in= is resolved against the folder of the file redirected
    in (stdin_folder), so "tool < sub/c.rsf" reads what "tool
    sub/c.rsf" reads, as the C tools do (issue #129). A packed stream
    and an absolute in= read as before.

    Args:
        folder (str or Path): where stdin.rsf is written, a folder the caller removes

    Returns:
        (RsfFile): the spooled file, opened for reading

    Raises:
        RsfError: a relative in= on a pipe, which has no folder, refused in one line
    '''
    spool = Path(folder) / 'stdin.rsf'
    spool.write_bytes(sys.stdin.buffer.read())
    base = stdin_folder()
    f    = RsfFile(spool, base=base)
    if base is None and f._binary_path is not None and \
            not Path(f.header['in']).is_absolute():
        raise RsfError(f'stdin: in="{f.header["in"]}" is relative to the '
                       f"header's folder, and stdin is a pipe or a stream "
                       f'with no folder; name the file, or redirect it '
                       f'with <')
    return f


## ---- writing ---------------------------------------------------------

def _fmt(v):
    '''shortest decimal that reads back as the same value.

    python's repr is already shortest-round-trip. the adjustment is
    that an integral float reprs as "100.0" where the C writer emits
    "100"; both parse identically, and matching keeps diffs between the
    two implementations quiet. see ADR 0006.

    Two cases the integral shortcut gets wrong, both found by the
    property suite rather than by the corpus, which contains neither:

    -0.0 is integral, and int(-0.0) is 0, so the shortcut would write
    "0" and lose the sign. The C writer keeps it, so this was real
    drift between the two implementations.

    inf and nan are not integral and int() raises on them outright.
    The writer emits them rather than rejecting them, per ADR 0006, so
    they have to survive.

    An integer of any integral type, python's or numpy's, is written
    as its digits and never through a double (issue #158), so a numpy
    int64 past 2^53, a nanosecond epoch or a byte offset, keeps every
    digit.
    '''
    if isinstance(v, numbers.Integral) and not isinstance(v, bool):
        return str(v) if isinstance(v, int) else str(int(v))
    f = float(v)
    if not math.isfinite(f):
        return repr(f)                          # inf, -inf, nan
    if f == 0.0:
        return '-0' if math.copysign(1.0, f) < 0 else '0'
    if f == int(f) and abs(f) < 1e16:
        return str(int(f))
    r = repr(f)
    ## repr is shortest round-trip but switches to exponent form for
    ## the very small and the very large; gabbro never writes that
    ## form (ADR 0006, amended 2026-09-03). Decimal re-lays the same
    ## digits out positionally, exactly, matching the C writer.
    if 'e' in r:
        return format(Decimal(r), 'f')
    return r


def _quote(s):
    '''the quoted form gb_hdr_quote writes: a quote is escaped, and so
    is a backslash before a backslash, a quote or the closing quote;
    every other character is written as it is.'''
    s   = str(s)
    out = ['"']
    for i, c in enumerate(s):
        nxt = s[i + 1:i + 2]
        if c == '"' or (c == '\\' and nxt in ('\\', '"', '')):
            out.append('\\')
        out.append(c)
    out.append('"')
    return ''.join(out)


def _value(v):
    '''a free key's value as the header writes it: bare, as it was
    read, when the reader gave it bare and it is one bare token still
    (gabbro.header.Bare, issue #708); any other str quoted; a number
    by _fmt.'''
    if is_bare(v):
        return str(v)
    return _quote(v) if isinstance(v, str) else _fmt(v)


def _one_line(what, v):
    '''refuse a string value holding a newline or the separator, as
    gb_hdr_value_ok does: written, it would split the header.'''
    if isinstance(v, str) and ('\n' in v or SEPARATOR.decode('latin-1') in v):
        raise RsfError(f'{what} holds a newline or the binary separator; '
                       f'a header value is one line')


def _is_terminal(path):
    '''whether path names a terminal (/dev/tty, or /dev/stdout at a
    prompt). only a character device is opened to ask, never a named
    pipe, which would wait for its reader, nor a file.'''
    try:
        if not S_ISCHR(os.stat(path).st_mode):
            return False
        fd = os.open(path, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError:
        return False
    try:
        return os.isatty(fd)
    finally:
        os.close(fd)


def _is_stream(path):
    '''whether path names something that is there and is no regular
    file: a device (/dev/null) or a named pipe. such an output has no
    place for a binary of its own and is not the writer's to remove,
    the C writer's rule (gb_open_write and remove_output in
    src/libgb/file.c). a link is followed, as the write follows it.'''
    try:
        return not S_ISREG(os.stat(path).st_mode)
    except OSError:
        return False


def _removable(path):
    '''whether a failed block may unlink path: only a file or a link
    the name holds, never a device or a named pipe, whose unlink, as
    root, removes the node itself (the C writer's remove_output).'''
    try:
        mode = os.lstat(path).st_mode
    except OSError:
        return False
    return S_ISREG(mode) or S_ISLNK(mode)


def _take_back(path, made, follow=False, free=True):
    '''what a failed write does to one of its names, the C writer's
    rule (remove_output in src/libgb/file.c): a file the writer made
    is unlinked; one that was there before it is emptied and keeps its
    name, since the writer never deletes what it did not create. the
    header is followed where it is a link (follow), as its write
    followed it, so the link stays and the file it names is emptied;
    the binary never is. where the caller still holds a map of the
    file (free is False) its bytes stay with the map, since a file
    emptied under a map ends the process at the next read of it: the
    name is unlinked and an empty file made under it.'''
    if not _removable(path):
        return
    if made:
        Path(path).unlink(missing_ok=True)
        return
    flags = (os.O_WRONLY | getattr(os, 'O_NONBLOCK', 0)
             | (0 if follow else getattr(os, 'O_NOFOLLOW', 0)))
    try:
        fd = os.open(path, flags)
    except OSError:
        return
    try:
        st = os.fstat(fd)
        if not S_ISREG(st.st_mode):
            return
        if free:
            os.ftruncate(fd, 0)
            return
        real = os.path.realpath(path)
        if _ident(real, os.lstat) == (st.st_dev, st.st_ino):
            os.unlink(real)
            os.close(os.open(real, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                             S_IMODE(st.st_mode)))
    except OSError:
        pass
    finally:
        os.close(fd)


def create(path, axes, dtype='float32', data_format=None, keys=None,
           pack=None, binary=None, history=None):
    '''write a header and return a writer whose .array you fill.

    where the binary goes is the one rule every writer shares (the
    tools' pack= and binary=, docs/getting-started.md): pack=True is
    one self-contained file; otherwise the header is at `path` and
    the binary is in the GB_DATAPATH mirror, and with no GB_DATAPATH
    the call is refused; binary='beside' is the rare escape that puts
    `<path>@` next to the header, and says so.

    axes holds the axes and keys the free keys of the header. a str in
    keys= is written quoted and a number as its shortest decimal (ADR
    0006), but a value RsfFile.header gave that its header had bare is
    written bare again, as it was read, so a key carried from one file
    to the next keeps its form (issue #708). the sampling of an axis
    belongs in axes=, as `rsf.Axis(n, d, o)` with its label and unit;
    a bare count there is an axis of d=1 and o=0.
    an axis key given in keys= (`n<i>`, `d<i>` or `o<i>` of an axis of
    the file, and `label<i>` or `unit<i>` where the axis sets its own)
    is not written: the header has the line of axes= alone, and one
    warning names each such key whose value is not the one written,
    with both values. a `label<i>` or `unit<i>` in keys= of an axis
    that has none is kept, though the axis is the better place for
    it, and a key of an axis the file does not have (`d7` of a file of
    two axes) is a free key.

    history is a prose line (or list of lines) written ahead of the
    keys, the "# tool version params < inputs" stamp of the C tools;
    prose parses as nothing, so a reader is unaffected.

    used as `with rsf.create(...) as w:`, a block that raises removes
    the header and the binary the writer made; one that was there
    before the call is emptied and keeps its name, and a link to a
    file stays, the file it names emptied.

    a path that names a terminal (out=/dev/stdout at a prompt) gets
    the header text alone, as the C writer gives a terminal: the
    binary is held back, since a terminal cannot keep it as data, the
    writer's .held is the count of its bytes, and an RsfLayoutWarning
    says so; .array is then memory that close() drops.

    a path that names a device that is no terminal, or a named pipe
    (out=/dev/null), is packed whatever pack=, binary= and GB_DATAPATH
    say, as the C writer packs it: it has no place for a binary of its
    own, and none is made under GB_DATAPATH for a header that was never
    kept. the header and the separator are written at once, .array is
    memory, and close() writes it after them; a block that raises
    leaves the device or the pipe where it is.

    the files are written in place, under their own names from the
    first byte. a reader of this process that still reads the target
    (one rsf.open returned and not yet closed, or an array mapped from
    it) keeps the bytes it opened: the old file is unlinked first and
    the new one made under the same name, so `f = rsf.open(p)` then
    `rsf.create(p, ...)` filled from `f.array` writes what it read.
    '''
    return RsfWriter(path, axes, dtype, data_format, keys, pack, binary,
                     history)


class RsfWriter:
    '''an rsf file being written, from rsf.create(): the header is
    written, the binary mapped writable at its on-disk name, and
    close() flushes the map. public attributes: path (the
    header, or the one packed file), binary (the binary's final path,
    None when packed), in_val (what in= says), axes, shape (numpy
    order), data_format and dtype, keys (the free bindings), history
    (the stamp lines), array (the map to fill; indexing the
    writer assigns into it), and held (the bytes of binary held back
    because the path is a terminal, else 0). used as a with block, a
    body that raises discards everything the writer made, and never a
    device or a named pipe given as the path.'''

    def __init__(self, path, axes, dtype, data_format, keys,
                 pack=None, binary=None, history=None):
        self.history = ([history] if isinstance(history, str)
                        else list(history or []))
        self.path = Path(path)
        self.axes = tuple(
            a if isinstance(a, Axis) else Axis(*a) if isinstance(a, tuple)
            else Axis(n=int(a)) for a in axes)

        if data_format is None:
            dt = np.dtype(dtype)
            for name, cand in DTYPES.items():
                if name != 'ascii_float' and cand == dt:
                    data_format = name
                    break
            else:
                raise RsfError(f'no data_format for dtype {dt}; this writer '
                               f'takes ' + ', '.join(
                                   f'{k} ({v.name})' for k, v in DTYPES.items()
                                   if k != 'ascii_float')
                               + ', the widths the C reader takes')
        if data_format == 'ascii_float':
            raise RsfError("data_format='ascii_float' has no fixed element "
                           "width and this writer maps a binary; write a "
                           "binary format and run dd data_format=ascii_float")
        if data_format not in DTYPES:
            raise RsfError(f'unsupported data_format {data_format!r}; the '
                           f'formats are ' + ', '.join(DTYPES))
        self.data_format = data_format
        self.dtype = DTYPES[data_format]
        self.keys  = dict(keys or {})
        ## a key the grammar would not read back as written is refused
        ## here rather than written and lost (review 2026-10-10, P9).
        for k in self.keys:
            if not _KEY_NAME.fullmatch(str(k)) or len(str(k)) >= KEY_MAX:
                raise RsfError(f'key {k!r} is not a header key: a key is '
                               f'letters, digits and underscores, not '
                               f'opening with a digit, under {KEY_MAX} '
                               f'characters; written as is it would be '
                               f'lost on read')
        for k, v in self.keys.items():
            _one_line(f'the value of {k!r}', v)
        for i, a in enumerate(self.axes, start=1):
            _one_line(f'the label or unit of axis {i}', a.label)
            _one_line(f'the label or unit of axis {i}', a.unit)
        if len(self.axes) > MAX_DIM:
            raise RsfError(f'{len(self.axes)} axes; the format holds at '
                           f'most {MAX_DIM} (n1..n{MAX_DIM}), and a reader '
                           f'ignores the rest')

        ## an axis of zero samples is a file of no samples, as the C
        ## writer writes one and both readers read it (rsf-v1.md, issue
        ## #159): a table of no rows, which a tool writes for a run that
        ## found nothing when asked to
        for i, a in enumerate(self.axes, start=1):
            if a.n < 0:
                raise RsfError(f'axis {i} has n={a.n}; an axis holds '
                               f'zero samples or more')
        ## an axis key in keys= is not written beside the one of axes=,
        ## and the caller is told of each whose value was not the one
        ## written (issue #441); a plain warning, as the reader gives
        ## for a d<i> it could not read (#373): it is about a value of
        ## the header, and filtering RsfLayoutWarning, which is about
        ## where the binary goes, leaves it heard
        lost = self._axis_keys()
        if lost:
            warnings.warn(f'{self.path}: keys= gives '
                          + ', '.join(g for g, _w in lost)
                          + ', but the keys of an axis come from axes=, '
                          'so the header has '
                          + ', '.join(w for _g, w in lost)
                          + '; describe an axis in axes=, as '
                          'rsf.Axis(n, d, o, label, unit)', stacklevel=3)
        if pack is not None and binary is not None:
            raise RsfError('pack= and binary= are one choice; pass one')
        if binary is not None and binary != 'beside':
            raise RsfError("binary= takes 'beside' and nothing else; "
                           "a packed file is pack=True")
        root = os.environ.get('GB_DATAPATH')
        nbytes = int(np.prod(self.shape)) * self.dtype.itemsize
        ## a terminal has no place for a binary, whatever the layout
        ## asked for, and cannot keep one as data: the header text
        ## goes there alone and the binary is held back and counted,
        ## as the C writer does for a tool (issue #266)
        self.held = nbytes if _is_terminal(self.path) else 0
        ## a device that is no terminal, or a named pipe, has no place
        ## for a binary of its own either: it packs, whatever the
        ## layout asked for, as the C writer packs it, and nothing is
        ## mirrored under the root for a header that was never kept
        self._piped  = not self.held and _is_stream(self.path)
        self._stream = None
        if self.held:
            self.binary = None
            self.in_val = 'stdin'
            warnings.warn(f'{self.path}: is a terminal, so the header '
                          f'alone is written and {nbytes} bytes of binary '
                          f'are held back; name a file to keep them',
                          RsfLayoutWarning, stacklevel=3)
        elif self._piped:
            self.binary = None
            self.in_val = 'stdin'
        elif binary == 'beside':
            self.binary = self.path.with_name(self.path.name + '@')
            self.in_val = self.binary.name
            warnings.warn(f'{self.path}: binary=beside: the binary will '
                          f'be written next to the header as a second file; a '
                          f'packed file (pack=True) is one file and cannot '
                          f'be orphaned', RsfLayoutWarning, stacklevel=3)
        elif pack:
            self.binary = None
            self.in_val = 'stdin'
        else:
            if not root:
                raise RsfError(
                    f"no GB_DATAPATH for the binary of '{path}': set "
                    f"GB_DATAPATH to a scratch directory, or pack=True "
                    f"for one self-contained file (binary='beside' puts "
                    f"it next to the header)")
            from .. import datapath
            try:
                self.binary, note = datapath.mirror(self.path, root)
            except ValueError as exc:
                raise RsfError(str(exc)) from None
            self.in_val = str(self.binary)
            if note:
                warnings.warn(f'{self.path}: {note}', RsfLayoutWarning,
                              stacklevel=3)

        ## whether each name is this writer's to remove: one that was
        ## there before it is emptied by a failed block and kept. the
        ## header is followed where it is a link, the binary never is,
        ## as the C writer asks (hdr_made and bin_made). a link to
        ## nothing is a name that was there: the link is kept and the
        ## file the write makes through it is emptied.
        self._hdr_made = not os.path.lexists(self.path)
        self._bin_made = (self.binary is not None
                          and not os.path.lexists(self.binary))
        self._spare_readers()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ## written in place, under the names the header states, as the
        ## C writer does (the maintainer's ruling of 2026-10-12 on the
        ## 2026-10-10 review, L5 and P11): the flow cache, the binary
        ## accounting and gb orphans watch a file at its on-disk name
        ## while it fills, and a block that fails discards it.
        if self._piped:
            ## one stream, opened once: the header text, a blank line
            ## and the separator now, the binary after them at close().
            ## a device cannot be sized or mapped, so the array is
            ## memory until then.
            text = self._header_text().encode('utf-8')
            try:
                self._stream = builtins.open(self.path, 'wb')
                self._stream.write(text + b'\n' + SEPARATOR)
                self._stream.flush()
            except OSError as exc:
                self._drop_stream()
                raise RsfError(f"cannot create '{self.path}': "
                               f"{exc.strerror}") from None
            self._array = np.zeros(self.shape, dtype=self.dtype)
            return
        self._write_header(self.path)
        if self.held:
            ## filled like any other, and dropped at close()
            self._array = np.zeros(self.shape, dtype=self.dtype)
        elif self.binary is None:
            ## packed: the header text, a blank line, the separator,
            ## then the binary, exactly the bytes a tool writes to a
            ## pipe. the file is sized first so the map can be r+.
            with builtins.open(self.path, 'ab') as f:
                f.write(b'\n' + SEPARATOR)
                off = f.tell()
            with builtins.open(self.path, 'r+b') as f:
                f.truncate(off + nbytes)
            self._array = (np.memmap(self.path, dtype=self.dtype, mode='r+',
                                     offset=off, shape=self.shape) if nbytes
                           else np.zeros(self.shape, dtype=self.dtype))
        else:
            self._array = self._map_binary(nbytes)

    def _spare_readers(self):
        '''leave a reader of this process the bytes it opened (issue
        #157), where emptying the target in place would hand it the new
        zeros: an open reader of a target that has not mapped its
        binary yet maps it now, and a target a live map holds is
        unlinked, so the write below makes a new file under the same
        name while the map keeps the old one. a target nothing here
        reads is emptied in place, as before. the header is followed
        where it is a link, as its write follows it; the binary is
        not, as its write never goes through one.'''
        mine = {}
        for p, stat in ((self.path, os.stat), (self.binary, os.lstat)):
            ident = _ident(p, stat) if p is not None else None
            if ident is not None:
                mine[ident] = p
        if not mine:
            return
        for r in list(_READERS):
            if _ident(r.binary_path) in mine:
                try:
                    r.array
                except (OSError, ValueError, RsfError):
                    pass
        for arr in list(_MAPS.values()):
            ident = getattr(arr, '_gb_ident', None)
            p     = mine.pop(ident, None)
            if p is None:
                continue
            ## the file unlinked is the one the map holds, checked again
            ## at the resolved name, so a path changed since the check
            ## above unlinks nothing and the write goes in place
            real = os.path.realpath(p)
            if _ident(real, os.lstat) != ident:
                continue
            try:
                os.unlink(real)
            except OSError:
                pass                    # written in place, as before

    def _map_binary(self, nbytes):
        '''the binary created and mapped writable, never through a
        symbolic link: its name is the writer's own (the mirror's, or
        the header's plus @), so a link at it was put there by someone
        else, and writing through it would overwrite whatever it
        points at (the C writer's rule, src/libgb/file.c). the map is
        made on the descriptor that created the file, so nothing can
        be put in its place between the two; the header already
        written is taken back on a refusal.'''
        flags = (os.O_RDWR | os.O_CREAT | os.O_TRUNC
                 | getattr(os, 'O_NOFOLLOW', 0))
        try:
            fd = os.open(self.binary, flags, 0o666)
        except OSError as exc:
            _take_back(self.path, self._hdr_made, follow=True)
            if self.binary.is_symlink():
                raise RsfError(
                    f"cannot create binary '{self.binary}': it is a "
                    f"symbolic link, and a binary is never written "
                    f"through one") from None
            raise RsfError(f"cannot create binary '{self.binary}': "
                           f"{exc.strerror}") from None
        with os.fdopen(fd, 'r+b') as f:
            f.truncate(nbytes)
            if not nbytes:
                return np.zeros(self.shape, dtype=self.dtype)
            arr = np.memmap(f, dtype=self.dtype, mode='r+',
                            shape=self.shape)
        ## a map made on a descriptor carries no name; the one made on
        ## the path did, and callers may read it.
        arr.filename = Path(self.binary).resolve()
        return arr

    @property
    def shape(self):
        return tuple(a.n for a in reversed(self.axes))

    @property
    def array(self):
        return self._array

    def __setitem__(self, key, value):
        self._array[key] = value

    def _axis_keys(self):
        '''take out of .keys every key an axis of the file writes:
        n<i>, d<i> and o<i>, and label<i> or unit<i> where the axis
        sets its own (issue #441). returns, for each whose value is
        not the one the axis writes, the line given and the line
        written. a label<i> or unit<i> of an axis that has none, and a
        key of an axis the file does not have, stay free keys.'''
        lost = []
        for k in list(self.keys):
            m = _AXIS_OWN.fullmatch(str(k))
            if not m or int(m.group(2)) > len(self.axes):
                continue
            own = getattr(self.axes[int(m.group(2)) - 1], m.group(1))
            if own is None:
                continue
            v = self.keys.pop(k)
            if m.group(1) in ('label', 'unit'):
                same, wrote = str(v) == str(own), _quote(own)
            else:
                ## a number given as its text (a header that was read)
                ## is the number; an integer is compared as one
                try:
                    num  = [float(x) if isinstance(x, str) else x
                            for x in (v, own)]
                    same = bool(num[0] == num[1])
                except (TypeError, ValueError):
                    same = False
                wrote = _fmt(own)
            if not same:
                lost.append((f'{k}={_value(v)}', f'{k}={wrote}'))
        return lost

    def _write_header(self, target):
        target.write_text(self._header_text(), encoding='utf-8')

    def _header_text(self):
        out = []
        ## history prose first, then free keys, shape last: later
        ## assignments win, so the declared shape cannot be shadowed
        ## by a stray key.
        ## a double quote in a '# ' line is written as a single quote,
        ## as the C writer does (rsf-v1.md, the history line).
        for line in self.history:
            if '\n' in line:
                raise RsfError('a history line is one line')
            out.append(line.replace('"', "'") if line.startswith('# ')
                       else line)
        for k, v in self.keys.items():
            out.append(f'{k}={_value(v)}')
        for i, a in enumerate(self.axes, start=1):
            out.append(f'n{i}={a.n}')
            out.append(f'd{i}={_fmt(a.d)}')
            out.append(f'o{i}={_fmt(a.o)}')
            if a.label is not None:
                out.append(f'label{i}={_quote(a.label)}')
            if a.unit is not None:
                out.append(f'unit{i}={_quote(a.unit)}')
        out.append(f'esize={self.dtype.itemsize}')
        out.append(f'data_format={_quote(self.data_format)}')
        out.append(f'in={_quote(self.in_val)}')
        return '\n'.join(out) + '\n'

    def _drop_stream(self):
        '''close the stream of a device or a named pipe, whatever it
        still holds; a close that fails has nothing left to say.'''
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass

    def close(self):
        '''flush the map; header and binary are already in place. a
        device or a named pipe gets its binary here, after the header
        and the separator it already has.'''
        if self._array is not None:
            arr, self._array = self._array, None
            if self._stream is not None:
                stream, self._stream = self._stream, None
                try:
                    with stream:
                        stream.write(arr.data)
                except OSError as exc:
                    raise RsfError(f"cannot write '{self.path}': "
                                   f"{exc.strerror}") from None
            elif not self.held and isinstance(arr, np.memmap):
                arr.flush()

    def _release(self):
        '''drop the array, and say whether nothing else holds its
        map: a caller that kept w.array, or a view of it, past a
        failed block still reads it, and a view keeps the array it
        was taken from.'''
        arr, self._array = self._array, None
        if not isinstance(arr, np.memmap):
            return True
        ref = weakref.ref(arr)
        del arr
        return ref() is None

    def discard(self):
        '''drop what this writer made, the header and a binary of its
        own: a block that failed must not leave a full-size file of
        zeros under a healthy header, which a reader takes for data
        (the C tools' gb_discard). a header or a binary that was there
        before the writer is emptied and keeps its name, and a link
        stays, the file it names emptied, whether that file was there
        or the write made it through the link (_take_back).'''
        free = self._release()
        self._drop_stream()
        ## a terminal is not ours to remove, nor a device or a named
        ## pipe given as the path (out=/dev/null), nor a link that
        ## names one: the writer removes only a file the name holds
        if self.held or self._piped:
            return
        ## the map is of the header's own file when packed, else of
        ## the binary
        _take_back(self.path, self._hdr_made, follow=True,
                   free=free or self.binary is not None)
        if self.binary is not None:
            _take_back(self.binary, self._bin_made, free=free)

    def __enter__(self):
        return self

    def __exit__(self, kind, *exc):
        if kind is not None:
            self.discard()
        else:
            self.close()
        return False
