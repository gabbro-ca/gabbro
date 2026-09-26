# !/bin/sh E20: do a15 to a18 still pass against deliberately broken variants of the four fixes they exist to hold? each variant is applied to a copy of the engine's python, run_adversarial.py is run against it, and the copy is discarded; the tree is never edited.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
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

#!/bin/sh
## E20: do a15 to a18 still pass against deliberately broken variants of
## the four fixes they exist to hold? each variant is applied to a copy
## of the engine's python, run_adversarial.py is run against it, and the
## copy is discarded; the tree is never edited. exit 1 when any variant
## passes the scenario that should catch it.
ROOT=${1:-$(cd "$(dirname "$0")/../../../.." && pwd)}
W=${GB_REVIEW_WORK:-${TMPDIR:-/tmp}}/gb-review-2026-09-26/variants
rm -rf "$W"; mkdir -p "$W"
bad=0
run_variant() {
    name=$1; scen=$2; patch=$3
    cp -r "$ROOT/python" "$W/$name"
    cp -r "$ROOT/tests"  "$W/$name-tests"
    python3 - "$W/$name/gabbro/flow" "$patch" <<'PY'
import sys, pathlib, re
d = pathlib.Path(sys.argv[1]); which = sys.argv[2]
g = d / 'graph.py'; c = d / 'cache.py'
if which == 'hdr128k':
    s = c.read_text(); assert 'HDR_MAX   = 1 << 20' in s
    c.write_text(s.replace('HDR_MAX   = 1 << 20', 'HDR_MAX   = 1 << 17'))
elif which == 'record_after_no_forget':
    s = g.read_text()
    old = "        self.cache.forget()\n        if parts is None:\n            parts = self._parts(task, 'stat')\n"
    assert old in s
    s = s.replace(old, "        parts = self._parts(task, 'stat')\n")
    g.write_text(s)
elif which == 'record_after_with_forget':
    s = g.read_text()
    old = "        self.cache.forget()\n        if parts is None:\n            parts = self._parts(task, 'stat')\n"
    assert old in s
    s = s.replace(old, "        self.cache.forget()\n        parts = self._parts(task, 'stat')\n")
    g.write_text(s)
elif which == 'identity_no_reach':
    s = g.read_text()
    old = "            if inspect.isfunction(obj):\n                stack.extend(_reached(obj, h))\n"
    assert old in s
    g.write_text(s.replace(old, ""))
elif which == 'trust_beats_hash':
    s = g.read_text()
    old = "            return 'hash' if verify == 'hash' else 'trust'\n"
    assert old in s
    g.write_text(s.replace(old, "            return 'trust'\n"))
else:
    raise SystemExit('unknown variant ' + which)
PY
    out=$(cd "$W/$name-tests/.." && PYTHONPATH="$W/$name" python3 -B "$W/$name-tests/flow/run_adversarial.py" --workdir "$W/$name-work" 2>&1)
    verdict=$(echo "$out" | grep -E "^ *(pass|FAIL|CRIT)[A-Z]* +$scen" | head -1)
    echo "variant $name: $scen -> ${verdict:-<no line>}"
    case "$verdict" in
        *pass*) echo "  PASSES AGAINST A BROKEN VARIANT"; bad=1 ;;
    esac
}
run_variant hdr128k                a18 hdr128k
run_variant record_after_no_forget a15 record_after_no_forget
run_variant record_after_with_forget a15 record_after_with_forget
run_variant identity_no_reach      a16 identity_no_reach
run_variant trust_beats_hash       a17 trust_beats_hash
exit $bad
