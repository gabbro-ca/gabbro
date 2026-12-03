"""gabbro's kernels in process, with the axes a ``gb`` tool keeps.

Every function takes either a plain array or a cube. A plain array goes
in and a plain array comes out, as numpy users expect. A :class:`Cube`
(or an RSF file object, or a path to one) goes in and a :class:`Cube`
comes out, with its axes, header keys and history updated by the same
code the ``gb`` tool uses for its output header (``fft1`` gives a
frequency axis, ``window`` new origins and intervals, ``bandpass`` reads
``d1`` from the axes). So

>>> import gabbro_rs as gr
>>> spec = gr.fft1(gr.bandpass(gr.open("shots.rsf"), flo=5, fhi=60))
>>> spec.write("spec.rsf")

does what ``gb bandpass --flo 5 --fhi 60 shots.rsf | gb fft1 > spec.rsf``
does, without a subprocess or an intermediate file.

``Cube`` and ``Axis`` are Rust types (the core's ``Meta`` and ``Axis``),
so Python and the CLI share one implementation of every header rule.
Axes are in RSF order (axis 1 first), which is numpy's last axis: a cube
of shape ``(n3, n2, n1)`` has ``axes == (axis1, axis2, axis3)``.
"""

# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

from . import _gabbro_rs as kernels
from ._gabbro_rs import Axis, Cube, __version__, bandpass, chain, fft1, ifft1, open, smooth, transp, window

__all__ = ["Axis", "Cube", "open", "window", "smooth", "bandpass", "fft1", "ifft1", "transp", "chain", "kernels"]
