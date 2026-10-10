#!/bin/sh
# a ci job's steps on a compute node of the runner's slurm cluster, through one allocation.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, October 2026.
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

## a runner on a cluster's login node runs a job's steps on a machine
## shared with everyone logged in: the rocky9 leg took 26 min on
## wendian's login node against 5 min on agirard-gpu, step for step the
## same work (2026-10-09). this hands the steps to a compute node
## instead, through one allocation per job.
##
## the runner opts in through its own environment (the .env file in the
## runner's directory), never through the workflow, so no account or
## partition is written into the repository:
##
##   GB_CI_SLURM_PARTITION   the partition to ask; unset, nothing changes
##   GB_CI_SLURM_ACCOUNT     the account to charge (default: slurm's own)
##   GB_CI_SLURM_CPUS        cpus for the job (default 8)
##   GB_CI_SLURM_MEM         memory for the job (default 16G)
##   GB_CI_SLURM_TIME        its time limit (default 00:45:00)
##   GB_CI_SLURM_WAIT        seconds to wait in the queue (default 300)
##   GB_CI_SLURM_ARGS        more salloc arguments, split on spaces
##
## alloc [--import MOD]... [TOOL]...
##     asks for the allocation, then checks on the node that the runner's
##     work directory and this checkout are the ones it sees (a token
##     written here is read there), that each TOOL is on PATH, and that
##     python3 imports each MOD; then records the job in $GITHUB_ENV as
##     GB_CI_SLURM_JOB. a refusal, a queue wait past GB_CI_SLURM_WAIT,
##     or a failed check is a warning and not a failure: the allocation
##     is cancelled and the steps run on the runner, as without this.
## run FILE
##     the custom shell of each step: bash -e FILE, as the default shell
##     runs it, on the node through srun when alloc recorded a job and
##     here otherwise. on the node the step sees no SLURM variable, so
##     the flow engine and the tutorials' stubbed scheduler behave as on
##     any machine, and its stdin is /dev/null.
## release
##     cancels the job's allocation by name, pending or running: the
##     job's last step, run whatever came before it.
## self-test
##     each path above against stub salloc, srun, squeue and scancel.
##
## the work directory has to be on a filesystem the compute nodes mount,
## since the steps' scripts, the checkout and the venv are read there by
## the paths the runner gave them. installs stay on the runner (their
## steps name bash -e as their shell): a compute node may have no route
## to the package index.
##
## usage: scripts/ci_slurm.sh alloc [--import MOD]... [TOOL]...
##        scripts/ci_slurm.sh run FILE | release | self-test

# shellcheck disable=SC2016,SC2034
set -eu

part=${GB_CI_SLURM_PARTITION:-}
acct=${GB_CI_SLURM_ACCOUNT:-}
cpus=${GB_CI_SLURM_CPUS:-8}
mem=${GB_CI_SLURM_MEM:-16G}
tlim=${GB_CI_SLURM_TIME:-00:45:00}
qwait=${GB_CI_SLURM_WAIT:-300}
extra=${GB_CI_SLURM_ARGS:-}

## what alloc runs on the node: the token and this script read back by
## the runner's paths, then the tools and the imports.
check='
tok=$1 want=$2 self=$3 sum=$4 mods=$5
shift 5
bad=0
if [ "$(cat "$tok" 2> /dev/null)" != "$want" ]; then
    echo "ci_slurm: the node does not see $tok as the runner wrote it"
    bad=1
fi
if [ "$(cksum < "$self" 2> /dev/null)" != "$sum" ]; then
    echo "ci_slurm: the node does not see this checkout at $PWD"
    bad=1
fi
for t in "$@"; do
    if ! command -v "$t" > /dev/null 2>&1; then
        echo "ci_slurm: no $t on PATH on the node"
        bad=1
    fi
done
for m in $mods; do
    if ! python3 -c "import $m" 2> /dev/null; then
        echo "ci_slurm: python3 on the node cannot import $m"
        bad=1
    fi
done
echo "ci_slurm: node $(hostname), $(nproc 2> /dev/null || echo "an unknown number of") cpus"
exit $bad
'

## what run hands srun: drop every SLURM variable srun set, then run the
## step as the default shell would.
scrub='for v in $(compgen -e); do case $v in SLURM*) unset "$v" ;; esac; done; exec bash -e "$0"'

warn() {
    if [ -n "${GITHUB_ACTIONS:-}" ]; then
        echo "::warning title=ci_slurm::$*"
    else
        echo "ci_slurm: $*" >&2
    fi
}

