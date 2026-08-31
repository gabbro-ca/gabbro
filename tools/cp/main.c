/* SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 *
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <stdio.h>

#include "gb/file.h"
#include "gbcli.h"
#include "gbutil.h"
#include "tools.h"

#define CHUNK 65536

static const char *summary = "Copy a file, header and payload.";

static void usage(void)
{
    gbcli_usage_head("cp", summary);
    fprintf(stderr,
            "usage: cp in.rsf out.rsf\n"
            "       cp < in.rsf > out.rsf\n"
            "\n"
            "  --help        this text\n"
            "\n"
            "The payload is copied byte for byte and the header is\n"
            "rewritten, so the copy states its own payload location\n"
            "rather than pointing at the original's.\n");
}

int gb_tool_cp(int argc, char **argv)
{
    gb_args     a;
    gb_error    e;
    gb_file    *in  = NULL;
    gb_file    *out = NULL;
    const char *src;
    const char *dst;
    int         rc  = 0;

    gb_error_clear(&e);
    if (gbcli_parse(&a, gb_tool_find("cp"), argc, argv, &e) != 0) {
        gbcli_free(&a);
        return gbcli_fail("cp", &e);
    }
    if (a.describe) {
        gbcli_describe(gb_tool_find("cp"));
        gbcli_free(&a);
        return 0;
    }
    if (a.version) {
        printf("cp %s\n", GB_VERSION);
        gbcli_free(&a);
        return 0;
    }
    if (gbcli_wants_usage(&a, argc)) {
        usage();
        if (a.help) gbcli_usage_tail(gb_tool_find("cp"));
        rc = a.help ? 0 : 1;
        gbcli_free(&a);
        return rc;
    }

    src = gbcli_input(&a, 0);
    /* `cp in.rsf out.rsf`: the second positional is the destination. */
    dst = gbcli_output(&a, 1);

    in = gb_open_read(src, &e);
    if (in == NULL) { rc = gbcli_fail("cp", &e); goto done; }

    out = gb_open_write(dst, &e);
    if (out == NULL) { rc = gbcli_fail("cp", &e); goto done; }
    if (gbcli_stamp(out, gb_tool_find("cp"), &a, 1, &e) != 0) {
        rc = gbcli_fail("cp", &e);
        goto done;
    }

    if (gb_copy_meta(in, out, &e) != 0) { rc = gbcli_fail("cp", &e); goto done; }

    if (gb_format_get(in) == GB_ASCII_FLOAT) {
        /* an ascii payload has no fixed element width, so it is copied
         * by value and re-emitted rather than by raw bytes. */
        for (;;) {
            float   buf[4096];
            ssize_t got = gb_read_floats(in, buf, 4096, &e);

            if (got < 0)  { rc = gbcli_fail("cp", &e); goto done; }
            if (got == 0) break;
            if (gb_write_floats(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("cp", &e);
                goto done;
            }
        }
    } else {
        for (;;) {
            unsigned char buf[CHUNK];
            ssize_t       got = gb_read_raw(in, buf, sizeof buf, &e);

            if (got < 0)  { rc = gbcli_fail("cp", &e); goto done; }
            if (got == 0) break;
            if (gb_write_raw(out, buf, (size_t)got, &e) < 0) {
                rc = gbcli_fail("cp", &e);
                goto done;
            }
        }
    }

done:
    gb_close(in, &e);
    if (gb_close(out, &e) != 0 && rc == 0) rc = gbcli_fail("cp", &e);
    gbcli_free(&a);
    return rc;
}
