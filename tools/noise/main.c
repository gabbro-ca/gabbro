/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: original work.
 * Algorithm:  splitmix64 (Vigna, public domain) and Marsaglia's
 *             polar method for the normal variates.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

static const char *summary =
    "Add random noise, or replace the data with it.";

static void usage(void)
{
    gbcli_usage_head("noise", summary);
    fprintf(stderr,
            "usage: noise seed=1 var=0.01 in.rsf out.rsf\n"
            "       noise type=uniform range=0.5 rep=y < in.rsf\n"
            "\n"
            "  seed=0        random seed; the same seed always makes\n"
            "                the same noise\n"
            "  type=normal   normal or uniform\n"
            "  var=1         variance of the normal noise\n"
            "  range=1       half-width of the uniform noise\n"
            "  mean=0        mean of the noise\n"
            "  rep=n         replace the data instead of adding\n"
            "  --help        this text\n"
            "\n"
            "Deterministic by construction: runs repeat exactly, and\n"
            "reproducing an experiment needs only the seed. Float data\n"
            "only; run dd first for anything else.\n");
}

/* splitmix64: one 64-bit state, one mix per draw. */
static uint64_t next64(uint64_t *s)
{
    uint64_t z = (*s += 0x9e3779b97f4a7c15ull);

    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ull;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebull;
    return z ^ (z >> 31);
}

/* uniform in [0,1), from the top 53 bits. */
static double next_unit(uint64_t *s)
{
    return (double)(next64(s) >> 11) * (1.0 / 9007199254740992.0);
}

typedef struct {
    uint64_t s;
    double   spare;         /* the polar method makes two at a time */
    int      have;
} rng;

static double next_normal(rng *r)
{
    double u, v, m;

    if (r->have) {
        r->have = 0;
        return r->spare;
    }
    do {
        u = 2.0 * next_unit(&r->s) - 1.0;
        v = 2.0 * next_unit(&r->s) - 1.0;
        m = u * u + v * v;
    } while (m >= 1.0 || m == 0.0);
    m        = sqrt(-2.0 * log(m) / m);
    r->spare = v * m;
    r->have  = 1;
    return u * m;
}

int gb_tool_noise(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    float      *buf = NULL;
    rng         r;
    const char *type;
    double      mean, sdev, range;
    int         normal, rep;
    ssize_t     got, i;
    int         rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("noise"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("noise", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("noise"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("noise %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("noise"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    type = gbcli_str(&a, "type", "normal");
    if (strcmp(type, "normal") == 0)       normal = 1;
    else if (strcmp(type, "uniform") == 0) normal = 0;
    else {
        fprintf(stderr, "noise: no type named '%s'\n", type);
        gbcli_free(&a);
        return 1;
    }
    if (normal && gbcli_has(&a, "range")) {
        fprintf(stderr, "noise: range= belongs to type=uniform\n");
        gbcli_free(&a);
        return 1;
    }
    if (!normal && gbcli_has(&a, "var")) {
        fprintf(stderr, "noise: var= belongs to type=normal\n");
        gbcli_free(&a);
        return 1;
    }

    sdev = gbcli_float(&a, "var", 1.0);
    if (sdev < 0.0) {
        fprintf(stderr, "noise: var= must not be negative\n");
        gbcli_free(&a);
        return 1;
    }
    sdev  = sqrt(sdev);
    range = gbcli_float(&a, "range", 1.0);
    mean  = gbcli_float(&a, "mean", 0.0);
    rep   = gbcli_bool(&a, "rep", 0);

    memset(&r, 0, sizeof r);
    r.s = (uint64_t)(int64_t)gbcli_int(&a, "seed", 0);

    in = gb_open_read(gbcli_input(&a, 0), &e);
    if (in == NULL) { rc = gbcli_fail("noise", &e); goto done; }

    if (gb_format_get(in) != GB_NATIVE_FLOAT &&
        gb_format_get(in) != GB_XDR_FLOAT &&
        gb_format_get(in) != GB_ASCII_FLOAT) {
        fprintf(stderr, "noise: float data only; run dd first\n");
        rc = 1;
        goto done;
    }

    out = gb_open_write(gbcli_output(&a, 1), &e);
    if (out == NULL) { rc = gbcli_fail("noise", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("noise"), &a, 1, &e) != 0) {
        rc = gbcli_fail("noise", &e);
        goto done;
    }
    if (gb_copy_meta(in, out, &e) != 0) {
        rc = gbcli_fail("noise", &e);
        goto done;
    }

    buf = malloc(CHUNK * sizeof *buf);
    if (buf == NULL) {
        fprintf(stderr, "noise: out of memory\n");
        rc = 1;
        goto done;
    }

    for (;;) {
        got = gb_read_floats(in, buf, CHUNK, &e);
        if (got < 0)  { rc = gbcli_fail("noise", &e); goto done; }
        if (got == 0) break;
        for (i = 0; i < got; i++) {
            double n = mean + (normal
                       ? sdev * next_normal(&r)
                       : range * (2.0 * next_unit(&r.s) - 1.0));

            buf[i] = (float)(rep ? n : (double)buf[i] + n);
        }
        if (gb_write_floats(out, buf, (size_t)got, &e) < 0) {
            rc = gbcli_fail("noise", &e);
            goto done;
        }
    }

done:
    free(buf);
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("noise", &e);
    gbcli_free(&a);
    return rc;
}
