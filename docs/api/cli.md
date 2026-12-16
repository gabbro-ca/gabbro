# The tool layer

Updated 2026-12-13 21:41 MST

[The C API](c.md) is libgb, the library that reads and writes the
files. A tool is written with a second, thin layer above it, declared
in three headers of `src/cli`: `gbcli.h` (the arguments, the inputs
and outputs, the history line, the help), `gbutil.h` (copying a header
from one file to the next, and a few small operations), and `tools.h`
(the registry that `scripts/codegen.py` writes from the `tool.toml`
files). This page lists every call the first two declare: its
declaration as the header writes it, what it returns, what it does
when a parameter is absent or malformed, and a use from a real tool.

The layer is in the checkout only: `make install` installs the libgb
headers and `libgb.a`, and none of these three. A tool is compiled in
the tree by `make`, or outside it as
[Writing a tool of our own](../guide/writing-a-tool.md) shows.

Each block below opens with the file it is copied from. The comments
in the headers are the reference, and where this page and a header
differ the header holds. What is said of a call's behaviour was
checked by running tools: the `onset` tool of that guide page, a
scratch tool `probe` that prints what each call returns, and the
tools of `tools/` named beside each message. The calls that were not
run are listed at the end.

## The shape of a tool

Every `tools/<name>/main.c` is one function, `gb_tool_<name>(int
argc, char **argv)`, and makes the same calls in the same order:

1. `gbcli_parse`. On failure, `gbcli_free` and `return gbcli_fail`.
2. The three flags: `gbcli_describe` for `a.describe`, a `printf` of
   `GB_VERSION` for `a.version`, `gbcli_usage` when
   `gbcli_wants_usage` says so.
3. The parameters, read with `gbcli_int`, `gbcli_float`, `gbcli_str`,
   `gbcli_bool` and `gbcli_has`, and checked. A side output is
   settled here with `gbcli_output_named`.
4. The input: `gb_open_read(gbcli_input(&a, 0), &e)`, and whatever
   the tool requires of its format and shape.
5. The output: `gbcli_open_output`, then `gbcli_stamp`, then
   `gb_copy_meta` and any `gb_axis_set` or `gb_put_*` for what
   differs from the input.
6. The work, with the read and write calls of libgb.
7. At `done:`, `gb_close(in)`, `gb_discard(out)` when anything
   failed, `gb_close(out)`, `gbcli_free`.

Everything that can be refused is refused before step 5, so a
refusal leaves no file behind.

## Parsing

```c
/* src/cli/gbcli.h */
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

int  gbcli_parse(gb_args *a, const struct gb_tool *tool, int argc, char **argv,
                 gb_error *err);

void gbcli_free (gb_args *a);

int  gbcli_fail      (const char *prog, const gb_error *err);   /* returns 1 */
```

**`gbcli_parse`** fills `a` from `argv`, against the tool's entry in
the registry. It returns 0, or -1 with the reason in `err`. It takes
both grammars for one thing (`frac=0.25` and `--frac 0.25`), `-i` and
`-o` for the input and the output, and a bare `--` to end the options.
`help=`, `version=`, `describe=` and `verbose=` (and `--help`, `-h`,
`--version`, `-V`, `--describe`, `--verbose`, `-v`) set the four flags
of `gb_args` and are never bound as parameters. It also applies
`pack=` and `binary=`, the two universal options that say where an
output's binary goes.

A malformed argument is refused here, before any line of the tool's
own runs. Each value is held to the `type` its `[[param]]` declares:

| typed | the tool prints, and exits 1 |
|---|---|
| `fract=0.5`, a name the tool does not declare | `onset: no option named 'fract'. try --help` |
| `frac=half`, a float | `onset: frac=half is not a number` |
| `x=1e999`, a float | `probe: x=1e999 is outside the range of a double` |
| `n=10.5` or `n=1e3`, an int | `probe: n=10.5 is not an integer: an int parameter takes digits only` |
| `n=2147483648`, `n=+5` or `n=`, an int | `probe: n=2147483648 is not an integer (or is out of range)` |
| `b=maybe`, a bool | `probe: b=maybe is not y or n` |
| `e=blue`, an enum with `choices = ["red", "green"]` | `probe: e=blue is not one of red or green` |
| `frac=0.5 frac=0.2` | `onset: frac= is given twice, as 0.5 and as 0.2; say it once` |
| `n`, a parameter's name with no value | `probe: 'n' is a parameter, not a file: write n=value, no spaces` |

