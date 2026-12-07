#!/bin/sh
# a ci job's steps on a compute node of the runner's slurm cluster, through one allocation.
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

## a runner on a cluster's login node runs a job's steps on a machine
## shared with everyone logged in: the rocky9 leg took 26 min on
## wendian's login node against 5 min on agirard-gpu, step for step the
## same work (2026-10-09), and a cluster's staff ask that no such work
## run there. this hands the steps to a compute node instead, through
## one allocation per job, and never runs them on the runner of a leg
## that needs it (2026-12-04, the maintainer's ruling).
##
## the runner names its partitions through its own environment (the
## .env file in the runner's directory), never through the workflow, so
## no account or partition is written into the repository:
##
##   GB_CI_SLURM_PARTITION       the partitions to use first, in order,
##                               comma separated (on wendian the free
##                               ones: debug,geop); unset, nothing is asked
##   GB_CI_SLURM_OVERFLOW        a partition asked only when none of those
##                               started the job within
##                               GB_CI_SLURM_OVERFLOW_AFTER (wendian:
##                               compute, which is billed)
##   GB_CI_SLURM_OVERFLOW_AFTER  seconds the job waits on the first ones
##                               before the overflow is asked (default 600)
##   GB_CI_SLURM_NOW             seconds each first partition gets to
##                               start the job at once (default 5)
##   GB_CI_SLURM_ACCOUNT         the account to charge (default: slurm's own)
##   GB_CI_SLURM_CPUS            cpus for the job (default 8)
##   GB_CI_SLURM_MEM             memory for the job (default 16G)
##   GB_CI_SLURM_TIME            its time limit (default 00:45:00, inside
##                               the one hour a debug partition allows)
##   GB_CI_SLURM_WAIT            seconds the last ask waits: the overflow's,
##                               or the first ones' with no overflow
##                               (default 300)
##   GB_CI_SLURM_ARGS            more salloc arguments, split on spaces
##
## and the workflow marks a leg that must never run its steps on the
## runner itself (ci.yml sets it on the slurm legs):
##
##   GB_CI_SLURM_REQUIRED        set: a runner that names no partition,
##                               or a cluster that gives no node, fails
##                               the job rather than run it here
##
## alloc [--import MOD]... [TOOL]...
##     asks for the allocation: each first partition in its order, to
##     start at once; then all of them together, waiting up to
##     GB_CI_SLURM_OVERFLOW_AFTER (GB_CI_SLURM_WAIT with no overflow);
##     then the overflow, waiting up to GB_CI_SLURM_WAIT. each grant is
##     checked on the node: the runner's work directory and this
##     checkout are the ones it sees (a token written here is read
##     there), each TOOL is on PATH, and python3 imports each MOD; a
##     node that fails it is given back and the next ask is made. the
##     job is recorded in $GITHUB_ENV as GB_CI_SLURM_JOB. a runner that
##     names a partition, or a leg marked GB_CI_SLURM_REQUIRED, fails
##     the job when nothing is granted; neither ever runs it here.
## run FILE
##     the custom shell of each step: bash -e FILE, as the default shell
##     runs it, on the node through srun when alloc recorded a job. with
##     no job recorded it runs the step here only on a runner that names
##     no partition for a leg that requires none, and refuses otherwise.
##     on the node the step sees no SLURM variable, so the flow engine
##     and the tutorials' stubbed scheduler behave as on any machine, and
##     its stdin is /dev/null.
## release
##     cancels the job's allocation by name, pending or running: the
##     job's last step, run whatever came before it.
## self-test
##     each path above against stub salloc, srun, squeue and scancel.
##
## the work directory has to be on a filesystem the compute nodes mount,
## since the steps' scripts, the checkout and the venv are read there by
## the paths the runner gave them. the checkout, the venv's installs and
## this script's own asks stay on the runner (their steps name bash -e
## as their shell): a compute node may have no route to the package
## index, and none of them builds or tests anything.
##
## usage: scripts/ci_slurm.sh alloc [--import MOD]... [TOOL]...
##        scripts/ci_slurm.sh run FILE | release | self-test

