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
  links are not fetched; the site is checked offline. 404.html, the
  one page written with addresses that start at the host, is read too:
  its addresses must start with the path the site is served from
  (--base, by default the path of mkdocs.yml's site_url, which must be
  set) and resolve below it, so a 404 page inside a version directory
  of mike loads its own files (issue #276);
- the tool index: tools.json lists every tool once with a page on the
  site, the query "crop" finds window under the rule tool-index.js
  states, and, given --build, each entry agrees with what its binary's
  --describe prints;
- the names of the other package: the synonym table of the built site,
  which the filter box reads, holds the tracked table and one entry
  for each row of the migration guide's table that pairs a program
  name with a tool, and nothing else; each such name finds its tool; a
  name the guide does not claim finds nothing and gets the one line
  whose link to the guide resolves; and the tracked table repeats no
  name of the guide (issue #278);
- file names: every block a page's source marks `<!-- file: NAME -->`
  shows NAME as its title on the built page, in order (issue #274).
- display formulas: every display formula of the site, as MathJax
  draws it in a headless Chrome, is no wider than its text column at
  a phone's width and at a desktop's (issue #275). Without a Chrome
  (GB_CHROME, or one on PATH) or without the network MathJax is
  loaded from, the step says so and is skipped, as the javascript
  engine of the index step is.
- scripts: a code block that begins with a `#!` line is a script,
  saved as a file and not pasted at a prompt, and the theme's copy
  button takes every line the page shows of it. The button reads a
  block while the theme sets data-md-copying on it; a rule of
  docs/theme/site.css hides the comments of a shell block for that
  moment, and a second rule shows them again after a `#!` line, so
  that a batch script keeps its #SBATCH lines. The step reads both
  rules from the built stylesheet and fails on a script that loses a
  line (issue #432).
- the python API page: every name in the __all__ of each module that
  docs/versioning.md sect. 2.2 counts by its __all__ has a heading on
  api/python/ (its own, or that of the module it is defined in) with
  text under it, and the heading of a class with a constructor of its
  own shows it (issue #277).
- the copy button: no shell block of the site, read as the theme's
  copy button reads it, holds a `#` comment. The button takes a
  block's text while the theme sets data-md-copying on it, and a rule
  of docs/theme/site.css hides the comments of a shell block for that
  moment, so the step leaves out the spans the built stylesheet hides
  and fails on a comment that remains, on a stylesheet without the
  rule, and on a theme that no longer sets the attribute. A block that
  starts with `#!` is a script, saved and not pasted at a prompt: it
  is no block of commands, and the scripts step below holds it to
  every line. README.md, whose blocks GitHub shows with a button
  of its own that no stylesheet of ours reaches, must say what zsh
  needs while a shell line of it carries a comment (issue #272).

    scripts/check_site.py [--site build-site/site] [--manifest build-site/pages.json]
                          [--build build-make] [--untracked-ok] [--base /dev/]
    scripts/check_site.py --self-test   the link gate and the copy step fail
                                        each case they should

--untracked-ok accepts a page whose source exists but is not yet
committed, for a check before the commit; ci never passes it.
'''
import argparse
import functools
import http.server
import importlib
import inspect
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from html import unescape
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


def site_url_path():
    '''the path of mkdocs.yml's site_url, or None when it sets none.'''
    text = (repo_root / 'mkdocs.yml').read_text()
    m    = re.search(r'^site_url:\s*(\S+)', text, re.M)
    if not m:
        return None
    path = urlsplit(m.group(1)).path or '/'
    return path if path.endswith('/') else path + '/'


def resolve(site, page_rel, url, base='/'):
    '''the site file a url names from page_rel, or None; a url that
    starts at the host is resolved below base, the path the site is
    served from, and names nothing when it leaves it.'''
    path = unquote(urlsplit(url).path)
    if path.startswith('/'):
        if not path.startswith(base) and path + '/' != base:
            return None
        page_rel, path = '', path[len(base):]
        if not path:
            path = './'
    dirn = posixpath.dirname(page_rel)
    target = posixpath.normpath(posixpath.join(dirn, path)) if path else page_rel
    cand = site / target
    if path.endswith('/') or cand.is_dir():
        cand = cand / 'index.html'
    return cand if cand.is_file() else None


def check_links(site, problems, base='/'):
    parsed = {p: parse(p) for p in site.rglob('*.html')}
    n = 0
    for html, page in sorted(parsed.items()):
        rel = html.relative_to(site).as_posix()
        for tag, url in page.links:
            parts = urlsplit(url)
            if parts.scheme or url.startswith(('//', 'mailto:', 'javascript:')):
                continue
            n += 1
            target = resolve(site, rel, url, base)
            if target is None:
                where = (f'names no file below {base}, where the site is '
                         f'served from' if url.startswith('/') else
                         'names no file of the site')
                problems.append(f'link {rel}: <{tag}> {url} {where}')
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


def self_test():
    '''a site of two pages and a 404 page, served from /dev/: each bad
    address is caught, and the good ones pass. then a site of one shell
    block: each comment the copy button would take is caught.'''
    cases = [('a relative link',                 'install/', 0),
             ('an address below the base',       '/dev/install/', 0),
             ('the base itself',                 '/dev/', 0),
             ('an address at the host root',     '/install/', 1),
             ('an address below the base, absent', '/dev/nothing/', 1),
             ('a relative link, absent',         'nothing/', 1)]
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        (site / 'install').mkdir()
        (site / 'index.html').write_text('<p>home</p>')
        (site / 'install/index.html').write_text('<p>install</p>')
        for what, url, want in cases:
            (site / '404.html').write_text(f'<a href="{url}">x</a>')
            problems = []
            check_links(site, problems, '/dev/')
            if len(problems) != want:
                print(f'self-test failed: {what} ({url}): {len(problems)} '
                      f'problems, expected {want}', file=sys.stderr)
                bad += 1
    ## the copy step: a page of one shell block, a stylesheet, the
    ## theme's script and a README, good in every part but the one a
    ## case replaces
    rule = ('.language-sh code[data-md-copying] .c1,\n'
            '.language-bash code[data-md-copying] .c1 { display: none; }\n')
    c1   = 'make<span class="w">  </span><span class="c1"># all</span>'
    good = {'css':    rule,
            'lang':   'sh',
            'code':   c1,
            'js':     'e.setAttribute("data-md-copying","")',
            'readme': '```sh\nmake   # all\n```\nzsh needs `setopt '
                      'interactivecomments` first.\n'}
    copies = [
        ('a comment the rule hides', {}, 0),
        ('a hash inside a quoted string',
         {'code': 'echo <span class="s1">\'# no comment\'</span>'}, 0),
        ('the first line of a script',
         {'code': '<span class="ch">#!/bin/sh</span>\nmake'}, 0),
        ('a python block, which keeps its comments', {'lang': 'python'}, 0),
        ('a README with no comment to take',
         {'readme': '```sh\nmake\n```\n'}, 0),
        ('no rule in the stylesheet', {'css': ''}, 1),
        ('a rule that hides nothing',
         {'css': rule.replace('none', 'inline')}, 1),
        ('a shell language the rule does not name', {'lang': 'zsh'}, 1),
        ('a block that was not highlighted', {'code': 'make  # all'}, 1),
        ('a theme that sets no such attribute', {'js': ''}, 1),
        ('a README that does not say what zsh needs',
         {'readme': '```sh\nmake   # all\n```\n'}, 1)]
    ## what the step counts: a block of commands with the comment it
    ## loses, and nothing of a script, whose comment lines the second
    ## rule of the stylesheet shows again and the scripts step holds
    show   = ('.language-sh code[data-md-copying] .ch ~ .c1 '
              '{ display: inline; }\n')
    job    = ('<span class="ch">#!/bin/sh</span>\n<span class="c1">#SBATCH '
              '--ntasks=1</span>\nmake')
    counts = [('a block of commands and its comment', {}, (1, 1)),
              ('a script, which is no block of commands',
               {'css': rule + show, 'code': job}, (0, 0))]
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        (site / 'theme').mkdir()
        (site / 'assets/javascripts').mkdir(parents=True)

        def run(change):
            c = dict(good, **change)
            (site / 'theme/site.css').write_text(c['css'])
            (site / 'assets/javascripts/bundle.js').write_text(c['js'])
            (site / 'index.html').write_text(
                f'<div class="language-{c["lang"]} highlight"><pre>'
                f'<span></span><code>{c["code"]}\n</code></pre></div>')
            (site / 'README.md').write_text(c['readme'])
            problems = []
            n = check_copy(site, problems, site / 'README.md')
            return problems, n[:2]

        for what, change, want in copies:
            problems, _ = run(change)
            if len(problems) != want:
                print(f'self-test failed: {what}: {len(problems)} problems, '
                      f'expected {want}: {problems}', file=sys.stderr)
                bad += 1
        for what, change, want in counts:
            problems, n = run(change)
            if problems or n != want:
                print(f'self-test failed: {what}: counted {n} (blocks of '
                      f'commands, comments left out), expected {want}; '
                      f'problems {problems}', file=sys.stderr)
                bad += 1
    if bad:
        return 1
    print(f'ok: self-test: {len(cases)} cases, each bad address of 404.html '
          f'caught and each good one passed.')
    print(f'ok: self-test: {len(copies)} cases of the copy step, each comment '
          f'the button would take caught and each good block passed, and '
          f'{len(counts)} of what it counts.')
    return 0


## how a program name of the other package begins, a row of the
## guide's table that pairs a name with a tool, as scripts/site_hooks.py
## reads it, and the address tool-index.js gives the guide
THERE    = 'sf'
NAME_ROW = re.compile(r'^\|\s*`([a-z0-9_]+)`[^|]*\|\s*\[`[^`]+`\]'
                      r'\(\.\./tools/([a-z0-9_]+)\.md\)\s*\|\s*$')
GUIDE_RE = re.compile(r'^\s*var GUIDE = "([^"]+)";', re.M)


def names_page():
    '''the guide whose table pairs the names, as mkdocs.yml's
    extra.gb_names gives it, from the root of the repository; None
    when it names none.'''
    text = (repo_root / 'mkdocs.yml').read_text()
    m    = re.search(r'^\s+gb_names:\s*(\S+)', text, re.M)
    return f'docs/{m.group(1)}' if m else None


def claimed(page):
    '''{a program name of the other package: the tool the guide claims
    as its counterpart}, read from the guide's table.'''
    text = (repo_root / page).read_text()
    return {m.group(1): m.group(2)
            for m in map(NAME_ROW.match, text.split('\n')) if m}


def unclaimed(tools, query, synonyms):
    '''the second rule of docs/theme/tool-index.js, restated: the
    first word of the query that begins as a program name of the other
    package does, finds no tool, and begins no name of the table; None
    when the table holds no such name.'''
    names = [k for k in synonyms if k.startswith(THERE)]
    for w in (query.lower().split() if names else []):
        if w.startswith(THERE) and \
                not any(k.startswith(w) for k in names) and \
                not any(matches(t, w, synonyms) for t in tools):
            return w
    return None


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
           '  return [tools.filter(function (t) {\n'
           '    return window.gb_tool_index.matches(t, q, syn);\n'
           '  }).map(function (t) { return t.name; }),\n'
           '  window.gb_tool_index.unclaimed(tools, q, syn)];\n'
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
    for q, (names, word) in zip(queries, got):
        want = [t['name'] for t in tools if matches(t, q, synonyms)]
        if names != want:
            problems.append(f'index: for {q!r} tool-index.js finds {names}, '
                            f'its restatement {want}')
        want = unclaimed(tools, q, synonyms)
        if word != want:
            problems.append(f'index: for {q!r} tool-index.js takes {word!r} '
                            f'for a name with no claimed counterpart, its '
                            f'restatement {want!r}')
    return exe


def check_names(site, tools, src, syn, problems):
    '''the names of the other package in the built synonym table syn,
    against the guide's table and the tracked table src. returns the
    queries the rule of tool-index.js is then run over.'''
    page  = names_page()
    pairs = claimed(page) if page else {}
    names = [t['name'] for t in tools]
    check_names.count = len(pairs)
    if page is None:
        problems.append('index: mkdocs.yml names no guide (extra.gb_names) '
                        'whose table pairs the names of the other package '
                        'with tools')
    elif not pairs:
        problems.append(f'index: no row of {page} pairs a program name '
                        f'with a tool')
    for name in sorted(set(src) & set(pairs)):
        problems.append(f'index: docs/theme/synonyms.json repeats {name!r}, '
                        f'a name the site build takes from {page}')
    for w, targets in sorted(src.items()):
        if w not in pairs and syn.get(w) != targets:
            problems.append(f'index: the built synonym table has '
                            f'{syn.get(w)} for {w!r}, the tracked one '
                            f'{targets}')
    for w in sorted(set(syn) - set(src) - set(pairs)):
        problems.append(f'index: the built synonym table holds {w!r}, '
                        f'which neither the tracked table nor a row of '
                        f'{page} gives it')
    absent = sorted(n for n in pairs if n not in syn)
    if absent:
        problems.append(f'index: the built synonym table lacks '
                        f'{len(absent)} of the {len(pairs)} names '
                        f'{page} claims a counterpart for, the first '
                        f'{absent[0]!r}; the filter box finds no tool by one')
    for name, tool in sorted(pairs.items()):
        if name in absent:
            continue
        found = [t['name'] for t in tools if matches(t, name, syn)]
        if tool not in found:
            problems.append(f'index: the query {name!r} finds {found}, not '
                            f'{tool}, which {page} claims for it')
        if unclaimed(tools, name, syn) is not None:
            problems.append(f'index: {name!r} is claimed in {page} '
                            f'and the box would say that it is not')
    ## a name the guide does not claim: the prefix before a tool that
    ## no row of its table names
    free = [THERE + n for n in names if n not in pairs.values()
            and THERE + n not in pairs]
    if pairs and not absent and free:
        q = free[0]
        found = [t['name'] for t in tools if matches(t, q, syn)]
        if found:
            problems.append(f'index: the query {q!r}, a name {page} '
                            f'does not claim, finds {found}')
        if unclaimed(tools, q, syn) != q:
            problems.append(f'index: the query {q!r}, a name {page} '
                            f'does not claim, gets no line that says so')
    ## the address of the line's link, from the Tools page
    js = (repo_root / 'docs/theme/tool-index.js').read_text()
    m  = GUIDE_RE.search(js)
    if not m:
        problems.append('index: tool-index.js names no guide for the line '
                        'of a name with no claimed counterpart')
    else:
        target = resolve(site, 'tools/index.html', m.group(1))
        frag   = urlsplit(m.group(1)).fragment
        if target is None:
            problems.append(f'index: the guide tool-index.js links to, '
                            f'{m.group(1)}, names no file of the site from '
                            f'tools/')
        elif frag and unquote(frag) not in parse(target).ids:
            problems.append(f'index: the guide tool-index.js links to, '
                            f'{m.group(1)}, names no #{frag} on its page')
    some = sorted(pairs)[:1]
    return free[:1] + [f'{q} n1' for q in free[:1]] + \
        [n[:-1] for n in some] + [f'{n} {q}' for n in some for q in free[:1]]


def check_index(site, build, problems):
    idx  = json.loads((repo_root / 'docs/tools/tools.json').read_text())
    src  = json.loads((repo_root / 'docs/theme/synonyms.json').read_text())
    ## the table the filter box reads is the built one, to which the
    ## site build adds the names the migration guide claims
    built = site / 'theme/synonyms.json'
    syn   = json.loads(built.read_text()) if built.is_file() else {}
    if not built.is_file():
        problems.append('index: theme/synonyms.json is not on the site')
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
    queries += check_names(site, tools, src, syn, problems)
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
                           | ({'file': q['file']} if 'file' in q else {})
                           for q in d['params']]}
        have = {k: t[k] for k in want}
        if have != want:
            diff = [k for k in want if have[k] != want[k]]
            problems.append(f'index: {t["name"]} differs from its --describe '
                            f'in {", ".join(diff)}')
        described += 1
    return tools, found, described


## the copy button (issue #272): the languages a shell block is fenced
## with, the classes pygments gives a comment, the attribute the theme
## sets while it reads a block, and the selector of a rule that hides
## a span for that moment
SHELL_LANGS = ('sh', 'bash', 'shell', 'zsh', 'ksh')
COMMENTS    = ('c', 'c1', 'cm', 'cp', 'cpf', 'cs')
HASHBANG    = 'ch'
COPYING     = 'data-md-copying'
COPY_RE     = re.compile(r'\.language-([\w+-]+)\s+code\[' + COPYING
                         + r'\]\s+\.([\w-]+)')
ZSH_WORD    = 'interactivecomments'
SRC_FENCE   = re.compile(r'^\s*(```|~~~)\s*([\w+-]*)')
SRC_TRAIL   = re.compile(r'^\s*[^#\s].*?\s+#(\s.*)?$')


class Blocks(HTMLParser):
    '''the code blocks of a page: (language, pieces) for each, a piece
    being the classes of the spans around a run of text, and the text.'''

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.lang, self.depth = [], None, 0
        self.code, self.spans = None, []

    def handle_starttag(self, tag, attrs):
        cls = (dict(attrs).get('class') or '').split()
        if tag == 'div':
            if self.lang is not None:
                self.depth += 1
            elif 'highlight' in cls:
                langs = [c[9:] for c in cls if c.startswith('language-')]
                if langs:
                    self.lang, self.depth = langs[0], 1
        elif tag == 'code' and self.lang is not None and self.code is None:
            self.code, self.spans = [], []
        elif tag == 'span' and self.code is not None:
            self.spans.append(cls)

    def handle_endtag(self, tag):
        if tag == 'span' and self.code is not None and self.spans:
            self.spans.pop()
        elif tag == 'code' and self.code is not None:
            self.blocks.append((self.lang, self.code))
            self.code = None
        elif tag == 'div' and self.lang is not None:
            self.depth -= 1
            if self.depth == 0:
                self.lang = None

    def handle_data(self, data):
        if self.code is not None:
            self.code.append(([c for cs in self.spans for c in cs], data))


def copy_rule(css):
    '''{language: the span classes hidden while a block is copied},
    read from the rules of a stylesheet that set display: none.'''
    hidden = {}
    css    = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    for sels, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
        if not re.search(r'display\s*:\s*none', body):
            continue
        for sel in sels.split(','):
            m = COPY_RE.fullmatch(sel.strip())
            if m:
                hidden.setdefault(m.group(1), set()).add(m.group(2))
    return hidden


def copied_comments(pieces, hide):
    '''the `#` comments in what the button takes of one block, whose
    hidden span classes are hide: a span pygments marked as a comment,
    or a `#` that starts a word outside every span, as in a block that
    was not highlighted. the `#!` line of a script is no comment.'''
    out, text, bare = [], '', ''
    for classes, data in pieces:
        if hide.intersection(classes):
            continue
        if set(COMMENTS).intersection(classes):
            out.append(data.strip())
        text += data
        bare += ('b' if not classes else 's') * len(data)
    for m in re.finditer(r'(?m)(?:^|(?<=\s))#', text):
        if bare[m.start()] == 'b':
            out.append(text[m.start():].split('\n')[0].strip())
    return out


def source_comments(text):
    '''the count of lines with a `#` comment in the shell blocks of a
    markdown source.'''
    n, lang = 0, None
    for line in text.split('\n'):
        f = SRC_FENCE.match(line)
        if f:
            lang = (f.group(2) or 'none') if lang is None else None
        elif lang in SHELL_LANGS and (line.lstrip().startswith('#')
                                      or SRC_TRAIL.match(line)):
            n += 1
    return n


def check_copy(site, problems, readme=None):
    '''the shell blocks of commands of the site as the copy button
    reads them, and the sentence of README.md. a block that begins
    with a `#!` line is a script, which the button takes whole and
    check_scripts() holds (issue #432): it is not read here. returns
    (blocks of commands, comments the rule leaves out of them,
    commented shell lines of README.md).'''
    sheet  = site / 'theme/site.css'
    hidden = copy_rule(sheet.read_text()) if sheet.is_file() else {}
    held   = any(hidden.get(lang) for lang in SHELL_LANGS)
    if not any(COPYING in p.read_text(errors='replace')
               for p in sorted((site / 'assets/javascripts').glob('*.js'))):
        problems.append(f'copy: no script of the theme sets {COPYING}, the '
                        f'attribute the rule of theme/site.css hangs on, so '
                        f'the copy button takes every comment')
    nblk = nout = ntaken = 0
    for html in sorted(site.rglob('*.html')):
        b = Blocks()
        b.feed(html.read_text(errors='replace'))
        taken = []
        for lang, pieces in b.blocks:
            if lang not in SHELL_LANGS or \
                    any(HASHBANG in classes for classes, _ in pieces):
                continue
            nblk += 1
            hide  = hidden.get(lang, set())
            nout += sum(1 for classes, _ in pieces
                        if hide.intersection(classes))
            taken += copied_comments(pieces, hide)
        ntaken += len(taken)
        if taken and held:
            problems.append(f'copy {html.relative_to(site).as_posix()}: the '
                            f'copy button takes {len(taken)} comment(s) of '
                            f'its shell blocks, the first: {taken[0]}')
    if not held:
        problems.append(f'copy: theme/site.css has no rule that leaves the '
                        f'comments of a shell block out of what the copy '
                        f'button takes (.language-sh code[{COPYING}] .c1 '
                        f'{{ display: none; }}), so the button takes all '
                        f'{ntaken} of them')
    readme = repo_root / 'README.md' if readme is None else readme
    nread  = source_comments(readme.read_text()) if readme.is_file() else 0
    if nread and ZSH_WORD not in readme.read_text():
        problems.append(f'copy: {readme.name} has {nread} shell line(s) with '
                        f'a comment, which the copy button of GitHub takes, '
                        f'and does not say what zsh needs (setopt '
                        f'{ZSH_WORD})')
    return nblk, nout, nread


## the widths a formula must fit: a phone, and a desktop
FORMULA_WIDTHS = (390, 1280)    # [px] viewport widths
FORMULA_WAIT   = 30000          # [ms] virtual time for MathJax to draw

CHROMES = ['google-chrome', 'google-chrome-stable', 'chromium',
           'chromium-browser', 'chrome',
           '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
           '/Applications/Chromium.app/Contents/MacOS/Chromium']

## the harness: one frame per page and width, each measured once
## MathJax has drawn every display formula of it; the answers are
## written into the harness's own page, which chrome then prints
HARNESS = '''<!doctype html><html><body style="margin:0">
<pre id="gb-out">pending</pre>
<script>
var jobs = %s, done = [], t0 = Date.now();
function measure(job, fr) {
  var d = fr.contentDocument;
  var divs = d ? d.querySelectorAll('.md-typeset div.arithmatex') : [];
  var drawn = d ? d.querySelectorAll('.md-typeset div.arithmatex mjx-math') : [];
  if (!divs.length || drawn.length < divs.length) {
    if (Date.now() - t0 < %d) { setTimeout(function () { measure(job, fr); }, 250); return; }
    done.push({page: job[0], width: job[1], drawn: false});
  } else {
    var rows = [];
    divs.forEach(function (div) {
      var m = div.querySelector('mjx-math');
      rows.push({tex: div.textContent.trim().slice(0, 60),
                 formula: Math.ceil(m.getBoundingClientRect().width),
                 column: div.clientWidth});
    });
    done.push({page: job[0], width: job[1], drawn: true, rows: rows});
  }
  if (done.length === jobs.length) {
    document.getElementById('gb-out').textContent = JSON.stringify(done);
  }
}
jobs.forEach(function (job) {
  var fr = document.createElement('iframe');
  fr.style.width = job[1] + 'px';
  fr.style.height = '900px';
  fr.onload = function () { measure(job, fr); };
  fr.src = 'site/' + job[0];
  document.body.appendChild(fr);
});
</script></body></html>
'''


def chrome():
    '''a headless-capable chrome on this machine, or None.'''
    for exe in [os.environ.get('GB_CHROME')] + CHROMES:
        if not exe:
            continue
        path = shutil.which(exe) or (exe if Path(exe).is_file() else None)
        if path:
            return path
    return None


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check_formulas(site, problems):
    '''every display formula against its column at each FORMULA_WIDTHS,
    as MathJax draws it in a headless chrome. Returns (formulas
    measured, why the step was skipped or None).'''
    pages = sorted(p.relative_to(site).as_posix() for p in site.rglob('*.html')
                   if 'div class="arithmatex"' in p.read_text(errors='replace'))
    if not pages:
        return 0, None
    exe = chrome()
    if exe is None:
        return 0, 'no chrome here (GB_CHROME, or google-chrome or chromium on PATH)'
    jobs = [[p, w] for p in pages for w in FORMULA_WIDTHS]
    root = Path(tempfile.mkdtemp(prefix='gb-check-formulas-'))
    (root / 'site').symlink_to(site)
    (root / 'harness.html').write_text(HARNESS % (json.dumps(jobs),
                                                  FORMULA_WAIT - 2000))
    srv = http.server.ThreadingHTTPServer(
        ('127.0.0.1', 0), functools.partial(_Quiet, directory=str(root)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        p = subprocess.run([exe, '--headless=new', '--disable-gpu',
                            '--no-first-run', '--no-default-browser-check',
                            f'--user-data-dir={root / "profile"}',
                            '--window-size=1400,1000',
                            f'--virtual-time-budget={FORMULA_WAIT}',
                            '--dump-dom',
                            f'http://127.0.0.1:{srv.server_address[1]}/harness.html'],
                           capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return 0, f'{Path(exe).name} did not finish in 180 s'
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(root, ignore_errors=True)
    out = p.stdout
    a, b = out.find('<pre id="gb-out">'), out.find('</pre>')
    text = out[a + len('<pre id="gb-out">'):b] if 0 <= a < b else ''
    if not text.startswith('['):
        return 0, f'{Path(exe).name} printed no measurement'
    res = json.loads(unescape(text))
    if not any(r['drawn'] for r in res):
        return 0, 'MathJax drew nothing (it is loaded from the network)'
    n = 0
    for r in res:
        if not r['drawn']:
            problems.append(f'formula {r["page"]}: MathJax drew it at '
                            f'{r["width"]} px on no page load')
            continue
        for row in r['rows']:
            n += 1
            if row['formula'] > row['column']:
                problems.append(f'formula {r["page"]} at {r["width"]} px: '
                                f'{row["formula"]} px wide in a column of '
                                f'{row["column"]} px: {row["tex"]}')
    return n, None


## a script on the site (issue #432): the class pygments gives a `#!`
## line, the attribute the theme sets on a block while its copy button
## reads it, the selector of a rule that hides a span for that moment,
## and that of a rule that shows one again after a `#!` line
HASHBANG = 'ch'
COPYING  = 'data-md-copying'
HIDE_RE  = re.compile(r'\.language-([\w+-]+)\s+code\[' + COPYING
                      + r'\]\s+\.([\w-]+)')
SHOW_RE  = re.compile(r'\.language-([\w+-]+)\s+code\[' + COPYING
                      + r'\]\s+\.' + HASHBANG + r'\s*~\s*\.([\w-]+)')


class Scripts(HTMLParser):
    '''the code blocks of a page: (language, pieces) for each, a piece
    being the spans around a run of text, outermost first, and the
    text; a span is its classes and whether a span of class HASHBANG
    came before it under the same parent.'''

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.lang, self.depth = [], None, 0
        self.code, self.spans, self.seen = None, [], [False]

    def handle_starttag(self, tag, attrs):
        cls = (dict(attrs).get('class') or '').split()
        if tag == 'div':
            if self.lang is not None:
                self.depth += 1
            elif 'highlight' in cls:
                langs = [c[9:] for c in cls if c.startswith('language-')]
                if langs:
                    self.lang, self.depth = langs[0], 1
        elif tag == 'code' and self.lang is not None and self.code is None:
            self.code, self.spans, self.seen = [], [], [False]
        elif tag == 'span' and self.code is not None:
            self.spans.append((cls, self.seen[-1]))
            self.seen[-1] = self.seen[-1] or HASHBANG in cls
            self.seen.append(False)

    def handle_endtag(self, tag):
        if tag == 'span' and self.code is not None and self.spans:
            self.spans.pop()
            self.seen.pop()
        elif tag == 'code' and self.code is not None:
            self.blocks.append((self.lang, self.code))
            self.code = None
        elif tag == 'div' and self.lang is not None:
            self.depth -= 1
            if self.depth == 0:
                self.lang = None

    def handle_data(self, data):
        if self.code is not None:
            self.code.append((list(self.spans), data))


def script_rules(css):
    '''the rules of a stylesheet for a block being copied, as two
    {language: span classes}: those a rule hides (display: none), and
    those a rule shows again after a `#!` line.'''
    hide, show = {}, {}
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    for sels, body in re.findall(r'([^{}]+)\{([^{}]*)\}', css):
        disp = re.search(r'display\s*:\s*([\w-]+)', body)
        if not disp:
            continue
        for sel in sels.split(','):
            m = HIDE_RE.fullmatch(sel.strip())
            if m and disp.group(1) == 'none':
                hide.setdefault(m.group(1), set()).add(m.group(2))
            m = SHOW_RE.fullmatch(sel.strip())
            if m and disp.group(1) != 'none':
                show.setdefault(m.group(1), set()).add(m.group(2))
    return hide, show


def script_lost(pieces, hide, show):
    '''the texts the copy button leaves out of one block: those of a
    span whose class a rule hides, unless the span follows a `#!` line
    and a rule shows its class again.'''
    return [data.strip() for spans, data in pieces
            if any(hide.intersection(cls)
                   and not (after and show.intersection(cls))
                   for cls, after in spans)]


def check_scripts(site, problems):
    '''every block of the site that begins with a `#!` line, as the
    copy button reads it under the rules of the built stylesheet.
    returns the count of such blocks.'''
    sheet = site / 'theme/site.css'
    hide, show = script_rules(sheet.read_text()) if sheet.is_file() \
        else ({}, {})
    n = 0
    for html in sorted(site.rglob('*.html')):
        s = Scripts()
        s.feed(html.read_text(errors='replace'))
        for lang, pieces in s.blocks:
            if not any(HASHBANG in cls for spans, _ in pieces
                       for cls, _ in spans):
                continue
            n   += 1
            lost = script_lost(pieces, hide.get(lang, set()),
                               show.get(lang, set()))
            if lost:
                problems.append(f'script {html.relative_to(site).as_posix()}'
                                f': the copy button leaves {len(lost)} '
                                f'line(s) out of a {lang} block that begins '
                                f'with #!, the first: {lost[0]}')
    return n


def self_test_scripts():
    '''a site of one block and a stylesheet: a script that loses a line
    to the copy button is caught, and one that keeps them passes.'''
    hide  = '.language-sh code[data-md-copying] .c1 { display: none; }\n'
    show  = ('.language-sh code[data-md-copying] .ch ~ .c1 '
             '{ display: inline; }\n')
    job   = ('<span class="ch">#!/bin/sh</span>\n<span class="c1">#SBATCH '
             '--ntasks=1</span>\nmake')
    hll   = ('<span class="hll"><span class="ch">#!/bin/sh</span>\n</span>'
             '<span class="hll"><span class="c1">#SBATCH --ntasks=1</span>'
             '\n</span>make')
    cmds  = 'make<span class="w">  </span><span class="c1"># all</span>'
    cases = [('a script whose comment lines a rule shows again',
              hide + show, 'sh', job, 0),
             ('a script, and no rule that hides a comment', '', 'sh', job, 0),
             ('a block of commands, which is no script',
              hide + show, 'sh', cmds, 0),
             ('a script, and no rule that shows its lines again',
              hide, 'sh', job, 1),
             ('a script in a language the second rule does not name',
              hide.replace('-sh', '-bash') + show, 'bash', job, 1),
             ('a script whose lines are not beside its first',
              hide + show, 'sh', hll, 1)]
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp)
        (site / 'theme').mkdir()
        for what, css, lang, code, want in cases:
            (site / 'theme/site.css').write_text(css)
            (site / 'index.html').write_text(
                f'<div class="language-{lang} highlight"><pre><span></span>'
                f'<code>{code}\n</code></pre></div>')
            problems = []
            check_scripts(site, problems)
            if len(problems) != want:
                print(f'self-test failed: {what}: {len(problems)} problems, '
                      f'expected {want}: {problems}', file=sys.stderr)
                bad += 1
    if bad:
        return 1
    print(f'ok: self-test: {len(cases)} cases of a block that begins with '
          f'#!, each line the copy button would leave out caught.')
    return 0


class Headings(HTMLParser):
    '''each heading of a page by id: its text, and the text under it up
    to the next heading.'''

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.objs, self.cur, self.in_h, self.skip = {}, None, False, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if re.fullmatch(r'h[2-6]', tag):
            self.cur  = self.objs.setdefault(a.get('id') or '',
                                             {'head': '', 'body': ''})
            self.in_h = True
        if tag == 'a' and 'headerlink' in (a.get('class') or ''):
            self.skip += 1

    def handle_endtag(self, tag):
        if re.fullmatch(r'h[2-6]', tag):
            self.in_h = False
        if tag == 'a' and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if self.cur is not None and not self.skip:
            self.cur['head' if self.in_h else 'body'] += data


def api_modules():
    '''the modules docs/versioning.md sect. 2.2 counts by their __all__.'''
    text = (repo_root / 'docs/versioning.md').read_text()
    return re.findall(r'^- `([\w.]+)`: the names in its `__all__`', text, re.M)


def _named(path):
    '''the object a dotted heading id names, or None.'''
    parts = path.split('.')
    for i in range(len(parts), 0, -1):
        try:
            obj = importlib.import_module('.'.join(parts[:i]))
        except ImportError:
            continue
        try:
            for a in parts[i:]:
                obj = getattr(obj, a)
        except AttributeError:
            return None
        return obj
    return None


def _own_init(obj):
    '''a class constructed by an __init__ of the project's, not one
    inherited from python's own (an exception's message).'''
    return inspect.isclass(obj) and any(
        '__init__' in c.__dict__ for c in obj.__mro__
        if c.__module__ != 'builtins')


def check_api(site, problems):
    '''each public name of the modules api_modules() names has a heading
    with text under it on api/python/; a class or function may be shown
    under the module it is defined in. returns the count checked.'''
    page = site / 'api/python/index.html'
    if not page.is_file():
        problems.append('api: api/python/ is not on the site')
        return 0
    sys.path.insert(0, str(repo_root / 'python'))
    src  = page.read_text(errors='replace')
    h    = Headings()
    h.feed(src[src.find('<article'):src.find('</article>')])
    mods = api_modules()
    if not mods:
        problems.append('api: docs/versioning.md sect. 2.2 names no module '
                        'by its __all__')
    n = 0
    for name in mods:
        mod = importlib.import_module(name)
        for attr in mod.__all__:
            if attr.startswith('__'):
                continue
            n  += 1
            obj = getattr(mod, attr)
            ids = [f'{name}.{attr}']
            if inspect.isclass(obj) or inspect.isfunction(obj):
                ids += [k for k in h.objs if k.endswith('.' + attr)
                        and _named(k) is obj]
            ids = [k for k in ids if k in h.objs]
            if not ids:
                problems.append(f'api: {name}.{attr} has no heading on '
                                f'api/python/')
            elif not any(h.objs[k]['body'].strip() for k in ids):
                problems.append(f'api: {name}.{attr} has a heading on '
                                f'api/python/ and nothing under it')
            elif _own_init(obj) and \
                    not any('(' in h.objs[k]['head'] for k in ids):
                problems.append(f'api: the heading of {name}.{attr} on '
                                f'api/python/ shows no constructor')
    return n


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--site',     default='build-site/site')
    ap.add_argument('--manifest', default='build-site/pages.json')
    ap.add_argument('--build',    default=None,
                    help='a build directory, to hold the index to --describe')
    ap.add_argument('--untracked-ok', action='store_true',
                    help='accept a page whose source is not yet committed')
    ap.add_argument('--base',     default=None,
                    help='the path the site is served from, as /dev/ for '
                         'a version mike built; default the path of '
                         'mkdocs.yml\'s site_url')
    ap.add_argument('--self-test', action='store_true',
                    help='hold the link gate to cases it must fail')
    args = ap.parse_args()
    if args.self_test:
        return self_test() or self_test_scripts()

    site = (repo_root / args.site).resolve()
    if not (site / 'index.html').is_file():
        print(f'check_site: no site at {site}; run make site first',
              file=sys.stderr)
        return 2
    manifest = json.loads((repo_root / args.manifest).read_text())
    build    = (repo_root / args.build).resolve() if args.build else None

    problems = []
    base = args.base or site_url_path()
    if base is None:
        problems.append('mkdocs.yml sets no site_url, so 404.html is written '
                        'with addresses at the host root, outside the '
                        'version directory mike serves it from')
        base = '/'
    base = base if base.endswith('/') else base + '/'
    npages = check_pages(site, manifest, args.untracked_ok, problems)
    nlinks = check_links(site, problems, base)
    ntitle = check_titles(site, manifest, problems)
    nscr   = check_scripts(site, problems)
    tools, found, ndesc = check_index(site, build, problems)
    nform, why = check_formulas(site, problems)
    napi = check_api(site, problems)
    ncopy, nout, nread = check_copy(site, problems)
    if problems:
        for p in problems:
            print('FAIL ' + p, file=sys.stderr)
        print(f'check_site: {len(problems)} problem(s)', file=sys.stderr)
        return 1
    print(f'ok   {npages} pages, each from a file git tracks')
    print(f'ok   {nlinks} links and their fragments resolve, those of '
          f'404.html below {base}')
    print(f'ok   {ntitle} blocks marked as files show the file name as '
          f'their title')
    print(f'ok   {nscr} block(s) that begin with #!, each copied with every '
          f'line it shows')
    print(f'ok   {len(tools)} tools in the index; "crop" finds '
          f'{", ".join(found)}')
    print(f'ok   {check_names.count} program names the migration guide '
          f'claims each find their tool in the filter box; a name it does '
          f'not claim finds none and gets the line that links to the guide')
    eng = check_index.engine
    print(f'ok   tool-index.js run under {Path(eng).name} agrees with its '
          f'restatement' if eng else
          'skip tool-index.js not run: no javascript engine here '
          '(node or jsc); the restatement alone was checked')
    if build is not None:
        print(f'ok   {ndesc} index entries agree with their --describe')
    print(f'skip display formulas not measured: {why}' if why else
          f'ok   {nform} display formula measurements, each within its '
          f'column at {" and ".join(map(str, FORMULA_WIDTHS))} px')
    print(f'ok   {napi} public python names each have a heading with text '
          f'under it on api/python/')
    print(f'ok   {ncopy} shell blocks of commands: the copy button leaves '
          f'their {nout} comments out'
          + (f', and README.md says what zsh needs for its {nread} lines '
             f'with one' if nread else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
