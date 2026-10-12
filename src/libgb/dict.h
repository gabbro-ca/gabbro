/* insertion-ordered string map for header keys.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated October 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#ifndef GB_DICT_H
#define GB_DICT_H

#include "gb/error.h"

/* insertion-ordered string map with last-assignment-wins semantics,
 * which is how an rsf header accumulates: a key may be assigned many
 * times down the header and the final binding is the effective one.
 * re-assigning a key updates its value in place and keeps its original
 * position, so iteration order is first-assignment order.
 *
 * private to libgb; not installed. */

typedef struct {
    char *key;
    char *val;
    int   quoted;               /* value was written as a quoted string */
} gb_kv;

typedef struct {
    gb_kv *items;
    int    count;
    int    cap;
    int   *slots;               /* open-addressed index into items, or null */
    int    nslots;              /* a power of two, at least twice count      */
} gb_dict;

void gb_dict_init(gb_dict *d);
void gb_dict_free(gb_dict *d);

int gb_dict_set(gb_dict *d, const char *key, const char *val, int quoted,
                gb_error *err);
int gb_dict_del(gb_dict *d, const char *key);   /* 1 if removed, 0 if absent */

const char *gb_dict_get   (const gb_dict *d, const char *key);
int         gb_dict_quoted(const gb_dict *d, const char *key);
int         gb_dict_index (const gb_dict *d, const char *key);  /* -1 if absent */

int         gb_dict_count (const gb_dict *d);
const char *gb_dict_key_at(const gb_dict *d, int idx);
const char *gb_dict_val_at(const gb_dict *d, int idx);

#endif /* GB_DICT_H */
