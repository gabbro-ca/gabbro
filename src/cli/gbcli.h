/* argument handling shared by every tool.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#ifndef GBCLI_H
#define GBCLI_H

#include "dict.h"
#include "gb/error.h"
#include "gb/file.h"
#include "gb/version.h"

/* argument handling shared by every tool.
 *
 * two grammars are accepted for the same thing, because both have
 * users: `tool n1=400 j1=2` and `tool --n1 400 --j1 2`. see PLAN.md
 * sect. 5.2.
 *
 * the parser is this one, hand-written and shared. what codegen
 * generates from each tool.toml is the registry (src/cli/tools.c):
 * every parameter's name, type, default and doc, which gbcli_parse
 * reads to settle the ambiguities below and to check each value
 * against its type. a tool then reads its values by name with
 * gbcli_int, gbcli_float, gbcli_str and gbcli_bool. per-tool
 * generated parsers (_params.h) are deferred, ADR 0025 item 3. */


/* the project name and the launcher name are derived constants, read
 * from meta/project.toml by the build and never written into a source
 * file. see PLAN.md sect. 2.4 and the gate that enforces it. */
#ifndef GB_NAME
#error "GB_NAME must be defined by the build from meta/project.toml"
#endif
#ifndef GB_CLI_PREFIX
#error "GB_CLI_PREFIX must be defined by the build from meta/project.toml"
#endif

/* the namespace every machine-readable schema is tagged with, so that
 * a consumer can tell whose json it is holding. */
#define GB_SCHEMA(what) GB_NAME "." what "/1"

struct gb_tool;

typedef struct {
    gb_dict      opt;       /* every key=value binding, whichever grammar */
    const char **pos;       /* positional arguments, in order             */
    int          npos;
    int          pos_cap;
    const char  *prog;      /* tool name, for messages                    */
    int          help;
    int          version;
    int          verbose;
    int          describe;
} gb_args;

/* parsing is driven by the tool's declared parameters (see tools.h),
 * which settles two things that cannot be settled from syntax alone.
 *
 * whether an option takes a value: `--json file.rsf` and `--n1 400`
 * look identical, so without the declaration `--json` swallows the
 * filename. a parameter of type bool takes no value, unless the next
 * argument spells a boolean (`--pack y` is pack=y); everything else
 * takes the next argument unless that argument is itself a long
 * option, which is what keeps `--o1 -5` working. a bare `--` ends the
 * options: everything after it is a positional.
 *
 * whether an option exists at all: a name in neither the tool's table
 * nor the universal set is a mistake, and saying so beats binding it
 * and failing later with an unrelated message.
 *
 * a bool is one of y, yes, true, 1, n, no, false, 0, in any case, and
 * anything else is refused. help=, version=, describe= and verbose=
 * are the flags in the older spelling: they set the flag and are
 * never bound as parameters, so nothing stamps them into provenance.
 *
 * the files the call names through parameters are held to the
 * same-file rule here, by the registry (a parameter whose tool.toml
 * says file = "in" or file = "out", issue #306), before a tool opens
 * anything: a file a parameter reads may not be the destination of
 * output= or out=, and a file a parameter writes may be no input, not
 * the output, not the file on standard input and not the file another
 * parameter of the call writes. the refusals are the sentences of
 * gbcli_output and gbcli_output_named below. a call for the help, the
 * version or the schema is not looked at. */
int  gbcli_parse(gb_args *a, const struct gb_tool *tool, int argc, char **argv,
                 gb_error *err);

/* print the tool's schema as json on stdout, per PLAN.md sect. 5.2.
 * this is what the flow engine reads to resolve parameter defaults
 * before computing a task key (sect. 6.4) and to reject a typo at plan
 * time rather than at hour six of a cluster job (sect. 6.3). */
void gbcli_describe(const struct gb_tool *tool);

/* the build hash of a tool by name (docs/design/per-tool-hash.md),
 * which --describe reports as build_hash. the core's launcher points
 * it at the table the build writes (src/cli/buildhash.h); a launcher
 * that leaves it NULL, as a sibling's does, reports none, and the
 * flow engine keys such a tool by its binary's digest. */
extern const char *(*gbcli_build_hash)(const char *name);
void gbcli_free (gb_args *a);

int         gbcli_has  (const gb_args *a, const char *key);
int         gbcli_int  (const gb_args *a, const char *key, int         def);
double      gbcli_float(const gb_args *a, const char *key, double      def);
const char *gbcli_str  (const gb_args *a, const char *key, const char *def);
int         gbcli_bool (const gb_args *a, const char *key, int         def);

