#!/bin/sh
# end-to-end check of the built tools: the multicall dispatch, both argument grammars, and the values each tool reports.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, August 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

# end-to-end check of the built tools: the multicall dispatch, both
# argument grammars, and the values each tool reports. references are
# arithmetic done here in the test, never the output of another
# implementation, so this runs in ci (PLAN.md sect. 5.5).
#
# usage: tools_smoke.sh <build-dir> <prefix> <scratch-dir> <project-name>
#
# the project name is passed in rather than written here: it is derived
# from meta/project.toml by the build, and gate 9b keeps it that way.
#
# needs a posix shell and the built tools, nothing else: the makefile
# promises a build with a compiler and make alone, and the tests it
# runs must not quietly add a dependency to that. python3, when
# present, enables the checks that parse json output; when absent they
# are skipped and counted out loud rather than failed or hidden.

set -u

PY=$(command -v python3 || true)
## a stage whose reader has gone (the tool after it refused, or head
## had its line) is ended by SIGPIPE without a word while the signal
## has its default action. slurm starts its tasks with SIGPIPE
## ignored, the linux ci legs ran make test so, and a shell cannot
## restore a signal ignored when it started (posix): a stage that is
## not a tool of the launcher (printf, sed, cat) then says "Broken
## pipe" on stderr, which the guard below counts against the check
## (issue #312); the launcher's own tools give the signal its default
## action back themselves (issue #418). so the script runs itself once
## more with SIGPIPE at its default action and unblocked, through
## python3 when there is one; python ignores SIGPIPE and SIGXFSZ as it
## starts, so both go back to their default before the exec. without
## python3 the guard names the line such a stage printed.
if [ -z "${TOOLS_SMOKE_SIGPIPE:-}" ] && [ -n "$PY" ] && [ -f "$0" ] \
    && "$PY" -c '' > /dev/null 2>&1; then
    TOOLS_SMOKE_SIGPIPE=default
    export TOOLS_SMOKE_SIGPIPE
    exec "$PY" -c 'import os, signal, sys
for sig in (signal.SIGPIPE, signal.SIGXFSZ):
    signal.signal(sig, signal.SIG_DFL)
signal.pthread_sigmask(signal.SIG_UNBLOCK, [signal.SIGPIPE])
os.execvp(sys.argv[1], sys.argv[1:])' sh "$0" "$@"
fi
## the standard input this script was started with is a terminal at a
## prompt, a pipe under ci and /dev/null in a batch job, and a tool
## that reads no stdin still looks at it: cat, add and interleave say
## when a pipe or a file is there and no - names it (issue #248). so
## every tool below starts on /dev/null, as a flow starts its first
## stage, unless its check gives it an input.
exec < /dev/null
## the python-backed tools need numpy; a python without it skips
## their checks out loud, so that `make test` stays true to the
## readme's "no python needed".
PYNP=
if [ -n "$PY" ] && "$PY" -c 'import numpy' >/dev/null 2>&1; then
    PYNP=$PY
fi

PREFIX=$2
WORK=$3
NAME=$4

rm -rf "$WORK"
mkdir -p "$WORK"

# some checks below run from inside the scratch directory, so neither
# path may stay relative to wherever make was invoked.
BUILD=$(cd "$1" && pwd)
WORK=$(cd "$WORK" && pwd)
GB=$BUILD/$PREFIX

# where the tools put the binary of a named output: the mirror under
# this scratch root. binof reads the answer back from a header, so no
# expectation below spells the mirror out.
mkdir -p "$WORK/datapath"
GB_DATAPATH=$(cd "$WORK/datapath" && pwd -P)
export GB_DATAPATH

binof() {
    "$GB"in "$1" | sed -n 's/^ *in="\(.*\)"$/\1/p'
}

fail=0
checks=0
skips=0

# a stage of a check's pipe that refuses prints on a stderr the check
# does not redirect, while the exit status the check holds may still
# match (issue #312). so the script's stderr goes to a file, its own
# lines to fd 3, and a check after which the file is not empty fails,
# naming what was printed.
exec 3>&2 2>> "$WORK/stray.err"

check() {
    # check <name> <expected> <actual>
    checks=$((checks + 1))
    if [ "$2" != "$3" ]; then
        printf 'FAIL %s\n  expected: %s\n  actual:   %s\n' "$1" "$2" "$3" >&3
        fail=$((fail + 1))
    fi
    if [ -s "$WORK/stray.err" ]; then
        printf 'FAIL %s\n  a stage printed on a stderr no check reads:\n' "$1" >&3
        sed 's/^/    /' "$WORK/stray.err" >&3
        : > "$WORK/stray.err"
        fail=$((fail + 1))
    fi
}

refuses() {
    # refuses <name> <first words> <input> <tool> [args...]: the tool
    # on the input exits 1, leaves no output behind, and its message
    # starts with the words.
    _name=$1; _words=$2; _in=$3; _tool=$4
    shift 4
    rm -f "$WORK/refused.rsf"
    "$GB$_tool" "$@" out="$WORK/refused.rsf" < "$_in" \
        > /dev/null 2> "$WORK/refused.err"
    _rc=$?
    if [ -e "$WORK/refused.rsf" ]; then _left=left; else _left=absent; fi
    check "$_name" "1 absent $_words" \
        "$_rc $_left $(head -n 1 "$WORK/refused.err" | cut -c 1-${#_words})"
}

## what the guard stands on: a writer whose reader has gone ends
## without a word. spike writes 4 MB, more than a pipe holds, to a
## reader that reads nothing, so every run meets the case.
check "a writer whose reader has gone ends without a word" "" \
    "$( ("$GB"spike n1=1000000 | true) 2>&1)"

## the same pipe started with SIGPIPE ignored, as every task of a
## slurm job is: the launcher gives the signal its default action
## back as a tool starts, so the writer is ended by it there too,
## by link and by name, and says nothing (issue #418).
check "a writer started with SIGPIPE ignored ends without a word" "" \
    "$( (trap '' PIPE; "$GB"spike n1=1000000 | true) 2>&1)"
check "and is ended by the signal, by link and by name" "141 141" \
    "$( (trap '' PIPE
         { "$GB"spike  n1=1000000; echo $? > "$WORK/sigpipe_link.rc"; } | true
         { "$GB" spike n1=1000000; echo $? > "$WORK/sigpipe_name.rc"; } | true
        ) > /dev/null 2>&1
        echo "$(cat "$WORK/sigpipe_link.rc") $(cat "$WORK/sigpipe_name.rc")")"


# a 3x2 file of known values, written by hand so the expectations below
# are arithmetic and not another program's opinion. the binary is the
# six float32 values 1.0 through 6.0, little-endian, spelled out in
# octal so the fixture needs no interpreter.
printf '\000\000\200\077\000\000\000\100\000\000\100\100' >  "$WORK/a.rsf@"
printf '\000\000\200\100\000\000\240\100\000\000\300\100' >> "$WORK/a.rsf@"
printf 'n1=3\nd1=0.5\no1=-1\nlabel1="Time"\nunit1="s"\nn2=2\nd2=2\no2=0\nesize=4\ndata_format="native_float"\nin="a.rsf@"\n' \
    > "$WORK/a.rsf"

# ---- in ------------------------------------------------------------
check "in first line" \
    "$WORK/a.rsf:" \
    "$("$GB"in "$WORK/a.rsf" | sed -n 1p)"

check "in shape line" \
    '    n1=3           d1=0.5         o1=-1         label1="Time" unit1="s" ' \
    "$("$GB"in "$WORK/a.rsf" | sed -n 4p)"

check "in counts" \
    "$(printf '\t6 elements 24 bytes')" \
    "$("$GB"in "$WORK/a.rsf" | sed -n 6p)"

# reading the header on stdin names the stream, not a path. a relative
# in= has nothing but the working directory to resolve against once the
# header arrives on a pipe, so this case is run from the file's own
# directory, which is the only place it can mean anything.
check "in via stdin" "in:" \
    "$(cd "$WORK" && "$GB"in < a.rsf | sed -n 1p)"
check "in via stdin resolves a relative binary" "6" \
    "$(cd "$WORK" && "$GB"attr want=total < a.rsf)"

# a redirected stream still has a file behind it, so a relative binary
# resolves against that file's directory rather than the caller's.
mkdir -p "$WORK/sub"
cp "$WORK/a.rsf" "$WORK/a.rsf@" "$WORK/sub/"
check "redirect resolves against the stream's own directory" "6" \
    "$("$GB"attr want=total < "$WORK/sub/a.rsf")"
check "named argument still resolves too" "6" \
    "$("$GB"attr want=total "$WORK/sub/a.rsf")"
# a pipe has no path to recover, so this one legitimately cannot resolve.
check "a pipe with no resolvable binary fails cleanly" "1" \
    "$(cat "$WORK/sub/a.rsf" | "$GB"attr want=total > /dev/null 2>&1; echo $?)"

# the multicall binary and the symlink are the same code path.
check "multicall dispatch" \
    "$("$GB"in "$WORK/a.rsf")" \
    "$("$GB" in "$WORK/a.rsf")"

# a flag must not swallow the filename after it.
check "in --json takes no value" "6" \
    "$("$GB"in --json "$WORK/a.rsf" | tr ',' '\n' | sed -n 's/.*"elements":\(.*\)/\1/p')"
# the text report rounds through single precision the way the reference
# tool does; json carries the stored value, exact.
check "in json keeps full precision" "0.5" \
    "$("$GB"in --json "$WORK/a.rsf" | tr ',{' '\n\n' | sed -n 's/^"d":\(.*\)/\1/p' | head -1)"

# a header distinguishes -0 from 0, and a json integer -0 does not: a
# strict parser reads it back as the int 0 with the sign gone. so the
# signed zero goes out in the fractional form, and the non-numeric
# tokens go out as strings. the cross-check cannot see any of this,
# since |0 - (-0.0)| is 0 under every tolerance.
printf 'n1=3\nd1=-0\no1=inf\nn2=2\nd2=abc\no2=0\nesize=4\ndata_format="native_float"\nin="a.rsf@"\n' \
    > "$WORK/tokens.rsf"
if [ -n "$PY" ]; then
check "in --json keeps the sign of a negative zero" "True" \
    "$("$GB"in --json "$WORK/tokens.rsf" 2> /dev/null | python3 -c \
       'import json,math,sys
print(math.copysign(1.0, json.load(sys.stdin)["axes"][0]["d"]) < 0)')"
check "in --json emits a non-finite token as a string" "inf" \
    "$("$GB"in --json "$WORK/tokens.rsf" 2> /dev/null | python3 -c \
       'import json,sys; print(json.load(sys.stdin)["axes"][0]["o"])')"
check "in --json emits a bare token as a string" "abc" \
    "$("$GB"in --json "$WORK/tokens.rsf" 2> /dev/null | python3 -c \
       'import json,sys; print(json.load(sys.stdin)["axes"][1]["d"])')"
else
    skips=$((skips + 3))
fi
# the bare token reads as the default, d2=1, and the reader says so in
# one line on stderr: the file, the key, the token, the default (issue
# #373). -0 and inf are numbers and earn no line; the exit is still 0.
check "in says that d2=abc reads as the default, once, at exit 0" \
    "in: note: '$WORK/tokens.rsf' has d2=abc, which is not a number, so it reads as the default, d2=1; 0" \
    "$("$GB"in "$WORK/tokens.rsf" 2>&1 > /dev/null | sed 's/; a number is written.*/;/' | tr '\n' ' '
       "$GB"in "$WORK/tokens.rsf" > /dev/null 2>&1; echo $?)"

# a file whose binary is missing is described, not merely refused: the
# report goes to stdout, the complaint to stderr, and the status still
# says the file is unusable.
printf 'n1=3\nesize=4\ndata_format="native_float"\nin="gone.rsf@"\n' \
    > "$WORK/broken.rsf"
check "broken file still reports its shape" \
    "$(printf '\t3 elements 12 bytes')" \
    "$("$GB"in "$WORK/broken.rsf" 2>/dev/null | sed -n 5p)"
check "broken file complains on stderr" "1" \
    "$("$GB"in "$WORK/broken.rsf" 2>&1 >/dev/null | grep -c 'cannot read binary')"
check "broken file exits nonzero" "1" \
    "$("$GB"in "$WORK/broken.rsf" >/dev/null 2>&1; echo $?)"

# a binary that is present but the wrong size is caught as well.
cp "$WORK/a.rsf" "$WORK/short.rsf"
sed 's/in="a.rsf@"/in="short.rsf@"/' "$WORK/a.rsf" > "$WORK/short.rsf"
head -c 8 "$WORK/a.rsf@" > "$WORK/short.rsf@"
check "truncated binary is caught" "1" \
    "$("$GB"in "$WORK/short.rsf" 2>&1 >/dev/null | grep -c 'header declares')"

# and not only by in: every data-reading tool must refuse it, or dd
# and cp propagate a binary shorter than its own header claims and
# exit 0, which is how the corruption was found spreading.
check "dd refuses a truncated binary" "1" \
    "$("$GB"dd type=int "$WORK/short.rsf" "$WORK/short_out.rsf" \
       >/dev/null 2>&1; echo $?)"
check "dd wrote nothing from it" "absent" \
    "$(test -e "$WORK/short_out.rsf" && echo present || echo absent)"
check "cp refuses a truncated binary" "1" \
    "$("$GB"cp "$WORK/short.rsf" "$WORK/short_cp.rsf" \
       >/dev/null 2>&1; echo $?)"
check "attr refuses a truncated binary" "1" \
    "$("$GB"attr want=mean "$WORK/short.rsf" >/dev/null 2>&1; echo $?)"
check "and names the file, as in does" "1" \
    "$("$GB"attr want=mean "$WORK/short.rsf" 2>&1 >/dev/null \
       | grep -cF "attr: $WORK/short.rsf: binary holds 8 bytes, header declares 24")"
"$GB"spike n1=6 pack=y > "$WORK/pk_full.rsf"
head -c $(( $(wc -c < "$WORK/pk_full.rsf") - 8 )) "$WORK/pk_full.rsf" > "$WORK/pk_short.rsf"
check "a short packed file is named too" "1" \
    "$("$GB"attr want=mean "$WORK/pk_short.rsf" 2>&1 >/dev/null \
       | grep -cF "attr: $WORK/pk_short.rsf: packed binary holds 16 bytes, header declares 24")"
check "the refusal says why" "1" \
    "$("$GB"dd type=int "$WORK/short.rsf" "$WORK/short_out.rsf" \
       2>&1 >/dev/null | grep -c 'header declares')"

# a header no tool could act on is refused at open, on a pipe as on a
# file, and the refusal names the axis or the key: before this, `in`
# printed "-1 elements" for a negative n on a pipe and exited 0, a raw
# copy moved eight bytes per element under a header saying esize=4,
# and a header past the cap was reported as a missing in= key.
SEP=$(printf '\014\014\004')
neg_hdr() {
    printf 'n1=-20\nn2=6\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP"
    head -c 480 /dev/zero
}
check "in refuses a negative n on a pipe" "1" \
    "$(neg_hdr | "$GB"in >/dev/null 2>&1; echo $?)"
check "the refusal names the axis" "1" \
    "$(neg_hdr | "$GB"in 2>&1 >/dev/null | grep -c 'axis 1 has n=-20')"
check "attr refuses a negative n on a pipe" "1" \
    "$(neg_hdr | "$GB"attr want=total >/dev/null 2>&1; echo $?)"
check "an overflowing shape is refused on a pipe" "1" \
    "$(printf 'n1=70000\nn2=70000\nn3=70000\nn4=70000\nn5=70000\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" \
       | "$GB"in 2>&1 >/dev/null | grep -c 'overflows')"
check "an n that is not a count is refused" "1" \
    "$(printf 'n1=5abc\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" \
       | "$GB"in 2>&1 >/dev/null | grep -c 'axis 1 has n=5abc')"
check "an esize the format does not have is refused" "1" \
    "$( (printf 'n1=8\nn2=2\nesize=8\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP"; head -c 128 /dev/zero) \
       | "$GB"window f1=1 n1=2 2>&1 >/dev/null | grep -c 'esize=8 disagrees with native_float')"
check "a NUL byte in the header is refused by name" "1" \
    "$( (printf 'n1=3'; printf '\000'; printf '9\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP") \
       | "$GB"in 2>&1 >/dev/null | grep -c 'NUL byte')"
check "a header past the cap is refused naming the cap" "1" \
    "$( (awk 'BEGIN { for (i = 0; i < 18000; i++) print "# hhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhh" }'; \
         printf 'n1=3\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP") \
       | "$GB"in 2>&1 >/dev/null | grep -c 'exceeds 1 MiB')"
# an ascii body shorter than the header declares cannot be measured at
# open; the read that meets the end refuses, so dd never propagates it.
printf 'n1=3\nn2=2\nesize=4\ndata_format="ascii_float"\nin="stdin"\n\n%s1 2 3 4\n' "$SEP" \
    > "$WORK/ascii_short.rsf"
check "dd refuses a short ascii body" "1" \
    "$("$GB"dd data_format=native_float "$WORK/ascii_short.rsf" "$WORK/ascii_short_out.rsf" \
       >/dev/null 2>&1; echo $?)"
check "the refusal counts the elements" "1" \
    "$("$GB"dd data_format=native_float "$WORK/ascii_short.rsf" "$WORK/ascii_short_out.rsf" \
       2>&1 >/dev/null | grep -c 'holds 4 elements, header declares 6')"
check "attr refuses a short ascii body" "1" \
    "$("$GB"attr want=total "$WORK/ascii_short.rsf" >/dev/null 2>&1; echo $?)"

# a secondary output (trendout=, maskout=, keepout=, rmsout=, foldout=,
# stackout=, qout=) is held to the same rule as the primary one: naming
# the input truncated it while it was read, naming the output put two
# handles on one file, and an empty name was accepted. all refused
# before any output exists.
"$GB"spike n1=100 pack=y > "$WORK/sec_in.rsf"
cp "$WORK/sec_in.rsf" "$WORK/sec_in.bak"
check "detrend refuses trendout= naming the input" "1" \
    "$("$GB"detrend knot=10 smooth=0 trendout="$WORK/sec_in.rsf" "$WORK/sec_in.rsf" "$WORK/sec_out.rsf" \
       >/dev/null 2>&1; echo $?)"
check "the input is untouched" "same" \
    "$(cmp -s "$WORK/sec_in.rsf" "$WORK/sec_in.bak" && echo same || echo changed)"
check "detrend wrote no output from it" "absent" \
    "$(test -e "$WORK/sec_out.rsf" && echo present || echo absent)"
check "eventmask refuses maskout= naming the output" "1" \
    "$("$GB"eventmask len=0 pct=25 ramp=0 maskout="$WORK/sec_out.rsf" "$WORK/sec_in.rsf" "$WORK/sec_out.rsf" \
       >/dev/null 2>&1; echo $?)"
check "pickpanel refuses an empty qout=" "1" \
    "$("$GB"spike n1=8 n2=4 | "$GB"pickpanel qout= out="$WORK/sec_q.rsf" pack=y >/dev/null 2>&1; echo $?)"
check "pickpanel wrote nothing from it" "absent" \
    "$(test -e "$WORK/sec_q.rsf" && echo present || echo absent)"
check "winselect refuses keepout= naming -o" "1" \
    "$("$GB"winselect keep=50 keepout="$WORK/sec_w.rsf" -o "$WORK/sec_w.rsf" < "$WORK/sec_in.rsf" \
       >/dev/null 2>&1; echo $?)"

# the writer holds its own header to the reader's cap: an input whose
# history sits just under 1 MiB reads, and the tool that would push it
# past the cap with its own stamp refuses, naming the history, instead
# of writing a header every reader then cuts at in=.
awk 'BEGIN { for (i = 0; i < 16382; i++) print "# hhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhhh";
             print "# hhhhhhhhhhhhhhhhhhhhhhhhhhhhhh" }' > "$WORK/cap_in.rsf"
printf 'n1=3\nn2=2\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" >> "$WORK/cap_in.rsf"
head -c 24 /dev/zero >> "$WORK/cap_in.rsf"
check "a header just under the cap reads" "6" \
    "$("$GB"attr want=total "$WORK/cap_in.rsf")"
check "clip refuses to push it past the cap" "1" \
    "$("$GB"clip clip=0.5 "$WORK/cap_in.rsf" "$WORK/cap_out.rsf" pack=y >/dev/null 2>&1; echo $?)"
check "the refusal names the cap and the history" "1" \
    "$("$GB"clip clip=0.5 "$WORK/cap_in.rsf" "$WORK/cap_out.rsf" pack=y 2>&1 >/dev/null \
       | grep -c 'past the 1 MiB cap: its 16384 history lines')"

# a refusal after the output was opened removes it: before this, a
# streaming tool whose input ended early exited 1 with the truncated
# output on disk, a whole-cube tool left an empty header, and a side
# output that could not be created was found after the main one was
# complete. nothing is left, whichever route.
"$GB"spike n1=1000 n2=60 pack=y > "$WORK/trunc_full.rsf"
head -c 100000 "$WORK/trunc_full.rsf" > "$WORK/trunc_half.rsf"
for t in add bandpass cat cut detrend fft1 headermath pad window segment stack transp math; do
    case $t in
        bandpass)   args="fhi=60" ;;
        cat)        args="axis=2" ;;
        cut)        args="f1=0 n1=3" ;;
        detrend)    args="knot=1 smooth=0" ;;
        headermath) args="expr=N+1" ;;
        pad)        args="end1=1" ;;
        window)     args="f1=1 n1=2" ;;
        segment)    args="len=2 hop=1" ;;
        stack)      args="axis=2" ;;
        transp)     args="plane=12" ;;
        math)       args="result=input" ;;
        *)          args="" ;;
    esac
    # through cat, so the stream cannot be measured at open and the
    # end is met only after the output exists.
    check "$t on a half-delivered pipe exits 1" "1" \
        "$(cat "$WORK/trunc_half.rsf" | "$GB"$t $args - pack=y -o "$WORK/trunc_$t.rsf" >/dev/null 2>&1; echo $?)"
    check "$t says the input ended early" "1" \
        "$(cat "$WORK/trunc_half.rsf" | "$GB"$t $args - pack=y -o "$WORK/trunc_$t.rsf" 2>&1 >/dev/null | grep -c 'ended early')"
    check "$t left nothing behind" "absent" \
        "$(test -e "$WORK/trunc_$t.rsf" && echo present || echo absent)"
done
# a file input: window seeks past the rows it drops, so a short file whose
# kept row is present would pass unseen; the open measures the binary
# against the header first, and refuses.
check "window on a half-delivered file, kept row present, is refused at open" "1" \
    "$("$GB"window f1=1 n1=2 n2=1 "$WORK/trunc_half.rsf" pack=y -o "$WORK/trunc_seek.rsf" 2>&1 >/dev/null | grep -c 'header declares')"
check "window on a half-delivered file left nothing behind" "absent" \
    "$(test -e "$WORK/trunc_seek.rsf" && echo present || echo absent)"
check "a half-delivered pipe through a redirect leaves nothing" "absent" \
    "$(cat "$WORK/trunc_half.rsf" | "$GB"add - pack=y > "$WORK/trunc_redir.rsf" 2>/dev/null; \
       test -e "$WORK/trunc_redir.rsf" && echo present || echo absent)"
check "a split output discarded takes its binary too" "absent" \
    "$(cat "$WORK/trunc_half.rsf" | "$GB"add - -o "$WORK/trunc_split.rsf" >/dev/null 2>&1; \
       find "$GB_DATAPATH" -name 'trunc_split*' | grep -c . | sed 's/^[1-9].*/present/; s/^0$/absent/')"
check "clip past the cap leaves nothing" "absent" \
    "$("$GB"clip clip=0.5 "$WORK/cap_in.rsf" "$WORK/cap_out.rsf" pack=y >/dev/null 2>&1; \
       test -e "$WORK/cap_out.rsf" && echo present || echo absent)"
# a binary that cannot be created: one header, then none.
mkdir -p "$WORK/nobin.rsf@"
check "a binary that cannot be created is a refusal" "1" \
    "$("$GB"spike n1=5 binary=beside "$WORK/nobin.rsf" >/dev/null 2>&1; echo $?)"
check "and its header is removed" "absent" \
    "$(test -e "$WORK/nobin.rsf" && echo present || echo absent)"
# a binary is created by its own name and never through a symbolic
# link (outside review 2026-12-01): the mirror's path can be told in
# advance, so a link planted at <GB_DATAPATH>/<dir>/<name>@ under a
# root someone else can write to had its target overwritten. the link
# is refused by name, what it points at is untouched and no header is
# left; the same for a link in place of one of the mirror's
# directories.
"$GB"spike n1=4 out="$WORK/lnk_probe.rsf"
LNKDIR=$(dirname "$(binof "$WORK/lnk_probe.rsf")")
printf 'precious\n' > "$WORK/lnk_victim.txt"
ln -s "$WORK/lnk_victim.txt" "$LNKDIR/lnk_t.rsf@"
check "a link planted at the binary's path is refused, by name" "1 1" \
    "$("$GB"spike n1=4 out="$WORK/lnk_t.rsf" >/dev/null 2>"$WORK/lnk.err"; echo $?) $(grep -c 'is a symbolic link, and a binary is never written through one' "$WORK/lnk.err")"
check "what the link points at is untouched, and no header is left" "precious absent" \
    "$(cat "$WORK/lnk_victim.txt") $(test -e "$WORK/lnk_t.rsf" && echo present || echo absent)"
mkdir -p "$WORK/lnk_sub" "$WORK/lnk_else"
ln -s "$WORK/lnk_else" "$LNKDIR/lnk_sub"
check "a link in place of a directory of the mirror is refused" "1 1 0" \
    "$("$GB"spike n1=4 out="$WORK/lnk_sub/u.rsf" >/dev/null 2>"$WORK/lnk.err"; echo $?) $(grep -c 'under GB_DATAPATH is a symbolic link' "$WORK/lnk.err") $(ls "$WORK/lnk_else" | wc -l | tr -d ' ')"
rm -f "$LNKDIR/lnk_t.rsf@" "$LNKDIR/lnk_sub"
# `>>` onto a file that holds something: the file is the user's and
# not the run's. a tool that writes a header refuses to append it
# there, before it writes a byte, whether the run would have failed
# or not (it was unlinked on a failure: `echo precious > keep.txt;
# ... | put >> keep.txt` lost keep.txt; and on a success the header
# followed the user's bytes, which no reader takes). `>>` onto a new
# or an empty file is an ordinary output, a tool that writes text
# appends as before, and a line an earlier command of the same
# redirect wrote is kept when the run fails. `>` onto a name of the
# run's own still leaves nothing, as checked above.
printf 'precious\n' > "$WORK/app_keep.txt"
check "a failed run appending to a file leaves it exactly as it was" "1 precious 9" \
    "$(cat "$WORK/trunc_half.rsf" | "$GB"add - pack=y >> "$WORK/app_keep.txt" 2>/dev/null; echo $?) $(cat "$WORK/app_keep.txt") $(wc -c < "$WORK/app_keep.txt" | tr -d ' ')"
check "a run that would succeed is refused the append too, and says why" "1 precious 9 add: standard output is appended (>>)" \
    "$("$GB"add pack=y < "$WORK/trunc_full.rsf" >> "$WORK/app_keep.txt" 2> "$WORK/app.err"; echo $?) $(cat "$WORK/app_keep.txt") $(wc -c < "$WORK/app_keep.txt" | tr -d ' ') $(head -n 1 "$WORK/app.err" | cut -c 1-37)"
rm -f "$WORK/app_new.rsf"
check ">> onto a new file is an ordinary output" "0 60000" \
    "$("$GB"add pack=y < "$WORK/trunc_full.rsf" >> "$WORK/app_new.rsf" 2>/dev/null; echo $?) $("$GB"attr want=nonzero < "$WORK/app_new.rsf" 2>/dev/null | tr -dc '0-9')"
: > "$WORK/app_empty.rsf"
check "a failed run appending to an empty file leaves it empty" "1 0" \
    "$(cat "$WORK/trunc_half.rsf" | "$GB"add - pack=y >> "$WORK/app_empty.rsf" 2>/dev/null; echo $?) $(wc -c < "$WORK/app_empty.rsf" | tr -d ' ')"
check "a tool that writes text still appends to a file that holds data" "precious 2" \
    "$("$GB"attr want=max < "$WORK/a.rsf" >> "$WORK/app_keep.txt" 2>/dev/null; head -n 1 "$WORK/app_keep.txt") $(wc -l < "$WORK/app_keep.txt" | tr -d ' ')"
check "a failed run keeps what an earlier command of the redirect wrote" "earlier 8" \
    "$( (echo earlier; cat "$WORK/trunc_half.rsf" | "$GB"add - pack=y) > "$WORK/app_sub.txt" 2>/dev/null; cat "$WORK/app_sub.txt") $(wc -c < "$WORK/app_sub.txt" | tr -d ' ')"
# a name put writes is a header key: one holding a newline, a blank or
# a quote would write a line that binds something else (a key of
# "x<newline>n2" with the value 9 wrote n2=9 into the header). refused
# before anything is written.
KEYNL=$(printf 'x\nn2')
refuses "put refuses a key holding a newline" "put: a parameter name is letters" "$WORK/a.rsf" put "--$KEYNL=9"
refuses "put refuses a key holding a blank" "put: a parameter name is letters" "$WORK/a.rsf" put "--foo n2=7"
refuses "put refuses a key holding a quote" "put: a parameter name is letters" "$WORK/a.rsf" put '--a"b=c'
refuses "put refuses a key starting with a digit" "put: a parameter name is letters" "$WORK/a.rsf" put '--1x=c'
check "put still writes a key that is one" 'note="kept"' \
    "$("$GB"put --note=kept pack=y < "$WORK/a.rsf" | grep -a '^note=')"
# the python side never imports from the working directory: a
# directory named for the package or a numpy.py lying in a data
# directory was imported and run by any flow verb or python-backed
# tool used there (outside review 2026-12-01). the launcher leaves
# that directory off sys.path.
mkdir -p "$WORK/planted/$NAME"
printf 'print("PLANTED package")\n' > "$WORK/planted/$NAME/__init__.py"
printf 'print("PLANTED numpy")\n'  > "$WORK/planted/numpy.py"
printf 'print("PLANTED json")\n'   > "$WORK/planted/json.py"
if [ -n "$PY" ]; then
check "a flow verb imports nothing lying in the working directory" "0 1" \
    "$(cd "$WORK/planted" && "$GB" status > "$WORK/planted.out" 2>&1; grep -c PLANTED "$WORK/planted.out") $(grep -c 'no flow file at flow.py' "$WORK/planted.out")"
else
    printf 'tools_smoke: skipping 1 working-directory check (python3 not found)\n' >&3
    skips=$((skips + 1))
fi
if [ -n "$PYNP" ]; then
check "a python-backed tool imports nothing lying in the working directory" "0 1" \
    "$(cd "$WORK/planted" && "$GB"spike n1=4 n2=2 | "$GB"raytomo > "$WORK/planted.out" 2>&1; grep -c PLANTED "$WORK/planted.out") $(grep -c 'raytomo: pairs= must be given' "$WORK/planted.out")"
else
    printf 'tools_smoke: skipping 1 working-directory check (python3 with numpy not found)\n' >&3
    skips=$((skips + 1))
fi
# an output that is the file on standard input (the 2026-10-10 review,
# L1): the named form was refused already; the redirect form truncated
# the input under the reader and then removed what was left. both
# sizes matter: a 4 MB file is read in pieces, a small one in one read.
"$GB"spike n1=1000 n2=1000 out="$WORK/self_big.rsf"
"$GB"spike n1=10 out="$WORK/self_small.rsf"
check "an output that is the file on stdin is refused" "1" \
    "$("$GB"window n2=500 out="$WORK/self_big.rsf" < "$WORK/self_big.rsf" >/dev/null 2>&1; echo $?)"
check "and says so" "1" \
    "$("$GB"window n2=500 out="$WORK/self_big.rsf" < "$WORK/self_big.rsf" 2>&1 >/dev/null | grep -c 'is also an input')"
check "and the input is intact" "1000000" \
    "$("$GB"attr want=total < "$WORK/self_big.rsf")"
check "a small file on stdin is not overwritten by its own output" "1 10" \
    "$("$GB"window n1=5 out="$WORK/self_small.rsf" < "$WORK/self_small.rsf" >/dev/null 2>&1; echo $?) $("$GB"attr want=total < "$WORK/self_small.rsf")"
# a side output named by a parameter is held to the same rule.
check "a side output that is the file on stdin is refused" "1 10" \
    "$("$GB"detrend trendout="$WORK/self_small.rsf" < "$WORK/self_small.rsf" >/dev/null 2>&1; echo $?) $("$GB"attr want=total < "$WORK/self_small.rsf")"
# and to the file stdout is redirected to, which the shell has made
# before the tool starts (issue #610).
check "a side output that is the file stdout goes to is refused" "1 0" \
    "$("$GB"detrend trendout="$WORK/self_st.rsf" < "$WORK/self_small.rsf" > "$WORK/self_st.rsf" 2>/dev/null; echo $?) $(wc -c < "$WORK/self_st.rsf" | tr -d ' ')"
# a named output that existed before the run is emptied on a refusal,
# never deleted: the handle removes only what it created.
"$GB"spike n1=5 out="$WORK/self_prev.rsf"
check "a refused run over an existing output keeps its name" "1 present" \
    "$(cat "$WORK/trunc_half.rsf" | "$GB"add - -o "$WORK/self_prev.rsf" >/dev/null 2>&1; echo $?) $(test -e "$WORK/self_prev.rsf" && echo present || echo absent)"
# a float past the range of a double (the 2026-10-10 review, L4) was
# accepted and written as inf; it is refused by name, as a parameter
# and as a header value, and an empty or non-RSF input names its
# cause (L7, T14).
check "a float parameter past the range of a double is refused" "1" \
    "$("$GB"spike n1=5 d1=1e999 2>&1 >/dev/null | grep -c 'd1=1e999 is outside the range of a double')"
printf 'n1=3\nd1=1e999\nin="a.rsf@"\n' > "$WORK/inf_hdr.rsf"
cp "$WORK/a.rsf@" "$WORK/inf_hdr.rsf@"
check "a header value past the range of a double is refused" "1" \
    "$("$GB"attr "$WORK/inf_hdr.rsf" 2>&1 >/dev/null | grep -c 'axis 1 has d1=1e999, outside the range of a double')"
: > "$WORK/empty.rsf"
check "an empty input is named as empty" "1" \
    "$("$GB"attr "$WORK/empty.rsf" 2>&1 >/dev/null | grep -c "is empty (0 bytes)")"
printf 'hello world\nnot a header\n' > "$WORK/text.rsf"
check "a text file as input is named as not a header" "1" \
    "$("$GB"attr "$WORK/text.rsf" 2>&1 >/dev/null | grep -c "is not an RSF header (no n1= line)")"
check "a missing input carries the reason" "1" \
    "$("$GB"attr "$WORK/nope.rsf" 2>&1 >/dev/null | grep -c "cannot open '.*nope.rsf': No such file or directory")"
# a refused open leaves no debris (L14): a device as the output packs
# instead of mirroring a binary under the root, and a header that
# cannot be created takes back the empty mirror directories its plan
# made.
check "out=/dev/null leaves no binary under GB_DATAPATH" "0 absent" \
    "$("$GB"window n1=2 out=/dev/null < "$WORK/a.rsf" 2>/dev/null; echo $?) $(test -e "$GB_DATAPATH/dev/null@" && echo present || echo absent)"