job_name() {
    printf 'gb-ci-%s-%s-%s' "${GITHUB_RUN_ID:-0}" "${GITHUB_RUN_ATTEMPT:-0}" \
        "${RUNNER_NAME:-local}" | tr -c 'A-Za-z0-9._-' '_'
}

alloc() {
    mods=
    while [ $# -gt 0 ]; do
        case $1 in
            --import) mods="$mods $2"; shift 2 ;;
            --)       shift;           break ;;
            -*)       echo "ci_slurm: no option $1" >&2; exit 2 ;;
            *)        break ;;
        esac
    done
    tools=$*

    if [ -z "$part" ]; then
        echo "ci_slurm: GB_CI_SLURM_PARTITION is unset on this runner; the steps run here"
        return 0
    fi
    for t in salloc srun squeue scancel; do
        if ! command -v "$t" > /dev/null 2>&1; then
            warn "GB_CI_SLURM_PARTITION is set but $t is not on PATH; the steps run on the runner"
            return 0
        fi
    done

    name=$(job_name)
    user=$(id -un)
    echo "ci_slurm: asking $part for $cpus cpus and $mem for $tlim, waiting up to $qwait s"
    set -- --no-shell --job-name="$name" --nodes=1 --ntasks=1 \
        --cpus-per-task="$cpus" --mem="$mem" --time="$tlim" \
        --immediate="$qwait" --partition="$part"
    if [ -n "$acct" ]; then
        set -- "$@" --account="$acct"
    fi
    rc=0
    # shellcheck disable=SC2086
    salloc "$@" $extra || rc=$?
    if [ "$rc" -ne 0 ]; then
        scancel --name="$name" --user="$user" 2> /dev/null || true
        warn "no allocation from $part (salloc exit $rc: refused, or no node within $qwait s); the steps run on the runner"
        return 0
    fi
    jid=$(squeue -h -u "$user" -n "$name" -o %i | head -n 1)
    if [ -z "$jid" ]; then
        scancel --name="$name" --user="$user" 2> /dev/null || true
        warn "salloc returned but squeue shows no job $name; the steps run on the runner"
        return 0
    fi

    tok=${RUNNER_TEMP:-$PWD}/ci_slurm.token
    printf '%s %s\n' "$name" "$$" > "$tok"
    want=$(cat "$tok")
    sum=$(cksum < "$0")
    rc=0
    # shellcheck disable=SC2086
    srun --jobid="$jid" --nodes=1 --ntasks=1 --cpus-per-task=1 --mem=0 \
        --export=ALL --chdir="$PWD" \
        sh -c "$check" ci_slurm "$tok" "$want" "$0" "$sum" "$mods" $tools \
        < /dev/null || rc=$?
    rm -f "$tok"
    if [ "$rc" -ne 0 ]; then
        scancel "$jid" 2> /dev/null || true
        warn "job $jid failed the node check above; the steps run on the runner"
        return 0
    fi

    if [ -n "${GITHUB_ENV:-}" ]; then
        echo "GB_CI_SLURM_JOB=$jid" >> "$GITHUB_ENV"
    else
        echo "export GB_CI_SLURM_JOB=$jid"
    fi
    echo "ci_slurm: job $jid ($name) holds $cpus cpus and $mem on $part; the steps run there"
}

