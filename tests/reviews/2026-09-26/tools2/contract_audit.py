# !/usr/bin/env python3 contract_audit: the tool.toml contract against main.c, the python modules, the generated wrappers, and the example gate, over every tool in the tree (item 6 of sub-review B2).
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

#!/usr/bin/env python3
## contract_audit: the tool.toml contract against main.c, the python
## modules, the generated wrappers, and the example gate, over every
## tool in the tree (item 6 of sub-review B2).
##
##   (a) a [[param]] main.c never reads
##   (b) a parameter main.c reads that the toml never declares
##   (c) a toml default that differs from the C fallback
##   (d) every [[example]]: run it, then probe the gate for a pass
##       for the wrong reason (weak expect, mutation-insensitive,
##       exit status not the tool's, a refusal substring another
##       refusal also prints)
##   (e) check_docs coverage: one-word or empty docs today, and the
##       docs a markdown table cannot carry
##   (f) the generated wrappers: types, bools, universal options
##
##   contract_audit.py --root <worktree> [--build <dir>] [--no-run]
import argparse
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

DEFAULT_ROOT = str(Path(__file__).resolve().parents[4])

## keys the shared cli helpers read on a tool's behalf, keyed by the
## helper's name as it appears in main.c
HELPER_READS = {
    'gbcli_axis_window':   [f'{s}{i}' for s in ('f', 'n', 'j', 'min', 'max') for i in range(1, 10)],
    'gbcli_mem_budget':    ['mem'],
    'gbcli_device_select': ['device'],
}


def load_tools(root):
    tools = {}
    for p in sorted((root / 'tools').glob('*/tool.toml')):
        with open(p, 'rb') as fp:
            tools[p.parent.name] = tomllib.load(fp)
    with open(root / 'src/cli/universal.toml', 'rb') as fp:
        universal = [q['name'] for q in tomllib.load(fp)['param']]
    return tools, universal


def expand_family(fmt):
    '''"rect%d" -> rect1..rect9; "n%dout" -> n1out..n9out.'''
    if '%d' not in fmt:
        return [fmt]
    return [fmt.replace('%d', str(i)) for i in range(1, 10)]


C_CALL = re.compile(r'gbcli_(int|float|str|bool|has)\s*\(\s*&?a\s*,\s*([^,)]+?)\s*(?:,\s*((?:[^()]|\([^()]*\))*))?\)', re.S)
C_SNPRINTF = re.compile(r'snprintf\s*\(\s*(\w+)\s*,\s*sizeof\s+\w+\s*,\s*"([^"]*)"')
C_STRINGS = re.compile(r'"((?:[^"\\]|\\.)*)"')


def c_reads(src):
    '''names main.c reads: literal keys in gbcli_* calls, the snprintf
    format last written into a variable key before the call, helper
    reads, and (loosely, for the never-read test only) every %d family
    literal in the file, since pad and window keep theirs in arrays.'''
    fmts = [(m.start(), m.group(1), m.group(2)) for m in C_SNPRINTF.finditer(src)]
    reads    = {}
    loose    = {}
    defaults = {}

    def scan(text, base):
        for m in C_CALL.finditer(text):
            kind, key, default = m.group(1), m.group(2).strip(), m.group(3)
            pos = base + m.start()
            if key.startswith('"'):
                names = [key.strip('"')]
            else:
                before = [f for (at, var, f) in fmts if var == key and at < pos]
                names  = expand_family(before[-1]) if before else []
            for n in names:
                reads.setdefault(n, set()).add(kind)
                if default is not None and kind in ('int', 'float', 'str', 'bool'):
                    defaults.setdefault(n, set()).add(default.strip())
            if default and 'gbcli_' in default:
                scan(default, pos)

    scan(src, 0)
    for lit in C_STRINGS.findall(src):
        if '%d' in lit and re.fullmatch(r'[a-z]+%d[a-z]*', lit):
            for n in expand_family(lit):
                loose.setdefault(n, set()).add('family')
    for helper, keys in HELPER_READS.items():
        if helper in src:
            for k in keys:
                reads.setdefault(k, set()).add(helper)
    return reads, defaults, loose


PY_READ = re.compile(r"(?:opt\.get\(|opt\[|getf\(opt,\s*|geti\(opt,\s*|gets\(opt,\s*)'(\w+)'(?:\s*,\s*([^)\]]+))?")
PY_IN   = re.compile(r"'(\w+)'\s+(?:not\s+)?in\s+opt")


