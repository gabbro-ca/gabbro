/* error values the library returns instead of exiting.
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
 * Provenance: original work.
 */
#include <stdarg.h>
#include <stdio.h>

#include "gb/error.h"

void gb_error_clear(gb_error *err)
{
    if (err == NULL) return;
    err->code   = GB_OK;
    err->msg[0] = '\0';
}

int gb_error_ok(const gb_error *err)
{
    return (err == NULL) || (err->code == GB_OK);
}

const char *gb_error_msg(const gb_error *err)
{
    if (err == NULL)      return "";
    if (err->msg[0] == 0) return gb_code_name(err->code);
    return err->msg;
}

const char *gb_code_name(gb_code code)
{
    switch (code) {
    case GB_OK:            return "ok";
    case GB_E_IO:          return "io error";
    case GB_E_NOMEM:       return "out of memory";
    case GB_E_PARSE:       return "parse error";
    case GB_E_FORMAT:      return "format error";
    case GB_E_RANGE:       return "out of range";
    case GB_E_USAGE:       return "usage error";
    case GB_E_UNSUPPORTED: return "unsupported";
    }
    return "unknown error";
}

int gb_error_set(gb_error *err, gb_code code, const char *fmt, ...)
{
    va_list ap;

    if (err != NULL) {
        err->code = code;
        va_start(ap, fmt);
        vsnprintf(err->msg, sizeof err->msg, fmt, ap);
        va_end(ap);
    }
    return -1;
}
