# U19: python/gabbro/tools/__init__.py says each wrapper "checks its keyword arguments against the tool's declared parameters"; it checks names only.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
U19: python/gabbro/tools/__init__.py says each wrapper "checks its
keyword arguments against the tool's declared parameters"; it
checks names only. _pack passes n1=1.5, n1='abc' and rep='maybe'
through for int and bool params (the binary refuses or misreads
them later), renders seed=True as 'y' for an int, and refuses the
universal options (pack=, input=, output=, verbose=) every tool
accepts. exit 0 when the wrapper enforces types and knows the
universal options, 1 otherwise.
  u19_wrapper_types.py --root <worktree>
'''
import argparse
import importlib
import sys
from pathlib import Path

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=DEFAULT_ROOT)
    root = Path(ap.parse_args().root)
    sys.path.insert(0, str(root / 'python'))
    T = importlib.import_module('gabbro.tools')
    bad = []
    for label, fn, kw, wrong in [
        ('window(n1=1.5)   int',   T.window, {'n1': 1.5},     lambda r: r[1].get('n1') == 1.5),
        ("window(n1='abc') int",   T.window, {'n1': 'abc'},   lambda r: r[1].get('n1') == 'abc'),
        ("noise(rep='maybe') bool", T.noise, {'rep': 'maybe'}, lambda r: r[1].get('rep') == 'maybe'),
        ('noise(seed=True) int',   T.noise,  {'seed': True},  lambda r: r[1].get('seed') == 'y'),
    ]:
        try:
            r = fn(**kw)
            ok = not wrong(r)
            print(f'{label:<26} -> {r[1]}  {"typed" if ok else "passed through unchecked"}')
        except (TypeError, ValueError) as ex:
            ok = True
            print(f'{label:<26} refused: {ex}')
        if not ok:
            bad.append(label)
    for u in ('pack', 'input', 'output', 'verbose'):
        try:
            T.window(**{u: True})
            print(f'window({u}=True)          accepted')
        except TypeError:
            print(f'window({u}=True)          TypeError: the wrapper does not know the universal option')
            bad.append(u)
    print('defect present' if bad else 'wrappers are typed and complete')
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
