#!/usr/bin/env python3
# the tutorials run as written: every block they mark, in order.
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
the tutorials run as written: every block they mark, in order.

A tutorial is a claim about behaviour, so each one under
docs/tutorials/ is executed here rather than trusted (the phase 8
handoff, sect. 5), and so is every page of docs/guide/ that marks a
block, after the tutorials, and then every page of docs/migrating/
but its README. A page marks what runs with an HTML
comment on the line before a fenced block, which renders as nothing:

    <!-- run -->            run the block, sh or bash under bash -e -o
                            pipefail, python under python3; it must
                            exit 0
    <!-- run: refuses -->   run it; it must exit nonzero
    <!-- file: PATH -->     write the block to PATH, as a reader saves
                            it from an editor
    <!-- expect -->         every line of the block must appear, whole
                            and in order (blanks collapsed), in the
                            output of the last block run
    <!-- output -->         real output of the last block run, shown
                            and not held, because it depends on the
                            machine or on the scheduler
    <!-- expect: TEXT -->   TEXT must occur in the output of the last
                            block run: the stable part of an output
                            block, stated where the reader does not
                            see it
    <!-- figure: PATH -->   a block before it drew the picture PATH, a
                            path from the working directory; it must
                            exist, and the website shows it here
    <!-- session: KIND -->  before the first block: tree-copy starts
                            the tutorial in a throwaway copy of the
                            checkout, which it may change, without the
                            tools its file blocks add; slurm puts
                            a stubbed scheduler first on PATH, or the
                            real one with --real-slurm

The blocks of one tutorial share a terminal: the working directory
and the exported environment a shell block leaves are where the next
block starts, as in a shell the reader keeps open. Each tutorial
starts at the checkout root (or its copy), and all of them share one
HOME, a temporary directory, so tutorial 3 finds what tutorial 2 left
in ~/gb-tutorials/02. The runner stands in for what a reader has
already done: GB_DATAPATH is a private scratch directory
(docs/getting-started.md), USER is set when the environment lacks
it, as a login shell sets it, MPLBACKEND is Agg, and PYTHONUSERBASE
keeps the packages a `pip install --user` put under the real HOME.

The stubbed scheduler runs each job to completion inside sbatch, so
nothing is ever left in the queue: a block that shows a job in flight
is shown from a real cluster and holds only its expect lines here.

