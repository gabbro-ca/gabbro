#!/bin/sh
# a fresh python venv for one ci job, and the packages the job installs into it.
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

## a job's python packages go into a venv of its own, never into the
## runner's python or its user site, where they would persist and let
## the next run's "works without zarr" pass on a package nobody
## installed (the 2026-09-26 review, c05; ruled a venv per job).
##
## --new makes the venv afresh from the python3 on PATH (setup-python's
## on a github-hosted fallback, the machine's own on a self-hosted
## runner, which must carry the venv module) and puts its bin first on
## the PATH of every later step of the job through $GITHUB_PATH, so a
## bare python3 there is the venv's. without --new the packages go into
## the venv an earlier step made, after checking that python3 on PATH
## is that venv's, so a step that lost the venv fails instead of
## installing into the runner.
##
## the default place is $RUNNER_TEMP/venv, which the runner empties at
## the start and end of every job, so no venv outlives its job; the
## checkout is left alone, since the tutorial runner copies it whole.
##
## usage: scripts/ci_venv.sh [--new] [--dir DIR] [--python EXE] [PKG...]

set -eu

dir=${RUNNER_TEMP:+$RUNNER_TEMP/venv}
dir=${dir:-.ci-venv}
new=0
py=python3

while [ $# -gt 0 ]; do
    case $1 in
        --new)    new=1;   shift ;;
        --dir)    dir=$2;  shift 2 ;;
        --python) py=$2;   shift 2 ;;
        --)       shift;   break ;;
        -*)       echo "ci_venv: no option $1" >&2; exit 2 ;;
        *)        break ;;
    esac
done

if [ "$new" = 1 ]; then
    rm -rf "$dir"
    "$py" -m venv "$dir"
    bin=$(cd "$dir/bin" && pwd)
    if [ -n "${GITHUB_PATH:-}" ]; then
        echo "$bin" >> "$GITHUB_PATH"
    fi
    "$bin/python3" -c 'import sys; print("ci_venv: a fresh venv at", sys.prefix, "on python", sys.version.split()[0])'
else
    if [ ! -x "$dir/bin/python3" ]; then
        echo "ci_venv: no venv at $dir; an earlier step of the job runs scripts/ci_venv.sh --new" >&2
        exit 1
    fi
    bin=$(cd "$dir/bin" && pwd)
    have=$(command -v python3 || true)
    if [ "$have" != "$bin/python3" ]; then
        echo "ci_venv: python3 on PATH is ${have:-absent}, not the job's venv at $bin/python3" >&2
        exit 1
    fi
fi

if [ $# -gt 0 ]; then
    "$bin/python3" -m pip install --quiet --disable-pip-version-check "$@"
    echo "ci_venv: installed $* into $dir"
fi