# shellcheck disable=SC2016,SC2034
set -eu

part=${GB_CI_SLURM_PARTITION:-}
over=${GB_CI_SLURM_OVERFLOW:-}
after=${GB_CI_SLURM_OVERFLOW_AFTER:-600}
now=${GB_CI_SLURM_NOW:-5}
need=${GB_CI_SLURM_REQUIRED:-}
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

## nothing granted: a runner that names a partition, or a leg that
## requires slurm, fails the job; any other runner runs the steps here.
give_up() {
    if [ -n "$part" ] || [ -n "$need" ]; then
        if [ -n "${GITHUB_ACTIONS:-}" ]; then
            echo "::error title=ci_slurm::$*; the job stops here, its steps never run on the runner"
        fi
        echo "ci_slurm: $*; the job stops here, its steps never run on the runner" >&2
        exit 1
    fi
    warn "$*; the steps run on the runner"
    exit 0
}

job_name() {
    printf 'gb-ci-%s-%s-%s' "${GITHUB_RUN_ID:-0}" "${GITHUB_RUN_ATTEMPT:-0}" \
        "${RUNNER_NAME:-local}" | tr -c 'A-Za-z0-9._-' '_'
}

## one ask: salloc on the partitions $1 (one, or a comma list that
## slurm starts on whichever can first), waiting up to $2 s; then the
## node check. 0 with $jid and $where set when the job holds a node that
## passed it; 1, with the job given back, otherwise.
ask() {
    p=$1
    w=$2
    echo "ci_slurm: asking $p for $cpus cpus and $mem for $tlim, waiting up to $w s"
    set -- --no-shell --job-name="$name" --nodes=1 --ntasks=1 \
        --cpus-per-task="$cpus" --mem="$mem" --time="$tlim" \
        --immediate="$w" --partition="$p"
    if [ -n "$acct" ]; then
        set -- "$@" --account="$acct"
    fi
    rc=0
    # shellcheck disable=SC2086
    salloc "$@" $extra || rc=$?
    if [ "$rc" -ne 0 ]; then
        scancel --name="$name" --user="$user" 2> /dev/null || true
        echo "ci_slurm: no node from $p within $w s (salloc exit $rc)"
        return 1
    fi
    jid=$(squeue -h -u "$user" -n "$name" -o %i | head -n 1)
    if [ -z "$jid" ]; then
        scancel --name="$name" --user="$user" 2> /dev/null || true
        echo "ci_slurm: salloc returned but squeue shows no job $name"
        return 1
    fi
    where=$(squeue -h -j "$jid" -o %P | head -n 1)

    tok=${RUNNER_TEMP:-$PWD}/ci_slurm.token
    printf '%s %s\n' "$name" "$$" > "$tok"
    want=$(cat "$tok")
    sum=$(cksum < "$self")
    rc=0
    # shellcheck disable=SC2086
    srun --jobid="$jid" --nodes=1 --ntasks=1 --cpus-per-task=1 --mem=0 \
        --export=ALL --chdir="$PWD" \
        sh -c "$check" ci_slurm "$tok" "$want" "$self" "$sum" "$mods" $tools \
        < /dev/null || rc=$?
    rm -f "$tok"
    if [ "$rc" -ne 0 ]; then
        scancel "$jid" 2> /dev/null || true
        echo "ci_slurm: job $jid on $where failed the node check above; given back"
        return 1
    fi
    return 0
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
    self=$0

    if [ -z "$part" ]; then
        if [ -n "$need" ]; then
            give_up "this leg runs its steps on a compute node, but GB_CI_SLURM_PARTITION is unset on this runner"
        fi
        echo "ci_slurm: GB_CI_SLURM_PARTITION is unset on this runner; the steps run here"
        return 0
    fi
    for t in salloc srun squeue scancel; do
        if ! command -v "$t" > /dev/null 2>&1; then
            give_up "GB_CI_SLURM_PARTITION is set but $t is not on PATH"
        fi
    done

    name=$(job_name)
    user=$(id -un)
    granted=
    ## each first partition in its order, to start at once
    for p1 in $(echo "$part" | tr ',' ' '); do
        if ask "$p1" "$now"; then
            granted=1
            break
        fi
    done
    ## then all of them together, as long as the overflow waits behind them
    if [ -z "$granted" ]; then
        if [ -n "$over" ]; then
            w1=$after
        else
            w1=$qwait
        fi
        if ask "$part" "$w1"; then
            granted=1
        fi
    fi
    ## then the overflow: the first ones kept the job waiting
    if [ -z "$granted" ] && [ -n "$over" ]; then
        echo "ci_slurm: $part gave no node in $after s; asking the overflow, $over"
        if ask "$over" "$qwait"; then
            granted=1
        fi
    fi
    if [ -z "$granted" ]; then
        give_up "no node from $part${over:+ or $over}"
    fi

    if [ -n "${GITHUB_ENV:-}" ]; then
        echo "GB_CI_SLURM_JOB=$jid" >> "$GITHUB_ENV"
    else
        echo "export GB_CI_SLURM_JOB=$jid"
    fi
    echo "ci_slurm: job $jid ($name) holds $cpus cpus and $mem on $where; the steps run there"
}

