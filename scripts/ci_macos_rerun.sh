#!/bin/sh
# reruns a ci run whose macos jobs github's hosted pool never placed.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

## usage: sh scripts/ci_macos_rerun.sh <owner/repo> <run id> [--dry-run | --ask]
##        sh scripts/ci_macos_rerun.sh self-test
##
## a job github could not place ends cancelled, with no runner and
## github's note "not acquired by Runner of type hosted" on its check.
## a job cancelled because a newer push superseded its run has no such
## note and is left alone, and so is a run that a newer run of its
## concurrency group (the same workflow and ref, whatever the event) has
## replaced: rerunning it would cancel the newer one. a run with another
## job failed or cancelled is left alone too, so a rerun never turns a
## real failure green. otherwise the run's failed and cancelled jobs,
## all of them unplaced, are rerun and waited on, up to GB_MACOS_RERUNS
## reruns of one run in all (3), each wait up to GB_MACOS_WAIT seconds
## (2400). everything goes through gh: nothing of the run is checked out
## or run.
##
## --dry-run says what a pass would do, changes nothing and exits 0.
## --ask is the same question from a job of the run itself, which
## wants to know whether the attempt it is in is about to be rerun
## (nightly.yml's report job files no issue on a yes): it exits 0 on a
## yes and 1 on a no. an attempt after the first was started by a pass
## that watches it for the wait and no longer, so there a yes also
## needs the attempt to be younger than the wait less five minutes.
## self-test takes each path against a stand-in gh.

set -eu

## the self-test's stand-in gh: its answers are files of STUB_DIR, as gh
## prints them after --jq. a rerun is the next attempt: the answers
## under next/ take the place of this attempt's, or the attempt goes up
## by one with the same jobs, a run github never places.
stub_gh='#!/bin/sh
echo "$*" >> "$STUB_DIR/gh.log"
if [ -e "$STUB_DIR/down" ]; then
    echo "gh: the stub is down" >&2
    exit 1
fi
if [ "$1" = run ] && [ "$2" = rerun ]; then
    echo "$3" >> "$STUB_DIR/rerun.log"
    if [ -d "$STUB_DIR/next" ]; then
        cp "$STUB_DIR/next/"* "$STUB_DIR/"
        rm -r "$STUB_DIR/next"
    else
        att=$(sed -n 1p "$STUB_DIR/info")
        { echo $((att + 1)); sed 1d "$STUB_DIR/info"; } > "$STUB_DIR/info.new"
        mv "$STUB_DIR/info.new" "$STUB_DIR/info"
    fi
    exit 0
