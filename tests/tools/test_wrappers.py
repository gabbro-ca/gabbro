#!/usr/bin/env python3
# the generated python wrappers, gabbro.tools: each function must pack
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the generated python wrappers, gabbro.tools: each function must pack
its keywords into the (name, params) pair the flow api consumes,
refuse a keyword its tool does not declare, refuse a value of the
wrong type (the 2026-09-26 review, U19), accept the universal
options, and agree with the tool registry the same toml generated.
stdlib only, so this runs anywhere the flow suite does.

    python3 -B tests/tools/test_wrappers.py [--build build-make]
'''
import argparse
import atexit
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'test_wrappers: left in {path}', file=sys.stderr)
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / 'python'))

from gabbro import tools as T                                 # noqa: E402

checks = 0
fails  = 0


def check(name, ok, detail=''):
    global checks, fails
    checks += 1
    if not ok:
        fails += 1
        print(f'FAIL {name}\n  {detail}', file=sys.stderr)


def text(v):
    '''a value as the flow puts it on a command line (cli_params).'''
    return 'y' if v is True else 'n' if v is False else str(v)


def parser_table(gb):
    '''the tool's own parser is the judge (the outside review of
    2026-12-01, issue #167): a value the wrapper takes runs as the flow
    sends it, and a value it refuses is refused by the tool too, so a
    wrong value is found as the flow is planned and not as the task
    runs. noise's seed (int), spike's o1 (float) and window's squeeze
    (bool) are checked by nothing past the parser. numpy's scalars are
    tabled where numpy is installed; the wrappers need only stdlib.'''
    work = Path(tempfile.mkdtemp(prefix='gb-wrappers-'))
    atexit.register(tidy, work)
    src  = work / 'seed.rsf'
    subprocess.run([gb, 'spike', 'n1=4', f'out={src}', 'pack=y'],
                   capture_output=True, check=True)
    rows = {
        'int':   ['12', '-12', '012', '-0', '+12', 2 ** 31 - 1, -2 ** 31,
                  '2147483647', '-2147483648', 2 ** 31, -2 ** 31 - 1,
                  2 ** 40, '2147483648', '-2147483649', '1_000',
                  '١٢', '1e2', '1.5', ' 12', '12 ', '0x10', '',
                  1.5, True],
        'float': ['1.5', '-2', '+.5e-3', '1.', '.5', '1e-400', 'inf',
                  '-Infinity', 'nan', 'NAN', 'nan(1)', '0x1.8p1', '0X10',
                  '-0x1.8P+1', '0x.8', ' 1.5', '1.5 ', '\t1.5', '\r1.5',
                  '1.797693134862315807e308', '1.7976931348623159e308',
                  '1e400', '0x1p1024', '1_000', '١٢',
                  ' 1.5', '\n1.5', '1e', 'e5', '.', '0x', '0x1p',
                  'infin', 'nan(', '1,5', '', 2.5, 1e300, float('inf'),
                  float('nan'), 10 ** 400, Fraction(1, 3), Fraction(3, 1),
                  True],
        'bool':  ['y', 'n', 'Y', 'N', 'yes', 'YES', 'True', 'FALSE', '1',
                  '0', True, False, 'on', 't', ' y', 'y ', '', 'maybe',
                  'ı']}
    try:
        import numpy as np
        rows['int']   += [np.int32(-5), np.int64(2 ** 40), np.uint8(3),
                          np.bool_(True)]
        rows['float'] += [np.float32(0.1), np.float64(2.5), np.int64(7),
                          np.bool_(False)]
        rows['bool']  += [np.bool_(True), np.bool_(False)]
    except ImportError:
        print('test_wrappers: no numpy; its scalars are not tabled',
              file=sys.stderr)
    call = {'int':   (T.noise, 'seed',
                      lambda v: [gb, 'noise', f'seed={v}', str(src)]),
            'float': (T.spike, 'o1',
                      lambda v: [gb, 'spike', 'n1=4', f'o1={v}']),
            'bool':  (T.window, 'squeeze',
                      lambda v: [gb, 'window', f'squeeze={v}', str(src)])}
    for kind, vals in rows.items():
        fn, key, argv = call[kind]
        for v in vals:
            try:
                sent, took = text(fn(**{key: v})[1][key]), True
            except TypeError:
                sent, took = text(v), False
            p = subprocess.run(argv(sent) + [str(work / 'o.rsf'), 'pack=y'],
                               capture_output=True, text=True)
            r = repr(v) if len(repr(v)) < 40 else repr(v)[:24] + '...'
            check(f'the wrapper and the tool agree on {kind} {r}',
                  took == (p.returncode == 0),
                  f'the wrapper {"takes" if took else "refuses"} it, sent '
                  f'{sent[:40]!r}; tool rc {p.returncode}: '
                  f'{p.stderr.strip()[:120]}')


def listed_once(gb):
    '''
    No tool lists a parameter name twice: in gb doc, the rows of its
    parameters and of its universal options; in --describe, params and
    universal together. A tool's own parameter replaces the universal
    one of the same name (issue #256: grey's out= is the picture).

    Args:
        gb  (str): the gb binary
    '''
    env   = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    tools = subprocess.run([gb, 'list'], capture_output=True, text=True,
                           env=env).stdout.split()
    tools = [t[len('gb'):] for t in tools if t.startswith('gb')]
    check('gb list names the tools', len(tools) > 50, str(tools[:5]))
    for name in tools:
        doc  = subprocess.run([gb, 'doc', name], capture_output=True,
                              text=True, env=env).stdout.splitlines()
        rows = []
        sect = False
        for line in doc:
            if line in ('parameters:', 'universal options:'):
                sect = True
            elif not line.strip():
                sect = False
            elif sect and line.startswith('  ') and not line.startswith('   '):
                rows.append(line.split()[0].split('=')[0])
        dup = sorted({r for r in rows if rows.count(r) > 1})
        check(f'gb doc {name} lists no parameter twice', not dup, str(dup))
        d     = json.loads(subprocess.run([gb, name, '--describe'],
                                          capture_output=True, text=True,
                                          env=env).stdout)
        names = [q['name'] for q in d['params'] + d['universal']]
        dup   = sorted({n for n in names if names.count(n) > 1})
        check(f'{name} --describe lists no parameter twice', not dup, str(dup))


def picture_ignores_layout(gb):
    '''
    The picture tools keep pack= and binary= among their universal
    options, and their help and gb doc say these are ignored, the
    picture being the one file written (issue #256, ruling (a)).

    Args:
        gb  (str): the gb binary
    '''
    env  = dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR)
    bdir = os.path.dirname(gb)
    for name in ('grey', 'wiggle', 'graph'):
        for argv in ([gb, 'doc', name], [os.path.join(bdir, f'gb{name}'),
                                         '--help']):
            p    = subprocess.run(argv, capture_output=True, text=True,
                                  env=env)
            text = p.stdout + p.stderr
            flat = ' '.join(text.split())
            uni  = text.split('universal options:')[-1]
            rows = [l.split()[0].split('=')[0] for l in uni.splitlines()
                    if l.startswith('  ') and not l.startswith('   ')]
            what = ' '.join(argv[1:]) if argv[0] == gb else f'gb{name} --help'
            check(f'{what} keeps pack and binary among the universal options',
                  'pack' in rows and 'binary' in rows, str(rows))
            check(f'{what} says pack= and binary= are ignored',
                  'pack= and binary= stay among the universal options and '
                  'are ignored here' in flat, flat[:200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    args = ap.parse_args()

    check('a wrapper packs its keywords',
          T.window(n1=400, j1=2) == ('window', {'n1': 400, 'j1': 2}))
    check('a bool becomes y or n',
          T.noise(seed=3, rep=True) == ('noise', {'seed': 3, 'rep': 'y'}))
    check('false becomes n',
          T.window(squeeze=False) == ('window', {'squeeze': 'n'}))
    check('an absent keyword stays absent',
          T.smooth(rect1=3) == ('smooth', {'rect1': 3}))
    check('a tool with no parameters packs empty',
          T.cp() == ('cp', {}))
    check('a keyword-named tool gets the trailing underscore',
          T.in_(json=True) == ('in', {'json': 'y'}))
    check('a keyword-named parameter gets the trailing underscore',
          T.convert(from_='segy', to='rsf')
          == ('convert', {'from': 'segy', 'to': 'rsf'}))
    check('the module docstring names both underscored spellings',
          'in_()' in T.__doc__ and 'from_=' in T.__doc__)
    check("convert's docstring names from_",
          'from_' in T.convert.__doc__)
    check('an open tool takes extra keywords',
          T.math(expr='input-y', y='o.rsf')
          == ('math', {'expr': 'input-y', 'y': 'o.rsf'}))
    check('put takes any key',
          T.put(n1=12, custom='hello')[1] == {'n1': 12, 'custom': 'hello'})
    try:
        T.window(nosuchparam=1)
        check('a typo is refused', False, 'no TypeError')
    except TypeError:
        check('a typo is refused', True)

    ## by type, not only by name: a plan-time typo in a value is caught
    ## here and not at hour six by the binary.
    for label, fn, kw in [('an int given 1.5', T.window, {'n1': 1.5}),
                          ("an int given 'abc'", T.window, {'n1': 'abc'}),
                          ('an int given a bool', T.noise, {'seed': True}),
                          ("a bool given 'maybe'", T.noise, {'rep': 'maybe'}),
                          ('a float given a bool', T.smooth, {'rect1': 2, 'repeat': 1, 'n1': True}
                           if 'n1' in inspect.signature(T.smooth).parameters else {'rect1': True})]:
        try:
            fn(**kw)
            check(f'{label} is refused', False, 'no TypeError')
        except TypeError:
            check(f'{label} is refused', True)
    check("an int given '12' is coerced",
          T.window(n1='12') == ('window', {'n1': 12}))
    check('a float given an int passes',
          T.smooth(rect1=3)[1] == {'rect1': 3})
    check("a bool given 'n' passes as n",
          T.noise(rep='n') == ('noise', {'rep': 'n'}))
    check('the universal options are accepted',
          T.window(n1=2, pack=True, verbose=False, input='a.rsf',
                   output='b.rsf')
          == ('window', {'n1': 2, 'pack': 'y', 'verbose': 'n',
                         'input': 'a.rsf', 'output': 'b.rsf'}))
    check('a tool with no parameters takes the universals',
          T.cp(pack=True) == ('cp', {'pack': 'y'}))

    ## an alias is another name for a declared param (dispersion's
    ## side= for offsets=, ruled 2026-09-26): the wrapper takes it,
    ## checked as its target's type, and codegen refuses an alias
    ## with a type of its own or with no param beside it to name.
    check('an alias passes as its target',
          T.dispersion(side='fold') == ('dispersion', {'side': 'fold'})
          and T.dispersion(offsets='fold') == ('dispersion',
                                               {'offsets': 'fold'}))
    sys.path.insert(0, str(HERE.parent.parent / 'scripts'))
    import codegen
    good = {'param': [{'name': 'a', 'type': 'int', 'doc': 'a param'},
                      {'name': 'b', 'alias': 'a', 'doc': 'its alias'}]}
    check('codegen carries an alias as its target in the default slot',
          codegen.load_params(good, 'test')[1] == ('b', 'alias', 'a',
                                                   'its alias'))
    for label, rows in [
            ('an alias with a type', [{'name': 'a', 'type': 'int', 'doc': 'x y'},
                                      {'name': 'b', 'alias': 'a', 'type': 'int',
                                       'doc': 'x y'}]),
            ('an alias of nothing', [{'name': 'b', 'alias': 'a', 'doc': 'x y'}]),
            ('an alias of an alias', [{'name': 'a', 'type': 'int', 'doc': 'x y'},
                                      {'name': 'b', 'alias': 'a', 'doc': 'x y'},
                                      {'name': 'c', 'alias': 'b', 'doc': 'x y'}])]:
        try:
            codegen.load_params({'param': rows}, 'test')
            check(f'codegen refuses {label}', False, 'no refusal')
        except SystemExit:
            check(f'codegen refuses {label}', True)

    ## the wrappers and the binaries come from the same toml; hold
    ## them together through --describe so neither can drift alone.
    gb = Path(args.build) / 'gb'
    if gb.exists():
        for name in ('window', 'spike', 'put', 'math', 'dispersion'):
            p = subprocess.run([str(gb), name, '--describe'],
                               capture_output=True, text=True,
                               env=dict(os.environ, GB_DATAPATH=GB_DATAPATH_DIR))
            d = json.loads(p.stdout)
            declared = {q['name'] for q in d['params']}
            fn = getattr(T, name + '_' if name == 'in' else name)
            universals = {'input', 'output', 'out', 'pack', 'verbose',
                          'binary'}
            sig = {q for q in inspect.signature(fn).parameters
                   if q != 'extra'} - universals
            check(f'{name} wrapper matches its --describe',
                  sig == declared,
                  f'wrapper-only {sig - declared}, '
                  f'describe-only {declared - sig}')
        parser_table(str(gb))
        listed_once(str(gb))
        picture_ignores_layout(str(gb))
    else:
        print(f'test_wrappers: no gb under {args.build}; '
              'skipping the describe cross-check', file=sys.stderr)

    print(f'test_wrappers: {checks} checks, {fails} failed',
          file=sys.stderr)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
