/* round-trip a directory of real rsf files through the writer and compare.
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
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#include "gb/file.h"

#define CHUNK 65536

static int copy_metadata(gb_file *in, gb_file *out, gb_error *err)
{
    int nd = gb_ndim(in);
    int i;
    int k;

    if (gb_format_set(out, gb_format_get(in), err) != 0) return -1;

    for (i = 1; i <= nd; i++) {
        if (gb_axis_set(out, i, gb_axis_get(in, i), err) != 0) return -1;
    }

    /* carry the free keys across so that the rewritten header keeps
     * whatever provenance the original accumulated. */
    for (k = 0; k < gb_key_count(in); k++) {
        const char *key = gb_key_at(in, k);
        const char *val;

        if (strcmp(key, "in") == 0 || strcmp(key, "esize") == 0 ||
            strcmp(key, "data_format") == 0) continue;
        if (strlen(key) == 2 && key[1] >= '1' && key[1] <= '9' &&
            (key[0] == 'n' || key[0] == 'd' || key[0] == 'o')) continue;
        if (!gb_get_string(in, key, &val)) continue;
        if (gb_put_string(out, key, val, err) != 0) return -1;
    }
    return 0;
}

/* returns 0 on success, 1 on a mismatch, 2 on an error. */
static int roundtrip(const char *src, const char *dst)
{
    gb_error       e;
    gb_file       *in;
    gb_file       *out;
    unsigned char  buf[CHUNK];
    unsigned char  back[CHUNK];
    ssize_t        got;
    int64_t        total = 0;
    int64_t        want;
    int            rc    = 0;

    gb_error_clear(&e);
    in = gb_open_read(src, &e);
    if (in == NULL) {
        fprintf(stderr, "ERR   %s: %s\n", src, gb_error_msg(&e));
        return 2;
    }

    if (gb_format_get(in) == GB_ASCII_FLOAT) {
        fprintf(stderr, "SKIP  %s: ascii binary is compared by value, "
                        "not by byte\n", src);
        gb_close(in, &e);
        return 0;
    }

    want = gb_size(in) * (int64_t)gb_esize(in);
    if (gb_binary_bytes(in) != want) {
        fprintf(stderr, "HDR   %s: declared %lld bytes, binary holds %lld\n",
                src, (long long)want, (long long)gb_binary_bytes(in));
        gb_close(in, &e);
        return 1;
    }

    out = gb_open_write(dst, &e);
    if (out == NULL) {
        fprintf(stderr, "ERR   %s: %s\n", dst, gb_error_msg(&e));
        gb_close(in, &e);
        return 2;
    }
    if (copy_metadata(in, out, &e) != 0) {
        fprintf(stderr, "ERR   %s: %s\n", src, gb_error_msg(&e));
        gb_close(in, &e);
        gb_close(out, &e);
        return 2;
    }

    while ((got = gb_read_raw(in, buf, sizeof buf, &e)) > 0) {
        if (gb_write_raw(out, buf, (size_t)got, &e) < 0) {
            fprintf(stderr, "ERR   %s: %s\n", dst, gb_error_msg(&e));
            rc = 2;
            break;
        }
        total += got;
    }
    if (got < 0) {
        fprintf(stderr, "ERR   %s: %s\n", src, gb_error_msg(&e));
        rc = 2;
    }

    gb_close(in, &e);
    if (gb_close(out, &e) != 0) {
        fprintf(stderr, "ERR   %s: %s\n", dst, gb_error_msg(&e));
        rc = 2;
    }
    if (rc != 0) return rc;

    if (total != want) {
        fprintf(stderr, "PAY   %s: copied %lld bytes, wanted %lld\n",
                src, (long long)total, (long long)want);
        return 1;
    }

    /* read the rewritten file back and compare against the original. */
    in  = gb_open_read(src, &e);
    out = gb_open_read(dst, &e);
    if (in == NULL || out == NULL) {
        fprintf(stderr, "ERR   %s: cannot reopen for compare: %s\n",
                src, gb_error_msg(&e));
        gb_close(in, &e);
        gb_close(out, &e);
        return 2;
    }

    if (gb_ndim(in) != gb_ndim(out) || gb_size(in) != gb_size(out) ||
        gb_format_get(in) != gb_format_get(out)) {
        fprintf(stderr, "HDR   %s: shape or format changed on rewrite\n", src);
        rc = 1;
    }
    for (;;) {
        ssize_t a = gb_read_raw(in,  buf,  sizeof buf,  &e);
        ssize_t b = gb_read_raw(out, back, sizeof back, &e);

        if (a < 0 || b < 0) { rc = 2; break; }
        if (a != b || (a > 0 && memcmp(buf, back, (size_t)a) != 0)) {
            fprintf(stderr, "PAY   %s: rewritten binary differs\n", src);
            rc = 1;
            break;
        }
        if (a == 0) break;
    }

    gb_close(in, &e);
    gb_close(out, &e);
    return rc;
}

static int ends_with_rsf(const char *name)
{
    size_t n = strlen(name);

    return n > 4 && strcmp(name + n - 4, ".rsf") == 0;
}

int main(int argc, char **argv)
{
    DIR           *dir;
    struct dirent *ent;
    char           src[2048];
    char           dst[2048];
    int            total = 0;
    int            ok    = 0;
    int            bad   = 0;
    int            errs  = 0;

    if (argc < 3) {
        fprintf(stderr, "usage: corpus_roundtrip <corpus-dir> <scratch-dir>\n");
        return 2;
    }

    dir = opendir(argv[1]);
    if (dir == NULL) {
        fprintf(stderr, "corpus directory '%s' not present; skipping\n", argv[1]);
        return 77;                      /* ctest treats 77 as skipped */
    }

    /* the rewritten copy is scratch: one self-contained file each,
     * so the test needs no GB_DATAPATH and leaves no mirror behind.
     * the layout is not what this test measures (ADR 0013). */
    gb_layout_set(GB_LAYOUT_PACKED);

    while ((ent = readdir(dir)) != NULL) {
        int rc;

        if (!ends_with_rsf(ent->d_name)) continue;
        snprintf(src, sizeof src, "%s/%s", argv[1], ent->d_name);
        snprintf(dst, sizeof dst, "%s/%s", argv[2], ent->d_name);

        total++;
        rc = roundtrip(src, dst);
        if (rc == 0)      ok++;
        else if (rc == 1) bad++;
        else              errs++;
    }
    closedir(dir);

    printf("total: %d  ok: %d  mismatch: %d  errors: %d\n",
           total, ok, bad, errs);

    if (total == 0) {
        fprintf(stderr, "no .rsf files in '%s'; skipping\n", argv[1]);
        return 77;
    }
    return (ok == total) ? 0 : 1;
}