run_step() {
    if [ $# -ne 1 ]; then
        echo "usage: scripts/ci_slurm.sh run FILE" >&2
        exit 2
    fi
    if [ -z "${GB_CI_SLURM_JOB:-}" ]; then
        if [ -n "$part" ] || [ -n "$need" ]; then
            if [ -n "${GITHUB_ACTIONS:-}" ]; then
                echo "::error title=ci_slurm::no compute node was recorded for this job, and its steps never run on the runner"
            fi
            echo "ci_slurm: no compute node was recorded for this job, and its steps never run on the runner" >&2
            exit 1
        fi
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

## the stubs keep their state in $STUB_DIR: jobs holds "id name
## partition" for each granted job, salloc.log each ask's partitions
## and wait, srun.log and scancel.log each call's arguments. salloc
## grants job 42 on the first partition of its list that STUB_FREE
## names (every partition when STUB_FREE is unset) and otherwise, or
## with STUB_SALLOC=refuse, times out; srun runs its command here with
## the variables a real step carries and, with STUB_BLIND=1, first
## removes the token, as a node that cannot see the runner's work
## directory would not find it.
stub_salloc='#!/bin/sh
name= parts= wait=
for a in "$@"; do
    case $a in
        --job-name=*)  name=${a#--job-name=} ;;
        --partition=*) parts=${a#--partition=} ;;
        --immediate=*) wait=${a#--immediate=} ;;
    esac
done
echo "$parts $wait" >> "$STUB_DIR/salloc.log"
echo "salloc: Pending job allocation 42" >&2
got=
if [ "${STUB_SALLOC:-grant}" != refuse ]; then
    for q in $(echo "$parts" | tr , " "); do
        if [ -z "${STUB_FREE+set}" ]; then got=$q; break; fi
        for f in $STUB_FREE; do
            if [ "$q" = "$f" ]; then got=$q; break 2; fi
        done
    done
fi
if [ -z "$got" ]; then
    echo "salloc: error: Unable to allocate resources: Connection timed out" >&2
    exit 1
fi
echo "42 $name $got" >> "$STUB_DIR/jobs"
echo "salloc: Granted job allocation 42" >&2
'
stub_squeue='#!/bin/sh
name= id= fmt=
while [ $# -gt 0 ]; do
    case $1 in
        -n) name=$2; shift ;;
        -j) id=$2;   shift ;;
        -o) fmt=$2;  shift ;;
    esac
    shift
