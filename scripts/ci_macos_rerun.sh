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
## note and is left alone, and so is a run that a newer run of the same
## workflow, event and head has replaced: rerunning it would cancel the
## newer one through the workflows' concurrency groups. otherwise the
## run's failed and cancelled jobs are rerun and waited on, up to
## GB_MACOS_RERUNS reruns of one run in all (3), each wait up to
## GB_MACOS_WAIT seconds (2400). everything goes through gh: nothing of
## the run is checked out or run.

set -eu

[ $# -ge 2 ] || { echo "usage: $0 <owner/repo> <run id> [--dry-run]" >&2; exit 2; }
repo=$1
run=$2
dry=${3:-}
max=${GB_MACOS_RERUNS:-3}        # reruns of one run, in all
wait=${GB_MACOS_WAIT:-2400}      # [s] longest wait for one rerun
note='not acquired by Runner of type hosted'

## the macos jobs of the run's latest attempt that no runner took
unplaced() {
    att=$(gh api "repos/$repo/actions/runs/$run" --jq .run_attempt)
    gh api --paginate "repos/$repo/actions/runs/$run/attempts/$att/jobs?per_page=100" \
        --jq '.jobs[] | select(.conclusion == "cancelled" and (.runner_name // "") == ""
              and any(.labels[]; startswith("macos"))) | .id' |
    while read -r id; do
        if gh api "repos/$repo/check-runs/$id/annotations" --jq '.[].message' | grep -q "$note"; then
            echo "$id"
        fi
    done
}

## the newest run of the same workflow, event and head
newest() {
    wf=$(gh api "repos/$repo/actions/runs/$run" --jq .workflow_id)
    ev=$(gh api "repos/$repo/actions/runs/$run" --jq .event)
    br=$(gh api "repos/$repo/actions/runs/$run" --jq .head_branch)
    hr=$(gh api "repos/$repo/actions/runs/$run" --jq .head_repository.full_name)
    gh api -X GET "repos/$repo/actions/workflows/$wf/runs" -f event="$ev" -f branch="$br" -F per_page=30 \
        --jq "[.workflow_runs[] | select(.head_repository.full_name == \"$hr\") | .id] | max"
}

while :; do
    ids=$(unplaced)
    if [ -z "$ids" ]; then
        echo "macos rerun: run $run has no macos job that github left unplaced"
        exit 0
    fi
    att=$(gh api "repos/$repo/actions/runs/$run" --jq .run_attempt)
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