# root writes through a read-only directory, so the refusal cannot
# be provoked there (a container leg of ci runs as root).
mkdir -p "$WORK/ro_dir" && chmod 500 "$WORK/ro_dir"
if [ "$(id -u)" -ne 0 ]; then
check "a header that cannot be created leaves no empty mirror directory" "1 absent" \
    "$("$GB"window n1=2 out="$WORK/ro_dir/x.rsf" < "$WORK/a.rsf" >/dev/null 2>&1; echo $?) $(find "$GB_DATAPATH" -type d -name ro_dir | grep -q . && echo present || echo absent)"
else
    printf 'tools_smoke: skipping 1 check (root writes through a read-only directory)\n' >&3
    skips=$((skips + 1))
fi
chmod 700 "$WORK/ro_dir"
check "a discarded split output takes its empty mirror directory too" "absent" \
    "$(mkdir -p "$WORK/prune_dir"; cat "$WORK/trunc_half.rsf" | "$GB"add - -o "$WORK/prune_dir/x.rsf" >/dev/null 2>&1; \
       find "$GB_DATAPATH" -type d -name prune_dir | grep -q . && echo present || echo absent)"
# a quote that opens and never closes is a damaged line, refused by
# its key rather than kept as a value (L6).
printf 'n1=3\nlabel1="oops\nin="a.rsf@"\n' > "$WORK/quote_hdr.rsf"
check "an unterminated quote is refused by its key" "1" \
    "$("$GB"attr "$WORK/quote_hdr.rsf" 2>&1 >/dev/null | grep -c "the value of 'label1' opens a quote that never closes")"
# in reports a truncated packed file as truncated, not as present by
# construction, whenever the stream can be measured.
check "in reports a truncated packed file" "1" \
    "$("$GB"in "$WORK/trunc_half.rsf" 2>&1 >/dev/null | grep -c 'the packed binary holds 99')"
check "in exits nonzero on it" "1" \
    "$("$GB"in "$WORK/trunc_half.rsf" >/dev/null 2>&1; echo $?)"
check "in still reads a whole packed file" "0" \
    "$("$GB"in "$WORK/trunc_full.rsf" >/dev/null 2>&1; echo $?)"
# a packed file entered partway, after a shell read its first line:
# the binary's offset was taken from where reading began, so the size
# guard counted the skipped line as binary and refused a whole file.
{ echo JUNKLINE; cat "$WORK/pk_full.rsf"; } > "$WORK/pk_partway.rsf"
check "a packed file entered partway reads whole" "0 6" \
    "$({ read -r _x; "$GB"attr want=total > "$WORK/pk_partway.out"; echo $?; } < "$WORK/pk_partway.rsf") $(cat "$WORK/pk_partway.out")"
check "and lists the values it holds" \
    "$("$GB"disfil < "$WORK/pk_full.rsf")" \
    "$({ read -r _x; "$GB"disfil; } < "$WORK/pk_partway.rsf" 2>&1)"

# dd, cp, noise, mask, put and scale read until zero: a short pipe was
# success under a header declaring more, and a long one (extra bytes
# on the stream, or a doubled binary) was written whole under the
# copied shape. both are held to the header now, through a pipe, and
# a refusal leaves nothing.
"$GB"spike n1=64 pack=y > "$WORK/rz_full.rsf"
head -c 200 "$WORK/rz_full.rsf" > "$WORK/rz_short.rsf"
"$GB"spike n1=16 pack=y > "$WORK/rz_long.rsf"
head -c 128 /dev/zero >> "$WORK/rz_long.rsf"
for t in dd cp noise mask put scale scale_axis; do
    case $t in
        dd)         cmd="$GB"dd; args="type=int" ;;
        mask)       cmd="$GB"mask; args="min=0" ;;
        put)        cmd="$GB"put; args="label1=x" ;;
        scale)      cmd="$GB"scale; args="dscale=2" ;;
        scale_axis) cmd="$GB"scale; args="axis=1" ;;
        *)          cmd="$GB"$t; args="" ;;
    esac
    check "$t refuses a short pipe" "1" \
        "$(cat "$WORK/rz_short.rsf" | $cmd $args - pack=y -o "$WORK/rz_$t.rsf" 2>&1 >/dev/null | grep -c 'ended early')"
    check "$t left nothing from it" "absent" \
        "$(test -e "$WORK/rz_$t.rsf" && echo present || echo absent)"
    check "$t refuses a long pipe" "1" \
        "$(cat "$WORK/rz_long.rsf" | $cmd $args - pack=y -o "$WORK/rz_$t.rsf" 2>&1 >/dev/null | grep -c 'holds more than the header declares')"
    check "$t still copies a whole pipe" "64" \
        "$(cat "$WORK/rz_full.rsf" | $cmd $args - | "$GB"attr want=total)"
done
check "dd through a redirect exits nonzero on a short pipe" "1" \
    "$(cat "$WORK/rz_short.rsf" | "$GB"dd type=int > "$WORK/rz_redir.rsf" 2>/dev/null; echo $?)"
check "and leaves nothing" "absent" \
    "$(test -e "$WORK/rz_redir.rsf" && echo present || echo absent)"
# attr and disfil read until zero too: gbspike n1=1000 | head -c 2000
# | gbattr want=total printed 470 and exited 0. a short or long pipe
# is refused, and attr prints no statistic from it.
"$GB"spike n1=1000 | head -c 2000 > "$WORK/rz_head.rsf"
check "attr refuses a short pipe, printing no total" "1 1 " \
    "$(cat "$WORK/rz_head.rsf" | "$GB"attr want=total 2>"$WORK/rz.err" >"$WORK/rz.out"; echo $?) $(grep -c '^attr: the input ended early$' "$WORK/rz.err") $(cat "$WORK/rz.out")"
check "attr refuses a long pipe" "1 1" \
    "$(cat "$WORK/rz_long.rsf" | "$GB"attr want=total 2>"$WORK/rz.err" >/dev/null; echo $?) $(grep -c 'holds more than the header declares' "$WORK/rz.err")"
check "disfil refuses a short pipe" "1 1" \
    "$(cat "$WORK/rz_head.rsf" | "$GB"disfil 2>"$WORK/rz.err" >/dev/null; echo $?) $(grep -c '^disfil: the input ended early$' "$WORK/rz.err")"
check "disfil refuses a long pipe" "1 1" \
    "$(cat "$WORK/rz_long.rsf" | "$GB"disfil 2>"$WORK/rz.err" >/dev/null; echo $?) $(grep -c 'holds more than the header declares' "$WORK/rz.err")"
check "disfil count= stops before a short pipe ends" "0" \
    "$(cat "$WORK/rz_head.rsf" | "$GB"disfil count=10 >/dev/null 2>&1; echo $?)"
check "attr and disfil still read a whole pipe" "64 13" \
    "$(cat "$WORK/rz_full.rsf" | "$GB"attr want=total) $(cat "$WORK/rz_full.rsf" | "$GB"disfil | wc -l | tr -d ' ')"

# the tools that read the whole cube before the first output byte
# (the internal review of 2026-09-26, T10; ruling 5) now stream. each
# is fed a pipe declaring 2e15 floats, past any address space, of
# which 4 MiB arrive: a whole-cube tool says "out of memory" at once
# and writes nothing, a streaming one writes what arrived and then
# refuses the short stream. the tool runs under a 1 GiB address-space
# cap wherever the build starts under one; a sanitizer build reserves
# terabytes of shadow, cannot, and runs uncapped.
if [ -n "$PY" ]; then
streams() {
    # streams <n1,n2,...> <tool> [args...]: the exit status, whether
    # output began before the refusal, and the refusal's first line.
    "$PY" -c '
import resource, subprocess, sys
dims, argv = sys.argv[1].split(","), sys.argv[2:]
keys = "".join("n%d=%s\n" % (i + 1, n) for i, n in enumerate(dims))
head = (keys + "esize=4\ndata_format=\"native_float\"\nin=\"stdin\"\n\n").encode()
cap  = 1 << 30
def capped():
    try:
        resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
    except (ValueError, OSError):
        pass
fits = subprocess.run([argv[0], "--version"], capture_output=True,
                      preexec_fn=capped).returncode == 0
p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, preexec_fn=capped if fits else None)
out, err = p.communicate(head + b"\x0c\x0c\x04" + bytes(4 << 20))
sep = out.find(b"\x0c\x0c\x04")
err = err.decode().splitlines()
print(p.returncode, "began" if 0 <= sep < len(out) - 3 else "silent",
      err[0] if err else "")
' "$@"
}
check "clip streams a pipe past any address space" \
    "1 began clip: the input ended early" \
    "$(streams 1000000,2000000000 "$GB"clip clip=0.5)"
check "gain streams a pipe past any address space" \
    "1 began gain: the input ended early" \
    "$(streams 1000000,2000000000 "$GB"gain tpow=1)"
check "agc streams a pipe past any address space, a trace at a time" \
    "1 began agc: the input ended early" \
    "$(streams 1000000,2000000000 "$GB"agc rect1=3)"
check "agc streams it with a window on axis 2, a few traces held" \
    "1 began agc: the input ended early" \
    "$(streams 1000,2000000000,1000 "$GB"agc rect1=3 rect2=3)"
check "eventmask streams a pipe past any address space, a window at a time" \
    "1 began eventmask: the input ended early" \
    "$(streams 1000,1000,2000000000 "$GB"eventmask len=0 pct=25 ramp=0)"
check "deburst streams a pipe past any address space, a block of traces at a time" \
    "1 began deburst: the input ended early" \
    "$(streams 1000,2000000000,1000 "$GB"deburst domain=time thresh=0.5)"
else
    skips=$((skips + 6))
fi

# a shape whose product overflows int64 is a refusal before the output
# exists, not a header the reader computes as -1 over whatever was
# written; a grown axis past INT_MAX likewise; an empty axis keeps its
# place through window, and stack over one is refused.
check "spike refuses an overflowing shape" "1" \
    "$("$GB"spike n1=1 n2=65536 n3=65536 n4=65536 n5=65536 "$WORK/ovf.rsf" 2>&1 >/dev/null | grep -c 'overflows int64')"
check "spike wrote nothing from it" "absent" \
    "$(test -e "$WORK/ovf.rsf" && echo present || echo absent)"
check "math refuses an overflowing shape" "1" \
    "$("$GB"math n1=1 n2=65536 n3=65536 n4=65536 n5=65536 result=1 "$WORK/ovf.rsf" 2>&1 >/dev/null | grep -c 'overflows int64')"
check "pad refuses an overflowing shape" "1" \
    "$("$GB"spike n1=1 n2=1 n3=1 n4=1 n5=1 | "$GB"pad end2=65535 end3=65535 end4=65535 end5=65535 \
       -o "$WORK/ovf.rsf" 2>&1 >/dev/null | grep -c 'overflows int64')"
check "pad wrote nothing from it" "absent" \
    "$(test -e "$WORK/ovf.rsf" && echo present || echo absent)"
# 2^62+1 elements fit int64 and their bytes do not: times 4 they
# wrapped to 4, so a 4-byte binary opened as the whole file and in,
# attr, cp and disfil exited 0 on it.
printf '\000\000\200\077' > "$WORK/wrap4.rsf@"
printf 'n1=2147418113\nn2=429509837\nn3=5\nesize=4\ndata_format="native_float"\nin="wrap4.rsf@"\n' \
    > "$WORK/wrap4.rsf"
for t in in attr cp disfil; do
    check "$t refuses a byte count past int64" "1 1" \
        "$("$GB"$t "$WORK/wrap4.rsf" 2>"$WORK/wrap4.err" >/dev/null; echo $?) $(grep -c 'byte count of n1..n3 at 4 bytes per element overflows int64' "$WORK/wrap4.err")"
done
# ascii has no width, so in never multiplies its count into bytes; a
# sanitizer build said so on stderr when it did.
printf '1 2\n' > "$WORK/wrap_asc.txt"
printf 'n1=2147418113\nn2=429509837\nn3=5\nesize=4\ndata_format="ascii_float"\nin="wrap_asc.txt"\n' \
    > "$WORK/wrap_asc.rsf"
check "in describes an ascii header of 2^62+1 elements quietly" "0 " \
    "$("$GB"in "$WORK/wrap_asc.rsf" 2>"$WORK/wrap4.err" >/dev/null; echo $?) $(cat "$WORK/wrap4.err")"
printf 'n1=8\nn2=0\nn3=2\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" > "$WORK/empty2.rsf"
check "window keeps an empty axis in its place" "n1=2 n2=0 n3=2" \
    "$("$GB"window f1=1 n1=2 < "$WORK/empty2.rsf" | "$GB"in | grep -o 'n[0-9]=[0-9]*' | tr '\n' ' ' | sed 's/ $//')"
check "and declares the zero elements the binary holds" "1" \
    "$("$GB"window f1=1 n1=2 < "$WORK/empty2.rsf" | "$GB"in | grep -c '0 elements 0 bytes')"
check "stack refuses an empty axis" "1" \
    "$("$GB"stack axis=2 < "$WORK/empty2.rsf" 2>&1 >/dev/null | grep -c 'holds no samples to stack')"
# two headers over pipes that cannot be measured, so the grown axis is
# computed before any byte is read.
mkfifo "$WORK/big1" "$WORK/big2"
big_hdr() { printf 'n1=1\nn2=1500000000\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP"; }
big_hdr > "$WORK/big1" &
big_hdr > "$WORK/big2" &
check "cat refuses a grown axis past the int limit" "1" \
    "$("$GB"cat axis=2 "$WORK/big1" "$WORK/big2" -o "$WORK/big_out.rsf" 2>&1 >/dev/null | grep -c 'past the int limit')"
wait
big_hdr > "$WORK/big1" &
big_hdr > "$WORK/big2" &
check "interleave refuses a grown axis past the int limit" "1" \
    "$("$GB"interleave axis=2 "$WORK/big1" "$WORK/big2" -o "$WORK/big_out.rsf" 2>&1 >/dev/null | grep -c 'past the int limit')"
wait
check "neither wrote anything" "absent" \
    "$(test -e "$WORK/big_out.rsf" && echo present || echo absent)"

# the grammar's gaps: help= ran the tool and stamped help:y, --pack y
# wrote a file named y, a third positional was ignored, +5 was an int,
# and a file whose name starts with two dashes could not be named.
check "help=y prints the help like --help" "0" \
    "$("$GB"spike n1=5 help=y >/dev/null 2>&1; echo $?)"
check "and it is the help, on stdout" "1" \
    "$("$GB"spike n1=5 help=y 2>/dev/null | grep -c '^usage:')"
check "verbose=y is not stamped into provenance" "0" \
    "$("$GB"spike n1=5 verbose=y | grep -a '^# spike' | grep -c 'verbose')"
check "--pack y is pack=y" 'in="stdin"' \
    "$(cd "$WORK" && "$GB"spike n1=5 --pack y > pack_y.rsf && "$GB"in pack_y.rsf | grep -o 'in="stdin"')"
check "and names no file y" "absent" \
    "$(test -e "$WORK/y" && echo present || echo absent)"
check "a third positional is refused" "1" \
    "$("$GB"mask min=0 "$WORK/a.rsf" "$WORK/pos_o.rsf" "$WORK/never_read.rsf" 2>&1 >/dev/null \
       | grep -c 'expected input and output, got 3 positionals')"
check "and nothing was written" "absent" \
    "$(test -e "$WORK/pos_o.rsf" && echo present || echo absent)"
check "a parameter given twice is refused, naming both values" "1" \
    "$("$GB"window n1=2 n1=3 < "$WORK/a.rsf" 2>&1 >/dev/null \
       | grep -c '^window: n1= is given twice, as 2 and as 3; say it once$')"
check "in either grammar, and nothing was written" "1 absent" \
    "$("$GB"window n1=2 --n1 3 "$WORK/a.rsf" "$WORK/dup_o.rsf" 2>&1 >/dev/null \
       | grep -c 'n1= is given twice') $(test -e "$WORK/dup_o.rsf" && echo present || echo absent)"
check "a generator refuses a second positional" "1" \
    "$("$GB"spike n1=5 "$WORK/pos_g.rsf" "$WORK/pos_g2.rsf" 2>&1 >/dev/null \
       | grep -c 'expected an output, got 2 positionals')"
check "an int refuses +5" "1" \
    "$("$GB"window n1=+2 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'not an integer')"
check "a bool refuses yellow" "1" \
    "$("$GB"spike n1=5 pack=yellow 2>&1 >/dev/null | grep -c 'not y or n')"
check "a bool takes True" "0" \
    "$("$GB"spike n1=5 pack=True >/dev/null 2>&1; echo $?)"
"$GB"spike n1=4 pack=y > "$WORK/--odd.rsf"
check "a bare -- ends the options" "0" \
    "$(cd "$WORK" && "$GB"in -- --odd.rsf >/dev/null 2>&1; echo $?)"

# the expression parser recurses per parenthesis and unary sign; a
# formula nested past its cap is refused with a sentence instead of
# overflowing the stack.
deep_parens=$(awk 'BEGIN { for (i = 0; i < 30000; i++) printf "("; printf "1"; for (i = 0; i < 30000; i++) printf ")" }')
deep_minus=$(awk 'BEGIN { for (i = 0; i < 60000; i++) printf "-"; printf "input" }')
# a name is taken whole or refused: two names cut to one 31-character
# prefix would bind as one variable (L16).
check "math refuses a name longer than 31 characters" "1" \
    "$("$GB"math result='abcdefghijklmnopqrstuvwxyz_abcdefghij' < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'name longer than 31 characters')"
check "math refuses a formula nested past the cap" "1" \
    "$("$GB"math result="$deep_parens" < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'nested deeper')"
check "math refuses a chain of unary signs past the cap" "1" \
    "$("$GB"math result="$deep_minus" < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'nested deeper')"
check "a formula nested under the cap still runs" "6" \
    "$("$GB"math result="$(awk 'BEGIN { for (i = 0; i < 60; i++) printf "("; printf "input"; for (i = 0; i < 60; i++) printf ")" }')" < "$WORK/a.rsf" | "$GB"attr want=max)"
check "headermath refuses the same" "1" \
    "$("$GB"headermath expr="$deep_parens" < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'nested deeper')"
# an exponent recursed without counting, and the op limit did not stop
# the parse, so a chain of 65,000 powers overflowed the stack (139).
deep_power=$(awk 'BEGIN { printf "x"; for (i = 1; i < 65000; i++) printf "^x" }')
check "math refuses a chain of powers past the cap, at once" "1 1" \
    "$("$GB"math n1=2 result="$deep_power" 2>"$WORK/pow.err" >/dev/null; echo $?) $(grep -c 'nested deeper' "$WORK/pow.err")"
check "headermath refuses the same chain" "1 1" \
    "$("$GB"headermath expr="$deep_power" < "$WORK/a.rsf" 2>"$WORK/pow.err" >/dev/null; echo $?) $(grep -c 'nested deeper' "$WORK/pow.err")"
check "a chain of powers under the cap still runs" "1" \
    "$("$GB"math n1=1 result="$(awk 'BEGIN { printf "1"; for (i = 1; i < 60; i++) printf "^1" }')" | "$GB"attr want=max)"

# pad's beg+n+end wrapped in int; it is refused past the int limit.
check "pad refuses padding past the int limit" "1" \
    "$("$GB"pad end1=2147483647 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'past the int limit')"
check "pad refuses n1out past the int limit by the same rule" "1" \
    "$("$GB"pad beg1=2147483647 n1out=2147483647 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'holds less than the axis')"

# a link named after a tool that does not exist names itself, not
# its first argument.
ln -sf "$GB" "$WORK/${PREFIX}nosuchtool"
check "a stale link names the missing tool" "1" \
    "$("$WORK/${PREFIX}nosuchtool" n1=5 2>&1 >/dev/null | grep -c "no tool named 'nosuchtool'")"

# a string value is one line: a newline in label1= wrote a header
# whose rest bound as keys (n1=1 for an n1=4 file), the separator one
# that ended early. both are refused before any output exists.
check "put refuses a newline in a value" "1" \
    "$("$GB"put label1="$(printf 'a\nn1=1\nb')" "$WORK/a.rsf" "$WORK/nl.rsf" 2>&1 >/dev/null | grep -c 'one line')"
check "put wrote nothing from it" "absent" \
    "$(test -e "$WORK/nl.rsf" && echo present || echo absent)"
check "put refuses the separator in a value" "1" \
    "$("$GB"put label1="a${SEP}b" "$WORK/a.rsf" "$WORK/nl.rsf" 2>&1 >/dev/null | grep -c 'one line')"
check "spike refuses a newline in a label" "1" \
    "$("$GB"spike n1=5 label1="$(printf 'a\nb')" "$WORK/nl.rsf" 2>&1 >/dev/null | grep -c 'one line')"

# a coordinate window on an axis with d=0 was silently ignored, a
# min1=nan zeroed or kept the whole axis, and a bound far past the
# axis turned into an index by an undefined cast that x86-64 and arm64
# answer differently. refused, refused, and saturated.
for t in window cut; do
    check "$t refuses min1= on an axis with d1=0" "1" \
        "$("$GB"spike n1=5 | "$GB"put d1=0 | "$GB"$t min1=5 2>&1 >/dev/null | grep -c 'd1=0 gives no coordinate')"
    check "$t refuses max1= on an axis with d1=0" "1" \
        "$("$GB"spike n1=5 | "$GB"put d1=0 | "$GB"$t max1=-1 2>&1 >/dev/null | grep -c 'd1=0 gives no coordinate')"
    check "$t refuses min1=nan" "1" \
        "$("$GB"$t min1=nan < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'min1=nan is not a coordinate')"
    check "$t refuses max1=nan" "1" \
        "$("$GB"$t max1=nan < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'max1=nan is not a coordinate')"
done
check "window min1 far past the axis selects nothing" "1" \
    "$("$GB"window min1=1e308 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'selects nothing')"
check "window max1 far past the axis keeps it whole" "3" \
    "$("$GB"window max1=1e308 < "$WORK/a.rsf" | "$GB"in | grep -o 'n1=[0-9]*' | sed 's/n1=//')"
check "window min1 far below the axis keeps it whole" "3" \
    "$("$GB"window min1=-1e308 < "$WORK/a.rsf" | "$GB"in | grep -o 'n1=[0-9]*' | sed 's/n1=//')"
check "window still honours a coordinate window" "2" \
    "$("$GB"window min1=-0.5 max1=0 < "$WORK/a.rsf" | "$GB"in | grep -o 'n1=[0-9]*' | sed 's/n1=//')"
# a bound equal to a sample's coordinate keeps that sample at any
# origin (issue #480): the last 80 ms of a 250 Hz day, where samples 5
# and 10 lie on 86388.02 and 86388.04 and a tolerance of 1e-9 of a
# sample was smaller than the rounding of a double near 86388.
"$GB"spike n1=20 d1=0.004 o1=86388 > "$WORK/late.rsf"
check "window keeps both samples on bounds late in a day" "n1=6 o1=86388.02" \
    "$("$GB"window min1=86388.02 max1=86388.04 < "$WORK/late.rsf" | "$GB"in | sed -n 4p | grep -o 'n1=[0-9]*\|o1=[0-9.]*' | tr '\n' ' ' | sed 's/ $//')"
check "window keeps the sample on max1 late in a day" "n1=11" \
    "$("$GB"window max1=86388.04 < "$WORK/late.rsf" | "$GB"in | grep -o 'n1=[0-9]*')"
check "window keeps the sample on min1 late in a day" "n1=15 o1=86388.02" \
    "$("$GB"window min1=86388.02 < "$WORK/late.rsf" | "$GB"in | sed -n 4p | grep -o 'n1=[0-9]*\|o1=[0-9.]*' | tr '\n' ' ' | sed 's/ $//')"
check "cut zeroes both samples on bounds late in a day" "3.7416575" \
    "$("$GB"cut min1=86388.02 max1=86388.04 < "$WORK/late.rsf" | "$GB"attr want=norm)"
# an explicit f or n wins over min or max whatever the sign of d
# (issue #484): on d < 0, as reverse writes it, min1 cut the end after
# an explicit f1 and max1 moved the start under an explicit n1.
"$GB"spike n1=10 d1=0.1 | "$GB"math expr=x1 > "$WORK/pos.rsf"
"$GB"reverse which=1 < "$WORK/pos.rsf" > "$WORK/neg.rsf"
winvals() {
    "$GB"window "$@" | "$GB"disfil | sed 's/^ *[0-9]*: *//' | tr -s ' \n' ' ' | sed 's/^ //; s/ $//'
}
check "[control] window f1 wins over min1 on d > 0" "0.2 0.3 0.4 0.5 0.6 0.7 0.8 0.9" \
    "$(winvals f1=2 min1=0.55 < "$WORK/pos.rsf")"
check "[control] window n1 wins over max1 on d > 0" "0 0.1 0.2" \
    "$(winvals n1=3 max1=0.45 < "$WORK/pos.rsf")"
check "window f1 wins over min1 on d < 0" "0.9 0.8 0.7 0.6 0.5 0.4 0.3 0.2 0.1 0" \
    "$(winvals f1=0 min1=0.55 < "$WORK/neg.rsf")"
check "window n1 wins over max1 on d < 0" "0.9 0.8 0.7" \
    "$(winvals n1=3 max1=0.45 < "$WORK/neg.rsf")"
check "window f1 leaves max1 unread on d < 0" "0.7 0.6 0.5 0.4 0.3 0.2 0.1 0" \
    "$(winvals f1=2 max1=0.45 < "$WORK/neg.rsf")"
check "window n1 leaves min1 unread on d < 0" "0.9 0.8 0.7" \
    "$(winvals n1=3 min1=0.55 < "$WORK/neg.rsf")"
check "[control] window min1 and max1 alone on d < 0" "0.6 0.5 0.4 0.3" \
    "$(winvals min1=0.25 max1=0.65 < "$WORK/neg.rsf")"
check "cut f1 wins over min1 on d < 0" "0" \
    "$("$GB"cut f1=0 min1=0.55 < "$WORK/neg.rsf" | "$GB"attr want=norm)"
# dd's narrowing saturates: past int it is the limit, nan is 0, and a
# uchar clamps the same way.
check "dd type=int saturates a value past int" \
    "   0:    2147483647  -2147483648            0            3" \
    "$("$GB"spike n1=4 nsp=4 k1=1,2,3,4 mag=1e10,-1e10,nan,3.7 | "$GB"dd type=int | "$GB"disfil)"
check "dd type=uchar clamps and drops nan" \
    "   0:           255            0            0            3" \
    "$("$GB"spike n1=4 nsp=4 k1=1,2,3,4 mag=300,-5,nan,3.7 | "$GB"dd type=uchar | "$GB"disfil)"

# gbin reads a pipe to its end, so the writer of a binary far past a
# pipe's buffer is not stopped by SIGPIPE when gbin is done (issue #583)
( "$GB"spike n1=2000000; echo $? > "$WORK/spike.rc" ) | "$GB"in > /dev/null
check "gbin lets the writer of an 8 MB pipe finish, exit 0" "0" "$(cat "$WORK/spike.rc")"

# gbin --json is utf-8 whatever bytes a label holds: a latin-1 byte
# goes out as \u00xx and a utf-8 label passes through.
printf 'n1=3\nlabel1="\305"\nlabel2="\303\205ngstr\303\266m"\nn2=2\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" \
    > "$WORK/latin.rsf"
head -c 24 /dev/zero >> "$WORK/latin.rsf"
check "gbin --json escapes a latin-1 byte" '\u00c5' \
    "$("$GB"in --json "$WORK/latin.rsf" | grep -o '\\u00c5')"
if [ -n "$PY" ]; then
check "gbin --json parses as json and keeps a utf-8 label" "Å|Ångström" \
    "$("$GB"in --json "$WORK/latin.rsf" | python3 -c 'import json,sys
d = json.loads(sys.stdin.buffer.read())
print(d["axes"][0]["label"] + "|" + d["axes"][1]["label"])')"
else
    skips=$((skips + 1))
fi

# put holds an axis coordinate to a number: d1=abc was written and then
# silently replaced by the default on every read.
check "put refuses d1=abc" "1" \
    "$("$GB"put d1=abc "$WORK/a.rsf" "$WORK/put_abc.rsf" 2>&1 >/dev/null | grep -c 'd1=abc is not a number')"
check "put refuses o2=nope" "1" \
    "$("$GB"put o2=nope "$WORK/a.rsf" "$WORK/put_abc.rsf" 2>&1 >/dev/null | grep -c 'o2=nope is not a number')"
check "put still takes a coordinate" "o1=2.5" \
    "$("$GB"put o1=2.5 < "$WORK/a.rsf" | grep -a '^o1=')"

# a numeric token above 2^53 is the shortest digits that round-trip,
# laid out positionally: 1e23 is a 1 and twenty-three zeros, not the
# exact binary expansion 99999999999999991611392.
check "a token above 2^53 is its shortest digits" "d1=100000000000000000000000" \
    "$("$GB"put d1=1e23 < "$WORK/a.rsf" | grep -a '^d1=')"
check "and 2^53+1 as a float is the double it became" "o1=9007199254740992" \
    "$("$GB"put o1=9007199254740993.0 < "$WORK/a.rsf" | grep -a '^o1=')"
check "while an integer token stays exact" "o1=9007199254740993" \
    "$("$GB"put o1=9007199254740993 < "$WORK/a.rsf" | grep -a '^o1=')"

# a header of many keys costs the key count, not its square (the
# bound is test_dict's); twenty thousand keys is what fits under the
# cap with their stamp, and every one comes out.
many=$(awk 'BEGIN { for (i = 0; i < 20000; i++) printf "k%d=%d ", i, i }')
check "put with twenty thousand keys writes every one" "20000" \
    "$("$GB"put $many < "$WORK/a.rsf" | grep -ac '^k[0-9]*=')"

# every number a tool prints goes through the formatter: attr want=max
# printed 1.23457e+06 for 1234567, and a mem= refusal echoed 1e-05.
check "attr want=max is positional" "1234567" \
    "$("$GB"spike n1=6 k1=3 mag=1234567 | "$GB"attr want=max)"
check "attr want=max keeps every digit" "0.00001234" \
    "$("$GB"spike n1=6 k1=3 mag=0.00001234 | "$GB"attr want=max)"
check "attr want=min is positional" "-1234567" \
    "$("$GB"spike n1=6 k1=3 mag=-1234567 | "$GB"attr want=min)"
check "a mem= refusal is positional" "1" \
    "$("$GB"transp mem=-0.00001 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'mem=-0.00001 must be positive')"

# three descriptions the code did not keep: disfil took a negative
# count as all and a number of 0 as 1, math's x5 on a 2-D frame was
# silently 0, and scale let dscale= beat rscale= without a word.
check "disfil refuses a negative count" "1" \
    "$("$GB"disfil count=-1 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'count=-1 must not be negative')"
check "disfil refuses number=0" "1" \
    "$("$GB"disfil number=0 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'number=0 must be positive')"
check "disfil count=0 still means all" "2" \
    "$("$GB"disfil count=0 < "$WORK/a.rsf" | wc -l | tr -d ' ')"
check "math refuses a coordinate past the frame" "1" \
    "$("$GB"math result='x5+7' < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'x5 names axis 5 but the frame has 2')"
check "math still takes a coordinate the frame has" "2" \
    "$("$GB"math result='x2' < "$WORK/a.rsf" | "$GB"attr want=max)"
check "scale refuses dscale= with rscale=" "1" \
    "$("$GB"scale dscale=2 rscale=3 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'name one parameter')"

# a healthy file says nothing on stderr and exits zero.
check "healthy file is quiet on stderr" "" \
    "$("$GB"in "$WORK/a.rsf" 2>&1 >/dev/null)"
check "healthy file exits zero" "0" \
    "$("$GB"in "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- derived axis values carry no arithmetic noise -----------------
# 0.2 - 20*0.004 is one ulp off 0.12 in double; the header says 0.12.
check "pad snaps a derived origin" "o1=0.12" \
    "$("$GB"spike n1=10 d1=0.004 o1=0.2 | "$GB"pad beg1=20 | grep -a '^o1=')"
check "window snaps a derived origin" "o1=0.12" \
    "$("$GB"spike n1=100 d1=0.004 o1=0 | "$GB"window f1=30 | grep -a '^o1=')"
check "reverse snaps a derived origin" "o1=0.36" \
    "$("$GB"spike n1=10 d1=0.004 o1=0.324 | "$GB"reverse which=1 | grep -a '^o1=')"

# ---- attr ----------------------------------------------------------
# mean of 1..6 is 3.5; sum of squares is 91, so rms is sqrt(91/6).
# the nine digits a float32 needs, positional; --json has the double.
# the reference's six-digit %g is what ADR 0006 as amended refuses.
check "attr mean"    "3.5"     "$("$GB"attr want=mean    "$WORK/a.rsf")"
check "attr rms"     "3.8944404" "$("$GB"attr want=rms     "$WORK/a.rsf")"
check "attr norm"    "9.539392" "$("$GB"attr want=norm    "$WORK/a.rsf")"
check "attr max"     "6"       "$("$GB"attr want=max     "$WORK/a.rsf")"
check "attr min"     "1"       "$("$GB"attr want=min     "$WORK/a.rsf")"
check "attr total"   "6"       "$("$GB"attr want=total   "$WORK/a.rsf")"
check "attr nonzero" "6"       "$("$GB"attr want=nonzero "$WORK/a.rsf")"
# sample variance of 1..6 is 3.5, so the standard deviation is its root.
check "attr variance" "3.5"     "$("$GB"attr want=variance "$WORK/a.rsf")"
check "attr stddev"   "1.8708287" "$("$GB"attr want=stddev   "$WORK/a.rsf")"
# the extreme is reported at 1-based indices, axis 1 first.
check "attr max location" \
    "      max = 6 at 3 2" \
    "$("$GB"attr "$WORK/a.rsf" | sed -n 6p)"

# ---- disfil --------------------------------------------------------
check "disfil line 1" \
    "   0:             1            2            3            4            5" \
    "$("$GB"disfil "$WORK/a.rsf" | sed -n 1p)"
check "disfil line 2" \
    "   5:             6" \
    "$("$GB"disfil "$WORK/a.rsf" | sed -n 2p)"
check "disfil count=" \
    "   0:             1            2" \
    "$("$GB"disfil count=2 "$WORK/a.rsf")"

# ---- cp ------------------------------------------------------------
"$GB"cp "$WORK/a.rsf" "$WORK/b.rsf"
check "cp binary identical" "same" \
    "$(cmp -s "$WORK/a.rsf@" "$(binof "$WORK/b.rsf")" && echo same || echo differs)"
check "cp keeps values" \
    "$("$GB"disfil "$WORK/a.rsf")" \
    "$("$GB"disfil "$WORK/b.rsf")"
# the copy states its own binary location rather than the original's:
# absolute, under the mirror, named after the copy.
# a case inside $( ) trips the parser of bash 3.2, which is what
# macOS ships as sh, so the test is a function.
mirrored_b() {
    case "$(binof "$WORK/b.rsf")" in
        "$GB_DATAPATH/"*/b.rsf@) echo mirrored ;;
        *)                      binof "$WORK/b.rsf" ;;
    esac
}
check "cp rewrites in=" "mirrored" "$(mirrored_b)"
check "cp in= is absolute" "/" "$(binof "$WORK/b.rsf" | cut -c1)"