/* the device story (docs/design/gpu-device-story.md). a tool whose
 * tool.toml declares [device] kinds calls gbcli_device_select once,
 * after parsing, and dispatches on the answer: device=auto takes the
 * gpu when one is usable and otherwise falls back to cpu with one
 * stderr notice naming the reason; device=cuda refuses (returns -1,
 * message printed) when no gpu is usable; device=cpu forces the cpu
 * path silently. an unknown value is refused the same way. */
typedef enum { GB_DEVICE_CPU = 0, GB_DEVICE_CUDA = 1 } gb_device;

/* the probe seam: returns the count of usable cuda devices, and on
 * zero leaves a static reason string ("no cuda device found", "not a
 * cuda build"). the default matches the build; a cuda build installs
 * a real one at startup and the tests install fakes. */
typedef int (*gb_device_probe)(const char **reason);
extern gb_device_probe gbcli_device_probe;

int gbcli_device_select(const gb_args *a, gb_device *dev);

/* one axis of a window: first index, stride, and samples kept.
 * settled from the f/j/n/min/max families against an axis, which is
 * how window selects and cut erases; see gbcli_axis_window. */
typedef struct {
    int f, j, n;
} gb_win;

/* settle the window on one axis from the parameters f<ax>, j<ax>,
 * n<ax>, min<ax>, and max<ax>: f 0-based with negatives counting
 * from the end, the coordinate bounds inclusive and honouring the
 * sign of d, an explicit f or n winning over them. returns 0, or -1
 * with a message on stderr naming prog. */
int gbcli_axis_window(const gb_args *a, const char *prog, int ax,
                      gb_axis in, gb_win *w);

/* parse a comma-separated list of at most n doubles into out,
 * repeating the last entry to fill. returns 0, or -1 with a message
 * on stderr naming the tool and the offending parameter. */
int gbcli_list(const char *prog, const char *what, const char *str,
               int n, double *out);

int         gbcli_npos(const gb_args *a);
const char *gbcli_pos (const gb_args *a, int i);

/* input idx, honouring -i/--input then positionals. returns null for
 * stdin, which is also what a literal "-" means. with -i a tool has
 * that one input, unless the registry says its positionals are all
 * inputs (a count of "one or more" or "two or more": cat, add,
 * interleave, in): the file -i names is then input 0 and the
 * positionals follow it in order. */
const char *gbcli_input (const gb_args *a, int idx);
int         gbcli_ninput(const gb_args *a);

/* for a tool whose inputs are its positionals alone (cat, add,
 * interleave): one line on stderr, in prog's name, when a pipe or a
 * regular file is on standard input and no input reads it, so that a
 * call ported without the - does not lose its piped input without a
 * word (issue #248). nothing for /dev/null, a terminal or a closed
 * descriptor; the exit status and the output are not changed. call
 * it before the inputs open. */
void gbcli_stdin_unread(const gb_args *a, const char *prog);

/* the destination: -o/--output, then the m8r-style out= key, then the
 * positional at pos_idx when one is there. pos_idx counts the inputs
 * before it as positionals; when -i or input= names the input and no
 * positional is at pos_idx, the destination is looked for one place
 * earlier, so the one positional of a tool of one input is its output
 * (with two, the last is, as before). pass a negative pos_idx for
 * a tool that takes no positional destination. *path is the name, or
 * null for stdout, which is also what a literal "-" in any of those
 * places means. returns 0, or -1 with err set when the destination is
 * also an input or a positional sits past it: a refusal the tool
 * reports and exits on, like every other error (the 2026-10-10
 * review, L8). a positional that no input reads, beside a
 * destination an option names (`tool a.rsf out=o.rsf b.rsf`), is no
 * refusal: the option wins as it always has, and one line on stderr,
 * in the tool's name, says the file is not read. the destination
 * named again in its own place is not such a file. an input is a
 * positional, the file of -i or input=, the file on standard input,
 * and a file a parameter names where the registry says the tool
 * reads it (file = "in" on its [[param]], as nmo's vel= and pwd's
 * dip= have it; issue #306). */
int gbcli_output(const gb_args *a, int pos_idx, const char **path,
                 gb_error *err);

/* the destination resolved as gbcli_output does and opened with
 * gb_open_write: the file, or null with err set by whichever refused. */
gb_file *gbcli_open_output(const gb_args *a, int pos_idx, gb_error *err);

/* the same, for a tool that reads files the registry cannot name:
 * math binds a file to any name of its expression, and its input row
 * (name=file.rsf) names no one key. reads[0..nreads) are those files
 * as the call spelled them, and the destination may be none of them:
 * the refusal is gbcli_output's, before anything is created. */
gb_file *gbcli_open_output_reads(const gb_args *a, int pos_idx,
                                 const char *const *reads, int nreads,
                                 gb_error *err);

