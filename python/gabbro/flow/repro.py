# gb repro: rerun a flow in a scratch tree and hold it to its sidecars.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
gb repro: rerun a flow in a scratch tree and hold it to its sidecars.

PLAN.md sect. 6.6 and 6.7, ADR 0021. The sidecars a run leaves beside
its outputs (docs/specs/gabbro-prov-1.md) are the lock: every tool by
id and digest, every parameter, every input by path and digest, the
digest of every output. gb repro reruns the flow and compares.

The rerun never happens in place. A shadow tree is built in a fresh
scratch directory: every entry of the flow directory is linked into
it except the work directory, the flow's outputs and the files that
belong to them (a binary beside a header, a sidecar), and a directory
holding an output is made real and mirrored the same way one level
down. A file a task parameter names (a side output such as
offgather foldout=, or a table an action reads) is copied rather
than linked, so a write to it lands in the copy and a read finds the
same bytes. The flow is loaded again there with a work directory of
its own, every output is checked to land inside the scratch tree,
and gb run's own local path runs it; raw inputs, the flow file and
the modules it imports are read through the links. The engine never
writes under the flow directory during a repro. Every file there is
listed by size, time and inode before the rerun and after it, and by
its content as well while cache.settled() does not yet trust its
time (a filesystem that keeps whole seconds gives every write in one
second that second's time, issue #221); a copy the rerun may write
is given a time settled() trusts.

Per target the recorded sidecar and the fresh one are compared:
reproduced when the output digests agree, differs otherwise, naming
the half that moved and the key part that drifted, or, when nothing
drifted, the sentence that matters most: same key, different bytes,
the computation is nondeterministic or reads something its key does
not hold. not recorded when there is no
sidecar to hold the rerun to. Stdlib only (ADR 0008).
'''
import argparse
import contextlib
import importlib.machinery
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

from .. import datapath
from . import keys
from ..header import MAX_DIM, decode, parse_header
from .cache import (CHUNK, HDR_MAX, SEPARATOR, SETTLE_NS, Cache, digester,
                    rsf_binary, settled)
from .graph import normpath
from .proc import output_files

PKG       = __name__.split('.')[0]           # our own package, never purged
IN_LINE   = re.compile(r'^[ \t]*in[ \t]*=')  # a header's in= binding line
VERDICT_W = len('not recorded')
SITE_DIRS = {'site-packages', 'dist-packages'}

PART_TEXT = {'header and binary': 'the header and the binary differ',
             'header':            'the header differs',
             'binary':            'the binary differs',
             'file':              'the file differs',
             'packed':            'the packed file differs',
             'layout':            'the layout differs (split in one, '
                                  'packed in the other)'}


class Refusal(Exception):
    '''a rerun that could not be kept inside the scratch tree, or
    cannot be made at all: one sentence, exit 2, nothing run.'''


## ---- paths --------------------------------------------------------------

def _inside(path, root):
    '''whether path is root or lies under it, both as given.'''
    path, root = str(path), str(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def _rel(path, here):
    '''a path relative to the flow directory, lexically, or None when
    it is the directory itself or lies outside it.'''
    p = os.path.normpath(os.path.join(here, str(path)))
    if p == str(here) or not _inside(p, here):
        return None
    return os.path.relpath(p, here)


def _chosen(flow, targets):
    '''the task names the targets name, in plan order; every task
    when none are given.'''
    order = flow._toposort()
    if not targets:
        return [t.name for t in order]
    names = set()
    for want in targets:
        if want in flow.by_name:
            names.add(want)
        elif normpath(want) in flow.by_out:
            names.add(flow.by_out[normpath(want)].name)
        else:
            raise Refusal(f'no task or output named {want!r}')
    return [t.name for t in order if t.name in names]


def _upstream(flow, names):
    '''the names plus every task they read from, transitively.'''
    closure, stack = set(), list(names)
    while stack:
        name = stack.pop()
        if name in closure:
            continue
        closure.add(name)
        for inp in flow.by_name[name].inputs:
            prod = flow.producer(inp)
            if prod is not None:
                stack.append(prod.name)
    return closure


def _escapes(tasks):
    '''refuse, before anything exists, an output that is not a path
    below the flow directory: an absolute path (one built from
    __file__ is), or one climbing out with ..'''
    for t in tasks:
        out = t.output
        if (os.path.isabs(out) or out == os.pardir
                or out.startswith(os.pardir + os.sep)):
            raise Refusal(f'task {t.name} writes {out}, which is not a path '
                          f'below the flow directory, so its rerun could '
                          f'not be kept inside a scratch tree; gb repro '
                          f'refuses the whole rerun and has written nothing')


def _strings(value):
    '''every string inside a parameter value, containers walked.'''
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for v in value:
            yield from _strings(v)


def _named(tasks):
    '''(task, param, string) for every string a task's parameters hold,
    a pipeline's stage by stage: the paths a tool or an action may read
    or write without declaring them.'''
    for t in tasks:
        for _, params in list(t.pipeline or []) + [(t.tool, t.params)]:
            for k, v in (params or {}).items():
                for text in _strings(v):
                    if text and '\0' not in text:
                        yield t, k, text


def _pinned(tasks, here):
    '''refuse, before anything exists, a parameter naming a path inside
    the flow directory absolutely: the rerun would read or write the
    original there, which neither a link nor a copy can prevent.'''
    for t, k, text in _named(tasks):
        if not os.path.isabs(text):
            continue
        if (_inside(os.path.normpath(text), here)
                or _inside(os.path.realpath(text), here)):
            raise Refusal(f'task {t.name} names {text} in {k}=, a path '
                          f'inside the flow directory given absolutely, '
                          f'so its rerun would read or write the original '
                          f'there; gb repro refuses the whole rerun and has '
                          f'written nothing')


def _climbs(text):
    '''whether a relative path climbs out of the directory it is
    relative to.'''
    if os.path.isabs(text):
        return False
    n = os.path.normpath(text)
    return n == os.pardir or n.startswith(os.pardir + os.sep)


def _climbing(tasks):
    '''refuse, before anything exists, a raw input or a parameter path
    that climbs out of the flow directory with ..: from the scratch
    tree, a directory deeper, it would name another file, and the
    rerun would differ, or fail, for a reason that is not the flow's.
    an absolute path outside names the same file from both, and an
    input another task writes is checked as that task's output.'''
    for t in tasks:
        for inp in t.inputs:
            if _climbs(inp):
                raise Refusal(f'task {t.name} reads {inp}, which climbs out '
                              f'of the flow directory, so from the scratch '
                              f'tree it would name another file; gb repro '
                              f'refuses the whole rerun and has written '
                              f'nothing')
    for t, k, text in _named(tasks):
        if _climbs(text):
            raise Refusal(f'task {t.name} names {text} in {k}=, a path '
                          f'climbing out of the flow directory, so from the '
                          f'scratch tree it would name another file; gb '
                          f'repro refuses the whole rerun and has written '
                          f'nothing')


def _scratch(into, workdir):
    '''(root, made): the scratch tree's directory, --into or a fresh
    repro-<time> under the work directory, and whether it was made
    here (a made one is removed whole, a given empty one emptied).'''
    ## the physical path, as os.getcwd() reports it once the rerun
    ## is in there: a module's __file__ and the cwd then agree inside
    ## the tree as they do in the flow directory (macOS's /var and
    ## any linked parent would otherwise part them).
    if into is not None:
        given = Path(os.path.abspath(into))
        if given.is_symlink() or (given.exists() and not given.is_dir()):
            raise Refusal(f'--into {into} is not a directory')
        root = Path(os.path.realpath(given))
        if root.exists():
            if any(root.iterdir()):
                raise Refusal(f'--into {into} is not empty; gb repro '
                              f'builds its scratch tree only in an absent '
                              f'or empty directory')
            return root, False
        root.mkdir(parents=True)
        return root, True
    base  = Path(os.path.realpath(workdir))
    base.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for n in range(1, 100):
        root = base / (f'repro-{stamp}' if n == 1 else f'repro-{stamp}-{n}')
        try:
            root.mkdir()
        except FileExistsError:
            continue
        return root, True
    raise Refusal(f'no fresh repro-{stamp} directory could be made under '
                  f'{base}; name one with --into')


def _skipped(flow, tasks, here, extra):
    '''(skip, side, real): the flow-relative paths the shadow tree
    leaves out, every output and the files that belong to it plus
    extra (the work directory, the scratch tree); the paths the
    rerun's parameters name, less those, which are copied (a split
    header with its binary when that lies here too); and the
    directories on the way to any of them, which are made real rather
    than linked, so a write below one lands in the scratch tree.'''
    skip = set()
    for t in flow.tasks:
        for p in output_files(os.path.join(here, t.output)):
            r = _rel(p, here)
            if r is not None:
                skip.add(r)
    for p in extra:
        r = _rel(p, here)
        if r is not None:
            skip.add(r)
    named = {_rel(text, here) for _, _, text in _named(tasks)}
    side  = set()
    for r in sorted(named - skip - {None}):
        side.add(r)
        b  = rsf_binary(os.path.join(here, r))
        rb = None if b is None else _rel(b, here)
        if rb is not None and rb not in skip:
            side.add(rb)
    real = set()
    for r in skip | side:
        parts = Path(r).parts
        for i in range(1, len(parts)):
            real.add(os.path.join(*parts[:i]))
    return skip, side, real


def _unshared(path):
    '''give a file or directory the scratch tree made in place of a
    side output a time two whole seconds behind the clock, which
    cache.settled() trusts, when it does not trust the time the copy
    has. a copy keeps its original's time, and a filesystem that keeps
    whole seconds gives a write in that second the same time, so a
    side output the rerun wrote, its own bytes again included, would
    read as untouched (issue #221). a time settled() already trusts is
    kept.'''
    now = time.time_ns()
    st  = os.stat(path)
    if not settled(st.st_mtime_ns, now):
        back = now // 10**9 * 10**9 - SETTLE_NS
        os.utime(path, ns=(st.st_atime_ns, back))


def _shadow(src, dst, rel, skip, side, real, stop):
    '''mirror src into dst by links, lndir style: an entry in skip is
    left out, a file in side is copied (a directory in side is made
    real), one in real is made a real directory and mirrored in turn,
    anything else is one link to the original. what side makes is
    given a time the rerun's writes cannot share (_unshared). stop
    holds the real paths never mirrored whatever they are called
    here.'''
    with os.scandir(src) as it:
        entries = sorted(it, key=lambda e: e.name)
    for e in entries:
        r = os.path.join(rel, e.name) if rel else e.name
        if r in skip or os.path.realpath(e.path) in stop:
            continue
        dest = os.path.join(dst, e.name)
        if (r in real or r in side) and e.is_dir():
            os.mkdir(dest)
            _shadow(e.path, dest, r, skip, side, real, stop)
            if r in side:
                _unshared(dest)
        elif r in side:
            if e.is_file():
                shutil.copy2(e.path, dest)
                _unshared(dest)
        else:
            os.symlink(e.path, dest)


def _states(root, paths):
    '''each path under root by lstat, None where absent: what the
    rerun is seen to have written, by difference.'''
    out = {}
    for r in paths:
        try:
            st = os.lstat(os.path.join(root, r))
        except OSError:
            out[r] = None
            continue
        out[r] = (st.st_size, st.st_mtime_ns, st.st_ino)
    return out


def _own_streams():
    '''(device, inode) of this process's stdout and stderr where they
    are regular files: a report redirected into the flow directory is
    gb repro's own output, not a write of the rerun.'''
    own = set()
    for fd in (1, 2):
        try:
            st = os.fstat(fd)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            own.add((st.st_dev, st.st_ino))
    return own


def _content(path, st):
    '''what the census holds of a file beyond its lstat: a digest of a
    regular file's bytes, read in chunks, or a link's target; None for
    anything else and for what cannot be read.'''
    try:
        if stat.S_ISLNK(st.st_mode):
            return os.readlink(path)
        if stat.S_ISREG(st.st_mode):
            h = digester()
            with open(path, 'rb') as f:
                for chunk in iter(lambda: f.read(CHUNK), b''):
                    h.update(chunk)
            return h.hexdigest()
    except OSError:
        pass
    return None


def _census(here, fence, own=frozenset(), read=None):
    '''every file and link under the flow directory by lstat (size,
    mtime, inode), leaving out the directories in fence and the files
    in own: what the rerun must leave exactly as it found it. one whose
    time cache.settled() does not yet trust is held by its content
    too (_content); given read, the paths in it are held
    so instead, the ones the census before the rerun held. a
    filesystem that keeps whole seconds gives a write in a file's
    second that second's time, so such a write is told by what it
    wrote (issue #221). a write that leaves the bytes as they were
    leaves the file as it was, and no census can tell it.'''
    now  = time.time_ns()
    seen = {}
    for d, dirs, files in os.walk(here):
        keep = []
        for x in dirs:
            p = os.path.join(d, x)
            if os.path.islink(p):
                files.append(x)
            elif os.path.realpath(p) not in fence:
                keep.append(x)
        dirs[:] = keep
        for x in files:
            p = os.path.join(d, x)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if (st.st_dev, st.st_ino) in own:
                continue
            held    = (p in read if read is not None
                       else not settled(st.st_mtime_ns, now))
            seen[p] = (st.st_size, st.st_mtime_ns, st.st_ino,
                       _content(p, st) if held else None)
    return seen


def _rebased(entries, here, root):
    '''sys.path with the flow directory's entries moved into the
    scratch tree, so the flow's own modules import through its links.'''
    out = []
    for p in entries:
        if p and os.path.isabs(p) and _inside(p, here):
            q = os.path.normpath(os.path.join(root, os.path.relpath(p, here)))
            out.append(q if os.path.exists(q) else p)
        else:
            out.append(p)
    return out


def _purge(tree):
    '''forget the pure python modules of the flow's own tree, so the
    load in the scratch tree imports them afresh through its links.
    our package, extension modules, and anything installed (a venv's
    site-packages) are the environment and stay.'''
    for name, mod in list(sys.modules.items()):
        f      = getattr(mod, '__file__', None)
        loader = getattr(mod, '__loader__', None)
        if (name.split('.')[0] == PKG or not f or not isinstance(
                loader, importlib.machinery.SourceFileLoader)):
            continue
        fp = Path(f).resolve()
        if SITE_DIRS & set(fp.parts):
            continue
        if fp.parent == tree or tree in fp.parents:
            del sys.modules[name]


## ---- the scratch flow ---------------------------------------------------

def _same_graph(here_flow, there_flow):
    '''the flow declares the same tasks, outputs, and inputs in the
    scratch tree as here, or its build reads the files it writes (a
    glob that matched one of its own outputs, say) and it cannot be
    rerun apart from them.'''
    def shape(f):
        return {t.name: (t.output, tuple(t.inputs)) for t in f.tasks}
    a, b = shape(here_flow), shape(there_flow)
    if a == b:
        return
    what = ''
    for n in sorted(set(a) | set(b)):
        if a.get(n) == b.get(n):
            continue
        if n not in b:
            what = f'task {n} is missing there'
        elif n not in a:
            what = f'task {n} appears only there'
        elif a[n][0] != b[n][0]:
            what = f'task {n} writes {b[n][0]} there and {a[n][0]} here'
        else:
            what = (f'task {n} reads {", ".join(b[n][1]) or "nothing"} '
                    f'there and {", ".join(a[n][1]) or "nothing"} here')
        break
    raise Refusal(f'the flow declares another graph in the scratch tree '
                  f'than here ({what}); its build depends on files it '
                  f'writes, so it cannot be rerun apart from them')


def _prune(flow, keep):
    '''the flow cut to the tasks named in keep, an upstream-closed set,
    so the rerun runs only what the targets need.'''
    flow.tasks   = [t for t in flow.tasks if t.name in keep]
    flow.by_name = {n: t for n, t in flow.by_name.items() if n in keep}
    flow.by_out  = {o: t for o, t in flow.by_out.items() if t.name in keep}
    flow._side   = None


def _contained(flow, root):
    '''every output of the scratch flow resolves inside the scratch
    tree and is not a link, or the whole rerun is refused.'''
    real = os.path.realpath(root)
    for t in flow.tasks:
        p = os.path.join(root, t.output)
        if os.path.islink(p):
            raise Refusal(f'task {t.name} would write {t.output} through a '
                          f'link in the scratch tree, which reaches the '
                          f'original; gb repro refuses the whole rerun and '
                          f'has written nothing')
        where = os.path.realpath(p)
        if where == real or not _inside(where, real):
            raise Refusal(f'task {t.name} would write {t.output} at {where}, '
                          f'outside the scratch tree {root}; gb repro '
                          f'refuses the whole rerun and has written nothing')


def _mirrored(root):
    '''the real files of the scratch tree, never through a link.'''
    for d, _, files in os.walk(root):
        for x in files:
            p = os.path.join(d, x)
            if not os.path.islink(p):
                yield p


def _clear(root, made):
    '''remove the scratch tree, and the binaries its split-layout files
    (outputs and side outputs alike) put in the GB_DATAPATH mirror of
    the scratch tree, which nothing else writes. a copied header whose
    binary is the original's mirrors the flow directory, not the
    scratch tree, and its binary stays; nothing reached through a
    link is ever removed. the mirror directories a removed binary
    leaves empty go with it, the scratch tree's and the ones above it
    (the work directory's mirror, say), up to the mirror root and never
    it: only those on the binary's way up, and only while empty.'''
    mroot = datapath.root()
    real  = os.path.realpath(root)
    for p in (list(_mirrored(root)) if mroot is not None else ()):
        side = rsf_binary(p)
        if side is None or _inside(os.path.realpath(side), real):
            continue
        try:
            hdr = datapath.invert(side, mroot)
        except ValueError:
            continue
        if not _inside(hdr, real):
            continue
        Path(side).unlink(missing_ok=True)
        top = Path(os.path.realpath(mroot))
        d   = Path(os.path.realpath(Path(side).parent))
        while d != top and top in d.parents:
            try:
                d.rmdir()
            except OSError:
                break
            d = d.parent
    if made:
        shutil.rmtree(root)
        return
    for e in root.iterdir():
        if e.is_dir() and not e.is_symlink():
            shutil.rmtree(e)
        else:
            e.unlink()


## ---- the comparison -----------------------------------------------------

def _sidecar(output, shown):
    '''(record, why): an output's sidecar as a dict, or None and why
    there is none.'''
    side = f'{output}.prov.json'
    try:
        text = Path(side).read_text()
    except FileNotFoundError:
        return None, f'no sidecar at {shown}.prov.json'
    except OSError as exc:
        return None, f'its sidecar cannot be read ({exc.strerror})'
    try:
        rec = json.loads(text)
    except ValueError:
        return None, f'its sidecar {shown}.prov.json is not json'
    if not isinstance(rec, dict) or not isinstance(rec.get('output_hash'),
                                                   str):
        return None, f'its sidecar {shown}.prov.json records no output_hash'
    return rec, None


def _halves(digest):
    return str(digest).split('+')


def _part(a, b, here_hdr=None, there_hdr=None):
    '''which half of an output moved, by the + split of its digest. a
    split output's headers are compared with their in= lines struck
    (_same_but_in), since the scratch tree's binary sits at another
    path whatever the bytes: a header that differs in nothing else has
    not moved, and the report names the binary alone.'''
    ha, hb = _halves(a), _halves(b)
    if len(ha) == 2 and len(hb) == 2:
        head = ha[0] != hb[0] and not (
            here_hdr and _same_but_in(ha[0], hb[0], here_hdr, there_hdr))
        if head and ha[1] != hb[1]:
            return 'header and binary'
        return 'header' if head else 'binary'
    if len(ha) == 1 and len(hb) == 1:
        return 'file'
    return 'layout'


def _packed(path):
    '''whether a single-file output is a packed rsf file, a header
    with its binary inline, rather than a picture or a text file.'''
    try:
        with open(path, 'rb') as f:
            head = f.read(HDR_MAX + len(SEPARATOR))
    except OSError:
        return False
    text = head.split(SEPARATOR, 1)[0]
    if SEPARATOR not in head or b'\x00' in text:
        return False
    return any(f'n{i}' in parse_header(decode(text))
               for i in range(1, MAX_DIM + 1))


def _file_digest(path):
    h = digester()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def _no_in(lines):
    return [ln for ln in lines if not IN_LINE.match(ln)]


def _same_but_in(want_a, want_b, here_hdr, there_hdr):
    '''whether two split headers, each still hashing to what its record
    says, agree line for line once in= is struck from each.'''
    try:
        if (_file_digest(here_hdr) != want_a
                or _file_digest(there_hdr) != want_b):
            return False
        a = Path(here_hdr).read_text().splitlines()
        b = Path(there_hdr).read_text().splitlines()
    except (OSError, UnicodeDecodeError):
        return False
    return _no_in(a) == _no_in(b)


def _only_in_line(rec, new, here_hdr, there_hdr):
    '''whether two split-layout outputs differ in nothing but the in=
    line of their headers: the binaries agree by digest, and the
    headers agree once in= is struck (_same_but_in).'''
    ha, hb = _halves(rec), _halves(new)
    if len(ha) != 2 or len(hb) != 2 or ha[1] != hb[1]:
        return False
    return _same_but_in(ha[0], hb[0], here_hdr, there_hdr)


def _one_tool(label, name, a, b):
    '''a tool's identity, recorded against now: its id, then its
    digest (a build hash, a binary's, or an action's code identity).'''
    pre  = f'{label}: ' if label else ''
    hsh  = str(b.get('tool_hash') or a.get('tool_hash') or '')
    if hsh.startswith('py-'):
        what = "the action's code"
    elif hsh.startswith('build-'):
        what = f'the {name} build (its source, compiler or flags)'
    else:
        what = f'the {name} binary'
    if a.get('tool_id') != b.get('tool_id'):
        return [f'{pre}tool_id {a.get("tool_id")} -> {b.get("tool_id")}: '
                f'{what} changed since the record']
    if a.get('tool_hash') != b.get('tool_hash'):
        return [f'{pre}tool_hash {keys._short(a.get("tool_hash"))} -> '
                f'{keys._short(b.get("tool_hash"))}: {what} changed since '
                f'the record']
    return []


def _tool_drift(rec, new):
    '''the tool and params parts of the key, recorded against now; a
    pipeline's per stage.'''
    rs, ns = rec.get('stages'), new.get('stages')
    if rs or ns:
        if not (isinstance(rs, list) and isinstance(ns, list)
                and len(rs) == len(ns)
                and all(a.get('tool') == b.get('tool')
                        for a, b in zip(rs, ns))):
            return ['the pipeline changed shape']
        out = []
        for i, (a, b) in enumerate(zip(rs, ns)):
            label = f'stage {i + 1} ({b.get("tool")})'
            out  += _one_tool(label, b.get('tool'), a, b)
            out  += [f'{label}: {d}' for d in keys._param_diff(
                a.get('params') or {}, b.get('params') or {})]
        return out
    out  = _one_tool(None, new.get('tool'), rec, new)
    out += keys._param_diff(rec.get('params') or {}, new.get('params') or {})
    return out


class _Court:
    '''the verdicts, task by task in plan order, so a task's inputs
    are judged before it and a difference is traced to the upstream
    task that differed first rather than repeated at every
    descendant.'''

    def __init__(self, flow, here, root, recs, news):
        self.flow = flow
        self.here = here
        self.root = root
        self.recs = recs
        self.news = news
        self.rows = {}
        self.pos  = {t.name: i for i, t in enumerate(flow._toposort())}
        self.mem  = None

    def close(self):
        if self.mem is not None:
            self.mem.close()

    def _stat_same(self, path, rec_hash):
        '''a raw input keyed by its stat (trust='stat'): its stat digest
        names its absolute path, which the scratch tree changes, so
        the record is held to the original's stat as it is now.'''
        if 'stat-' not in str(rec_hash):
            return False
        if self.mem is None:
            self.mem = Cache(':memory:')
        try:
            now = self.mem.file_digest(os.path.join(self.here, path),
                                       verify='trust_stat')
        except OSError:
            return False
        return now == rec_hash

    def _drift(self, rec, new):
        '''(drift, benign, ups): the key parts that moved between the
        record and the rerun, the moves that change nothing (an
        upstream in= line, a stat digest of a moved path), and the
        inputs whose producer differed or has no record.'''
        drift, benign, ups = [], [], []
        if rec.get('engine_version') != new.get('engine_version'):
            drift.append(f'engine_version {rec.get("engine_version")} -> '
                         f'{new.get("engine_version")}')
        re_, ne_ = rec.get('env') or {}, new.get('env') or {}
        if re_ != ne_:
            moved = sorted(k for k in set(re_) | set(ne_)
                           if re_.get(k) != ne_.get(k))
            drift.append(f'env changed: {", ".join(moved)}')
        drift += _tool_drift(rec, new)
        ri = [(i.get('path'), i.get('hash')) for i in rec.get('inputs') or []]
        ni = [(i.get('path'), i.get('hash')) for i in new.get('inputs') or []]
        if [p for p, _ in ri] != [p for p, _ in ni]:
            drift.append('the input list changed')
            return drift, benign, ups
        for (p, a), (_, b) in zip(ri, ni):
            if a == b:
                continue
            prod = self.flow.by_out.get(normpath(p))
            if prod is None:
                if self._stat_same(p, a):
                    benign.append(f"input {p} is keyed by its stat "
                                  f"(trust='stat') and has not moved")
                else:
                    drift.append(f'input {p}: a raw input changed on disk '
                                 f'since the record ({keys._moved(a, b)})')
                continue
            up   = self.rows[prod.name]
            urec = self.recs[prod.name][0]
            if up['verdict'] != 'reproduced':
                ups.append((p, prod.name))
            elif urec is not None and a != urec['output_hash']:
                drift.append(f'input {p}: this record read another {p} than '
                             f'the one {prod.name} recorded; the record is '
                             f'older than its producer\'s')
            elif up['in_line']:
                benign.append(f"input {p} differs only by {prod.name}'s "
                              f"in= line")
            else:
                drift.append(f'input {p} changed ({keys._moved(a, b)})')
        return drift, benign, ups

    def judge(self, t):
        rec, why = self.recs[t.name]
        new, _   = self.news[t.name]
        row = {'task': t.name, 'output': t.output, 'verdict': 'differs',
               'differs': None, 'nondeterministic': False,
               'upstream': None, 'in_line': False, 'drift': [],
               'notes': [], 'root': t.name,
               'recorded': None if rec is None else
               {'key': rec.get('key'), 'output_hash': rec['output_hash']},
               'rerun': None if new is None else
               {'key': new.get('key'), 'output_hash': new['output_hash']}}
        self.rows[t.name] = row
        if rec is None:
            row['verdict'] = 'not recorded'
            row['notes'].append(why)
            return row
        if new is None:
            row['notes'].append('the rerun left no record of it (it failed, '
                                'or a task upstream of it did)')
            return row

        drift, benign, ups = self._drift(rec, new)
        row['drift'] = drift
        roots = sorted({self.rows[u]['root'] for _, u in ups},
                       key=lambda n: self.pos[n])
        if roots:
            row['root']     = roots[0]
            row['upstream'] = roots[0]
            paths  = ', '.join(p for p, _ in ups)
            rv     = self.rows[roots[0]]['verdict']
            first  = (f'upstream {roots[0]} is not recorded'
                      if rv == 'not recorded'
                      else f'upstream {roots[0]} differed first')
            upline = (f'input{"s" if len(ups) > 1 else ""} {paths} '
                      f'differ{"" if len(ups) > 1 else "s"}: {first}')
        else:
            upline = None

        same = rec['output_hash'] == new['output_hash']
        if not same and _only_in_line(rec['output_hash'], new['output_hash'],
                                      os.path.join(self.here, t.output),
                                      os.path.join(self.root, t.output)):
            same = True
            row['in_line'] = True
            row['notes'].append('the header differs only in its in= line '
                                '(split layout)')
        if same:
            row['verdict'] = 'reproduced'
            moved = drift + ([upline] if upline else [])
            if moved:
                row['notes'].append('the bytes agree although the key moved: '
                                    + '; '.join(moved))
            return row

        here_out  = os.path.join(self.here, t.output)
        there_out = os.path.join(self.root, t.output)
        row['differs'] = _part(rec['output_hash'], new['output_hash'],
                               here_out, there_out)
        row['notes'].append(PART_TEXT['packed' if row['differs'] == 'file'
                                      and _packed(there_out)
                                      else row['differs']])
        ## pack= is in no key: it moves bytes, not values. a layout
        ## that changed since the record is the flow's setting, never
        ## the computation's nondeterminism.
        if row['differs'] == 'layout':
            row['notes'].append('pack= is in no key, and the flow now asks '
                                'for another layout than the record has')
        elif rec.get('key') == new.get('key'):
            row['nondeterministic'] = True
            row['notes'].append('same key, different bytes: the computation '
                                'is nondeterministic, or it reads something '
                                'its key does not hold (a file not among its '
                                'inputs, code the key does not reach)')
        elif not drift and not ups:
            row['nondeterministic'] = True
            row['notes'].append('same computation, different bytes: the '
                                'computation is nondeterministic (the key '
                                'moved only because ' + '; '.join(benign)
                                + ')')
        row['notes'] += drift + ([upline] if upline else [])
        return row


## ---- the verb -----------------------------------------------------------

def _load_here(args, load):
    '''the flow as gb run would load it here, with a throwaway work
    directory: the original's cache is never opened. a flow that does
    not load is a usage error, so exit 1 keeps its one meaning.'''
    with tempfile.TemporaryDirectory(prefix='gb-repro-') as tmp:
        try:
            flow = load(args.file, tmp)
        except SystemExit as exc:
            raise Refusal(str(exc)) from None
        flow.cache.close()
    return flow


def _public(row):
    return {k: v for k, v in row.items() if k != 'root'}


def _report(rows):
    '''one line per target in gb plan's idiom, then the tally.'''
    w = max((len(r['task']) for r in rows), default=0)
    for r in rows:
        print(f'{r["verdict"]:<{VERDICT_W}}  {r["task"]:{w}}  '
              f'{"; ".join(r["notes"])}'.rstrip())
    n = sum(1 for r in rows if r['verdict'] == 'reproduced')
    print(f'repro: {n} of {len(rows)} reproduced')


def repro(args, load, run):
    '''gb repro: rerun the flow's targets in a scratch tree and compare
    each fresh sidecar with the recorded one.

    Args:
        args    the parsed verb: file, workdir, jobs, into, keep, json,
                targets
        load    the cli's load_flow(file, workdir)
        run     the cli's local run path, _run(flow, args), so the
                rerun is gb run's and there is no second executor

    Returns:
        the exit code: 0 when every target reproduced, 1 when any
        differs or is not recorded, 2 for a refusal or a usage error
    '''
    here = Path.cwd()
    try:
        return _repro(here, args, load, run)
    except Refusal as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 2


def _repro(here, args, load, run):
    flow   = _load_here(args, load)
    chosen = _chosen(flow, args.targets)
    keep   = _upstream(flow, chosen)
    tasks  = [t for t in flow._toposort() if t.name in keep]
    _escapes(tasks)
    _pinned(tasks, here)
    _climbing(tasks)
    recs   = {t.name: _sidecar(here / t.output, t.output) for t in tasks}
    wd_rel = _rel(args.workdir, here) or '.gabbro'

    root, made = _scratch(args.into, args.workdir)
    try:
        news, moved, wrote = _rerun(here, root, flow, tasks, keep, wd_rel,
                                    args, load, run)
    except Refusal:
        _clear(root, made)
        raise
    except BaseException:
        print(f'gb repro stopped; the scratch tree is kept at {root}',
              file=sys.stderr)
        raise

    court = _Court(flow, here, root, recs, news)
    try:
        for t in tasks:
            court.judge(t)
    finally:
        court.close()
    rows = [court.rows[t.name] for t in tasks
            if t.name in chosen or court.rows[t.name]['verdict']
            == 'not recorded']
    ok   = all(r['verdict'] == 'reproduced' for r in rows) and not moved

    shown = sys.stderr if args.json else sys.stdout
    if args.json:
        print(json.dumps([_public(r) for r in rows], indent=1))
    else:
        _report(rows)
    if wrote:
        print(f'side outputs: {", ".join(wrote)}; the rerun wrote them '
              f'through parameters, not as task outputs, so they have no '
              f'sidecars and gb repro does not compare them', file=shown)
    if moved:
        print(f'warning: {len(moved)} file(s) under {here} changed while '
              f'the rerun ran: {", ".join(moved)}. a task that writes a '
              f'file no output or parameter names writes the original '
              f'through the scratch tree\'s link to it; something else '
              f'working here would show the same', file=sys.stderr)
    if ok and not args.keep:
        _clear(root, made)
    else:
        print(f'scratch tree kept at {root}', file=shown)
    return 0 if ok else 1


def _rerun(here, root, flow, tasks, keep, wd_rel, args, load, run):
    '''build the shadow tree, load the flow there, check it, and run
    it; the cwd and sys.path are restored however this ends. returns
    its sidecars per task, the files under the flow directory that
    changed meanwhile, and the parameter-named files it wrote.'''
    wd_here          = here / wd_rel
    skip, side, real = _skipped(flow, tasks, here, [wd_here, root])
    stop             = {os.path.realpath(p) for p in (wd_here, root)}
    _shadow(str(here), str(root), '', skip, side, real, stop)
    held = _states(root, side)

    fence = set(stop)
    if datapath.root() is not None:
        fence.add(os.path.realpath(datapath.root()))
    own    = _own_streams()
    before = _census(str(here), fence, own)
    tree   = Path(args.file).resolve().parent
    file_r = _rel(args.file, here) or os.path.abspath(args.file)
    cwd    = os.getcwd()
    path   = list(sys.path)
    rflow  = None
    try:
        os.chdir(root)
        sys.path[:] = _rebased(sys.path, str(here), str(root))
        _purge(tree)
        try:
            rflow = load(file_r, str(root / wd_rel))
        except SystemExit as exc:
            raise Refusal(f'the flow does not load in the scratch tree: '
                          f'{exc}') from None
        _same_graph(flow, rflow)
        _prune(rflow, keep)
        _contained(rflow, root)
        ns = argparse.Namespace(executor='local', jobs=args.jobs, gpus=None,
                                verify='stat', verbose=False)
        with contextlib.redirect_stdout(sys.stderr if args.json
                                        else sys.stdout):
            print(f'repro: rerunning {len(rflow.tasks)} task(s) in {root}')
            run(rflow, ns)
    finally:
        if rflow is not None:
            rflow.cache.close()
        os.chdir(cwd)
        sys.path[:] = path
    after = _census(str(here), fence, own,
                    read={p for p, v in before.items() if v[3] is not None})
    moved = sorted(os.path.relpath(p, here) for p in set(before) | set(after)
                   if before.get(p) != after.get(p))
    now   = _states(root, side)
    wrote = sorted(r for r in side if now[r] is not None and now[r] != held[r])
    news  = {t.name: _sidecar(root / t.output, t.output) for t in tasks}
    return news, moved, wrote