# a tool that copies a header writes each free key as it was read
# (issue #708): the same value, bare or quoted as read, through the
# copy every tool shares and through each tool that copies keys of its
# own (the names of rows, a key that follows its axis). a quoted
# number is text to another package's reader. an axis number a tool
# renumbers is one it sets, written bare; one whose axis stays is not
# rewritten (coord_z_axis=02).
printf 'z=42\nw=abc\nq="42"\ns="two words"\nbig=123456789012345678901234567890\nh=0.50\nz7=007\nkeyword=0.50\nkey1=year\nkey2="day"\nkey3=hour\nkey4=7\ncoord_x_axis=2\ncoord_y_axis="1"\ncoord_z_axis=02\nepoch1=2017-09-18T00:00:00Z\nepoch2="2017-09-18T00:00:01Z"\nepochs=7\nn1=4\nn2=2\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" \
    > "$WORK/carry.rsf"
head -c 32 /dev/zero >> "$WORK/carry.rsf"
carried() {
    # carried <key>...: the lines binding those keys in the header on
    # stdin, in the order named, on one line
    cat > "$WORK/carry_out.rsf"
    for k in "$@"; do grep -a "^$k=" "$WORK/carry_out.rsf"; done \
        | tr '\n' ' ' | sed 's/ $//'
}
CK='z w q s big h z7 keyword coord_x_axis coord_y_axis coord_z_axis'
CW='z=42 w=abc q="42" s="two words" big=123456789012345678901234567890 h=0.50 z7=007 keyword=0.50'
CA='coord_x_axis=2 coord_y_axis="1" coord_z_axis=02'
check "cp writes each free key as it was read" \
    "$CW $CA key1=year key2=\"day\" key3=hour key4=7" \
    "$("$GB"cp < "$WORK/carry.rsf" | carried $CK key1 key2 key3 key4)"
check "window writes each free key and the names of the rows kept as read" \
    "$CW $CA key1=\"day\" key2=hour key3=7" \
    "$("$GB"window f1=1 < "$WORK/carry.rsf" | carried $CK key1 key2 key3 key4)"
check "window rows= names the rows as the input named them" \
    "key1=\"day\" key2=7" \
    "$("$GB"window rows=day,7 < "$WORK/carry.rsf" | carried key1 key2 key3)"
check "window's squeeze writes the axis numbers it renumbers bare" \
    "$CW coord_x_axis=1 coord_y_axis=2 coord_z_axis=1" \
    "$("$GB"window n1=1 < "$WORK/carry.rsf" | carried $CK key1)"
check "reverse writes the names of the rows it flips as read" \
    "$CW $CA key1=7 key2=hour key3=\"day\" key4=year" \
    "$("$GB"reverse which=1 < "$WORK/carry.rsf" | carried $CK key1 key2 key3 key4)"
check "pad writes the names of the rows it moves as read" \
    "$CW $CA key2=year key3=\"day\" key4=hour key5=7" \
    "$("$GB"pad beg1=1 < "$WORK/carry.rsf" | carried $CK key1 key2 key3 key4 key5)"
check "rotate writes the names of the rows it moves as read" \
    "$CW $CA key1=7 key2=year key3=\"day\" key4=hour" \
    "$("$GB"rotate rot1=1 < "$WORK/carry.rsf" | carried $CK key1 key2 key3 key4)"
check "transp writes the axis numbers it renumbers bare" \
    "$CW coord_x_axis=1 coord_y_axis=2 coord_z_axis=1" \
    "$("$GB"transp < "$WORK/carry.rsf" | carried $CK key1)"
check "spray axis=1 writes each free key as read, a renumbered axis bare" \
    "$CW coord_x_axis=3 coord_y_axis=2 coord_z_axis=3" \
    "$("$GB"spray axis=1 n=2 < "$WORK/carry.rsf" 2>/dev/null | carried $CK key1)"
check "stack axis=1 writes each free key as read" \
    "$CW $CA" \
    "$("$GB"stack axis=1 < "$WORK/carry.rsf" | carried $CK key1)"
check "segment moves each epoch up an axis as read" \
    "epoch2=2017-09-18T00:00:00Z epoch3=\"2017-09-18T00:00:01Z\" epochs=7" \
    "$("$GB"segment len=2 hop=2 < "$WORK/carry.rsf" | carried epoch1 epoch2 epoch3 epochs)"
# interleave names each row as its own input did, so a name takes its
# form from the input it came from and not from the first.
printf 'key1=year\nkey2="day"\nn1=2\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" > "$WORK/carry_a.rsf"
head -c 8 /dev/zero >> "$WORK/carry_a.rsf"
printf 'key1="yr"\nkey2=7\nn1=2\nesize=4\ndata_format="native_float"\nin="stdin"\n\n%s' "$SEP" > "$WORK/carry_b.rsf"
head -c 8 /dev/zero >> "$WORK/carry_b.rsf"
check "interleave writes each row's name in its own input's form" \
    "key1=year key2=\"yr\" key3=\"day\" key4=7" \
    "$("$GB"interleave axis=1 "$WORK/carry_a.rsf" "$WORK/carry_b.rsf" | carried key1 key2 key3 key4)"

# ---- dd ------------------------------------------------------------
"$GB"dd form=xdr "$WORK/a.rsf" "$WORK/x.rsf"
check "dd to xdr" "    esize=4 type=float form=xdr " \
    "$("$GB"in "$WORK/x.rsf" | sed -n 3p)"
# big-endian on disk: 1.0f is 3f 80 00 00 rather than 00 00 80 3f.
check "dd xdr byte order" "3f 80 00 00" \
    "$(od -An -tx1 -N4 "$(binof "$WORK/x.rsf")" | tr -s ' ' | sed 's/^ //;s/ $//')"

"$GB"dd form=native "$WORK/x.rsf" "$WORK/y.rsf"
check "dd xdr round trip" "same" \
    "$(cmp -s "$WORK/a.rsf@" "$(binof "$WORK/y.rsf")" && echo same || echo differs)"

"$GB"dd form=ascii "$WORK/a.rsf" "$WORK/t.rsf"
check "dd to ascii" "    esize=0 type=float form=ascii " \
    "$("$GB"in "$WORK/t.rsf" | sed -n 3p)"
# an ascii binary has no byte count to report.
check "dd ascii counts" "$(printf '\t6 elements')" \
    "$("$GB"in "$WORK/t.rsf" | sed -n 6p)"
"$GB"dd form=native "$WORK/t.rsf" "$WORK/u.rsf"
check "dd ascii round trip" "same" \
    "$(cmp -s "$WORK/a.rsf@" "$(binof "$WORK/u.rsf")" && echo same || echo differs)"

"$GB"dd type=int "$WORK/a.rsf" "$WORK/i.rsf"
check "dd to int" "    esize=4 type=int form=native " \
    "$("$GB"in "$WORK/i.rsf" | sed -n 3p)"
check "dd int values" \
    "   0:             1            2            3            4            5" \
    "$("$GB"disfil "$WORK/i.rsf" | sed -n 1p)"

# a dash in the destination slot is the standard stream, so a tool can
# sit in the middle of a pipe. it must not create a file named "-".
check "dd through a pipe" \
    "$("$GB"disfil "$WORK/a.rsf")" \
    "$("$GB"dd form=xdr "$WORK/a.rsf" - | "$GB"dd form=native - | \
       "$GB"disfil)"
check "no file named dash" "absent" \
    "$(test -e "$WORK/-" && echo present || echo absent)"

# a form that only float has is refused rather than silently ignored.
"$GB"dd type=int form=xdr "$WORK/a.rsf" "$WORK/bad.rsf" 2>/dev/null
check "dd rejects int+xdr" "1" "$?"

# ---- spike ---------------------------------------------------------
# a generator is analytic by construction: every expectation below is
# what the parameters say, not another program's output.
check "spike default is ones" "5" \
    "$("$GB"spike n1=5 | "$GB"attr want=total)"
# a sampling interval of zero or below lays out no axis (T13).
check "spike refuses d1=0" "1" \
    "$("$GB"spike n1=5 d1=0 2>&1 >/dev/null | grep -c 'd1=0 must be positive')"
check "spike refuses a negative d2" "1" \
    "$("$GB"spike n1=5 n2=2 d2=-1 >/dev/null 2>&1; echo $?)"
# a position past int, or nan, is refused while a double: its cast came
# before the range test (issue #720)
refuses "spike refuses k1=nan" "spike: k1=nan outside 0..n1=5" /dev/null spike n1=5 k1=nan
refuses "spike refuses k1=1e30" "spike: k1=1000000000000000000000000000000 outside 0..n1=5" \
    /dev/null spike n1=5 k1=1e30
refuses "spike refuses k2=-inf" "spike: k2=-inf outside 0..n2=3" /dev/null spike n1=5 n2=3 k2=-inf
check "spike default mean" "1" \
    "$("$GB"spike n1=5 | "$GB"attr want=mean)"
check "spike places one spike" \
    "   0:             0            0            1            0            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"disfil)"
check "spike per-spike magnitudes" \
    "$(printf '   0:             0            1            0            0            3\n   5:             0')" \
    "$("$GB"spike n1=6 nsp=2 k1=2,5 mag=1,3 | "$GB"disfil)"
check "spike coincident spikes add" "2" \
    "$("$GB"spike n1=5 nsp=2 k1=3,3 | "$GB"attr want=max)"
# mags 5,7,7: the norm is sqrt(25+49+49) = sqrt(123).
check "spike short mag list repeats its last entry" "11.090536" \
    "$("$GB"spike n1=6 nsp=3 k1=2,4,6 mag=5,7 | "$GB"attr want=norm)"
# k1 with no k2 marks the whole of axis 2: one spike per column.
check "spike k on one axis spans the others" "3" \
    "$("$GB"spike n1=4 n2=3 k1=2 | "$GB"attr want=nonzero)"
check "spike axis defaults" \
    '    n1=3           d1=0.004       o1=0          label1="Time" unit1="s" ' \
    "$("$GB"spike n1=3 "$WORK/sp.rsf" && "$GB"in "$WORK/sp.rsf" | sed -n 4p)"
check "spike axis 2 defaults" \
    '    n2=2           d2=0.1         o2=0          label2="Distance" unit2="km" ' \
    "$("$GB"spike n1=3 n2=2 "$WORK/sp2.rsf" && "$GB"in "$WORK/sp2.rsf" | sed -n 5p)"
check "spike axis overrides" \
    '    n1=4           d1=5           o1=100        label1="Depth" unit1="m" ' \
    "$("$GB"spike n1=4 d1=5 o1=100 label1=Depth unit1=m "$WORK/sp3.rsf" \
       && "$GB"in "$WORK/sp3.rsf" | sed -n 4p)"
# a bad parameter is refused before the output exists.
check "spike rejects k beyond the axis" "1" \
    "$("$GB"spike n1=5 k1=9 "$WORK/spbad.rsf" >/dev/null 2>&1; echo $?)"
check "spike wrote nothing from it" "absent" \
    "$(test -e "$WORK/spbad.rsf" && echo present || echo absent)"
check "spike requires n1" "1" \
    "$("$GB"spike n2=5 "$WORK/spbad2.rsf" >/dev/null 2>&1; echo $?)"
check "spike rejects more entries than nsp" "1" \
    "$("$GB"spike n1=5 k1=2,3 >/dev/null 2>&1; echo $?)"

# ---- window --------------------------------------------------------
# the fixture is 1..6 as 3x2 with d1=0.5 o1=-1, d2=2 o2=0: keeping
# index 1 of axis 1 keeps the values 2 and 5, and so on, arithmetic
# a reader can redo from the binary spelled out above.
check "window f and n select by index" \
    "   0:             2            5" \
    "$("$GB"window f1=1 n1=1 "$WORK/a.rsf" - | "$GB"disfil)"
check "window j decimates" \
    "   0:             1            3            4            6" \
    "$("$GB"window j1=2 < "$WORK/a.rsf" | "$GB"disfil)"
check "window j rescales d and keeps o" \
    '    n1=2           d1=1           o1=-1         label1="Time" unit1="s" ' \
    "$("$GB"window j1=2 "$WORK/a.rsf" "$WORK/wj.rsf" \
       && "$GB"in "$WORK/wj.rsf" | sed -n 4p)"
check "window f moves o" \
    '    n1=2           d1=0.5         o1=-0.5       label1="Time" unit1="s" ' \
    "$("$GB"window f1=1 "$WORK/a.rsf" "$WORK/wf.rsf" \
       && "$GB"in "$WORK/wf.rsf" | sed -n 4p)"
# the coordinates on axis 1 are -1, -0.5, 0: the bounds are inclusive.
check "window min and max select by coordinate" \
    "   0:             2            3            5            6" \
    "$("$GB"window min1=-0.5 max1=0 < "$WORK/a.rsf" | "$GB"disfil)"
check "window selects on a higher axis" \
    "   0:             4            5            6" \
    "$("$GB"window f2=1 < "$WORK/a.rsf" | "$GB"disfil)"
check "window negative f counts from the end" \
    "   0:             3            6" \
    "$("$GB"window f1=-1 < "$WORK/a.rsf" | "$GB"disfil)"
# a length-1 axis moves behind the others unless told not to.
check "window squeezes a windowed-out axis" \
    '    n1=2           d1=2           o1=0' \
    "$("$GB"window n1=1 "$WORK/a.rsf" "$WORK/ws.rsf" \
       && "$GB"in "$WORK/ws.rsf" | sed -n 4p | cut -c1-38)"
check "window squeeze=n keeps the axis in place" \
    '    n1=1' \
    "$("$GB"window squeeze=n n1=1 < "$WORK/a.rsf" | "$GB"in | sed -n 4p | cut -c1-8)"
# refusals happen before the output exists.
check "window rejects n beyond the axis" "1" \
    "$("$GB"window n1=99 "$WORK/a.rsf" "$WORK/wbad.rsf" >/dev/null 2>&1; echo $?)"
check "window wrote nothing from it" "absent" \
    "$(test -e "$WORK/wbad.rsf" && echo present || echo absent)"
check "window rejects f beyond the axis" "1" \
    "$("$GB"window f1=9 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "window rejects an axis the input lacks" "1" \
    "$("$GB"window n5=1 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "window rejects an empty coordinate window" "1" \
    "$("$GB"window min1=99 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# window must not disturb what it keeps, whatever the element type.
"$GB"dd form=xdr "$WORK/a.rsf" "$WORK/wx.rsf"
check "window passes xdr through untouched" \
    "$("$GB"disfil "$WORK/a.rsf")" \
    "$("$GB"window "$WORK/wx.rsf" - | "$GB"dd form=native - | "$GB"disfil)"

# ---- smooth --------------------------------------------------------
# rect=2 is the triangle 1,2,1 over 4: an impulse becomes exactly
# 0.25 0.5 0.25, and the edge folds its overhang back in.
check "smooth impulse response" \
    "   0:             0         0.25          0.5         0.25            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"smooth rect1=2 | "$GB"disfil)"
check "smooth folds the edge" \
    "   0:          0.75         0.25            0            0" \
    "$("$GB"spike n1=4 k1=1 | "$GB"smooth rect1=2 | "$GB"disfil)"
# rect=3 tells a mirror from a clamp: the tap two outside the edge
# lands on sample 1, so the impulse becomes 5/9 3/9 1/9, not 6/9 2/9.
check "smooth mirrors rather than clamps" \
    "   0:     0.5555556   0.33333334   0.11111111            0            0" \
    "$("$GB"spike n1=5 k1=1 | "$GB"smooth rect1=3 | "$GB"disfil)"
# the fold is what keeps a constant exactly constant.
check "smooth keeps a constant constant" "1" \
    "$("$GB"spike n1=6 | "$GB"smooth rect1=3 | "$GB"attr want=min)"
# two passes of 1,2,1/4 are 1,4,6,4,1 over 16: the peak is 0.375.
check "smooth repeat cascades" "0.375" \
    "$("$GB"spike n1=7 k1=4 | "$GB"smooth rect1=2 repeat=2 | "$GB"attr want=max)"
# axes smooth separably: the 2d peak is 0.5 * 0.5.
check "smooth smooths two axes" "0.25" \
    "$("$GB"spike n1=3 n2=3 k1=2 k2=2 | "$GB"smooth rect1=2 rect2=2 \
       | "$GB"attr want=max)"
check "smooth conserves the total" "0.11111111" \
    "$("$GB"spike n1=3 n2=3 k1=2 k2=2 | "$GB"smooth rect1=2 rect2=2 \
       | "$GB"attr want=mean)"
check "smooth refuses non-float data" "1" \
    "$("$GB"dd type=int "$WORK/a.rsf" - | "$GB"smooth rect1=2 \
       >/dev/null 2>&1; echo $?)"
