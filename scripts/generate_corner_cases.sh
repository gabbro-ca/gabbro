#!/usr/bin/env bash
# generate corner-case .rsf files by driving installed Madagascar
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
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
## generate corner-case .rsf files by driving installed Madagascar
## binaries as a black box, so scripts/rsf_probe.py can observe every
## data_format variant, the stdin inline-binary separator, DATAPATH
## placement behavior, and 4D+ axis counts.
##
## reads no Madagascar source. binaries only. output goes to a fresh
## temp dir so nothing pollutes the user's DATAPATH.
##
## usage:
##   scripts/generate_corner_cases.sh <input.rsf> [<outdir>]
##
## default outdir: /tmp/gabbro-corner-cases

set -eu

input=${1:?usage: $0 <input.rsf> [outdir]}
outdir=${2:-/tmp/gabbro-corner-cases}
mkdir -p "$outdir"

## absolute path in case the input's binary is resolved relative to
## its directory.
inputabs=$(cd "$(dirname "$input")" && pwd)/$(basename "$input")

for cmd in sfdd sfattr sfspray; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "missing: $cmd" >&2; exit 1; }
done

echo "=== 1. data_format variants ==="
for fmt in ascii_float xdr_float native_int native_uchar; do
    if sfdd form="$fmt" < "$inputabs" > "$outdir/fmt_${fmt}.rsf" 2>"$outdir/fmt_${fmt}.err"; then
        echo "  wrote fmt_${fmt}.rsf"
    else
        echo "  (fmt_${fmt} failed; see $outdir/fmt_${fmt}.err)"
    fi
done

echo "=== 2. inline binary attempts (form=native_float no-op) ==="
## attempt A: force output to stdout via `out=stdout` param.
if sfdd form=native_float out=stdout < "$inputabs" > "$outdir/inline_a.rsf" 2>"$outdir/inline_a.err"; then
    echo "  wrote inline_a.rsf (out=stdout)"
fi
## attempt B: unset DATAPATH so the writer cannot place a binary.
if env -u DATAPATH sfdd form=native_float < "$inputabs" > "$outdir/inline_b.rsf" 2>"$outdir/inline_b.err"; then
    echo "  wrote inline_b.rsf (no DATAPATH)"
fi
## attempt C: point DATAPATH at /dev/null so any file placement fails.
if DATAPATH=/dev/null/ sfdd form=native_float < "$inputabs" > "$outdir/inline_c.rsf" 2>"$outdir/inline_c.err"; then
    echo "  wrote inline_c.rsf (DATAPATH=/dev/null/)"
fi

echo "=== 3. DATAPATH placement ==="
dp=$outdir/datapath_target/
mkdir -p "$dp"
if DATAPATH="$dp" sfdd form=native_float < "$inputabs" > "$outdir/datapath_test.rsf" 2>"$outdir/datapath_test.err"; then
    echo "  wrote datapath_test.rsf, binary expected under $dp"
    ls -1 "$dp" | sed 's/^/    /'
fi

echo "=== 4. higher axis counts via sfspray ==="
if sfspray axis=3 n=4 < "$inputabs" > "$outdir/spray_3d.rsf" 2>"$outdir/spray_3d.err"; then
    echo "  wrote spray_3d.rsf"
    if sfspray axis=4 n=2 < "$outdir/spray_3d.rsf" > "$outdir/spray_4d.rsf" 2>"$outdir/spray_4d.err"; then
        echo "  wrote spray_4d.rsf"
        if sfspray axis=5 n=3 < "$outdir/spray_4d.rsf" > "$outdir/spray_5d.rsf" 2>"$outdir/spray_5d.err"; then
            echo "  wrote spray_5d.rsf"
        fi
    fi
fi

echo
echo "=== output ==="
ls -la "$outdir"
