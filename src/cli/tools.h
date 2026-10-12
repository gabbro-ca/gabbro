/* the tool registry: one binary, every tool, generated from tool.toml.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated October 2026.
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
 * Provenance: original work.
 */
#ifndef GB_TOOLS_H
#define GB_TOOLS_H

/* one binary holds every tool and dispatches on argv[0], so that
 * <prefix>in and `<prefix> in` are the same code path and 120 tools do
 * not mean 120 copies of libc. see PLAN.md sect. 5.3.
 *
 * each tool declares its parameters once, in tools/<name>/tool.toml,
 * and scripts/codegen.py generates the tables (tools.c), the
 * prototypes (tools_decl.h), and the tool list for both build systems
 * from them. that one declaration is the source for the --describe
 * schema, the rejection of options a tool does not have, and the
 * knowledge of which options take no value. ci fails if the generated
 * files drift from the toml. */

typedef struct {
    const char *name;
    const char *type;       /* int, float, string, bool, or enum      */
    const char *def;        /* default as text; null when derived     */
    const char *doc;
    const char *choices;    /* enum: its values, comma-joined; else null */
} gb_param;

typedef int (*gb_tool_fn)(int argc, char **argv);

/* what a tool reads: how many files, in what format, and what they
 * must have in common. the answer to "what does this tool expect of
 * its inputs", stated once in the toml and printed by --help. */
typedef struct {
    const char *name;       /* as the usage line spells it: in.rsf   */
    const char *count;      /* none, one, one or none, one or more.. */
    const char *format;     /* float, any, int or float, ...         */
    const char *doc;
} gb_input;

/* a worked example: a command and what it prints. every one runs in
 * ci (scripts/test_examples.py), so a manual never shows a command
 * that no longer works. */
typedef struct {
    const char *title;
    const char *cmd;
    const char *expect;     /* a line of the output, or of stderr    */
    int         refuses;    /* the example shows a refusal            */
} gb_example;

/* tagged, so that gbcli.h can forward-declare it without pulling this
 * header in and without the tag naming a different, incomplete type. */
typedef struct gb_tool {
    const char        *name;
    const char        *summary;
    const char        *description;
    const char *const *usage;
    int                nusage;
    const gb_param    *params;
    int                nparams;
    const gb_input    *inputs;
    int                ninputs;
    const gb_example  *examples;
    int                nexamples;
    const char *const *references;
    int                nreferences;
    int                open_params;    /* accepts keys it does not declare */
    gb_tool_fn         run;
    /* comma list of backends from the [device] table ("cpu,cuda"), or
     * null for the cpu-only default. --describe reports it alongside
     * what this build can actually do (cuda_built); see
     * docs/design/gpu-device-story.md. hand-built literals in tests
     * initialize it explicitly: the ci builds carry
     * -Wmissing-field-initializers as an error. */
    const char        *device;
} gb_tool;

extern const gb_tool gb_tools[];
extern const int     gb_tool_count;

const gb_tool  *gb_tool_find (const char *name);

/* a parameter of this tool, or of the universal set every tool
 * accepts. null when the name belongs to neither, which is how an
 * unknown option is detected rather than silently bound. */
const gb_param *gb_param_find(const gb_tool *tool, const char *name);

/* the options every tool accepts, per PLAN.md sect. 5.2. */
extern const gb_param gb_universal_params[];
extern const int      gb_universal_count;

#include "tools_decl.h"

#endif /* GB_TOOLS_H */
