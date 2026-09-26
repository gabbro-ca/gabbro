/* the small operations every tool shares.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated September 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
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
 * another. the keys that describe where the binary lives are left
 * alone, because the destination owns its own answer to that. */
int gb_copy_meta(const gb_file *in, gb_file *out, gb_error *err);

/* copy the shape and the free keys but not the format, for a tool that
 * is deliberately changing the element type. */
int gb_copy_meta_except_format(const gb_file *in, gb_file *out, gb_error *err);

/* as gb_copy_meta_except_format, but a free key that starts with
 * prefix is left behind: for a tool undoing another's work, whose
 * bookkeeping keys would otherwise ride along forever, since a
 * header key cannot be deleted once copied. */
int gb_copy_meta_skip(const gb_file *in, gb_file *out, const char *prefix,
                      gb_error *err);

/* turn a linear element index into 1-based per-axis indices. */
void gb_unravel(const gb_file *f, int64_t pos, int *idx, int nd);

/* float to int, the same on every architecture: the fraction is
 * dropped toward zero, a value past the type's range saturates at its
 * limit, and NaN is 0. a plain cast leaves the last two undefined,
 * and x86-64 and arm64 answer them differently, so a golden or a
 * content-addressed key could not be trusted across the two. */
int32_t gb_sat_int32(double v);
uint8_t gb_sat_uchar(double v);

/* the bytes a tool may hold at once, for the tools that would
 * otherwise buffer an input larger than the node: mem= in gigabytes
 * when the user gave one, else 70 percent of the tightest limit the
 * process runs under (the cgroup's memory limit, which is the SLURM
 * task's; SLURM_MEM_PER_NODE; the node's physical memory), never
 * below 64 MB. an explicit mem= is taken as given, however small; one
 * that is not positive is refused in prog's name and returns -1. */
int64_t gbcli_mem_budget(const gb_args *a, const char *prog);

/* remember the launcher's argv[0]; main() calls this once before any
 * dispatch, so the python seam below can find the binary and, from
 * it, the package. */
void gbcli_set_argv0(const char *argv0);

/* the python seam the flow verbs and the python-backed tools share:
 * exec `python3 -B -m <project>.<tail> argv...` with PYTHONPATH
 * pointed at the package (a checkout or an installed prefix, probed
 * from the binary's real location), GB_BIN at the binary's own
 * directory, and GB_PREFIX and GB_TOOL_VERSION set. $GB_PYTHON picks
 * the interpreter. only returns on failure, with 127. */
int gbcli_exec_python(const char *tail, int argc, char **argv);

/* the same seam as a child process: fork, exec the module, wait, and
 * return its exit status, so a tool that handles several inputs can
 * hand one of them to python and keep going (gbin on a zarr store). */
int gbcli_run_python(const char *tail, int argc, char **argv);

#endif /* GBUTIL_H */
