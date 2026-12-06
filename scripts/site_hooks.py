# site_hooks: the mkdocs hooks that build the website from the repository.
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
site_hooks: the mkdocs hooks that build the website from the repository.

PLAN.md sect. 7.6. The site is `mkdocs build` over docs/, and these
hooks add only what docs/ cannot hold by itself, every piece of it
read from a tracked file:

- the brand: the project name, tagline, subtitle, hero, palette and logo
  come from meta/project.toml, so mkdocs.yml and the templates name
  none of them (sect. 7.6.4);
- pages kept outside docs/ (the contributor policies, the example
  READMEs), published at the site paths mkdocs.yml's extra.gb_pages
  names, and the figures the example flows draw
  (scripts/build_gallery.py), when a gallery has been built;
- the figures the tutorials draw (tests/docs/run_tutorials.py
  --figures), beside their pages, shown where a page marks one with
  `<!-- figure: NAME -->`; an example page's marker, which GitHub does
  not render either, shows the gallery's figure, and nothing when no
  gallery holds it, since the page already names and links it;
- the names the migration guide claims: the built copy of the
  synonym table the filter box of the Tools page reads (mkdocs.yml's
  extra.gb_synonyms) gains one entry for each row of the guide's table
  (extra.gb_names) that pairs a program name of the other package
  with a tool, so the box finds a tool by a name the guide claims and
  by no other, and no second tracked file repeats the names (issue
  #278);
- file names: a block a page marks with `<!-- file: NAME -->`, which
  the tutorial runner writes to NAME, carries NAME as its title on the
  site, so the reader sees which file to save it as (issue #274);
- links: a link from a page to a repository file that is not on the
  site is kept as its text, so the site never points at a page that
  does not exist or at a record kept off it;
- the address: a site_url that mike gave its version ends in a slash,
  so the 404 page of a version finds its search index;
- the stamp: the commit a page was built from, and whether ci verified
  that commit before building it (GB_SITE_VERIFIED);
- a manifest, page by page, of the tracked file each page came from,
  which scripts/check_site.py holds to `git ls-files`.
'''
import json
import os
import posixpath
import re
import subprocess
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

from mkdocs.exceptions import PluginError
from mkdocs.structure.files import File

repo_root = Path(__file__).resolve().parent.parent

LINK_RE  = re.compile(r'(!?)\[((?:[^\[\]]|\[[^\]]*\])*)\]\(([^)\s]+)(\s+"[^"]*")?\)')
CODE_RE  = re.compile(r'(`+)(?:(?!\1).)+?\1')
FENCE_RE = re.compile(r'^\s*(```|~~~)')
FIG_RE   = re.compile(r'^<!--\s*figure:\s*(.*?)\s*-->\s*$')
FILE_RE  = re.compile(r'^<!--\s*file:\s*(.*?)\s*-->\s*$')
OPEN_RE  = re.compile(r'^(`{3,})\s*([A-Za-z0-9_+-]*)\s*$')
URL_RE   = re.compile(r'^[a-z][a-z0-9+.-]*:', re.I)

## a row of the guide's table that pairs a name with a tool: the name
## as code in the first cell, a link to the tool's manual in the second
NAME_ROW = re.compile(r'^\|\s*`([a-z0-9_]+)`[^|]*\|\s*\[`[^`]+`\]'
                      r'\(\.\./tools/([a-z0-9_]+)\.md\)\s*\|\s*$')

## state shared between the events of one build
_state = {'extra': {}, 'gallery': None, 'figures': None, 'manifest': {}}


def _git(*args):
    p = subprocess.run(['git', *args], cwd=repo_root, capture_output=True,
                       text=True)
    return p.stdout.strip() if p.returncode == 0 else ''


def _stamp():
    '''the commit the build reads, and whether ci verified it.'''
    commit = _git('rev-parse', '--short=12', 'HEAD') or 'unknown'
    dirty  = bool(_git('status', '--porcelain', '--untracked-files=no'))
    return {'commit': commit, 'dirty': dirty,
            'verified': os.environ.get('GB_SITE_VERIFIED') == '1' and not dirty}


def on_config(config):
    with open(repo_root / 'meta/project.toml', 'rb') as fp:
        meta = tomllib.load(fp)
    brand = dict(meta['brand'])
    docs  = Path(config['docs_dir']).resolve()
    for key in ('hero', 'palette', 'logo'):
        path = (repo_root / brand[key]).resolve()
        brand[key + '_url'] = path.relative_to(docs).as_posix()
    ## mike adds the version to site_url with no trailing slash, and
    ## the theme resolves the search index of 404.html against it, so
    ## without one that page asks the host root for it (issue #276).
    ## the hooks run after the plugins, so this sees mike's address.
    url = config.get('site_url')
    if url and not url.endswith('/'):
        config['site_url'] = url + '/'
    config['site_name'] = meta['project']['name']
    config['theme']['logo']    = brand['logo_url']
    config['theme']['favicon'] = brand['logo_url']
    config['extra']['brand'] = brand
    config['extra']['stamp'] = _stamp()
    if brand['palette_url'] not in config['extra_css']:
        config['extra_css'].append(brand['palette_url'])
    _state['extra']    = config['extra']
    _state['manifest'] = {}
    gal = os.environ.get('GB_GALLERY') or config['extra'].get('gb_gallery')
    _state['gallery'] = (repo_root / gal) if gal else None
    fig = os.environ.get('GB_FIGURES') or config['extra'].get('gb_figures')
    _state['figures'] = (repo_root / fig) if fig else None
    return config


def _extra_pages(config):
    '''{repository path: site path} for every page kept outside docs/.'''
    pages = dict(config['extra'].get('gb_pages', {}))
    ex = config['extra'].get('gb_examples')
    if ex:
        pages[f'{ex}/README.md'] = 'examples/index.md'
        for readme in sorted((repo_root / ex).glob('*/README.md')):
            name = readme.parent.name
            pages[f'{ex}/{name}/README.md'] = f'examples/{name}/index.md'
    return pages


def on_files(files, config):
    pages = _extra_pages(config)
    for src, dest in pages.items():
        files.append(File.generated(config, dest,
                                    abs_src_path=str(repo_root / src)))
    ## the figures the example flows drew, beside their pages
    gal = _state['gallery']
    ex  = config['extra'].get('gb_examples')
    if gal and gal.is_dir() and ex:
        for png in sorted(gal.glob('*/*.png')):
            dest = f'examples/{png.parent.name}/{png.name}'
            files.append(File.generated(config, dest,
                                        abs_src_path=str(png)))
    ## the figures the tutorials drew, beside their pages
    fig = _state['figures']
    if fig and fig.is_dir():
        for png in sorted(fig.glob('*/*/*.png')):
            dest = png.relative_to(fig).as_posix()
            files.append(File.generated(config, dest,
                                        abs_src_path=str(png)))
    _state['pages'] = pages
    return files


def _repo_path(file):
    '''the tracked file a site file was made from, relative to the repo.'''
    src = Path(file.abs_src_path).resolve() if file.abs_src_path else None
    if src is None:
        return None
    try:
        return src.relative_to(repo_root).as_posix()
    except ValueError:
        return None


def _published(files, uri):
    '''a file of the site at uri that is built, not excluded.'''
    f = files.get_file_from_path(uri)
    return f is not None and not f.inclusion.is_excluded()


def _site_target(repo_target, files, pages):
    '''the site path a repository path is published at, or None.'''
    cands = [repo_target]
    if (repo_root / repo_target).is_dir():
        cands = [f'{repo_target}/README.md', f'{repo_target}/index.md']
    for cand in cands:
        if cand in pages:
            return pages[cand]
        if cand.startswith('docs/') and _published(files, cand[5:]):
            return cand[5:]
        if cand.startswith('examples/') and cand.endswith('.png'):
            parts = cand.split('/')
            dest = f'examples/{parts[1]}/{parts[-1]}'
            if _published(files, dest):
                return dest
    return None


def _rewrite(line, page_src, page_repo, files, pages):
    spans = [m.span() for m in CODE_RE.finditer(line)]

    def in_code(i):
        return any(a < i < b for a, b in spans)

    def sub(m):
        if in_code(m.start()):
            return m.group(0)
        bang, text, target, title = m.groups()
        if URL_RE.match(target) or target.startswith('#'):
            return m.group(0)
        path, _, anchor = target.partition('#')
        repo_target = posixpath.normpath(
            posixpath.join(posixpath.dirname(page_repo), path))
        dest = _site_target(repo_target, files, pages)
        if dest is None:
            ## a link to nothing at all is left for the strict build to
            ## refuse; only a real file kept off the site becomes text.
            ## a figure is the exception: the flow draws it, so it is
            ## absent until a gallery is built.
            ex     = _state['extra'].get('gb_examples')
            figure = bool(ex) and repo_target.startswith(f'{ex}/') \
                and repo_target.endswith('.png')
            if not figure and not (repo_root / repo_target).exists():
                return m.group(0)
            if bang:
                return f'*(figure: {text}; the flow draws it when run)*'
            return text
        rel = posixpath.relpath(dest, posixpath.dirname(page_src) or '.')
        rel = rel + (f'#{anchor}' if anchor else '')
        return f'{bang}[{text}]({rel}{title or ""})'

    return LINK_RE.sub(sub, line)


def _figure(name, page_src, page_repo, files, pages):
    '''the image a page marks with <!-- figure: NAME -->: on an example
    page the gallery's figure, or nothing without a gallery; elsewhere
    the tutorial's, or a note when the tutorials have not been run for
    this build.'''
    base = posixpath.basename(name)
    ex   = _state['extra'].get('gb_examples')
    if ex and page_repo.startswith(f'{ex}/'):
        repo_target = posixpath.normpath(
            posixpath.join(posixpath.dirname(page_repo), name))
        if _site_target(repo_target, files, pages) is None:
            return ''
        return _rewrite(f'![{base}]({name})', page_src, page_repo, files,
                        pages)
    stem = posixpath.splitext(posixpath.basename(page_src))[0]
    dest = posixpath.join(posixpath.dirname(page_src), stem, base)
    if _published(files, dest):
        return f'![{base}, as the tutorial draws it]({stem}/{base})'
    return f'*(figure: {base}; drawn when the tutorial is run)*'


def on_page_markdown(markdown, page, config, files):
    page_repo = _repo_path(page.file)
    _state['manifest'][page.file.dest_uri] = page_repo
    if page_repo is None:
        return markdown
    pages = _state.get('pages', {})
    out, fenced, title = [], False, None
    for line in markdown.split('\n'):
        name, title = title, None
        if FENCE_RE.match(line):
            fenced = not fenced
            opening = OPEN_RE.match(line) if fenced and name else None
            if opening:
                ticks, lang = opening.groups()
                line = f'{ticks}{lang or "text"} title="{name}"'
            out.append(line)
            continue
        mark = None if fenced else FILE_RE.match(line)
        if mark:
            title = mark.group(1)
            out.append(line)
            continue
        fig = None if fenced else FIG_RE.match(line)
        if fig:
            out.append(_figure(fig.group(1), page.file.src_uri, page_repo,
                               files, pages))
            continue
        out.append(line if fenced else
                   _rewrite(line, page.file.src_uri, page_repo, files, pages))
    return '\n'.join(out)


def _claimed(text):
    '''{a program name of the other package: the tool the guide claims
    as its counterpart}, one for each such row of the guide's table.'''
    return {m.group(1): m.group(2)
            for m in map(NAME_ROW.match, text.split('\n')) if m}


def _add_claimed(config):
    '''the names the guide claims, added to the built synonym table.
    a site whose mkdocs.yml names no guide or no table is left as it
    is.'''
    page = config['extra'].get('gb_names')
    syns = config['extra'].get('gb_synonyms')
    if not page or not syns:
        return
    table = Path(config['site_dir']) / syns
    guide = Path(config['docs_dir']) / page
    for path, key in ((guide, 'gb_names'), (table, 'gb_synonyms')):
        if not path.is_file():
            raise PluginError(f'site_hooks: no file {path}, which '
                              f'mkdocs.yml names as extra.{key}')
    pairs = _claimed(guide.read_text())
    if not pairs:
        raise PluginError(f'site_hooks: no row of {page} pairs a program '
                          f'name with a tool, so the filter box of the '
                          f'Tools page would find no tool by one; a row '
                          f'reads | `name` | [`tool`](../tools/tool.md) |')
    syn = json.loads(table.read_text())
    for name, tool in sorted(pairs.items()):
        if tool not in syn.setdefault(name, []):
            syn[name].append(tool)
    table.write_text(json.dumps(syn, indent=1) + '\n')


def on_post_build(config):
    _add_claimed(config)
    path = config['extra'].get('gb_manifest')
    if not path:
        return
    path = repo_root / path
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {'stamp': config['extra']['stamp'], 'pages': _state['manifest']}
    path.write_text(json.dumps(doc, indent=1, sort_keys=True) + '\n')
