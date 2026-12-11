# The data model

Updated 2026-12-11 12:03 MST

This page describes an RSF file as gabbro reads and writes it: a
header and a binary, the element types, the two layouts on disk and
`GB_DATAPATH`, the history lines a header carries, and the provenance
sidecar a flow writes beside each output. The normative statements
are `docs/specs/rsf-v1.md` for the format and
`docs/specs/gabbro-prov-1.md` for the sidecar.

To follow along, from the root of a built checkout, with
`GB_DATAPATH` set as `docs/getting-started.md` asks:

<!-- run -->
```sh
export PATH="$PWD/build-make:$PATH"     # the tools
export PYTHONPATH="$PWD/python"         # import gabbro, no install needed
mkdir -p ~/gb-guide/data-model && cd ~/gb-guide/data-model
```

## A file is a header and a binary

A file holds one hypercube of up to nine axes. The header is text: a
sequence of `key=value` bindings, one per line in the files gabbro
writes, describing the cube; the binary is the samples, raw, in the
order of `docs/guide/axis-ordering.md` (axis 1 fastest). We make a
small one and print its header:

<!-- run -->
```sh
gbspike n1=4 n2=2 k1=2 mag=3 pack=y > spikes.rsf
sed -n '1,/^in=/p' spikes.rsf
```

<!-- expect -->
```text
# spike 0.1.0 n1:4 n2:2 k1:2 mag:3
n1=4
d1=0.004
o1=0
label1="Time"
unit1="s"
n2=2
d2=0.1
o2=0
label2="Distance"
unit2="km"
esize=4
data_format="native_float"
in="stdin"
```

The keys, in the order a reader needs them:

- `n1` to `n9` are the axis lengths; `d#` the sampling interval, `o#`
  the origin, so sample $i$ of axis $k$ is at $o_k + i\thinspace d_k$;
  `label#` and `unit#` name it. A missing axis has length 1.
- `data_format` names the element type and byte order; `esize` is the
  bytes per element, and must agree with it.
- `in=` says where the binary is, and is the only thing a reader
  follows to find it.
- Any other key is free metadata, carried along by the tools.

When a key is bound twice, the later binding wins. Numbers are
written in full, never in exponent notation (`d1=0.004`, not
`4e-03`), and read either way.

## Element types

`data_format` pairs a type with a byte order. `native_` is the host's
own order, `xdr_` is big-endian, and `ascii_float` is text, one
decimal per element. `gbdd` converts between them, and the python
reader maps each to a numpy dtype:

<!-- run -->
```sh
gbdd type=int < spikes.rsf pack=y > ints.rsf
gbdd form=xdr < spikes.rsf pack=y > xdr.rsf
python3 -c "
from gabbro.io import rsf
for name in ('spikes.rsf', 'ints.rsf', 'xdr.rsf'):
    f = rsf.open(name)
    print(name, f.data_format, f.esize, f.dtype.str, f.array[0].tolist())"
```

<!-- output -->
```text
spikes.rsf native_float 4 <f4 [0.0, 3.0, 0.0, 0.0]
ints.rsf native_int 4 <i4 [0, 3, 0, 0]
xdr.rsf xdr_float 4 >f4 [0.0, 3.0, 0.0, 0.0]
```
<!-- expect: xdr.rsf xdr_float 4 >f4 [0.0, 3.0, 0.0, 0.0] -->
<!-- expect: native_int 4 -->

The `<` is this machine's little-endian order; on a big-endian host
the native types would read `>`. The readers take `native_float`,
`native_int`, `native_complex` (two floats per element),
`native_uchar`, `xdr_float`, and `ascii_float`. Most computing tools
take float data and say "run dd first" otherwise. The python writer
refuses `ascii_float`; the C tools write it.

## Where the binary lives: packed and split

A file has one of two layouts, and `in=` says which.

**Packed** (`in="stdin"`) puts the binary in the same file, after the
header, a blank line, and three separator bytes (form feed, form
feed, end of transmission). It is one self-contained file, the layout
of every pipe and of every flow output by default.

**Split** puts the header where we named it and the binary in a
mirror of the header's directory under `GB_DATAPATH`, named after the
header with `@` appended, and records its absolute path in `in=`:

<!-- run -->
```sh
gbspike n1=4 n2=2 k1=2 mag=3 > split.rsf
wc -c < split.rsf
export dp=$(cd "$GB_DATAPATH" && pwd -P)  # the spellings the writer records:
export here=$(pwd -P)                     # resolved, where a link is on the way
grep '^in=' split.rsf | sed "s|$dp|\$GB_DATAPATH|; s|$here|\$PWD|"
```

<!-- output -->
```text
379
in="$GB_DATAPATH$PWD/split.rsf@"
```
<!-- expect: in="$GB_DATAPATH -->

