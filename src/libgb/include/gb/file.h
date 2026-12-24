/* the c99 core for the rsf container: no globals, no exit, no stderr.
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
#ifndef GB_FILE_H
#define GB_FILE_H

#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>

#include "gb/error.h"

#ifdef __cplusplus
extern "C" {
#endif

/* c99 core for the rsf container. no globals, no exit(), no stderr.
 * every handle is independent, so two threads may use two handles
 * concurrently; one handle is not safe to share without external
 * locking. axis indices are 1-based and axis 1 is the fastest-varying
 * (contiguous) axis, matching the on-disk convention. */

#define GB_MAX_DIM 9

/* the abi (docs/versioning.md sect. 2.3): gb_file is opaque, held only
 * through a pointer, so its contents may change in any release. the
 * other types here and in gb/error.h are public: the layouts of
 * gb_axis, gb_complex and gb_error, GB_MAX_DIM and GB_ERR_MSG_MAX are
 * fixed for a major, and every enum keeps the values it states, a new
 * one taking the next number. the functions are those src/libgb/libgb.sym
 * lists. */
typedef struct gb_file gb_file;

typedef enum {
    GB_FORMAT_UNKNOWN = 0,
    GB_NATIVE_FLOAT   = 1,      /* host-order ieee754 binary32          */
    GB_NATIVE_COMPLEX = 2,      /* host-order pair of binary32, re then im */
    GB_NATIVE_INT     = 3,      /* host-order int32                     */
    GB_NATIVE_UCHAR   = 4,      /* raw bytes                            */
    GB_ASCII_FLOAT    = 5,      /* whitespace-separated decimal text    */
    GB_XDR_FLOAT      = 6,      /* big-endian ieee754 binary32          */
    GB_NATIVE_DOUBLE  = 7,      /* host-order ieee754 binary64          */
    GB_NATIVE_SHORT   = 8       /* host-order int16                     */
} gb_format;

typedef enum {
    GB_SEEK_SET = 0,
    GB_SEEK_CUR = 1,
    GB_SEEK_END = 2
} gb_whence;

typedef struct {
    int         n;              /* samples along the axis               */
    double      d;              /* sampling interval                    */
    double      o;              /* origin                               */
    const char *label;          /* borrowed from the handle, may be null */
    const char *unit;           /* borrowed from the handle, may be null */
} gb_axis;

/* layout-compatible with c99 float _Complex and with numpy complex64,
 * so that neither the public header nor a c++ consumer needs
 * <complex.h>. */
typedef struct {
    float re;
    float im;
} gb_complex;

/* ---- lifecycle ------------------------------------------------------ */

/* path == null reads stdin. the binary is taken from the in= key, or
 * from the same stream when a header/binary separator is present.
 * a measurable binary whose size disagrees with what the header
 * declares fails the open with GB_E_FORMAT; an unmeasurable one (a
 * pipe) is accepted and a shortfall surfaces as a short read, or, for
 * ascii, as a GB_E_FORMAT error from the read that meets the end.
 * refused at open, by name, on a pipe as on a file: an n that is
 * negative or not a count, a shape whose product overflows int64, an
 * esize that disagrees with the format's width, a NUL byte in the
 * header, and a header past the 1 MiB cap. */
gb_file *gb_open_read (const char *path, gb_error *err);

/* the same, but the binary is never opened. the shape, the format,
 * and every key are available; any bulk read fails. for a tool that
 * inspects a file rather than consuming it, which should be able to
 * describe a file whose binary has gone missing rather than only
 * refusing it. gb_binary_path still reports where the binary was
 * expected, so the caller can decide what to say about it. */
gb_file *gb_open_header(const char *path, gb_error *err);

/* where a named output's binary goes: the process-wide setting the
 * cli derives from pack= and binary=, which library callers may set
 * too. the table (docs/getting-started.md):
 *
 *   AUTO    split: header at path, binary mirrored under $GB_DATAPATH
 *           as <root>/myhome/<rest>/<name>@ for a header under the
 *           user's home and <root>/<real absolute dir>/<name>@
 *           elsewhere (a first component myhome there taking an
 *           underscore, ADR 0013), invertibly; refused when
 *           GB_DATAPATH is unset
 *   PACKED  header and binary in the one file (pack=y)
 *   SPLIT   as AUTO, and a pipe is refused rather than packed (pack=n)
 *   BESIDE  <path>@ next to the header, relative in= (binary=beside)
 *
 * a pipe or a terminal packs whatever the setting, since there is no
 * name to place a binary by; a redirected stdout has one and is a
 * named output. DATAPATH is never read. */
