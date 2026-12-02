"""gabbro's kernels in process, with the axes a ``gb`` tool keeps.

Every function takes either a plain array or a cube. A plain array goes
in and a plain array comes out, as numpy users expect. A :class:`Cube`
(or an RSF file, or a path to one) goes in and a :class:`Cube` comes out,
with its axes, header keys and history updated the way the matching
``gb`` tool updates its output header: ``fft1`` gives a frequency axis,
``window`` new origins and intervals, ``bandpass`` reads ``d1`` from the
axes. So

>>> import gabbro_rs as gr
>>> spec = gr.fft1(gr.bandpass(gr.open("shots.rsf"), flo=5, fhi=60))
>>> spec.write("spec.rsf")

does what ``gb bandpass --flo 5 --fhi 60 shots.rsf | gb fft1 > spec.rsf``
does, without a subprocess or an intermediate file.

Axes are in RSF order (axis 1 first), which is numpy's last axis: a cube
of shape ``(n3, n2, n1)`` has ``axes == (axis1, axis2, axis3)``.
"""

# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

import os
import re
from dataclasses import dataclass, field

import numpy as np

from . import _gabbro_rs as kernels

__version__ = kernels.__version__
__all__ = ["Axis", "Cube", "open", "window", "smooth", "bandpass", "fft1", "ifft1", "transp", "kernels"]

## the numpy dtype each RSF format maps as; the core refuses ascii_float
DTYPES = {
    "native_float": "=f4",
    "xdr_float": ">f4",
    "native_double": "=f8",
    "native_complex": "=c8",
    "native_int": "=i4",
    "native_short": "=i2",
    "native_uchar": "u1",
}

## header keys that are the shape or the binary, not free keys
_RESERVED = re.compile(r"(?:[ndo]|label|unit)[1-9]|esize|data_format|in")


@dataclass(frozen=True)
class Axis:
    """One axis: n samples from o in steps of d, with an optional label and unit."""

    n: int
    d: float = 1.0
    o: float = 0.0
    label: str | None = None
    unit: str | None = None

    @classmethod
    def of(cls, a):
        """An Axis from anything with n, d, o, label and unit (``gabbro.io.rsf.Axis`` too)."""
        return a if isinstance(a, cls) else cls(int(a.n), float(a.d), float(a.o), a.label, a.unit)

    def coords(self):
        """The sample coordinates, ``o + d * arange(n)``."""
        return self.o + self.d * np.arange(self.n)


@dataclass
class Cube:
    """An array with its RSF axes, free header keys and history lines.

    What a ``gb`` tool reads and writes, held in memory (or memory-mapped,
    from :func:`open`). ``data`` is in numpy order, so ``axes[0]`` is
    ``data.shape[-1]``.
    """

    data: np.ndarray
    axes: tuple
    keys: dict = field(default_factory=dict)
    history: list = field(default_factory=list)

    def __post_init__(self):
        self.data = np.asanyarray(self.data)  # a memmap stays one
        self.axes = tuple(Axis.of(a) for a in self.axes)
        counts = tuple(a.n for a in self.axes)
        if counts != self.data.shape[::-1]:
            raise ValueError(f"the axes count {counts} (axis 1 first) but the data has shape {self.data.shape}")

    @classmethod
    def from_array(cls, a, axes=None, keys=None, history=None):
        """A cube of `a`, with unit axes (d=1, o=0) wherever `axes` doesn't say."""
        a = np.asarray(a)
        if axes is None:
            axes = [Axis(n) for n in a.shape[::-1]]
        return cls(a, axes, dict(keys or {}), list(history or []))

    shape = property(lambda self: self.data.shape)
    ndim = property(lambda self: self.data.ndim)
    dtype = property(lambda self: self.data.dtype)

    def __array__(self, dtype=None, copy=None):
        if dtype is not None and np.dtype(dtype) != self.data.dtype:
            return self.data.astype(dtype)
        return np.array(self.data, copy=True) if copy else self.data

    def __repr__(self):
        ax = ", ".join(f"{a.label or '?'}[{a.n}]" for a in self.axes)
        return f"<Cube {self.data.dtype} axes=({ax})>"

    def write(self, path, *, pack=False, beside=False):
        """Write the cube as an RSF file with the same writer ``gb`` uses.

        The binary goes where a tool's would: under GB_DATAPATH, inside
        the file with ``pack=True``, or next to it with ``beside=True``.
        RSF has no double complex, so a complex128 cube is written as
        native_complex, each value rounded once, as ``gb fft1`` does.
        """
        data = self.data.astype(np.complex64) if self.data.dtype == np.complex128 else self.data
        kernels.write_rsf(os.fspath(path), data, self.axes, list(self.keys.items()), list(self.history), pack, beside)

    def _then(self, data, axes, tool, params, keys=None):
        """The cube a tool makes from this one: new data and axes, the keys
        carried over (or `keys`), and a history line for the call."""
        return Cube(np.asarray(data), axes, dict(self.keys if keys is None else keys), self.history + [_stamp(tool, params)])


