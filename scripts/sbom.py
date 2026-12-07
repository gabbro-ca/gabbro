#!/usr/bin/env python3
# sbom: the release's software bill of materials, in CycloneDX 1.6 JSON.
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
sbom: the release's software bill of materials, in CycloneDX 1.6 JSON.

A release ships the python wheel and sdist, and the source archive
that builds the C library and the tools. The bill names what is in
them that the project did not write:

- the python package's runtime dependencies, resolved in an
  environment where the built wheel is installed (--python), each
  with its version, its declared licence and its package url;
- the C library, the CLI and the trees vendored under third_party/,
  read from their MANIFEST.toml files, so the bill and
  scripts/check_third_party.py read one record.

Standard library only, so no generator joins the dependency policy
for it. The output is reproducible: the serial number is derived from
the name and version, and the timestamp is the tagged commit's.

    scripts/sbom.py --python VENV/bin/python3 --out FILE.cdx.json
    scripts/sbom.py --self-test
'''
import argparse
import json
import subprocess
import sys
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
import uuid
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_version                                    # noqa: E402

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    PROJECT = tomllib.load(_fp)['project']

with open(repo_root / 'pyproject.toml', 'rb') as _fp:
    REPO_URL = tomllib.load(_fp)['project']['urls']['Source']
SPEC     = '1.6'

## run under the release environment's python: the distributions the
## package needs at run time, walked from its requirements (no extras),
## as name, version, licence and the names each one needs in turn.
_RESOLVE = r'''
import json, re, sys
from importlib import metadata as md

def reqs(dist):
    out = []
    for r in dist.requires or []:
        name, _, marker = r.partition(';')
        if 'extra' in marker:
            continue
        m = re.match(r'\s*([A-Za-z0-9][A-Za-z0-9._-]*)', name)
        if m:
            out.append(m.group(1))
    return out

def licence(dist):
    meta = dist.metadata
    if meta.get('License-Expression'):
        return {'expression': meta['License-Expression']}
    for c in meta.get_all('Classifier') or []:
        if c.startswith('License :: OSI Approved :: '):
            return {'name': c.rsplit(' :: ', 1)[1]}
    lic = (meta.get('License') or '').strip().splitlines()
    return {'name': lic[0][:120]} if lic else None

seen, todo, out = set(), [sys.argv[1]], []
while todo:
    name = todo.pop()
    key  = re.sub(r'[-_.]+', '-', name).lower()
    if key in seen:
        continue
    seen.add(key)
    try:
        dist = md.distribution(name)
    except md.PackageNotFoundError:
        continue
    needs = reqs(dist)
    out.append({'name': dist.metadata['Name'], 'version': dist.version,
                'licence': licence(dist), 'needs': needs})
    todo += needs
