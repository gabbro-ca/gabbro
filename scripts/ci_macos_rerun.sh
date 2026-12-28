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

## usage: sh scripts/ci_macos_rerun.sh <owner/repo> <run id> [--dry-run]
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

set -eu

[ $# -ge 2 ] || { echo "usage: $0 <owner/repo> <run id> [--dry-run]" >&2; exit 2; }
repo=$1
run=$2
dry=${3:-}
max=${GB_MACOS_RERUNS:-3}        # reruns of one run, in all
wait=${GB_MACOS_WAIT:-2400}      # [s] longest wait for one rerun
note='not acquired by Runner of type hosted'

## the run's latest attempt, workflow, event, head branch and head
## repository, one to a line, read once a pass
run_info() {
    gh api "repos/$repo/actions/runs/$run" \
        --jq '.run_attempt, .workflow_id, .event, .head_branch, (.head_repository.full_name // "-")'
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
    bad=$(failed)
    ids=$(unplaced "$bad")
    if [ -z "$ids" ]; then
        echo "macos rerun: run $run has no macos job that github left unplaced"
        exit 0
    fi
    nbad=$(printf '%s\n' "$bad" | grep -c .)
    nids=$(printf '%s\n' "$ids" | grep -c .)
    if [ "$nbad" -ne "$nids" ]; then
        echo "macos rerun: run $run has $((nbad - nids)) other job(s) failed or cancelled; left as it is, for a person to look at"
        exit 0
    fi
    if [ "$att" -gt "$max" ]; then
        echo "macos rerun: run $run was rerun $((att - 1)) times already; left as it is"
        exit 0
    fi
    top=$(newest)
    if [ "$top" != "$run" ]; then
        echo "macos rerun: run $run is replaced by run $top; left as it is"
        exit 0
    fi
    echo "macos rerun: run $run, attempt $att, jobs github left unplaced:" $ids
    if [ "$dry" = --dry-run ]; then
        echo "macos rerun: would rerun run $run (dry run)"
        exit 0
    fi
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