check "smooth rejects an axis the input lacks" "1" \
    "$("$GB"smooth rect5=2 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "smooth rejects rect below one" "1" \
    "$("$GB"smooth rect1=0 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# a rect far wider than the axis returns at once: the fold is modular
# in the period 2n, not one axis length per step, and a constant is
# still exactly constant under it. a watchdog stands in for
# timeout(1), which macOS lacks; a run it has to kill exits 143.
# the shell reports the killed watchdog ("Terminated: 15") when it
# reaps it, which can fall outside a single command's redirection;
# the whole dance runs in a subshell whose stderr is /dev/null
sm_rc=$(
    (
        "$GB"spike n1=5 | "$GB"smooth rect1=1000000 > "$WORK/sm_wide.rsf" &
        sm_pid=$!
        ( sleep 10; kill "$sm_pid" ) > /dev/null &
        sm_dog=$!
        wait "$sm_pid"
        rc=$?
        kill "$sm_dog"
        wait "$sm_dog"
        echo "$rc"
    ) 2>/dev/null
)
check "smooth returns at once on a rect far wider than the axis" "0 1" \
    "$sm_rc $("$GB"attr want=max < "$WORK/sm_wide.rsf" 2>/dev/null)"

# ---- cat -----------------------------------------------------------
# two copies of the fixture: totals and orders are arithmetic.
check "cat stacks on a new axis" "12" \
    "$("$GB"cat "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"attr want=total)"
check "cat joins more than 64 inputs" "420" \
    "$("$GB"cat $(i=0; while [ $i -lt 70 ]; do printf '%s ' "$WORK/a.rsf"; i=$((i + 1)); done) | "$GB"attr want=total)"
check "cat new axis is defined" \
    "    n3=2           d3=1           o3=0          " \
    "$("$GB"cat "$WORK/a.rsf" "$WORK/a.rsf" > "$WORK/cc.rsf" \
       && "$GB"in "$WORK/cc.rsf" | sed -n 6p)"
check "cat along axis 1 interleaves rows" \
    "   0:             1            2            3            1            2" \
    "$("$GB"cat axis=1 "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "cat along axis 2 appends blocks" \
    "   5:             6            1            2            3            4" \
    "$("$GB"cat axis=2 "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"disfil | sed -n 2p)"
# distinct inputs, so the order of the blocks is what is checked:
# the fixture then a cube of ones on the fixture's grid, since cat
# refuses a d that differs on an axis it does not join (issue #152).
check "cat keeps its inputs in order" \
    "   5:             6            1            1            1            1" \
    "$("$GB"spike n1=3 n2=2 d1=0.5 o1=-1 d2=2 "$WORK/ones.rsf" && "$GB"cat axis=2 \
       "$WORK/a.rsf" "$WORK/ones.rsf" | "$GB"disfil | sed -n 2p)"
check "cat reads stdin where dash names it" "12" \
    "$("$GB"cp "$WORK/a.rsf" - | "$GB"cat axis=2 - "$WORK/a.rsf" \
       | "$GB"attr want=total)"
check "cat refuses a shape mismatch" "1" \
    "$("$GB"spike n1=4 "$WORK/c4.rsf" && "$GB"cat axis=2 "$WORK/a.rsf" \
       "$WORK/c4.rsf" >/dev/null 2>&1; echo $?)"
# an input with more axes than the first must not have its extra
# elements silently dropped: caught passing before it was checked.
check "cat refuses a hidden extra axis" "1" \
    "$("$GB"spike n1=3 n2=2 n3=2 d1=0.5 o1=-1 d2=2 "$WORK/c3d.rsf" && "$GB"cat axis=2 \
       "$WORK/a.rsf" "$WORK/c3d.rsf" >/dev/null 2>&1; echo $?)"
# named on the concatenated axis itself, the extra axis is welcome:
# a 3x2 counts as n3=1 there, so 6 plus 12 elements make 18.
check "cat concatenates mixed dimensionality on the named axis" "18" \
    "$("$GB"cat axis=3 "$WORK/a.rsf" "$WORK/c3d.rsf" | "$GB"attr want=total)"
check "cat refuses mixed formats" "1" \
    "$("$GB"dd type=int "$WORK/a.rsf" "$WORK/ci.rsf" && "$GB"cat \
       "$WORK/a.rsf" "$WORK/ci.rsf" >/dev/null 2>&1; echo $?)"

# ---- transp --------------------------------------------------------
# 3x2 transposed is 2x3: the binary reads down the old columns.
check "transp binary" \
    "$(printf '   0:             1            4            2            5            3\n   5:             6')" \
    "$("$GB"transp < "$WORK/a.rsf" | "$GB"disfil)"
check "transp swaps the axes whole" \
    '    n1=2           d1=2           o1=0          ' \
    "$("$GB"transp "$WORK/a.rsf" "$WORK/tp.rsf" \
       && "$GB"in "$WORK/tp.rsf" | sed -n 4p)"
check "transp moves the label with its axis" \
    '    n2=3           d2=0.5         o2=-1         label2="Time" unit2="s" ' \
    "$("$GB"in "$WORK/tp.rsf" | sed -n 5p)"
check "transp past the last axis pads with one" \
    "    n3=3           d3=0.5         o3=-1         label3=\"Time\" unit3=\"s\" " \
    "$("$GB"transp plane=13 < "$WORK/a.rsf" | "$GB"in | sed -n 6p)"
check "transp twice is the identity" \
    "$("$GB"disfil "$WORK/a.rsf")" \
    "$("$GB"transp < "$WORK/a.rsf" | "$GB"transp - - | "$GB"disfil)"
check "transp rejects a degenerate plane" "1" \
    "$("$GB"transp plane=11 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- pad -----------------------------------------------------------
check "pad puts zeros before and moves o" \
    "   0:             0            1            2            3            0" \
    "$("$GB"pad beg1=1 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "pad origin follows beg" \
    '    n1=4           d1=0.5         o1=-1.5       label1="Time" unit1="s" ' \
    "$("$GB"pad beg1=1 "$WORK/a.rsf" "$WORK/pp.rsf" \
       && "$GB"in "$WORK/pp.rsf" | sed -n 4p)"
# zeros change no norm: the padded file keeps sqrt(91).
check "pad end2 appends a zero block" "9" \
    "$("$GB"pad end2=1 < "$WORK/a.rsf" | "$GB"attr want=total)"
check "pad zeros carry no energy" "9.539392" \
    "$("$GB"pad end2=1 < "$WORK/a.rsf" | "$GB"attr want=norm)"
check "pad n1out sets the total" \
    "5" \
    "$("$GB"pad n1out=5 < "$WORK/a.rsf" | "$GB"in | sed -n 4p | sed 's/.*n1=\([0-9]*\).*/\1/')"
check "pad never removes anything" "1" \
    "$("$GB"pad n1out=2 "$WORK/a.rsf" "$WORK/pbad.rsf" >/dev/null 2>&1; echo $?)"
check "pad wrote nothing from it" "absent" \
    "$(test -e "$WORK/pbad.rsf" && echo present || echo absent)"
check "pad refuses a lying n1out" "1" \
    "$("$GB"pad end1=1 n1out=9 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- reverse -------------------------------------------------------
check "reverse flips axis 1" \
    "$(printf '   0:             3            2            1            6            5\n   5:             4')" \
    "$("$GB"reverse which=1 < "$WORK/a.rsf" | "$GB"disfil)"
check "reverse coordinates follow the flip" \
    '    n1=3           d1=-0.5        o1=0          label1="Time" unit1="s" ' \
    "$("$GB"reverse which=1 "$WORK/a.rsf" "$WORK/rv.rsf" \
       && "$GB"in "$WORK/rv.rsf" | sed -n 4p)"
check "reverse flips axis 2" \
    "   0:             4            5            6            1            2" \
    "$("$GB"reverse which=2 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "reverse opt=n leaves the header alone" \
    '    n1=3           d1=0.5         o1=-1         label1="Time" unit1="s" ' \
    "$("$GB"reverse which=1 opt=n < "$WORK/a.rsf" | "$GB"in | sed -n 4p)"
check "reverse rejects an axis the input lacks" "1" \
    "$("$GB"reverse which=4 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- put -----------------------------------------------------------
check "put reshapes without touching values" \
    "$("$GB"disfil "$WORK/a.rsf")" \
    "$("$GB"put n1=6 n2=1 < "$WORK/a.rsf" | "$GB"disfil)"
check "put rewrites the shape" \
    "6" \
    "$("$GB"put n1=6 n2=1 < "$WORK/a.rsf" | "$GB"in | sed -n 4p | sed 's/.*n1=\([0-9]*\).*/\1/')"
check "put sets a label and a number" \
    '    n2=2           d2=2           o2=-0.5       label2="Offset" ' \
    "$("$GB"put label2=Offset o2=-0.5 < "$WORK/a.rsf" | "$GB"in | sed -n 5p)"
check "put never resizes" "1" \
    "$("$GB"put n1=7 "$WORK/a.rsf" "$WORK/qbad.rsf" >/dev/null 2>&1; echo $?)"
check "put wrote nothing from it" "absent" \
    "$(test -e "$WORK/qbad.rsf" && echo present || echo absent)"
check "put refuses the binary's own keys" "1" \
    "$("$GB"put data_format=native_int < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- scale ---------------------------------------------------------
check "scale multiplies" \
    "   0:             2            4            6            8           10" \
    "$("$GB"scale dscale=2 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "scale accepts the older spelling" \
    "   0:             2            4            6            8           10" \
    "$("$GB"scale rscale=2 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
# axis=1 normalizes each trace by its own peak: 3 and 6 here.
check "scale axis=1 normalizes per trace" \
    "   0:    0.33333334    0.6666667            1    0.6666667    0.8333333" \
    "$("$GB"scale axis=1 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "scale axis=2 normalizes the pane" "0.16666667" \
    "$("$GB"scale axis=2 < "$WORK/a.rsf" | "$GB"attr want=min)"
# norm=l2: 3 and 4 on one trace are divided by 5.
check "scale axis=1 norm=l2 divides by the trace's euclidean norm" \
    "   0:           0.6            0          0.8" \
    "$("$GB"spike n1=3 nsp=2 k1=1,3 mag=3,4 | "$GB"scale axis=1 norm=l2 | "$GB"disfil)"
refuses "scale refuses norm= with axis=0" "scale: norm= says how to normalize" \
    "$WORK/a.rsf" scale norm=l2
check "scale refuses a constant and a normalization together" "1" \
    "$("$GB"scale dscale=2 axis=1 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "scale rejects an axis the input lacks" "1" \
    "$("$GB"scale axis=5 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# an empty axis inside the block is refused before the output opens.
printf 'n1=0\nn2=3\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n\014\014\004' \
    > "$WORK/sc_empty.rsf"
refuses "scale axis=1 refuses an empty axis 1" "scale: axis 1 is empty" \
    "$WORK/sc_empty.rsf" scale axis=1

# ---- add -----------------------------------------------------------
check "add sums element by element" \
    "   0:             2            4            6            8           10" \
    "$("$GB"add "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "add scale=1,-1 cancels" "0" \
    "$("$GB"add scale=1,-1 "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"attr want=norm)"
check "add mode=mul multiplies" \
    "   0:             1            4            9           16           25" \
    "$("$GB"add mode=mul "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "add mode=div divides" "1" \
    "$("$GB"add mode=div "$WORK/a.rsf" "$WORK/a.rsf" | "$GB"attr want=max)"
# the constant is added before the factor: (1+10)*2 is 22.
check "add applies add before scale" "22" \
    "$("$GB"add scale=2 add=10 "$WORK/a.rsf" | "$GB"disfil | sed -n 1p \
       | sed 's/ *0: *//' | cut -d' ' -f1)"
check "add refuses a shape mismatch" "1" \
    "$("$GB"add "$WORK/a.rsf" "$WORK/c4.rsf" >/dev/null 2>&1; echo $?)"
check "add refuses non-float data" "1" \
    "$("$GB"add "$WORK/a.rsf" "$WORK/ci.rsf" >/dev/null 2>&1; echo $?)"
check "add rejects an unknown mode" "1" \
    "$("$GB"add mode=q "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# one shape is not one grid: inputs whose origins or intervals differ
# on any axis sample different points, and are refused by name (the
# first review's 3.12).
"$GB"put o1=0 < "$WORK/a.rsf" > "$WORK/a_o1.rsf"
"$GB"put d2=3 < "$WORK/a.rsf" > "$WORK/a_d2.rsf"
refuses "add refuses inputs whose o1 differ, by name" \
    "add: input 2 has o1=0, the first has o1=-1" \
    "$WORK/a.rsf" add - "$WORK/a_o1.rsf"
refuses "add refuses inputs whose d2 differ, by name" \
    "add: input 2 has d2=3, the first has d2=2" \
    "$WORK/a.rsf" add - "$WORK/a_d2.rsf"

# ---- math ----------------------------------------------------------
check "math arithmetic over the input" \
    "   0:             3            5            7            9           11" \
    "$("$GB"math result='input*2+1' < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "math expr= says the same" \
    "   0:             3            5            7            9           11" \
    "$("$GB"math expr='input*2+1' < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "math refuses both spellings at once" "1" \
    "$("$GB"math result='input' expr='input' < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "math out= names the destination" \
    "6" \
    "$("$GB"math result='input' out="$WORK/mo.rsf" < "$WORK/a.rsf" \
       && "$GB"attr want=total "$WORK/mo.rsf")"
# x1 is the coordinate o1+i*d1: -1, -0.5, 0 here.
check "math x1 is the axis 1 coordinate" \
    "   0:            -1         -0.5            0           -1         -0.5" \
    "$("$GB"math result='x1' < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "math x2 is the axis 2 coordinate" \
    "   0:             0            0            0            2            2" \
    "$("$GB"math result='x2' < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "math generates from a shape" \
    "   0:             0            1            4            9" \
    "$("$GB"math n1=4 d1=1 o1=0 result='x1^2' | "$GB"disfil)"
check "math knows pi" "-1" \
    "$("$GB"math n1=1 result='cos(pi)' | "$GB"disfil | sed 's/ *0: *//')"
check "math power associates right" "512" \
    "$("$GB"math n1=1 result='2^3^2' | "$GB"disfil | sed 's/ *0: *//')"
check "math binds a file variable" "0" \
    "$("$GB"math y="$WORK/a.rsf" result='input-y' < "$WORK/a.rsf" \
       | "$GB"attr want=norm)"
check "math rejects a broken expression" "1" \
    "$("$GB"math result='input*' < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "math rejects an unknown function" "1" \
    "$("$GB"math result='foo(input)' < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "math rejects a key the expression never uses" "1" \
    "$("$GB"math result='input' stray=3 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "math requires the expression" "1" \
    "$("$GB"math < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "math refuses input in generator mode" "1" \
    "$("$GB"math n1=5 result='input' >/dev/null 2>&1; echo $?)"

# ---- stack ---------------------------------------------------------
# the fixture's two traces are 1,2,3 and 4,5,6: every statistic below
# is arithmetic over those pairs.
check "stack means by default" \
    "   0:           2.5          3.5          4.5" \
    "$("$GB"stack < "$WORK/a.rsf" | "$GB"disfil)"
check "stack keeps the axis at one sample" \
    "    n2=1" \
    "$("$GB"stack "$WORK/a.rsf" "$WORK/st.rsf" \
       && "$GB"in "$WORK/st.rsf" | sed -n 5p | cut -c1-8)"
check "stack collapses axis 1 too" \
    "   0:             2            5" \
    "$("$GB"stack axis=1 < "$WORK/a.rsf" | "$GB"disfil)"
check "stack op=sum" \
    "   0:             5            7            9" \
    "$("$GB"stack op=sum < "$WORK/a.rsf" | "$GB"disfil)"
check "stack op=rms" \
    "   0:     2.9154758    3.8078866    4.7434163" \
    "$("$GB"stack op=rms < "$WORK/a.rsf" | "$GB"disfil)"
check "stack op=min" \
    "   0:             1            2            3" \
    "$("$GB"stack op=min < "$WORK/a.rsf" | "$GB"disfil)"
check "stack op=max" \
    "   0:             4            5            6" \
    "$("$GB"stack op=max < "$WORK/a.rsf" | "$GB"disfil)"
check "stack op=prod" \
    "   0:             4           10           18" \
    "$("$GB"stack op=prod < "$WORK/a.rsf" | "$GB"disfil)"
check "stack rejects an unknown op" "1" \
    "$("$GB"stack op=q < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "stack rejects an axis the input lacks" "1" \
    "$("$GB"stack axis=5 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- spray ---------------------------------------------------------
check "spray replicates along a new axis" \
    "$(printf '   0:             1            2            3            1            2\n   5:             3            4            5            6            4\n  10:             5            6')" \
    "$("$GB"spray axis=2 n=2 < "$WORK/a.rsf" | "$GB"disfil)"
check "spray defines the new axis" \
    '    n2=2           d2=3           o2=5          ' \
    "$("$GB"spray axis=2 n=2 d=3 o=5 "$WORK/a.rsf" "$WORK/sy.rsf" \
       && "$GB"in "$WORK/sy.rsf" | sed -n 5p)"
check "spray on axis 1 repeats samples" \
    "   0:             1            1            2            2            3" \
    "$("$GB"spray axis=1 n=2 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "spray requires n" "1" \
    "$("$GB"spray axis=2 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- rotate --------------------------------------------------------
check "rotate wraps axis 1" \
    "   0:             3            1            2            6            4" \
    "$("$GB"rotate rot1=1 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "rotate wraps axis 2" \
    "   0:             4            5            6            1            2" \
    "$("$GB"rotate rot2=1 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "rotate negative goes the other way" \
    "   0:             2            3            1            5            6" \
    "$("$GB"rotate rot1=-1 < "$WORK/a.rsf" | "$GB"disfil | sed -n 1p)"
check "rotate leaves the header alone" \
    '    n1=3           d1=0.5         o1=-1         label1="Time" unit1="s" ' \
    "$("$GB"rotate rot1=1 < "$WORK/a.rsf" | "$GB"in | sed -n 4p)"
check "rotate rejects an axis the input lacks" "1" \
    "$("$GB"rotate rot5=1 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# an empty axis is refused before the wrap takes its modulus.
printf 'n1=0\nn2=3\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n\014\014\004' \
    > "$WORK/rot_empty1.rsf"
printf 'n1=3\nn2=0\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n\014\014\004' \
    > "$WORK/rot_empty2.rsf"
refuses "rotate refuses an empty axis 1" "rotate: the input holds nothing" \
    "$WORK/rot_empty1.rsf" rotate rot1=1
refuses "rotate refuses an empty axis 2" "rotate: the input holds nothing" \
    "$WORK/rot_empty2.rsf" rotate rot1=1

# ---- sort ----------------------------------------------------------
# input-4 makes the values -3..2, so magnitude and sign differ.
"$GB"math expr='input-4' < "$WORK/a.rsf" > "$WORK/sn.rsf"
check "sort descends by magnitude" \
    "$(printf '   0:             3            2            2            1            1\n   5:             0')" \
    "$("$GB"sort < "$WORK/sn.rsf" | "$GB"disfil)"
check "sort ascends when asked" \
    "   0:             0            1            1            2            2" \
    "$("$GB"sort order=asc < "$WORK/sn.rsf" | "$GB"disfil | sed -n 1p)"
check "sort absolute=n keeps the signs" \
    "   0:            -3           -2           -1            0            1" \
    "$("$GB"sort order=asc absolute=n < "$WORK/sn.rsf" | "$GB"disfil | sed -n 1p)"
check "sort rejects an unknown order" "1" \
    "$("$GB"sort order=q < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# a nan goes last in either order and the numbers keep their order
# (issue #482): a comparison with a nan is false both ways, and qsort
# left [1 nan 8] as it was under order=desc. float [-3 nan 8 nan 1],
# then double [1 nan 8], written by hand.
printf '\000\000\100\300\000\000\300\177\000\000\000\101\000\000\300\177\000\000\200\077' \
    > "$WORK/snan.rsf@"
printf 'n1=5\nesize=4\ndata_format="native_float"\nin="snan.rsf@"\n' > "$WORK/snan.rsf"
printf '\000\000\000\000\000\000\360\077\000\000\000\000\000\000\370\177\000\000\000\000\000\000\040\100' \
    > "$WORK/snand.rsf@"
printf 'n1=3\nesize=8\ndata_format="native_double"\nin="snand.rsf@"\n' > "$WORK/snand.rsf"
sortvals() {
    "$GB"sort "$@" | "$GB"disfil | sed 's/^ *[0-9]*: *//' | tr -s ' \n' ' ' | sed 's/^ //; s/ $//'
}
check "sort puts a nan last, descending" "8 3 1 nan nan" \
    "$(sortvals < "$WORK/snan.rsf")"
check "sort puts a nan last, ascending" "1 3 8 nan nan" \
    "$(sortvals order=asc < "$WORK/snan.rsf")"
check "sort puts a nan last, descending with signs" "8 1 -3 nan nan" \
    "$(sortvals absolute=n < "$WORK/snan.rsf")"
check "sort puts a nan last, ascending with signs" "-3 1 8 nan nan" \
    "$(sortvals order=asc absolute=n < "$WORK/snan.rsf")"
check "sort puts a nan last in double data" "8 1 nan" \
    "$(sortvals < "$WORK/snand.rsf")"

# ---- cut -----------------------------------------------------------
check "cut zeroes by index" \
    "$(printf '   0:             1            0            3            4            0\n   5:             6')" \
    "$("$GB"cut f1=1 n1=1 < "$WORK/a.rsf" | "$GB"disfil)"
check "cut zeroes by coordinate" \
    "$(printf '   0:             1            2            3            0            0\n   5:             0')" \
    "$("$GB"cut min2=2 < "$WORK/a.rsf" | "$GB"disfil)"
check "cut strides its zeroing" \
    "$(printf '   0:             0            2            0            0            5\n   5:             0')" \
    "$("$GB"cut j1=2 < "$WORK/a.rsf" | "$GB"disfil)"
check "cut leaves the header alone" \
    '    n1=3           d1=0.5         o1=-1         label1="Time" unit1="s" ' \
    "$("$GB"cut f1=1 < "$WORK/a.rsf" | "$GB"in | sed -n 4p)"
check "cut rejects an axis the input lacks" "1" \
    "$("$GB"cut n5=1 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- mask ----------------------------------------------------------
check "mask is one inside and zero outside" \
    "$(printf '   0:             0            1            1            1            1\n   5:             0')" \
    "$("$GB"mask min=2 max=5 < "$WORK/a.rsf" | "$GB"disfil)"
check "mask writes int data" \
    "    esize=4 type=int form=native " \
    "$("$GB"mask min=2 < "$WORK/a.rsf" | "$GB"in | sed -n 3p)"
check "mask with min alone is a threshold" \
    "$(printf '   0:             0            0            0            1            1\n   5:             1')" \
    "$("$GB"mask min=4 < "$WORK/a.rsf" | "$GB"disfil)"
check "mask requires a bound" "1" \
    "$("$GB"mask < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# a bound is compared in the input's own type (issue #485): the float
# sample spike writes for 0.1 is inside min=0.1 and max=0.1 both; the
# same sample widened to double is 0.10000000149..., past max=0.1.
"$GB"spike n1=3 k1=2 mag=0.1 > "$WORK/m01.rsf"
maskvals() {
    "$GB"mask "$@" | "$GB"disfil | sed 's/^ *[0-9]*: *//' | tr -s ' \n' ' ' | sed 's/^ //; s/ $//'
}
check "mask keeps a float sample on max=0.1" "1 1 1" \
    "$(maskvals max=0.1 < "$WORK/m01.rsf")"
check "mask keeps a float sample on min=0.1" "0 1 0" \
    "$(maskvals min=0.1 < "$WORK/m01.rsf")"
check "mask keeps a float sample on min=0.1 max=0.1" "0 1 0" \
    "$(maskvals min=0.1 max=0.1 < "$WORK/m01.rsf")"
check "[control] mask compares double data in double" "1 0 1" \
    "$("$GB"dd type=double < "$WORK/m01.rsf" | "$GB"mask max=0.1 | "$GB"disfil | sed 's/^ *[0-9]*: *//' | tr -s ' \n' ' ' | sed 's/^ //; s/ $//')"

# ---- interleave ----------------------------------------------------
# distinct inputs, so the plane order is what is checked.
check "interleave alternates planes" \
    "   5:             1            4            5            6            1" \
    "$("$GB"interleave axis=2 "$WORK/a.rsf" "$WORK/ones.rsf" \
       | "$GB"disfil | sed -n 2p)"
check "interleave grows the axis" \
    "    n2=4" \
    "$("$GB"interleave axis=2 "$WORK/a.rsf" "$WORK/a.rsf" > "$WORK/il.rsf" \
       && "$GB"in "$WORK/il.rsf" | sed -n 5p | cut -c1-8)"
check "interleave alternates samples on axis 1" \
    "   0:             1            1            2            1            3" \
    "$("$GB"interleave axis=1 "$WORK/a.rsf" "$WORK/ones.rsf" \
       | "$GB"disfil | sed -n 1p)"
check "interleave wants at least two inputs" "1" \
    "$("$GB"interleave "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "interleave refuses a shape mismatch" "1" \
    "$("$GB"interleave axis=2 "$WORK/a.rsf" "$WORK/c4.rsf" \
       >/dev/null 2>&1; echo $?)"
# the output axis comes from the inputs' common shape, so the order of
# the inputs does not change it (issue #481): a first input whose
# header stops before axis= gave n2=0 and no samples at exit 0.
"$GB"spike n1=3 > "$WORK/il_1d.rsf"
"$GB"spike n1=3 n2=2 mag=2 | "$GB"stack axis=2 > "$WORK/il_n21.rsf"
for il_first in il_1d il_n21; do
    il_second=il_n21
    [ "$il_first" = il_n21 ] && il_second=il_1d
    check "interleave axis=2 $il_first $il_second takes the axis from the common shape" \
        "n2=2 6" \
        "$("$GB"interleave axis=2 "$WORK/$il_first.rsf" "$WORK/$il_second.rsf" > "$WORK/il_c.rsf" \
           && echo "$(grep -a -o '^n2=[0-9]*' "$WORK/il_c.rsf" | tail -1) $("$GB"attr want=total < "$WORK/il_c.rsf")")"
done
check "interleave axis=3 past the first input's axes keeps every plane" \
    "   0:             1            1            1            2            2" \
    "$("$GB"put n3=1 < "$WORK/il_n21.rsf" > "$WORK/il_n311.rsf" \
       && "$GB"interleave axis=3 "$WORK/il_1d.rsf" "$WORK/il_n311.rsf" | "$GB"disfil | sed -n 1p)"

# ---- row names of a header table under reverse, rotate, pad, interleave, spray
# the names key1..keyN follow their rows (issue #483): every tool kept
# them where they were, so rows=year then returned another row's
# values. four rows year, day, hour, minute holding 1 2 3 4 over two
# traces, and a keyword= that is no row name and rides along.
"$GB"spike n1=4 n2=2 d1=1 | "$GB"math expr="x1+1" \
    | "$GB"put key1=year key2=day key3=hour key4=minute keyword=kept > "$WORK/tbl.rsf"
rowsof() {
    "$GB"window rows="$1" < "$2" | "$GB"disfil | sed 's/^ *[0-9]*: *//' | tr -s ' \n' ' ' | sed 's/^ //; s/ $//'
}
namesof() {
    grep -a -o -E '^key[0-9a-z]*="[a-z]*"' "$1" | tr '\n' ' ' | sed 's/ $//'
}
"$GB"reverse which=1 < "$WORK/tbl.rsf" > "$WORK/tbl_rev.rsf"
check "reverse which=1 moves the row names with their rows" \
    'keyword="kept" key1="minute" key2="hour" key3="day" key4="year" | 1 1' \
    "$(namesof "$WORK/tbl_rev.rsf") | $(rowsof year "$WORK/tbl_rev.rsf")"
check "reverse which=1 opt=n moves them too" "1 1" \
    "$("$GB"reverse which=1 opt=n < "$WORK/tbl.rsf" > "$WORK/tbl_rvn.rsf" && rowsof year "$WORK/tbl_rvn.rsf")"
check "[control] reverse which=2 leaves the row names" \
    'key1="year" key2="day" key3="hour" key4="minute" keyword="kept"' \
    "$("$GB"reverse which=2 < "$WORK/tbl.rsf" > "$WORK/tbl_rv2.rsf" && namesof "$WORK/tbl_rv2.rsf")"
"$GB"rotate rot1=1 < "$WORK/tbl.rsf" > "$WORK/tbl_rot.rsf"
check "rotate rot1=1 moves the row names with their rows" \
    'keyword="kept" key1="minute" key2="year" key3="day" key4="hour" | 1 1' \
    "$(namesof "$WORK/tbl_rot.rsf") | $(rowsof year "$WORK/tbl_rot.rsf")"
check "rotate rot1=-1 moves them the other way" "4 4" \
    "$("$GB"rotate rot1=-1 < "$WORK/tbl.rsf" > "$WORK/tbl_rtm.rsf" && rowsof minute "$WORK/tbl_rtm.rsf")"
"$GB"pad beg1=1 end1=1 < "$WORK/tbl.rsf" > "$WORK/tbl_pad.rsf"
check "pad beg1=1 moves the row names and leaves a padded row unnamed" \
    'keyword="kept" key2="year" key3="day" key4="hour" key5="minute" | 1 1' \
    "$(namesof "$WORK/tbl_pad.rsf") | $(rowsof year "$WORK/tbl_pad.rsf")"
check "[control] pad end1=1 leaves the row names" \
    'key1="year" key2="day" key3="hour" key4="minute" keyword="kept"' \
    "$("$GB"pad end1=1 < "$WORK/tbl.rsf" > "$WORK/tbl_pe.rsf" && namesof "$WORK/tbl_pe.rsf")"
# interleave alternates the names while they stay unique; where two
# rows would share one, as with tables that share names, a name picks
# no row, so the names are dropped and one line on stderr says so.
"$GB"spike n1=4 n2=2 d1=1 | "$GB"math expr="10*(x1+1)" \
    | "$GB"put key1=lat key2=lon key3=elev key4=depth > "$WORK/tbl2.rsf"
"$GB"interleave axis=1 "$WORK/tbl.rsf" "$WORK/tbl2.rsf" > "$WORK/tbl_il.rsf"
check "interleave axis=1 alternates distinct row names as the rows" \
    'keyword="kept" key1="year" key2="lat" key3="day" key4="lon" key5="hour" key6="elev" key7="minute" key8="depth" | 20 20 | 2 2' \
    "$(namesof "$WORK/tbl_il.rsf") | $(rowsof lon "$WORK/tbl_il.rsf") | $(rowsof day "$WORK/tbl_il.rsf")"
"$GB"interleave axis=1 "$WORK/tbl.rsf" "$WORK/tbl.rsf" > "$WORK/tbl_ils.rsf" 2> "$WORK/tbl_ils.err"
check "interleave axis=1 drops row names that would repeat, said once" \
    'keyword="kept" | 1 | 1' \
    "$(namesof "$WORK/tbl_ils.rsf") | $(wc -l < "$WORK/tbl_ils.err" | tr -d ' ') | $(grep -c '^interleave: axis=1 would give two rows the name "day", so the row names' "$WORK/tbl_ils.err")"
check "interleave axis=1 of shared names leaves no row to pick by name" "1" \
    "$("$GB"window rows=day < "$WORK/tbl_ils.rsf" 2>&1 >/dev/null | grep -c 'no key1=..key8= holds it')"
"$GB"spike n1=4 n2=2 > "$WORK/tbl_bare.rsf"
check "interleave axis=1 leaves the rows of an unnamed input unnamed" \
    'keyword="kept" key1="year" key3="day" key5="hour" key7="minute"' \
    "$("$GB"interleave axis=1 "$WORK/tbl.rsf" "$WORK/tbl_bare.rsf" > "$WORK/tbl_ilb.rsf" && namesof "$WORK/tbl_ilb.rsf")"
"$GB"spray axis=1 n=2 < "$WORK/tbl.rsf" > "$WORK/tbl_spr.rsf" 2> "$WORK/tbl_spr.err"
check "spray axis=1 drops the row names, said once" \
    'keyword="kept" | 1 | 1' \
    "$(namesof "$WORK/tbl_spr.rsf") | $(wc -l < "$WORK/tbl_spr.err" | tr -d ' ') | $(grep -c '^spray: axis=1 moves the rows of the header table to axis 2' "$WORK/tbl_spr.err")"
check "spray axis=1 leaves no name to pick a row by" "1" \
    "$("$GB"window rows=year < "$WORK/tbl_spr.rsf" 2>&1 >/dev/null | grep -c 'no key1=..key2= holds it')"
check "[control] spray axis=2 keeps the row names" \
    'key1="year" key2="day" key3="hour" key4="minute" keyword="kept" | 1 1 1 1' \
    "$("$GB"spray axis=2 n=2 < "$WORK/tbl.rsf" > "$WORK/tbl_sp2.rsf" && echo "$(namesof "$WORK/tbl_sp2.rsf") | $(rowsof year "$WORK/tbl_sp2.rsf")")"

# ---- noise ---------------------------------------------------------
# randomness is checked statistically in the reference tests; here
# the analytic cases: zero-variance noise is exactly its mean, and
# the same seed makes the same bytes.
check "noise with var=0 adds nothing" \
    "$("$GB"disfil "$WORK/a.rsf")" \
    "$("$GB"noise var=0 < "$WORK/a.rsf" | "$GB"disfil)"
check "noise rep with var=0 is the mean everywhere" \
    "$(printf '   0:             5            5            5            5            5\n   5:             5')" \
    "$("$GB"noise rep=y var=0 mean=5 < "$WORK/a.rsf" | "$GB"disfil)"
check "noise uniform with range=0 is the mean everywhere" "2" \
    "$("$GB"noise rep=y type=uniform range=0 mean=2 < "$WORK/a.rsf" \
       | "$GB"attr want=max)"
check "noise repeats under one seed" \
    "$("$GB"noise seed=9 < "$WORK/a.rsf" | "$GB"disfil)" \
    "$("$GB"noise seed=9 < "$WORK/a.rsf" | "$GB"disfil)"
check "noise differs under another" "differs" \
    "$(x=$("$GB"noise seed=9 < "$WORK/a.rsf" | "$GB"disfil); \
       y=$("$GB"noise seed=10 < "$WORK/a.rsf" | "$GB"disfil); \
       [ "$x" = "$y" ] && echo same || echo differs)"
check "noise rejects an unknown type" "1" \
    "$("$GB"noise type=q < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "noise keeps var= and range= apart" "1" \
    "$("$GB"noise type=uniform var=1 < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"

# ---- headermath ----------------------------------------------------
# the fixture as an int table: 3 named rows, 2 traces, rows r1..r3
# holding 1,2,3 and 4,5,6.
"$GB"dd type=int "$WORK/a.rsf" "$WORK/hm.rsf"
"$GB"put key1=r1 key2=r2 key3=r3 "$WORK/hm.rsf" "$WORK/hmk.rsf"
check "headermath reads a named row" \
    "   0:            20           50" \
    "$("$GB"headermath expr='r2*10' < "$WORK/hmk.rsf" | "$GB"disfil)"
check "headermath N is the trace index" \
    "   0:             0            1" \
    "$("$GB"headermath expr='N' < "$WORK/hmk.rsf" | "$GB"disfil)"
check "headermath combines rows" \
    "   0:             2            2" \
    "$("$GB"headermath expr='r3-r1' < "$WORK/hmk.rsf" | "$GB"disfil)"
# a float table works the same way.
"$GB"put key1=r1 key2=r2 key3=r3 "$WORK/a.rsf" "$WORK/hmf.rsf"
check "headermath reads a float table" \
    "   0:             6           15" \
    "$("$GB"headermath expr='r1+r2+r3' < "$WORK/hmf.rsf" | "$GB"disfil)"
check "headermath collapses axis 1 and writes float" \
    "    esize=4 type=float form=native " \
    "$("$GB"headermath expr='N' < "$WORK/hmk.rsf" | "$GB"in | sed -n 3p)"
check "headermath rejects a name no key gives" "1" \
    "$("$GB"headermath expr='depth' < "$WORK/hmk.rsf" >/dev/null 2>&1; echo $?)"
check "headermath requires expr" "1" \
    "$("$GB"headermath < "$WORK/hmk.rsf" >/dev/null 2>&1; echo $?)"

# ---- the phase 2 exit pipeline -------------------------------------
# PLAN sect. 8: spike | window | smooth | attr against an analytic
# reference. a 2-high spike lands at local index 2 of 5 after the
# window, the two decimated traces keep it, and rect=2 spreads it to
# 0.5 1 0.5: ten elements, six nonzero, peak 1, mean 2*2/10.
PIPE_OUT=$("$GB"spike n1=9 n2=4 k1=5 mag=2 | \
           "$GB"window f1=2 n1=5 j2=2 | \
           "$GB"smooth rect1=2 | \
           "$GB"attr)
check "pipeline total"   "10"  "$(printf '%s\n' "$PIPE_OUT" | sed -n 's/.*total = //p')"
check "pipeline nonzero" "6"   "$(printf '%s\n' "$PIPE_OUT" | sed -n 's/.*nonzero = //p')"
check "pipeline mean"    "0.4" "$(printf '%s\n' "$PIPE_OUT" | sed -n 's/.*mean = //p')"
check "pipeline max"     "1"   "$(printf '%s\n' "$PIPE_OUT" | sed -n 's/.* max = \(.*\) at.*/\1/p')"

# ---- describe -------------------------------------------------------
# the flow engine reads this to resolve parameter defaults before it
# computes a task key, and to reject a typo at plan time. --describe
# must exit zero regardless; parsing what it says needs python3.
for t in in attr disfil cp dd spike window smooth cat transp pad reverse put scale add math stack spray rotate sort cut mask interleave noise headermath; do
    check "$t --describe exits 0" "0" \
        "$("$GB"$t --describe > /dev/null 2>&1; echo $?)"
done
if [ -n "$PY" ]; then
for t in in attr disfil cp dd spike window smooth cat transp pad reverse put scale add math stack spray rotate sort cut mask interleave noise headermath; do
    check "$t --describe is valid json naming itself" "$t" \
        "$("$GB"$t --describe 2>/dev/null | python3 -c \
           'import json,sys; print(json.load(sys.stdin)["name"])' 2>/dev/null)"
done
check "describe carries the schema tag" "$NAME.tool/1" \
    "$("$GB"in --describe | python3 -c \
       'import json,sys; print(json.load(sys.stdin)["schema"])')"
check "describe reports a default for a bool" "false" \
    "$("$GB"in --describe | python3 -c \
       'import json,sys; d=json.load(sys.stdin)
print([p["default"] for p in d["params"] if p["name"]=="json"][0])')"
check "describe lists the universal options too" "yes" \
    "$("$GB"cp --describe | python3 -c \
       'import json,sys; d=json.load(sys.stdin)
names=[p["name"] for p in d["universal"]]
print("yes" if "output" in names and "help" in names else "no")')"
else
    skips=$((skips + 28))
fi

# ---- enum choices ---------------------------------------------------
# an enum is held to its declared values at parse time, before any
# output exists, and the refusal names them (the 2026-10-10 review, T6).
check "an enum value outside its choices is refused by name" "1" \
    "$("$GB"add mode=sub "$WORK/a.rsf" "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'mode=sub is not one of add, mul, or div')"
check "a two-valued enum says 'or' once" "1" \
    "$("$GB"sort order=up < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'order=up is not one of desc or asc')"
check "an enum value inside its choices passes" "0" \
    "$("$GB"sort order=asc < "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "describe lists the choices" "1" \
    "$("$GB"add --describe | grep -c '"choices":\["add","mul","div"\]')"

# ---- unknown options ------------------------------------------------
# an option a tool does not declare used to be bound silently, so
# `in --jsonn file.rsf` swallowed the filename and then complained
# about the header instead of about the typo.
check "unknown long option is refused" "1" \
    "$("$GB"in --jsonn "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
check "unknown long option names itself" "1" \
    "$("$GB"in --jsonn "$WORK/a.rsf" 2>&1 >/dev/null | grep -c "no option named 'jsonn'")"
check "unknown key= is refused too" "1" \
    "$("$GB"dd nosuchkey=3 "$WORK/a.rsf" >/dev/null 2>&1; echo $?)"
# and the real ones are still accepted, in both grammars.
check "declared option still works, key= form" "3.5" \
    "$("$GB"attr want=mean "$WORK/a.rsf")"
check "declared option still works, --key form" "3.5" \
    "$("$GB"attr --want mean "$WORK/a.rsf")"

# ---- the launcher's help and verb order ----------------------------
# `gb help` is the usage, as --help and -h are (U2); an option typed
# before the verb is told the order instead of being taken for a tool
# name (P7). a usage that was asked for is output, as a tool's --help
# is (issue #257): on stdout at exit 0 with nothing on stderr, so a
# pipe to a pager pages it. a bare call, and a word the launcher does
# not know, keep the usage or their message on stderr at exit 1 with
# nothing on stdout.
check "gb help, --help and -h print the usage on stdout, exit 0, nothing on stderr" "" \
    "$(for ask in help --help -h; do
           "$BUILD/$PREFIX" "$ask" > "$WORK/help.out" 2> "$WORK/help.err" \
               || echo "$PREFIX $ask exits $?"
           [ "$(grep -c '^usage:' "$WORK/help.out")" = 1 ] \
               || echo "$PREFIX $ask prints no usage on stdout"
           [ -s "$WORK/help.err" ] && echo "$PREFIX $ask writes on stderr"
       done)"
check "gb help through a pipe is the usage" "1" \
    "$("$BUILD/$PREFIX" help | grep -c "^usage: $PREFIX <tool> \[args\]$")"
check "a bare gb keeps the usage on stderr, exit 1, nothing on stdout" "1 0 1" \
    "$("$BUILD/$PREFIX" > "$WORK/help.out" 2> "$WORK/help.err"; echo $?) $(wc -c < "$WORK/help.out" | tr -d ' ') $(grep -c '^usage:' "$WORK/help.err")"
check "a word gb does not know keeps its message on stderr, exit 1, nothing on stdout" "1 0 1 1 0 1" \
    "$("$BUILD/$PREFIX" nosuchword > "$WORK/help.out" 2> "$WORK/help.err"; echo $?) $(wc -c < "$WORK/help.out" | tr -d ' ') $(grep -c "no tool named 'nosuchword'" "$WORK/help.err") $("$BUILD/$PREFIX" --nosuchword > "$WORK/help.out" 2> "$WORK/help.err"; echo $?) $(wc -c < "$WORK/help.out" | tr -d ' ') $(grep -c "no verb or tool named '--nosuchword'" "$WORK/help.err")"
check "an option before the verb is told the order" "1" \
    "$("$BUILD/$PREFIX" -f flow.py plan 2>&1 >/dev/null | grep -c 'options follow the verb: '"$PREFIX"' plan -f flow.py')"

# ---- discovery ------------------------------------------------------
# gb doc renders the tool's --help on stdout; gb find greps the registry.
check "doc shows a parameter and its default" "1" \
    "$("$GB" doc smooth | grep -c 'rect\[1-9\]=1')"
check "doc names an unknown tool" "1" \
    "$("$GB" doc nosuchtool >/dev/null 2>&1; echo $?)"
# a name as gb list prints it, with the prefix, is a name doc and find
# take: gb list says gbwindow, and gb doc gbwindow was refused (#251).
check "doc takes a tool's name with the prefix" "0" \
    "$("$GB" doc "${PREFIX}window" > "$WORK/doc_pre.txt" 2>/dev/null; "$GB" doc window > "$WORK/doc_bare.txt"; cmp -s "$WORK/doc_pre.txt" "$WORK/doc_bare.txt"; echo $?)"
check "doc takes every name that list prints" "0" \
    "$("$GB" list | while read -r name rest; do "$GB" doc "$name" >/dev/null 2>&1 || echo "$name"; done | wc -l | tr -d ' ')"
check "find takes a tool's name with the prefix" "1" \
    "$("$GB" find "${PREFIX}window" | grep -c "^${PREFIX}window ")"
check "doc mentions the universal options" "1" \
    "$("$GB" doc cp | grep -c 'universal options:')"
# the examples write named files, so they need GB_DATAPATH; the line
# above them says so, in gb doc and on the page (issue #252).
check "doc says its examples run with GB_DATAPATH set" "1" \
    "$("$GB" doc add | grep -c '^examples (each one runs in ci with GB_DATAPATH set, ')"
check "the tool page says its examples run with GB_DATAPATH set" "1" \
    "$(grep -c '^Every example below runs in ci with `GB_DATAPATH` set, ' \
        "$(dirname "$0")/../../../docs/tools/add.md")"
# an example that needs an optional python module says so wherever it
# is shown, with the extra that brings it (issue #258).
check "doc shows what an example needs" "1" \
    "$("$GB" doc noisecorr | grep -c '^    needs: scipy (pip install scipy, or the sim extra: pip install '"$NAME"'\[sim\])$')"
check "describe carries what an example needs" "1" \
    "$("$GB"membrane --describe | grep -c '"expect":"[^"]*","refuses":false,"needs":\["scipy"\]')"
check "describe carries an empty needs" "1" \
    "$("$GB"cp --describe | grep -c '"refuses":false,"needs":\[\]')"
check "the tool page shows what an example needs" "1" \
    "$(grep -c '^Needs scipy (pip install scipy, or the sim extra: ' \
        "$(dirname "$0")/../../../docs/tools/noisecorr.md")"
check "find matches a summary" "0" \
    "$("$GB" find triangle >/dev/null; echo $?)"
check "find reaches parameter names, an axis family as one row" "3 2" \
    "$("$GB" find 'rect1' | grep -c -e '^  rect1=' -e '^  rect\[1-9\]=') $("$GB" find 'rect1' | grep -c '^  rect\[1-9\]=')"
check "find with no match exits one" "1" \
    "$("$GB" find zzznevermatches >/dev/null 2>&1; echo $?)"
# gb find reads all its words as one pattern, lists a tool named by it
# first, prints the line of a description that matched, an axis family
# once, and says so on a miss (issue #253).
check "find joins its words into one pattern" "1 ${PREFIX}agc" \
    "$("$GB" find automatic gain | grep -c "^${PREFIX}") $("$GB" find automatic gain | cut -d' ' -f1)"
check "find lists the tool its pattern names first" "${PREFIX}window ${PREFIX}gain" \
    "$("$GB" find window | head -n 1 | cut -d' ' -f1) $("$GB" find gain | head -n 1 | cut -d' ' -f1)"
check "find prints the line of a description that matched" "yes 0" \
    "$("$GB" find gain | grep -q '^  in the description: ' && echo yes) $("$GB" find gain | grep '^  in the description: ' | grep -vic gain)"
check "find prints smooth's rect1 to rect9 as one row" "1" \
    "$("$GB" find triangle | awk -v t="${PREFIX}smooth" '$1 == t {on = 1; next} /^[^ ]/ {on = 0} on && /^  rect/ {n++} END {print n + 0}')"
check "find says on stderr that nothing matched, and where" \
    "$PREFIX: no tool matches 'zzz never'; the programs $NAME does not have are listed in docs/migrating/from-madagascar.md" \
    "$("$GB" find zzz never 2>&1 >/dev/null)"
check "find rejects a broken pattern" "2" \
    "$("$GB" find '(' >/dev/null 2>&1; echo $?)"

# ---- universal flags ------------------------------------------------
check "tool --version exits 0" "0" \
    "$("$GB"in --version > /dev/null 2>&1; echo $?)"
check "tool --help exits 0" "0" \
    "$("$GB"in --help > /dev/null 2>&1; echo $?)"
# --help carries the full generated reference, PLAN sect. 5.2.
check "help carries the generated reference" "1" \
    "$("$GB"window --help 2>/dev/null | grep -c 'squeeze=true')"
check "help shows the universal options too" "1" \
    "$("$GB"cp --help 2>/dev/null | grep -c 'universal options:')"
# a help that was asked for is output: --help, -h and help=y print on
# stdout the bytes gb doc prints, for every tool of gb list, and
# nothing on stderr, so the sentence under the universal options is
# true through either door (issue #257).
check "--help is gb doc on stdout for every tool, by link and by name" "" \
    "$("$GB" list | while read -r name rest; do
           tool=${name#"$PREFIX"}
           "$GB" doc "$tool" > "$WORK/doc.out"
           "$BUILD/$name" --help > "$WORK/help.out" 2> "$WORK/help.err" \
               || echo "$name --help exits $?"
           cmp -s "$WORK/doc.out" "$WORK/help.out" \
               || echo "$name --help is not $PREFIX doc $tool"
           [ -s "$WORK/help.err" ] && echo "$name --help writes on stderr"
           "$GB" "$tool" help=y 2>> "$WORK/help.err" | cmp -s - "$WORK/doc.out" \
               || echo "$PREFIX $tool help=y is not $PREFIX doc $tool"
           [ -s "$WORK/help.err" ] && echo "$PREFIX $tool help=y writes on stderr"
       done)"
check "-h is --help" "0" \
    "$("$GB"window -h 2>&1 | cmp -s - "$WORK/doc_bare.txt"; echo $?)"
both="\`${PREFIX}window --help\` and \`$PREFIX doc window\` print this text; "
check "the sentence under the universal options names both doors" "1 1" \
    "$("$GB"window --help | grep -c "^$both") $("$GB" doc window | grep -c "^$both")"
check "the launcher's help says doc and --help are one manual" "1 1" \
    "$("$BUILD/$PREFIX" help 2>&1 | grep -c "^  $PREFIX doc <tool>  *a tool's manual, on stdout") $("$BUILD/$PREFIX" help 2>&1 | grep -c "^  $PREFIX <tool> --help  *the same manual")"
# the short usage answers a slip, a bare call at a terminal, and stays
# on stderr at exit 1 with nothing on stdout.
onpty() {
    # onpty <seconds> <tool> [args...]: the tool with its standard
    # input on a pseudo-terminal nobody types at, its stdout in
    # pty.out and its stderr in pty.err. prints the exit status, or
    # "waits" when the tool was still reading after the seconds given
    # (it is stopped then), or "nopty" where the machine has no
    # pseudo-terminal. with eof for the seconds, the end of input
    # (ctrl-d) is typed at the terminal, and the tool has 10 seconds.
    _wait=$1
    shift
    "$PY" -c '
import os, subprocess, sys
wait, work, argv = sys.argv[1], sys.argv[2], sys.argv[3:]
try:
    m, s = os.openpty()
except (AttributeError, OSError):
    print("nopty")
    sys.exit(0)
with open(work + "/pty.out", "wb") as out, open(work + "/pty.err", "wb") as err:
    p = subprocess.Popen(argv, stdin=s, stdout=out, stderr=err)
    os.close(s)
    if wait == "eof":
        os.write(m, b"\x04")
        wait = 10
    wait = float(wait)
    try:
        print(p.wait(timeout=wait))
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        print("waits")
os.close(m)
' "$_wait" "$WORK" "$@"
}
if [ -n "$PY" ] && [ "$(onpty 5 true)" = "0" ]; then
check "a bare call at a terminal keeps the short usage on stderr, exit 1" "1 0 1 0" \
    "$(onpty 10 "$GB"window) $(wc -c < "$WORK/pty.out" | tr -d ' ') $(grep -c '^usage:' "$WORK/pty.err") $(grep -c '^universal options:' "$WORK/pty.err")"
else
    printf 'tools_smoke: skipping 1 terminal check (python3 or a pseudo-terminal not found)\n' >&3
    skips=$((skips + 1))
fi
# ---- an input on stdin that no - names -------------------------------
# cat, add and interleave read their positionals alone, so a call
# ported without the - never reads what was piped in. the result has a
# plausible shape and the exit is 0, so the tool says it in one line,
# for a pipe and for a file; the output and the exit status do not
# change, and nothing is said for /dev/null (what a flow gives a first
# stage), a closed descriptor, a terminal, or a - that reads the input
# (issue #248).
for t in cat add interleave; do
    "$GB$t" pack=y "$WORK/a.rsf" "$WORK/a.rsf" < /dev/null \
        > "$WORK/unread_null.rsf" 2> "$WORK/unread_null.err"
    check "$t with /dev/null on stdin says nothing" "0 0" \
        "$? $(wc -c < "$WORK/unread_null.err" | tr -d ' ')"
    check "$t says a pipe on stdin that no - names is not read" \
        "0 $t: the standard input is a pipe and no - names it, so it is not read" \
        "$(cat "$WORK/a.rsf" | "$GB$t" pack=y "$WORK/a.rsf" "$WORK/a.rsf" 2> "$WORK/unread.err" > "$WORK/unread_pipe.rsf"; echo $?) $(cat "$WORK/unread.err")"
    check "$t says a file on stdin that no - names is not read" \
        "0 $t: the standard input is a file and no - names it, so it is not read" \
        "$("$GB$t" pack=y "$WORK/a.rsf" "$WORK/a.rsf" < "$WORK/a.rsf" 2> "$WORK/unread.err" > "$WORK/unread_file.rsf"; echo $?) $(cat "$WORK/unread.err")"
    check "$t writes the same bytes whatever is on stdin" "0 0" \
        "$(cmp -s "$WORK/unread_null.rsf" "$WORK/unread_pipe.rsf"; echo $?) $(cmp -s "$WORK/unread_null.rsf" "$WORK/unread_file.rsf"; echo $?)"
    check "$t with a closed stdin says nothing" "0 0 0" \
        "$("$GB$t" pack=y "$WORK/a.rsf" "$WORK/a.rsf" <&- 2> "$WORK/unread.err" > "$WORK/unread_shut.rsf"; echo $?) $(wc -c < "$WORK/unread.err" | tr -d ' ') $(cmp -s "$WORK/unread_null.rsf" "$WORK/unread_shut.rsf"; echo $?)"
    check "$t says nothing where a - names the pipe" "0 0" \
        "$("$GB"cp < "$WORK/a.rsf" | "$GB$t" pack=y - "$WORK/a.rsf" 2> "$WORK/unread.err" > /dev/null; echo $?) $(wc -c < "$WORK/unread.err" | tr -d ' ')"
done
check "interleave, one file short, says first that the pipe is not read" \
    "1 interleave: the standard input is a pipe and no - names it, so it is not read interleave: between 2 and 64 inputs" \
    "$("$GB"cp < "$WORK/a.rsf" | "$GB"interleave "$WORK/a.rsf" 2> "$WORK/unread.err" > /dev/null; echo $?) $(tr '\n' ' ' < "$WORK/unread.err" | sed 's/ $//')"
if [ -n "$PY" ] && [ "$(onpty 5 true)" = "0" ]; then
check "cat with a terminal on stdin says nothing" "0 0" \
    "$(onpty 10 "$GB"cat pack=y "$WORK/a.rsf" "$WORK/a.rsf") $(wc -c < "$WORK/pty.err" | tr -d ' ')"
else
    printf 'tools_smoke: skipping 1 terminal check (python3 or a pseudo-terminal not found)\n' >&3
    skips=$((skips + 1))
fi
# ---- parameters, no input, and a terminal on stdin ------------------
# a tool given parameters and no input, at a terminal, read the
# keyboard without a word. it now says so in one line and then reads
# as before: the end of input typed at the terminal is refused as an
# empty input is. a tool that reads no input (spike, math when it
# generates), one whose input is named, and one that wants two files
# (correlate, interleave) and so refuses the call say nothing more
# than they did; a python-backed tool keeps its own refusal, and the
# launcher adds no line to it (issue #266).
if [ -n "$PY" ] && [ "$(onpty 5 true)" = "0" ]; then
tty_line() {
    printf '%s: no input is named and the standard input is a terminal: name an rsf file or pipe one in, or type it here\n' "$1"
}
for t in "window n1=2" "cat axis=2" "attr want=max" "in --json" "nmo v=2000"; do
    "$GB"${t%% *} ${t#* } < /dev/null > /dev/null 2> "$WORK/tty_null.err"
    check "$t at a terminal says its one line, and then reads" "1 0" \
        "$(onpty eof "$GB"${t%% *} ${t#* }) $( (tty_line "${t%% *}"; cat "$WORK/tty_null.err") | cmp -s - "$WORK/pty.err"; echo $?)"
done
check "window n1=2 at a terminal says its line before it waits" "waits 0 0" \
    "$(onpty 2 "$GB"window n1=2) $(tty_line window | cmp -s - "$WORK/pty.err"; echo $?) $(wc -c < "$WORK/pty.out" | tr -d ' ')"
check "spike n1=5 at a terminal says nothing" "0 0" \
    "$(onpty 10 "$GB"spike n1=5 pack=y) $(wc -c < "$WORK/pty.err" | tr -d ' ')"
check "math generating at a terminal says nothing" "0 0" \
    "$(onpty 10 "$GB"math n1=5 result=x1 pack=y) $(wc -c < "$WORK/pty.err" | tr -d ' ')"
check "window with its input named says nothing at a terminal" "0 0 0" \
    "$(onpty 10 "$GB"window n1=2 pack=y "$WORK/a.rsf") $(wc -c < "$WORK/pty.err" | tr -d ' ') $(onpty 10 "$GB"window n1=2 pack=y -i "$WORK/a.rsf")"
"$GB"correlate maxlag=3 < /dev/null > /dev/null 2> "$WORK/tty_null.err"
check "correlate with no file keeps its refusal alone at a terminal" "1 0" \
    "$(onpty 10 "$GB"correlate maxlag=3) $(cmp -s "$WORK/tty_null.err" "$WORK/pty.err"; echo $?)"
"$GB"interleave axis=1 < /dev/null > /dev/null 2> "$WORK/tty_null.err"
check "interleave with no file keeps its refusal alone at a terminal" "1 0" \
    "$(onpty 10 "$GB"interleave axis=1) $(cmp -s "$WORK/tty_null.err" "$WORK/pty.err"; echo $?)"
check "the launcher adds no line to a python-backed tool at a terminal" "0" \
    "$(onpty 10 "$GB"grey out="$WORK/tty.png" > /dev/null; grep -c 'the standard input is a terminal' "$WORK/pty.err")"
check "a tool with parameters and a pipe on stdin says nothing" "0" \
    "$("$GB"cp < "$WORK/a.rsf" | "$GB"window n1=2 2>&1 > /dev/null | wc -c | tr -d ' ')"
else
    printf 'tools_smoke: skipping 13 terminal checks (python3 or a pseudo-terminal not found)\n' >&3
    skips=$((skips + 13))
fi
# ---- an output that is a terminal -----------------------------------
# a tool whose output is a terminal (the redirect forgotten, or a
# pipeline that ends without one) wrote its header and then the
# binary there, bytes that are not text. it now writes the header
# alone, with no blank line and no separator after it, holds the
# binary back, and says so in one line on stderr that counts the
# bytes, at exit 0. an ascii output is text and is written as a pipe
# receives it; a named output is whole, with nothing on the terminal;
# a refusal stays alone; and a terminal named as the output
# (out=/dev/stdout) is a terminal too (issue #266).
ontty() {
    # ontty <command line>: the line, run by sh -c with $GB and $WORK
    # set, its standard output on a pseudo-terminal that passes bytes
    # as they are, its standard input on /dev/null. what the terminal
    # received goes to tty.out and stderr to pty.err; prints the exit
    # status of the line, or "waits" after 30 seconds.
    GB="$GB" WORK="$WORK" "$PY" -c '
import os, select, subprocess, sys, termios, time
work, line = sys.argv[1], sys.argv[2]
m, s = os.openpty()
attr = termios.tcgetattr(s)
attr[1] &= ~termios.OPOST
termios.tcsetattr(s, termios.TCSANOW, attr)
with open(work + "/pty.err", "wb") as err:
    p = subprocess.Popen(["sh", "-c", line], stdin=subprocess.DEVNULL,
                         stdout=s, stderr=err)
os.close(s)
got, done, t0 = b"", False, time.time()
while time.time() - t0 < 30:
    ready, _, _ = select.select([m], [], [], 0.05)
    if ready:
        try:
            chunk = os.read(m, 65536)
        except OSError:
            break
        if not chunk:
            break
        got += chunk
    elif done:
        break
    elif p.poll() is not None:
        done = True
try:
    print(p.wait(timeout=max(1.0, 30 - (time.time() - t0))))
except subprocess.TimeoutExpired:
    p.kill()
    p.wait()
    print("waits")
os.close(m)
with open(work + "/tty.out", "wb") as out:
    out.write(got)
' "$WORK" "$1"
}
if [ -n "$PY" ] && [ "$(ontty true)" = "0" ]; then
held_line() {
    printf '%s: the output is a terminal, so the header alone is written and %s bytes of binary are held back: redirect it (> out.rsf) or name the output (out=out.rsf) to keep them\n' "$1" "$2"
}
header_of() {
    # the header text of a packed stream: its lines before the blank
    # line that closes it.
    LC_ALL=C sed -n '/^$/q;p' "$1"
}
"$GB"spike n1=1000 n2=100 | cat > "$WORK/tty_pipe.rsf"
check "spike at a terminal writes its header alone and counts the bytes held back, exit 0" "0 0 0" \
    "$(ontty '"$GB"spike n1=1000 n2=100') $(header_of "$WORK/tty_pipe.rsf" | cmp -s - "$WORK/tty.out"; echo $?) $(held_line spike 400000 | cmp -s - "$WORK/pty.err"; echo $?)"
check "and no byte that is not text reaches the terminal" "0" \
    "$(LC_ALL=C tr -d '\11\12\40-\176' < "$WORK/tty.out" | wc -c | tr -d ' ')"
"$GB"spike n1=1000 n2=100 | "$GB"bandpass fhi=20 | cat > "$WORK/tty_pipe2.rsf"
check "a pipeline that ends at a terminal: the last stage holds its binary back and says so" "0 0 0" \
    "$(ontty '"$GB"spike n1=1000 n2=100 | "$GB"bandpass fhi=20') $(header_of "$WORK/tty_pipe2.rsf" | cmp -s - "$WORK/tty.out"; echo $?) $(held_line bandpass 400000 | cmp -s - "$WORK/pty.err"; echo $?)"
"$GB"spike n1=4 | "$GB"cp | cat > "$WORK/tty_pipe3.rsf"
check "a tool that copies bytes holds them back at a terminal too" "0 0 0" \
    "$(ontty '"$GB"spike n1=4 | "$GB"cp') $(header_of "$WORK/tty_pipe3.rsf" | cmp -s - "$WORK/tty.out"; echo $?) $(held_line cp 16 | cmp -s - "$WORK/pty.err"; echo $?)"
"$GB"spike n1=4 | "$GB"dd form=ascii | cat > "$WORK/tty_ascii.rsf"
check "an ascii output is written to a terminal as a pipe receives it, without a line" "0 0 0" \
    "$(ontty '"$GB"spike n1=4 | "$GB"dd form=ascii') $(cmp -s "$WORK/tty_ascii.rsf" "$WORK/tty.out"; echo $?) $(wc -c < "$WORK/pty.err" | tr -d ' ')"
check "a named output is whole, with nothing on the terminal and no line" "0 0 0 0" \
    "$(ontty '"$GB"spike n1=1000 n2=100 pack=y out="$WORK/tty_named.rsf"') $(wc -c < "$WORK/tty.out" | tr -d ' ') $(wc -c < "$WORK/pty.err" | tr -d ' ') $(cmp -s "$WORK/tty_pipe.rsf" "$WORK/tty_named.rsf"; echo $?)"
check "a refusal at a terminal stays alone" "1 0 0" \
    "$(ontty '"$GB"spike n1=4 | "$GB"window n1=9') $(grep -c 'held back' "$WORK/pty.err") $(wc -c < "$WORK/tty.out" | tr -d ' ')"
"$GB"spike n1=4 | cat > "$WORK/tty_pipe4.rsf"
check "a terminal named as the output holds the binary back as well" "0 0 0" \
    "$(ontty '"$GB"spike n1=4 out=/dev/stdout') $(header_of "$WORK/tty_pipe4.rsf" | cmp -s - "$WORK/tty.out"; echo $?) $(held_line spike 16 | cmp -s - "$WORK/pty.err"; echo $?)"
else
    printf 'tools_smoke: skipping 8 terminal checks (python3 or a pseudo-terminal not found)\n' >&3
    skips=$((skips + 8))
fi
# ---- a name that begins with the prefix and names no tool -----------
# the launcher reads such a name as a tool's link. it is a link left
# behind by a tool that is gone, or the launcher of a tool tree
# outside the checkout that was given a name with the prefix, which
# then answers every call this way; the message names both (issue
# #308).
ln -s "$BUILD/$PREFIX" "$WORK/${PREFIX}gonetool"
# the copy goes in a bin folder of its own, beside a lib that is the
# launcher's ../lib when it has one: an installed launcher may find a
# shared runtime (libomp) through a relative rpath, ../lib, as every
# conda build links it, which a copy anywhere else cannot follow
# (issue #472).
mkdir -p "$WORK/mine/bin"
if [ -d "$BUILD/../lib" ]; then
    ln -s "$(cd "$BUILD/../lib" && pwd)" "$WORK/mine/lib"
fi
cp "$BUILD/$PREFIX" "$WORK/mine/bin/${PREFIX}mine"
check "a stale link says what it may be, and exits 1" \
    "1 $PREFIX: no tool named 'gonetool': ${PREFIX}gonetool is a stale link, or a tool tree's launcher, whose name must not begin with $PREFIX. try \`$PREFIX list\`." \
    "$("$WORK/${PREFIX}gonetool" n1=3 > /dev/null 2> "$WORK/stale.err"; echo $?) $(cat "$WORK/stale.err")"
check "a launcher named with the prefix is told so, whatever it is asked" \
    "1 $PREFIX: no tool named 'mine': ${PREFIX}mine is a stale link, or a tool tree's launcher, whose name must not begin with $PREFIX. try \`$PREFIX list\`." \
    "$("$WORK/mine/bin/${PREFIX}mine" list > /dev/null 2> "$WORK/stale.err"; echo $?) $(cat "$WORK/stale.err")"
check "unknown tool exits 1" "1" \
    "$("$GB" nosuchtool > /dev/null 2>&1; echo $?)"
# the registry's own count, from the tool list codegen writes beside
# the sources, so a new tool moves it with no edit here.
ntools=$(sed -n 's/^TOOL_NAMES = //p' "$(dirname "$0")/../tools.mk" | wc -w | tr -d ' ')
check "list names every tool" "$ntools" \
    "$("$GB" list | wc -l | tr -d ' ')"
check "and the registry's tool list is not empty" "yes" \
    "$(test "$ntools" -gt 0 && echo yes || echo no)"
# a missing file is an error, not a silent empty report.
check "missing input exits 1" "1" \
    "$("$GB"in "$WORK/nope.rsf" > /dev/null 2>&1; echo $?)"
# the first refusal a newcomer meets is printed whole: with the path
# ahead of the advice, a long output name cut it at the error cap,
# mid-word ("...next to the heade").
long_name=$(awk 'BEGIN { for (i = 0; i < 104; i++) printf "o"; printf ".rsf" }')
check "the refusal without GB_DATAPATH is printed whole" \
    "spike: no GB_DATAPATH for the binary: set GB_DATAPATH to a scratch directory, or pack=y for one self-contained file (binary=beside puts it beside '$long_name')" \
    "$(cd "$WORK" && env -u GB_DATAPATH "$GB"spike n1=4 "$long_name" 2>&1 >/dev/null)"
# a GB_DATAPATH that cannot be written is refused in one line that
# names the variable and its value, not only a directory below it
# (issue #249). mode 555 binds no one running as root: then skipped.
mkdir -p "$WORK/dp_ro" && chmod 555 "$WORK/dp_ro"
if [ -w "$WORK/dp_ro" ]; then
    echo "  SKIP an unwritable GB_DATAPATH: this user writes every directory"
else
    check "an unwritable GB_DATAPATH is named, with its value, in one line" "1 1 1" \
        "$(cd "$WORK" && GB_DATAPATH="$WORK/dp_ro" "$GB"spike n1=4 ro.rsf 2>"$WORK/dp_ro.err" >/dev/null; echo $?) $(wc -l < "$WORK/dp_ro.err" | tr -d ' ') $(grep -c "under GB_DATAPATH=$WORK/dp_ro for the binary of 'ro.rsf'" "$WORK/dp_ro.err")"
fi
chmod 755 "$WORK/dp_ro"

# an open-parameter tool says so in --describe: the flow engine's
# plan-time validation reads this to defer undeclared keys to the
# tool instead of rejecting them.
check "describe carries open for put" "1" \
    "$("$GB"put --describe | grep -c '"open":true')"
check "describe carries open for math" "1" \
    "$("$GB"math --describe | grep -c '"open":true')"
check "describe carries closed for window" "1" \
    "$("$GB"window --describe | grep -c '"open":false')"

# ---- the history line ----------------------------------------------
# every writing tool stamps one line: "# <tool> <version> <params>
# < <inputs>", params rendered with = as : so no token in the line
# can parse as a key binding. no clock, no cwd, no user: rerunning
# the same command writes the same bytes.
VER=$("$GB"spike --version | awk '{print $2}')
"$GB"spike n1=4 mag=2 "$WORK/h1.rsf"
check "history line stamped" "1" \
    "$(grep -c "^# spike $VER " "$WORK/h1.rsf")"
check "history line carries the params" "1" \
    "$(grep '^# spike ' "$WORK/h1.rsf" | grep -c 'n1:4')"

"$GB"window n1=2 "$WORK/h1.rsf" "$WORK/h2.rsf"
check "history accumulates, upstream first" "spike window" \
    "$(grep '^# ' "$WORK/h2.rsf" | awk '{printf "%s%s", sep, $2; sep=" "}')"
check "history names the input" "1" \
    "$(grep '^# window ' "$WORK/h2.rsf" | grep -c '< .*h1.rsf')"

# same command, two directories: the headers must be byte-identical.
mkdir -p "$WORK/da" "$WORK/db"
(cd "$WORK/da" && "$GB"spike n1=4 mag=2 h.rsf)
(cd "$WORK/db" && "$GB"spike n1=4 mag=2 h.rsf)
# in= is the one line allowed to differ: it names each header's own
# binary in the mirror, absolutely.
grep -v '^ *in=' "$WORK/da/h.rsf" > "$WORK/da/h.noin"
grep -v '^ *in=' "$WORK/db/h.rsf" > "$WORK/db/h.noin"
check "history is deterministic" "same" \
    "$(cmp -s "$WORK/da/h.noin" "$WORK/db/h.noin" && echo same || echo differs)"

# a value carrying = must not smuggle a binding into the header.
"$GB"put v=a=b "$WORK/h1.rsf" "$WORK/h3.rsf"
check "history line binds nothing" "0" \
    "$(grep '^# put ' "$WORK/h3.rsf" | grep -c '=')"
check "history renders = as :" "1" \
    "$(grep '^# put ' "$WORK/h3.rsf" | grep -c 'v:a:b')"

# a value is stamped as the header carries it, not as it was typed:
# a float given in exponent form is positional in the line too, on a
# typed tool and on put alike. an int is digits and stays digits.
"$GB"spike n1=4 d1=1e-3 o1=2.5e1 "$WORK/h4.rsf"
check "history stamps a float as the header writes it" "1" \
    "$(grep '^# spike ' "$WORK/h4.rsf" | grep -c 'd1:0.001 o1:25')"
"$GB"put d1=1e-3 "$WORK/h1.rsf" "$WORK/h5.rsf"
check "history stamps put's floats the same way" "1" \
    "$(grep '^# put ' "$WORK/h5.rsf" | grep -c 'd1:0.001')"
check "the stamped value is the header's value" "1" \
    "$(grep -c '^d1=0.001$' "$WORK/h5.rsf")"

# a piped input is named as -, and the inherited line still rides.
check "history names a piped input as -" "2" \
    "$("$GB"window n1=2 < "$WORK/h1.rsf" | grep -c '^# ')"

# ---- fft1 ----------------------------------------------------------
# a constant of 4 has a spectrum of 4 in the zero bin and nothing
# else; 1/sqrt(4) and 1/4 are the other two scalings.
check "fft1 of a constant" \
    "   0:                 (4,0)                (0,0)                (0,0)" \
    "$("$GB"spike n1=4 | "$GB"fft1 | "$GB"disfil)"
check "fft1 norm=ortho scales by 1/sqrt(n)" \
    "   0:                 (2,0)                (0,0)                (0,0)" \
    "$("$GB"spike n1=4 | "$GB"fft1 norm=ortho | "$GB"disfil)"
check "fft1 norm=forward scales by 1/n" \
    "   0:                 (1,0)                (0,0)                (0,0)" \
    "$("$GB"spike n1=4 | "$GB"fft1 norm=forward | "$GB"disfil)"
# a spike at the third sample of eight, d=0.1: bins 0..4 at df=1.25.
check "fft1 frequency axis" \
    '    n1=5           d1=1.25        o1=0          label1="Frequency" unit1="Hz" ' \
    "$("$GB"spike n1=8 d1=0.1 k1=3 | "$GB"fft1 | "$GB"in | sed -n 4p)"
check "fft1 records the axis it replaced" "fft1_n=8 fft1_o1=0.5 fft1_d1=0.1" \
    "$("$GB"spike n1=8 d1=0.1 o1=0.5 k1=3 | "$GB"fft1 | grep -a '^fft1_[nod]' | tr '\n' ' ' | sed 's/ $//')"
check "fft1 inverse returns the spike" \
    "   0:             0            0            1            0            0" \
    "$("$GB"spike n1=8 d1=0.1 o1=0.5 k1=3 | "$GB"fft1 | "$GB"fft1 inv=y | "$GB"disfil | sed -n 1p)"
check "fft1 inverse returns the axis as typed" \
    '    n1=8           d1=0.1         o1=0.5        label1="Time" unit1="s" ' \
    "$("$GB"spike n1=8 d1=0.1 o1=0.5 k1=3 | "$GB"fft1 | "$GB"fft1 inv=y | "$GB"in | sed -n 4p)"
check "fft1 inverse leaves no bookkeeping behind" "0" \
    "$("$GB"spike n1=8 | "$GB"fft1 | "$GB"fft1 inv=y | grep -ac '^fft1_')"
# thirteen is prime: opt=y rounds it to fourteen, whose spectrum has
# eight bins; the inverse of the unpadded one knows it was odd.
check "fft1 opt=y pads a prime length" "fft1_n=14 n1=8" \
    "$("$GB"spike n1=13 | "$GB"fft1 opt=y | grep -a '^n1=\|^fft1_n=' | tr '\n' ' ' | sed 's/ $//')"
check "fft1 odd length round trips" "13" \
    "$("$GB"spike n1=13 | "$GB"fft1 | "$GB"fft1 inv=y | grep -a '^n1=' | sed 's/n1=//')"
check "fft1 n1= pads, and the axis follows the padded length" "n1=9 d1=0.625" \
    "$("$GB"spike n1=8 d1=0.1 | "$GB"fft1 n1=16 | grep -a '^n1=\|^d1=' | tr '\n' ' ' | sed 's/ $//')"
check "fft1 refuses to cut" "1" \
    "$("$GB"spike n1=8 | "$GB"fft1 n1=4 > /dev/null 2>&1; echo $?)"
check "fft1 refuses a spectrum without inv=y" "1" \
    "$("$GB"spike n1=8 | "$GB"fft1 | "$GB"fft1 > /dev/null 2>&1; echo $?)"
check "fft1 refuses a length that does not fit the spectrum" "1" \
    "$("$GB"spike n1=8 | "$GB"fft1 | "$GB"fft1 inv=y n1=12 > /dev/null 2>&1; echo $?)"
check "fft1 refuses an unknown norm" "1" \
    "$("$GB"spike n1=8 | "$GB"fft1 norm=sym > /dev/null 2>&1; echo $?)"
# past 2146636800, the largest length with no prime factor beyond 11
# that an int holds, opt=y has nothing to round up to: refused at once,
# where good_size counted on past INT_MAX (issue #174).
"$GB"spike n1=1 > "$WORK/fft_one.rsf"
refuses "fft1 opt=y refuses a length with no good size an int holds" \
    "fft1: opt=y finds no length at or above 2146636801" \
    "$WORK/fft_one.rsf" fft1 opt=y n1=2146636801
# a half spectrum of more than 2^30 bins has no real length an int
# holds, so inv=y refuses it whatever n1= says: its default length
# 2 (n - 1), and the two lengths a refusal names, were counted in an
# int and overflowed (issue #174). the header comes on a pipe with no
# samples behind it, and is refused before any is read. at 2^30 bins
# both lengths fit, and a wrong n1= is refused naming them.
fft_half() {
    printf 'n1=%s\nd1=1\nesize=8\ndata_format="native_complex"\nin="stdin"\n\n%s' "$1" "$SEP"
}
check "fft1 inv=y refuses a half spectrum of 2^30 + 2 bins" \
    "1 fft1: a half spectrum of 1073741826 bins has no real length an int holds (2147483650 or 2147483651 would)" \
    "$(fft_half 1073741826 | "$GB"fft1 inv=y > /dev/null 2> "$WORK/fft_half.err"; rc=$?; echo "$rc $(head -n 1 "$WORK/fft_half.err")")"
check "fft1 inv=y refuses a half spectrum of 2^30 + 1 bins, the first too long" \
    "1 fft1: a half spectrum of 1073741825 bins has no real length an int holds (2147483648 or 2147483649 would)" \
    "$(fft_half 1073741825 | "$GB"fft1 inv=y > /dev/null 2> "$WORK/fft_half.err"; rc=$?; echo "$rc $(head -n 1 "$WORK/fft_half.err")")"
check "fft1 inv=y refuses a half spectrum of 2^30 + 2 bins whatever n1= says" \
    "1 fft1: a half spectrum of 1073741826 bins has no real length an int holds (2147483650 or 2147483651 would)" \
    "$(fft_half 1073741826 | "$GB"fft1 inv=y n1=5 > /dev/null 2> "$WORK/fft_half.err"; rc=$?; echo "$rc $(head -n 1 "$WORK/fft_half.err")")"
check "fft1 inv=y names the two lengths of a half spectrum of 2^30 bins" \
    "1 fft1: a real length of 5 does not match a half spectrum of 1073741824 bins (2147483646 or 2147483647 would)" \
    "$(fft_half 1073741824 | "$GB"fft1 inv=y n1=5 > /dev/null 2> "$WORK/fft_half.err"; rc=$?; echo "$rc $(head -n 1 "$WORK/fft_half.err")")"
check "fft1 inv=y names the two lengths of a short half spectrum" \
    "1 fft1: a real length of 12 does not match a half spectrum of 5 bins (8 or 9 would)" \
    "$("$GB"spike n1=8 | "$GB"fft1 | "$GB"fft1 inv=y n1=12 > /dev/null 2> "$WORK/fft_half.err"; rc=$?; echo "$rc $(head -n 1 "$WORK/fft_half.err")")"

# ---- fft3 ----------------------------------------------------------
# a constant of 4 along axis 2 lands in the zero bin, which sits in
# the middle of a centred axis and first on an uncentred one.
check "fft3 of a constant, centred" \
    "   0:                 (0,0)                (0,0)                (4,0)" \
    "$("$GB"spike n1=1 n2=4 | "$GB"dd type=complex | "$GB"fft3 | "$GB"disfil | sed -n 1p)"
check "fft3 shift=n puts the zero bin first" \
    "   0:                 (4,0)                (0,0)                (0,0)" \
    "$("$GB"spike n1=1 n2=4 | "$GB"dd type=complex | "$GB"fft3 shift=n | "$GB"disfil | sed -n 1p)"
check "fft3 norm=ortho scales by 1/sqrt(n)" \
    "   0:                 (0,0)                (0,0)                (2,0)" \
    "$("$GB"spike n1=1 n2=4 | "$GB"dd type=complex | "$GB"fft3 norm=ortho | "$GB"disfil | sed -n 1p)"
# an odd length centres on bin (n-1)/2: five samples put the zero
# frequency third, and the axis starts at -2/(5 d).
check "fft3 axis=1 on an odd length" \
    '    n1=5           d1=2           o1=-4         label1="Frequency" unit1="Hz" ' \
    "$("$GB"spike n1=5 d1=0.1 | "$GB"dd type=complex | "$GB"fft3 axis=1 | "$GB"in | sed -n 4p)"
check "fft3 wavenumber axis" \
    '    n2=8           d2=0.25        o2=-1         label2="Wavenumber" unit2="1/km" ' \
    "$("$GB"spike n1=1 n2=8 d2=0.5 | "$GB"dd type=complex | "$GB"fft3 | "$GB"in | sed -n 5p)"
check "fft3 inverse returns the spike" \
    "   9:                 (0,0)                (1,0)                (0,0)" \
    "$("$GB"spike n1=3 n2=4 k1=2 | "$GB"dd type=complex | "$GB"fft3 | "$GB"fft3 inv=y | "$GB"disfil | sed -n 4p)"
check "fft3 inverse returns the axis as typed" \
    '    n2=8           d2=0.5         o2=3          label2="Distance" unit2="km" ' \
    "$("$GB"spike n1=1 n2=8 d2=0.5 o2=3 | "$GB"dd type=complex | "$GB"fft3 | "$GB"fft3 inv=y | "$GB"in | sed -n 5p)"
check "fft3 inverse leaves no bookkeeping behind" "0" \
    "$("$GB"spike n1=1 n2=8 | "$GB"dd type=complex | "$GB"fft3 | "$GB"fft3 inv=y | grep -ac '^fft3_')"
check "fft3 n= pads and centres on the padded length" "n2=6 d2=0.166666666666667 o2=-0.5" \
    "$("$GB"spike n1=1 n2=4 d2=1 | "$GB"dd type=complex | "$GB"fft3 n=6 | grep -a '^[ndo]2=' | tr '\n' ' ' | sed 's/ $//')"
check "fft3 refuses real data" "1" \
    "$("$GB"spike n1=4 n2=4 | "$GB"fft3 > /dev/null 2>&1; echo $?)"
check "fft3 refuses an axis the input lacks" "1" \
    "$("$GB"spike n1=4 | "$GB"dd type=complex | "$GB"fft3 > /dev/null 2>&1; echo $?)"
check "fft3 refuses to cut" "1" \
    "$("$GB"spike n1=4 n2=4 | "$GB"dd type=complex | "$GB"fft3 n=2 > /dev/null 2>&1; echo $?)"
check "fft3 refuses n= on the inverse" "1" \
    "$("$GB"spike n1=4 n2=4 | "$GB"dd type=complex | "$GB"fft3 | "$GB"fft3 inv=y n=8 > /dev/null 2>&1; echo $?)"

## a length-1 axis has one bin at zero: the centred origin is 0,
## never the negative zero -(0 * d) would print (review 2026-09-26, S3).
check "fft3 shift=y on a length-1 axis writes o2=0" \
    "o2=0" \
    "$("$GB"spike n1=4 n2=1 | "$GB"fft1 | "$GB"fft3 shift=y | "$GB"in | grep -o 'o2=[^ ]*')"

# thirteen is prime: opt=y rounds it to fourteen, the control for the
# refusal below. past 2146636800, the largest length with no prime
# factor beyond 11 that an int holds, opt=y has nothing to round up
# to: refused at once, before any allocation, where good_size counted
# on past INT_MAX (issue #218, as fft1 since #174).
check "fft3 opt=y pads a prime length" "n2=14" \
    "$("$GB"spike n1=1 n2=13 | "$GB"dd type=complex | "$GB"fft3 opt=y | grep -a '^n2=')"
"$GB"spike n1=1 n2=1 | "$GB"dd type=complex > "$WORK/fft3_one.rsf"
refuses "fft3 opt=y refuses a length with no good size an int holds" \
    "fft3: opt=y finds no length at or above 2146636801" \
    "$WORK/fft3_one.rsf" fft3 opt=y n=2146636801

# ---- taper ---------------------------------------------------------
# a linear taper of three on a constant of ones is a ramp of
# quarters: 1/4 2/4 3/4 1 3/4 2/4 1/4.
check "taper type=linear is a ramp" \
    "   0:          0.25          0.5         0.75            1         0.75" \
    "$("$GB"spike n1=7 | "$GB"taper len1=3 type=linear | "$GB"disfil | sed -n 1p)"
# a hann taper of one weighs the end samples sin^2(pi/4) = 1/2.
check "taper type=hann of one halves the ends" \
    "   0:           0.5            1            1          0.5" \
    "$("$GB"spike n1=4 | "$GB"taper len1=1 | "$GB"disfil)"
check "taper beg=n leaves the near end alone" \
    "   0:             1            1            1          0.5" \
    "$("$GB"spike n1=4 | "$GB"taper len1=1 beg=n | "$GB"disfil)"
check "taper len2= tapers along axis 2" \
    "   0:           0.5          0.5            1            1          0.5" \
    "$("$GB"spike n1=2 n2=3 | "$GB"taper len2=1 type=linear | "$GB"disfil | sed -n 1p)"
check "taper refuses a length past the axis" "1" \
    "$("$GB"spike n1=4 | "$GB"taper len1=5 > /dev/null 2>&1; echo $?)"
check "taper refuses beg=n end=n" "1" \
    "$("$GB"spike n1=4 | "$GB"taper len1=1 beg=n end=n > /dev/null 2>&1; echo $?)"
check "taper refuses a run that tapers nothing" "1" \
    "$("$GB"spike n1=4 | "$GB"taper > /dev/null 2>&1; echo $?)"
check "taper refuses an axis the input lacks" "1" \
    "$("$GB"spike n1=4 n2=2 | "$GB"taper len3=1 > /dev/null 2>&1; echo $?)"

# ---- agc -----------------------------------------------------------
# a lone spike over a 3-sample window: rms = sqrt(1/3), so the spike
# becomes sqrt(3) and the silence around it stays 0.
check "agc raises a lone spike to sqrt(3)" \
    "   0:             0            0    1.7320508            0            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"agc rect1=2 | "$GB"disfil)"
check "agc level= scales the target rms" \
    "   0:             0            0    3.4641016            0            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"agc rect1=2 level=2 | "$GB"disfil)"
# a constant is its own rms everywhere, edge windows included.
check "agc of a constant is one" \
    "   0:             1            1            1            1" \
    "$("$GB"spike n1=4 | "$GB"agc rect1=2 | "$GB"disfil)"
check "agc refuses a window of one sample" "1" \
    "$("$GB"spike n1=5 | "$GB"agc > /dev/null 2>&1; echo $?)"
check "agc refuses a window wider than the axis" "1" \
    "$("$GB"spike n1=5 | "$GB"agc rect1=4 > /dev/null 2>&1; echo $?)"
check "agc refuses an axis the input lacks" "1" \
    "$("$GB"spike n1=5 | "$GB"agc rect2=2 > /dev/null 2>&1; echo $?)"
# 2 * rect - 1 is compared in 64 bits, so a rect past a thousand
# million is still wider than the axis, not wrapped negative and
# accepted; and one near INT_MAX never reaches the window arithmetic.
"$GB"spike n1=8 n2=4 > "$WORK/win8.rsf"
refuses "agc refuses a window of three thousand million on eight samples" \
    "agc: rect1=1500000000 puts a 2999999999-sample window on an axis of 8" \
    "$WORK/win8.rsf" agc rect1=1500000000
refuses "agc refuses rect1=2147483647" "agc: rect1=2147483647 puts a" \
    "$WORK/win8.rsf" agc rect1=2147483647

# ---- gain ----------------------------------------------------------
# t = 0 1 2 3 on a constant of ones: tpow=1 writes the axis itself,
# gpow=2 squares it, and the sign of a negative input survives gpow.
check "gain tpow=1 writes the time axis" \
    "   0:             0            1            2            3" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"disfil)"
check "gain gpow=2 squares with the sign kept" \
    "   0:            -4           -4           -4" \
    "$("$GB"spike n1=3 d1=1 o1=0 mag=-2 | "$GB"gain gpow=2 | "$GB"disfil)"
check "gain epow=1 is exp(t)" \
    "   0:             1    2.7182817     7.389056" \
    "$("$GB"spike n1=3 d1=1 o1=0 | "$GB"gain epow=1 | "$GB"disfil)"
# t = -1 0 1: a nonzero tpow zeroes t <= 0 rather than writing nan.
check "gain tpow zeroes nonpositive t" \
    "   0:             0            0            1" \
    "$("$GB"spike n1=3 o1=-1 d1=1 | "$GB"gain tpow=2 | "$GB"disfil)"
check "gain refuses a gain of nothing" "1" \
    "$("$GB"spike n1=4 | "$GB"gain > /dev/null 2>&1; echo $?)"
# a nan exponent passed "changes nothing" and wrote an all-nan output.
refuses "gain refuses tpow=nan" "gain: tpow=nan is not finite" \
    "$WORK/a.rsf" gain tpow=nan
refuses "gain refuses epow=inf" "gain: epow=inf is not finite" \
    "$WORK/a.rsf" gain epow=inf

# ---- clip ----------------------------------------------------------
# the ramp 0 1 2 3 (gain tpow=1 on ones) against each grammar.
check "clip clip= is symmetric" \
    "   0:             0            1            2            2" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"clip clip=2 | "$GB"disfil)"
check "clip upper= alone leaves the floor open" \
    "   0:             0            1          1.5          1.5" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"clip upper=1.5 | "$GB"disfil)"
check "clip lower= alone lifts the floor" \
    "   0:            -1           -1           -1" \
    "$("$GB"spike n1=3 mag=-2 | "$GB"clip lower=-1 | "$GB"disfil)"
check "clip refuses both grammars at once" "1" \
    "$("$GB"spike n1=3 | "$GB"clip clip=1 upper=2 > /dev/null 2>&1; echo $?)"
check "clip refuses a clip of nothing" "1" \
    "$("$GB"spike n1=3 | "$GB"clip > /dev/null 2>&1; echo $?)"
check "clip refuses an empty range" "1" \
    "$("$GB"spike n1=3 | "$GB"clip lower=2 upper=1 > /dev/null 2>&1; echo $?)"

# ---- threshold -----------------------------------------------------
# the ramp 0 1 2 3 at value=2: hard keeps 2 and 3 whole (a sample at
# the threshold survives), soft shrinks them to 0 and 1.
check "threshold mode=hard keeps survivors whole" \
    "   0:             0            0            2            3" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"threshold value=2 | "$GB"disfil)"
check "threshold mode=soft shrinks survivors" \
    "   0:             0            0            0            1" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"threshold value=2 mode=soft | "$GB"disfil)"
check "threshold soft keeps the sign" \
    "   0:            -1           -1           -1" \
    "$("$GB"spike n1=3 mag=-2 | "$GB"threshold value=1 mode=soft | "$GB"disfil)"
check "threshold refuses value=0" "1" \
    "$("$GB"spike n1=3 | "$GB"threshold value=0 > /dev/null 2>&1; echo $?)"
check "threshold refuses a missing value=" "1" \
    "$("$GB"spike n1=3 | "$GB"threshold mode=soft > /dev/null 2>&1; echo $?)"
refuses "threshold refuses value=nan" "threshold: value=nan is not finite" \
    "$WORK/a.rsf" threshold value=nan

# ---- timeshift -----------------------------------------------------
# a spike at sample 2 of five, d1=0.004: 0.008 s later is two samples
# later, and -4 ms through scale=0.001 is one sample earlier.
check "timeshift moves a spike 0.008 s, two samples, later" \
    "   0:             0            0            0            1            0" \
    "$("$GB"math n1=1 result=0.008 > "$WORK/ts_s.rsf" 2>/dev/null; "$GB"spike n1=5 k1=2 | "$GB"timeshift shifts="$WORK/ts_s.rsf" | "$GB"disfil)"
check "timeshift scale=0.001 reads a table in milliseconds" \
    "   0:             0            0            1            0            0" \
    "$("$GB"math n1=1 result=-4 > "$WORK/ts_m.rsf" 2>/dev/null; "$GB"spike n1=5 k1=4 | "$GB"timeshift shifts="$WORK/ts_m.rsf" scale=0.001 | "$GB"disfil)"
check "timeshift refuses a call with no shifts=" "1" \
    "$("$GB"spike n1=5 | "$GB"timeshift > /dev/null 2>&1; echo $?)"

# ---- mutter --------------------------------------------------------
# t = 0 1 2 3 down, x = 0 1 2 across, all ones: the line t = x kills
# t < x, and a sample exactly on the line survives.
check "mutter zeroes before the line t = x" \
    "   0:             1            1            1            1            0" \
    "$("$GB"spike n1=4 n2=3 d1=1 o1=0 d2=1 o2=0 | "$GB"mutter t0=0 slope=1 | "$GB"disfil | sed -n 1p)"
# t0=1 tlen=2 on one trace: w = (t-1)/2 clamped, so 0 0 0.5 1.
check "mutter tlen= is a linear taper past the line" \
    "   0:             0            0          0.5            1" \
    "$("$GB"spike n1=4 d1=1 o1=0 n2=1 | "$GB"mutter t0=1 tlen=2 | "$GB"disfil)"
check "mutter inner=y zeroes after the line" \
    "   0:             1            1            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=0 n2=1 | "$GB"mutter t0=1 inner=y | "$GB"disfil)"
check "mutter refuses a mute with no line" "1" \
    "$("$GB"spike n1=4 n2=3 | "$GB"mutter > /dev/null 2>&1; echo $?)"
check "mutter refuses a 1-D input" "1" \
    "$("$GB"spike n1=4 | "$GB"mutter t0=1 > /dev/null 2>&1; echo $?)"
check "mutter refuses slope= with v0=" "1" \
    "$("$GB"spike n1=4 n2=2 | "$GB"mutter slope=1 v0=2 > /dev/null 2>&1; echo $?)"
# a nan line muted everything (t - nan is never at or after zero).
refuses "mutter refuses t0=nan" "mutter: t0=nan is not finite" \
    "$WORK/a.rsf" mutter t0=nan
refuses "mutter refuses v0=inf" "mutter: v0=inf is not finite" \
    "$WORK/a.rsf" mutter v0=inf
# tmute= in place of the line: trace 1 muted before t = 1, trace 2
# before t = 2, each time a sample of a file of one time per trace.
"$GB"spike n1=4 n2=2 d1=1 o1=0 | "$GB"math result=1+x2 | "$GB"window n1=1 \
    > "$WORK/mtt.rsf"
check "mutter tmute= mutes each trace at its own time" \
    "   0:             0            1            1            1            0" \
    "$("$GB"spike n1=4 n2=2 d1=1 o1=0 | "$GB"mutter tmute="$WORK/mtt.rsf" | "$GB"disfil | sed -n 1p)"
# taper=cosine over tlen=2 past t = 1: u = 0 0 0.5 1 1, so 0 0 0.5 1 1.
check "mutter taper=cosine is 0.5 (1 - cos(pi u)) past the line" \
    "   0:             0            0          0.5            1            1" \
    "$("$GB"spike n1=5 d1=1 o1=0 n2=1 | "$GB"mutter t0=1 tlen=2 taper=cosine | "$GB"disfil)"
refuses "mutter refuses tmute= beside a mute line" \
    "mutter: a mute time file and a mute line do not mix" \
    "$WORK/a.rsf" mutter tmute="$WORK/mtt.rsf" t0=1

# ---- resamp --------------------------------------------------------
# the ramp 0 1 2 at half the interval: linear interpolation fills
# the halves, and the axis follows.
check "resamp halves the interval of a ramp" \
    "   0:             0          0.5            1          1.5            2" \
    "$("$GB"spike n1=3 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"resamp d1=0.5 | "$GB"disfil)"
check "resamp writes the grid it sampled" \
    '    n1=5           d1=0.5         o1=0          label1="Time" unit1="s" ' \
    "$("$GB"spike n1=3 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"resamp d1=0.5 | "$GB"in | sed -n 4p)"
check "resamp o1= starts between samples" \
    "   0:           0.5          1.5" \
    "$("$GB"spike n1=3 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"resamp d1=1 o1=0.5 | "$GB"disfil)"
check "resamp refuses to extrapolate" "1" \
    "$("$GB"spike n1=3 d1=1 o1=0 | "$GB"resamp d1=1 n1=4 > /dev/null 2>&1; echo $?)"
check "resamp refuses a missing d1=" "1" \
    "$("$GB"spike n1=3 | "$GB"resamp > /dev/null 2>&1; echo $?)"
check "resamp refuses an origin outside the axis" "1" \
    "$("$GB"spike n1=3 d1=1 o1=0 | "$GB"resamp d1=1 o1=5 > /dev/null 2>&1; echo $?)"
# resamp only interpolates: sampling coarser than the input, it says
# no anti-alias filter ran and names the bandpass that would (the
# first review's 3.12); sampling finer, it says nothing.
check "resamp says it filters nothing when it downsamples, and names the remedy" \
    "resamp: d1=0.01 is coarser than the input's d1=0.002 and no anti-alias filter is applied: energy above the new Nyquist, 50, aliases; run bandpass fhi= at or below 50 first" \
    "$("$GB"spike n1=11 d1=0.002 | "$GB"resamp d1=0.01 2>&1 >/dev/null)"
check "resamp says nothing when it upsamples" "" \
    "$("$GB"spike n1=3 d1=1 | "$GB"resamp d1=0.5 2>&1 >/dev/null)"
# the sample count saturates at INT_MAX rather than wrapping to
# INT_MIN (and one sample, exit 0) as (int) of 2e300 does on x86-64.
"$GB"spike n1=3 d1=1 o1=0 > "$WORK/rs_three.rsf"
refuses "resamp refuses an interval that puts more samples than an int counts" \
    "resamp: more samples than an int can count" \
    "$WORK/rs_three.rsf" resamp d1=1e-300
# a nan or inf axis value passes every range test and would be indexed
# with; it is refused by name before anything is read.
"$GB"spike n1=8 d1=1 | "$GB"put o1=nan > "$WORK/rs_onan.rsf"
refuses "resamp refuses a nan origin in the header" "resamp: o1=nan is not finite" \
    "$WORK/rs_onan.rsf" resamp d1=0.5

# ---- stretch -------------------------------------------------------
# the ramp t on t = 1..4 under t^2: s = 1 6 11 16, so the values are
# sqrt(1) sqrt(6) sqrt(11) sqrt(16).
check "stretch t^2 samples the ramp at square roots" \
    "   0:             1    2.4494898    3.3166249            4" \
    "$("$GB"spike n1=4 d1=1 o1=1 | "$GB"gain tpow=1 | "$GB"stretch | "$GB"disfil)"
check "stretch writes the stretched axis and its label" \
    '    n1=4           d1=5           o1=1          label1="Time^2" ' \
    "$("$GB"spike n1=4 d1=1 o1=1 | "$GB"gain tpow=1 | "$GB"stretch | "$GB"in | sed -n 4p)"
check "stretch inverse restores the axis as typed" \
    '    n1=4           d1=1           o1=1          label1="Time" unit1="s" ' \
    "$("$GB"spike n1=4 d1=1 o1=1 | "$GB"stretch | "$GB"stretch inv=y | "$GB"in | sed -n 4p)"
check "stretch inverse leaves no bookkeeping behind" "0" \
    "$("$GB"spike n1=4 d1=1 o1=1 | "$GB"stretch | "$GB"stretch inv=y | grep -ac '^stretch_')"
check "stretch rule=log refuses an axis from t=0" "1" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"stretch rule=log > /dev/null 2>&1; echo $?)"
check "stretch inverse refuses a contradicting rule" "1" \
    "$("$GB"spike n1=4 d1=1 o1=1 | "$GB"stretch | "$GB"stretch inv=y rule=log > /dev/null 2>&1; echo $?)"
"$GB"spike n1=4 d1=1 o1=1 | "$GB"put d1=inf > "$WORK/st_dinf.rsf"
refuses "stretch refuses an inf interval in the header" "stretch: d1=inf is not finite" \
    "$WORK/st_dinf.rsf" stretch

# ---- wavelet -------------------------------------------------------
# ricker on three samples, peak at the middle by default: the ends
# are (1-2a)exp(-a) with a = (pi/10)^2, redoable on a calculator.
check "wavelet ricker peaks at mag over t0" \
    "   0:    0.72717726            1   0.72717726" \
    "$("$GB"wavelet n1=3 d1=1 o1=0 freq=0.1 | "$GB"disfil)"
check "wavelet ormsby peaks at mag and is symmetric" \
    "   0:   -0.26091638    0.5639452            1    0.5639452  -0.26091638" \
    "$("$GB"wavelet n1=5 d1=1 o1=0 type=ormsby f=0.05,0.1,0.2,0.25 | "$GB"disfil)"
check "wavelet refuses a peak past Nyquist" "1" \
    "$("$GB"wavelet n1=101 d1=0.004 freq=200 > /dev/null 2>&1; echo $?)"
check "wavelet refuses corners out of order" "1" \
    "$("$GB"wavelet n1=5 type=ormsby f=10,5,20,30 > /dev/null 2>&1; echo $?)"
check "wavelet refuses a missing n1=" "1" \
    "$("$GB"wavelet d1=0.004 > /dev/null 2>&1; echo $?)"
check "wavelet refuses freq= under type=ormsby" "1" \
    "$("$GB"wavelet n1=5 type=ormsby f=1,2,3,4 d1=0.004 freq=25 > /dev/null 2>&1; echo $?)"
# the numbers in a message go through the header formatter: positional,
# never 1e+07 and 5e+06.
refuses "wavelet says its numbers positionally, never as an exponent" \
    "wavelet: freq=10000000 is at or past the Nyquist 1/(2 d1) = 5000000" \
    "$WORK/a.rsf" wavelet n1=10 d1=0.0000001 freq=10000000

# ---- convolve ------------------------------------------------------
# a delta at sample 3 against the two-tap filter (1, 2): the filter
# comes out at the delta, shifted by its own origin.
"$GB"spike n1=5 d1=1 k1=3 > "$WORK/cnv_in.rsf"
check "convolve passes a filter through a delta" \
    "   0:             0            0            1            2            0" \
    "$("$GB"spike n1=2 d1=1 o1=0 nsp=2 k1=1,2 mag=1,2 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve honours the filter's origin as a lag" \
    "   0:             0            1            2            0            0" \
    "$("$GB"spike n1=2 d1=1 o1=-1 nsp=2 k1=1,2 mag=1,2 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve refuses a filter off the grid" "1" \
    "$("$GB"spike n1=2 d1=1 o1=0.5 | "$GB"convolve "$WORK/cnv_in.rsf" - > /dev/null 2>&1; echo $?)"
# a nan origin passed the grid test (fabs(nan - lag0) > 1e-6 is false)
# and (int) of nan started the sum from INT_MIN.
"$GB"spike n1=2 d1=1 | "$GB"put o1=nan > "$WORK/cnv_onan.rsf"
refuses "convolve refuses a filter whose origin is nan" "convolve: the filter's o1=nan is not finite" \
    "$WORK/cnv_onan.rsf" convolve "$WORK/cnv_in.rsf" -
# a filter 2^31 samples away, its o1 on the grid at the edge of an int,
# meets none of the input: zeros. the tap's index i - lag0 - k was an
# int and overflowed, which C leaves undefined (issue #174).
check "convolve with a filter 2^31 samples before the data gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=-2147483648 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve with a filter 2^31 samples after the data gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=2147483647 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve refuses a mismatched interval" "1" \
    "$("$GB"spike n1=2 d1=0.5 | "$GB"convolve "$WORK/cnv_in.rsf" - > /dev/null 2>&1; echo $?)"
check "convolve refuses a filter of more than one trace" "1" \
    "$("$GB"spike n1=2 n2=2 d1=1 | "$GB"convolve "$WORK/cnv_in.rsf" - > /dev/null 2>&1; echo $?)"
check "convolve refuses a single input" "1" \
    "$("$GB"convolve "$WORK/cnv_in.rsf" > /dev/null 2>&1; echo $?)"
# a lag of whole samples is on the data's grid however far. past an
# int, sat_int clipped it and the grid test read the clip as a lag off
# the grid; the filter meets none of the input, so the sum is zeros
# (issue #218). past int64_t too, at 1e20. a lag that far but off the
# grid is still refused, with the grid's sentence.
check "convolve with a filter at a lag of 2^31 samples gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=2147483648 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve with a filter at a lag of -2^31 - 1 samples gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=-2147483649 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve with a filter at a lag of -3e9 samples gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=-3000000000 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve with a filter at a lag of 1e20 samples gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=1e20 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
"$GB"spike n1=4 d1=1 o1=2147483648.5 > "$WORK/cnv_faroff.rsf"
refuses "convolve refuses a filter off the grid past an int" \
    "convolve: the filter's o1=2147483648.5 is not on the data's grid of d1=1" \
    "$WORK/cnv_faroff.rsf" convolve "$WORK/cnv_in.rsf" -
# two kinds of whole lag past an int were still refused as off the
# grid: an odd lag between 2^52 and 2^53, where lag + 0.5 is a tie that
# rounds to the even number above, and a lag past about 2^33 of a d1
# no double holds (0.004, 0.1), where o1 / d1 rounds by more than 1e-6.
# the test now rounds the lag itself and allows 2 DBL_EPSILON |lag|
# where that is more than 1e-6. an o1 whose quotient by d1 passes a
# double is past any data, and gives zeros too (issue #218). half a
# sample off 1e10 samples away is still refused, and 1e-5 of a sample
# off at 2^31, where the test is the millionth of a sample it was.
check "convolve with a filter at an odd lag between 2^52 and 2^53 gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=4503599627370497 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
check "convolve with a filter at an odd lag between -2^53 and -2^52 gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=1 o1=-4503599627370497 | "$GB"convolve "$WORK/cnv_in.rsf" - | "$GB"disfil)"
"$GB"spike n1=5 d1=0.004 k1=3 > "$WORK/cnv_in4.rsf"
check "convolve at d1=0.004 with a filter 1e10 samples away gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=0.004 o1=40000000.024 | "$GB"convolve "$WORK/cnv_in4.rsf" - | "$GB"disfil)"
"$GB"spike n1=4 d1=0.004 o1=40000000.026 > "$WORK/cnv_faroff4.rsf"
refuses "convolve at d1=0.004 refuses a filter half a sample off 1e10 samples away" \
    "convolve: the filter's o1=40000000.026 is not on the data's grid of d1=0.004" \
    "$WORK/cnv_faroff4.rsf" convolve "$WORK/cnv_in4.rsf" -
"$GB"spike n1=5 d1=0.1 k1=3 > "$WORK/cnv_in01.rsf"
check "convolve at d1=0.1 with a filter 2^33 + 1 samples away gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=0.1 o1=858993459.3 | "$GB"convolve "$WORK/cnv_in01.rsf" - | "$GB"disfil)"
"$GB"spike n1=4 d1=1 o1=2147483647.00001 > "$WORK/cnv_nearoff.rsf"
refuses "convolve refuses a filter 1e-5 of a sample off the grid at 2^31" \
    "convolve: the filter's o1=2147483647.00001 is not on the data's grid of d1=1" \
    "$WORK/cnv_nearoff.rsf" convolve "$WORK/cnv_in.rsf" -
"$GB"spike n1=5 d1=0.0000000001 k1=3 > "$WORK/cnv_in10.rsf"
check "convolve with a filter whose o1 over d1 passes a double gives zeros" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=4 d1=0.0000000001 o1=1e300 | "$GB"convolve "$WORK/cnv_in10.rsf" - | "$GB"disfil)"

# ---- correlate -----------------------------------------------------
# deltas at samples 3 and 2: the correlation is a spike at lag +1,
# and the autocorrelation of three ones is the triangle 1 2 3 2 1.
"$GB"spike n1=5 d1=1 k1=3 > "$WORK/cor_a.rsf"
check "correlate peaks at the deltas' lag" \
    "   0:             0            0            0            1            0" \
    "$("$GB"spike n1=5 d1=1 k1=2 | "$GB"correlate "$WORK/cor_a.rsf" - maxlag=2 | "$GB"disfil)"
"$GB"spike n1=3 d1=1 o1=0 > "$WORK/cor_c.rsf"
check "correlate of ones with themselves is a triangle" \
    "   0:             1            2            3            2            1" \
    "$("$GB"correlate "$WORK/cor_c.rsf" "$WORK/cor_c.rsf" | "$GB"disfil)"
check "correlate centres the lag axis" \
    '    n1=5           d1=1           o1=-2         label1="Lag" unit1="s" ' \
    "$("$GB"correlate "$WORK/cor_c.rsf" "$WORK/cor_c.rsf" | "$GB"in | sed -n 4p)"
check "correlate refuses a lag past any overlap" "1" \
    "$("$GB"spike n1=3 d1=1 | "$GB"correlate "$WORK/cor_c.rsf" - maxlag=5 > /dev/null 2>&1; echo $?)"
check "correlate refuses a shape that is neither one trace nor a match" "1" \
    "$("$GB"spike n1=3 n2=2 d1=1 | "$GB"correlate "$WORK/cor_a.rsf" - > /dev/null 2>&1; echo $?)"

# ---- histogram -----------------------------------------------------
# the ramp 0 1 2 3: two bins of [0,2) and [2,4] hold two each; four
# unit bins hold one each; an explicit [1,3] drops 0 and 3.
check "histogram bins the ramp two and two" \
    "   0:             2            2" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"histogram n1=2 min=0 max=4 | "$GB"disfil)"
check "histogram closes the top bin" \
    "   0:             1            1            1            1" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"histogram n1=4 min=0 max=4 | "$GB"disfil)"
check "histogram drops values outside an explicit range" \
    "   0:             1            2" \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"histogram n1=2 min=1 max=3 2>/dev/null | "$GB"disfil)"
check "histogram writes int counts on a bin-centre axis" \
    '    n1=2           d1=2           o1=1          label1="Value" ' \
    "$("$GB"spike n1=4 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"histogram n1=2 min=0 max=4 | "$GB"in | sed -n 4p)"
check "histogram refuses a constant with no range" "1" \
    "$("$GB"spike n1=4 | "$GB"histogram > /dev/null 2>&1; echo $?)"
check "histogram refuses an empty range" "1" \
    "$("$GB"spike n1=4 | "$GB"histogram n1=2 min=3 max=1 > /dev/null 2>&1; echo $?)"
# a nan is neither below nor above the range: it is dropped, counted,
# and said; a nan edge is refused by name.
"$GB"spike n1=4 k1=2 mag=nan > "$WORK/hs_nan.rsf"
check "histogram drops a nan sample" \
    "   0:             3            0" \
    "$("$GB"histogram n1=2 min=0 max=1 < "$WORK/hs_nan.rsf" 2>/dev/null | "$GB"disfil)"
check "histogram says how many nan it dropped" "histogram: 1 nan values dropped" \
    "$("$GB"histogram n1=2 min=0 max=1 < "$WORK/hs_nan.rsf" 2>&1 > /dev/null)"
refuses "histogram refuses min=nan" "histogram: min=nan is not finite" \
    "$WORK/a.rsf" histogram n1=4 min=nan max=1
# a range of twenty denormals over 101 bins has a width of 0: a value
# at its bottom made the bin of 0 / 0, a cast of nan (issue #720)
"$GB"spike n1=4 mag=0 > "$WORK/hs_zero.rsf"
refuses "histogram refuses a range too narrow for its bins" "histogram: the range 0 to 0.000" \
    "$WORK/hs_zero.rsf" histogram n1=101 min=0 max=1e-322
check "histogram refuses it in words that name n1=" "1" \
    "$("$GB"histogram n1=101 min=0 max=1e-322 < "$WORK/hs_zero.rsf" 2>&1 >/dev/null | grep -c 'is too narrow for n1=101 bins: their width is 0 in a double')"

# ---- quantile ------------------------------------------------------
# the ramp 0 1 2 3 4: the ends and the median read straight off the
# sorted values, the 25th falls on a sample, and abs=y ranks |x|.
check "quantile reads the ends and the median of a ramp" \
    "   0:             0            2            4" \
    "$("$GB"spike n1=5 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"quantile pct=0,50,100 | "$GB"disfil)"
check "quantile interpolates the quarter" \
    "   0:             1" \
    "$("$GB"spike n1=5 d1=1 o1=0 | "$GB"gain tpow=1 | "$GB"quantile pct=25 | "$GB"disfil)"
check "quantile abs=y ranks magnitudes" \
    "   0:             2" \
    "$("$GB"spike n1=3 mag=-2 | "$GB"quantile pct=50 abs=y | "$GB"disfil)"
check "quantile refuses a percentile past 100" "1" \
    "$("$GB"spike n1=5 | "$GB"quantile pct=150 > /dev/null 2>&1; echo $?)"
# [1 nan 3 2 nan 0]: the finite values 0..3 give 0, 1.5 and 3, and the
# two left out are said; a nan percentile is refused like any other.
"$GB"spike n1=6 nsp=6 k1=1,2,3,4,5,6 mag=1,nan,3,2,nan,0 > "$WORK/qn_nan.rsf"
check "quantile ranks the finite values when a nan is present" \
    "   0:             0          1.5            3" \
    "$("$GB"quantile pct=0,50,100 < "$WORK/qn_nan.rsf" 2>/dev/null | "$GB"disfil)"
check "quantile says how many values it left out" \
    "quantile: 2 nan or inf values left out; the percentiles are of the 4 finite values" \
    "$("$GB"quantile pct=50 < "$WORK/qn_nan.rsf" 2>&1 > /dev/null)"
refuses "quantile refuses pct=nan" "quantile: pct=nan is not between 0 and 100" \
    "$WORK/a.rsf" quantile pct=nan

# ---- bandpass ------------------------------------------------------
# a lowpass keeps a constant exactly, a highpass zeroes it, and a
# cosine exactly at the high corner drops to 1/sqrt(2) (threshold
# cleans the fft's 1e-16 noise off the zero crossings).
check "bandpass lowpass keeps a constant" \
    "   0:             1            1            1            1            1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"bandpass fhi=0.4 | "$GB"disfil | sed -n 1p)"
check "bandpass highpass zeroes a constant" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=8 d1=1 | "$GB"bandpass flo=0.1 | "$GB"disfil | sed -n 1p)"
check "bandpass corner is 1/sqrt(2)" \
    "   0:    0.70710677            0  -0.70710677            0   0.70710677" \
    "$("$GB"math n1=8 d1=1 result='cos(2*pi*x1/4)' | "$GB"bandpass fhi=0.25 | "$GB"threshold value=1e-6 | "$GB"disfil | sed -n 1p)"
check "bandpass refuses a filter with no corner" "1" \
    "$("$GB"spike n1=8 | "$GB"bandpass > /dev/null 2>&1; echo $?)"
check "bandpass refuses a corner past Nyquist" "1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"bandpass fhi=0.6 > /dev/null 2>&1; echo $?)"
check "bandpass refuses an empty band" "1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"bandpass flo=0.3 fhi=0.2 > /dev/null 2>&1; echo $?)"
# design=band: a cosine at the centre sqrt(flo fhi) = 1/3 passes
# whole; one corner alone, or two orders that differ, are refused,
# and so is passes=0.
check "bandpass design=band passes the centre whole" \
    "   0:             1         -0.5         -0.5            1         -0.5" \
    "$("$GB"math n1=12 d1=1 result='cos(2*pi*x1/3)' | "$GB"bandpass design=band flo=0.25 fhi=0.4444444444444444 | "$GB"threshold value=1e-6 | "$GB"disfil | sed -n 1p)"