run_step() {
    if [ $# -ne 1 ]; then
        echo "usage: scripts/ci_slurm.sh run FILE" >&2
        exit 2
    fi
    if [ -z "${GB_CI_SLURM_JOB:-}" ]; then
        exec bash -e "$1"
    fi
    exec srun --jobid="$GB_CI_SLURM_JOB" --nodes=1 --ntasks=1 \
        --cpus-per-task="$cpus" --mem=0 --export=ALL --chdir="$PWD" \
        bash -c "$scrub" "$1" < /dev/null
}

release() {
    if [ -z "$part" ] || ! command -v scancel > /dev/null 2>&1; then
        return 0
    fi
    name=$(job_name)
    scancel --name="$name" --user="$(id -un)" || true
    echo "ci_slurm: released $name"
}

## the stubs keep their state in $STUB_DIR: jobs holds "id name" for
## each granted job, srun.log and scancel.log each call's arguments.
## salloc grants job 42 or, with STUB_SALLOC=refuse, times out; srun
## runs its command here with the variables a real step carries and,
## with STUB_BLIND=1, first removes the token, as a node that cannot
## see the runner's work directory would not find it.
stub_salloc='#!/bin/sh
name=
for a in "$@"; do
    case $a in --job-name=*) name=${a#--job-name=} ;; esac
done
echo "salloc: Pending job allocation 42" >&2
if [ "${STUB_SALLOC:-grant}" = refuse ]; then
    echo "salloc: error: Unable to allocate resources: Connection timed out" >&2
    exit 1
fi
echo "42 $name" >> "$STUB_DIR/jobs"
echo "salloc: Granted job allocation 42" >&2
'
stub_squeue='#!/bin/sh
name=
while [ $# -gt 0 ]; do
    case $1 in -n) name=$2; shift ;; esac
    shift
done
touch "$STUB_DIR/jobs"
awk -v n="$name" "\$2 == n { print \$1 }" "$STUB_DIR/jobs"
'
stub_scancel='#!/bin/sh
echo "$*" >> "$STUB_DIR/scancel.log"
: > "$STUB_DIR/jobs"
'
stub_srun='#!/bin/sh
echo "$*" >> "$STUB_DIR/srun.log"
dir=$PWD
while [ $# -gt 0 ]; do
    case $1 in
        --chdir=*) dir=${1#--chdir=} ;;
        -*)        ;;
        *)         break ;;
    esac
    shift
done
if [ "${STUB_BLIND:-0}" = 1 ]; then
    rm -f "$RUNNER_TEMP/ci_slurm.token"
fi
cd "$dir"
export SLURM_JOB_ID=42 SLURM_STEP_ID=0 SLURM_CPUS_ON_NODE=8 SLURMD_NODENAME=node42
exec "$@"
'

