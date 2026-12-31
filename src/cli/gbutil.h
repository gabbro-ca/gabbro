/* the small operations every tool shares.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#ifndef GBUTIL_H
#define GBUTIL_H

#include "gb/file.h"
#include "gbcli.h"

/* copy the shape, the format, and every free key from one handle to
 * another, each written as the input read it, bare or quoted
 * (gb_put_carried, issue #708). the keys that describe where the
 * binary lives are left alone, because the destination owns its own
 * answer to that. */
int gb_copy_meta(const gb_file *in, gb_file *out, gb_error *err);

/* 1 for a key the file's own shape and storage own (n<i>, d<i>, o<i>,
 * label<i>, unit<i>, in, esize, data_format), which the copies above
 * leave to the destination; every other key is free metadata. */
int gb_is_own_key(const char *k);

/* copy the shape and the free keys but not the format, for a tool that
 * is deliberately changing the element type. */
int gb_copy_meta_except_format(const gb_file *in, gb_file *out, gb_error *err);

/* as gb_copy_meta_except_format, but a free key that starts with
 * prefix is left behind: for a tool undoing another's work, whose
 * bookkeeping keys would otherwise ride along forever, since a
 * header key cannot be deleted once copied. */
int gb_copy_meta_skip(const gb_file *in, gb_file *out, const char *prefix,
                      gb_error *err);

/* gb_copy_meta for a tool that moves axes (skip as in
 * gb_copy_meta_skip, or null): the free keys docs/specs/rsf-v1.md
 * binds to an axis by its number follow their axis. to[i - 1] is the
 * output axis of input axis i, for i in 1..nto, or 0 when the axis is
 * gone. epoch<i> and coord<i> are renamed to their new axis,
 * coord_<name>_axis takes the new number as its value, a key on a
 * gone axis is left behind (coord_<name> with its axis key), and a
 * key on an axis past nto stays where it is. the shape is copied
 * unmoved: the caller sets the axes it moves (issue #367). */
int gb_copy_meta_moved(const gb_file *in, gb_file *out, const int *to,
                       int nto, const char *skip, gb_error *err);

/* k for the name of row k of a header table, key<k> with digits and
 * no leading zero (docs/specs/segy-v1.md); 0 for any other key,
 * keyword= included. */
int gb_row_key(const char *key);

/* 1 when the header names a row of axis 1 by key<k>, else 0. */
int gb_has_row_names(const gb_file *f);

/* the output row of axis 1, 1-based, that row k of input i becomes
 * in a tool that moves rows, or 0 when it is gone. */
typedef int (*gb_row_map)(int i, int k, const void *ctx);

/* gb_copy_meta from in[0] for a tool that moves the rows of axis 1
 * (issue #483): the row names follow their rows, the name of row k of
 * in[i] going to output row map(i, k, ctx), written key1, key2, ...
 * in the order of the output rows, so a row no named row moves to is
 * unnamed; a free key that only starts with "key" (keyword=) comes
 * after the others, as window and transp write it. when no input
 * names a row, the copy is gb_copy_meta's exactly. */
int gb_copy_meta_rows(gb_file *const *in, int nin, gb_file *out,
                      gb_row_map map, const void *ctx, gb_error *err);

/* 1 when map would give two output rows one name, with *name that
 * name; 0 when the names stay unique; -1 when memory ran out. rows
 * are picked by name, so a name must not repeat: a tool that would
 * repeat one drops the names instead (issue #483). */
int gb_row_names_repeat(gb_file *const *in, int nin, gb_row_map map,
                        const void *ctx, const char **name);

/* turn a linear element index into 1-based per-axis indices. */
void gb_unravel(const gb_file *f, int64_t pos, int *idx, int nd);

/* for the tools that take the offset of a trace from o2 and d2: when
 * axis 2 of f is labeled as the trace number a SEG-Y or SU read
 * leaves there (label2="Trace" and no unit2, what convert writes),
 * say so in one line on stderr, in prog's name, with the put that
 * sets offsets on the axis; else say nothing. the caller runs on the
 * file as it is either way (issue #284). */
void gbcli_warn_trace_axis(const gb_file *f, const char *prog);

/* the offset of each of the n traces of a gather from x=, the file
 * named by path, for the tools that otherwise take it from o2 and d2
 * (issue #285): a float or double file of exactly n values, any
 * shape, read as doubles into x (a float widens exactly), and its
 * unit1 copied into unit, of nunit bytes ("" when it has none), when
 * unit is not null. a
 * file that does not open, holds another type, holds other than n
 * values, or holds a nan or inf is refused in one line on stderr in
 * prog's name, and 1 is returned; else 0. */
int gbcli_read_offsets(const char *prog, const char *path, int n,
                       double *x, char *unit, size_t nunit);

/* an epoch<i> value, YYYY-MM-DDTHH:MM:SS[.fffffffff]Z (rsf-v1.md), as
 * the whole seconds from 1970 in *sec and the nanoseconds past them in
 * *nsec, so a time before 1970 has a negative *sec: 0, or -1 when v is
 * not of that form, a fraction of more than nine digits among them. */
int gb_parse_epoch(const char *v, long long *sec, long *nsec);

/* 1 when two epoch<i> values name one instant, so .12 and .120 are
 * one, else 0; where either is not of the form, 1 when the two texts
 * are the same. for the tools that hold a table to its record by its
 * record_epoch1 (docs/specs/phase-picking-v1.md sect. 2). */