def py_reads(src):
    reads, defaults = {}, {}
    for name, default in PY_READ.findall(src):
        reads.setdefault(name, set()).add('py')
        if default:
            defaults.setdefault(name, set()).add(default.strip())
    for name in PY_IN.findall(src):
        reads.setdefault(name, set()).add('py')
    for m in re.finditer(r"(?:VALUE_PARAMS|BOOL_PARAMS)\s*=\s*\{([^}]*)\}", src):
        for name in re.findall(r"'(\w+)'", m.group(1)):
            reads.setdefault(name, set()).add('py')
    return reads, defaults


def python_module(root, name, main_c):
    m = re.search(r'gbcli_python_tool\("\w+",\s*"([\w.]+)"', main_c)
    if not m:
        return None
    rel = m.group(1).replace('.', '/')
    return root / 'python/gabbro' / f'{rel}.py'


def norm_default(text):
    '''a default as text, normalised: numbers to float, y/n and
    true/false and 1/0 to a bool, else the bare string.'''
    t = text.strip().strip('"')
    if t.lower() in ('true', 'y', 'yes'):
        return True
    if t.lower() in ('false', 'n', 'no'):
        return False
    try:
        return float(t)
    except ValueError:
        return t


def compare_defaults(ptype, toml_def, c_defs):
    '''None when they agree or cannot be compared; else a note. a
    toml default in prose (none, off, "the input\'s n1") is derived
    and only a plain numeric C fallback can contradict it.'''
    if toml_def is None:
        return None
    if toml_def.strip() in ('none', 'off') or ' ' in toml_def.strip():
        nums = [c for c in c_defs if re.fullmatch(r'-?\d+(\.\d+)?', c.strip())]
        if nums and toml_def.strip() in ('none', 'off'):
            return f'toml {toml_def!r} (no default) vs C fallback {nums[0]!r}'
        return None
    td = norm_default(toml_def)
    notes = []
    for cd in c_defs:
        if ptype == 'bool':
            cv = {'1': True, '0': False}.get(cd.strip(), cd)
            if isinstance(cv, bool) and cv != td:
                notes.append(f'toml {toml_def!r} vs C {cd!r}')
            continue
        if cd in ('NULL',):
            if isinstance(td, str) and td not in ('none', 'off', '-'):
                notes.append(f'toml {toml_def!r} vs C NULL')
            continue
        cv = norm_default(cd)
        if isinstance(td, float) and isinstance(cv, float):
            if td != cv:
                notes.append(f'toml {toml_def!r} vs C {cd!r}')
        elif isinstance(td, str) and isinstance(cv, str):
            if td != cv and toml_def not in cd and ' ' not in toml_def:
                notes.append(f'toml {toml_def!r} vs C {cd!r}')
        elif isinstance(td, float) and isinstance(cv, str):
            if toml_def not in cd:
                notes.append(f'toml {toml_def!r} vs C expr {cd!r}')
    return '; '.join(notes) if notes else None


def audit_params(root, tools, universal):
    out = []
    for name, t in tools.items():
        main_c = (root / 'tools' / name / 'main.c').read_text()
        pymod  = python_module(root, name, main_c)
        shared = False
        if pymod is not None and pymod.exists():
            reads, defaults = py_reads(pymod.read_text())
            loose    = {}
            src_name = pymod.relative_to(root)
            shared   = pymod.name == 'cli.py'    # plot.cli serves three tools
        else:
            reads, defaults, loose = c_reads(main_c)
            src_name = f'tools/{name}/main.c'
        declared = {p['name']: p for p in t.get('param', [])}
        if t.get('device'):
            declared['device'] = {'name': 'device', 'type': 'string', 'default': 'auto'}
        never_read = [p for p in declared if p not in reads and p not in loose]
        undeclared = [] if (t.get('open_params') or shared) else \
                     [r for r in reads if r not in declared and r not in universal]
        for p in never_read:
            out.append(('a', name, f'{p}= declared in tool.toml, never read in {src_name}'))
        for r in sorted(undeclared):
            out.append(('b', name, f'{r}= read in {src_name} ({",".join(sorted(reads[r]))}), not declared'))
        src_text = main_c if pymod is None else pymod.read_text()
        for p, spec in declared.items():
            if p in defaults:
                note = compare_defaults(spec.get('type'), spec.get('default'), defaults[p])
                if note and '(no default)' in note:
                    ## a numeric fallback behind a toml "none" is fine when
                    ## the code first asks whether the key was given
                    guarded = (f'gbcli_has(&a, "{p}")' in src_text or
                               f"'{p}' in opt" in src_text or
                               f"'{p}' not in opt" in src_text or
                               f"getf(opt, '{p}')" in src_text or
                               f"geti(opt, '{p}')" in src_text)
                    if guarded:
                        note = None
                if note:
                    out.append(('c', name, f'{p}= default: {note}'))
    return out


