/* the wavelet tool: Generate a Ricker or Ormsby wavelet trace.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, September 2026.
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
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gb/file.h"
#include "fmt.h"
#include "gbcli.h"
#include "tools.h"

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

enum { TYPE_RICKER, TYPE_ORMSBY };

static int parse_type(const char *s)
{
    if (strcmp(s, "ricker") == 0) return TYPE_RICKER;
    if (strcmp(s, "ormsby") == 0) return TYPE_ORMSBY;
    return -1;
}

static double sinc2(double x)
{
    double s;

    if (x == 0.0) return 1.0;
    s = sin(x) / x;
    return s * s;
}

/* the ormsby trapezoid before scaling, ryan (1994). */
static double ormsby(const double *f, double t)
{
    double pt = M_PI * t;

    return (M_PI * f[3] * f[3] / (f[3] - f[2])) * sinc2(pt * f[3])
         - (M_PI * f[2] * f[2] / (f[3] - f[2])) * sinc2(pt * f[2])
         - (M_PI * f[1] * f[1] / (f[1] - f[0])) * sinc2(pt * f[1])
         + (M_PI * f[0] * f[0] / (f[1] - f[0])) * sinc2(pt * f[0]);
}

/* a number for a message, through the header formatter: positional,
 * never an exponent. */
static const char *num(char *buf, double v)
{
    if (gb_fmt_double(buf, GB_NUM_MAX, v) < 0) snprintf(buf, GB_NUM_MAX, "?");
    return buf;
}

int gb_tool_wavelet(int argc, char **argv)
{
    gb_args   a;
    gb_error  e;
    gb_file  *out  = NULL;
    float    *data = NULL;
    gb_axis   ax;
    double    d1, o1, t0, freq, mag, nyq, f[4];
    int       type, n1, i;
    int       rc = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("wavelet"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("wavelet", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("wavelet"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("wavelet %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        gbcli_usage(gb_tool_find("wavelet"), a.help);
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    type = parse_type(gbcli_str(&a, "type", "ricker"));
    if (type < 0) {
        fprintf(stderr, "wavelet: type=%s is not ricker or ormsby\n",
                gbcli_str(&a, "type", "ricker"));
        rc = 1;
        goto done;
    }
    if (!gbcli_has(&a, "n1")) {
        fprintf(stderr, "wavelet: no n1= says how many samples\n");
        rc = 1;
        goto done;
    }
    n1 = gbcli_int(&a, "n1", 0);
    if (n1 < 1) {
        fprintf(stderr, "wavelet: n1=%d must be positive\n", n1);
        rc = 1;
        goto done;
    }
    d1 = gbcli_float(&a, "d1", 0.004);
    if (!(d1 > 0.0)) {
        char b1[GB_NUM_MAX];

        fprintf(stderr, "wavelet: d1=%s is not a positive interval\n",
                num(b1, d1));
        rc = 1;
        goto done;
    }
    o1  = gbcli_float(&a, "o1", 0.0);
    t0  = gbcli_float(&a, "t0", o1 + 0.5 * (double)(n1 - 1) * d1);
    mag = gbcli_float(&a, "mag", 1.0);
    nyq = 1.0 / (2.0 * d1);

    if (type == TYPE_RICKER) {
        if (gbcli_has(&a, "f")) {
            fprintf(stderr, "wavelet: f= is ormsby's; ricker takes "
                    "freq=\n");
            rc = 1;
            goto done;
        }
        freq = gbcli_float(&a, "freq", 25.0);
        if (!(freq > 0.0)) {
            char b1[GB_NUM_MAX];

            fprintf(stderr, "wavelet: freq=%s is not a frequency\n",
                    num(b1, freq));
            rc = 1;
            goto done;
        }
        if (freq >= nyq) {
            char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

            fprintf(stderr, "wavelet: freq=%s is at or past the Nyquist "
                    "1/(2 d1) = %s\n", num(b1, freq), num(b2, nyq));
            rc = 1;
            goto done;
        }
    } else {
        if (gbcli_has(&a, "freq")) {
            fprintf(stderr, "wavelet: freq= is ricker's; ormsby takes "
                    "f=f1,f2,f3,f4\n");
            rc = 1;
            goto done;
        }
        if (!gbcli_has(&a, "f")) {
            fprintf(stderr, "wavelet: type=ormsby needs its corners, "
                    "f=f1,f2,f3,f4\n");
            rc = 1;
            goto done;
        }
        if (gbcli_list("wavelet", "f", gbcli_str(&a, "f", ""), 4, f) != 0) {
            rc = 1;
            goto done;
        }
        if (f[0] < 0.0 || f[0] >= f[1] || f[1] >= f[2] || f[2] >= f[3]) {
            fprintf(stderr, "wavelet: f= must ascend strictly from zero "
                    "or more\n");
            rc = 1;
            goto done;
        }
        if (f[3] >= nyq) {
            char b1[GB_NUM_MAX], b2[GB_NUM_MAX];

            fprintf(stderr, "wavelet: f4=%s is at or past the Nyquist "
                    "1/(2 d1) = %s\n", num(b1, f[3]), num(b2, nyq));
            rc = 1;
            goto done;
        }
        freq = 0.0;
    }

    data = malloc((size_t)n1 * sizeof *data);
    if (data == NULL) {
        fprintf(stderr, "wavelet: out of memory\n");
        rc = 1;
        goto done;
    }

    if (type == TYPE_RICKER) {
        for (i = 0; i < n1; i++) {
            double t = o1 + (double)i * d1 - t0;
            double u = M_PI * freq * t;
            double q = u * u;

            data[i] = (float)(mag * (1.0 - 2.0 * q) * exp(-q));
        }
    } else {
        double peak = ormsby(f, 0.0);

        for (i = 0; i < n1; i++) {
            double t = o1 + (double)i * d1 - t0;

            data[i] = (float)(mag * ormsby(f, t) / peak);
        }
    }

    out = gb_open_write(gbcli_output(&a, 0), &e);
    if (out == NULL) { rc = gbcli_fail("wavelet", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("wavelet"), &a, 0, &e) != 0) {
        rc = gbcli_fail("wavelet", &e);
        goto done;
    }
    ax.n     = n1;
    ax.d     = d1;
    ax.o     = o1;
    ax.label = "Time";
    ax.unit  = "s";
    if (gb_axis_set(out, 1, ax, &e) != 0) {
        rc = gbcli_fail("wavelet", &e);
        goto done;
    }
    if (gb_write_floats(out, data, (size_t)n1, &e) < 0) {
        rc = gbcli_fail("wavelet", &e);
        goto done;
    }

done:
    free(data);
    if (rc != 0) gb_discard(out);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("wavelet", &e);
    gbcli_free(&a);
    return rc;
}