/* the destination of a tool that prints a report (attr, disfil, in):
 * text on the standard output, or in the file -o/--output or out=
 * names. gbcli_report_output resolves it as gbcli_output does, with no
 * positional destination: *path is the name, or null for stdout, and
 * with one set a second input (a positional past the first, or one
 * beside -i) is refused, since the tool reports on one file. it
 * creates nothing. gbcli_report_begin then puts the file in the place
 * of the standard output; a tool calls it once its input is open and
 * its parameters are checked, so that a refusal leaves no file. each
 * returns 0, or -1 with err set (issue #282). */
int gbcli_report_output(const gb_args *a, int one, const char **path,
                        gb_error *err);
int gbcli_report_begin(const char *path, gb_error *err);

/* a secondary output named by a parameter (detrend trendout=, pickpanel
 * qout=): *path is its value, held to the same-file rule against every
 * input (those of gbcli_output) and the primary output, or null when
 * the parameter is absent. an empty value is refused, as a clash is:
 * -1 with err set. call it where the parameter is read, before the
 * primary output opens, so that a refusal leaves nothing behind. the
 * parameter's [[param]] says file = "out", by which gbcli_parse has
 * already held the name to this rule. */
int gbcli_output_named(const gb_args *a, const char *key, const char **path,
                       gb_error *err);

/* compose and set the output's history line: "# <tool> <version>
 * <params> < <inputs>", every = in a rendered token turned into :
 * so nothing in the line can parse as a key binding, and nothing
 * from a clock, the cwd, or the user in it: identical commands
 * write identical bytes. ninput says how many of the tool's inputs
 * to name (a null input renders as -); the output is never named,
 * the file knows its own name. one call per output handle, right
 * after gb_open_write. */
int gbcli_stamp(gb_file *out, const struct gb_tool *tool,
                const gb_args *a, int ninput, gb_error *err);

/* an output that is a terminal (the redirect forgotten, or a pipeline
 * that ends without one) gets its header alone: gbcli_stamp asks the
 * writer to hold the binary back and count it (gb_hold_terminal), an
 * ascii_float output excepted, which is text. the launcher calls this
 * when the tool returns: with rc 0 and bytes held back it prints one
 * line on stderr, "<prog>: the output is a terminal, so the header
 * alone is written and <n> bytes of binary are held back: redirect it
 * (> out.rsf) or name the output (out=out.rsf) to keep them". the
 * exit status is the tool's own. */
void gbcli_held_note(const char *prog, int rc);

/* the selfdoc affordance: a tool run with no arguments and with stdin
 * on a terminal is a user asking what it does, not a pipeline stage
 * with an empty input. see PLAN.md sect. 5.2. a call with parameters
 * returns 0 and runs; when it names no input, the tool reads one (by
 * the registry's input counts) and stdin is a terminal, one line on
 * stderr says so and what to write instead, and the tool then reads
 * the terminal as before (issue #266). */
int gbcli_wants_usage(const gb_args *a, int argc);

void gbcli_usage_head(const char *prog, const char *summary);

/* the tool's help, from the registry the toml built; nothing here is
 * hand-maintained (PLAN.md sect. 5.2, 7.5). when full, the help was
 * asked for (--help, -h, help=y) and is output: the text of gbcli_doc,
 * on stdout. otherwise it is the short usage of a bare call at a
 * terminal, on stderr: name and summary, the usage lines, the
 * description, and what the tool expects of its inputs. */
void gbcli_usage(const struct gb_tool *tool, int full);

/* the generated parameter reference alone, to stderr. */
void gbcli_usage_tail(const struct gb_tool *tool);

/* gb doc and --help: the short usage, the parameter reference, the
 * universal options, the examples and the references, to stdout. */
void gbcli_doc(const struct gb_tool *tool);

/* parameter i of a tool as one row: an axis family (rect1 to rect9)
 * as rect[1-9] with its doc widened the same way, as --help prints it.
 * head and doc are filled; the count of parameters the row stands for
 * is returned, so a caller steps past the family. */
int  gbcli_param_row(const struct gb_tool *tool, int i, char *head,
                     size_t hsz, char *doc, size_t dsz);
int  gbcli_fail      (const char *prog, const gb_error *err);   /* returns 1 */

/* the whole main() of a python-backed tool (convert, the plot
 * tools): parse and refuse against the registry, honour describe,
 * version, and the usage affordance, then exec the python module
 * `tail` of the package gbcli_python_package names (the core's, or a
 * sibling's) through gbcli_exec_python. when pass_name is set the
 * module receives the tool name as its first argument, so several
 * tools can share one python entry point. --describe names the module
 * and pass_name as its python field, which the flow engine starts and
 * keys the tool by. only returns on failure to exec, or for the
 * handled flags. */
int gbcli_python_tool(const char *name, const char *tail, int pass_name,
                      int argc, char **argv);

#endif /* GBCLI_H */