def open(path):
    """An RSF file as a cube, its samples memory-mapped (read-only) where they lie."""
    h = kernels.read_rsf(os.fspath(path))
    axes = tuple(Axis(*a) for a in h["axes"])
    shape = tuple(a.n for a in axes)[::-1]
    dtype = np.dtype(DTYPES[h["data_format"]])
    file, offset = h["binary"]
    if np.prod(shape) == 0:
        data = np.empty(shape, dtype)
    else:
        data = np.memmap(file, dtype=dtype, mode="r", offset=offset, shape=shape)
    return Cube(data, axes, dict(h["keys"]), list(h["history"]))


def _as_cube(x):
    """`x` as a cube when it carries axes (a Cube, an RSF file object, a
    path), else None for a plain array."""
    if isinstance(x, Cube):
        return x
    if isinstance(x, (str, os.PathLike)):
        return open(x)
    if hasattr(x, "axes") and hasattr(x, "__array__"):  # gabbro.io.rsf.RsfFile
        header = getattr(x, "header", {}) or {}
        history = getattr(x, "history", [])
        history = history() if callable(history) else history
        keys = {k: v for k, v in header.items() if not _RESERVED.fullmatch(k)}
        return Cube(np.asarray(x), x.axes, keys, list(history or []))
    return None


def _stamp(tool, params):
    """A "# " history line in the form gb writes: the tool, the version,
    then each parameter given as key:value."""

    def sane(v):
        if isinstance(v, bool):
            v = "y" if v else "n"
        return re.sub(r"[\s=]", lambda m: ":" if m.group() == "=" else " ", str(v))

    given = " ".join(f"{sane(k)}:{sane(v)}" for k, v in params.items() if v is not None)
    return f"# {tool} {__version__} (python) {given}".rstrip()


def window(a, *, squeeze=True, **sel):
    """Keep a regular subset of every axis, as ``gb window`` does.

    ``f1``, ``j1`` and ``n1`` pick samples (first, stride, count), and
    ``min1``/``max1`` pick by coordinate, the same for every axis up to 9.
    On a cube the coordinates come from its axes and the result's axes
    start and step where the window does. On a plain array they come from
    ``d1``/``o1`` (default 1 and 0). With squeeze, length-1 axes move
    behind the others, as the tool moves them. Any dtype.
    """
    c = _as_cube(a)
    if c is None:
        return kernels.window(a, squeeze=squeeze, **sel)[0]
    data, axes = kernels.window(c.data, axes=c.axes, squeeze=squeeze, **sel)
    return c._then(data, [Axis(*x) for x in axes], "window", sel)


def smooth(a, *, repeat=1, out=None, **rect):
    """Triangle smoothing of radius ``rect<i>`` along axis i, as ``gb smooth``
    does. float32 or float64, and the result keeps the precision."""
    c = _as_cube(a)
    if c is None:
        return kernels.smooth(a, repeat=repeat, out=out, **rect)
    data = kernels.smooth(c.data, repeat=repeat, out=out, **rect)
    return c._then(data, c.axes, "smooth", dict(rect, repeat=repeat if repeat != 1 else None))