done
touch "$STUB_DIR/jobs"
if [ "$fmt" = %P ]; then
    awk -v j="$id" "\$1 == j { print \$3 }" "$STUB_DIR/jobs"
else
    awk -v n="$name" "\$2 == n { print \$1 }" "$STUB_DIR/jobs"
fi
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
    trap 'rm -rf "${top:?}"' EXIT
    mkdir "$top/bin" "$top/state" "$top/temp"
    printf '%s' "$stub_salloc"  > "$top/bin/salloc"
    printf '%s' "$stub_squeue"  > "$top/bin/squeue"
    printf '%s' "$stub_scancel" > "$top/bin/scancel"
    printf '%s' "$stub_srun"    > "$top/bin/srun"
    chmod +x "$top/bin/"*

    unset GITHUB_ACTIONS GB_CI_SLURM_JOB GB_CI_SLURM_ACCOUNT GB_CI_SLURM_ARGS
    unset GB_CI_SLURM_CPUS GB_CI_SLURM_MEM GB_CI_SLURM_TIME GB_CI_SLURM_WAIT
    unset GB_CI_SLURM_PARTITION GB_CI_SLURM_OVERFLOW GB_CI_SLURM_OVERFLOW_AFTER
    unset GB_CI_SLURM_NOW GB_CI_SLURM_REQUIRED STUB_SALLOC STUB_BLIND STUB_FREE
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
    printf 'echo ran-here\n'                                                 > "$top/here.sh"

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
        rm -f "${STUB_DIR:?}"/* "$GITHUB_ENV"
        : > "$GITHUB_ENV"
    }

    ## no partition, no requirement (a runner off any cluster): nothing
    ## asked, every step here as bash -e
    fresh
    out=$(sh "$me" alloc --import json sh 2>&1)
    expect 'no partition: alloc asks nothing'           '[ ! -s "$GITHUB_ENV" ] && [ ! -e "$STUB_DIR/salloc.log" ]'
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

    ## a leg that requires slurm on a runner that names no partition:
    ## the job fails, and no step runs here
    fresh
    export GB_CI_SLURM_REQUIRED=1
    rc=0; out=$(sh "$me" alloc sh 2>&1) || rc=$?
    expect 'required, no partition: alloc fails the job' '[ "$rc" = 1 ] && echo "$out" | grep -q "never run on the runner"'
    rc=0; out=$(sh "$me" run "$top/here.sh" 2>&1) || rc=$?
    expect 'required, no partition: a step is refused'   '[ "$rc" = 1 ] && ! echo "$out" | grep -q ran-here'
    unset GB_CI_SLURM_REQUIRED

    ## the first partition starts the job at once: the steps go through srun
    fresh
    export GB_CI_SLURM_PARTITION=debug,geop GB_CI_SLURM_OVERFLOW=compute
    out=$(sh "$me" alloc --import json sh cat 2>&1)
    expect 'debug free: alloc records the job'          'grep -qx "GB_CI_SLURM_JOB=42" "$GITHUB_ENV"'
    expect 'debug free: one ask, debug, at once'        '[ "$(cat "$STUB_DIR/salloc.log")" = "debug 5" ]'
    expect 'debug free: it says where the steps run'    'echo "$out" | grep -q "on debug; the steps run there"'
    expect 'debug free: salloc got the job name'        'grep -q "^42 gb-ci-7-1-selftest debug$" "$STUB_DIR/jobs"'
    expect 'debug free: the node check ran'             'grep -q -- "--jobid=42" "$STUB_DIR/srun.log"'
    expect 'debug free: the token is removed'           '[ ! -e "$RUNNER_TEMP/ci_slurm.token" ]'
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

    ## debug busy, geop free: the second at once, never the overflow
    fresh
    out=$(STUB_FREE="geop compute" sh "$me" alloc sh 2>&1)
    expect 'geop free: debug, then geop'                '[ "$(cat "$STUB_DIR/salloc.log")" = "debug 5
geop 5" ]'
    expect 'geop free: the job runs on geop'            'echo "$out" | grep -q "on geop; the steps run there"'

    ## both busy: the two together for OVERFLOW_AFTER, then the overflow
    fresh
    out=$(GB_CI_SLURM_OVERFLOW_AFTER=900 STUB_FREE=compute sh "$me" alloc sh 2>&1)
    expect 'both busy: the overflow after the wait'     '[ "$(cat "$STUB_DIR/salloc.log")" = "debug 5
geop 5
debug,geop 900
compute 300" ]'
    expect 'both busy: the job runs on the overflow'    'echo "$out" | grep -q "on compute; the steps run there" && grep -qx "GB_CI_SLURM_JOB=42" "$GITHUB_ENV"'

    ## nothing granted: the job fails, nothing recorded, no step here
    fresh
    rc=0; out=$(STUB_FREE=none sh "$me" alloc sh 2>&1) || rc=$?
    expect 'none free: alloc fails the job'             '[ "$rc" = 1 ] && echo "$out" | grep -q "no node from debug,geop or compute"'
    expect 'none free: nothing recorded'                '[ ! -s "$GITHUB_ENV" ]'
    expect 'none free: each pending ask is cancelled'   '[ "$(grep -c -- "--name=gb-ci-7-1-selftest" "$STUB_DIR/scancel.log")" = 4 ]'
    rc=0; out=$(sh "$me" run "$top/here.sh" 2>&1) || rc=$?
    expect 'none free: a step is refused, not run here' '[ "$rc" = 1 ] && ! echo "$out" | grep -q ran-here'
    unset GB_CI_SLURM_OVERFLOW
    fresh
    rc=0; out=$(STUB_FREE=none sh "$me" alloc sh 2>&1) || rc=$?
    expect 'no overflow: the two together wait GB_CI_SLURM_WAIT' '[ "$rc" = 1 ] && [ "$(sed -n 3p "$STUB_DIR/salloc.log")" = "debug,geop 300" ] && [ "$(wc -l < "$STUB_DIR/salloc.log")" -eq 3 ]'
    fresh
    rc=0; out=$(STUB_SALLOC=refuse sh "$me" alloc sh 2>&1) || rc=$?
    expect 'refused: alloc fails the job'               '[ "$rc" = 1 ] && [ ! -s "$GITHUB_ENV" ]'

    ## a node that cannot see the work directory: given back, the next
    ## ask made, and with none passing the job fails
    fresh
    rc=0; out=$(STUB_BLIND=1 sh "$me" alloc sh 2>&1) || rc=$?
    expect 'blind node: alloc fails the job'            '[ "$rc" = 1 ] && [ ! -s "$GITHUB_ENV" ]'
    expect 'blind node: alloc names the token'          'echo "$out" | grep -q "does not see"'
    expect 'blind node: each job is given back'         'grep -qx "42" "$STUB_DIR/scancel.log"'
    expect 'blind node: the next ask is made'           '[ "$(wc -l < "$STUB_DIR/salloc.log")" -eq 3 ]'

    ## a tool or a module the node lacks
    fresh
    rc=0; out=$(sh "$me" alloc sh no-such-tool-ci-slurm 2>&1) || rc=$?
    expect 'missing tool: alloc fails the job'          '[ "$rc" = 1 ] && [ ! -s "$GITHUB_ENV" ]'
    expect 'missing tool: alloc names it'               'echo "$out" | grep -q "no no-such-tool-ci-slurm on PATH"'
    fresh
    rc=0; out=$(sh "$me" alloc --import no_such_module_ci_slurm sh 2>&1) || rc=$?
    expect 'missing module: alloc fails the job'        '[ "$rc" = 1 ] && [ ! -s "$GITHUB_ENV" ]'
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