The header is a few hundred bytes of text on backed-up storage, and
the samples went to scratch. Under the home directory, where the
setup block puts us, the mirror is `$GB_DATAPATH/myhome/` and the
path below the home, so a reader sees
`in="$GB_DATAPATH/myhome/gb-guide/data-model/split.rsf@"`; the output
above is the project's checks', which run outside the home, where the
mirror is `$GB_DATAPATH` and the header's absolute directory. The
home is the one the password file names, not `$HOME`; a path through
a symbolic link is written as it resolves (so the `sed` lines resolve
theirs first); and a top-level `myhome` outside the home maps to
`myhome_`, so the two never meet. The mapping runs backwards exactly,
which is what lets `gb orphans` find a binary whose header is gone:

<!-- run -->
```sh
rm split.rsf
gb orphans | sed -e "s|$dp|\$GB_DATAPATH|g" \
    -e "s|$GB_DATAPATH|\$GB_DATAPATH|g" -e "s|$here|\$PWD|g"
```

<!-- output -->
```text
orphan          32B  $GB_DATAPATH$PWD/split.rsf@
                     header gone:      $PWD/split.rsf
0 binaries in place, 1 stale (32B), 0 other, under $GB_DATAPATH
gb orphans --remove lists what would go, and --remove --yes deletes it
```
<!-- expect: header gone: -->

Before `gb orphans --remove` lists anything it reads every header
under the current directory for its `in=` and keeps a binary one of
them names, because a header that was moved still reads its binary.
It reads no other directory. After a project is moved, every binary
of it reads as an orphan, and from a directory that does not hold the
moved project they are all listed to go. The listing names the
directory it read and says what that leaves out:

<!-- run -->
```sh
mkdir -p proj other
gbspike n1=4 n2=2 > proj/shot.rsf
mv proj proj_moved
(cd other && gb orphans --remove) | sed -n -e '/^read /,$p' |
    sed -e "s|$dp|\$GB_DATAPATH|g" \
        -e "s|$GB_DATAPATH|\$GB_DATAPATH|g" -e "s|$here|\$PWD|g"
```

<!-- output -->
```text
read 0 header(s) under $PWD/other for their in=
would go        32B  $GB_DATAPATH$PWD/split.rsf@
would go        32B  $GB_DATAPATH$PWD/proj/shot.rsf@
a header moved outside the directory read ($PWD/other) still needs its binary, which is then listed here; --read DIR reads the headers under DIR as well
2 stale binaries would be removed (64B); gb orphans --remove --yes removes them
```
<!-- expect: still needs its binary -->

`split.rsf@` is an orphan in fact, since we removed its header, but
`proj_moved/shot.rsf` still reads `proj/shot.rsf@`, and `gb orphans
--remove --yes` run from `other` would delete both. `--read DIR` has
the headers under `DIR` read as well, and is given once for each
directory, so naming the moved project keeps its binary:

<!-- run -->
```sh
(cd other && gb orphans --remove --read ../proj_moved) |
    sed -n -e '/^read /,$p' |
    sed -e "s|$dp|\$GB_DATAPATH|g" \
        -e "s|$GB_DATAPATH|\$GB_DATAPATH|g" -e "s|$here|\$PWD|g"
```

<!-- output -->
```text
read 0 header(s) under $PWD/other for their in=
read 1 header(s) under $PWD/proj_moved for their in=
kept            32B  $GB_DATAPATH$PWD/proj/shot.rsf@
                     named by:         $PWD/proj_moved/shot.rsf
would go        32B  $GB_DATAPATH$PWD/split.rsf@
a header moved outside the directories read ($PWD/other, $PWD/proj_moved) still needs its binary, which is then listed here; --read DIR reads the headers under DIR as well
1 stale binaries would be removed (32B); gb orphans --remove --yes removes them
```
<!-- expect: named by: -->

So after a project is moved, run `gb orphans --remove` from a
directory that holds it, or name it with `--read`, and add `--yes`
only once the listing names every place a header may have gone.

A script reads the listing with `--json`: one record for each binary
of the mirror on stdout, with its `binary`, `header`, `status` and
`bytes`. With `--remove`, `--json` does what `--remove` does and each
record says it in one more key, `action`: `would go` in the dry run
and `removed` under `--yes` for a stale binary no header read names,
`kept` for every other binary, and `failed`, with a `reason` beside
it, for one that could not be removed. The lines that are not about
one binary (the totals, the directories read, the sentence about a
moved header) then go to stderr, so stdout is the list alone:

<!-- run -->
```sh
(cd other && gb orphans --remove --json --read ../proj_moved 2> /dev/null) |
    python3 -c "
import json, sys
for r in json.load(sys.stdin):
    print(r['action'].ljust(9), r['binary'].rsplit('/', 1)[1])" | sort
```