## ---- (d) the examples -------------------------------------------------

def split_last(cmd):
    '''the last shell segment of cmd and the separators before it.'''
    parts = re.split(r'(\s*(?:&&|\|\||;)\s*)', cmd)
    segs  = parts[0::2]
    seps  = parts[1::2]
    return segs, [s.strip() for s in seps]


def run_example(build, cmd, prefix):
    cmd  = cmd.replace('{gb}', prefix)
    work = tempfile.mkdtemp(prefix='gb-ex-')
    env  = dict(os.environ, PATH=f'{build}:{os.environ.get("PATH", "")}',
                GB_DATAPATH=tempfile.mkdtemp(prefix='gb-dp-'))
    try:
        p = subprocess.run(['bash', '-c', cmd], cwd=work, env=env,
                           capture_output=True, text=True, timeout=60)
        rc, so, se = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        rc, so, se = 124, '', 'timeout'
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(env['GB_DATAPATH'], ignore_errors=True)
    return rc, so, se


def mutate(cmd, tool, prefix):
    '''bump the first integer bound in the tool's own invocation.'''
    cmd = cmd.replace('{gb}', prefix)
    tag = f'{prefix}{tool} '
    at  = cmd.find(tag)
    if at < 0:
        return None
    seg_end = len(cmd)
    for stop in ('|', ';', '&&'):
        k = cmd.find(stop, at)
        if 0 <= k < seg_end:
            seg_end = k
    seg = cmd[at:seg_end]
    m = re.search(r'=(-?\d+)(?![\d.])', seg)
    if not m:
        m = re.search(r'=(-?\d+\.\d+)', seg)
        if not m:
            return None
        v = float(m.group(1)) * 2 + 1
        rep = f'={v:g}'
    else:
        rep = f'={int(m.group(1)) + 1}'
    seg2 = seg[:m.start()] + rep + seg[m.end():]
    return cmd[:at] + seg2 + cmd[seg_end:]


def audit_examples(root, build, tools, prefix, do_run):
    out  = []
    rows = []
    for name, t in tools.items():
        main_c = (root / 'tools' / name / 'main.c').read_text()
        pymod  = python_module(root, name, main_c)
        srcs   = [main_c] + ([pymod.read_text()] if pymod and pymod.exists() else [])
        srcs  += [(root / 'src/cli/gbcli.c').read_text(), (root / 'src/libgb/file.c').read_text()]
        for e in t.get('example', []):
            cmd, want, refuses = e['cmd'], e['expect'].replace('{gb}', prefix), bool(e.get('refuses'))
            segs, seps = split_last(cmd)
            last_has_tool = f'{{gb}}{name}' in segs[-1]
            flags = []
            if len(want.strip()) <= 3:
                flags.append(f'weak expect {want!r} ({len(want.strip())} chars, unanchored substring)')
            if not last_has_tool and ';' in seps:
                flags.append('the tool is not in the last command and a ; precedes it: its exit status is not checked')
            if refuses:
                hits = sum(src.count(want[:30]) for src in srcs)
                lib_hit = any(want[:30] in src for src in srcs[-2:])
                if lib_hit:
                    flags.append('refuses= expect is a library message any tool prints')
            row = dict(tool=name, title=e['title'], flags=flags, passed=None,
                       mutated_passes=None, wrong_refusal_passes=None)
            if do_run:
                rc, so, se = run_example(build, cmd, prefix)
                ok = (rc != 0 and want in se) if refuses else (rc == 0 and want in so)
                row['passed'] = ok
                if not refuses:
                    m = mutate(cmd, name, prefix)
                    if m is not None:
                        rc2, so2, se2 = run_example(build, m, prefix)
                        row['mutated_passes'] = (rc2 == 0 and want in so2)
                        row['mutation'] = m
                        if row['mutated_passes']:
                            flags.append('passes with the tool\'s first numeric parameter bumped: ' + m.replace('{gb}', prefix)[:120])
                elif not t.get('open_params'):
                    ## a different refusal of the same tool: an unknown option
                    tag = f'{{gb}}{name}'
                    m = cmd.replace(tag, f'{tag} nosuchoption=1', 1)
                    rc2, so2, se2 = run_example(build, m, prefix)
                    row['wrong_refusal_passes'] = (rc2 != 0 and want in se2)
                    if row['wrong_refusal_passes']:
                        flags.append('a different refusal (unknown option) also satisfies expect')
            rows.append(row)
            for f in flags:
                out.append(('d', name, f'example {e["title"]!r}: {f}'))
    return out, rows


