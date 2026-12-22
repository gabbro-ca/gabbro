#!/usr/bin/env python3
# check_hardcoded_name: fail if the project name literal appears outside
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
check_hardcoded_name: fail if the project name literal appears outside
the allowlist. keeps the name a single-constant configuration.

see PLAN.md sect. 2.4 and docs/adr/0001-name.md.

    scripts/check_hardcoded_name.py [--root DIR]
    scripts/check_hardcoded_name.py --self-test
'''
import re
import shutil
import sys
import tempfile
try:
    import tomllib
except ModuleNotFoundError:
    ## python older than 3.11 (#301): one sentence, not a traceback
    from platform import python_version
    raise SystemExit(f'{__file__.rsplit("/", 1)[-1]}: needs python 3.11 or '
                     f'newer, which carries tomllib; this is python '
                     f'{python_version()}') from None
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent

## files that are permitted to mention the name verbatim.
allow_files = {
    'meta/project.toml',       # canonical location
    'pyproject.toml',          # the packaging manifest names the distribution
    'README.md',               # phase 0: root readme is not yet templated
    'NOTICE',                  # phase 0: not yet templated
    'AUTHORS',                 # names the copyright holders (ADR 0067)
    'CITATION.cff',            # the citation metadata names the software
    'REUSE.toml',              # the licence record names paths and holders
    'CONTRIBUTING.md',         # phase 0: not yet templated
    'CLEANROOM.md',            # phase 0: not yet templated
    'PROVENANCE.md',           # phase 0: not yet templated
    'third_party/sem3d_bridge/MANIFEST.toml',  # quotes its author, who names the project
    'GOVERNANCE.md',           # policy file at the root (ADR 0071)
    'SECURITY.md',             # policy file at the root (ADR 0071)
    'TRADEMARK.md',            # the name itself is its subject (ADR 0071)
    'PLAN.md',                 # design document, references the name
    'HISTORY.md',              # project event log, references the name
    'scripts/check_hardcoded_name.py',  # this file, in comments
    'scripts/rename_project.py',
    'scripts/reserve_pypi_names.py',    # placeholder-name reservations
    'scripts/install_git_hooks.sh',     # references the project in a comment
    'scripts/history_add.sh',
    'scripts/git-hooks/post-commit',    # references the project in a comment
    'scripts/generate_corner_cases.sh', # references the project in a comment
    'scripts/probe_m8r_formatting.sh',  # references the project in a comment
    'scripts/rsf_reader_prototype.py',  # references the project in a comment
    ## the workflows check out the core's repository by name; a
    ## sibling's nightly.yml does too (ADR 0014), so it is allowed the
    ## same way rather than spelling the name through a shell expansion.
    '.github/workflows/ci.yml',
    '.github/workflows/release-gate.yml',
    '.github/workflows/nightly.yml',
    '.github/workflows/rust.yml',       # names the crates in its cargo and maturin commands
    ## the issue chooser links the repository's Discussions and its
    ## private vulnerability form, which take absolute URLs.
    '.github/ISSUE_TEMPLATE/config.yml',
    '.gitignore',              # ignores the .<name>/ local cache dir
    'mkdocs.yml',              # the site's nav lists docs/specs/<name>-*.md by file name
}
allow_dirs = {
    ## documentation discusses the project by name throughout; every
    ## docs subdirectory was already allowed individually.
    'docs',
    'spikes',                  # throwaway spikes reference the project
    'CLA',                     # CLA drafts name the project as party
    '.git',
    ## the python package is named for the project, so an import path
    ## states the name by construction and no amount of templating can
    ## avoid it. renaming means moving python/<name>/ and rewriting the
    ## imports, which is what scripts/rename_project.py is for. the c
    ## side has no equivalent problem: it uses the derived prefix and
    ## reads the name from meta/project.toml at build time.
    'python',
    'tests',                   # tests import the package by name
    'examples',                # so do the example flows (a sibling's, ADR 0014)
    'packaging',               # the conda-forge recipe names the distribution, as pyproject.toml does
    ## the rust crates are named for the project, as the python package
    ## is, and their store attribute and stream metadata key match the
    ## python store's, so the name is stated by construction there too.
    'rust',
}

skip_dirs = {'.git', '.claude', '.ruff_cache', '.hypothesis', '.venv', 'venv', '__pycache__',
             'node_modules', 'build', 'dist'}

## an out-of-source build tree can be named anything; catch the
## conventional spellings so that generated artefacts, which quote
## absolute paths, are never scanned. only the folders of a path are
## held to these: a file named build_manual.py is read (issue #489).
skip_dir_prefixes = ('build', 'cmake-build')

def is_skipped(path) -> bool:
    for part in path.parts[:-1]:
        if part in skip_dirs or part.startswith(skip_dir_prefixes):
            return True
    return False

def load_name() -> str:
    with open(repo_root / 'meta' / 'project.toml', 'rb') as f:
        return tomllib.load(f)['project']['name']

def is_allowed(rel: str) -> bool:
    if rel in allow_files:
        return True
    for d in allow_dirs:
        if rel == d or rel.startswith(d + '/'):
            return True
    return False

def self_test() -> int:
    '''a throwaway tree: each workflow may check out the core by name,
    and a source file that spells the name still fails.'''
    work = Path(tempfile.mkdtemp(prefix='gb-name-'))
    name = load_name()
    for wf in ('ci.yml', 'release-gate.yml', 'nightly.yml'):
        path = work / '.github/workflows' / wf
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'repository: {name}-ca/{name}\n')
    allowed = not violations_in(work, name)
    (work / 'src').mkdir()
    (work / 'src/x.c').write_text(f'/* the {name} launcher */\n')
    caught = [v.split(':')[0] for v in violations_in(work, name)] == ['src/x.c']
    ## a file named build* is read; a build folder is not (issue #489)
    (work / 'src/x.c').unlink()
    (work / 'scripts').mkdir()
    (work / 'scripts/build_x.py').write_text(f'## the {name} manual\n')
    (work / 'build-gcc').mkdir()
    (work / 'build-gcc/x.c').write_text(f'/* the {name} launcher */\n')
    named = [v.split(':')[0] for v in violations_in(work, name)] == ['scripts/build_x.py']
    shutil.rmtree(work, ignore_errors=True)
    cases = [('the three workflows may name the core', allowed),
             ('a source file that names it fails', caught),
             ('a file named build* is read, a build folder is not', named)]
    for what, ok in cases:
        print(f'{"ok  " if ok else "FAIL"} {what}')
    return 0 if all(ok for _, ok in cases) else 1


def main() -> int:
    ## --root: check a sibling tree with this same gate (ADR 0014); the
    ## name stays the core's, since the sibling builds against it.
    root = repo_root
    argv = sys.argv[1:]
    if argv == ['--self-test']:
        return self_test()
    if argv and argv[0] == '--root':
        if len(argv) < 2:
            print('usage: check_hardcoded_name.py [--root DIR]', file=sys.stderr)
            return 2
        root = Path(argv[1]).resolve()
    name = load_name()
    return report(violations_in(root, name), name)


def violations_in(root, name):
    '''every line under root that names the project outside the
    allowlist, as "path:line: text".'''
    pattern    = re.compile(r'\b' + re.escape(name) + r'\b', re.IGNORECASE)
    violations = []
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if is_skipped(path.relative_to(root)):
            continue
        if is_allowed(rel):
            continue
        try:
            text = path.read_text(errors='ignore')
        except Exception:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            ## SPDX copyright headers are required to name the project;
            ## they are not the kind of hardcoded reference this gate
            ## exists to prevent.
            if 'SPDX-FileCopyrightText' in line:
                continue
            ## so is the copyright line of the uniform file header, and
            ## the holder constant the header module builds from the
            ## project name (scripts/gbheader.py).
            if re.search(r'Copyright \d{4} The \w+ authors', line) or \
               "HOLDER    = f'The {_PROJECT} authors'" in line:
                continue
            if pattern.search(line):
                violations.append(f'{rel}:{i}: {line.strip()}')
    return violations


def report(violations, name) -> int:
    if violations:
        print('hardcoded project name found outside allowlist:', file=sys.stderr)
        for v in violations:
            print('  ' + v, file=sys.stderr)
        print('', file=sys.stderr)
        print('either template the reference or add the file to the allowlist', file=sys.stderr)
        print('in scripts/check_hardcoded_name.py.', file=sys.stderr)
        return 1

    print(f'ok: project name "{name}" only appears in allowed locations.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