<!-- expect -->
```text
kept      shot.rsf@
would go  split.rsf@
```

Before `gb orphans --remove` lists anything it reads every header
under the current directory for its `in=` and keeps a binary one of
them names, because a header that was moved still reads its binary.
It reads no other directory. After a project is moved, every binary
of it reads as an orphan, and from a directory that does not hold the
moved project they are all listed to go. The listing names the
directory it read and says what that leaves out:

<!-- run -->
```sh
mkdir -p proj other
gbspike n1=4 n2=2 > proj/shot.rsf
mv proj proj_moved
(cd other && gb orphans --remove) | sed -n -e '/^read /,$p' |
    sed -e "s|$dp|\$GB_DATAPATH|g" \
        -e "s|$GB_DATAPATH|\$GB_DATAPATH|g" -e "s|$here|\$PWD|g"
```

<!-- output -->
```text
read 0 header(s) under $PWD/other for their in=
would go        32B  $GB_DATAPATH$PWD/split.rsf@
would go        32B  $GB_DATAPATH$PWD/proj/shot.rsf@
a header moved outside the directory read ($PWD/other) still needs its binary, which is then listed here; --read DIR reads the headers under DIR as well
2 stale binaries would be removed (64B); gb orphans --remove --yes removes them
```
<!-- expect: still needs its binary -->

`split.rsf@` is an orphan in fact, since we removed its header, but
`proj_moved/shot.rsf` still reads `proj/shot.rsf@`, and `gb orphans
--remove --yes` run from `other` would delete both. `--read DIR` has
the headers under `DIR` read as well, and is given once for each
directory, so naming the moved project keeps its binary:

<!-- run -->
```sh
(cd other && gb orphans --remove --read ../proj_moved) |
    sed -n -e '/^read /,$p' |
    sed -e "s|$dp|\$GB_DATAPATH|g" \
        -e "s|$GB_DATAPATH|\$GB_DATAPATH|g" -e "s|$here|\$PWD|g"
```

<!-- output -->
```text
read 0 header(s) under $PWD/other for their in=
read 1 header(s) under $PWD/proj_moved for their in=
kept            32B  $GB_DATAPATH$PWD/proj/shot.rsf@
                     named by:         $PWD/proj_moved/shot.rsf
would go        32B  $GB_DATAPATH$PWD/split.rsf@
a header moved outside the directories read ($PWD/other, $PWD/proj_moved) still needs its binary, which is then listed here; --read DIR reads the headers under DIR as well
1 stale binaries would be removed (32B); gb orphans --remove --yes removes them
```
<!-- expect: named by: -->

So after a project is moved, run `gb orphans --remove` from a
directory that holds it, or name it with `--read`, and add `--yes`
only once the listing names every place a header may have gone.

A script reads the listing with `--json`: one record for each binary
of the mirror on stdout, with its `binary`, `header`, `status` and
`bytes`. With `--remove`, `--json` does what `--remove` does and each
record says it in one more key, `action`: `would go` in the dry run
and `removed` under `--yes` for a stale binary no header read names,
`kept` for every other binary, and `failed`, with a `reason` beside
it, for one that could not be removed. The lines that are not about
one binary (the totals, the directories read, the sentence about a
moved header) then go to stderr, so stdout is the list alone:

<!-- run -->
```sh
(cd other && gb orphans --remove --json --read ../proj_moved 2> /dev/null) |
    python3 -c "
import json, sys
for r in json.load(sys.stdin):
    print(r['action'].ljust(9), r['binary'].rsplit('/', 1)[1])" | sort
```

<!-- expect -->
```text
kept      shot.rsf@
would go  split.rsf@
```

Which layout a writer picks is one rule shared by every tool, by
`rsf.create` in python, and by the flow engine: a pipe always packs;
`pack=y` packs; otherwise a named output splits under `GB_DATAPATH`,
and without `GB_DATAPATH` it is refused. The rare third form,
`binary=beside`, puts `<name>@` next to the header with a relative
`in=`, and says so:

<!-- run -->
```sh
gbspike n1=4 n2=2 binary=beside > beside.rsf
ls beside.rsf*
grep '^in=' beside.rsf
```

<!-- expect -->
```text
spike: binary=beside: the binary will be written next to the header as a second file; a packed file (pack=y) is one file and cannot be orphaned
beside.rsf
beside.rsf@
in="beside.rsf@"
```

A reader follows `in=` and nothing else, so all three read the same
way, in gabbro and in any other reader of the format. A relative
`in=` is resolved against the header's own directory.

## A binary holds exactly what the header declares

