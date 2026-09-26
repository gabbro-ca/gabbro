/* the header text grammar: parsing and emitting key=value lines.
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
#ifndef GB_HDR_H
#define GB_HDR_H

#include <stdio.h>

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

/* the quoted, escaped form of a token value, "..." with every quote
 * and backslash escaped: its length, and the text into dst, which
 * must hold that length plus a terminator. one rule, both writers. */
size_t gb_hdr_quoted_len(const char *val);
void   gb_hdr_quote     (char *dst, const char *val);

/* emit val as a quoted, escaped header token value. */
int gb_hdr_fput_quoted(FILE *fp, const char *val);

#endif /* GB_HDR_H */