refuses "bandpass design=band refuses one corner" "bandpass: design=band needs both corners, flo= and fhi=" \
    "$WORK/a.rsf" bandpass design=band fhi=0.3
refuses "bandpass design=band refuses two orders" "bandpass: design=band has one order: give nlo= and nhi= the same, or one of them" \
    "$WORK/a.rsf" bandpass design=band flo=0.1 fhi=0.3 nlo=2 nhi=3
refuses "bandpass refuses passes=0" "bandpass: passes= counts the times the response is applied; at least 1" \
    "$WORK/a.rsf" bandpass fhi=0.3 passes=0

# ---- filter --------------------------------------------------------
# the cosine at f = 0.25: a ramp response through one there leaves
# it alone, and a descending ramp through a half halves it.
check "filter through one leaves the cosine alone" \
    "   0:             1            0           -1            0            1" \
    "$("$GB"math n1=8 d1=1 result='cos(2*pi*x1/4)' | "$GB"filter f=0,0.5 a=0,2 | "$GB"threshold value=1e-6 | "$GB"disfil | sed -n 1p)"
check "filter through a half halves the cosine" \
    "   0:           0.5            0         -0.5            0          0.5" \
    "$("$GB"math n1=8 d1=1 result='cos(2*pi*x1/4)' | "$GB"filter f=0,0.25,0.5 a=1,0.5,0 | "$GB"threshold value=1e-6 | "$GB"disfil | sed -n 1p)"
