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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#include "gbcli.h"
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

/* ---- the python seam ------------------------------------------------ */

static const char *g_argv0 = "";

void gbcli_set_argv0(const char *argv0)
{
    g_argv0 = (argv0 != NULL) ? argv0 : "";
}

/* the file argv[0] named: itself when it carries a slash, else the
 * first executable match on PATH, which is what execvp resolved. */
static const char *find_self(const char *argv0, char *buf, size_t n)
{
    const char *p    = getenv("PATH");
    size_t      alen = strlen(argv0);

    if (strchr(argv0, '/') != NULL || p == NULL) return argv0;
    for (;;) {
        const char *colon = strchr(p, ':');
        size_t      len   = (colon != NULL) ? (size_t)(colon - p)
                                            : strlen(p);

        /* explicit copies rather than snprintf: the length guard is
         * ours, and gcc's truncation analysis cannot see it. */
        if (len > 0 && len + alen + 2 <= n) {
            memcpy(buf, p, len);
            buf[len] = '/';
            memcpy(buf + len + 1, argv0, alen + 1);
            if (access(buf, X_OK) == 0) return buf;
        }
        if (colon == NULL) break;
        p = colon + 1;
    }
    return argv0;
}

/* prepend the package directory to PYTHONPATH so a clean checkout
 * works with nothing installed: $GB_PYTHONPATH wins, else walk up
 * from the binary's real location looking for the package in either
 * layout, <root>/python (a checkout) or <prefix>/lib/<name>/python
 * (make install, cmake --install). quietly does nothing when neither
 * is found; a pip-installed package serves. */
static void pkg_pythonpath(void)
{
    static char self[4096];
    static char root[4096];
    static char probe[4400];
    static char merged[8800];
    const char *pkg = getenv("GB_PYTHONPATH");
    const char *old = getenv("PYTHONPATH");
    int         depth;

    if (pkg == NULL || pkg[0] == '\0') {
        pkg = NULL;
        if (realpath(find_self(g_argv0, self, sizeof self), root) != NULL) {
            for (depth = 0; depth < 4; depth++) {
                char *slash = strrchr(root, '/');

                if (slash == NULL || slash == root) break;
                *slash = '\0';
                snprintf(probe, sizeof probe,
                         "%s/python/%s/flow/cli.py", root, GB_NAME);
                if (access(probe, R_OK) == 0) {
                    snprintf(probe, sizeof probe, "%s/python", root);
                    pkg = probe;
                    break;
                }
                snprintf(probe, sizeof probe,
                         "%s/lib/%s/python/%s/flow/cli.py",
                         root, GB_NAME, GB_NAME);
                if (access(probe, R_OK) == 0) {
                    snprintf(probe, sizeof probe, "%s/lib/%s/python",
                             root, GB_NAME);
                    pkg = probe;
                    break;
                }
            }
        }
        if (pkg == NULL) return;
    }
    if (old != NULL && old[0] != '\0')
        snprintf(merged, sizeof merged, "%s:%s", pkg, old);
    else
        snprintf(merged, sizeof merged, "%s", pkg);
    setenv("PYTHONPATH", merged, 1);
}

int gbcli_exec_python(const char *tail, int argc, char **argv)
{
    const char *py = getenv("GB_PYTHON");
    char        module[128];
    char      **pargs;
    int         i;

    if (py == NULL || py[0] == '\0') py = "python3";
    snprintf(module, sizeof module, "%s.%s", GB_NAME, tail);

    pargs = malloc(((size_t)argc + 5) * sizeof *pargs);
    if (pargs == NULL) {
        fprintf(stderr, "%s: out of memory\n", GB_CLI_PREFIX);
        return 127;
    }
    pargs[0] = (char *)py;
    pargs[1] = (char *)"-B";
    pargs[2] = (char *)"-m";
    pargs[3] = module;
    for (i = 0; i < argc; i++) pargs[4 + i] = argv[i];
    pargs[4 + argc] = NULL;

    /* the python side resolves tool names to binaries and stamps
     * histories; the launcher knows where its tools live, what they
     * are called, and which version it is, so it says so. */
    {
        static char self[4096];
        static char bin[4096];

        if (realpath(find_self(g_argv0, self, sizeof self), bin) != NULL) {
            char *slash = strrchr(bin, '/');

            if (slash != NULL && slash != bin) {
                *slash = '\0';
                setenv("GB_BIN", bin, 1);
            }
        }
        setenv("GB_PREFIX", GB_CLI_PREFIX, 1);
        setenv("GB_TOOL_VERSION", GB_VERSION, 1);
    }

    pkg_pythonpath();
    execvp(py, pargs);
    fprintf(stderr, "%s: cannot exec %s: this needs a python3 on PATH "
            "(or $GB_PYTHON)\n", GB_CLI_PREFIX, py);
    free(pargs);
    return 127;
}

int gbcli_run_python(const char *tail, int argc, char **argv)
{
    pid_t pid = fork();
    int   status;

    if (pid < 0) {
        fprintf(stderr, "%s: fork failed\n", GB_CLI_PREFIX);
        return 127;
    }
    if (pid == 0) _exit(gbcli_exec_python(tail, argc, argv));
    if (waitpid(pid, &status, 0) < 0) return 127;
    if (WIFEXITED(status)) return WEXITSTATUS(status);
    return 127;
}