print(json.dumps(out))
'''


def norm(name):
    return '-'.join(name.replace('_', '-').replace('.', '-').lower().split())


def resolve(python, root_name):
    '''the runtime closure of root_name in python's environment.'''
    r = subprocess.run([python, '-I', '-c', _RESOLVE, root_name],
                       capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def commit_time(root):
    r = subprocess.run(['git', 'log', '-1', '--format=%cI'], cwd=root,
                       capture_output=True, text=True)
    return r.stdout.strip() or None


def licences(lic):
    if lic is None:
        return []
    if 'expression' in lic:
        return [{'expression': lic['expression']}]
    return [{'license': lic}]


def vendored(root):
    '''one component per third_party/*/MANIFEST.toml.'''
    out = []
    for man in sorted((root / 'third_party').glob('*/MANIFEST.toml')):
        with open(man, 'rb') as fp:
            up = tomllib.load(fp)['upstream']
        out.append({
            'type': 'library',
            'bom-ref': f'vendored:{up["name"]}',
            'name': up['name'],
            'version': up.get('commit', ''),
            'description': up.get('description', ''),
            'copyright': up.get('copyright', ''),
            'licenses': [{'license': {'id': up['license']}}],
            'externalReferences': [{'type': 'vcs', 'url': up['url']}],
            'properties': [
                {'name': 'vendored-at', 'value': str(man.parent.relative_to(root))},
                {'name': 'modified', 'value': str(up.get('modified', False)).lower()}],
        })
    return out


def bom(root, closure, timestamp=None):
    '''the CycloneDX document for the tree at root and the resolved
    python closure (the first entry is the package itself).'''
    name  = PROJECT['name']
    ver   = check_version.versions(root)[check_version.SOURCE]
    top   = f'pkg:pypi/{norm(name)}@{ver}'
    clib  = PROJECT['c_library']
    meta  = {
        'component': {
            'type': 'application', 'bom-ref': top, 'name': name,
            'version': ver, 'purl': top,
            'licenses': [{'license': {'id': 'Apache-2.0'}}],
            'externalReferences': [{'type': 'vcs', 'url': REPO_URL}],
        },
        'tools': {'components': [{'type': 'application', 'name': 'sbom.py',
                                  'version': ver}]},
    }
    if timestamp:
        meta['timestamp'] = timestamp

    comps, deps = [], []
    by_name = {norm(c['name']): c for c in closure}
    for c in closure:
        if norm(c['name']) == norm(name):
            continue
        ref = f'pkg:pypi/{norm(c["name"])}@{c["version"]}'
        comps.append({'type': 'library', 'bom-ref': ref, 'name': c['name'],
                      'version': c['version'], 'purl': ref,
                      'licenses': licences(c['licence']),
                      'scope': 'required'})
    def ref_of(n):
        c = by_name.get(norm(n))
        return f'pkg:pypi/{norm(c["name"])}@{c["version"]}' if c else None
    for c in closure:
        own = top if norm(c['name']) == norm(name) else ref_of(c['name'])
        deps.append({'ref': own,
                     'dependsOn': sorted({r for r in map(ref_of, c['needs'])
                                          if r})})

    ## the C library, and the vendored trees: the release carries them
    ## in its source archive (pocketfft, under the library) or its wheel
    ## (the seislib translation); the release depends on each.
    third = vendored(root)
    cref  = f'source:{clib}@{ver}'
    comps.append({'type': 'library', 'bom-ref': cref, 'name': clib,
                  'version': ver, 'licenses': [{'license': {'id': 'Apache-2.0'}}],
                  'description': 'the C library and the tools, built from '
                                 'the release source archive; not in the '
                                 'python wheel',
                  'externalReferences': [{'type': 'vcs', 'url': REPO_URL}]})
    comps += third
    deps[0]['dependsOn'] = sorted(set(deps[0]['dependsOn']) | {cref} |
                                  {t['bom-ref'] for t in third})

    return {
        '$schema': f'http://cyclonedx.org/schema/bom-{SPEC}.schema.json',
        'bomFormat': 'CycloneDX',
        'specVersion': SPEC,
        'serialNumber': 'urn:uuid:' + str(uuid.uuid5(uuid.NAMESPACE_URL,
                                                     f'{REPO_URL}@{ver}')),
        'version': 1,
        'metadata': meta,
        'components': comps,
        'dependencies': deps,
    }


def problems(doc):
    '''what the specification requires and the document lacks.'''
    bad = []
    for k in ('bomFormat', 'specVersion', 'serialNumber', 'version',
              'metadata', 'components', 'dependencies'):
        if k not in doc:
            bad.append(f'no {k}')
    refs = set()
    for c in doc.get('components', []):
        for k in ('type', 'name', 'bom-ref'):
            if not c.get(k):
                bad.append(f'a component without {k}: {c.get("name")}')
        if c.get('bom-ref') in refs:
            bad.append(f'bom-ref {c["bom-ref"]} twice')
        refs.add(c.get('bom-ref'))
        if not c.get('licenses'):
            bad.append(f'{c.get("name")}: no licence')
    refs.add(doc.get('metadata', {}).get('component', {}).get('bom-ref'))
    for d in doc.get('dependencies', []):
        for r in [d['ref']] + d['dependsOn']:
            if r not in refs:
                bad.append(f'dependency names {r}, no component has it')
    return bad


def self_test():
    '''a bill for this interpreter's own environment, with a fake
    package closure, carries every vendored tree and the C library,
    links every dependency to a component, and is the same twice.'''
    closure = [{'name': PROJECT['name'], 'version': '0',
                'licence': {'expression': 'Apache-2.0'}, 'needs': ['numpy']},
               {'name': 'numpy', 'version': '2.0.0',
                'licence': {'name': 'BSD License'}, 'needs': []}]
    a = bom(repo_root, closure, '2026-11-09T00:00:00-07:00')
    b = bom(repo_root, closure, '2026-11-09T00:00:00-07:00')
    names = {c['name'] for c in a['components']}
    want  = {'numpy', PROJECT['c_library']} | {
        p.parent.name for p in (repo_root / 'third_party').glob('*/MANIFEST.toml')}
    broken = dict(a, components=a['components'][1:])
    ok = (not problems(a) and a == b and want <= names
          and problems(broken) and problems({}))
    if ok:
        print(f'ok: self-test: the bill names {", ".join(sorted(names))}, '
              f'links every dependency, is the same twice, and a bill '
              f'missing a component fails.')
        return 0
    print(f'self-test failed: {problems(a)} {sorted(names)}', file=sys.stderr)
    return 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--python', help="the release environment's python, "
                                     'with the built wheel installed')
    ap.add_argument('--out')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if not (args.python and args.out):
        ap.error('--python and --out are required')
    closure = resolve(args.python, PROJECT['name'])
    if not closure:
        print(f'FAIL {PROJECT["name"]} is not installed in {args.python}',
              file=sys.stderr)
        return 1
    doc = bom(repo_root, closure, commit_time(repo_root))
    bad = problems(doc)
    for b in bad:
        print(f'FAIL {b}', file=sys.stderr)
    if bad:
        return 1
    Path(args.out).write_text(json.dumps(doc, indent=2) + '\n')
    print(f'ok: {args.out}: {len(doc["components"])} components, '
          f'CycloneDX {SPEC}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
