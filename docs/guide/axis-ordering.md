# Axis ordering

Updated 2026-09-26 08:47 MDT

This page states the axis convention once, shows it from each of the
three places we meet it (the header, C, python), and collects the
bugs it causes, each with a snippet we ran. It is the third of three
places the convention appears, after tutorial 1 (python) and tutorial
4 (C), because a transposed index is the most common bug in this kind
of code and the least visible: it runs, and it is wrong. The decision
record for the convention is among the ADRs in `docs/adr/`.

## The convention

**Axis 1 varies fastest.** A cube of $n_1 \times n_2 \times n_3$
samples is stored with the $n_1$ samples of its first trace first,
then the $n_1$ of the second, and so on. Counting indices from zero,
the sample $(i_1, i_2, i_3)$ is element

$$k = i_1 + n_1\,(i_2 + n_2\, i_3)$$

of the binary. Stepping $i_1$ by one steps one element; stepping
$i_2$ steps $n_1$; stepping $i_3$ steps $n_1 n_2$. Axis 1 is the
trace axis (time, usually), and every axis above it numbers traces.

Everything below follows from that one statement. To follow along,
from the root of a built checkout:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
export CHECKOUT="$PWD"                  # for the C example below
mkdir -p ~/gb-guide/axis-ordering && cd ~/gb-guide/axis-ordering
```

We make a small cube whose every value names its own position: with
unit sampling and zero origins, `x1`, `x2`, `x3` are the zero-based
indices, so the sample at $(i_1, i_2, i_3)$ holds
$i_1 + 10\,i_2 + 100\,i_3$.

<!-- run -->
```sh
gbmath n1=4 n2=3 n3=2 d1=1 d2=1 d3=1 result="x1+10*x2+100*x3" pack=y > cube.rsf
gbdisfil cube.rsf
```

<!-- expect -->
```text
   0:             0            1            2            3           10
   5:            11           12           13           20           21
  10:            22           23          100          101          102
  15:           103          110          111          112          113
  20:           120          121          122          123
```

`gbdisfil` prints the binary in file order, the element number $k$ at
the left of each row: 0, 1, 2, 3 (the first trace), then 10 to 13 (the
second), and 100 only at element 12, after all $n_1 n_2 = 12$ samples
of the first $i_3$ plane.

## The header's view

The header lists the axes in this order, fastest first, `n1` to `n9`,
each with its sampling `d#`, origin `o#`, label and unit. The tools
speak the same way: a parameter ending in 1 (`n1=`, `f1=`, `rect1=`)
is about axis 1, and a tool that reports a position counts from 1 in
axis order (`gbattr` said `max = 1 at 101 1` in tutorial 1, sample 101
of axis 1 on trace 1 of axis 2).

## The python view

Numpy's default layout varies the *last* index fastest, so the reader
reverses the axes rather than moving bytes: `shape` is
$(n_3, n_2, n_1)$, the array is a map of the file itself, and
`a[i3, i2, i1]` is the sample the header calls $(i_1, i_2, i_3)$:

<!-- run -->
```python
from gabbro.io import rsf

f = rsf.open('cube.rsf')
a = f.array
print('rsf_shape', f.rsf_shape, 'shape', f.shape)
print('a[1, 2, 3] =', a[1, 2, 3])       # i3=1, i2=2, i1=3
print('first trace   ', a[0, 0])        # every i1 of (i2, i3) = (0, 0)
print('first samples ', a[0, :, 0])     # i1 = 0 on each trace of plane 0
print('file order    ', a.ravel()[:6])
print('axes[0] is axis 1:', f.axes[0].n, 'samples')
```

<!-- expect -->
```text
rsf_shape (4, 3, 2) shape (2, 3, 4)
a[1, 2, 3] = 123.0
first trace    [0. 1. 2. 3.]
first samples  [ 0. 10. 20.]
file order     [ 0.  1.  2.  3. 10. 11.]
axes[0] is axis 1: 4 samples
```

`f.axes` and `f.rsf_shape` keep the header's order; `f.shape` and
every index into `f.array` use numpy's. The rule that joins them is
short: **header axis $k$ is numpy axis $-k$.** Axis 1 is numpy's
`-1`, the last; axis 3 of this cube is numpy's `-3`, which is `0`.
We check that with a tool that works along one header axis, `gbstack`,
against numpy along the matching axis:

<!-- run -->
```sh
gbstack axis=1 < cube.rsf | gbdisfil
gbstack axis=3 < cube.rsf | gbdisfil
python3 -c "
from gabbro.io import rsf
a = rsf.open('cube.rsf').array
print(a.mean(axis=-1).ravel())
print(a.mean(axis=-3).ravel())"
```

<!-- expect -->
```text
   0:           1.5         11.5         21.5        101.5        111.5
   5:         121.5
   0:            50           51           52           53           60
   5:            61           62           63           70           71
  10:            72           73
[  1.5  11.5  21.5 101.5 111.5 121.5]
[50. 51. 52. 53. 60. 61. 62. 63. 70. 71. 72. 73.]
```

`gabbro.plot` follows the same rule in its pictures: axis 1, the last
numpy axis, runs down the page, as time does in a gather.

## The C view

In C the binary is a flat buffer, and the convention decides the loop
nest: the loop over axis 1 is the innermost, because it walks adjacent
memory, and the index is the formula above. A short program against
`libgb` prints one trace per line:

<!-- file: loops.c -->
```c
/* loops.c: axis 1 is the inner loop. */
#include <stdio.h>

#include "gb/file.h"

int main(void)
{
    gb_error  e;
    gb_file  *in;
    float     buf[24];
    int       n1, n2, n3, i1, i2, i3;

    gb_error_clear(&e);
    in = gb_open_read("cube.rsf", &e);
    if (in == NULL || gb_read_floats(in, buf, 24, &e) != 24)
        return 1;
    n1 = gb_axis_get(in, 1).n;
    n2 = gb_axis_get(in, 2).n;
    n3 = gb_axis_get(in, 3).n;
    for (i3 = 0; i3 < n3; i3++)                 /* slowest */
        for (i2 = 0; i2 < n2; i2++) {
            for (i1 = 0; i1 < n1; i1++)         /* fastest, innermost */
                printf(" %4.0f", buf[i1 + n1 * (i2 + n2 * i3)]);
            printf("\n");
        }
    gb_close(in, &e);
    return 0;
}
```

<!-- run -->
```sh
cc -std=c99 -I"$CHECKOUT/src/libgb/include" loops.c "$CHECKOUT/build-make/libgb.a" -lm -o loops
./loops
```

<!-- expect -->
```text
    0    1    2    3
   10   11   12   13
   20   21   22   23
  100  101  102  103
  110  111  112  113
  120  121  122  123
```

A tool rarely needs the whole formula. Since every axis above 1 only
numbers traces, a tool that works trace by trace reads $n_1$ values at
a time, `gb_leftsize(in, 1)` times ($n_2 n_3 \cdots$ traces), which is
how `tools/runsum` in tutorial 4 is written.

## The common bugs

Each of these runs without an error message on some input, which is
what makes them common.

**`shape[0]` taken for $n_1$.** `f.shape[0]` is the slowest axis, the
count of the highest axis, not the samples per trace. The number of
samples per trace is `f.axes[0].n`, or `f.shape[-1]`:

<!-- run -->
```python
from gabbro.io import rsf

f = rsf.open('cube.rsf')
print('shape[0]    ', f.shape[0], '(n3, the number of planes)')
print('shape[-1]   ', f.shape[-1], '(n1, the samples per trace)')
print('axes[0].n   ', f.axes[0].n)
```

<!-- expect -->
```text
shape[0]     2 (n3, the number of planes)
shape[-1]    4 (n1, the samples per trace)
axes[0].n    4
```

**`a[:, 0]` taken for a trace.** In a 2-D gather `a[:, 0]` is the
first *sample* of every trace, a time slice; the first trace is
`a[0]`. The first value of both is the same sample, so a quick check
of one number does not catch it:

<!-- run -->
```python
from gabbro.io import rsf

g = rsf.open('cube.rsf').array[0]       # plane 0: a 3-trace gather
print('g[0]    (first trace)  ', g[0])
print('g[:, 0] (first samples)', g[:, 0])
```

<!-- expect -->
```text
g[0]    (first trace)   [0. 1. 2. 3.]
g[:, 0] (first samples) [ 0. 10. 20.]
```