int gb_same_epoch(const char *a, const char *b);

/* the first index at which two comma lists of ids differ, a record's
 * mseed_ids and a table's record_mseed_ids, with the id of each there
 * in ia and ib, of len bytes each, an empty one past the end of its
 * list; -1 when they agree. a null list holds no id. */
int gb_ids_differ(const char *a, const char *b, char *ia, char *ib,
                  size_t len);

/* float to int, the same on every architecture: the fraction is
 * dropped toward zero, a value past the type's range saturates at its
 * limit, and NaN is 0. a plain cast leaves the last two undefined,
 * and x86-64 and arm64 answer them differently, so a golden or a
 * content-addressed key could not be trusted across the two. */
int32_t gb_sat_int32(double v);
int16_t gb_sat_int16(double v);
uint8_t gb_sat_uchar(double v);

/* window sums from the window's own terms alone, for the tools that
 * box a line (agc, velan): the line is cut into blocks of w samples,
 * head[i] sums x from the start of i's block to i and tail[i] from i
 * to the block's end, the line's end closing the last block. a window
 * of at most w samples is then the tail of one block and the head of
 * the next, or inside one block a head from its start or a tail to
 * the line's end, so a nan or a loud stretch reaches only the windows
 * that hold it, as a difference of prefix sums over the whole line
 * did not (issues #617 and #622). */
void gb_block_sums(const double *x, int64_t n, int64_t w, double *head,
                   double *tail);

/* the sum over [lo, hi], hi - lo < w, from gb_block_sums' two series. */
static inline double gb_win_sum(const double *head, const double *tail,
                                int64_t lo, int64_t hi, int64_t w)
{
    if (lo / w != hi / w) return tail[lo] + head[hi];
    return lo % w == 0 ? head[hi] : tail[lo];
}

/* the bytes a tool may hold at once, for the tools that would
 * otherwise buffer an input larger than the node: mem= in gigabytes
 * when the user gave one, else 70 percent of the tightest limit the
 * process runs under (the cgroup's memory limit, which is the SLURM
 * task's; SLURM_MEM_PER_NODE; the node's physical memory), never
 * below 64 MB. an explicit mem= is taken as given, however small; one
 * that is not positive (nan included) is refused in prog's name and
 * returns -1; one of 2^63 bytes or more (8589934592 GB and past, and
 * inf) is no limit and returns INT64_MAX (issue #174). a SLURM limit
 * of 2^63 bytes or more (SLURM_MEM_PER_NODE of 8796093022208 MB and
 * past, or SLURM_MEM_PER_CPU times SLURM_CPUS_ON_NODE) reads as none,
 * as an unset one does, and the others govern. */
int64_t gbcli_mem_budget(const gb_args *a, const char *prog);

/* remember the launcher's argv[0]; main() calls this once before any
 * dispatch, so the python seam below can find the binary and, from
 * it, the package. */
void gbcli_set_argv0(const char *argv0);

/* the python package a python-backed tool's module is in: the core's
 * own (its name, GB_NAME) unless a sibling's launcher names its own
 * package here, in its main() before any dispatch (ADR 0080; ADR
 * 0046, the amendment of 2026-12-19). the
 * flow verbs are the core launcher's alone, which never changes it. */
extern const char *gbcli_python_package;

/* the module a python-backed tool runs: <package>.<tail>, the package
 * gbcli_python_package names, written into buf of n bytes. */
void gbcli_python_module(const char *tail, char *buf, size_t n);

/* the python seam the flow verbs and the python-backed tools share:
 * exec python3 on the module <package>.<tail> with argv, as `-B -m`
 * would run it but with the working directory left off sys.path
 * (PY_BOOT in gbutil.c says why), with PYTHONPATH
 * pointed at the package (a checkout or an installed prefix, probed
 * from the binary's real location), GB_BIN at the binary's own
 * directory, and GB_PREFIX and GB_TOOL_VERSION set. $GB_PYTHON picks
 * the interpreter. only returns on failure, with 127. */
int gbcli_exec_python(const char *tail, int argc, char **argv);

/* the same seam as a child process: fork, exec the module, wait, and
 * return its exit status, so a tool that handles several inputs can
 * hand one of them to python and keep going (gbin on a zarr store). */
int gbcli_run_python(const char *tail, int argc, char **argv);

/* what a tool tells the reader of a file whose element type it does
 * not take: "run dd first" for a type dd converts to the tool's own
 * (int, short, uchar, double), and for complex data that it is not
 * taken and that dd type=float would keep only the real part, since
 * no real type holds both parts (issue #260). */
const char *gb_dd_advice(const gb_file *f);

/* what an arithmetic tool names in place of complex data, the hint
 * of gb_refuse_type. */
#define GB_CPLX_INSTEAD "for a power spectrum use " GB_CLI_PREFIX "psd, " \
                        "for a conjugate product " GB_CLI_PREFIX "correlate, " \
                        "each on the real traces"

/* the refusal itself, one line on stderr: "<prog>: <takes>; <advice>".
 * takes is the tool's own list of the types it takes, a printf format
 * with its arguments after it; hint, when not null, is what to use in
 * place of complex data, and follows in parentheses for a complex
 * file only. returns 1, the tool's exit status. */
int gb_refuse_type(const char *prog, const gb_file *f, const char *hint,
                   const char *takes, ...) GB_PRINTF(4, 5);

#endif /* GBUTIL_H */
