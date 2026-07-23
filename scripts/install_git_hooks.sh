#!/usr/bin/env bash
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