def bandpass(a, d1=None, *, flo=None, fhi=None, nlo=4, nhi=4, pad=False, out=None):
    """Zero-phase Butterworth bandpass along axis 1, as ``gb bandpass`` does.

    On a cube the sampling interval is its axis 1's ``d``; a plain array
    needs ``d1``. Corners are in cycles per unit of axis 1.
    """
    c = _as_cube(a)
    if c is None:
        if d1 is None:
            raise TypeError("bandpass() of a plain array needs d1, the sampling interval of axis 1")
        return kernels.bandpass(a, d1, flo=flo, fhi=fhi, nlo=nlo, nhi=nhi, pad=pad, out=out)
    if d1 is not None:
        raise TypeError("d1 comes from the cube's axis 1; set it there instead")
    data = kernels.bandpass(c.data, c.axes[0].d, flo=flo, fhi=fhi, nlo=nlo, nhi=nhi, pad=pad, out=out)
    params = dict(flo=flo, fhi=fhi, nlo=nlo if nlo != 4 else None, nhi=nhi if nhi != 4 else None, pad=pad or None)
    return c._then(data, c.axes, "bandpass", params)


def fft1(a, *, norm="backward", n1=None, opt=False):
    """The half spectrum of every trace along axis 1, as ``gb fft1`` does.

    Traces are zero-padded to ``n1`` (rounded up to a 2,3,5,7,11-smooth
    length with ``opt``). On a cube, axis 1 becomes Frequency from 0 in
    steps of 1/(nfft d1), and the time axis it replaced is recorded in the
    keys (``fft1_n``, ``fft1_d1``, ...) so :func:`ifft1` gives it back.
    float32 gives complex64, float64 complex128.
    """
    c = _as_cube(a)
    if c is None:
        return kernels.fft1(a, norm=norm, n1=n1, opt=opt)
    nfft = n1 if n1 is not None else c.data.shape[-1]
    if opt:
        nfft = kernels.fft_size(nfft)
    axis, keys = kernels.fft1_axis(c.axes[0], nfft)  # refuses an axis 1 without a positive d1
    data = kernels.fft1(c.data, norm=norm, n1=nfft)
    params = dict(norm=norm if norm != "backward" else None, n1=n1, opt=opt or None)
    return c._then(data, (Axis(*axis),) + c.axes[1:], "fft1", params, keys={**c.keys, **dict(keys)})


def ifft1(spec, *, n1=None, norm="backward"):
    """The real traces whose half spectra are `spec`, as ``gb fft1 --inv`` does.

    On a cube the length and axis 1 come back from what :func:`fft1`
    recorded (``n1`` overrides the length), and the ``fft1_`` keys are
    dropped. A plain spectrum is restored to ``n1`` (default 2 (bins-1)).
    """
    c = _as_cube(spec)
    if c is None:
        return kernels.ifft1(spec, n1=n1, norm=norm)
    nfft, axis = kernels.ifft1_axis(c.axes[0], c.data.shape[-1], n1, list(c.keys.items()))
    data = kernels.ifft1(c.data, n1=nfft, norm=norm)
    keys = {k: v for k, v in c.keys.items() if not k.startswith("fft1_")}
    params = dict(inv=True, n1=n1, norm=norm if norm != "backward" else None)
    return c._then(data, (Axis(*axis),) + c.axes[1:], "fft1", params, keys=keys)


def transp(a, plane=12):
    """Swap two axes, named as two RSF digits (12 swaps numpy's last two),
    as ``gb transp`` does. An axis past the last counts as length 1. Any dtype."""
    c = _as_cube(a)
    if c is None:
        return kernels.transp(a, plane)
    data = kernels.transp(c.data, plane)
    pa, pb = sorted(divmod(plane, 10))
    axes = list(c.axes) + [Axis(1)] * max(0, pb - len(c.axes))
    axes[pa - 1], axes[pb - 1] = axes[pb - 1], axes[pa - 1]
    return c._then(data, axes, "transp", dict(plane=plane))
