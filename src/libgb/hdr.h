/* the header text grammar: parsing and emitting key=value lines.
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
#ifndef GB_HDR_H
#define GB_HDR_H


#include "dict.h"
#include "gb/error.h"

/* the byte sequence that separates header text from an inline binary
 * in the same stream. absent when the binary lives in a binary. */
#define GB_SEP     "\x0c\x0c\x04"
#define GB_SEP_LEN 3

/* an accumulated header can be long, but not unboundedly so. the cap
 * exists so that reading a header off a pipe cannot buffer a whole
 * binary when the separator is missing. */
#define GB_HDR_MAX (1u << 20)

/* a value or a history line is one line of header text: 1 when v
 * holds no newline and not the separator sequence, else 0. a value
 * with either would write a header the reader splits somewhere else,
 * so a writer refuses it before anything is written. */
int gb_hdr_value_ok(const char *v);

/* a value a tool may take as a parameter: one line, with no double
 * quote and no backslash before another or at its end. such a value
 * is written exactly as it is, which is the one form the reference
 * reader and ours read alike (docs/specs/rsf-v1.md, escapes). 1 or 0. */
int gb_hdr_value_plain(const char *v);

/* a value the reader reads back from a bare token as itself: not
 * empty, no c-locale whitespace in it, and no quote to open it
 * (docs/specs/rsf-v1.md, the grammar). every value the reader takes
 * from a bare token is one, and a copy writes such a value bare
 * again (gb_put_carried, carry.h). 1 or 0. */
int gb_hdr_value_bare(const char *v);

/* the reader binds a key shorter than this and takes a longer run of
 * key characters for prose. */
#define GB_HDR_KEY_MAX 256

/* a key as the grammar binds it (docs/specs/rsf-v1.md, the header
 * grammar): a letter or an underscore, then letters, digits and
 * underscores, under GB_HDR_KEY_MAX characters. 1 or 0. a key
 * holding a newline, a blank, a quote or an equals sign would write
 * a line the reader binds as something else, another key's value
 * among them, so a writer refuses it before anything is written. */
int gb_hdr_key_ok(const char *k);

/* what a line of header text is. a line whose first token is a
 * key=value binding is a KEYS line and every token on it binds. a
 * line that opens with our history mark ("# "), or that opens with
 * prose and carries a key=value token somewhere after it (another
 * program's command line), is a HISTORY line: kept verbatim by a
 * reader, re-emitted verbatim by a writer, and none of its tokens
 * binds. a line with neither is PROSE and is ignored. */
typedef enum { GB_LINE_PROSE, GB_LINE_KEYS, GB_LINE_HISTORY } gb_line_kind;

gb_line_kind gb_hdr_line_kind(const char *s, size_t len);

/* scan header text for key=value tokens and bind them into d. prose
 * that contains no token is ignored, a history line binds nothing.
 * later assignments win. */
int gb_hdr_parse(gb_dict *d, const char *text, size_t len, gb_error *err);

/* the quoted form of a token value, "...": a quote is escaped, and
 * so is a backslash before a backslash, a quote or the closing quote;
 * every other byte is written as it is, so a plain value is written
 * verbatim. its length, and the text into dst, which must hold that
 * length plus a terminator. one rule, both writers. */
size_t gb_hdr_quoted_len(const char *val);
void   gb_hdr_quote     (char *dst, const char *val);

#endif /* GB_HDR_H */
