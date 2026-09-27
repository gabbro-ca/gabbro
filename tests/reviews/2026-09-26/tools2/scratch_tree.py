# a disposable worktree for the codegen probes, so they never touch the tree they read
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
a disposable worktree for the codegen probes (u15, u16 and
codegen_scratch.py): they add scratch tools and then reset the tree
with git checkout and git clean, which on the tree they were given
would discard uncommitted work. They run instead in a detached
worktree of that tree's HEAD with its uncommitted tracked changes
applied, removed afterwards.
'''
import contextlib
import shutil
import subprocess
import tempfile
from pathlib import Path


@contextlib.contextmanager
def scratch_tree(root):
    '''a detached worktree of root, removed on exit.

    Args:
        root : the tree the probe reads

    Returns:
        the scratch tree's path, for the with block
    '''
    base = Path(tempfile.mkdtemp(prefix='codegen-probe-'))
    tree = base / 'tree'
    subprocess.run(['git', 'worktree', 'add', '-q', '--detach', str(tree),
                    'HEAD'], cwd=root, check=True, capture_output=True)
    try:
        diff = subprocess.run(['git', 'diff', 'HEAD', '--binary'], cwd=root,
                              check=True, capture_output=True).stdout
        if diff:
            subprocess.run(['git', 'apply', '--whitespace=nowarn'], cwd=tree,
                           input=diff, check=True, capture_output=True)
        yield tree
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', str(tree)],
                       cwd=root, capture_output=True)
        shutil.rmtree(base, ignore_errors=True)
