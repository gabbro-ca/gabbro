#!/usr/bin/env python3
# release_smoke: the installed wheel imports and says the version it was built as.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
release_smoke: the installed wheel imports and says the version it
was built as.

Run with -I under the python of a venv that holds the built wheel and
nothing else but what it declares, so the import finds the installed
package and not the checkout. The package, its io and flow packages,
and a file written and read back through the public API.

    VENV/bin/python3 -I scripts/release_smoke.py 1.0.0
'''
import importlib
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent


def main():
    if len(sys.argv) != 2:
        print('usage: release_smoke.py VERSION', file=sys.stderr)
        return 2
    want = sys.argv[1]
    with open(repo_root / 'meta/project.toml', 'rb') as fp:
        name = tomllib.load(fp)['project']['name']

    pkg = importlib.import_module(name)
    for sub in ('io', 'flow'):
        importlib.import_module(f'{name}.{sub}')
    where = Path(pkg.__file__).resolve()
    if repo_root in where.parents:
        print(f'FAIL {name} imported from the checkout ({where}), not the '
              f'installed wheel', file=sys.stderr)
        return 1
    if pkg.__version__ != want:
        print(f'FAIL {name}.__version__ is {pkg.__version__}, the release '
              f'is {want}', file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'smoke.rsf'
        with pkg.create(path, axes=[pkg.Axis(4, 0.5, 0.0, 'time', 's')],
                        pack=True) as w:
            w.array[:] = [1, 2, 3, 4]
        f = pkg.open(path)
        ok = list(f.array) == [1, 2, 3, 4] and f.axes[0].label == 'time'
        f.close()
    if not ok:
        print('FAIL a packed file written through the api reads back '
              'otherwise', file=sys.stderr)
        return 1
    print(f'ok: {name} {want} imports from {where.parent} and writes and '
          f'reads a file.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
