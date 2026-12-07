# U18: scripts/test_examples.py:84-89 checks the last command's exit status and an unanchored substring.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
U18: examples that pass the gate for the wrong reason. the first
review's gate matched an unanchored substring of the last command;
the gate now runs each example under bash -e -o pipefail, requires
the tool in its own example and matches whole lines. this audit
holds what is left: the first numeric parameter of the tool under
test is changed in every example and the example is run through the
real gate (scripts/test_examples.py); an example that still passes
is a finding unless it is named in EXEMPT with the reason its expect
is invariant to that parameter by construction. exit 0 when every
other mutated example fails, 1 otherwise.
  u18_example_gate.py --build <dir> [--root <dir>]
'''
import argparse
import importlib.util
import re
import sys
import tomllib
from pathlib import Path

ROOT          = Path(__file__).resolve().parents[4]
DEFAULT_BUILD = str(ROOT / 'build-make')


def load_gate(root):
    spec = importlib.util.spec_from_file_location('test_examples', root / 'scripts' / 'test_examples.py')
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def mutate(cmd, tool, prefix):
    ## the first numeric parameter of the stage that runs the tool
    ## under test, doubled (or 0 made 1): a different computation
    stage = re.search(rf'{re.escape(prefix)} ?{re.escape(tool)}\b([^|;&]*)', cmd)
    if not stage:
        return None
    seg = stage.group(1)
    m   = re.search(r'\b([a-z][a-z0-9_]*)=(-?\d+(?:\.\d+)?)\b(?!,)', seg)
    if not m:
        return None
    key, val = m.group(1), m.group(2)
    new = '1' if float(val) == 0 else (str(int(val) * 2) if '.' not in val else str(float(val) * 2))
    seg2 = seg[:m.start()] + f'{key}={new}' + seg[m.end():]
    return cmd[:stage.start(1)] + seg2 + cmd[stage.end(1):], f'{key}={val}->{new}'


## examples whose expect does not depend on the mutated parameter by
## construction; each names why, so the exemption is a statement and
## not a gap. every other example must fail the gate once mutated.
EXEMPT = {
    ('backproject', 'Arrivals at the lags of a source at station 0, 1000 m/s: the map peaks there'):
        'the band shapes the peak and not its place: a source is imaged where it is in every band',
    ('cat', 'A pipe joins where - names it'):
        'axis=2 on one-dimensional inputs joins the same values in the same order; the example shows the order - sets',
    ('deburst', 'back=local brings a lone tone down to its empty neighbourhood'):
        'the tone is the only energy, so any neighbourhood width brings it down to the empty background',
    ('detrend', 'A line is its own spline through any knots, so the residual is zero'):
        'the example asserts invariance under the knot spacing',
    ('eventmask', 'The mask itself: one everywhere but at the spike'):
        'len is the taper length; a one-sample taper beside a one-sample excess leaves the same mask',
    ('eventmask', 'A lone spike is the loudest thing in its window, and goes'):
        'len is the taper length; a one-sample taper beside a one-sample excess leaves the same output',
    ('ftan', 'A zero-phase pulse one second out at one kilometre: group and phase velocity 1000 m/s'):
        'a pulse without dispersion has the same group and phase velocity at every frequency, so the band moves nothing',
    ('offgather', "Two stations 100 m apart: the pair's two traces average into bin 1, the self-pairs into bin 0"):
        'a 100 m pair rounds into bin 1 at doff=100 and at doff=200; the example shows the averaging, not the width',
    ('pairasym', 'Two stations a kilometre apart, an arrival at +1 s: peak lag 1 s, apparent velocity 1000 m/s'):
        'a broadband arrival peaks at its own lag in every band, so the band moves neither the lag nor the velocity',
    ('pickdisp', 'A pulse one second out at one kilometre: one pair kept, its geometry written'):
        'the pair geometry it prints does not depend on the band',
    ('pickdisp', 'The pairs pickpanel refout= writes from a panel, its bins past qmin= left out, taken as ref='):
        'the pair geometry it prints does not depend on the band; the example shows that ref= takes the pairs pickpanel refout= writes',
    ('pickdisp', 'The curve pickpanel writes, one axis in Hz, taken as ref=, its bins past qmin= left out and counted'):
        'the pair geometry it prints does not depend on the band; the example shows that ref= takes the curve pickpanel writes',
    ('spike', 'One spike of height 3 at sample 2'):
        'the expect is the whole output at n1=5; a longer axis adds lines after it, and the gate matches lines, not the whole output',
    ('winselect', 'stat=stalta judges each window against its neighbours'):
        'with three windows every lta of three or more covers them all',
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=DEFAULT_BUILD)
    ap.add_argument('--root',  default=str(ROOT))
    a     = ap.parse_args()
    root  = Path(a.root)
    gate  = load_gate(root)
    pre   = gate.CLI_PREFIX
    build = Path(a.build).resolve()
    tried, still, exempt = 0, [], []
    for tp in sorted(root.glob('tools/*/tool.toml')):
        t = tomllib.loads(tp.read_text())
        for e in t.get('example', []):
            if e.get('refuses'):
                continue
            cmd  = e['cmd'].replace('{gb}', pre)
            want = e['expect'].replace('{gb}', pre)
            mut  = mutate(cmd, t['name'], pre)
            if mut is None:
                continue
            tried += 1
            ok, _p = gate.run_example(build, t['name'], mut[0], want, False)
            if not ok:
                continue
            why = EXEMPT.get((t['name'], e['title']))
            if why:
                exempt.append(f'{t["name"]}: {why}')
            else:
                still.append(f'{t["name"]}: {e["title"]} ({mut[1]})')
    for x in exempt:
        print('exempt:', x)
    for x in still:
        print('still passes:', x)
    print(f'{len(still)} of {tried} mutated examples still pass the gate '
          f'({len(exempt)} exempt by construction)')
    return 1 if still else 0


if __name__ == '__main__':
    sys.exit(main())
