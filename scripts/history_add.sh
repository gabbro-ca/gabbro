#!/usr/bin/env bash
# history_add: prepend a dated Event bullet to HISTORY.md.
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

## history_add: prepend a dated Event bullet to HISTORY.md.
##
## usage:  scripts/history_add.sh "message"
## example: scripts/history_add.sh "Zenodo integration enabled."

set -eu

if [ $# -lt 1 ]; then
    echo "usage: $0 \"message\"" >&2
    exit 2
fi

msg="$*"
date=$(date +%Y-%m-%d)

repo_root=$(git rev-parse --show-toplevel)
history_file="$repo_root/HISTORY.md"

if [ ! -f "$history_file" ]; then
    echo "no HISTORY.md at $history_file" >&2
    exit 1
fi

marker='## Events'
if ! grep -qF "$marker" "$history_file"; then
    echo "HISTORY.md missing '## Events' section" >&2
    exit 1
fi

## insert the new bullet on the first blank-then-bullet line after the
## events header. simplest: put it right after the header.
new_line="- $date  $msg"

tmp=$(mktemp)
awk -v marker="$marker" -v line="$new_line" '
    BEGIN { inserted = 0 }
    /^## Events$/ && !inserted {
        print
        print ""
        print line
        skip_blank = 1
        inserted = 1
        next
    }
    skip_blank && /^$/ { skip_blank = 0; next }
    { skip_blank = 0; print }
' "$history_file" > "$tmp" && mv "$tmp" "$history_file"

echo "added: $new_line"
