#!/usr/bin/env python3
# build_manual: the manual as one searchable pdf, toc and index included.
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
build_manual: the manual as one searchable pdf, toc and index included.

docs/design/pet-peeves.md item 21. The guides, the generated tool
pages, the universal options, and the format specs are assembled
into one document and rendered through pandoc and pdflatex with a
table of contents, internal hyperlinks, and an index of every tool
and every parameter. Nothing is authored twice: the tool pages come
from scripts/codegen.py, so the manual is exactly as current as the
tool.toml files, and the build is stamped with the commit it came
from (SOURCE_DATE_EPOCH is the commit time, so the same tree gives
the same pdf).

    scripts/build_manual.py                   build build-make/gabbro-manual.pdf
    scripts/build_manual.py -o some/out.pdf   build elsewhere
    scripts/build_manual.py --keep-tmp        leave the .tex and logs behind

Requires pandoc and a latex with pdflatex and makeindex.
'''
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

with open(repo_root / 'meta/project.toml', 'rb') as _fp:
    _meta = tomllib.load(_fp)

name     = _meta['project']['name']
prefix   = _meta['project']['cli_prefix']
subtitle = _meta['brand']['subtitle']

guides = ['docs/getting-started.md', 'docs/m8r-differences.md']
specs  = ['docs/specs/rsf-v1.md', 'docs/specs/segy-v1.md',
          'docs/specs/gabbro-tool-1.md', 'docs/specs/gabbro-prov-1.md']


def map_outside_fences(text, func):
    '''
    Apply func to each line that is not inside a fenced code block.

    Args:
        text (str): markdown source
        func (callable): str -> str, applied line by line

    Returns:
        str: the transformed markdown.
    '''
    out   = []
    fence = False
    for line in text.splitlines():
        if re.match(r'^(```|~~~)', line):
            fence = not fence
            out.append(line)
        else:
            out.append(line if fence else func(line))
    return '\n'.join(out) + '\n'


def strip_html_comments(text):
    return re.sub(r'<!--.*?-->\n?', '', text, flags=re.S)


def demote(text):
    return map_outside_fences(
        text, lambda ln: re.sub(r'^(#{1,5} )', r'#\1', ln))


def index_entry(term, sub=None):
    '''
    A raw-latex \\index command, term shown in typewriter type.

    Args:
        term (str): the indexed term as it appears in the docs
        sub  (str): optional subentry, same treatment

    Returns:
        str: the \\index command, sort key free of markup.
    '''
    def one(t):
        return '%s@\\texttt{%s}' % (t, t.replace('_', r'\_'))
    ent = one(term) if sub is None else one(term) + '!' + one(sub)
    return '\\index{%s}' % ent


def tool_page(path):
    '''
    One generated tool page, demoted to section level and indexed.

    Args:
        path (Path): docs/tools/<tool>.md

    Returns:
        str: the section markdown with \\index commands injected.
    '''
    tool = prefix + path.stem
    text = strip_html_comments(path.read_text())
    ## the closing universal-options line repeats on every page; the
    ## chapter states it once instead
    text = re.sub(r'(?m)^Every tool also takes the universal.*\n(.*\n)?\Z',
                  '', text)
    pars = sorted(set(re.findall(r'(?m)^\| `(\w+)=` \|', text)))
    text = demote(text)
    idx  = [index_entry(tool)] + [index_entry(p + '=', tool) for p in pars]
    text = re.sub(r'(?m)^(## %s)$' % tool,
                  lambda m: m.group(1) + '\n\n' + ' '.join(idx),
                  text, count=1)
    return text


def universal_section():
    '''
    Returns:
        str: the universal options as one section, from the same
        toml the binaries are generated from.
    '''
    with open(repo_root / 'src/cli/universal.toml', 'rb') as fp:
        uni = tomllib.load(fp)
    rows = []
    for p in uni['param']:
        term = p['name'] + '='
        rows.append('| `%s` | %s | %s | %s |'
                    % (term, p['type'], p.get('default', ''), p['doc']))
    idx = ' '.join(index_entry(p['name'] + '=', 'universal options')
                   for p in uni['param'])
    return ('## Universal options\n\n' + idx + '\n\n'
            'Every tool accepts these in addition to its own '
            'parameters; `--describe` reports them in this order, and '
            '`%shelp` on any tool lists them.\n\n'
            '| option | type | default | meaning |\n|---|---|---|---|\n'
            % '--') + '\n'.join(rows) + '\n'


def git_stamp():
    def run(*args):
        return subprocess.run(['git', '-C', str(repo_root)] + list(args),
                              capture_output=True, text=True).stdout.strip()
    commit = run('rev-parse', '--short', 'HEAD')
    cdate  = run('log', '-1', '--format=%cs')
    epoch  = run('log', '-1', '--format=%ct')
    if run('status', '--porcelain', '--untracked-files=no'):
        commit += '+edits'
    return commit, cdate, epoch


def assemble():
    '''
    Returns:
        str: the whole manual as one pandoc-markdown document.
    '''
    commit, cdate, _ = git_stamp()

    ## overview chapter from the readme, retitled
    readme = strip_html_comments((repo_root / 'README.md').read_text())
    readme = re.sub(r'(?m)^# %s$' % name, '# Overview', readme, count=1)
    about  = ('\nThis manual is generated by `scripts/build_manual.py` '
              'from the repository at commit `%s` (%s): the guides in '
              '`docs/`, the tool pages codegen writes from the '
              '`tool.toml` files, the universal options from '
              '`src/cli/universal.toml`, and the format specifications '
              'in `docs/specs/`. It ends with an index of every tool '
              'and every parameter.\n' % (commit, cdate))
    parts  = [readme + about]

    parts += [(repo_root / g).read_text() for g in guides]

    ## the tool reference: list, universal options, then every page
    index_md = strip_html_comments(
        (repo_root / 'docs/tools/index.md').read_text())
    index_md = map_outside_fences(
        index_md, lambda ln: re.sub(r'\]\((\w+)\.md\)', r'](#%s\1)' % prefix,
                                    ln))
    pages = sorted((repo_root / 'docs/tools').glob('*.md'))
    pages = [p for p in pages if p.stem != 'index']
    parts += [index_md, universal_section()]
    parts += [tool_page(p) for p in pages]

    parts += ['# Specifications\n\nThe formats and schemas, normative '
              'where they say so. Each lives in `docs/specs/`.\n']
    parts += [demote((repo_root / s).read_text()) for s in specs]

    return '\n\n'.join(parts)


header_tex = r'''
\usepackage{makeidx}
\makeindex
\setcounter{secnumdepth}{1}
'''

after_tex = r'''
\cleardoublepage
\phantomsection
\addcontentsline{toc}{chapter}{Index}
\printindex
'''


def build(out, keep_tmp=False):
    commit, cdate, epoch = git_stamp()
    tmp = Path(tempfile.mkdtemp(prefix='%s-manual-' % name))
    (tmp / 'manual.md').write_text(assemble())
    (tmp / 'header.tex').write_text(header_tex)
    (tmp / 'after.tex').write_text(after_tex)

    def run(cmd):
        r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True,
                           env={'PATH': subprocess.os.environ['PATH'],
                                'HOME': subprocess.os.environ.get('HOME', ''),
                                'SOURCE_DATE_EPOCH': epoch})
        if r.returncode != 0:
            sys.stderr.write(r.stdout[-3000:] + r.stderr[-3000:])
            sys.exit('failed: %s (intermediates in %s)' % (cmd[0], tmp))

    run(['pandoc', '-s', '-f', 'markdown-raw_html', '-t', 'latex',
         '--toc', '--toc-depth=2',
         '--metadata', 'title=The %s manual' % name,
         '--metadata', 'subtitle=%s' % subtitle,
         '--metadata', 'author=The %s authors' % name,
         '--metadata', 'date=commit %s, %s' % (commit, cdate),
         '-V', 'documentclass=report',
         '-V', 'geometry:margin=1in',
         '-V', 'colorlinks=true',
         '-V', 'monofontoptions=scaled=0.85',
         '--include-in-header', 'header.tex',
         '--include-after-body', 'after.tex',
         '-o', 'manual.tex', 'manual.md'])
    latex = ['pdflatex', '-interaction=nonstopmode', '-halt-on-error',
             'manual.tex']
    run(latex)
    run(['makeindex', 'manual.idx'])
    run(latex)
    run(latex)

    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(tmp / 'manual.pdf', out)
    if keep_tmp:
        print('intermediates kept in %s' % tmp)
    else:
        shutil.rmtree(tmp)
    print('wrote %s (commit %s, %s)' % (out, commit, cdate))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    ap.add_argument('-o', '--out', type=Path,
                    default=repo_root / 'build-make' / 'gabbro-manual.pdf',
                    help='output pdf path')
    ap.add_argument('--keep-tmp', action='store_true',
                    help='leave the .tex, .idx, and logs behind')
    args = ap.parse_args()
    build(args.out, keep_tmp=args.keep_tmp)


if __name__ == '__main__':
    main()