The size of the binary is $n_1 n_2 \cdots n_9$ times `esize`, and the
readers hold it to that: a binary one byte short or one byte long is
refused at open, with both counts, rather than read as a shorter or
padded cube. We cut the last sample off a packed file:

<!-- run: refuses -->
```sh
python3 -c "
b = open('spikes.rsf', 'rb').read()
open('short.rsf', 'wb').write(b[:-4])"
gbattr short.rsf
```

<!-- expect -->
```text
attr: short.rsf: packed binary holds 28 bytes, header declares 32
```

A header is capped at 1 MiB, and one that runs past the cap is
refused. `docs/specs/rsf-v1.md` lists every refusal.

## History lines

Every gabbro tool writes one line into the header of what it writes,
`# tool version params < inputs`, after the lines of its input, so
the header reads as the file's lineage, oldest first:

<!-- run -->
```sh
gbspike n1=6 | gbwindow n1=4 | gbscale dscale=2 pack=y > hist.rsf
head -n 3 hist.rsf
python3 -c "
from gabbro.io import rsf
print(rsf.open('hist.rsf').history)"
```

<!-- output -->
```text
# spike 0.1.0 n1:6
# window 0.1.0 n1:4 < -
# scale 0.1.0 dscale:2 < -
['# spike 0.1.0 n1:6', '# window 0.1.0 n1:4 < -', '# scale 0.1.0 dscale:2 < -']
```
<!-- expect: n1:4 < - -->
<!-- expect: dscale:2 < - -->

Every `=` in the line becomes `:`, so no token of it binds a key, and
it holds no clock, working directory, or user, so the same command
writes the same bytes. A piped input is named `-`. A line another
program wrote is kept as it is and binds nothing.

## The provenance sidecar

A flow output also gets a sidecar, `<output>.prov.json`, written by
the engine beside it: schema `gabbro.prov/1`, the task and its key,
each tool (per stage, for a pipeline) with its version, build hash,
and parameters with defaults filled in, the digest of every input and
of the output, the allowlisted environment, the start time, the wall
time, and the host. We make one with a one-task flow:

<!-- file: flow.py -->
```python
from gabbro import tools as T


def build(f):
    f.run('out.rsf', pipeline=[T.spike(n1=4), T.scale(dscale=2)])
```

<!-- run -->
```sh
gb run --jobs 1
python3 -c "
import json
prov = json.load(open('out.rsf.prov.json'))
print(sorted(prov))
print([s['tool'] for s in prov['stages']], prov['stages'][1]['params'])"
```

<!-- expect -->
```text
local pool: 1 cpus (--jobs)
1 task(s) ran, 0 up to date
['elapsed_s', 'engine_version', 'env', 'host', 'inputs', 'key', 'output_hash', 'params', 'schema', 'stages', 'started', 'target', 'task', 'tool', 'tool_hash', 'tool_id']
['spike', 'scale'] {'axis': '0', 'dscale': '2', 'rscale': '1'}
```

The two records complement each other. The history lines travel
inside the file through any copy, but carry no digests; the sidecar
carries the digests and the key, and describes the bytes beside it (a
task that fails removes output and sidecar together). `gb lineage`
draws a file's ancestry from its sidecars, and falls back on its
history lines where there is no sidecar. `docs/guide/provenance.md`
reads both back, and `docs/guide/rebuild-model.md` says what the key
is made of.

## From python

`gabbro.io.rsf` reads and writes the format without the C library.
`rsf.open` reads the header at once and maps the binary on first use,
read-only and without a copy; `header` holds the free keys, `axes` the
axes in header order, `shape` numpy's order, `history` the lines
above. `rsf.create` writes, by the same layout rule as the tools
(`pack=True`, the `GB_DATAPATH` mirror otherwise, `binary='beside'`),
and takes its axes in header order. The sampling of an axis goes in
`axes=`, as `rsf.Axis(n, d, o)`: a `d1` given in `keys=` is not
written, and a warning names it when its value is not the axis's.

<!-- run -->
```python
from gabbro.io import rsf

axes = [rsf.Axis(n=5, d=0.004, o=0.0, label='Time', unit='s')]
with rsf.create('made.rsf', axes=axes, pack=True,
                history='# made by hand in python') as w:
    w.array[:] = [0, 1, 2, 3, 4]
f = rsf.open('made.rsf')
print(f.header['data_format'], f.axes[0], f.history, f.array.tolist())
```

<!-- expect -->
```text
native_float Axis(n=5, d=0.004, o=0.0, label='Time', unit='s') ['# made by hand in python'] [0.0, 1.0, 2.0, 3.0, 4.0]
```

Tutorial 1 reads and plots a real gather this way, and
`docs/guide/python-cookbook.md` has the other recipes.
