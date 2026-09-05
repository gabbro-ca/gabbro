/* what every tool does between parsing and streaming: copying shape, format, and free keys from one handle to another.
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
#include <string.h>

#include "gbutil.h"

/* keys the destination handle derives for itself. copying them across
 * would either be ignored or, worse, point the new header at the old
 * file's binary. */
static int is_own_key(const char *k)
{
    static const char *stems[] = { "n", "d", "o", "label", "unit" };
    size_t s;

    if (strcmp(k, "in") == 0 || strcmp(k, "esize") == 0 ||
        strcmp(k, "data_format") == 0) return 1;

    for (s = 0; s < sizeof stems / sizeof stems[0]; s++) {
        size_t n = strlen(stems[s]);

        if (strncmp(k, stems[s], n) == 0 &&
            k[n] >= '1' && k[n] <= '9' && k[n + 1] == '\0') return 1;
    }
    return 0;
}

static int copy_shape_and_keys(const gb_file *in, gb_file *out,
                               const char *skip, gb_error *err)
{
    int    nd   = gb_ndim(in);
    size_t slen = skip ? strlen(skip) : 0;
    int    i;
    int    k;

    for (i = 1; i <= nd; i++) {
        if (gb_axis_set(out, i, gb_axis_get(in, i), err) != 0) return -1;
    }
    for (k = 0; k < gb_history_count(in); k++) {
        if (gb_history_add(out, gb_history_at(in, k), err) != 0) return -1;
    }
    for (k = 0; k < gb_key_count(in); k++) {
        const char *key = gb_key_at(in, k);
        const char *val;

        if (is_own_key(key))                   continue;
        if (slen && strncmp(key, skip, slen) == 0) continue;
        if (!gb_get_string(in, key, &val))     continue;
        if (gb_put_string(out, key, val, err) != 0) return -1;
    }
    return 0;
}

int gb_copy_meta(const gb_file *in, gb_file *out, gb_error *err)
{
    if (gb_format_set(out, gb_format_get(in), err) != 0) return -1;
    return copy_shape_and_keys(in, out, NULL, err);
}

int gb_copy_meta_except_format(const gb_file *in, gb_file *out, gb_error *err)
{
    return copy_shape_and_keys(in, out, NULL, err);
}

int gb_copy_meta_skip(const gb_file *in, gb_file *out, const char *prefix,
                      gb_error *err)
{
    return copy_shape_and_keys(in, out, prefix, err);
}

void gb_unravel(const gb_file *f, int64_t pos, int *idx, int nd)
{
    int i;

    /* axis 1 is the fastest-varying, so it peels off first. */
    for (i = 1; i <= nd; i++) {
        int64_t n = gb_axis_get(f, i).n;

        if (n <= 0) n = 1;
        idx[i - 1] = (int)(pos % n) + 1;
        pos       /= n;
    }
}
