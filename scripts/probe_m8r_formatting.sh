#!/usr/bin/env bash
# probe how installed Madagascar binaries format numeric values in an
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
## probe how installed Madagascar binaries format numeric values in an
## .rsf header and in an ascii_float binary, and whether they accept a
## full-precision header written by someone else. drives the binaries as
## a black box; reads no Madagascar source.
##
## this is the evidence base for ADR 0006 (rsf output compatibility).
## re-run it to reproduce the numbers quoted there.
##
## usage:
##   scripts/probe_m8r_formatting.sh [<outdir>]
##
## default outdir: /tmp/gabbro-fmt-probe

set -eu

outdir=${1:-/tmp/gabbro-fmt-probe}
rm -rf "$outdir"
mkdir -p "$outdir"

for cmd in sfspike sfmath sfdd sfin; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "missing: $cmd" >&2; exit 1; }
done

## every writer below places its binary in outdir, not the user's tree.
export DATAPATH="$outdir/"
cd "$outdir"

hdr_value () {
    ## emit the d1 token that the writer produced for input value $1.
    sfspike n1=2 d1="$1" 2>/dev/null | grep -a '	d1=' | head -1 | tr -d '\t'
}

echo "=== 1. header float formatting: input value -> emitted token ==="
for v in 1 1.0 0.5 0.1 0.0001 0.00001 3.14159265358979 \
         0.0041234567891234 1234567 123456789 1e-12 1.5e-12 1e20 -0 \
         1e-45 1e40; do
    printf '  %-22s %s\n' "$v" "$(hdr_value "$v")"
done

echo
echo "=== 2. axis origin, same formatter ==="
sfspike n1=5 d1=0.0041234567891234 o1=-1.23456789012345 > a.rsf 2>/dev/null
grep -a -E '	(d1|o1)=' a.rsf | tr -d '\t' | sed 's/^/  /'

echo
echo "=== 3. key emission order, two identical runs ==="
sfspike n1=4 n2=3 d1=0.004 label2="Offset" > r1.rsf 2>/dev/null
sfspike n1=4 n2=3 d1=0.004 label2="Offset" > r2.rsf 2>/dev/null
## the history line carries a timestamp and the in= token carries the
## output filename; both differ by construction. compare the rest.
if diff <(grep -av -e sfspike -e '	in=' r1.rsf) \
        <(grep -av -e sfspike -e '	in=' r2.rsf) >/dev/null; then
    echo "  identical key order across runs"
else
    echo "  key order differs across runs"
fi
echo "  header of r1.rsf:"
cat -v r1.rsf | sed 's/^/    /'

echo
echo "=== 4. trailing bytes of a file-based (binary) header ==="
tail -c 24 r1.rsf | od -c | sed 's/^/  /'

echo
echo "=== 5. ascii_float binary layout ==="
sfspike n1=30 n2=3 d1=1 2>/dev/null \
    | sfmath output="x1+x2*100" 2>/dev/null \
    | sfdd form=ascii > asc.rsf 2>/dev/null
binary=$(grep -a '	in=' asc.rsf | tail -1 | sed 's/.*in="//; s/".*//')
echo "  first two lines:"
head -2 "$binary" | sed 's/^/    /'
echo "  values per line (count occurrences):"
awk '{print NF}' "$binary" | sort -n | uniq -c | sed 's/^/    /'
echo "  trailing bytes:"
tail -c 12 "$binary" | od -c | sed 's/^/  /'

echo
echo "=== 6. does the reader accept a full-precision foreign header? ==="
## hand-write a header the way gabbro would: no history line, no tabs,
## shortest-round-trip doubles rather than six-digit %g.
printf 'n1=3\nd1=0.0041234567891234\no1=-1.23456789012345\nesize=4\ndata_format="native_float"\nin="p.rsf@"\n' > p.rsf
python3 -c "
import struct
open('p.rsf@','wb').write(struct.pack('<3f', 1.0, 2.0, 3.0))
"
sfin p.rsf < /dev/null | sed 's/^/  /'

echo
echo "=== output in $outdir ==="
