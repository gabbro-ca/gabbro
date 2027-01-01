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
## all of them unplaced, are rerun, until GB_MACOS_HOURS hours (6) have
## passed since the run was made (until 2026-12-29, three reruns in
## all). a pass reruns once and does not wait: the end of the rerun
## starts the next pass (.github/workflows/macos-rerun.yml), so a rerun
## github leaves queued for an hour is looked at when it ends.
## everything goes through gh: nothing of the run is checked out or run.
##
## --dry-run says what a pass would do, changes nothing and exits 0.
## --ask is the same question from a job of the run itself, which
## wants to know whether the attempt it is in is about to be rerun
## (nightly.yml's report job files no issue on a yes): it exits 0 on a
## yes and 1 on a no. self-test takes each path against a stand-in gh.

set -eu

## the self-test's stand-in gh: its answers are files of STUB_DIR, as gh
## prints them after --jq. a rerun is written to rerun.log; with busy
## there, github refuses it as a run already running, and the run's
## attempt is then the one in busy.
stub_gh='#!/bin/sh
echo "$*" >> "$STUB_DIR/gh.log"
if [ -e "$STUB_DIR/down" ]; then
    echo "gh: the stub is down" >&2
    exit 1
fi
if [ "$1" = run ] && [ "$2" = rerun ]; then
    if [ -e "$STUB_DIR/busy" ]; then
        echo "run $3 cannot be rerun; This workflow is already running" >&2
        exit 1
    fi
    echo "$3" >> "$STUB_DIR/rerun.log"
    exit 0