A float takes `nan`, `inf` and a hexadecimal number (`x=0x10` is 16).
A bool is one of `y`, `yes`, `true`, `1`, `n`, `no`, `false`, `0`, in
any case. A string is taken as typed.

The files a call names through parameters are held to the same-file
rule here too, by the registry: a `[[param]]` that names a file
carries `file = "in"` or `file = "out"` in its `tool.toml`. A file a
parameter reads may not be the destination `-o`, `--output` or `out=`
names, and a file a parameter writes may be no input, not the output,
not the file on stdin and not the file another parameter of the call
writes (`qout=x.rsf tierout=x.rsf`: the second written would win, and
the later of the two in the tool's table is the one named). The
sentences are those of `gbcli_output` and `gbcli_output_named` under
[Outputs](#outputs). A call for the
help, the version or the schema is not looked at.

**`gbcli_free`** releases what the parse allocated. Every path out of
a tool calls it, the failed parse included.

**`gbcli_fail`** prints `<prog>: <the message of err>` on stderr and
returns 1, so a tool writes `return gbcli_fail(...)` or
`rc = gbcli_fail(...)`.

```c
/* tools/clip/main.c */
    if (gbcli_parse(&a, gb_tool_find("clip"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("clip", &e);
    }
```

## The three flags

```c
/* src/cli/gbcli.h */
void gbcli_describe(const struct gb_tool *tool);

int gbcli_wants_usage(const gb_args *a, int argc);

void gbcli_usage(const struct gb_tool *tool, int full);
```

**`gbcli_describe`** prints the tool's schema as json on stdout: what
`--describe` answers and what the flow engine reads to check a flow's
parameters before anything runs.

**`gbcli_wants_usage`** returns 1 when help was asked for, or when the
tool was run with no argument at all and stdin is a terminal; else 0.
A tool with no argument and a file or a pipe on stdin runs. A call
with arguments that names no input, for a tool whose `tool.toml` says
it reads one, with a terminal on stdin, gets one line on stderr before
the 0 is returned (`window: no input is named and the standard input
is a terminal: name an rsf file or pipe one in, or type it here`), and
the tool then reads the terminal.

**`gbcli_usage`** prints the help. With `full` set, the help was
asked for and is output: the text of `gb doc <tool>`, on stdout.
Without it, it is the short usage of a bare call at a terminal, on
stderr: the summary, the usage lines, the description and the inputs.
The version has no call: the tool prints its name and `GB_VERSION`.

```c
/* tools/clip/main.c */
    if (a.describe) {
        gbcli_describe(gb_tool_find("clip"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("clip %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("clip"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }
```

## Reading parameters

```c
/* src/cli/gbcli.h */
int         gbcli_has  (const gb_args *a, const char *key);
int         gbcli_int  (const gb_args *a, const char *key, int         def);
double      gbcli_float(const gb_args *a, const char *key, double      def);
const char *gbcli_str  (const gb_args *a, const char *key, const char *def);
int         gbcli_bool (const gb_args *a, const char *key, int         def);
```

| call | the parameter was given | it was not |
|---|---|---|
| `gbcli_has` | 1 | 0 |
| `gbcli_int` | its value | `def` |
| `gbcli_float` | its value | `def` |
| `gbcli_str` | its text as typed, borrowed from `a` until `gbcli_free` | `def`, which may be `NULL` |
| `gbcli_bool` | 1 or 0 | `def` |

The name is `gbcli_str`, not `gbcli_string`. An enum is read with
`gbcli_str`; when its `[[param]]` lists `choices`, the parse has
checked the value against them already.

**Absent.** `def` is the default the tool computes with. The
`default` of the `tool.toml` is the one the manual and `--describe`
print, and no getter reads it: `probe` declares `default = "7"` for
`n` and calls `gbcli_int(&a, "n", 3)`, and with no `n=` it gets 3. So
the two are written separately, the tool computes with `def`, and
`make checkdefaults` (`scripts/check_defaults.py`) holds the `default`
of the `tool.toml` to it wherever both are literals: it fails `probe`.
`make checkseam` holds the page to the keyword defaults of a
python-backed tool's `run()` the same way. A default that either side
derives is skipped, and we keep it equal by hand. A `default` in
words (`"none"`, `"the longer length less one"`) documents a default
the tool derives, and `gbcli_has` is how the tool tells that the
parameter was left out.

**Malformed.** A getter never sees a malformed value of its own type:
`gbcli_parse` has refused it (the table above). The getters do not
look at the declared type themselves. `gbcli_int` on a string
parameter holding `12` returns 12, and on one holding `abc` returns
`def`.

```c
/* tools/eventmask/main.c */
    pct   = gbcli_float(&a, "pct",  20.0);
    ramp  = gbcli_float(&a, "ramp", 10.0);
    len   = gbcli_int  (&a, "len",  150);
    rect  = gbcli_int  (&a, "rect", 1);
```

```c
/* tools/pwd/main.c */
    have_p   = gbcli_has(&a, "p");
    have_dip = gbcli_has(&a, "dip");
```

```c
/* tools/stack/main.c */
    ops = gbcli_str(&a, "op", "mean");
```

```c
/* tools/window/main.c */
    squeeze = gbcli_bool(&a, "squeeze", 1);
```

### Lists, windows, and the memory budget

```c
/* src/cli/gbcli.h */
int gbcli_list(const char *prog, const char *what, const char *str,
               int n, double *out);

typedef struct {
    int f, j, n;
} gb_win;

int gbcli_axis_window(const gb_args *a, const char *prog, int ax,
                      gb_axis in, gb_win *w);
```

```c
/* src/cli/gbutil.h */
int64_t gbcli_mem_budget(const gb_args *a, const char *prog);
```

These three print their own refusal on stderr, in `prog`'s name, and
return -1; they take no `gb_error`.

**`gbcli_list`** parses a comma-separated list of at most `n` numbers
into `out` and repeats the last one to fill: with `n` of 3, `1,2`
gives 1, 2, 2 and `4` gives 4, 4, 4. It returns 0, or -1 after
printing `probe: list lists more than 3 entries` or
`probe: list: cannot parse '1,x'`.

**`gbcli_axis_window`** settles a window on axis `ax` from the
parameters `f<ax>`, `j<ax>`, `n<ax>`, `min<ax>` and `max<ax>`, the
family `window` and `cut` share, and writes the first index, the
stride and the count into `w`. It returns 0, or -1 after a message
such as `window: j1=0 must be positive`, `window: f1=20 outside the
axis of 10` or `window: n1=20 wants more than the axis holds`. A
negative `f` counts from the end.

**`gbcli_mem_budget`** returns the bytes a tool may hold at once:
`mem=` in gigabytes when it was given (`mem=2` is 2147483648), else
70 percent of the tightest limit the process runs under, never below
64 MB. A `mem=` that is not positive is refused
(`probe: mem=0 must be positive, in gigabytes`) and the call returns
-1.

```c
/* tools/add/main.c */
    if (gbcli_list("add", "scale", gbcli_str(&a, "scale", "1"),
                   nin, sc) != 0 ||
```

```c
/* tools/cut/main.c */
        if (gbcli_axis_window(&a, "cut", ax, iax, &w[ax]) != 0) {
```

```c
/* tools/transp/main.c */
    budget = gbcli_mem_budget(&a, "transp");
    if (budget < 0) { gbcli_free(&a); return 1; }
```

## Inputs

```c
/* src/cli/gbcli.h */
int         gbcli_npos(const gb_args *a);
const char *gbcli_pos (const gb_args *a, int i);

const char *gbcli_input (const gb_args *a, int idx);
int         gbcli_ninput(const gb_args *a);

void gbcli_stdin_unread(const gb_args *a, const char *prog);
```

**`gbcli_input`** returns the path of input `idx`, counted from 0:
the file `-i` or `--input` named when there is one (and then only
input 0 exists), else the positional argument at `idx`. A tool whose
positionals are all inputs is the exception: when the registry gives
it an input read by position whose count has no upper end (`one or
more` or `two or more`: `cat`, `add`, `interleave`, `in`), the file
`-i` names is input 0 and the positionals follow it in order. It returns
`NULL` when there is no such argument, and when the argument is `-`.
`NULL` means stdin, and `gb_open_read(NULL, &e)` reads stdin, so one
line serves a file and a pipe alike.

**`gbcli_ninput`** returns 1 when `-i` was given (1 and the
positionals, for a tool whose positionals are all inputs), else the
number of positional arguments, and never less than 1. It counts every
positional, the output's too: `tool a.rsf out.rsf` gives 2. The
tools that take any number of inputs (`cat`, `add`, `interleave`)
therefore take no output on the command line and write to stdout,
`-o` or `out=`.

**`gbcli_stdin_unread`** is for a tool whose inputs are its
positionals alone. When a pipe or a regular file is on stdin and no
input reads it, it prints one line on stderr in `prog`'s name
(`cat: the standard input is a pipe and no - names it, so it is not
read`, or `a file`); for `/dev/null`, a terminal or a closed stdin it
prints nothing. It changes neither the exit status nor the output.
`cat`, `add` and `interleave` call it before they open their inputs.

**`gbcli_npos`** and **`gbcli_pos`** are the positionals as typed;
`gbcli_pos` returns `NULL` past the last. No tool in `tools/` calls
either.

```c
/* tools/correlate/main.c */
    if (gbcli_ninput(&a) < 2) {
        rc = fail_msg("two inputs to correlate");
        goto done;
    }

    fa = gb_open_read(gbcli_input(&a, 0), &e);
    if (fa == NULL) { rc = gbcli_fail("correlate", &e); goto done; }
    fb = gb_open_read(gbcli_input(&a, 1), &e);
    if (fb == NULL) { rc = gbcli_fail("correlate", &e); goto done; }
```

## Outputs

```c
/* src/cli/gbcli.h */
int gbcli_output(const gb_args *a, int pos_idx, const char **path,
                 gb_error *err);

gb_file *gbcli_open_output(const gb_args *a, int pos_idx, gb_error *err);

gb_file *gbcli_open_output_reads(const gb_args *a, int pos_idx,
                                 const char *const *reads, int nreads,
                                 gb_error *err);

int gbcli_output_named(const gb_args *a, const char *key, const char **path,
                       gb_error *err);

int gbcli_report_output(const gb_args *a, int one, const char **path,
                        gb_error *err);
int gbcli_report_begin(const char *path, gb_error *err);
```

**`gbcli_output`** finds the destination: `-o` or `--output`, then
`out=`, then the positional at `pos_idx`. It sets `*path` to the name,
or to `NULL` for stdout (no destination, or `-`), and returns 0. It
returns -1 with `err` set when a positional lies past `pos_idx`
(`expected input and output, got 3 positionals`) and when the
destination is also an input, on the command line or as the file on
stdin (`output 'a.rsf' is also an input; a tool cannot read and
overwrite one file. write to another name, then mv`). A file a
parameter names is an input here when its `[[param]]` says
`file = "in"` in the tool's `tool.toml` (`vel=` of `nmo`, `dip=` of
`pwd`): `gbnmo vel=v.rsf in.rsf v.rsf` is refused in the same
sentence.

`pos_idx` says where on the command line an output may be, the
inputs before it counted as positionals. When `-i` or `input=` names
the input and no positional is at `pos_idx`, a `pos_idx` above 0 is
taken one lower, so that `tool -i in.rsf out.rsf` writes `out.rsf` as
`tool in.rsf out.rsf` does; with two positionals the last is the
destination, as it always was, and a third is one too many:

| `pos_idx` | the command line | tools |
|---|---|---|
| 1 | `tool in.rsf out.rsf` | most of them |
| 0 | `tool out.rsf`, a generator | `spike`, `wavelet` |
| 2 | `tool a.rsf b.rsf out.rsf` | `correlate`, `convolve` |
| -1 | no output among the positionals | `cat`, `add`, `interleave` |

With the destination named by `-o`, `--output` or `out=`, every
positional is an input, and a tool reads as many as lie before
`pos_idx`, one fewer when `-i` names the first. One more is read by
nothing. The call is not refused for it: the option's destination wins,
as it always has, and `gbcli_output` prints one line on stderr in the
tool's name for each such file (`scale: 'b.rsf' is not read: the
output is named by out=, and scale reads one input`). The destination
named a second time, in its own place (`tool a.rsf out=o.rsf o.rsf`),
is no other file, and a `pos_idx` of -1 counts no inputs: nothing is
said of either.

**`gbcli_open_output`** is `gbcli_output` and then `gb_open_write`.
It returns the handle, or `NULL` with `err` set by whichever of the
two refused. **`gbcli_open_output_reads`** is the same for a tool that
reads files no one `[[param]]` can name: `math` binds a file to
any name of its expression, and passes the `nreads` names of `reads`
as the call spelled them. The destination may be none of them, and
the refusal is the sentence above. The handle starts with no axes and the float format;
the tool sets both before its first write.

**`gbcli_output_named`** is for a second output named by the
parameter `key`. It sets `*path` to the parameter's value and returns
0; `*path` is `NULL` when the parameter was not given. It returns -1
with `err` set for an empty value (`side= names no file`) and for a
name that is also an input or the main output (`side='a.rsf' is also
an input or the output; a tool cannot read and overwrite one file, or
write one file twice. write to another name, then mv`); an input is
what it is to `gbcli_output`, a file a parameter reads included. The
tool calls it where it reads its parameters, opens the path later
with `gb_open_write`, stamps it, and discards it with the main output
on failure. `tool.toml` declares the parameter as a string with
`file = "out"`, by which `gbcli_parse` has already held the name to
this rule; there is no block for an output.

**`gbcli_report_output`** and **`gbcli_report_begin`** are for a
tool that prints a report, which is text and not rsf (`attr`,
`disfil`, `in`). The first finds the destination as `gbcli_output`
does with a `pos_idx` of -1, so `*path` is the file `-o`, `--output`
or `out=` names, or `NULL` for stdout, and the same-file rule holds;
with `one` set it also refuses a second input, a positional past the
first or one beside `-i` (`expected one input, got 2: a report is of
one file, and output= names where it is written`). It creates
nothing. The second puts the file in the place of the standard
output, so the tool prints with `printf` as before; a `NULL` path
does nothing. A tool calls it once its input is open and its
parameters are checked, so that a refusal leaves no file behind.

```c
/* tools/attr/main.c */
    if (gbcli_report_output(&a, 1, &out, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("attr", &e);
    }
```

```c
/* tools/clip/main.c */
    out = gbcli_open_output(&a, 1, &e);
    if (out == NULL) { rc = gbcli_fail("clip", &e); goto done; }
```

```c
/* tools/cp/main.c */
    if (gbcli_output(&a, 1, &dst, &e) != 0) { rc = gbcli_fail("cp", &e); goto done; }
```

```c
/* tools/eventmask/main.c */
    if (gbcli_output_named(&a, "maskout", &mpath, &e) != 0) {
        rc = gbcli_fail("eventmask", &e);
        goto done;
    }
```

## The history line

```c
/* src/cli/gbcli.h */
int gbcli_stamp(gb_file *out, const struct gb_tool *tool,
                const gb_args *a, int ninput, gb_error *err);
```

**`gbcli_stamp`** composes the output's history line, `# <tool>
<version> <parameters> < <inputs>`, and sets it. It returns 0, or -1
with `err` set. A tool calls it once for each output handle, right
after the handle is opened.

The same call prints the writer's placement note, when there is one,
and asks the writer to hold the binary back when the handle's stream
is a terminal (`gb_hold_terminal` of [the C API](c.md)): the header
is then written alone, every write succeeds and is counted, and when
the tool returns 0 the launcher prints one line on stderr through
`gbcli_held_note`, `<tool>: the output is a terminal, so the header
alone is written and <n> bytes of binary are held back: redirect it
(> out.rsf) or name the output (out=out.rsf) to keep them`. A tool
does nothing for this beyond the stamp; an `ascii_float` output is
text and is written whole.

`ninput` is how many inputs the line names after `<`: 1 in most
tools, 0 in a generator (the line then has no `<`), 2 in `correlate`,
`gbcli_ninput(&a)` in `cat`. An input read from stdin is written `-`.

Run as `gbprobe opos=1 n=4 x=1e-3 s="a=b" < a.rsf`, `probe` wrote

```text
# probe 0.2.0.dev0 opos:1 n:4 x:0.001 s:a:b < -
```

The parameters are in the order they were typed, each `=` is a `:`,
and a float is written as a header carries it. `pack=`, `binary=`,
`-i`, `-o` and `out=` place files and are left out, and nothing in
the line comes from a clock or a directory, so the same command
writes the same bytes. The history lines of the input are not the
stamp's work: `gb_copy_meta` carries them.

```c
/* tools/cat/main.c */
    if (gbcli_stamp(out, gb_tool_find("cat"), &a, gbcli_ninput(&a), &e) != 0) {
```

## Copying the header

```c
/* src/cli/gbutil.h */
int gb_copy_meta(const gb_file *in, gb_file *out, gb_error *err);

int gb_copy_meta_except_format(const gb_file *in, gb_file *out, gb_error *err);

int gb_copy_meta_skip(const gb_file *in, gb_file *out, const char *prefix,
                      gb_error *err);
```

All three return 0, or -1 with `err` set.

**`gb_copy_meta`** copies, from `in` to `out`, every axis (its count,
sampling, origin, label and unit), the element format, the history
lines, and every free key. The keys that say where the binary is and
how wide an element is (`in`, `esize`, `data_format`) are not copied:
the output has its own. A free key arrives as text: `other=7` in the
input is `other="7"` in the output.

**`gb_copy_meta_except_format`** copies the same less the format, for
a tool that changes the element type and sets the format itself
(`dd`, `mask`).

**`gb_copy_meta_skip`** copies the axes, the history and the free
keys, but leaves behind every free key whose name begins with
`prefix`, for a tool that undoes another's work and drops its
bookkeeping keys. Like `_except_format` it does not copy the format;
a tool that wants the input's sets it (`tools/stack/main.c` does).

The copy comes first, and what differs comes after it: a
`gb_axis_set` for an axis the tool changes, a `gb_put_*` for a key it
adds. All of it comes before the first write, which is when the
header is written.

```c
/* tools/scale/main.c */
    if (gb_copy_meta(in, out, &e) != 0) {
```

```c
/* tools/mask/main.c */
    if (gb_copy_meta_except_format(in, out, &e) != 0) {
```

```c
/* tools/slant/main.c */
        if (gb_copy_meta_skip(in, out, "slant_", &e) != 0) {
```

## Small operations

```c
/* src/cli/gbutil.h */
void gb_unravel(const gb_file *f, int64_t pos, int *idx, int nd);

int32_t gb_sat_int32(double v);
int16_t gb_sat_int16(double v);
uint8_t gb_sat_uchar(double v);
```

**`gb_unravel`** turns a linear element index, counted from 0, into
the index on each of the first `nd` axes, counted from 1: element 4
of a file of 3 by 2 samples is (2, 2).

**`gb_sat_int32`**, **`gb_sat_int16`** and **`gb_sat_uchar`** convert
a float to an integer the same way on every machine: the fraction is
dropped toward zero, a value past the type's range becomes its limit
(`gb_sat_int32(5e9)` is 2147483647), and NaN becomes 0.

```c
/* tools/attr/main.c */
    gb_unravel(f, pos, idx, nd);
```

```c
/* tools/dd/main.c */
        for (i = 0; i < n; i++) tmp[i] = gb_sat_int32(buf[i].re);
```

## A tool whose work is done in python

```c
/* src/cli/gbcli.h */
int gbcli_python_tool(const char *name, const char *tail, int pass_name,
                      int argc, char **argv);
```

```c
/* src/cli/gbutil.h */
void gbcli_set_argv0(const char *argv0);

int gbcli_exec_python(const char *tail, int argc, char **argv);

int gbcli_run_python(const char *tail, int argc, char **argv);
```

**`gbcli_python_tool`** is the whole `main.c` of a python-backed tool.
It parses and refuses against the registry as `gbcli_parse` does
(`velbody: no option named 'nosuch'. try --help`), answers
`--describe`, `--version` and the usage, and then runs the python
module `tail` of the package with the arguments. With `pass_name`
set, the module is handed the tool's name first, so several tools
share one module. It returns only when it refused the arguments, for
the flags it handled, or when the module could not be started.

**`gbcli_run_python`** starts a module as a child process and returns
its exit status, for a tool that hands part of its work to python and
goes on (`in`, for a chunk store).

**`gbcli_exec_python`** and **`gbcli_set_argv0`** belong to the
launcher, `src/cli/main.c`. No tool calls them.

```c
/* tools/velbody/main.c */
    return gbcli_python_tool("velbody", "passive.velbody", 0, argc, argv);
```

```c
/* tools/grey/main.c */
    return gbcli_python_tool("grey", "plot.cli", 1, argc, argv);
```

## The registry

```c
/* src/cli/tools.h */
const gb_tool  *gb_tool_find (const char *name);

const gb_param *gb_param_find(const gb_tool *tool, const char *name);
```

**`gb_tool_find`** returns the registry's entry for a tool, or `NULL`
when there is none. It is what a tool passes wherever a call above
takes `tool`: `gb_tool_find("clip")`.

**`gb_param_find`** returns a parameter of that tool or of the set
every tool accepts, or `NULL` when the name belongs to neither.

## Declared, and used by no tool in `tools/`

```c
/* src/cli/gbcli.h */
typedef enum { GB_DEVICE_CPU = 0, GB_DEVICE_CUDA = 1 } gb_device;

int gbcli_device_select(const gb_args *a, gb_device *dev);

void gbcli_usage_head(const char *prog, const char *summary);

void gbcli_usage_tail(const struct gb_tool *tool);

void gbcli_doc(const struct gb_tool *tool);
```

**`gbcli_device_select`** is for a tool whose `tool.toml` has a
`[device]` table. It reads `device=` and sets `*dev`; the header says
it returns -1, with the message printed, for `device=cuda` when no
gpu is usable and for a value that is not `auto`, `cpu` or `cuda`.

**`gbcli_usage_head`** and **`gbcli_usage_tail`** print parts of the
help, and **`gbcli_doc`** is what `gb doc <tool>` and `--help` print.

## Other languages

The two libgb headers that declare functions, `gb/error.h` and
`gb/file.h`, carry `extern "C"` guards, and a C++ program that
includes them builds against the checkout:

```sh
c++ -std=c++11 -I$CHECKOUT/src/libgb/include prog.cpp \
    $CHECKOUT/build-make/libgb.a -lm
```

The three headers of this page carry no such guard, and every tool
in `tools/` is C.

## What was not run

Of the calls above, these were not exercised for this page, and what
is said of them is what the header says: `gbcli_device_select`,
`gbcli_run_python`, `gbcli_exec_python`, `gbcli_set_argv0`,
`gbcli_usage_head` and `gbcli_usage_tail`.