**The wrong numpy `axis=`.** A reduction along a trace is `axis=-1`;
`axis=0` reduces over the slowest axis, a different quantity of a
different shape. The `gbstack` comparison above is the check to
reach for: header axis $k$ is numpy axis $-k$.

**Numpy's shape handed to the writer.** `rsf.create` takes the axes in
header order and hands back an array in numpy order. Handing it the
numpy shape declares the axes backwards; for a cube that is not
symmetric the assignment is refused, but the file is already on disk,
the size the (wrong) header declares, full of zeros:

<!-- run -->
```python
from gabbro.io import rsf

a = rsf.open('cube.rsf').array
try:
    with rsf.create('wrong.rsf', axes=a.shape, pack=True) as w:
        w.array[:] = a
except ValueError as exc:
    print('refused:', exc)
```

<!-- expect -->
```text
refused: could not broadcast input array from shape (2,3,4) into shape (4,3,2)
```

<!-- run -->
```sh
gbin wrong.rsf
gbattr want=max wrong.rsf
rm wrong.rsf
```

<!-- expect -->
```text
wrong.rsf:
    in="stdin"
    esize=4 type=float form=native 
    n1=2           d1=1           o1=0          
    n2=3           d2=1           o2=0          
    n3=4           d3=1           o3=0          
	24 elements 96 bytes
0
```

The writer does not remove the file when the block raises, so we
removed it ourselves. The right call passes `f.axes` (or the header
order, `axes=[4, 3, 2]`). When every axis has the same length the
assignment succeeds and the file is silently transposed, so the axes
belong in header order from the start, not fixed by eye afterwards.

**The raw binary reshaped in header order.** A binary read by hand,
with `numpy.fromfile` on a split file's `@` binary, is a flat run in
file order. Reshaped to $(n_1, n_2, n_3)$ in numpy's default layout it
is scrambled; reshaped to numpy's order, or to header order with
`order='F'`, it is right:

<!-- run -->
```sh
gbmath n1=4 n2=3 n3=2 d1=1 d2=1 d3=1 result="x1+10*x2+100*x3" binary=beside > raw.rsf
```

<!-- expect -->
```text
math: binary=beside: the binary will sit next to the header as a second file; a packed file (pack=y) is one file and cannot be orphaned
```

<!-- run -->
```python
import numpy as np

raw  = np.fromfile('raw.rsf@', dtype='float32')
bad  = raw.reshape((4, 3, 2))                   # header order, numpy layout
good = raw.reshape((2, 3, 4))                   # numpy order: a[i3, i2, i1]
also = raw.reshape((4, 3, 2), order='F')        # header order: a[i1, i2, i3]
print('bad[0, 0]    ', bad[0, 0])
print('good[0, 0]   ', good[0, 0])
print('also[:, 0, 0]', also[:, 0, 0])
```

<!-- expect -->
```text
bad[0, 0]     [0. 1.]
good[0, 0]    [0. 1. 2. 3.]
also[:, 0, 0] [0. 1. 2. 3.]
```

The Fortran-ordered view is correct and is the header's own order,
`also[i1, i2, i3]`; it is also the one to avoid mixing with arrays
from `gabbro.io.rsf`, which are always in numpy order. `rsf.open`
reads the binary for us, wherever `in=` says it is, and is the better
answer.

**The loop nest turned inside out.** A C loop that takes axis 1 as
the slowest reads the same buffer with the axes reversed; it runs, and
prints the wrong values in every row:

<!-- run -->
```sh
sed 's/buf\[i1 + n1 \* (i2 + n2 \* i3)\]/buf[i3 + n3 * (i2 + n2 * i1)]/' loops.c > wrong.c
cc -std=c99 -I"$CHECKOUT/src/libgb/include" wrong.c "$CHECKOUT/build-make/libgb.a" -lm -o wrong
./wrong
```

<!-- expect -->
```text
    0   12  100  112
    2   20  102  120
   10   22  110  122
    1   13  101  113
    3   21  103  121
   11   23  111  123
```

The fix is the formula, with the loop over $i_1$ innermost.

## Where the convention is recorded

- `docs/specs/rsf-v1.md` states it as part of the format ("Axis 1 is
  fastest-varying (contiguous on disk)").
- The docstring of `python/gabbro/io/rsf.py` and of the storage
  interface (`python/gabbro/io/store.py`) state it for python.
- Its decision record is among the ADRs in `docs/adr/`.