fi
url=
status=no
for a in "$@"; do
    case $a in
        repos/*) url=$a ;;
        .status) status=yes ;;
    esac
done
case $url in
    */attempts/*/jobs*)
        cat "$STUB_DIR/jobs" ;;
    */check-runs/*/annotations)
        id=${url#*/check-runs/}
        cat "$STUB_DIR/notes.${id%/annotations}" 2>/dev/null || true ;;
    */actions/workflows/*/runs)
        cat "$STUB_DIR/newest" ;;
    */actions/runs/*)
        if [ "$status" = yes ]; then echo completed; else cat "$STUB_DIR/info"; fi ;;
    *)
        echo "gh stub: no answer for $*" >&2
        exit 1 ;;
esac
'

self_test() {
    me=$0
    top=$(mktemp -d "${TMPDIR:-/tmp}/ci_macos_rerun.XXXXXX")
    trap 'rm -rf "${top:?}"' EXIT
    mkdir "$top/bin" "$top/state"
    printf '%s' "$stub_gh"            > "$top/bin/gh"
    printf '#!/bin/sh\nexit 0\n'      > "$top/bin/sleep"
    chmod +x "$top/bin/"*

    unset GB_MACOS_RERUNS GB_MACOS_WAIT
    PATH=$top/bin:$PATH
    STUB_DIR=$top/state
    export PATH STUB_DIR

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
    ## one attempt of run 7 as gh answers for it: the attempt, its age in
    ## seconds, its jobs that are not green, the newest run of its group
    night() {
        rm -rf "${STUB_DIR:?}"/*
        printf '%s\n' "$1" 11 schedule main owner/name "$2" > "$STUB_DIR/info"
        printf '%b' "$3"                                    > "$STUB_DIR/jobs"
        echo "${4:-7}"                                      > "$STUB_DIR/newest"
        echo "The job was $note even after multiple attempts" > "$STUB_DIR/notes.101"
    }
    ask() {
        rc=0
        out=$(sh "$me" owner/name 7 "$@" 2>&1) || rc=$?
    }
    note='not acquired by Runner of type hosted'
    mac='101\tcancelled\t-\ttrue\n'         # a macos job github never placed
    red='102\tfailure\trunner-a\tfalse\n'   # a job that failed on a runner
    cut='103\tcancelled\t-\ttrue\n'         # a macos job a newer push cancelled

    ## asked: a yes is an attempt this script is about to rerun, and
    ## asking changes nothing
    night 1 900 "$mac"
    ask --ask
    expect 'asked, a first attempt with one unplaced macos job: yes' '[ "$rc" = 0 ]'
    expect 'asked: nothing is rerun'                                 '[ ! -e "$STUB_DIR/rerun.log" ]'
    night 1 99999 "$mac"
    ask --ask
    expect 'asked, a first attempt however old: yes'                 '[ "$rc" = 0 ]'
    night 1 900 "$mac$red"
    ask --ask
    expect 'asked, a failed job beside it: no'                       '[ "$rc" = 1 ]'
    night 1 900 "$cut"
    ask --ask
    expect 'asked, a macos job a newer push cancelled: no'           '[ "$rc" = 1 ]'
    night 1 900 ''
    ask --ask
    expect 'asked, a green attempt: no'                              '[ "$rc" = 1 ]'
    night 4 900 "$mac"
    ask --ask
    expect 'asked, three reruns made already: no'                    '[ "$rc" = 1 ]'
    night 1 900 "$mac" 8
    ask --ask
    expect 'asked, a newer run of the group: no'                     '[ "$rc" = 1 ]'
    night 2 900 "$mac"
    ask --ask
    expect 'asked, a rerun the pass still watches: yes'              '[ "$rc" = 0 ]'
    night 2 2100 "$mac"
    ask --ask
    expect 'asked, a rerun the pass has stopped watching: no'        '[ "$rc" = 1 ]'
    expect 'asked: nothing is rerun then either'                     '[ ! -e "$STUB_DIR/rerun.log" ]'
    night 1 900 "$mac"
    : > "$STUB_DIR/down"
    ask --ask
    expect 'asked, gh fails: not a yes'                              '[ "$rc" != 0 ]'

    ## a dry run says what a pass would do and exits 0 whatever that is
    night 1 900 "$mac"
    ask --dry-run
    expect 'dry run, an unplaced macos job: would rerun, exit 0'     '[ "$rc" = 0 ] && echo "$out" | grep -q "would rerun"'
    expect 'dry run: nothing is rerun'                               '[ ! -e "$STUB_DIR/rerun.log" ]'
    night 1 900 "$mac$red"
    ask --dry-run
    expect 'dry run, a failed job beside it: left alone, exit 0'     '[ "$rc" = 0 ] && echo "$out" | grep -q "other job"'

    ## a pass: the rerun github places ends it, and a run github never
    ## places is rerun three times and left
    night 1 900 "$mac"
    mkdir "$STUB_DIR/next"
    printf '%s\n' 2 11 schedule main owner/name 60 > "$STUB_DIR/next/info"
    : > "$STUB_DIR/next/jobs"
    ask
    expect 'a pass: one rerun, then a green attempt ends it'         '[ "$rc" = 0 ] && [ "$(wc -l < "$STUB_DIR/rerun.log")" -eq 1 ]'
    night 1 900 "$mac"
    ask
    expect 'a pass: three reruns of a run github never places'       '[ "$rc" = 0 ] && [ "$(wc -l < "$STUB_DIR/rerun.log")" -eq 3 ]'
    night 1 900 "$mac$red"
    ask
    expect 'a pass: a run with a failed job is not rerun'            '[ "$rc" = 0 ] && [ ! -e "$STUB_DIR/rerun.log" ]'

    echo "ci_macos_rerun self-test: $((checks - fails)) of $checks checks passed"
    [ "$fails" -eq 0 ]
}

if [ "${1:-}" = self-test ]; then
    self_test
    exit
fi

[ $# -ge 2 ] || { echo "usage: $0 <owner/repo> <run id> [--dry-run | --ask]" >&2; exit 2; }
repo=$1
run=$2
mode=${3:-}
max=${GB_MACOS_RERUNS:-3}        # reruns of one run, in all
wait=${GB_MACOS_WAIT:-2400}      # [s] longest wait for one rerun
slack=300                        # [s] what an asked yes keeps of it
left=0                           # exit status for a run left as it is
if [ "$mode" = --ask ]; then
    left=1
fi
note='not acquired by Runner of type hosted'

## the run's latest attempt, workflow, event, head branch, head
## repository and the attempt's age in seconds, one to a line, read
## once a pass
run_info() {
    gh api "repos/$repo/actions/runs/$run" \
        --jq '.run_attempt, .workflow_id, .event, .head_branch, (.head_repository.full_name // "-"),
              ((now - ((.run_started_at // .created_at) | fromdate)) | floor)'
}

## the jobs of the run's latest attempt that failed or were cancelled
failed() {
    gh api --paginate "repos/$repo/actions/runs/$run/attempts/$att/jobs?per_page=100" \
        --jq '.jobs[] | select(.conclusion == "failure" or .conclusion == "cancelled"
              or .conclusion == "timed_out" or .conclusion == "startup_failure")
              | [.id, .conclusion, (if (.runner_name // "") == "" then "-" else .runner_name end),
                 (any(.labels[]; startswith("macos")) | tostring)] | @tsv'
}

## of those, the macos jobs that no runner took
unplaced() {
    printf '%s\n' "$1" | while IFS="$(printf '\t')" read -r id con rn mac; do
        [ -n "$id" ] && [ "$con" = cancelled ] && [ "$rn" = - ] && [ "$mac" = true ] || continue
        if gh api "repos/$repo/check-runs/$id/annotations" --jq '.[].message' | grep -q "$note"; then
            echo "$id"
        fi
    done
}

## the newest run of the same concurrency group: the workflows group on
## workflow and ref, so a push, a dispatch and a schedule on one branch
## share a group, and a pull request's runs have one of their own
newest() {
    pr=false
    [ "$ev" = pull_request ] && pr=true
    gh api -X GET "repos/$repo/actions/workflows/$wf/runs" -f branch="$br" -F per_page=30 \
        --jq "[.workflow_runs[] | select(.head_repository.full_name == \"$hr\"
              and ((.event == \"pull_request\") == $pr)) | .id] | max"
}

while :; do
    info=$(run_info)
    att=$(printf '%s\n' "$info" | sed -n 1p)
    wf=$(printf '%s\n' "$info" | sed -n 2p)
    ev=$(printf '%s\n' "$info" | sed -n 3p)
    br=$(printf '%s\n' "$info" | sed -n 4p)
    hr=$(printf '%s\n' "$info" | sed -n 5p)
    age=$(printf '%s\n' "$info" | sed -n 6p)
    bad=$(failed)
    ids=$(unplaced "$bad")
    if [ -z "$ids" ]; then
        echo "macos rerun: run $run has no macos job that github left unplaced"
        exit "$left"
    fi
    nbad=$(printf '%s\n' "$bad" | grep -c .)
    nids=$(printf '%s\n' "$ids" | grep -c .)
    if [ "$nbad" -ne "$nids" ]; then
        echo "macos rerun: run $run has $((nbad - nids)) other job(s) failed or cancelled; left as it is, for a person to look at"
        exit "$left"
    fi
    if [ "$att" -gt "$max" ]; then
        echo "macos rerun: run $run was rerun $((att - 1)) times already; left as it is"
        exit "$left"
    fi
    top=$(newest)
    if [ "$top" != "$run" ]; then
        echo "macos rerun: run $run is replaced by run $top; left as it is"
        exit "$left"
    fi
    if [ "$mode" = --ask ] && [ "$att" -gt 1 ] && [ "$age" -ge $((wait - slack)) ]; then
        echo "macos rerun: run $run, attempt $att, began $age s ago; the pass that started it has stopped watching"
        exit 1
    fi
    echo "macos rerun: run $run, attempt $att, jobs github left unplaced:" $ids
    case $mode in
        --dry-run) echo "macos rerun: would rerun run $run (dry run)"; exit 0 ;;
        --ask)     echo "macos rerun: would rerun run $run (asked)";   exit 0 ;;
    esac
    gh run rerun "$run" --failed -R "$repo"

    ## wait for the rerun to finish, then look at its jobs again
    sleep 30
    t=0
    while [ "$(gh api "repos/$repo/actions/runs/$run" --jq .status)" != completed ]; do
        if [ "$t" -ge "$wait" ]; then
            echo "macos rerun: run $run still going after $wait s; left to finish"
            exit 0
        fi
        sleep 60
        t=$((t + 60))
    done
done