## ---- (e) docs -----------------------------------------------------------

def audit_docs(root, tools):
    out = []
    for name, t in tools.items():
        for p in t.get('param', []):
            doc = str(p.get('doc', '')).strip()
            words = doc.split()
            if len(words) <= 1:
                out.append(('e', name, f'{p["name"]}= doc is {doc!r} ({len(words)} words) and check_docs passes it'))
            if '|' in doc:
                out.append(('e', name, f'{p["name"]}= doc holds a | which the generated docs/tools/{name}.md table cannot carry'))
        for i in t.get('input', []):
            if '|' in str(i.get('doc', '')):
                out.append(('e', name, f'input {i["name"]} doc holds a |'))
    return out


## ---- (f) wrappers ---------------------------------------------------------

def audit_wrappers(root, tools, universal):
    out = []
    sys.path.insert(0, str(root / 'python'))
    T = importlib.import_module('gabbro.tools')
    ## a float where an int is declared passes the wrapper
    r = T.window(n1=1.5)
    if r[1].get('n1') == 1.5:
        out.append(('f', 'window', 'wrapper accepts n1=1.5 for an int param and packs it; only the binary refuses'))
    r = T.window(n1='abc')
    if r[1].get('n1') == 'abc':
        out.append(('f', 'window', "wrapper accepts n1='abc' for an int param"))
    r = T.noise(rep='maybe')
    if r[1].get('rep') == 'maybe':
        out.append(('f', 'noise', "wrapper passes rep='maybe' through for a bool param (the binary reads the first letter, m: default)"))
    r = T.noise(seed=True)
    if r[1].get('seed') == 'y':
        out.append(('f', 'noise', 'wrapper renders seed=True as y for an int param'))
    for u in ('pack', 'input', 'output', 'verbose'):
        try:
            T.window(**{u: True})
            out.append(('f', 'window', f'wrapper accepts universal {u}='))
        except TypeError:
            out.append(('f', 'window', f'wrapper refuses the universal option {u}= that every tool accepts'))
    ## a declared param that shadows a universal one
    for name, t in tools.items():
        for p in t.get('param', []):
            if p['name'] in universal:
                out.append(('f', name, f'declares {p["name"]}= which is also a universal option'))
    ## a python tool's wrapper vs its own parser
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root',   default=DEFAULT_ROOT)
    ap.add_argument('--build',  default=None)
    ap.add_argument('--no-run', action='store_true')
    args  = ap.parse_args()
    root  = Path(args.root).resolve()
    build = Path(args.build).resolve() if args.build else root / 'build-make'
    with open(root / 'meta/project.toml', 'rb') as fp:
        prefix = tomllib.load(fp)['project']['cli_prefix']
    tools, universal = load_tools(root)
    findings = []
    findings += audit_params(root, tools, universal)
    ex, rows  = audit_examples(root, build, tools, prefix, not args.no_run)
    findings += ex
    findings += audit_docs(root, tools)
    findings += audit_wrappers(root, tools, universal)
    counts = {}
    for kind, tool, msg in findings:
        counts[kind] = counts.get(kind, 0) + 1
        print(f'{kind}  {tool:<10} {msg}')
    if not args.no_run:
        n  = len(rows)
        ok = sum(1 for r in rows if r['passed'])
        mut = sum(1 for r in rows if r['mutated_passes'])
        mut_n = sum(1 for r in rows if r['mutated_passes'] is not None)
        wr = sum(1 for r in rows if r['wrong_refusal_passes'])
        print(f'\nexamples: {n} run, {ok} pass as written; {mut} of {mut_n} '
              f'still pass with their first numeric parameter bumped; '
              f'{wr} refuses= examples also pass on an unknown-option refusal')
    print(f'{len(tools)} tools; findings by item: ' +
          ', '.join(f'{k}={counts.get(k, 0)}' for k in 'abcdef'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