self_test() {
    me=$0
    top=$(mktemp -d "${TMPDIR:-/tmp}/ci_slurm.XXXXXX")
    trap 'rm -rf "$top"' EXIT
    mkdir "$top/bin" "$top/state" "$top/temp"
    printf '%s' "$stub_salloc"  > "$top/bin/salloc"
    printf '%s' "$stub_squeue"  > "$top/bin/squeue"
    printf '%s' "$stub_scancel" > "$top/bin/scancel"
    printf '%s' "$stub_srun"    > "$top/bin/srun"
    chmod +x "$top/bin/"*

    unset GITHUB_ACTIONS GB_CI_SLURM_JOB GB_CI_SLURM_ACCOUNT GB_CI_SLURM_ARGS
    unset GB_CI_SLURM_CPUS GB_CI_SLURM_MEM GB_CI_SLURM_TIME GB_CI_SLURM_WAIT
    unset GB_CI_SLURM_PARTITION STUB_SALLOC STUB_BLIND
    PATH=$top/bin:$PATH
    STUB_DIR=$top/state
    RUNNER_TEMP=$top/temp
    GITHUB_ENV=$top/github_env
    GITHUB_RUN_ID=7
    GITHUB_RUN_ATTEMPT=1
    RUNNER_NAME=selftest
    export PATH STUB_DIR RUNNER_TEMP GITHUB_ENV GITHUB_RUN_ID GITHUB_RUN_ATTEMPT RUNNER_NAME
    printf 'echo "job=${SLURM_JOB_ID:-none} node=${SLURMD_NODENAME:-none}"\n' > "$top/env.sh"
    printf 'exit 3\n'                                                        > "$top/exit3.sh"
    printf 'false\necho reached\n'                                           > "$top/errexit.sh"
    printf 'cat\necho done\n'                                                > "$top/stdin.sh"

    fails=0
    checks=0
    expect() {
        checks=$((checks + 1))
        if eval "$2"; then
            echo "ok    $1"
        else
            echo "FAIL  $1"
            fails=$((fails + 1))
        fi
    }
    fresh() {
        rm -f "$STUB_DIR"/* "$GITHUB_ENV"
        : > "$GITHUB_ENV"
    }

    ## no partition: nothing asked, every step here as bash -e
    fresh
    out=$(sh "$me" alloc --import json sh 2>&1)
    expect 'no partition: alloc asks nothing'           '[ ! -s "$GITHUB_ENV" ] && [ ! -e "$STUB_DIR/jobs" ]'
    expect 'no partition: alloc says the steps run here' 'echo "$out" | grep -q "run here"'
    out=$(sh "$me" run "$top/env.sh")
    expect 'no partition: a step runs here'              '[ "$out" = "job=none node=none" ] && [ ! -e "$STUB_DIR/srun.log" ]'
    rc=0; sh "$me" run "$top/exit3.sh" || rc=$?
    expect 'no partition: a step exit code comes back'   '[ "$rc" = 3 ]'
    rc=0; out=$(sh "$me" run "$top/errexit.sh") || rc=$?
    expect 'no partition: a step stops at its first error' '[ "$rc" = 1 ] && [ -z "$out" ]'
    out=$(echo piped | sh "$me" run "$top/stdin.sh")
    expect 'no partition: a step reads the runner stdin'  '[ "$out" = "piped
done" ]'

    ## a partition, and the node passes the check: steps go through srun
    fresh
    export GB_CI_SLURM_PARTITION=ci
    out=$(sh "$me" alloc --import json sh cat 2>&1)
    expect 'granted: alloc records the job'             'grep -qx "GB_CI_SLURM_JOB=42" "$GITHUB_ENV"'
    expect 'granted: salloc got the job name'           'grep -q "^42 gb-ci-7-1-selftest$" "$STUB_DIR/jobs"'
    expect 'granted: the node check ran'                'grep -q -- "--jobid=42" "$STUB_DIR/srun.log"'
    expect 'granted: the token is removed'              '[ ! -e "$RUNNER_TEMP/ci_slurm.token" ]'
    export GB_CI_SLURM_JOB=42
    : > "$STUB_DIR/srun.log"
    out=$(sh "$me" run "$top/env.sh")
    expect 'granted: a step runs through srun'          'grep -q -- "--jobid=42 .*--cpus-per-task=8 --mem=0" "$STUB_DIR/srun.log"'
    expect 'granted: the step sees no SLURM variable'   '[ "$out" = "job=none node=none" ]'
    rc=0; sh "$me" run "$top/exit3.sh" || rc=$?
    expect 'granted: a step exit code comes back'       '[ "$rc" = 3 ]'
    rc=0; out=$(sh "$me" run "$top/errexit.sh") || rc=$?
    expect 'granted: a step stops at its first error'   '[ "$rc" = 1 ] && [ -z "$out" ]'
    out=$(echo piped | sh "$me" run "$top/stdin.sh")
    expect 'granted: a step reads /dev/null, not stdin' '[ "$out" = "done" ]'
    sh "$me" release > /dev/null
    expect 'granted: release cancels by name'           'grep -q -- "--name=gb-ci-7-1-selftest" "$STUB_DIR/scancel.log"'
    unset GB_CI_SLURM_JOB

    ## refused or timed out: a warning, nothing recorded
    fresh
    out=$(STUB_SALLOC=refuse sh "$me" alloc sh 2>&1)
    expect 'refused: alloc records nothing'             '[ ! -s "$GITHUB_ENV" ]'
    expect 'refused: alloc warns'                       'echo "$out" | grep -q "no allocation from ci"'
    expect 'refused: the pending request is cancelled'  'grep -q -- "--name=gb-ci-7-1-selftest" "$STUB_DIR/scancel.log"'

    ## a node that cannot see the work directory
    fresh
    out=$(STUB_BLIND=1 sh "$me" alloc sh 2>&1)
    expect 'blind node: alloc records nothing'          '[ ! -s "$GITHUB_ENV" ]'
    expect 'blind node: alloc names the token'          'echo "$out" | grep -q "does not see"'
    expect 'blind node: the job is cancelled'           'grep -qx "42" "$STUB_DIR/scancel.log"'

    ## a tool or a module the node lacks
    fresh
    out=$(sh "$me" alloc sh no-such-tool-ci-slurm 2>&1)
    expect 'missing tool: alloc records nothing'        '[ ! -s "$GITHUB_ENV" ]'
    expect 'missing tool: alloc names it'               'echo "$out" | grep -q "no no-such-tool-ci-slurm on PATH"'
    fresh
    out=$(sh "$me" alloc --import no_such_module_ci_slurm sh 2>&1)
    expect 'missing module: alloc records nothing'      '[ ! -s "$GITHUB_ENV" ]'
    expect 'missing module: alloc names it'             'echo "$out" | grep -q "cannot import no_such_module_ci_slurm"'

    echo "ci_slurm self-test: $((checks - fails)) of $checks checks passed"
    [ "$fails" -eq 0 ]
}

case ${1:-} in
    alloc)     shift; alloc "$@" ;;
    run)       shift; run_step "$@" ;;
    release)   release ;;
    self-test) self_test ;;
    *)         echo "usage: scripts/ci_slurm.sh alloc [--import MOD]... [TOOL]... | run FILE | release | self-test" >&2
               exit 2 ;;
esac