check "filter refuses mismatched lists" "1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"filter f=0,0.25,0.5 a=1,0 > /dev/null 2>&1; echo $?)"
check "filter refuses frequencies out of order" "1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"filter f=0,0.25,0.1 a=1,0,1 > /dev/null 2>&1; echo $?)"
check "filter refuses a constant response" "1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"filter f=0,0.5 a=1,1 > /dev/null 2>&1; echo $?)"
check "filter refuses a breakpoint past Nyquist" "1" \
    "$("$GB"spike n1=8 d1=1 | "$GB"filter f=0,2 a=1,0 > /dev/null 2>&1; echo $?)"

# ---- envelope ------------------------------------------------------
# the cosine at f = 0.25 again: its envelope is one everywhere, its
# quadrature is the sine, and a negative constant's envelope is the
# magnitude.
check "envelope of a cosine is one" \
    "   0:             1            1            1            1            1" \
    "$("$GB"math n1=8 d1=1 result='cos(2*pi*x1/4)' | "$GB"envelope | "$GB"disfil | sed -n 1p)"
check "envelope hilbert=y turns the cosine into the sine" \
    "   0:             0            1            0           -1            0" \
    "$("$GB"math n1=8 d1=1 result='cos(2*pi*x1/4)' | "$GB"envelope hilbert=y | "$GB"threshold value=1e-6 | "$GB"disfil | sed -n 1p)"
check "envelope of a negative constant is its magnitude" \
    "   0:             2            2            2            2" \
    "$("$GB"spike n1=4 mag=-2 | "$GB"envelope | "$GB"disfil)"
check "envelope refuses a one-sample axis" "1" \
    "$("$GB"spike n1=1 n2=3 | "$GB"envelope > /dev/null 2>&1; echo $?)"

# ---- deco ----------------------------------------------------------
# the wavelet (1, 0.5) with one tap and no prewhitening: r0 = 1.25,
# r1 = 0.5, so p = 0.4 and the error is 1, 0.1, -0.2, 0. a gap past
# the wavelet predicts nothing, and a lone spike is already white.
check "deco one tap on the wavelet (1, 0.5)" \
    "   0:             1          0.1         -0.2            0" \
    "$("$GB"spike n1=4 d1=1 nsp=2 k1=1,2 mag=1,0.5 | "$GB"deco nf=1 eps=0 | "$GB"disfil)"
check "deco with a gap past the wavelet changes nothing" \
    "   0:             1          0.5            0            0" \
    "$("$GB"spike n1=4 d1=1 nsp=2 k1=1,2 mag=1,0.5 | "$GB"deco nf=1 gap=2 eps=0 | "$GB"disfil)"
check "deco leaves a lone spike alone" \
    "   0:             0            0            1            0            0" \
    "$("$GB"spike n1=6 d1=1 k1=3 | "$GB"deco nf=2 eps=0 | "$GB"disfil | sed -n 1p)"
check "deco refuses a missing nf=" "1" \
    "$("$GB"spike n1=4 | "$GB"deco > /dev/null 2>&1; echo $?)"
check "deco refuses more lags than the trace holds" "1" \
    "$("$GB"spike n1=4 | "$GB"deco nf=8 > /dev/null 2>&1; echo $?)"

# ---- nmo -----------------------------------------------------------
# the 3-4-5 triangle: with d1=1 and v=1, a spike at t=5 on the x=4
# trace is the hyperbola of t0=3, so nmo lands it exactly on sample
# 4, unit amplitude, while the x=0 trace never moves.
check "nmo flattens the 3-4-5 hyperbola" \
    "   0:             0            0            0            1            0" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | "$GB"nmo v=1 | "$GB"disfil | sed -n 1p)"
check "nmo lands the far spike at t0 exactly" "1" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | "$GB"nmo v=1 | "$GB"window f2=1 | "$GB"disfil | sed -n 1p | awk '{print $5}')"
# vel= names a file and v= a number; a number given as vel= is told
# so instead of "cannot open '-1500'" (T12).
check "nmo names a numeric vel= for what it is" "1" \
    "$("$GB"spike n1=8 n2=2 d1=1 | "$GB"nmo vel=-1500 2>&1 >/dev/null | grep -c 'vel=-1500 is a number, and vel= names a velocity file; a constant velocity is v=-1500')"
# t/t0 = 5/3 on the far trace: str=1.2 mutes it, str=2 keeps it.
check "nmo str= mutes the stretched corner" "0" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | "$GB"nmo v=1 str=1.2 | "$GB"window f2=1 | "$GB"disfil | sed -n 1p | awk '{print $5}')"
check "nmo refuses a gather with no velocity" "1" \
    "$("$GB"spike n1=8 n2=2 | "$GB"nmo > /dev/null 2>&1; echo $?)"
check "nmo refuses two velocities" "1" \
    "$("$GB"spike n1=8 n2=2 | "$GB"nmo v=1 vel=x.rsf > /dev/null 2>&1; echo $?)"
check "nmo refuses a 1-D input" "1" \
    "$("$GB"spike n1=8 | "$GB"nmo v=1 > /dev/null 2>&1; echo $?)"
check "nmo refuses a time axis before zero" "1" \
    "$("$GB"spike n1=8 n2=2 o1=-1 d1=1 | "$GB"nmo v=1 > /dev/null 2>&1; echo $?)"
# a nan origin passes "before zero" and would be indexed with.
"$GB"spike n1=8 n2=2 d1=1 | "$GB"put o1=nan > "$WORK/mo_onan.rsf"
"$GB"spike n1=8 n2=2 d1=1 | "$GB"put d2=inf > "$WORK/mo_d2inf.rsf"
refuses "nmo refuses a nan time origin in the header" "nmo: o1=nan is not finite" \
    "$WORK/mo_onan.rsf" nmo v=1
refuses "nmo refuses an inf offset interval in the header" "nmo: d2=inf is not finite" \
    "$WORK/mo_d2inf.rsf" nmo v=1

# ---- inmo ----------------------------------------------------------
# the 3-4-5 triangle backwards: a flat spike at t0=3 goes out to
# t=5 on the x=4 trace, exactly on grid, and x=0 never moves.
check "inmo rebuilds the 3-4-5 hyperbola" \
    "   5:             1            0            0" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 k1=4 | "$GB"inmo v=1 | "$GB"window f2=1 | "$GB"disfil | sed -n 2p)"
check "inmo leaves the zero-offset trace alone" \
    "   0:             0            0            0            1            0" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 k1=4 | "$GB"inmo v=1 | "$GB"window n2=1 | "$GB"disfil | sed -n 1p)"
check "inmo refuses a gather with no velocity" "1" \
    "$("$GB"spike n1=8 n2=2 | "$GB"inmo > /dev/null 2>&1; echo $?)"
check "inmo refuses two velocities" "1" \
    "$("$GB"spike n1=8 n2=2 | "$GB"inmo v=1 vel=x.rsf > /dev/null 2>&1; echo $?)"
# v = 1 + 10t rises from zero time, so the map of the x=4 trace
# falls from 4 to 1.06 before it rises: the sample before the turn
# is zeroed and counted, and the output is zero before the turn's
# moveout time (issue 259).
"$GB"math n1=8 d1=1 o1=0 result='1+10*x1' > "$WORK/inm_v.rsf"
check "inmo zeroes and counts the fold of a velocity that rises from zero time" \
    "0 inmo: zeroed 1 sample before the turn of the moveout map, which folds at 1 of 2 offsets, up to zero-offset time 1 at offset 4" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 | "$GB"inmo vel="$WORK/inm_v.rsf" 2> "$WORK/inm_fold.err" > /dev/null; echo "$? $(cat "$WORK/inm_fold.err")")"
check "inmo inverts the map from its turn on" \
    "   0:             0            0            1            1            1" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 | "$GB"inmo vel="$WORK/inm_v.rsf" 2> /dev/null | "$GB"window f2=1 | "$GB"disfil | sed -n 1p)"
check "inmo says nothing of a map that rises everywhere" "" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 | "$GB"inmo v=1 2>&1 > /dev/null)"
# a velocity that jumps from 10 to 30 at t0=5 makes the x=40 map
# turn back there, past its minimum: the moveout time of t0=4 (5.66)
# is reached again from t0=5 (5.17), so that sample is zeroed and
# counted, and the map is inverted on either side of it (issue 440).
"$GB"math n1=8 d1=1 o1=0 result='10+20*floor(x1/5)' > "$WORK/inm_vj.rsf"
"$GB"spike n1=8 n2=2 d1=1 o1=0 d2=40 o2=0 > "$WORK/inm_far.rsf"
check "inmo zeroes and counts the band before the map turns back past its minimum" \
    "0 inmo: zeroed 1 sample before the moveout map turns back past its minimum, which it does at 1 of 2 offsets, at most 1 in a row, at zero-offset time 4 at offset 40" \
    "$("$GB"inmo vel="$WORK/inm_vj.rsf" "$WORK/inm_far.rsf" 2> "$WORK/inm_band.err" > /dev/null; echo "$? $(cat "$WORK/inm_band.err")")"
check "inmo inverts the map on either side of the band" \
    "   5:             1            1            1" \
    "$("$GB"inmo vel="$WORK/inm_vj.rsf" "$WORK/inm_far.rsf" 2> /dev/null | "$GB"window f2=1 | "$GB"disfil | sed -n 2p)"
