# SEG-Y round trips

Updated 2026-12-03 19:28 MST

We convert a cube to SEG-Y and back with `convert`: IEEE floats come
back bit for bit, IBM floats come back rounded by no more than the
format allows, and SEG-Y read to RSF and written again is the same
file byte for byte.

## Run it

From this directory, with `gb` and the tools on `PATH` (the
[index](../README.md) says how from a source checkout):

```sh
gb plan --tree      # what would run, and why
gb run              # make every output
python3 check.py    # hold the outputs to the claims below
gb repro            # rerun apart and compare every output bit for bit
```

Every number the example depends on is in the `CFG` dictionary at the
top of `flow.py`; `check.py` reads its known answers from there too.

## The flow

A python action writes the input cube with the io layer's `create`:
24 traces of 500 samples, random values of both signs with
magnitudes spread evenly in $\log_{10}$ over six decades, from a
seeded generator, so the IBM conversion meets every exponent.
`convert` reads and writes named files, never pipes, so it runs as
plain tasks, registered once with `f.tool(resolve('convert'))`: the
cube to SEG-Y with IEEE floats (format 5, the default for a cube
that did not come from SEG-Y) and with IBM floats (`format=1`, asked
for), each back to RSF, and the IBM cube read back written to SEG-Y
a second time, as format 1 again because it was read so.

Reading SEG-Y takes `hdr=none`, which states that the trace header
table is dropped. A task has one output, and the table is a second
file `convert` would write beside the cube; this flow does not need
it, so it does not ask for it. `docs/guide/formats.md` shows a flow
that does: the read writes the table as a side file named by `hdr=`,
and a second task reads it.

`gb plan --tree` on a fresh copy:

```
cube                   run  this task has not run before
|-- ibm                run  upstream cube will rebuild
|   `-- ibm-back       run  upstream ibm will rebuild
|       `-- ibm-again  run  upstream ibm-back will rebuild
`-- ieee               run  upstream cube will rebuild
    `-- ieee-back      run  upstream ieee will rebuild
6 of 6 task(s) would run
```

## What check.py asserts, and why

```
ok   ibm.sgy layout: 57360 bytes, want 57360
ok   ieee.sgy layout: 57360 bytes, want 57360
ok   ibm-again.sgy layout: 57360 bytes, want 57360
ok   IEEE round trip: samples bit for bit: True; axes [(500, 0.004, 0.0), (24, 1.0, 0.0)], want [(500, 0.004, 0.0), (24, 1.0, 0.0)]
ok   IBM round trip: largest relative error 4.759e-07, at most 2^-21 = 4.768e-07; 53% of samples rounded
ok   SEG-Y, RSF, SEG-Y: ibm-again.sgy is ibm.sgy byte for byte: True
```

- **The layout.** A SEG-Y file is the 3200-byte textual and 400-byte
  binary reel headers, then per trace a 240-byte header and its
  samples, four bytes each:
  $3600 + 24 \times (240 + 4 \times 500) = 57360$ bytes.
- **IEEE floats are exact.** Format 5 is the samples' own encoding
  and the default, so they come back bit for bit, and so do the
  axes; the cube was made with the trace axis a SEG-Y read gives
  back ($d_2 = 1$, $o_2 = 0$, per
  [the SEG-Y spec](../../docs/specs/segy-v1.md)).
- **IBM floats round, within the format's precision.** An IBM single
  has a 24-bit fraction normalized in hexadecimal, so it keeps at
  least 21 significant bits, and the writer rounds to nearest: no
  sample may move by more than $2^{-21}$ of itself. The largest
  measured is 0.998 of that bound, and 53% of the samples moved at
  all, so the bound is both met and tested.
- **SEG-Y to RSF to SEG-Y is byte for byte.** Reading records the
  format code on the cube and writing honours it, and a normalized
  IBM word converts to IEEE and back to itself, so the second SEG-Y
  file is the first.

Replacing the IEEE result with the IBM one, or the second SEG-Y file
with the IEEE one, fails the matching claim.
