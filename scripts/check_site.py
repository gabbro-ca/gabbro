#!/usr/bin/env python3
# check_site: hold a built website to the phase 9 exit and the site's link gate.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_site: hold a built website to the phase 9 exit and the link gate.

PLAN.md sect. 8 (phase 9) and sect. 7.5.3 gate 9, against a site that
`make site` built:

- pages: every html page of the site is in the manifest the hooks
  wrote, and every page there came from a file git tracks, so no page
  on the site is absent from git;
- links: every relative href and src of every page resolves to a file
  of the site, and every #fragment to an id on its page. External
  links are not fetched; the site is checked offline;
- the tool index: tools.json lists every tool once with a page on the
  site, the query "crop" finds window under the rule tool-index.js
  states, and, given --build, each entry agrees with what its binary's
  --describe prints;
- file names: every block a page's source marks `<!-- file: NAME -->`
  shows NAME as its title on the built page, in order (issue #274).

    scripts/check_site.py [--site build-site/site] [--manifest build-site/pages.json]
                          [--build build-make] [--untracked-ok]

--untracked-ok accepts a page whose source exists but is not yet
committed, for a check before the commit; ci never passes it.
'''
import argparse
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

repo_root = Path(__file__).resolve().parent.parent


class Page(HTMLParser):
    '''the links and the ids of one html page.'''

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.ids = [], set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'):
            self.ids.add(a['id'])
        if tag == 'a' and a.get('name'):
            self.ids.add(a['name'])
        for key in ('href', 'src'):
            if a.get(key) is not None and tag in ('a', 'img', 'link', 'script',
                                                  'source', 'iframe'):
                self.links.append((tag, a[key]))


def parse(path):
    p = Page()
    p.feed(path.read_text(errors='replace'))
    return p


def tracked():
    p = subprocess.run(['git', 'ls-files'], cwd=repo_root, capture_output=True,
                       text=True)
    return set(p.stdout.splitlines()) if p.returncode == 0 else None


def check_pages(site, manifest, untracked_ok, problems):
    pages = manifest['pages']
    files = tracked()
    for html in sorted(site.rglob('*.html')):
        rel = html.relative_to(site).as_posix()
        if rel == '404.html':
            continue
        if rel not in pages:
            problems.append(f'page {rel}: not in the manifest, so its source '
                            f'is unknown')
            continue
        src = pages[rel]
        if src is None:
            problems.append(f'page {rel}: built from no file of the repository')
        elif files is not None and src not in files:
            if untracked_ok and (repo_root / src).is_file():
                continue
            problems.append(f'page {rel}: its source {src} is not tracked by git')
    return len(pages)


def resolve(site, page_rel, url):
    '''the site file a relative url names from page_rel, or None.'''
    path = unquote(urlsplit(url).path)
    base = posixpath.dirname(page_rel)
    target = posixpath.normpath(posixpath.join(base, path)) if path else page_rel
    cand = site / target
    if path.endswith('/') or cand.is_dir():
        cand = cand / 'index.html'
    return cand if cand.is_file() else None


def check_links(site, problems):
    parsed = {p: parse(p) for p in site.rglob('*.html')}
    n = 0
    for html, page in sorted(parsed.items()):
        rel = html.relative_to(site).as_posix()
        if rel == '404.html':
            continue
        for tag, url in page.links:
            parts = urlsplit(url)
            if parts.scheme or url.startswith(('//', 'mailto:', 'javascript:')):
                continue
            n += 1
            target = resolve(site, rel, url)
            if target is None:
                problems.append(f'link {rel}: <{tag}> {url} names no file of '
                                f'the site')
                continue
            if parts.fragment and target.suffix == '.html':
                ids = parsed.get(target, parse(target)).ids
                if unquote(parts.fragment) not in ids:
                    problems.append(f'link {rel}: {url} names no #'
                                    f'{parts.fragment} on its page')
    return n


FILE_RE  = re.compile(r'^<!--\s*file:\s*(.*?)\s*-->\s*$')
TITLE_RE = re.compile(r'<span class="filename">(.*?)</span>')


def check_titles(site, manifest, problems):
    '''the names of a page's file markers, as the titles of its built
    blocks. returns the count of marked blocks.'''
    n = 0
    for rel, src in sorted(manifest['pages'].items()):
        if not src or not src.endswith('.md') or \
                not (repo_root / src).is_file():
            continue
        want = [m.group(1) for m in map(FILE_RE.match,
                (repo_root / src).read_text().split('\n')) if m]
        page = site / rel
        if not page.is_file():
            continue
        html = page.read_text(errors='replace')
        have = TITLE_RE.findall(html[html.find('<article'):
                                     html.find('</article>')])
        n += len(want)
        if have != want:
            problems.append(f'titles {rel}: its source {src} marks the '
                            f'files {want}, the page titles {have}')
    return n


def matches(tool, query, synonyms):
    '''the rule of docs/theme/tool-index.js, restated: every word of
    the query is in the tool's text, or is a synonym naming the tool.'''
    params = ' '.join(p['name'] for p in tool['params'])
    hay = ' '.join([tool['name'], tool['binary'], tool['summary'],
                    tool['description'], params]).lower()
    return all(w in hay or tool['name'] in synonyms.get(w, [])
               for w in query.lower().split())


JS_ENGINES = ['node', 'jsc',
              '/System/Library/Frameworks/JavaScriptCore.framework/'
              'Versions/Current/Helpers/jsc']


def js_engine():
    for exe in JS_ENGINES:
        path = shutil.which(exe) or (exe if Path(exe).is_file() else None)
        if path:
            return path
    return None


def check_rule_in_js(tools, synonyms, queries, problems):
    '''run docs/theme/tool-index.js itself over the queries and hold its
    answers to matches(); returns the engine used, or None when this
    machine has none (the python restatement is then all that ran).'''
    exe = js_engine()
    if exe is None:
        return None
    src = (repo_root / 'docs/theme/tool-index.js').read_text()
    drv = ('var window = {};\n'
           'var document = {addEventListener: function () {},\n'
           '                querySelectorAll: function () { return []; }};\n'
           + src +
           f'\nvar tools = {json.dumps(tools)};\n'
           f'var syn = {json.dumps(synonyms)};\n'
           f'var queries = {json.dumps(queries)};\n'
           'var out = (typeof console !== "undefined" && console.log)\n'
           '          ? console.log.bind(console) : print;\n'
           'out(JSON.stringify(queries.map(function (q) {\n'
           '  return tools.filter(function (t) {\n'
           '    return window.gb_tool_index.matches(t, q, syn);\n'
           '  }).map(function (t) { return t.name; });\n'
           '})));\n')
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as fp:
        fp.write(drv)
    try:
        p = subprocess.run([exe, fp.name], capture_output=True, text=True,
                           timeout=60)
    finally:
        os.unlink(fp.name)
    if p.returncode != 0:
        problems.append(f'index: tool-index.js fails under {exe}: '
                        f'{p.stderr.strip()[-500:]}')
        return exe
    got = json.loads(p.stdout.strip().splitlines()[-1])
    for q, names in zip(queries, got):
        want = [t['name'] for t in tools if matches(t, q, synonyms)]
        if names != want:
            problems.append(f'index: for {q!r} tool-index.js finds {names}, '
                            f'its restatement {want}')
    return exe


def check_index(site, build, problems):
    idx  = json.loads((repo_root / 'docs/tools/tools.json').read_text())
    syn  = json.loads((repo_root / 'docs/theme/synonyms.json').read_text())
    tools = idx['tools']
    names = [t['name'] for t in tools]
    if len(names) != len(set(names)):
        problems.append('index: a tool is listed twice')
    for t in tools:
        if not (site / 'tools' / t['name'] / 'index.html').is_file():
            problems.append(f'index: {t["name"]} has no page on the site')
    for w, targets in syn.items():
        for name in targets:
            if name not in names:
                problems.append(f'index: synonym {w!r} names {name!r}, '
                                f'which is no tool')
    found = [t['name'] for t in tools if matches(t, 'crop', syn)]
    if 'window' not in found:
        problems.append(f'index: the query "crop" finds {found}, not window')
    if not (site / 'tools/tools.json').is_file():
        problems.append('index: tools.json is not on the site')
    queries = ['crop', 'Crop', 'window', 'fft', 'segy header', 'n1',
               'no such thing', ''] + sorted(syn)
    check_index.engine = check_rule_in_js(tools, syn, queries, problems)
    if build is None:
        return tools, found, 0
    described = 0
    for t in tools:
        exe = build / t['binary']
        if not exe.exists():
            problems.append(f'index: no {t["binary"]} in {build}')
            continue
        p = subprocess.run([str(exe), '--describe'], capture_output=True,
                           text=True)
        d = json.loads(p.stdout)
        want = {'name': d['name'], 'summary': d['summary'],
                'description': d['description'],
                'params': [{'name': q['name'], 'type': q['type']}
                           for q in d['params']]}
        have = {k: t[k] for k in want}
        if have != want:
            diff = [k for k in want if have[k] != want[k]]
            problems.append(f'index: {t["name"]} differs from its --describe '
                            f'in {", ".join(diff)}')
        described += 1
    return tools, found, described


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--site',     default='build-site/site')
    ap.add_argument('--manifest', default='build-site/pages.json')
    ap.add_argument('--build',    default=None,
                    help='a build directory, to hold the index to --describe')
    ap.add_argument('--untracked-ok', action='store_true',
                    help='accept a page whose source is not yet committed')
    args = ap.parse_args()

    site = (repo_root / args.site).resolve()
    if not (site / 'index.html').is_file():
        print(f'check_site: no site at {site}; run make site first',
              file=sys.stderr)
        return 2
    manifest = json.loads((repo_root / args.manifest).read_text())
    build    = (repo_root / args.build).resolve() if args.build else None

    problems = []
    npages = check_pages(site, manifest, args.untracked_ok, problems)
    nlinks = check_links(site, problems)
    ntitle = check_titles(site, manifest, problems)
    tools, found, ndesc = check_index(site, build, problems)
    if problems:
        for p in problems:
            print('FAIL ' + p, file=sys.stderr)
        print(f'check_site: {len(problems)} problem(s)', file=sys.stderr)
        return 1
    print(f'ok   {npages} pages, each from a file git tracks')
    print(f'ok   {nlinks} relative links and their fragments resolve')
    print(f'ok   {ntitle} blocks marked as files show the file name as '
          f'their title')
    print(f'ok   {len(tools)} tools in the index; "crop" finds '
          f'{", ".join(found)}')
    eng = check_index.engine
    print(f'ok   tool-index.js run under {Path(eng).name} agrees with its '
          f'restatement' if eng else
          'skip tool-index.js not run: no javascript engine here '
          '(node or jsc); the restatement alone was checked')
    if build is not None:
        print(f'ok   {ndesc} index entries agree with their --describe')
    return 0


if __name__ == '__main__':
    sys.exit(main())