check "inmo zeroes an event lying flat in the band" \
    "   5:             0            0            0" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=40 o2=0 k1=5 | "$GB"inmo vel="$WORK/inm_vj.rsf" 2> /dev/null | "$GB"window f2=1 | "$GB"disfil | sed -n 2p)"
refuses "inmo refuses a nan time origin in the header" "inmo: o1=nan is not finite" \
    "$WORK/mo_onan.rsf" inmo v=1

# ---- velan ---------------------------------------------------------
# the 3-4-5 spike gather scanned at v = 0.5 and 1: semblance is 1
# at (t0=3, v=1), 0.5 where one of the two traces contributes, and
# the panel's axis 2 is the velocity axis.
check "velan scores one at the true velocity" \
    "   0:             1" \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | "$GB"velan v0=0.5 dv=0.5 nv=2 rect=1 | "$GB"window n2=1 f2=1 f1=3 n1=1 | "$GB"disfil)"
check "velan writes the velocity axis" \
    '    n2=2           d2=0.5         o2=0.5        label2="Velocity" unit2="km/s" ' \
    "$("$GB"spike n1=8 n2=2 d1=1 o1=0 d2=4 o2=0 nsp=2 k1=4,6 k2=1,2 | "$GB"velan v0=0.5 dv=0.5 nv=2 rect=1 | "$GB"in | sed -n 5p)"
check "velan refuses a scan with no velocity axis" "1" \
    "$("$GB"spike n1=8 n2=2 | "$GB"velan > /dev/null 2>&1; echo $?)"
check "velan refuses a zero starting velocity" "1" \
    "$("$GB"spike n1=8 n2=2 | "$GB"velan v0=0 dv=1 nv=2 > /dev/null 2>&1; echo $?)"
refuses "velan refuses a nan time origin in the header" "velan: o1=nan is not finite" \
    "$WORK/mo_onan.rsf" velan v0=0.5 dv=0.5 nv=2

# ---- dix -----------------------------------------------------------
# two layers by hand on t = 1, 2: vrms = 1 and sqrt(5/2) give
# vint = 1 and 2; a constant is its own interval velocity; the
# discrete inverse round-trips exactly.
check "dix reads the two-layer case" \
    "   0:             1            2" \
    "$("$GB"spike n1=2 d1=1 o1=1 nsp=2 k1=1,2 mag=1,1.5811388 | "$GB"dix | "$GB"disfil)"
check "dix of a constant is the constant" \
    "   0:             2            2            2" \
    "$("$GB"spike n1=3 d1=1 o1=0 mag=2 | "$GB"dix | "$GB"disfil)"
check "dix inv=y then dix round-trips" \
    "   0:             1            2" \
    "$("$GB"spike n1=2 d1=1 o1=1 nsp=2 k1=1,2 mag=1,2 | "$GB"dix inv=y | "$GB"dix | "$GB"disfil)"
check "dix refuses a profile that falls too fast" "1" \
    "$("$GB"spike n1=2 d1=1 o1=1 nsp=2 k1=1,2 mag=2,1 | "$GB"dix > /dev/null 2>&1; echo $?)"
check "dix refuses a zero velocity" "1" \
    "$("$GB"spike n1=2 mag=0 | "$GB"dix > /dev/null 2>&1; echo $?)"

# ---- slant ---------------------------------------------------------
# three spikes on the line t = 2 + x stack to 3 at (tau=2, p=1)
# and to singles along p=0; the adjoint restores the offset axis
# as typed and drops the bookkeeping.
check "slant stacks a linear event to a point" \
    "   0:             3" \
    "$("$GB"spike n1=6 n2=3 d1=1 o1=0 d2=1 o2=0 nsp=3 k1=3,4,5 k2=1,2,3 | "$GB"slant p0=0 dp=1 np=2 | "$GB"window f2=1 f1=2 n1=1 | "$GB"disfil)"
check "slant adjoint restores the offset axis as typed" \
    '    n2=3           d2=1           o2=0          label2="Distance" unit2="km" ' \
    "$("$GB"spike n1=6 n2=3 d1=1 o1=0 d2=1 o2=0 k1=3 | "$GB"slant p0=0 dp=1 np=2 | "$GB"slant inv=y | "$GB"in | sed -n 5p)"
check "slant adjoint leaves no bookkeeping behind" "0" \
    "$("$GB"spike n1=6 n2=3 d1=1 | "$GB"slant p0=0 dp=1 np=2 | "$GB"slant inv=y | grep -ac '^slant_')"
check "slant refuses a stack with no slope axis" "1" \
    "$("$GB"spike n1=6 n2=3 | "$GB"slant > /dev/null 2>&1; echo $?)"
check "slant refuses a contradicted offset count" "1" \
    "$("$GB"spike n1=6 n2=3 d1=1 | "$GB"slant p0=0 dp=1 np=2 | "$GB"slant inv=y nx=4 > /dev/null 2>&1; echo $?)"
"$GB"spike n1=6 n2=3 d1=1 | "$GB"put o2=nan > "$WORK/sl_o2nan.rsf"
refuses "slant refuses a nan offset origin in the header" "slant: o2=nan is not finite" \
    "$WORK/sl_o2nan.rsf" slant p0=0 dp=1 np=2

# ---- math grammar: result= is the expression, -o the destination --
check "math result= computes" \
    "   0:             0            2            4            6" \
    "$("$GB"math n1=4 d1=1 result='x1*2' | "$GB"disfil)"
check "math expr= says the same" \
    "   0:             0            2            4            6" \
    "$("$GB"math n1=4 d1=1 expr='x1*2' | "$GB"disfil)"
check "math -o names the destination like every other tool" \
    "   0:             1            1            1" \
    "$(cd "$WORK" && "$GB"math n1=3 result='1' -o mth_o.rsf > /dev/null 2>&1 && "$GB"disfil < mth_o.rsf)"
check "math refuses a call with no expression" "1" \
    "$("$GB"math n1=3 > /dev/null 2>&1; echo $?)"
check "math refuses result= with expr=" "1" \
    "$("$GB"math n1=3 result='x1' expr='x1' > /dev/null 2>&1; echo $?)"

# ---- pwd -----------------------------------------------------------
# the dipping ramp t - 0.5 x: destroyed exactly at its own slope,
# and a wrong slope s leaves the constant residual (s - 0.5) / N(f),
# f the fraction of s: the destructor divides by
# N(f) = sqrt(1 - f^2/12 + f^4/12) so white noise passes it with one
# power at every slope (issue #474), and -0.3 / N(0.2) = -0.30048114.
check "pwd destroys a ramp at its own dip" \
    "   0:             0            0            0            0            0" \
    "$("$GB"math n1=6 n2=3 d1=1 o1=0 d2=1 o2=0 result='x1-0.5*x2' | "$GB"pwd p=0.5 | "$GB"threshold value=1e-6 | "$GB"disfil | sed -n 1p)"
check "pwd at a wrong slope leaves (s minus the true dip) / N(f)" \
    "   0:   -0.30048114  -0.30048114  -0.30048114  -0.30048114  -0.30048114" \
    "$("$GB"math n1=6 n2=3 d1=1 o1=0 d2=1 o2=0 result='x1-0.5*x2' | "$GB"pwd p=0.2 | "$GB"disfil | sed -n 1p)"
check "pwd refuses a destructor with no slope" "1" \
    "$("$GB"spike n1=6 n2=3 | "$GB"pwd > /dev/null 2>&1; echo $?)"
check "pwd refuses two slopes" "1" \
    "$("$GB"spike n1=6 n2=3 | "$GB"pwd p=1 dip=x.rsf > /dev/null 2>&1; echo $?)"
check "pwd refuses a 1-D input" "1" \
    "$("$GB"spike n1=6 | "$GB"pwd p=1 > /dev/null 2>&1; echo $?)"
refuses "pwd refuses p=nan" "pwd: p=nan is not finite" \
    "$WORK/win8.rsf" pwd p=nan

# ---- dip -----------------------------------------------------------
# on the ramp t - 0.5 x the gauss-newton step is exact: one pass
# reads 0.5 everywhere, and a flat event reads zero dip.
check "dip reads the ramp's slope exactly" \
    "   0:           0.5          0.5          0.5          0.5          0.5" \
    "$("$GB"math n1=4 n2=3 d1=1 o1=0 d2=1 o2=0 result='x1-0.5*x2' | "$GB"dip rect1=2 | "$GB"disfil | sed -n 1p)"
check "dip of a flat event is zero" \
    "   0:             0            0            0            0            0" \
    "$("$GB"math n1=4 n2=3 d1=1 result='x1' | "$GB"dip rect1=2 niter=2 | "$GB"disfil | sed -n 1p)"
# the default rect1=5 is a nine-sample box, wider than four samples.
refuses "dip refuses a box wider than the panel" "dip: rect1=5 rect2=1 puts a 9 by 1 box on a panel of 3 by 2" \
    "$WORK/a.rsf" dip
refuses "dip refuses rect1=2147483647" "dip: rect1=2147483647 rect2=1 puts a" \
    "$WORK/win8.rsf" dip rect1=2147483647
# p0=nan passed "outside |p| <= pmax" and wrote an all-nan slope field.
refuses "dip refuses p0=nan" "dip: p0=nan is not finite" \
    "$WORK/win8.rsf" dip rect1=2 p0=nan
check "dip refuses a start outside the cap" "1" \
    "$("$GB"spike n1=4 n2=3 | "$GB"dip p0=3 pmax=2 > /dev/null 2>&1; echo $?)"
check "dip refuses a 1-D input" "1" \
    "$("$GB"spike n1=4 | "$GB"dip > /dev/null 2>&1; echo $?)"

# ---- pwsmooth ------------------------------------------------------
# the ramp t - 0.5 x at its own dip is invariant (the walk lands on
# the event and lagrange carries a line exactly), and a constant
# stays a constant through the renormalized edges.
check "pwsmooth leaves a ramp at its own dip alone" \
    "   0:             0            1            2            3         -0.5" \
    "$("$GB"math n1=4 n2=3 d1=1 o1=0 d2=1 o2=0 result='x1-0.5*x2' | "$GB"pwsmooth p=0.5 rect=2 | "$GB"disfil | sed -n 1p)"
check "pwsmooth keeps a constant constant" \
    "   0:             2            2            2            2            2" \
    "$("$GB"spike n1=4 n2=3 mag=2 | "$GB"pwsmooth p=0 rect=2 | "$GB"disfil | sed -n 1p)"
check "pwsmooth refuses a smoother with no slope" "1" \
    "$("$GB"spike n1=4 n2=3 | "$GB"pwsmooth > /dev/null 2>&1; echo $?)"
check "pwsmooth refuses rect=1" "1" \
    "$("$GB"spike n1=4 n2=3 | "$GB"pwsmooth p=0 rect=1 > /dev/null 2>&1; echo $?)"
refuses "pwsmooth refuses p=nan" "pwsmooth: p=nan is not finite" \
    "$WORK/win8.rsf" pwsmooth p=nan

# ---- what a typed value must be, and what an output must not be ---
check "a fraction for an int is refused" "1" \
    "$("$GB"window n1=10.5 < "$WORK/a.rsf" > /dev/null 2>&1; echo $?)"
check "the refusal names the value" "n1=10.5 is not an integer: an int parameter takes digits only" \
    "$("$GB"window n1=10.5 < "$WORK/a.rsf" 2>&1 >/dev/null | sed 's/^window: //')"
check "an out-of-range int is refused" "1" \
    "$("$GB"spike n1=2147483648 > /dev/null 2>&1; echo $?)"
check "text for a float is refused" "1" \
    "$("$GB"scale dscale=abc < "$WORK/a.rsf" > /dev/null 2>&1; echo $?)"
check "a parameter name with spaces around = is refused" "1" \
    "$("$GB"window n1 = 2 < "$WORK/a.rsf" > /dev/null 2>&1; echo $?)"
check "the refusal says how to write it" "1" \
    "$("$GB"window n1 = 2 < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c 'n1=value')"
cp "$WORK/a.rsf" "$WORK/same.rsf"; cp "$WORK/a.rsf@" "$WORK/same.rsf@"
check "output onto input is refused" "1" \
    "$("$GB"scale dscale=2 "$WORK/same.rsf" "$WORK/same.rsf" > /dev/null 2>&1; echo $?)"
check "the input survived untouched" "same" \
    "$(cmp -s "$WORK/a.rsf" "$WORK/same.rsf" && echo same || echo differs)"
check "output onto input via -o is refused" "1" \
    "$("$GB"scale dscale=2 -i "$WORK/same.rsf" -o "$WORK/same.rsf" > /dev/null 2>&1; echo $?)"
check "an unbound math name is named" "1" \
    "$("$GB"math result='input+y' < "$WORK/a.rsf" 2>&1 >/dev/null | grep -c "'y'.*y=file.rsf")"

# ---- eventmask -----------------------------------------------------
# a lone spike is the loudest thing in its window, so its sample is
# masked and the rest survive. the taper must fit the window.
check "eventmask writes the mask, one everywhere but at the spike" \
    "   0:             1            1            1            0            1" \
    "$("$GB"spike n1=8 k1=4 | "$GB"eventmask len=0 pct=25 ramp=0 maskout="$WORK/em_mask.rsf" > /dev/null && "$GB"disfil "$WORK/em_mask.rsf" | head -1)"
check "eventmask zeroes a lone spike" \
    "   0:             0            0            0            0            0" \
    "$("$GB"spike n1=8 k1=4 | "$GB"eventmask len=0 pct=25 ramp=0 | "$GB"disfil | head -1)"
check "eventmask refuses pct=0" "1" \
    "$("$GB"spike n1=8 k1=4 | "$GB"eventmask len=0 pct=0 > /dev/null 2>&1; echo $?)"
check "eventmask refuses a taper longer than the window" "1" \
    "$("$GB"spike n1=8 k1=4 | "$GB"eventmask > /dev/null 2>&1; echo $?)"
check "eventmask refuses pct+ramp of 100" "1" \
    "$("$GB"spike n1=8 k1=4 | "$GB"eventmask len=0 pct=50 ramp=50 > /dev/null 2>&1; echo $?)"
refuses "eventmask refuses len=2147483647" "eventmask: len=2147483647 tapers 4294967294 samples" \
    "$WORK/win8.rsf" eventmask len=2147483647 pct=25 ramp=0
refuses "eventmask refuses rect=2147483647" "eventmask: rect=2147483647 puts a 4294967293-sample box" \
    "$WORK/win8.rsf" eventmask len=0 rect=2147483647 pct=25 ramp=0
# a nan percent passes "at or below 0 or at or above 100" and would
# index the sorted excess; the range tests are written to fail it.
refuses "eventmask refuses pct=nan" "eventmask: pct=nan must lie strictly between 0 and 100" \
    "$WORK/win8.rsf" eventmask len=0 pct=nan ramp=0
refuses "eventmask refuses ramp=nan" "eventmask: ramp=nan must not be negative" \
    "$WORK/win8.rsf" eventmask len=0 pct=25 ramp=nan

# ---- winselect -----------------------------------------------------
# windows of rms 1, 2, 3: the 50th percentile is 2, so two survive; an
# absolute level below all of them keeps nothing.
check "winselect keeps the windows at or below the level" \
    "   0:             1            1            2            2" \
    "$("$GB"spike n1=2 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1,2,3 | "$GB"winselect keep=50 | "$GB"disfil)"
check "winselect thresh= keeps only what sits below it" "n3=1" \
    "$("$GB"spike n1=2 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1,2,3 | "$GB"winselect thresh=1.5 | "$GB"in | grep -o 'n3=1')"
check "winselect refuses keeping nothing" "1" \
    "$("$GB"spike n1=2 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1,2,3 | "$GB"winselect thresh=0.5 > /dev/null 2>&1; echo $?)"
check "winselect stat=stalta judges a window against its neighbours" "n3=2" \
    "$("$GB"spike n1=2 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1,2,3 | "$GB"winselect stat=stalta lta=3 thresh=1 | "$GB"in | grep -o 'n3=2')"
# the lta= box is [w - (lta-1)/2, w + lta/2] in integers: centred for
# an odd lta, one more window after than before for an even one, and
# the description says which (the first review's 3.12).
check "winselect's description states the even lta= box" "1" \
    "$("$GB"winselect --describe | grep -c 'one more window after than before')"
check "winselect refuses an unknown stat" "1" \
    "$("$GB"spike n1=2 n2=1 n3=3 | "$GB"winselect stat=median > /dev/null 2>&1; echo $?)"
check "winselect refuses keep=0" "1" \
    "$("$GB"spike n1=2 n2=1 n3=3 | "$GB"winselect keep=0 > /dev/null 2>&1; echo $?)"
# keep= indexes the sorted rms values; a nan there would be
# (int)floor(nan).
refuses "winselect refuses keep=nan" "winselect: keep=nan is not finite" \
    "$WORK/win8.rsf" winselect keep=nan
refuses "winselect refuses thresh=nan" "winselect: thresh=nan is not finite" \
    "$WORK/win8.rsf" winselect thresh=nan
"$GB"spike n1=1 mag=0 | "$GB"dd type=int > "$WORK/ws_drop.rsf"
check "winselect drop= excludes a window before the level is set" \
    "   0:             2            2            3            3" \
    "$("$GB"spike n1=2 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1,2,3 | "$GB"winselect drop="$WORK/ws_drop.rsf" keep=100 | "$GB"disfil)"
"$GB"spike n1=1 mag=7 | "$GB"dd type=int > "$WORK/ws_drop7.rsf"
check "winselect refuses a drop= index outside the axis" "1" \
    "$("$GB"spike n1=2 n2=1 n3=3 | "$GB"winselect drop="$WORK/ws_drop7.rsf" > /dev/null 2>&1; echo $?)"

# ---- detrend -------------------------------------------------------
# a line is its own spline trend: nothing is left; and two knots must fit.
check "detrend takes a line out to the last sample" \
    "   0:             0            0            0            0            0" \
    "$("$GB"math n1=10 d1=1 result="2*x1+1" | "$GB"detrend knot=3 smooth=0 | "$GB"disfil | head -1)"
check "detrend type=gauss takes a constant out to roundoff" \
    "   0:             0            0            0            0            0" \
    "$("$GB"math n1=10 d1=1 result="3" | "$GB"detrend type=gauss smooth=2 | "$GB"math result="floor(abs(input)*1e6)" | "$GB"disfil | head -1)"
check "detrend refuses a trace shorter than two knots" "1" \
    "$("$GB"spike n1=10 d1=1 | "$GB"detrend knot=20 smooth=0 > /dev/null 2>&1; echo $?)"
# taper=1e300 wrapped (int)floor(1e300) to INT_MIN on x86-64, so
# 2 * ntap was 0 and "covers more than the trace" passed.
"$GB"spike n1=10 d1=1 > "$WORK/dt_ten.rsf"
refuses "detrend refuses a taper past any int" "detrend: taper= covers more than the trace" \
    "$WORK/dt_ten.rsf" detrend knot=2 taper=1e300
refuses "detrend refuses smooth=nan" "detrend: smooth=nan is not finite" \
    "$WORK/dt_ten.rsf" detrend type=gauss smooth=nan

# ---- offgather -----------------------------------------------------
# two stations 100 m apart: bin 0 holds each self-pair (1 for station
# 0, 7 for station 1), bin 1 the cross-pair, one trace per receiver.
"$GB"spike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=100 > "$WORK/og_recs.rsf"
check "offgather puts each pair in its receiver's offset bin" \
    "   0:             0            1            0            0            7" \
    "$("$GB"spike n1=3 n2=2 n3=2 nsp=4 k1=2,2,2,2 k2=1,2,1,2 k3=1,1,2,2 mag=1,3,5,7 | "$GB"offgather recs="$WORK/og_recs.rsf" doff=100 | "$GB"disfil | head -1)"
check "offgather offset axis is from 0 by doff in metres" 'label3="Offset" unit3="m"' \
    "$("$GB"spike n1=3 n2=2 n3=2 | "$GB"offgather recs="$WORK/og_recs.rsf" doff=100 | "$GB"in | grep -o 'label3="Offset" unit3="m"')"
check "offgather refuses a missing recs=" "1" \
    "$("$GB"spike n1=3 n2=2 n3=2 | "$GB"offgather doff=100 > /dev/null 2>&1; echo $?)"
check "offgather refuses masters that are not every station" "1" \
    "$("$GB"spike n1=3 n2=3 n3=2 | "$GB"offgather recs="$WORK/og_recs.rsf" > /dev/null 2>&1; echo $?)"
# an empty volume (a legal n1=0 header on a pipe) is refused before the
# block count divides by the axes.
printf 'n1=0\nn2=2\nn3=2\nd1=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n\014\014\004' \
    > "$WORK/og_empty.rsf"
refuses "offgather refuses an empty volume" "offgather: the input holds nothing" \
    "$WORK/og_empty.rsf" offgather recs="$WORK/og_recs.rsf" doff=100
# the derived doff is said as the header holds it, snapped and through
# the formatter, so retyping the printed value gives the same bins:
# 123.456789 typed into recs= is the float 123.456787109375.
"$GB"spike n1=2 n2=3 nsp=3 k1=1,1,1 k2=1,2,3 mag=0,123.456789,1000 > "$WORK/og_recs3.rsf"
"$GB"spike n1=3 n2=3 n3=3 | "$GB"offgather recs="$WORK/og_recs3.rsf" > "$WORK/og3.rsf" 2> "$WORK/og3.err"
# maxoff=1e300 wrapped the bin count negative on x86-64; it saturates.
"$GB"spike n1=3 n2=2 n3=2 > "$WORK/og_in.rsf"
refuses "offgather refuses a maxoff past any int of bins" "offgather: more offset bins than an int can count" \
    "$WORK/og_in.rsf" offgather recs="$WORK/og_recs.rsf" doff=1 maxoff=1e300
check "offgather says the doff the header holds" \
    "offgather: doff=123.456787109375, the 10th percentile of the pair distances d3=123.456787109375" \
    "$(head -n 1 "$WORK/og3.err") $("$GB"in "$WORK/og3.rsf" | grep -o 'd3=[0-9.]*')"

# ---- deburst -------------------------------------------------------
# a spike at zero has a flat spectrum of ones, so thresh=0.5 halves it;
# a spike in the middle has an envelope of one at its sample.
check "deburst freq halves a flat spectrum" \
    "   0:           0.5            0            0            0            0" \
    "$("$GB"spike n1=5 k1=1 | "$GB"deburst domain=freq thresh=0.5 | "$GB"disfil)"
check "deburst time brings a spike to the threshold" \
    "   0:             0            0          0.5            0            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"deburst domain=time thresh=0.5 | "$GB"disfil)"
check "deburst leaves a trace below the threshold alone" \
    "   0:             0            0            1            0            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"deburst domain=time thresh=2 | "$GB"disfil)"
check "deburst clip=soft bends a unit spike to 1/sqrt(2)" \
    "   0:             0            0   0.70710677            0            0" \
    "$("$GB"spike n1=5 k1=3 | "$GB"deburst domain=time thresh=1 clip=soft | "$GB"disfil)"
check "deburst back=local needs rect=" "1" \
    "$("$GB"spike n1=5 k1=1 | "$GB"deburst domain=freq back=local > /dev/null 2>&1; echo $?)"
check "deburst refuses back=local in the time domain" "1" \
    "$("$GB"spike n1=5 k1=3 | "$GB"deburst domain=time back=local rect=2 > /dev/null 2>&1; echo $?)"
check "deburst refuses a missing domain" "1" \
    "$("$GB"spike n1=5 k1=3 | "$GB"deburst > /dev/null 2>&1; echo $?)"
check "deburst refuses an unknown domain" "1" \
    "$("$GB"spike n1=5 k1=3 | "$GB"deburst domain=lag > /dev/null 2>&1; echo $?)"
refuses "deburst refuses pct=nan in the time domain" "deburst: pct=nan must lie strictly between 0 and 100" \
    "$WORK/win8.rsf" deburst domain=time pct=nan
refuses "deburst refuses pct=nan in the frequency domain" "deburst: pct=nan must lie strictly between 0 and 100" \
    "$WORK/win8.rsf" deburst domain=freq pct=nan

# ---- psd -----------------------------------------------------------
# a spike's spectrum is flat: 2 d1/n1 per bin, half at bin 0 (and at
# nyquist when n1 is even; n1=5 has none).
check "psd of a spike is flat, half at bin 0" \
    "   0:           0.2          0.4          0.4" \
    "$("$GB"spike n1=5 d1=1 k1=1 | "$GB"psd taper=none | "$GB"disfil)"
check "psd puts frequency on axis 1" "1" \
    "$("$GB"spike n1=8 d1=0.5 | "$GB"psd | "$GB"in | grep -c 'n1=5 .*d1=0.25 .*label1="Frequency"')"
check "psd refuses an unknown taper" "1" \
    "$("$GB"spike n1=8 | "$GB"psd taper=tukey > /dev/null 2>&1; echo $?)"
# d1=inf passed "zero or less" and wrote a frequency axis of d1=0.
"$GB"spike n1=8 | "$GB"put d1=inf > "$WORK/psd_dinf.rsf"
refuses "psd refuses an inf interval in the header" "psd: d1=inf must be finite and positive" \
    "$WORK/psd_dinf.rsf" psd

# ---- dispersion ----------------------------------------------------
# two spikes one sample apart at unit offset: coherence one at c = 1,
# cos(pi/16) at c = 2 for the bin at f = 1/8.
check "dispersion aligns the moveout at c = 1" \
    "   0:             1   0.98078525" \
    "$("$GB"spike n1=8 n2=2 nsp=2 k1=1,2 k2=1,2 d1=1 d2=1 | "$GB"dispersion vmin=1 vmax=2 nv=2 fmin=0.125 fmax=0.125 | "$GB"disfil)"
check "dispersion refuses a missing nv=" "1" \
    "$("$GB"spike n1=8 n2=2 d1=1 d2=1 | "$GB"dispersion vmin=1 vmax=2 > /dev/null 2>&1; echo $?)"
"$GB"spike n1=8 n2=2 d1=1 d2=1 | "$GB"put d2=0 > "$WORK/disp_same.rsf"
refuses "dispersion refuses two traces at one offset" "dispersion: traces 0 and 1" \
    "$WORK/disp_same.rsf" dispersion vmin=1 vmax=2 nv=2
# a two-sided lag gather puts its time axis before zero, and the
# transform would read the acausal lags as arrivals (the first
# review's 3.10); the refusal names the window that fixes it.
"$GB"spike n1=33 n2=4 d1=1 o1=-16 d2=1 o2=1 > "$WORK/disp_lag.rsf"
refuses "dispersion refuses a time axis that starts before zero" \
    "dispersion: axis 1 starts at o1=-16, before zero, as a two-sided lag gather does; run window min1=0 first" \
    "$WORK/disp_lag.rsf" dispersion vmin=1 vmax=2 nv=2
# offsets= picks the branch of a two-sided gather; side=, its name
# before the ruling of 2026-09-26, is an alias: the same panel and
# the same history line, and both at once are one key given twice.
"$GB"spike n1=8 n2=6 nsp=2 k1=1,2 k2=5,6 d1=1 d2=1 o2=-3 > "$WORK/disp_two.rsf"
check "dispersion offsets=causal aligns the positive branch at c = 1" \
    "   0:             1   0.98078525" \
    "$("$GB"dispersion vmin=1 vmax=2 nv=2 fmin=0.125 fmax=0.125 offsets=causal < "$WORK/disp_two.rsf" | "$GB"disfil)"
check "and side= is an alias of offsets=" \
    "   0:             1   0.98078525" \
    "$("$GB"dispersion vmin=1 vmax=2 nv=2 fmin=0.125 fmax=0.125 side=causal < "$WORK/disp_two.rsf" | "$GB"disfil)"
check "and stamps the history under the new name" "1" \
    "$("$GB"dispersion vmin=1 vmax=2 nv=2 side=causal < "$WORK/disp_two.rsf" | grep -a '^# dispersion' | grep -c 'offsets:causal')"
refuses "dispersion refuses side= and offsets= together" \
    "dispersion: offsets= is given twice, as fold and as causal (side= is another name for it); say it once" \
    "$WORK/disp_two.rsf" dispersion vmin=1 vmax=2 nv=2 side=fold offsets=causal
# a volume of gathers is a panel per gather in one call (#551): x= a
# row of offsets per gather, the second gather at twice the first's
# offsets, so its moveout aligns at c = 2 (cos(pi/8) at c = 1).
"$GB"math n1=2 n2=2 d1=1 d2=1 result="x1*(x2+1)" > "$WORK/disp_xrows.rsf"
"$GB"spike n1=8 n2=2 n3=2 nsp=2 k1=1,2 k2=1,2 d1=1 d2=1 > "$WORK/disp_vol.rsf"
check "dispersion takes a volume, a row of offsets per gather" \
    "   0:             1   0.98078525    0.9238795            1" \
    "$("$GB"dispersion vmin=1 vmax=2 nv=2 fmin=0.125 fmax=0.125 x="$WORK/disp_xrows.rsf" < "$WORK/disp_vol.rsf" | "$GB"disfil)"
# a nan offset leaves its trace out: the middle trace's spike, off the
# moveout, does not enter the panel.
"$GB"math n1=3 d1=1 result="x1/2*(x1-1)/(x1-1)" > "$WORK/disp_xnan.rsf"
"$GB"spike n1=8 n2=3 nsp=3 k1=1,4,2 k2=1,2,3 d1=1 d2=1 > "$WORK/disp_three.rsf"
check "dispersion leaves out a trace whose offset is nan" \
    "   0:             1   0.98078525" \
    "$("$GB"dispersion vmin=1 vmax=2 nv=2 fmin=0.125 fmax=0.125 x="$WORK/disp_xnan.rsf" < "$WORK/disp_three.rsf" | "$GB"disfil)"
"$GB"spike n1=3 d1=1 > "$WORK/disp_x3.rsf"
refuses "dispersion refuses an x= that is neither one row nor a row per gather" \
    "dispersion: x= holds 3 offsets for 2 gathers of 2 traces; give 2, one row for every gather, or 4, a row per gather" \
    "$WORK/disp_vol.rsf" dispersion vmin=1 vmax=2 nv=2 x="$WORK/disp_x3.rsf"
"$GB"math n1=3 d1=1 result="x1/(2-x1)" > "$WORK/disp_xinf.rsf"
refuses "dispersion refuses an infinite offset" \
    "dispersion: x= gives trace 2 an infinite offset; a nan offset leaves a trace out" \
    "$WORK/disp_three.rsf" dispersion vmin=1 vmax=2 nv=2 x="$WORK/disp_xinf.rsf"

# ---- fbpick ---------------------------------------------------------
check "fbpick picks a step between 0.100 and 0.102 s at 0.102 s" \
    "   0:         0.102        0.102" \
    "$("$GB"math n1=100 n2=2 d1=0.002 d2=10 o2=100 result='0.5+0.5*tanh((x1-0.101)/0.0001)' |
       "$GB"fbpick v=1000 niter=0 pre=0.05 post=0.05 | "$GB"window n1=1 | "$GB"disfil)"
check "fbpick refuses a call with no guide" "1" \
    "$("$GB"spike n1=100 n2=2 | "$GB"fbpick > /dev/null 2>&1; echo $?)"

# ---- pickclean ------------------------------------------------------
check "pickclean keeps the longer piece of a curve that jumps" \
    "   0:           300          300          300          300          300
   5:           300            0            0            0            0" \
    "$("$GB"math n1=10 o1=1 d1=1 result='300+105*floor(x1/7)' | "$GB"pickclean jump=0.2 | "$GB"disfil)"
check "pickclean drops picks of 200 m/s above 10 Hz for receivers 10 m apart" \
    "   0:           200          200          200            0            0
   5:             0" \
    "$("$GB"math n1=6 o1=8 d1=1 result=200 | "$GB"pickclean dx=10 | "$GB"disfil)"
check "pickclean refuses nmin=0" "1" \
    "$("$GB"math n1=6 o1=8 d1=1 result=200 | "$GB"pickclean nmin=0 > /dev/null 2>&1; echo $?)"
"$GB"math n1=6 o1=8 d1=1 result=200 > "$WORK/pc_curve.rsf"
refuses "pickclean refuses span=nan" "pickclean: span=nan must be a positive number, or inf" \
    "$WORK/pc_curve.rsf" pickclean dev=0.1 span=nan
check "pickclean with dev= and span=inf keeps every pick of a flat curve" \
    "   0:           200          200          200          200          200
   5:           200" \
    "$("$GB"pickclean dev=0.1 span=inf < "$WORK/pc_curve.rsf" | "$GB"disfil)"

# ---- matchfilter ----------------------------------------------------
check "matchfilter of a spike and the spike two samples later is a spike at lag 2" \
    "   0:             0            0            1            0" \
    "$("$GB"spike n1=8 k1=3 > "$WORK/mf_g.rsf"; "$GB"spike n1=8 k1=5 > "$WORK/mf_d.rsf";
       "$GB"matchfilter green="$WORK/mf_g.rsf" eps=0 tmin=0 tmax=0.012 "$WORK/mf_d.rsf" | "$GB"disfil)"
check "matchfilter refuses a negative eps=" "1" \
    "$("$GB"matchfilter green="$WORK/mf_g.rsf" eps=-1 "$WORK/mf_d.rsf" > /dev/null 2>&1; echo $?)"

# ---- pickpanel ------------------------------------------------------
check "pickpanel picks a ridge at 2 on every frequency" \
    "   0:             2            2            2" \
    "$("$GB"math n1=3 n2=4 d1=1 d2=1 o2=1 result='exp(-(x2-2)^2)' | "$GB"pickpanel | "$GB"disfil)"
check "pickpanel qmin= above the panel picks nothing" \
    "   0:             0            0            0" \
    "$("$GB"math n1=3 n2=4 d1=1 d2=1 o2=1 result='exp(-(x2-2)^2)' | "$GB"pickpanel qmin=2 | "$GB"disfil)"
check "pickpanel refuses a panel without a velocity axis" "1" \
    "$("$GB"spike n1=3 | "$GB"pickpanel > /dev/null 2>&1; echo $?)"
printf 'n1=0\nn2=3\nd1=1\nd2=1\no2=1\nesize=4\ndata_format="native_float"\nin="stdin"\n\n\014\014\004' \
    > "$WORK/pp_empty.rsf"
refuses "pickpanel refuses an empty panel" "pickpanel: the input holds nothing" \
    "$WORK/pp_empty.rsf" pickpanel
check "pickpanel method=ridge tracks a ridge at 2 on every frequency" \
    "   0:             2            2            2" \
    "$("$GB"math n1=3 n2=41 d1=1 d2=0.1 o2=0 result="exp(-((x2-2)/0.3)^2)" | "$GB"pickpanel method=ridge | "$GB"disfil)"
check "pickpanel refuses a method=ridge parameter under method=guided" "1" \
    "$("$GB"math n1=3 n2=41 d1=1 d2=0.1 o2=0 result="exp(-((x2-2)/0.3)^2)" | "$GB"pickpanel lam=3 > /dev/null 2>&1; echo $?)"

# ---- beamsteer -----------------------------------------------------
# two receivers on the x axis firing together: one along px = 0, half
# at the edges where a one-sample shift cancels the nyquist bin.
"$GB"spike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=100 > "$WORK/bs_recs.rsf"
check "beamsteer semblance is one along px = 0 and half at the edges" \
    "   0:           0.5            1          0.5          0.5            1" \
    "$("$GB"spike n1=2 n2=2 k1=1 d1=1 | "$GB"beamsteer recs="$WORK/bs_recs.rsf" pmax=0.01 np=3 | "$GB"disfil | head -1)"
