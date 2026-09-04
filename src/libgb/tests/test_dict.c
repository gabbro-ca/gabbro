/* checks for the header key map.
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
#include "dict.h"
#include "gbtest.h"

int main(void)
{
    gb_dict  d;
    gb_error e;
    int      i;

    gb_error_clear(&e);
    gb_dict_init(&d);

    CHECK_INT(gb_dict_count(&d), 0);
    CHECK_NULL(gb_dict_get(&d, "absent"));
    CHECK_INT(gb_dict_index(&d, "absent"), -1);

    CHECK_INT(gb_dict_set(&d, "n1", "100", 0, &e), 0);
    CHECK_INT(gb_dict_set(&d, "n2", "20", 0, &e), 0);
    CHECK_STR(gb_dict_get(&d, "n1"), "100");
    CHECK_INT(gb_dict_count(&d), 2);

    /* last assignment wins, and the key keeps its original slot: this
     * is exactly how an accumulated header re-binds its shape. */
    CHECK_INT(gb_dict_set(&d, "n1", "250", 0, &e), 0);
    CHECK_STR(gb_dict_get(&d, "n1"), "250");
    CHECK_INT(gb_dict_count(&d), 2);
    CHECK_STR(gb_dict_key_at(&d, 0), "n1");
    CHECK_STR(gb_dict_val_at(&d, 0), "250");
    CHECK_STR(gb_dict_key_at(&d, 1), "n2");

    CHECK_INT(gb_dict_quoted(&d, "n1"), 0);
    CHECK_INT(gb_dict_set(&d, "label1", "Time", 1, &e), 0);
    CHECK_INT(gb_dict_quoted(&d, "label1"), 1);

    CHECK_INT(gb_dict_del(&d, "n2"), 1);
    CHECK_INT(gb_dict_del(&d, "n2"), 0);
    CHECK_NULL(gb_dict_get(&d, "n2"));
    CHECK_INT(gb_dict_count(&d), 2);
    CHECK_STR(gb_dict_key_at(&d, 1), "label1");

    CHECK_NULL(gb_dict_key_at(&d, -1));
    CHECK_NULL(gb_dict_key_at(&d, 99));

    /* force at least one growth past the initial capacity. */
    for (i = 0; i < 200; i++) {
        char key[32];

        snprintf(key, sizeof key, "k%d", i);
        CHECK_INT(gb_dict_set(&d, key, "v", 0, &e), 0);
    }
    CHECK_INT(gb_dict_count(&d), 202);
    CHECK_STR(gb_dict_get(&d, "k199"), "v");
    CHECK_STR(gb_dict_get(&d, "n1"), "250");

    gb_dict_free(&d);
    CHECK_INT(gb_dict_count(&d), 0);

    GBT_REPORT("test_dict");
}