typedef enum {
    GB_LAYOUT_AUTO   = 0,
    GB_LAYOUT_PACKED = 1,
    GB_LAYOUT_SPLIT  = 2,
    GB_LAYOUT_BESIDE = 3
} gb_layout;

void      gb_layout_set(gb_layout l);
gb_layout gb_layout_get(void);

/* what the open has to say about a file it opened all the same, or
 * null. a writer: a caution attached when planning the binary (a
 * header written under GB_DATAPATH itself, where binaries live and
 * work does not). a reader: one line for each d<i> or o<i> inside the
 * dimension count whose value is not a number (d1=0,004), naming the
 * file, the key, the raw token and the default it reads as (d<i>=1,
 * o<i>=0; gb_axis_get), the lines joined by newlines. the cli prints
 * each line once, on stderr. */
const char *gb_open_note(const gb_file *f);

/* path == null writes the header to stdout, the binary per the layout
 * above; otherwise the header goes to path. the handle starts with no
 * axes and format GB_NATIVE_FLOAT; set them before the first write. */
gb_file *gb_open_write(const char *path, gb_error *err);

/* flush a pending write header. called implicitly by the first write.
 * after this point the axes, format, and keys are frozen. the text is
 * composed whole and held to the reader's 1 MiB cap before a byte of
 * it is written (a packed header must fit its separator inside the
 * cap too); past it the flush fails with GB_E_RANGE naming the
 * history that took the room, and nothing is written. */
int gb_flush_header(gb_file *f, gb_error *err);

/* a terminal cannot keep a binary as data, and raw bytes written to
 * one can leave it in another character set. the library prints
 * nothing, so it holds a binary back only for a caller that will say
 * so: called on a write handle before its first write, this returns
 * 1 when the handle's stream is a terminal, and the writer then
 * writes the header text alone (no blank line, no separator), lets
 * every binary write succeed without writing a byte, and adds the
 * bytes it held back to *held, which the caller owns, keeps past
 * gb_close and reports (the cli does, in one line on stderr). an
 * ascii_float output is text, which a terminal shows as numbers, and
 * is written whole as before. returns 0, and never touches *held,
 * when the stream is no terminal, on a read handle, or once the
 * header is out. */
int gb_hold_terminal(gb_file *f, int64_t *held);

/* abandon a write: the header file (a named output, or the file behind
 * a redirected stdout) and the planned binary (mirror or beside) are
 * unlinked, and gb_close then writes nothing. a tool calls it on every
 * failure after gb_open_write, so that a refusal after the output was
 * opened (an input that ends early, a side output that cannot be
 * created) leaves no plausible file behind. a pipe has nothing to
 * unlink. a read handle, or null, is left alone. a file that existed
 * before the open is emptied and keeps its name: the handle never
 * deletes what it did not create. an output that is the file on
 * standard input is refused by gb_open_write itself. */
void gb_discard(gb_file *f);

/* finishes any pending write, closes owned streams, frees the handle.
 * returns -1 if a final flush failed, but frees the handle either way.
 * a discarded handle flushes nothing and returns 0. */
int gb_close(gb_file *f, gb_error *err);

/* ---- shape and format ----------------------------------------------- */

int       gb_ndim      (const gb_file *f);
gb_axis   gb_axis_get  (const gb_file *f, int i);   /* 1-based; zeroed if out of range */
int       gb_axis_set  (gb_file *f, int i, gb_axis ax, gb_error *err);
gb_format gb_format_get(const gb_file *f);
int       gb_format_set(gb_file *f, gb_format fmt, gb_error *err);
size_t    gb_esize     (const gb_file *f);
int64_t   gb_size      (const gb_file *f);          /* product of every n */
int64_t   gb_leftsize  (const gb_file *f, int i);   /* product of n_{i+1..ndim} */

/* the element count of a shape a tool is about to declare, by the
 * reader's rule: the product of n[0..nd-1], or -1 when any n is
 * negative or the product overflows int64. a generator asks this
 * before gb_open_write, so an overflowing shape is a refusal and not
 * a header the reader computes as -1 over whatever was written. */
int64_t   gb_shape_size(const int *n, int nd);

const char *gb_format_name (gb_format fmt);
gb_format   gb_format_parse(const char *name);      /* GB_FORMAT_UNKNOWN if unrecognized */
size_t      gb_format_esize(gb_format fmt);         /* 0 if unknown */

/* ---- header keys ----------------------------------------------------- */

/* the getters return 1 when the key is present and convertible, else 0.
 * a returned string is borrowed and stays valid until the key is
 * overwritten or the handle is closed. */
int gb_get_int   (const gb_file *f, const char *key, int    *out);
int gb_get_int64 (const gb_file *f, const char *key, int64_t *out);
int gb_get_float (const gb_file *f, const char *key, double *out);
int gb_get_string(const gb_file *f, const char *key, const char **out);