check "beamsteer refuses an even np=" "1" \
    "$("$GB"spike n1=2 n2=2 k1=1 d1=1 | "$GB"beamsteer recs="$WORK/bs_recs.rsf" pmax=0.01 np=4 > /dev/null 2>&1; echo $?)"
check "beamsteer refuses a missing recs=" "1" \
    "$("$GB"spike n1=2 n2=2 k1=1 d1=1 | "$GB"beamsteer pmax=0.01 > /dev/null 2>&1; echo $?)"
# a negative ref= was silently the centroid; omitting ref= is how the
# centroid is asked for.
"$GB"spike n1=2 n2=2 k1=1 d1=1 > "$WORK/bs_in.rsf"
refuses "beamsteer refuses a negative ref=" "beamsteer: ref=-3 is negative; omit ref= for the centroid" \
    "$WORK/bs_in.rsf" beamsteer recs="$WORK/bs_recs.rsf" pmax=0.01 np=3 ref=-3

# ---- pickdisp ------------------------------------------------------
# a pulse delayed by r/c = 1 s on the causal side of one pair carries
# no far-field pi/4, which tier 1 undoes, so it picks r/(r/c + 1/(8f)):
# 889, 941, 960, 970, 976 and 980 m/s at 1 to 6 Hz, mean 952.5. the
# reference curve and recs= are required.
if [ -n "$PYNP" ]; then
"$GB"spike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=1000 > "$WORK/pd_recs.rsf"
"$GB"spike n1=2 n2=2 nsp=4 k1=1,2,1,2 k2=1,1,2,2 mag=1,1000,8,1000 > "$WORK/pd_ref.rsf"
check "pickdisp keeps the pair and writes its geometry" \
    "   0:             0            1            0            0         1000" \
    "$("$GB"spike n1=401 n2=2 n3=2 nsp=1 k1=301 k2=2 k3=1 d1=0.01 o1=-2 | "$GB"bandpass fhi=8 | "$GB"pickdisp recs="$WORK/pd_recs.rsf" ref="$WORK/pd_ref.rsf" fmin=1 fmax=6 vmin=500 vmax=2000 df=1 out="$WORK/pd_curves.rsf" pairout="$WORK/pd_pairs.rsf" 2>/dev/null && "$GB"disfil "$WORK/pd_pairs.rsf" | head -1)"
check "pickdisp picks the pulse at r/(r/c + 1/(8f)) within one percent" "1" \
    "$("$GB"attr < "$WORK/pd_curves.rsf" 2>/dev/null | grep -c 'mean *= *\(94[3-9]\|95[0-9]\|96[0-2]\)')"
check "pickdisp refuses a missing ref=" "1" \
    "$("$GB"spike n1=401 n2=2 n3=2 d1=0.01 o1=-2 | "$GB"pickdisp recs="$WORK/pd_recs.rsf" fmin=1 fmax=6 vmin=500 vmax=2000 > /dev/null 2>&1; echo $?)"
check "pickdisp refuses a volume whose masters are not every station" "1" \
    "$("$GB"spike n1=401 n2=3 n3=2 d1=0.01 o1=-2 | "$GB"pickdisp recs="$WORK/pd_recs.rsf" ref="$WORK/pd_ref.rsf" fmin=1 fmax=6 vmin=500 vmax=2000 > /dev/null 2>&1; echo $?)"
# a named horizontal block takes the J0 - J2 kernel (ADR 0072)
check "pickdisp refuses RR read with the vertical kernel" \
    "pickdisp: block RR reads with kernel=dj1, not kernel=j0" \
    "$("$GB"spike n1=401 n2=2 n3=2 n4=2 d1=0.01 o1=-2 | "$GB"put xcorr_blocks=ZZ,RR | "$GB"pickdisp recs="$WORK/pd_recs.rsf" ref="$WORK/pd_ref.rsf" fmin=1 fmax=6 vmin=500 vmax=2000 block=RR out="$WORK/pd_curves.rsf" 2>&1 >/dev/null)"
else
    printf 'tools_smoke: skipping 5 pickdisp checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 5))
fi

# ---- raytomo -------------------------------------------------------
# one pair a kilometre apart at 1000 m/s across two cells: both cells
# come out at the reference, and the grid must be said.
if [ -n "$PYNP" ]; then
"$GB"spike n1=6 n2=1 nsp=2 k1=2,5 mag=1,1000 > "$WORK/rt_pairs.rsf"
check "raytomo puts one pair's velocity in both cells it crosses" \
    "   0:          1000         1000" \
    "$("$GB"spike n1=1 n2=1 mag=1000 d1=1 o1=1 | "$GB"raytomo pairs="$WORK/rt_pairs.rsf" nx=2 ny=1 dx=500 dy=100 ox=0 oy=-50 minrays=1 out="$WORK/rt_map.rsf" 2>/dev/null && "$GB"disfil "$WORK/rt_map.rsf")"
check "raytomo refuses a missing grid" "1" \
    "$("$GB"spike n1=1 n2=1 mag=1000 | "$GB"raytomo pairs="$WORK/rt_pairs.rsf" out="$WORK/rt_map.rsf" > /dev/null 2>&1; echo $?)"
check "raytomo refuses a station outside the grid" "1" \
    "$("$GB"spike n1=1 n2=1 mag=1000 | "$GB"raytomo pairs="$WORK/rt_pairs.rsf" nx=1 ny=1 dx=500 dy=100 ox=0 oy=-50 out="$WORK/rt_map.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 3 raytomo checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 3))
fi
# ---- pairasym, srclocate, backproject ------------------------------
# an arrival at +1 s on the one pair of two stations a kilometre apart
# has its peak lag at 1 s and an apparent velocity of 1000 m/s; two
# pairs heard from station 0 at -1 s, 1 km apart, put the source at
# station 0 at 1000 m/s with no residual, and their arrivals stack
# there (docs/specs/source-location-v1.md).
if [ -n "$PYNP" ]; then
"$GB"spike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=1000 > "$WORK/pa_recs.rsf"
check "pairasym finds the peak lag and the apparent velocity" \
    "   0:             1         1000" \
    "$("$GB"spike n1=1001 n2=2 n3=2 nsp=1 k1=601 k2=2 k3=1 d1=0.01 o1=-5 | "$GB"pairasym recs="$WORK/pa_recs.rsf" flo=0.5 fhi=4 vlo=500 vhi=2000 guard=1 out="$WORK/pa_tab.rsf" 2>/dev/null && "$GB"window f1=4 n1=2 < "$WORK/pa_tab.rsf" | "$GB"disfil)"
check "pairasym refuses a missing band" "1" \
    "$("$GB"spike n1=1001 n2=2 n3=2 d1=0.01 o1=-5 | "$GB"pairasym recs="$WORK/pa_recs.rsf" vlo=500 vhi=2000 out="$WORK/pa_tab.rsf" > /dev/null 2>&1; echo $?)"
"$GB"spike n1=2 n2=3 nsp=2 k1=1,2 k2=2,3 mag=1000 > "$WORK/sl_recs.rsf"
"$GB"spike n1=9 n2=2 nsp=14 k1=2,3,4,5,6,7,9,2,3,4,5,6,7,9 k2=1,1,1,1,1,1,1,2,2,2,2,2,2,2 mag=1,1000,-1,-1,1000,10,1,2,1000,-1,-1,1000,10,1 > "$WORK/sl_tab.rsf"
check "srclocate puts the source at station 0, 1000 m/s, no residual" \
    "   0:             0            0         1000            1            0" \
    "$("$GB"srclocate recs="$WORK/sl_recs.rsf" dx=500 margin=500 vmin=500 vmax=1500 nv=3 bestout="$WORK/sl_best.rsf" "$WORK/sl_tab.rsf" "$WORK/sl_cost.rsf" 2>/dev/null && "$GB"window n1=5 < "$WORK/sl_best.rsf" | "$GB"disfil)"
check "backproject peaks at station 0 for 1000 m/s" \
    "   0:          1000            1            0            0" \
    "$("$GB"spike n1=1001 n2=3 n3=3 nsp=2 k1=401,401 k2=2,3 k3=1,1 d1=0.01 o1=-5 | "$GB"backproject recs="$WORK/sl_recs.rsf" flo=0.5 fhi=4 vlo=500 guard=1 vels=1000 dx=500 margin=500 peakout="$WORK/bp_peaks.rsf" out="$WORK/bp_maps.rsf" 2>/dev/null && "$GB"window n1=4 < "$WORK/bp_peaks.rsf" | "$GB"disfil)"
check "backproject refuses missing velocities" "1" \
    "$("$GB"spike n1=1001 n2=3 n3=3 d1=0.01 o1=-5 | "$GB"backproject recs="$WORK/sl_recs.rsf" flo=0.5 fhi=4 vlo=500 dx=500 out="$WORK/bp_maps.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 5 source-location checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 5))
fi

# ---- ttfield, hypoloc, ddreloc -------------------------------------
# a station at the surface of 1000 m/s is one second from the node a
# kilometre below it; five stations put an event planted 500 m down
# back on its node from a start 170 m off, and two events started 30 m
# off in opposite directions come back to their depths
# (docs/specs/earthquake-location-v1.md).
"$GB"math n1=11 n2=11 n3=11 d1=100 d2=100 d3=100 result=1000 > "$WORK/eq_vel.rsf"
"$GB"spike n1=3 n2=5 nsp=7 k1=1,2,1,2,1,2,2 k2=2,3,4,4,5,5,1 mag=1000,1000,1000,1000,500,500,0 > "$WORK/eq_sta.rsf"
check "ttfield gives one second to the node a kilometre below the station" \
    "   0:             1" \
    "$("$GB"ttfield stations="$WORK/eq_sta.rsf" "$WORK/eq_vel.rsf" "$WORK/eq_tt.rsf" 2>/dev/null && "$GB"window f1=10 n1=1 f2=5 n2=1 f3=5 n3=1 f4=4 n4=1 < "$WORK/eq_tt.rsf" | "$GB"disfil)"
check "ttfield refuses a missing stations=" "1" \
    "$("$GB"ttfield "$WORK/eq_vel.rsf" "$WORK/eq_x.rsf" > /dev/null 2>&1; echo $?)"
if [ -n "$PYNP" ]; then
"$GB"spike n1=5 n2=5 nsp=14 k1=2,2,2,2,4,4,4,4,4,5,5,5,5,5 k2=2,3,4,5,1,2,3,4,5,1,2,3,4,5 mag=1,2,3,4,0.8660254,0.8660254,0.8660254,0.8660254,0.5,0.05,0.05,0.05,0.05,0.05 > "$WORK/eq_picks.rsf"
"$GB"spike n1=3 n2=1 nsp=3 k1=1,2,3 mag=400,600,400 > "$WORK/eq_start.rsf"
check "hypoloc puts the planted event back on its node" \
    "   0:           500          500          500" \
    "$("$GB"hypoloc ttp="$WORK/eq_tt.rsf" ground="$WORK/eq_vel.rsf" hypo="$WORK/eq_start.rsf" "$WORK/eq_picks.rsf" "$WORK/eq_abs.rsf" 2>/dev/null && "$GB"window n1=3 < "$WORK/eq_abs.rsf" | "$GB"math result="floor(input+0.5)" | "$GB"disfil)"
check "hypoloc refuses a missing ttp=" "1" \
    "$("$GB"hypoloc ground="$WORK/eq_vel.rsf" hypo="$WORK/eq_start.rsf" "$WORK/eq_picks.rsf" "$WORK/eq_x.rsf" > /dev/null 2>&1; echo $?)"
"$GB"spike n1=5 n2=10 nsp=33 k1=2,2,2,2,4,4,4,4,4,5,5,5,5,5,1,1,1,1,1,2,2,2,2,4,4,4,4,4,5,5,5,5,5 k2=2,3,4,5,1,2,3,4,5,1,2,3,4,5,6,7,8,9,10,7,8,9,10,6,7,8,9,10,6,7,8,9,10 mag=1,2,3,4,0.8660254,0.8660254,0.8660254,0.8660254,0.5,0.05,0.05,0.05,0.05,0.05,1,1,1,1,1,1,2,3,4,0.8124038,0.8124038,0.8124038,0.8124038,0.4,0.05,0.05,0.05,0.05,0.05 > "$WORK/eq_ddpicks.rsf"
"$GB"spike n1=4 n2=2 nsp=6 k1=1,2,3,1,2,3 k2=1,1,1,2,2,2 mag=500,500,530,500,500,370 > "$WORK/eq_ddstart.rsf"
check "ddreloc brings two events back to their depths" \
    "   0:           500          400" \
    "$("$GB"ddreloc ttp="$WORK/eq_tt.rsf" ground="$WORK/eq_vel.rsf" hypo="$WORK/eq_ddstart.rsf" minlnk=5 mindt=1 "$WORK/eq_ddpicks.rsf" "$WORK/eq_dd.rsf" 2>/dev/null && "$GB"window n1=1 f1=2 < "$WORK/eq_dd.rsf" | "$GB"math result="floor(input+0.5)" | "$GB"disfil)"
else
    printf 'tools_smoke: skipping 3 location checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 3))
fi
# the stations run as many at once as mem= allows. four stations on a
# 3 by 3 by 3 cube hold 675 bytes a thread, so 2048 GB holds 3.3e9
# threads, past an int: the quotient was cast to int first, wrapped,
# and ran one thread (issue #218). four threads asked for, 2048 GB
# runs as many as 1 GB; a build without openmp runs one at each.
"$GB"math n1=3 n2=3 n3=3 d1=100 d2=100 d3=100 result=1000 > "$WORK/eq_vel3.rsf"
"$GB"math n1=3 n2=4 result=100 > "$WORK/eq_sta4.rsf"
ttthreads() {
    OMP_NUM_THREADS=4 "$GB"ttfield stations="$WORK/eq_sta4.rsf" r0=1 mem="$1" \
        "$WORK/eq_vel3.rsf" "$WORK/eq_tt3.rsf" 2>&1 > /dev/null |
        sed -n 's/^ttfield: .* on \([0-9][0-9]*\) threads*.*$/\1/p'
}
ttn1=$(ttthreads 1)
case $ttn1 in ''|*[!0-9]*|0*) ttok="no count: '$ttn1'" ;; *) ttok=yes ;; esac
check "ttfield at mem=1 says how many threads it ran" "yes" "$ttok"
check "ttfield runs as many threads at mem=2048 as at mem=1" \
    "$ttn1" "$(ttthreads 2048)"
# ---- noisesrc, velbody, elevslice, recovery --------------------------
# the local source is the last row, group 0; a cell at the centre of a
# uniform 1000 m/s field scaled by 0.85 reads 850; two 100 m layers
# under a surface at 50 m put -100 m in the second; a field against
# itself recovers its own anomaly, ratio 1
# (docs/specs/noise-synthetics-v1.md).
if [ -n "$PYNP" ]; then
check "noisesrc writes the local source last, group 0" \
    "   0:           100          500            0" \
    "$("$GB"noisesrc x0=0 y0=0 r1=0 r2=1000 nsrc=2 xloc=100 yloc=500 out="$WORK/ns_src.rsf" 2>/dev/null && "$GB"window f2=2 < "$WORK/ns_src.rsf" | "$GB"disfil)"
"$GB"math n1=3 n2=3 d1=100 d2=100 o1=-100 o2=-100 result=1000 > "$WORK/vb_v.rsf"
check "velbody scales the centre cell to 850" \
    "   0:          1000         1000         1000         1000          850" \
    "$("$GB"velbody op=scale x0=0 y0=0 rad=50 fac=0.85 "$WORK/vb_v.rsf" "$WORK/vb_w.rsf" 2>/dev/null && "$GB"disfil < "$WORK/vb_w.rsf" | head -1)"
"$GB"spike n1=1 n2=1 n3=3 nsp=3 k3=1,2,3 mag=1000,2000,3000 > "$WORK/es_v.rsf"
"$GB"spike n1=1 n2=1 n3=3 nsp=3 k3=1,2,3 mag=100 > "$WORK/es_th.rsf"
"$GB"spike n1=1 n2=1 nsp=1 k1=1 mag=50 > "$WORK/es_zs.rsf"
check "elevslice reads the layer at each elevation" \
    "   0:          1000         2000         3000" \
    "$("$GB"elevslice th="$WORK/es_th.rsf" zs="$WORK/es_zs.rsf" at=0,-100,-200 "$WORK/es_v.rsf" "$WORK/es_s.rsf" 2>/dev/null && "$GB"disfil < "$WORK/es_s.rsf")"
check "recovery refuses a missing reference" "1" \
    "$("$GB"recovery xz=0 yz=0 rz=50 xr=0 yr=0 r1=100 r2=300 "$WORK/vb_v.rsf" "$WORK/rc_t.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 4 noise-synthetics checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 4))
fi

# ---- ftan -----------------------------------------------------------
# a zero-phase pulse one second out on the one pair of two stations a
# kilometre apart has group and phase velocity 1000 m/s with phi0=0 and
# a reference within a quarter cycle; the pulse at -1 s gives the same
# velocities and an asymmetry of -1 (docs/specs/ftan-eikonal-v1.md).
"$GB"spike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=1000 > "$WORK/ft_recs.rsf"
"$GB"spike n1=2 n2=2 nsp=4 k1=1,2,1,2 k2=1,1,2,2 mag=1,1000,8,1000 > "$WORK/ft_ref.rsf"
check "ftan measures group and phase velocity 1000 m/s" \
    "   0:          1000         1000         1000         1000" \
    "$("$GB"spike n1=2001 n2=2 n3=2 nsp=1 k1=1101 k2=2 k3=1 d1=0.01 o1=-10 | "$GB"bandpass fhi=8 | "$GB"ftan recs="$WORK/ft_recs.rsf" ref="$WORK/ft_ref.rsf" fmin=1 fmax=4 nf=4 vmin=500 vmax=2000 phi0=0 phaseout="$WORK/ft_phase.rsf" out="$WORK/ft_group.rsf" 2>/dev/null && "$GB"disfil "$WORK/ft_phase.rsf")"
check "ftan reads a pulse on the negative lags with an asymmetry of -1" \
    "   0:          1000         1000         1000         1000 -1" \
    "$("$GB"spike n1=2001 n2=2 n3=2 nsp=1 k1=901 k2=2 k3=1 d1=0.01 o1=-10 | "$GB"bandpass fhi=8 | "$GB"ftan recs="$WORK/ft_recs.rsf" ref="$WORK/ft_ref.rsf" fmin=1 fmax=4 nf=4 vmin=500 vmax=2000 phi0=0 asymout="$WORK/ft_asym.rsf" out="$WORK/ft_group.rsf" 2>/dev/null && printf '%s %s\n' "$("$GB"disfil "$WORK/ft_group.rsf")" "$("$GB"window n1=1 < "$WORK/ft_asym.rsf" | "$GB"disfil | awk '{print $2}')")"
check "ftan refuses a missing band" "1" \
    "$("$GB"spike n1=2001 n2=2 n3=2 d1=0.01 o1=-10 | "$GB"ftan recs="$WORK/ft_recs.rsf" vmin=500 vmax=2000 out="$WORK/ft_group.rsf" > /dev/null 2>&1; echo $?)"
check "ftan refuses a missing reference" "ftan: ref= must be given" \
    "$("$GB"spike n1=2001 n2=2 n3=2 d1=0.01 o1=-10 | "$GB"ftan recs="$WORK/ft_recs.rsf" fmin=1 fmax=4 vmin=500 vmax=2000 out="$WORK/ft_group.rsf" 2>&1 > /dev/null)"
check "ftan takes the ratio's noise after the window alone under noise=after" \
    "   0:          1000         1000         1000         1000" \
    "$("$GB"spike n1=2001 n2=2 n3=2 nsp=1 k1=1101 k2=2 k3=1 d1=0.01 o1=-10 | "$GB"bandpass fhi=8 | "$GB"ftan recs="$WORK/ft_recs.rsf" ref="$WORK/ft_ref.rsf" fmin=1 fmax=4 nf=4 vmin=500 vmax=2000 phi0=0 noise=after phaseout="$WORK/ft_phase.rsf" out="$WORK/ft_group.rsf" 2>/dev/null && "$GB"disfil "$WORK/ft_phase.rsf")"

# ---- eikonal --------------------------------------------------------
# a volume of zeros holds no trace: no pick, and a map of zeros on the
# grid asked for, its cell centres on axes 1 and 2.
"$GB"spike n1=2 n2=3 nsp=2 k1=1,2 k2=2,3 mag=1000 > "$WORK/ek_recs.rsf"
check "eikonal maps nothing from a volume of zeros" \
    "   0:             0            0            0            0" \
    "$("$GB"spike n1=401 n2=3 n3=3 d1=0.01 o1=-2 mag=0 | "$GB"eikonal recs="$WORK/ek_recs.rsf" ref="$WORK/ft_ref.rsf" fmin=2 fmax=2 nf=1 vmin=500 vmax=2000 nx=2 ny=2 dx=1000 dy=1000 ox=-500 oy=-500 out="$WORK/ek_map.rsf" 2>/dev/null && "$GB"disfil "$WORK/ek_map.rsf")"
check "eikonal refuses a missing grid" "1" \
    "$("$GB"spike n1=401 n2=3 n3=3 d1=0.01 o1=-2 | "$GB"eikonal recs="$WORK/ek_recs.rsf" ref="$WORK/ft_ref.rsf" fmin=2 fmax=2 vmin=500 vmax=2000 out="$WORK/ek_map.rsf" > /dev/null 2>&1; echo $?)"
check "eikonal refuses a missing reference" "eikonal: ref= must be given" \
    "$("$GB"spike n1=401 n2=3 n3=3 d1=0.01 o1=-2 | "$GB"eikonal recs="$WORK/ek_recs.rsf" fmin=2 fmax=2 vmin=500 vmax=2000 nx=2 ny=2 out="$WORK/ek_map.rsf" 2>&1 > /dev/null)"

# ---- pickheatmap ----------------------------------------------------
# dots of zeros hold no candidate: no pick, zeros at the frequencies
# asked for, for the one pair a kilometre long; and the pair table is
# required (docs/specs/crossing-heatmap-v1.md).
"$GB"spike n1=6 n2=1 nsp=2 k1=2,5 mag=1,1000 > "$WORK/hm_pairs.rsf"
"$GB"spike n1=1 n2=1 mag=1000 d1=1 o1=1 > "$WORK/hm_ref.rsf"
check "pickheatmap picks nothing from dots of zeros" \
    "   0:             0            0            0            0" \
    "$("$GB"spike n1=4 n2=3 n3=1 mag=0 | "$GB"dd type=complex | "$GB"pickheatmap pairs="$WORK/hm_pairs.rsf" ref="$WORK/hm_ref.rsf" fmin=1 fmax=2 nf=4 out="$WORK/hm_picks.rsf" 2>/dev/null && "$GB"disfil "$WORK/hm_picks.rsf")"
check "pickheatmap refuses a missing pair table" "1" \
    "$("$GB"spike n1=4 n2=3 n3=1 mag=0 | "$GB"dd type=complex | "$GB"pickheatmap ref="$WORK/hm_ref.rsf" fmin=1 fmax=2 out="$WORK/hm_picks.rsf" > /dev/null 2>&1; echo $?)"

# ---- zerocross ------------------------------------------------------
# a volume of zeros has no crossing, and the stations are required
# (docs/specs/crossing-heatmap-v1.md sect. 9).
"$GB"spike n1=2 n2=2 nsp=1 k1=1 k2=2 mag=1000 > "$WORK/zc_recs.rsf"
check "zerocross finds no crossing in a volume of zeros" \
    "zerocross: 1 pair(s), 0 crossings, 0 kept (no ratio gate)" \
    "$("$GB"spike n1=41 n2=2 n3=2 o1=-2 d1=0.1 mag=0 | "$GB"zerocross recs="$WORK/zc_recs.rsf" smin=0 out="$WORK/zc_dots.rsf" 2>&1 >/dev/null | grep -v note)"
check "zerocross refuses a volume without its stations" "1" \
    "$("$GB"spike n1=41 n2=2 n3=2 o1=-2 d1=0.1 | "$GB"zerocross out="$WORK/zc_dots.rsf" > /dev/null 2>&1; echo $?)"
# two stations 100 km apart on a 10 s causal trace: the ratio window
# starts past the trace, where the tool read past its buffers (issue
# #655, which the sanitizer build catches); it holds no peak now
"$GB"spike n1=2 n2=2 k1=1 k2=2 mag=100000 pack=y > "$WORK/zc_far.rsf"
check "zerocross keeps no crossing whose ratio window lies past the trace" \
    "zerocross: 1 pair(s), 13 crossings, 0 kept, the rest below smin=" \
    "$("$GB"spike n1=401 n2=2 n3=2 o1=-10 d1=0.05 pack=y | "$GB"noise seed=1 pack=y | "$GB"zerocross recs="$WORK/zc_far.rsf" fmin=0.5 fmax=2 out="$WORK/zc_dots.rsf" 2>&1 >/dev/null | grep -v note)"

# a straight ray is a thin one too, and the description says where
# that fails, as tomography-v1.md D1 ordered; the registry answers
# without python.
check "raytomo's description states the Fresnel-zone limit of straight rays" "1" \
    "$("$GB"raytomo --describe | grep -c 'the Fresnel zone, about sqrt(lambda r / 2)')"

# ---- rayleigh ------------------------------------------------------
# a uniform half space with Vp/Vs sqrt(3): the Rayleigh velocity is
# 0.919402 Vs at any frequency (by hand: the root of the Rayleigh
# function, (2 - x)^2 = 4 sqrt(1 - x/3) sqrt(1 - x), x = 2 - 2/sqrt(3)).
if [ -n "$PYNP" ]; then
check "rayleigh gives a Poisson half space 0.9194 of its Vs" \
    "   0:     1838.8033" \
    "$("$GB"spike n1=3 n2=1 nsp=3 k1=1,2,3 mag=1000,3464.1016,2000 | "$GB"rayleigh fmin=1 fmax=1 nf=1 out="$WORK/ray_c.rsf" && "$GB"disfil "$WORK/ray_c.rsf")"
check "rayleigh refuses Vp at or below 2/sqrt(3) Vs" "1" \
    "$("$GB"spike n1=3 n2=1 nsp=3 k1=1,2,3 mag=1000,2000,2000 | "$GB"rayleigh fmin=1 fmax=1 nf=1 out="$WORK/ray_c.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 2 rayleigh checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 2))
fi

# ---- jointvs -------------------------------------------------------
# two array phase velocities and one column of three layers, one rung:
# the header names the weight used, and a start column is required.
if [ -n "$PYNP" ]; then
"$GB"spike n1=7 n2=2 nsp=8 k1=1,2,3,6,1,2,3,6 k2=1,1,1,1,2,2,2,2 mag=0.5,2600,0.05,-1,1,2100,0.05,-1 > "$WORK/jv_t.rsf"
"$GB"spike n1=3 nsp=3 k1=1,2,3 mag=1500,2200,2800 > "$WORK/jv_s.rsf"
check "jointvs inverts one column and names its weights" 'jointvs_beta_ver="1"' \
    "$("$GB"jointvs start="$WORK/jv_s.rsf" hang=fixed th=600,600 ndeep=0 betas=1 niter=2 nprobe=0 quiet=y "$WORK/jv_t.rsf" "$WORK/jv_vs.rsf" 2>/dev/null && grep jointvs_beta_ver "$WORK/jv_vs.rsf")"
check "jointvs refuses a table without a start column" "1" \
    "$("$GB"jointvs "$WORK/jv_t.rsf" "$WORK/jv_vs.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 2 jointvs checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 2))
fi

# ---- datavec -------------------------------------------------------
# one station on a two-cell grid, one band of eikonal phase: one row,
# and the eikonal maps are required.
if [ -n "$PYNP" ]; then
"$GB"spike n1=2 n2=1 n3=1 d1=100 o1=50 d2=100 o2=50 d3=1 o3=0.5 mag=1000 > "$WORK/dv_e.rsf"
"$GB"spike n1=2 n2=1 n3=1 d1=100 o1=50 d2=100 o2=50 d3=1 o3=0.5 mag=0.1 > "$WORK/dv_s.rsf"
"$GB"spike n1=2 n2=1 n3=1 d1=100 o1=50 d2=100 o2=50 d3=1 o3=0.5 mag=20 > "$WORK/dv_n.rsf"
"$GB"spike n1=3 nsp=3 k1=1,2,3 mag=120,40,1000 > "$WORK/dv_r.rsf"
check "datavec writes one eikonal row for one station" 'datavec_rows="1"' \
    "$("$GB"datavec eik="$WORK/dv_e.rsf" eikscat="$WORK/dv_s.rsf" eikhits="$WORK/dv_n.rsf" recs="$WORK/dv_r.rsf" "$WORK/dv_t.rsf" 2>/dev/null && grep datavec_rows "$WORK/dv_t.rsf")"
check "datavec refuses a call without eik=" "1" \
    "$("$GB"datavec recs="$WORK/dv_r.rsf" "$WORK/dv_t.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 2 datavec checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 2))
fi

# ---- refrhead ------------------------------------------------------
# a head wave at 4430 m/s with an intercept of 1 s: the slant stack's
# phase velocity lands one 10 m/s step from it, and a window is required.
if [ -n "$PYNP" ]; then
check "refrhead measures a head wave's phase velocity" "   0:          4440" \
    "$("$GB"math n1=501 n2=161 d1=0.02 o1=-5 d2=50 result='exp(-((x1-x2/4430-1)*1.86)^2)*cos(2*pi*1.55*(x1-x2/4430-1))' | "$GB"refrhead vwin=3000,8000 band=1.2,1.9 roff=3000,8000 tmin=1 nboot=20 nbootc=5 out="$WORK/rh.rsf" 2>/dev/null && "$GB"window n1=1 < "$WORK/rh.rsf" | "$GB"disfil)"
check "refrhead refuses a gather without a velocity window" "1" \
    "$("$GB"math n1=501 n2=161 d1=0.02 o1=-5 d2=50 result='x1' | "$GB"refrhead band=1.2,1.9 roff=3000,8000 out="$WORK/rh.rsf" > /dev/null 2>&1; echo $?)"
else
    printf 'tools_smoke: skipping 2 refrhead checks (python3 with numpy not found)\n' >&3
    skips=$((skips + 2))
fi

# ---- stalta and pickphase -----------------------------------------
# four traces that step from 1 to 10 at 5 s, sampled every 0.25 s: with
# sta=0.5 and lta=2.5 (2 and 10 samples) the step's first sample has
# S = 1 + 99/2 and L = 1 + 99/10, a ratio of 50.5/10.9 = 4.633 over
# on=4, so every trace triggers at 5 s; the ratio falls below off=1.5
# ten samples on, at 7.5 s. the AIC of the window 4 samples before to
# 3 after splits it at the step, where both parts have no variance.
"$GB"math n1=40 d1=0.25 n2=4 result="1+9*floor(x1/5)" > "$WORK/pk_step.rsf"
check "stalta finds the step on four traces, one event from 5 to 7.5 s" \
    "   0:             5          7.5            4" \
    "$("$GB"stalta sta=0.5 lta=2.5 coin=4 win=0 trigout="$WORK/pk_trig.rsf" "$WORK/pk_step.rsf" "$WORK/pk_ev.rsf" 2>/dev/null && "$GB"disfil < "$WORK/pk_ev.rsf")"
check "stalta's ratio at the step is 50.5/10.9" "   0:     4.6330276" \
    "$("$GB"stalta sta=0.5 lta=2.5 coin=4 win=0 ratioout="$WORK/pk_ratio.rsf" "$WORK/pk_step.rsf" "$WORK/pk_ev.rsf" 2>/dev/null && "$GB"window n1=1 f1=20 n2=1 < "$WORK/pk_ratio.rsf" | "$GB"disfil)"
check "stalta refuses off= above on=" "1" \
    "$("$GB"stalta on=2 off=3 "$WORK/pk_step.rsf" "$WORK/pk_ev.rsf" > /dev/null 2>&1; echo $?)"
check "pickphase picks the step at the event's start on every trace" \
    "   0:             0            0            0            0" \
    "$("$GB"pickphase trig="$WORK/pk_trig.rsf" after=0.75 "$WORK/pk_step.rsf" "$WORK/pk_picks.rsf" 2>/dev/null && "$GB"window n1=1 f1=3 < "$WORK/pk_picks.rsf" | "$GB"disfil)"
check "pickphase refuses a run without trig=" "1" \
    "$("$GB"pickphase "$WORK/pk_step.rsf" "$WORK/pk_picks.rsf" > /dev/null 2>&1; echo $?)"

# ---- firstmotion --------------------------------------------------
## the step's picks at 5 s, read on the step with a swing of 1 added
## (cos 4 pi x1): before=1 takes the four samples ahead of each, 2, 0, 2
## and 0, a level of 1 and a noise of rms 1 about it, and after=0.5 the
## two from it, the first of which is 11, ten times the noise above the
## level. so each of the four traces moves up with up=1, and the event
## is a blast at nmin=4 (up 4, frac 1); with up=-1 each moves down, and
## it is not (down 4, frac 0).
"$GB"pickphase trig="$WORK/pk_trig.rsf" after=0.75 eventsout="$WORK/fm_ev.rsf" "$WORK/pk_step.rsf" "$WORK/fm_picks.rsf" 2>/dev/null
"$GB"math n1=40 d1=0.25 n2=4 result="1+9*floor(x1/5)+cos(4*pi*x1)" > "$WORK/fm_step.rsf"
check "firstmotion labels the step a blast with up=1 at nmin=4: up 4, down 0, frac 1" \
    "   0:             0            5            1            4            0            1" \
    "$("$GB"firstmotion up=1 nmin=4 before=1 after=0.5 picks="$WORK/fm_picks.rsf" events="$WORK/fm_ev.rsf" polout="$WORK/fm_pol.rsf" "$WORK/fm_step.rsf" "$WORK/fm_lab.rsf" 2>/dev/null && "$GB"disfil number=6 < "$WORK/fm_lab.rsf")"
check "firstmotion's ratio on each trace is the step over the noise, 10 over 1" \
    "   0:            10           10           10           10" \
    "$("$GB"window n1=1 f1=3 < "$WORK/fm_pol.rsf" | "$GB"disfil)"
check "firstmotion with up=-1 reads the step downward: not a blast, down 4, frac 0" \
    "   0:             0            5            0            0            4            0" \
    "$("$GB"firstmotion up=-1 nmin=4 before=1 after=0.5 picks="$WORK/fm_picks.rsf" events="$WORK/fm_ev.rsf" "$WORK/fm_step.rsf" "$WORK/fm_lab.rsf" 2>/dev/null && "$GB"disfil number=6 < "$WORK/fm_lab.rsf")"
check "firstmotion refuses a run without up=, in a line that names the manual's section" "1 1" \
    "$("$GB"firstmotion picks="$WORK/fm_picks.rsf" events="$WORK/fm_ev.rsf" "$WORK/pk_step.rsf" "$WORK/fm_lab.rsf" > /dev/null 2> "$WORK/fm.err"; echo $?) $(grep -c '"Which sign is up" in the manual' "$WORK/fm.err")"

if [ "$skips" -gt 0 ]; then
    printf 'tools_smoke: %d checks, %d failed, %d skipped (no python3 or no numpy, or run as root)\n' \
        "$checks" "$fail" "$skips" >&3
else
    printf 'tools_smoke: %d checks, %d failed\n' "$checks" "$fail" >&3
fi
[ "$fail" -eq 0 ]
