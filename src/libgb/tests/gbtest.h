/* the check macros and the report a test binary uses.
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
#ifndef GBTEST_H
#define GBTEST_H

#include <stdio.h>
#include <string.h>

/* a test binary is a plain c99 program that counts its own failures.
 * no framework, because the dependency policy is the whole point of
 * this project and a unit-test library is not worth an entry in it. */

static int gbt_fail;
static int gbt_checks;

#define GBT_LOG(...) do {                                   \
        fprintf(stderr, "%s:%d: ", __FILE__, __LINE__);     \
        fprintf(stderr, __VA_ARGS__);                       \
        fputc('\n', stderr);                                \
        gbt_fail++;                                         \
    } while (0)

#define CHECK(cond) do {                                    \
        gbt_checks++;                                       \
        if (!(cond)) GBT_LOG("check failed: %s", #cond);    \
    } while (0)

#define CHECK_INT(got, want) do {                                       \
        long long g_ = (long long)(got);                                \
        long long w_ = (long long)(want);                               \
        gbt_checks++;                                                   \
        if (g_ != w_)                                                   \
            GBT_LOG("%s: got %lld, want %lld", #got, g_, w_);           \
    } while (0)

#define CHECK_DBL(got, want) do {                                       \
        double g_ = (double)(got);                                      \
        double w_ = (double)(want);                                     \
        gbt_checks++;                                                   \
        if (memcmp(&g_, &w_, sizeof g_) != 0)                           \
            GBT_LOG("%s: got %.17g, want %.17g", #got, g_, w_);         \
    } while (0)

#define CHECK_STR(got, want) do {                                       \
        const char *g_ = (got);                                         \
        const char *w_ = (want);                                        \
        gbt_checks++;                                                   \
        if (g_ == NULL || w_ == NULL || strcmp(g_, w_) != 0)            \
            GBT_LOG("%s: got '%s', want '%s'",                          \
                    #got, g_ ? g_ : "(null)", w_ ? w_ : "(null)");      \
    } while (0)

#define CHECK_NULL(got)     CHECK((got) == NULL)
#define CHECK_NOT_NULL(got) CHECK((got) != NULL)

#define GBT_REPORT(name) do {                                           \
        fprintf(stderr, "%s: %d checks, %d failed\n",                   \
                (name), gbt_checks, gbt_fail);                          \
        return (gbt_fail == 0) ? 0 : 1;                                 \
    } while (0)

#endif /* GBTEST_H */