fi
url=
now=no
for a in "$@"; do
    case $a in
        repos/*) url=$a ;;
        .run_attempt) now=yes ;;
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
        if [ "$now" = yes ]; then cat "$STUB_DIR/busy"; else cat "$STUB_DIR/info"; fi ;;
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
    chmod +x "$top/bin/gh"

    unset GB_MACOS_HOURS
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
    ## one attempt of run 7 as gh answers for it: the attempt, its jobs
    ## that are not green, the newest run of its group, and the minutes
    ## since the run was made
    night() {
        rm -rf "${STUB_DIR:?}"/*
        printf '%s\n' "$1" 11 schedule main owner/name "${4:-30}" > "$STUB_DIR/info"
        printf '%b' "$2"                                    > "$STUB_DIR/jobs"
        echo "${3:-7}"                                      > "$STUB_DIR/newest"
        echo "The job was $note even after multiple attempts" > "$STUB_DIR/notes.101"
    }
    ask() {
        rc=0
        out=$(sh "$me" owner/name 7 "$@" 2>&1) || rc=$?
    }
    reruns() {
        if [ -e "$STUB_DIR/rerun.log" ]; then wc -l < "$STUB_DIR/rerun.log"; else echo 0; fi
    }
    note='not acquired by Runner of type hosted'
    mac='101\tcancelled\t-\ttrue\n'         # a macos job github never placed
    red='102\tfailure\trunner-a\tfalse\n'   # a job that failed on a runner
    cut='103\tcancelled\t-\ttrue\n'         # a macos job a newer push cancelled

    ## asked: a yes is an attempt this script is about to rerun, and
    ## asking changes nothing
    night 1 "$mac"
    ask --ask
    expect 'asked, a first attempt with one unplaced macos job: yes' '[ "$rc" = 0 ]'
    expect 'asked: nothing is rerun'                                 '[ "$(reruns)" -eq 0 ]'
    night 1 "$mac$red"
    ask --ask
    expect 'asked, a failed job beside it: no'                       '[ "$rc" = 1 ]'
    night 1 "$cut"
    ask --ask
    expect 'asked, a macos job a newer push cancelled: no'           '[ "$rc" = 1 ]'
    night 1 ''
    ask --ask
    expect 'asked, a green attempt: no'                              '[ "$rc" = 1 ]'
    night 9 "$mac" 7 360
    ask --ask
    expect 'asked, six hours after the run was made: no'             '[ "$rc" = 1 ]'
    night 1 "$mac" 8
    ask --ask
    expect 'asked, a newer run of the group: no'                     '[ "$rc" = 1 ]'
    night 9 "$mac" 7 359
    ask --ask
    expect 'asked, the eighth rerun within six hours: yes'           '[ "$rc" = 0 ]'
    expect 'asked: nothing is rerun then either'                     '[ "$(reruns)" -eq 0 ]'
    night 1 "$mac"
    : > "$STUB_DIR/down"
    ask --ask
    expect 'asked, gh fails: not a yes'                              '[ "$rc" != 0 ]'

    ## a dry run says what a pass would do and exits 0 whatever that is
    night 1 "$mac"
    ask --dry-run
    expect 'dry run, an unplaced macos job: would rerun, exit 0'     '[ "$rc" = 0 ] && echo "$out" | grep -q "would rerun"'
    expect 'dry run: nothing is rerun'                               '[ "$(reruns)" -eq 0 ]'
    night 1 "$mac$red"
    ask --dry-run
    expect 'dry run, a failed job beside it: left alone, exit 0'     '[ "$rc" = 0 ] && echo "$out" | grep -q "other job"'

    ## a pass reruns once and does not wait on the rerun: the end of each
    ## attempt starts a pass of its own, for six hours
    night 1 "$mac"
    ask
    expect 'a pass: one rerun'                                       '[ "$rc" = 0 ] && [ "$(reruns)" -eq 1 ]'
    expect 'a pass: no wait on the rerun'                            '! grep -q "\.status" "$STUB_DIR/gh.log"'
    night 12 "$mac" 7 300
    ask
    expect 'a pass five hours in, at the twelfth attempt: one more'  '[ "$rc" = 0 ] && [ "$(reruns)" -eq 1 ]'
    night 13 "$mac" 7 360
    ask
    expect 'a pass six hours after the run was made: none'           '[ "$rc" = 0 ] && [ "$(reruns)" -eq 0 ]'
    night 13 "$mac" 7 100
    GB_MACOS_HOURS=1 ask
    expect 'a pass past a limit of one hour: none'                   '[ "$rc" = 0 ] && [ "$(reruns)" -eq 0 ]'
    night 1 "$mac$red"
    ask
    expect 'a pass: a run with a failed job is not rerun'            '[ "$rc" = 0 ] && [ "$(reruns)" -eq 0 ]'
    night 1 "$mac" 8
    ask
    expect 'a pass: a run a newer one replaced is not rerun'         '[ "$rc" = 0 ] && [ "$(reruns)" -eq 0 ]'
    night 1 "$mac"
    echo 2 > "$STUB_DIR/busy"
    ask
    expect 'a pass: a run someone else reran first is left to them'  '[ "$rc" = 0 ] && echo "$out" | grep -q "someone else"'
    night 1 "$mac"
    echo 1 > "$STUB_DIR/busy"
    ask
    expect 'a pass: a rerun refused for another reason fails'        '[ "$rc" != 0 ]'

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
hours=${GB_MACOS_HOURS:-6}       # [h] reruns stop this long after the run was made
left=0                           # exit status for a run left as it is
if [ "$mode" = --ask ]; then
    left=1
fi
note='not acquired by Runner of type hosted'

## the run's latest attempt, workflow, event, head branch, head
## repository, and the minutes since it was made, one to a line
run_info() {
    gh api "repos/$repo/actions/runs/$run" \
        --jq '.run_attempt, .workflow_id, .event, .head_branch, (.head_repository.full_name // "-"),
              ((now - (.created_at | fromdateiso8601)) / 60 | floor)'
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
if [ "$age" -ge $((hours * 60)) ]; then
    echo "macos rerun: run $run was made $age minutes ago and rerun $((att - 1)) times; past $hours hours it is left as it is"
    exit "$left"
fi
top=$(newest)
if [ "$top" != "$run" ]; then
    echo "macos rerun: run $run is replaced by run $top; left as it is"
    exit "$left"
fi
echo "macos rerun: run $run, attempt $att, jobs github left unplaced:" $ids
case $mode in
    --dry-run) echo "macos rerun: would rerun run $run (dry run)"; exit 0 ;;
    --ask)     echo "macos rerun: would rerun run $run (asked)";   exit 0 ;;
esac
## a rerun github refuses because the run is already running again
## was made by someone else first (a person, or a session's gh run
## rerun): that one is theirs, and its end starts the next pass
if ! gh run rerun "$run" --failed -R "$repo"; then
    now=$(gh api "repos/$repo/actions/runs/$run" --jq .run_attempt)
    if [ "$now" -gt "$att" ]; then
        echo "macos rerun: run $run is at attempt $now already, rerun by someone else; left to it"
        exit 0
    fi
    exit 1
fi
echo "macos rerun: run $run rerun; the end of attempt $((att + 1)) starts the next pass"
