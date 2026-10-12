/* insertion-ordered string map for header keys.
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
#include <stdlib.h>
#include <string.h>

#include "dict.h"

/* headers carry tens of keys, occasionally tens of thousands (a put
 * of ten thousand keys, a header table with a name per row). the
 * items stay in first-assignment order, which iteration needs, and an
 * open-addressed table of indices beside them answers a lookup in
 * constant time, so parsing a header costs the key count and not its
 * square. the table is rebuilt from the items when it fills or when a
 * key is removed, both rare. */

static char *dup_str(const char *s)
{
    size_t n;
    char  *p;

    if (s == NULL) s = "";
    n = strlen(s) + 1;
    p = malloc(n);
    if (p != NULL) memcpy(p, s, n);
    return p;
}

void gb_dict_init(gb_dict *d)
{
    d->items  = NULL;
    d->count  = 0;
    d->cap    = 0;
    d->slots  = NULL;
    d->nslots = 0;
}

void gb_dict_free(gb_dict *d)
{
    int i;

    for (i = 0; i < d->count; i++) {
        free(d->items[i].key);
        free(d->items[i].val);
    }
    free(d->items);
    free(d->slots);
    gb_dict_init(d);
}

/* fnv-1a over the key: any spread will do, the probe is linear. */
static unsigned hash_key(const char *key)
{
    unsigned h = 2166136261u;

    for (; *key != '\0'; key++) {
        h ^= (unsigned char)*key;
        h *= 16777619u;
    }
    return h;
}

/* the table from scratch, sized for the items and their growth: every
 * slot holds an item index or -1. */
static int reindex(gb_dict *d, int cap)
{
    int  n = 16;
    int *p;
    int  i;

    while (n < 2 * cap) n *= 2;
    p = malloc((size_t)n * sizeof *p);
    if (p == NULL) return -1;
    for (i = 0; i < n; i++) p[i] = -1;
    free(d->slots);
    d->slots  = p;
    d->nslots = n;
    for (i = 0; i < d->count; i++) {
        unsigned s = hash_key(d->items[i].key) & (unsigned)(n - 1);

        while (p[s] != -1) s = (s + 1) & (unsigned)(n - 1);
        p[s] = i;
    }
    return 0;
}

int gb_dict_index(const gb_dict *d, const char *key)
{
    unsigned s;
    int      i;

    if (d->slots == NULL) {
        for (i = 0; i < d->count; i++) {
            if (strcmp(d->items[i].key, key) == 0) return i;
        }
        return -1;
    }
    s = hash_key(key) & (unsigned)(d->nslots - 1);
    while (d->slots[s] != -1) {
        if (strcmp(d->items[d->slots[s]].key, key) == 0) return d->slots[s];
        s = (s + 1) & (unsigned)(d->nslots - 1);
    }
    return -1;
}

static int grow(gb_dict *d, gb_error *err)
{
    int     cap = (d->cap == 0) ? 16 : d->cap * 2;
    gb_kv  *p   = realloc(d->items, (size_t)cap * sizeof *p);

    if (p == NULL) return gb_error_set(err, GB_E_NOMEM,
                                       "cannot grow header to %d keys", cap);
    d->items = p;
    d->cap   = cap;
    /* the index is sized with the items, so it is rebuilt only here.
     * without memory for it the scan takes over, as in gb_dict_del:
     * the old table, sized for fewer items, would fill and the probe
     * would never end. */
    if (reindex(d, cap) != 0) {
        free(d->slots);
        d->slots  = NULL;
        d->nslots = 0;
    }
    (void)err;
    return 0;
}

int gb_dict_set(gb_dict *d, const char *key, const char *val, int quoted,
                gb_error *err)
{
    int   idx = gb_dict_index(d, key);
    char *v   = dup_str(val);

    if (v == NULL) return gb_error_set(err, GB_E_NOMEM,
                                       "cannot store value for key '%s'", key);

    /* replacing keeps the original position, so iteration stays in
     * first-assignment order while the value follows last-wins. */
    if (idx >= 0) {
        free(d->items[idx].val);
        d->items[idx].val    = v;
        d->items[idx].quoted = quoted;
        return 0;
    }

    if (d->count == d->cap && grow(d, err) != 0) {
        free(v);
        return -1;
    }

    d->items[d->count].key = dup_str(key);
    if (d->items[d->count].key == NULL) {
        free(v);
        return gb_error_set(err, GB_E_NOMEM, "cannot store key '%s'", key);
    }
    d->items[d->count].val    = v;
    d->items[d->count].quoted = quoted;
    if (d->slots != NULL) {
        unsigned s = hash_key(key) & (unsigned)(d->nslots - 1);

        while (d->slots[s] != -1) s = (s + 1) & (unsigned)(d->nslots - 1);
        d->slots[s] = d->count;
    }
    d->count++;
    return 0;
}

int gb_dict_del(gb_dict *d, const char *key)
{
    int idx = gb_dict_index(d, key);

    if (idx < 0) return 0;
    free(d->items[idx].key);
    free(d->items[idx].val);
    memmove(&d->items[idx], &d->items[idx + 1],
            (size_t)(d->count - idx - 1) * sizeof *d->items);
    d->count--;
    /* every index past idx moved down one; the table is rebuilt, and
     * without memory for it the scan takes over until the next grow. */
    if (d->slots != NULL && reindex(d, d->cap) != 0) {
        free(d->slots);
        d->slots  = NULL;
        d->nslots = 0;
    }
    return 1;
}

const char *gb_dict_get(const gb_dict *d, const char *key)
{
    int idx = gb_dict_index(d, key);

    return (idx < 0) ? NULL : d->items[idx].val;
}

int gb_dict_quoted(const gb_dict *d, const char *key)
{
    int idx = gb_dict_index(d, key);

    return (idx < 0) ? 0 : d->items[idx].quoted;
}

int gb_dict_count(const gb_dict *d)
{
    return d->count;
}

const char *gb_dict_key_at(const gb_dict *d, int idx)
{
    if (idx < 0 || idx >= d->count) return NULL;
    return d->items[idx].key;
}

const char *gb_dict_val_at(const gb_dict *d, int idx)
{
    if (idx < 0 || idx >= d->count) return NULL;
    return d->items[idx].val;
}
