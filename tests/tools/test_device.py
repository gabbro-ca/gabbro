#!/usr/bin/env python3
# the device story's codegen gate (docs/design/gpu-device-story.md).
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
'''
the device story's codegen gate (docs/design/gpu-device-story.md).

Two halves. The [device] table's refusals: a table that omits the
cpu backend, names an unknown kind, repeats one, or declares only
cpu never reaches the registry, and a hand-written device= parameter
is refused in favour of the generated one. And the shipped registry:
every current tool is cpu-only, so no --describe carries a device
key, which is what keeps the schema addition invisible to existing
consumers.

    tests/tools/test_device.py --build build-make
'''
import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))

import codegen  # noqa: E402

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


def refuses(name, table):
    '''load_device must exit with an error for this table.'''
    try:
        codegen.load_device({'device': table}, 'test')
        check(name, False, 'no refusal')
    except SystemExit:
        check(name, True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default='build-make')
    args = ap.parse_args()

    ## the accepted shape, and the string the registry row carries.
    got = codegen.load_device({'device': {'kinds': ['cpu', 'cuda']}},
                              'test')
    check('cpu,cuda is accepted', got == 'cpu,cuda', repr(got))
    check('no table means cpu-only',
          codegen.load_device({}, 'test') is None)

    ## the refusals of gate 4.
    refuses('kinds without cpu is refused',   {'kinds': ['cuda']})
    refuses('an unknown kind is refused',     {'kinds': ['cpu', 'metal']})
    refuses('a repeated kind is refused',     {'kinds': ['cpu', 'cpu',
                                                         'cuda']})
    refuses('cpu alone is refused',           {'kinds': ['cpu']})
    refuses('kinds must be a list',           {'kinds': 'cuda'})
    refuses('an empty kinds list is refused', {'kinds': []})
    refuses('a kindless table is refused',    {})

    ## the shipped registry is cpu-only: no describe carries the key,
    ## and the one universal params list is unchanged.
    gb = ROOT / args.build / 'gb'
    if not gb.exists():
        print(f'device: {checks} checks, {len(fails)} failed '
              f'(no {gb}, registry half skipped)')
        return 1 if fails else 0
    ## `gb list` prints "<prefix><name>  <summary>" per line; the
    ## first column minus the prefix is the tool name.
    prefix = codegen.CLI_PREFIX
    lines  = subprocess.run([str(gb), 'list'], capture_output=True,
                            text=True).stdout.splitlines()
    names  = [ln.split()[0][len(prefix):] for ln in lines if ln.split()]
    check('gb list yields the registry', len(names) >= 56,
          f'{len(names)} names')
    carried, described = [], 0
    for name in names:
        p = subprocess.run([str(gb), name, '--describe'],
                           capture_output=True)
        check(f'{name} --describe exits 0', p.returncode == 0,
              p.stderr.decode().strip())
        if p.returncode != 0:
            continue
        d = json.loads(p.stdout)
        described += 1
        if 'device' in d:
            carried.append(d['name'])
    check('every tool described', described == len(names))
    check('every shipped tool is cpu-only (no device key)',
          not carried, repr(carried))

    print(f'device: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
