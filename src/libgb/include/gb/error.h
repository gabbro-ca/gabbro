/* error values the library returns instead of exiting.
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
#ifndef GB_ERROR_H
#define GB_ERROR_H

#ifdef __cplusplus
extern "C" {
#endif

/* library code never aborts, never writes to stderr, and never keeps
 * global error state. every fallible call takes a caller-owned
 * gb_error out-parameter, which may be null if the caller does not
 * care why the call failed. the cli shim decides whether to die. */

/* room for a message that names two paths of the mirror's length
 * (the 2026-10-10 review, L3): the mirror rule makes binary paths
 * long by design, and a message cut mid-path loses the one thing it
 * is about. */
#define GB_ERR_MSG_MAX 4096

typedef enum {
    GB_OK           = 0,    /* no error                                  */
    GB_E_IO         = 1,    /* open, read, write, or seek failed         */
    GB_E_NOMEM      = 2,    /* allocation failed                         */
    GB_E_PARSE      = 3,    /* header text is malformed                  */
    GB_E_FORMAT     = 4,    /* header parsed but describes no usable data */
    GB_E_RANGE      = 5,    /* index, count, or offset out of bounds     */
    GB_E_USAGE      = 6,    /* caller violated the api contract          */
    GB_E_UNSUPPORTED = 7    /* well-formed but unimplemented feature     */
} gb_code;

typedef struct {
    gb_code code;
    char    msg[GB_ERR_MSG_MAX];
} gb_error;

#if defined(__GNUC__) || defined(__clang__)
#define GB_PRINTF(fmt_idx, arg_idx) \
    __attribute__((format(printf, fmt_idx, arg_idx)))
#else
#define GB_PRINTF(fmt_idx, arg_idx)
#endif

void        gb_error_clear(gb_error *err);
int         gb_error_ok   (const gb_error *err);   /* 1 if no error; null is ok */
const char *gb_error_msg  (const gb_error *err);
const char *gb_code_name  (gb_code code);

/* record code and a formatted message in err, if err is non-null.
 * always returns -1, so a caller can `return gb_error_set(...)`. */
int gb_error_set(gb_error *err, gb_code code, const char *fmt, ...) GB_PRINTF(3, 4);

#ifdef __cplusplus
}
#endif

#endif /* GB_ERROR_H */