int gb_put_int   (gb_file *f, const char *key, int         val, gb_error *err);
int gb_put_int64 (gb_file *f, const char *key, int64_t     val, gb_error *err);
int gb_put_float (gb_file *f, const char *key, double      val, gb_error *err);
int gb_put_string(gb_file *f, const char *key, const char *val, gb_error *err);

/* a value written as given, unquoted: one bare token, with no space,
 * quote or = in it, so a number past what gb_put_int64 and
 * gb_put_float hold keeps every digit (issue #601). anything else is
 * refused; gb_put_string quotes it. */
int gb_put_text  (gb_file *f, const char *key, const char *val, gb_error *err);

/* keys in the order they were first assigned. */
int         gb_key_count(const gb_file *f);
const char *gb_key_at   (const gb_file *f, int idx);

/* ---- the history line ------------------------------------------------ */

/* a header carries prose history lines ("# tool version params",
 * docs/specs/rsf-v1.md): the reader keeps them verbatim and in order,
 * a writer re-emits inherited lines (gb_history_add) ahead of its own
 * stamp (gb_history_stamp, one per handle, composed by the CLI layer)
 * before any key. all of it is prose to every parser, and none of it
 * may carry a clock: identical commands write identical bytes. */
int         gb_history_count(const gb_file *f);
const char *gb_history_at   (const gb_file *f, int i);  /* borrowed */
int gb_history_add  (gb_file *f, const char *line, gb_error *err);
int gb_history_stamp(gb_file *f, const char *line, gb_error *err);

/* ---- binary location ------------------------------------------------ */

/* the binary path, or null when the binary is inline in the header
 * stream. gb_binary_offset is the byte offset at which the binary
 * starts, which is 0 for a binary and just past the separator for an
 * inline binary. together these are what a zero-copy mmap needs. */
const char *gb_binary_path  (const gb_file *f);
int64_t     gb_binary_offset(const gb_file *f);

/* binary size in bytes as it actually exists, which a caller compares
 * against gb_size() * gb_esize() to detect a truncated file. -1 when
 * the stream is not seekable and so cannot be measured. */
int64_t gb_binary_bytes(const gb_file *f);

/* ---- bulk io --------------------------------------------------------- */

/* n counts elements, not bytes. the typed calls require the file's
 * data_format to have the matching natural element type: floats for
 * native_float, xdr_float, and ascii_float; ints for native_int; uchars
 * for native_uchar; complex for native_complex; doubles for
 * native_double; shorts for native_short. otherwise the call
 * fails with GB_E_FORMAT and the caller converts explicitly.
 * short counts at end-of-binary are returned, not treated as errors. */

ssize_t gb_read_floats  (gb_file *f, float      *buf, size_t n, gb_error *err);
ssize_t gb_read_ints    (gb_file *f, int32_t    *buf, size_t n, gb_error *err);
ssize_t gb_read_uchars  (gb_file *f, uint8_t    *buf, size_t n, gb_error *err);
ssize_t gb_read_complex (gb_file *f, gb_complex *buf, size_t n, gb_error *err);
ssize_t gb_read_doubles (gb_file *f, double     *buf, size_t n, gb_error *err);
ssize_t gb_read_shorts  (gb_file *f, int16_t    *buf, size_t n, gb_error *err);

ssize_t gb_write_floats (gb_file *f, const float      *buf, size_t n, gb_error *err);
ssize_t gb_write_ints   (gb_file *f, const int32_t    *buf, size_t n, gb_error *err);
ssize_t gb_write_uchars (gb_file *f, const uint8_t    *buf, size_t n, gb_error *err);
ssize_t gb_write_complex(gb_file *f, const gb_complex *buf, size_t n, gb_error *err);
ssize_t gb_write_doubles(gb_file *f, const double     *buf, size_t n, gb_error *err);
ssize_t gb_write_shorts (gb_file *f, const int16_t    *buf, size_t n, gb_error *err);

/* uninterpreted binary bytes, for tools that copy rather than compute.
 * not available for ascii_float, whose binary has no fixed element
 * width on disk. */
ssize_t gb_read_raw (gb_file *f, void       *buf, size_t nbytes, gb_error *err);
ssize_t gb_write_raw(gb_file *f, const void *buf, size_t nbytes, gb_error *err);

/* seek by element. fails on a non-seekable stream and on ascii_float,
 * whose elements are not fixed-width on disk. */
int gb_seek(gb_file *f, int64_t element_offset, gb_whence whence, gb_error *err);

/* current element position, or -1 if unknown. */
int64_t gb_tell(const gb_file *f);

#ifdef __cplusplus
}
#endif

#endif /* GB_FILE_H */