A tree-copy page starts as in a clean checkout: the folders its file
blocks write under tools/ are taken out of the copy, committed or not,
and codegen.py then takes out what it made of them, so a checkout
where tutorial 4 was followed runs it as one where it was not (issue
#313). A page that leaves such a tool in its copy, as tutorial 4
leaves runsum, then runs once more from there, by the copy's own
runner on the copy's build, with the tool committed there as the
reader commits it, and must pass again. *Changed 2026-12-13 23:59 MST (issue #313,
decided on the maintainer's rules 2026-12-13): a folder is taken out
only when every file in it is one the page's file blocks write; one
that holds another file, an upstream tool a page edits say, is kept,
and the run says so in one line. No git is read for this.* *Changed
2026-12-14 15:25 MST (issue #489, ruled by the maintainer): the files
Finder and editors leave, LITTER below (.DS_Store among them), never
keep one.*

    tests/docs/run_tutorials.py --build build-make
    tests/docs/run_tutorials.py --build build-make --real-slurm
    tests/docs/run_tutorials.py --transcript DIR    each output as json
    tests/docs/run_tutorials.py --figures DIR       keep the figures
    tests/docs/run_tutorials.py --once PAGE         no second run

With --figures, the pictures a page marks are copied to
DIR/<section>/<page>/, where scripts/site_hooks.py publishes them
beside the page; named no pages, it runs only the pages that mark a
figure. A figure is never kept in the repository: the site draws it
from the commit it is built from, as it does the examples'.
'''
import argparse
import fnmatch
import getpass
import json
import os
import re
import shutil
import site
import subprocess
import sys
import tempfile
from pathlib import Path

HERE  = Path(__file__).resolve().parent
ROOT  = HERE.parent.parent
TUTS  = ROOT / 'docs' / 'tutorials'
GUIDE = ROOT / 'docs' / 'guide'
MIGR  = ROOT / 'docs' / 'migrating'

TIMEOUT  = 900          # [s] one block, a real queue included
SHELLS   = {'sh', 'bash', 'shell'}
PYTHONS  = {'python', 'py', 'python3'}
KINDS    = {'run', 'file', 'expect', 'output', 'session', 'figure'}
SESSIONS = {'tree-copy', 'slurm'}

## the files Finder and editors leave beside a reader's own, which
## never keep a page's tool folder in its copy (ruled 2026-12-14, issue
## #489): Finder's .DS_Store and the ._ files it writes on a volume
## that is not apple's, an editor's backup (name~) and vim's swap file
LITTER = ('.DS_Store', '._*', '*~', '.*.swp')

DIRECTIVE = re.compile(r'^<!--\s*([a-z-]+)(?::\s*(.*?))?\s*-->\s*$')
FENCE     = re.compile(r'^(`{3,})\s*([A-Za-z0-9_+-]*)\s*$')

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}')
        if detail:
            print('    ' + detail.rstrip().replace('\n', '\n    '))


## ---- parsing -----------------------------------------------------------

def parse(path):
    '''the steps of one tutorial, in order: (kind, arg, lang, body,
    line). a directive binds the fenced block right after it, except
    expect with text, figure, and session, which stand alone.'''
    lines = path.read_text().split('\n')
    steps = []
    i = 0
    while i < len(lines):
        m = DIRECTIVE.match(lines[i])
        if m is None:
            i += 1
            continue
        kind, arg, at = m.group(1), (m.group(2) or '').strip(), i + 1
        if kind not in KINDS:
            raise ValueError(f'{path.name}:{at}: unknown directive {kind!r}')
        if kind in ('session', 'figure') or (kind == 'expect' and arg):
            steps.append((kind, arg, '', '', at))
            i += 1
            continue
        f = FENCE.match(lines[i + 1]) if i + 1 < len(lines) else None
        if f is None:
            raise ValueError(f'{path.name}:{at}: <!-- {kind} --> is not '
                             f'followed by a fenced block')
        ticks, lang = f.group(1), f.group(2).lower()
        j = i + 2
        while j < len(lines) and lines[j].rstrip() != ticks:
            j += 1
        if j == len(lines):
            raise ValueError(f'{path.name}:{at}: unclosed fence')
        steps.append((kind, arg, lang, '\n'.join(lines[i + 2:j]) + '\n', at))
        i = j + 1
    return steps


def norm(line):
    return ' '.join(line.split())


def lines_in_order(want, text):
    '''every non-blank line of want, whole and in order, in text.'''
    have = [norm(x) for x in text.split('\n')]
    k = 0
    for w in (norm(x) for x in want.split('\n')):
        if not w:
            continue
        while k < len(have) and have[k] != w:
            k += 1
        if k == len(have):
            return False, w
        k += 1
    return True, None


## ---- the stubbed scheduler ---------------------------------------------
## one python file per command, sharing a ledger of finished jobs:
## sbatch runs a job (every array element in turn) before it returns
## the id, srun runs its step, salloc lends an allocation to the
## command it wraps, and sacct reads the ledger back.

STUB_COMMON = r'''#!/usr/bin/env python3
import os, re, shlex, socket, subprocess, sys, time
from pathlib import Path

here   = Path(__file__).resolve().parent
ledger = here / 'ledger'


def next_id():
    p = here / 'count'
    n = int(p.read_text()) if p.exists() else 100
    p.write_text(str(n + 1))
    return n


def hms(sec):
    s = int(round(sec))
    return f'{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}'


def run_job(argv, env, cwd=None, out=None, err=None):
    t0  = time.time()
    fo  = open(out, 'w') if out else None
    fe  = open(err, 'w') if err else None
    p   = subprocess.Popen(argv, env=env, cwd=cwd, stdout=fo, stderr=fe)
    _pid, status, ru = os.wait4(p.pid, 0)
    rc  = os.waitstatus_to_exitcode(status)
    p.returncode = rc
    kb  = ru.ru_maxrss // 1024 if sys.platform == 'darwin' else ru.ru_maxrss
    for f in (fo, fe):
        if f:
            f.close()
    return rc, hms(time.time() - t0), f'{kb}K'


def record(jid, rc, elapsed, rss, state=None):
    state = state or ('COMPLETED' if rc == 0 else 'FAILED')
    with open(ledger, 'a') as f:
        f.write(f'{jid}|{state}|{max(rc, 0)}:0|{elapsed}|{rss}|'
                f'{socket.gethostname().split(".")[0]}\n')


def states():
    out = {}
    if ledger.exists():
        for line in ledger.read_text().splitlines():
            f = line.split('|')
            out[f[0]] = f[1]
    return out
'''

STUB_SBATCH = STUB_COMMON + r'''
args   = sys.argv[1:]
script = Path(args[-1])
opts   = {}
for line in script.read_text().splitlines():
    if line.startswith('#SBATCH '):
        for tok in shlex.split(line[len('#SBATCH '):]):
            k, _, v = tok.lstrip('-').partition('=')
            opts[k] = v
deps = []
for a in args[:-1]:
    if a.startswith('--dependency=afterok:'):
        deps = a.split(':', 1)[1].split(':')
base = next_id()
spec = opts.get('array', '')
if spec:
    lo, hi = spec.split('%')[0].split('-')
    idx = list(range(int(lo), int(hi) + 1))
else:
    idx = [None]
have = states()
dead = [d for d in deps
        if not all(v == 'COMPLETED' for k, v in have.items()
                   if k == d or k.startswith(f'{d}_'))]
for i in idx:
    jid = f'{base}_{i}' if i is not None else str(base)
    if dead:
        record(jid, 0, '00:00:00', '', state='CANCELLED')
        continue
    env = dict(os.environ, SLURM_JOB_ID=str(base),
               SLURM_CPUS_ON_NODE=opts.get('cpus-per-task', '1'),
               SLURM_JOB_CPUS_PER_NODE=opts.get('cpus-per-task', '1'))
    if i is not None:
        env.update(SLURM_ARRAY_JOB_ID=str(base), SLURM_ARRAY_TASK_ID=str(i))
    def fill(pat):
        return (pat.replace('%j', str(base)).replace('%A', str(base))
                .replace('%a', '' if i is None else str(i)))
    rc, el, rss = run_job(['sh', str(script)], env, cwd=opts.get('chdir'),
                          out=fill(opts['output']) if 'output' in opts else None,
                          err=fill(opts['error']) if 'error' in opts else None)
    record(jid, rc, el, rss)
print(base)
'''

STUB_SALLOC = STUB_COMMON + r'''
args = sys.argv[1:]
cpus = '1'
while args and args[0].startswith('-'):
    a = args.pop(0)
    m = re.fullmatch(r'(?:-c|--cpus-per-task=)(\d+)', a)
    if m:
        cpus = m.group(1)
jid = next_id()
print(f'salloc: Granted job allocation {jid}', file=sys.stderr, flush=True)
## as the real salloc: the command runs here, on the submitting host,
## with the allocation described but SLURM_CPUS_ON_NODE unset, which
## only a step or a batch job on the node carries.
env = dict(os.environ, SLURM_JOB_ID=str(jid), SLURM_JOB_CPUS_PER_NODE=cpus,
           SLURM_CPUS_PER_TASK=cpus, SLURM_NNODES='1')
env.pop('SLURM_CPUS_ON_NODE', None)
rc, el, rss = run_job(args, env)
record(str(jid), rc, el, rss)
print(f'salloc: Relinquishing job allocation {jid}', file=sys.stderr)
sys.exit(rc)
'''

STUB_SRUN = STUB_COMMON + r'''
args = sys.argv[1:]
cpus = os.environ.get('SLURM_CPUS_PER_TASK', '1')
while args and args[0].startswith('-'):
    m = re.fullmatch(r'(?:-c|--cpus-per-task=)(\d+)', args.pop(0))
    if m:
        cpus = m.group(1)
jid  = os.environ.get('SLURM_JOB_ID', '0')
p    = here / f'steps.{jid}'
step = int(p.read_text()) if p.exists() else 0
p.write_text(str(step + 1))
env  = dict(os.environ, SLURM_STEP_ID=str(step), SLURM_CPUS_ON_NODE=cpus)
rc, el, rss = run_job(args, env)
record(f'{jid}.{step}', rc, el, rss)
sys.exit(rc)
'''

STUB_SACCT = STUB_COMMON + r'''
args  = sys.argv[1:]
bases = args[args.index('-j') + 1].split(',') if '-j' in args else []
if ledger.exists():
    for line in ledger.read_text().splitlines():
        jid = line.split('|')[0]
        if re.split(r'[_.]', jid)[0] in bases:
            print(line)
'''

STUB_SQUEUE = STUB_COMMON + r'''
## every job ran inside sbatch: the queue is always empty.
'''

STUB_SCANCEL = STUB_COMMON + r'''
with open(here / 'scancel.calls', 'a') as f:
    f.write(' '.join(sys.argv[1:]) + '\n')
'''

STUB_SCONTROL = STUB_COMMON + r'''
print('MaxArraySize            = 1001')
'''

STUBS = {'sbatch': STUB_SBATCH, 'salloc': STUB_SALLOC, 'srun': STUB_SRUN,
         'sacct': STUB_SACCT, 'squeue': STUB_SQUEUE,
         'scancel': STUB_SCANCEL, 'scontrol': STUB_SCONTROL}


def stub_scheduler(where):
    where.mkdir(parents=True, exist_ok=True)
    for name, text in STUBS.items():
        p = where / name
        p.write_text(text)
        p.chmod(0o755)
    return where


## ---- one tutorial ------------------------------------------------------

def tree_copy(dest, build):
    '''the checkout, its git history included, without caches and
    build trees, plus the build this run uses, at build-make, mtimes
    kept, so make in the copy rebuilds only what the tutorial changes.
    the history comes as a clone of this checkout (objects shared, so
    cheap), its index reset to HEAD under the copied files: the header
    stamps in the copy then read the months a reader's checkout gives,
    and codegen's first pass is held to them (the 2026-10-10 review,
    D1). a tree with no git falls back to the files alone. the build's
    scratch directory is left behind: make test writes it, pipes and
    all, and may be writing it while this copies (make -j check).'''
    def special(where, n):
        p = Path(where) / n
        return not (p.is_symlink() or p.is_file() or p.is_dir())

    def skip(where, names):
        top = Path(where).resolve() == ROOT
        return {n for n in names
                if n in ('.git', '__pycache__', '.hypothesis')
                or special(where, n)
                or (top and n.startswith(('build', 'cmake-build'))
                    and (Path(where) / n).is_dir())}

    def skip_build(where, names):
        top = Path(where).resolve() == Path(build).resolve()
        return {n for n in names
                if special(where, n) or (top and n == 'scratch')}

    cloned = False
    if (ROOT / '.git').exists() and shutil.which('git'):
        p = subprocess.run(['git', 'clone', '--quiet', '--shared',
                            '--no-checkout', str(ROOT), str(dest)],
                           capture_output=True, text=True)
        cloned = p.returncode == 0
    shutil.copytree(ROOT, dest, ignore=skip, symlinks=True,
                    dirs_exist_ok=cloned)
    if cloned:
        subprocess.run(['git', 'reset', '--quiet'], cwd=dest, check=True,
                       capture_output=True)
    shutil.copytree(build, dest / 'build-make', ignore=skip_build,
                    symlinks=True)
    return dest


def tools_added(steps):
    '''the tool folders, tools/<name>, that a page's file blocks write.'''
    out = set()
    for kind, arg, _, _, _ in steps:
        parts = Path(arg).parts
        if kind == 'file' and len(parts) > 2 and parts[0] == 'tools':
            out.add('/'.join(parts[:2]))
    return sorted(out)


def litter(name):
    '''whether a file's name is one of LITTER's.'''
    return any(fnmatch.fnmatchcase(name, pat) for pat in LITTER)


def own_folders(tree, steps):
    '''the tool folders a page's file blocks write, in two lists: those
    that hold no file but the page's own, or are gone with their manual
    page left, which a clean checkout lacks; and those that hold
    another file, an upstream tool the page edits say, each with the
    first such file (issue #313). only the files decide, not git, and
    a file of LITTER is not one (issue #489).'''
    mine  = {Path(arg) for kind, arg, _, _, _ in steps if kind == 'file'}
    taken = []
    kept  = []
    for t in tools_added(steps):
        d     = tree / t
        other = sorted(str(f.relative_to(tree)) for f in
                       (d.rglob('*') if d.is_dir() else ())
                       if not f.is_dir() and f.relative_to(tree) not in mine
                       and not litter(f.name))
        if other:
            kept.append((t, other[0]))
        elif d.exists() or (tree / 'docs' / 'tools' / f'{d.name}.md').exists():
            taken.append(t)
    return taken, kept


def take_out(tree, steps, env):
    '''the tools a page adds leave its copy of the tree before its first
    block, committed or not: each folder that holds only the page's
    files (own_folders), then what codegen made of it, the lists
    rewritten and the tool's page removed by codegen itself. the page
    then runs as in a clean checkout (issue #313). returns the folders
    taken out, those kept with the file that keeps each, and codegen's
    exit and output.'''
    here, kept = own_folders(tree, steps)
    if not here:
        return here, kept, 0, ''
    for t in here:
        shutil.rmtree(tree / t, ignore_errors=True)
    p = subprocess.run([sys.executable, '-B', 'scripts/codegen.py'],
                       cwd=tree, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    return here, kept, p.returncode, p.stdout


def take_out_checks(home):
    '''own_folders and take_out on a tree of stand-ins: a folder of the
    page's files alone is taken out, one that also holds a file the
    page does not write is kept with that file named and left whole,
    and a folder gone with its manual page left is taken out.'''
    tree = home / '.take-out'
    for f in ('tools/runsum/tool.toml', 'tools/runsum/main.c',
              'tools/runsum/.DS_Store', 'tools/runsum/sub/main.c~',
              'tools/smooth/tool.toml', 'tools/smooth/main.c',
              'tools/smooth/.DS_Store', 'docs/tools/gone.md'):
        (tree / f).parent.mkdir(parents=True, exist_ok=True)
        (tree / f).write_text('')
    steps = [('file', f, '', '', 0) for f in
             ('tools/runsum/tool.toml', 'tools/runsum/main.c',
              'tools/smooth/main.c', 'tools/gone/main.c',
              'tools/never/main.c')]
    taken, kept = own_folders(tree, steps)
    check('take-out: a folder of the page\'s files alone is taken out, '
          'committed or not, and one gone with its page left',
          taken == ['tools/gone', 'tools/runsum'], repr(taken))
    check('take-out: a folder that holds a file the page does not write is '
          'kept, the file named',
          kept == [('tools/smooth', 'tools/smooth/tool.toml')], repr(kept))
    here, kept, rc, _ = take_out(tree, [s for s in steps if 'smooth' in s[1]], {})
    check('take-out: the kept folder is left whole and codegen is not run',
          here == [] and rc == 0 and len(kept) == 1
          and sorted(f.name for f in (tree / 'tools' / 'smooth').iterdir())
          == ['.DS_Store', 'main.c', 'tool.toml'], f'{here} {kept} {rc}')
    check('take-out: the files Finder and editors leave, the litter list, '
          'keep no folder and are never the file named (issue #489)',
          'tools/runsum' in taken
          and not any(litter(Path(f).name) for _, f in kept), repr(kept))
    shutil.rmtree(tree, ignore_errors=True)


def commit_left(tree, home):
    '''what a tree-copy page left in its copy committed there, every
    change git does not ignore, as the reader of tutorial 4 commits the
    tool and what codegen made of it ("What we committed"), so the run
    again starts where #313's reader does. git reads the run's own
    HOME, so no identity, signing or hook of the machine's reaches it.
    True when committed.'''
    if not (tree / '.git').exists() or shutil.which('git') is None:
        return False
    env = {**os.environ, 'HOME': str(home), 'GIT_CONFIG_NOSYSTEM': '1',
           'GIT_CONFIG_GLOBAL': os.devnull}
    git = ['git', '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false',
           '-c', 'user.name=A Contributor', '-c', 'user.email=contributor@example.invalid']
    add = subprocess.run(git + ['add', '-A'],
                         cwd=tree, env=env, capture_output=True, text=True)
    p   = subprocess.run(git + ['commit', '-q', '--no-verify', '-m', 'the tool of the page'],
                         cwd=tree, env=env, capture_output=True, text=True)
    return add.returncode == 0 and p.returncode == 0


def run_again(path, home):
    '''a tree-copy page that leaves a tool it adds in its copy, as
    tutorial 4 leaves runsum, runs once more from there, the tool
    committed first (commit_left): the checkout a reader has after the
    page, its own runner on its own build. it must pass there as it
    does in a clean checkout (issue #313).'''
    tree = home / f'.tree-{path.stem}'
    left = [t for t in tools_added(parse(path)) if (tree / t).exists()]
    if not left:
        return
    how  = 'committed' if commit_left(tree, home) else 'left uncommitted'
    p = subprocess.run([sys.executable, '-B', 'tests/docs/run_tutorials.py',
                        '--build', 'build-make', '--once', path.name],
                       cwd=tree, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True)
    have = f'{", ".join(left)} {how}'
    check(f'{path.name}: runs again in the tree it left, {have} in it',
          p.returncode == 0,
          f'exit {p.returncode}\n--- output ---\n{p.stdout[-4000:]}')
    m = re.search(rf'^{re.escape(path.name)}: (\d+ blocks run, \d+ failed)$',
                  p.stdout, re.M)
    print(f'{path.name}: run again in the tree it left, {have} in it: '
          + (m.group(1) if m else f'exit {p.returncode}'))


class Terminal:
    '''the shell a reader keeps open: its directory and environment
    carry from one block to the next.'''

    def __init__(self, cwd, env, state):
        self.cwd   = Path(cwd)
        self.env   = dict(env)
        self.state = Path(state)
        self.state.mkdir(parents=True, exist_ok=True)

    def run(self, lang, body):
        if lang in SHELLS:
            script = self.state / 'block.sh'
            script.write_text(
                body + '\npwd -P > "$GB_TUTORIAL_STATE/cwd"\n'
                '"${GB_TUTORIAL_PYTHON}" -c "import json, os, sys; '
                'json.dump(dict(os.environ), sys.stdout)" '
                '> "$GB_TUTORIAL_STATE/env.json"\n')
            env = dict(self.env, GB_TUTORIAL_STATE=str(self.state),
                       GB_TUTORIAL_PYTHON=sys.executable)
            argv, stdin = ['bash', '-e', '-o', 'pipefail', str(script)], None
        elif lang in PYTHONS:
            env, argv, stdin = self.env, [sys.executable, '-'], body
        else:
            raise ValueError(f'no way to run a {lang or "plain"!r} block')
        for f in ('cwd', 'env.json'):
            (self.state / f).unlink(missing_ok=True)
        try:
            p = subprocess.run(argv, cwd=self.cwd, env=env, input=stdin,
                               stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True,
                               timeout=TIMEOUT)
            out, rc = p.stdout, p.returncode
        except subprocess.TimeoutExpired as exc:
            out = (exc.stdout or b'').decode(errors='replace') \
                if isinstance(exc.stdout, bytes) else (exc.stdout or '')
            return 124, out + f'\n(timed out after {TIMEOUT} s)\n'
        if lang in SHELLS and rc == 0:
            cwd = self.state / 'cwd'
            env = self.state / 'env.json'
            if cwd.exists() and env.exists():
                self.cwd = Path(cwd.read_text().strip())
                self.env = json.loads(env.read_text())
                for k in ('GB_TUTORIAL_STATE', 'GB_TUTORIAL_PYTHON'):
                    self.env.pop(k, None)
        return rc, out


def run_tutorial(path, home, base_env, args):
    steps = parse(path)
    name  = path.name
    kinds = {a for k, a, _, _, _ in steps if k == 'session'}
    bad   = kinds - SESSIONS
    if bad:
        check(f'{name}: session kinds', False, f'unknown: {sorted(bad)}')
        return []
    runs = [s for s in steps if s[0] == 'run']
    check(f'{name}: marks at least one block to run', bool(runs))

    env = dict(base_env)
    cwd = ROOT
    if 'tree-copy' in kinds:
        cwd = tree_copy(home / f'.tree-{path.stem}', args.build)
        gone, kept, rc, out = take_out(cwd, steps, env)
        for t, f in kept:
            print(f'{name}: {t} is kept in the copy of the tree: it holds '
                  f'{f}, which the page does not write')
        if gone:
            print(f'{name}: {", ".join(gone)} taken out of the copy of the '
                  f'tree first, as a clean checkout has none')
            check(f'{name}: codegen.py runs in the copy without '
                  f'{", ".join(gone)}', rc == 0,
                  f'exit {rc}\n--- output ---\n{out[-4000:]}')
            if rc != 0:
                return []
    if 'slurm' in kinds and not args.real_slurm:
        stubs = stub_scheduler(home / f'.stub-scheduler-{path.stem}')
        env['PATH'] = f'{stubs}{os.pathsep}{env["PATH"]}'
    elif 'slurm' in kinds and shutil.which('sbatch', path=env['PATH']) is None:
        check(f'{name}: --real-slurm needs sbatch on PATH', False)
        return []

    if args.figures:
        shutil.rmtree(args.figures / path.parent.relative_to(ROOT / 'docs')
                      / path.stem, ignore_errors=True)
    term  = Terminal(cwd, env, home / f'.state-{path.stem}')
    last  = None
    trans = []
    for kind, arg, lang, body, line in steps:
        where = f'{name}:{line}'
        if kind == 'file':
            dest = term.cwd / arg
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body)
        elif kind == 'run':
            rc, out = term.run(lang, body)
            want = arg == 'refuses'
            ok   = (rc != 0) if want else (rc == 0)
            check(f'{where}: {"refuses" if want else "runs"}', ok,
                  f'exit {rc}\n--- block ---\n{body}--- output ---\n'
                  f'{out[-4000:]}')
            last = out
            trans.append({'line': line, 'lang': lang, 'source': body,
                          'exit': rc, 'output': out})
        elif kind == 'figure':
            src = term.cwd / arg
            ok  = src.is_file() and src.stat().st_size > 0
            check(f'{where}: drew {arg}', ok, f'no {src}')
            if ok and args.figures:
                sect = path.parent.relative_to(ROOT / 'docs')
                dest = args.figures / sect / path.stem / src.name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
        elif kind == 'expect' and arg:
            check(f'{where}: the output must hold {arg!r}',
                  last is not None and arg in last,
                  f'--- output ---\n{(last or "")[-4000:]}')
        elif kind == 'expect':
            ok, miss = (lines_in_order(body, last) if last is not None
                        else (False, '(no block has run)'))
            check(f'{where}: output holds the block shown', ok,
                  f'first line not found: {miss!r}\n--- output ---\n'
                  f'{(last or "")[-4000:]}')
    return trans


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None,
                    help='the HOME the tutorials run in (default: a fresh '
                         'one under the temp root, removed when they pass)')
    ap.add_argument('--real-slurm', action='store_true',
                    help='run the slurm tutorial against the sbatch on '
                         'PATH instead of the stub')
    ap.add_argument('--transcript', default=None, metavar='DIR',
                    help='write each tutorial\'s blocks and outputs to '
                         'DIR/<name>.json')
    ap.add_argument('--figures', default=None, metavar='DIR',
                    help='copy the figures the pages mark to '
                         'DIR/<section>/<page>/ for the website')
    ap.add_argument('--once', action='store_true',
                    help='run each page once: a tree-copy page that leaves '
                         'a tool it adds in its copy is not run again '
                         'from there')
    ap.add_argument('tutorials', nargs='*',
                    help='file names under docs/tutorials, docs/guide, '
                         'or docs/migrating (default: every tutorial in '
                         'order, then every guide page, then every '
                         'migration page)')
    args = ap.parse_args()

    args.build = Path(args.build).resolve()
    if args.figures:
        args.figures = Path(args.figures).resolve()
    if not (args.build / 'gb').exists():
        print(f'no gb in {args.build}; run make first', file=sys.stderr)
        return 77
    paths = sorted(TUTS.glob('[0-9][0-9]-*.md'))
    paths += sorted(p for p in GUIDE.glob('*.md') if p.name != 'README.md')
    paths += sorted(p for p in MIGR.glob('*.md') if p.name != 'README.md')
    if args.tutorials:
        paths = [next((d / Path(t).name for d in (TUTS, MIGR)
                       if (d / Path(t).name).exists()), GUIDE / Path(t).name)
                 for t in args.tutorials]
    elif args.figures:
        paths = [p for p in paths
                 if any(k == 'figure' for k, *_ in parse(p))]
    check(f'pages to run under {TUTS}, {GUIDE}, and {MIGR}', bool(paths)
          and all(p.exists() for p in paths),
          ' '.join(str(p) for p in paths if not p.exists()))
    paths = [p for p in paths if p.exists()]
    auto = args.workdir is None
    home = Path(args.workdir or tempfile.mkdtemp(prefix='gb-tutorials-'))
    home.mkdir(parents=True, exist_ok=True)
    home = home.resolve()

    env = dict(os.environ)
    env.update(HOME=str(home), MPLBACKEND='Agg',
               GB_DATAPATH=str(home / '.scratch'),
               PATH=f'{args.build}{os.pathsep}{env.get("PATH", "")}')
    env.setdefault('USER', getpass.getuser())
    ## HOME is the run's own, so no git identity reaches the pages'
    ## shell, and the tool tutorial stamps new files whose header
    ## names their author: the reader gets one, as a contributor has.
    env.setdefault('GIT_AUTHOR_NAME', 'A Contributor')
    env.setdefault('PYTHONUSERBASE', site.getuserbase())
    env.pop('PYTHONPATH', None)
    ## the listings the pages show are in byte order: a runner's
    ## UTF-8 collation sorts .gabbro after flow.py and gather.png
    ## before gather-tool.png, so ls would print another order.
    env.pop('LC_ALL', None)
    env['LC_COLLATE'] = 'C'

    take_out_checks(home)
    for path in paths:
        before = len(fails)
        try:
            trans = run_tutorial(path, home, env, args)
        except ValueError as exc:
            check(f'{path.name}: parses', False, str(exc))
            trans = []
        if args.transcript:
            out = Path(args.transcript)
            out.mkdir(parents=True, exist_ok=True)
            (out / f'{path.stem}.json').write_text(json.dumps(trans, indent=1))
        print(f'{path.name}: {len(trans)} blocks run, '
              f'{len(fails) - before} failed')
        if len(fails) == before and not args.once:
            run_again(path, home)

    print(f'tutorials: {checks} checks, {len(fails)} failed'
          + (f'; left in {home}' if fails else ''))
    if auto and not fails:
        shutil.rmtree(home, ignore_errors=True)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
