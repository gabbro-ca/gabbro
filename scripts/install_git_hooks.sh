#!/usr/bin/env bash
# install gabbro's project git hooks into the local .git/hooks/
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, July 2026.
# Updated September 2026.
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

## install gabbro's project git hooks into the local .git/hooks/
## directory. run once after cloning the repo.
##
## uses symlinks so future edits to scripts/git-hooks/ take effect
## immediately without rerunning this script.

set -eu

repo_root=$(git rev-parse --show-toplevel)
src="$repo_root/scripts/git-hooks"
dst="$repo_root/.git/hooks"

if [ ! -d "$src" ]; then
    echo "no hooks source at $src" >&2
    exit 1
fi

mkdir -p "$dst"

for hook in "$src"/*; do
    name=$(basename "$hook")
    ## skip README, .md, backup files
    case "$name" in
        *.md|*.bak|README*) continue ;;
    esac
    chmod +x "$hook"
    ln -sf "$hook" "$dst/$name"
    echo "installed hook: $name"
done

echo "done."
