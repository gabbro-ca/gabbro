/* each tool's build hash: a digest of what the tool is built from, written as a c table for the launcher.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: original work.
 */
#include <dirent.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

/* a tool of the core is one tools/<name>/main.c compiled with the
 * launcher and libgb into gb, so the digest of gb moves with any
 * tool. this program gives each tool a hash of what it is built from
 * instead (docs/design/per-tool-hash.md, ADR 0076): its own folder,
 * every shared file named with -s (all of a folder, its tests folders
 * and dot names aside), every header under tools/, and the build's
 * configuration file (-c: compiler, version, target, flags). it is
 * built and run by the Makefile and by cmake alike, with no python.
 *
 *     toolhash -r ROOT -c CONFIG -o OUT [-s PATH]... [-t NAME]... [-d FILE]...
 *
 * OUT is a c file of {name, hash} rows and gb_tool_build_hash(). it
 * is written only when its text changes, so a build with no change
 * compiles nothing again on its account. when it does change, every
 * FILE named with -d (the object compiled from OUT, and gb) is
 * removed, so a later step of the build makes it again whatever the
 * times say: a make that compares whole seconds took an object
 * compiled in the second OUT was rewritten to be current, and linked
 * the old table (the cmake build; the Makefile compiles the table in
 * the link's own recipe instead). */

#define HEX_CUT 32                  /* 128 bits of the digest, as hex */
#define FORMAT  GB_NAME ".toolhash/1"   /* GB_NAME from meta/project.toml */

static const char *prog = "toolhash";
static clock_t      t0;

/* ---- sha-256, written from FIPS 180-4 sect. 6.2 ---------------------- */

typedef struct {
    uint32_t      h[8];
    unsigned char buf[64];
    size_t        nbuf;
    uint64_t      nbits;
} sha256;

static const uint32_t K[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu,
    0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u, 0xd807aa98u, 0x12835b01u,
    0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u,
    0xc19bf174u, 0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu,
    0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau, 0x983e5152u,
    0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u,
    0x06ca6351u, 0x14292967u, 0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu,
    0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u,
    0xd6990624u, 0xf40e3585u, 0x106aa070u, 0x19a4c116u, 0x1e376c08u,
    0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu,
    0x682e6ff3u, 0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u,
    0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
};

static uint32_t rotr(uint32_t x, unsigned n)
{
    return (x >> n) | (x << (32u - n));
}

static void sha_init(sha256 *s)
{
    static const uint32_t h0[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u
    };

    memcpy(s->h, h0, sizeof h0);
    s->nbuf  = 0;
    s->nbits = 0;
}

static void sha_block(sha256 *s, const unsigned char *p)
{
    uint32_t w[64], a, b, c, d, e, f, g, h, t1, t2;
    int      i;

    for (i = 0; i < 16; i++)
        w[i] = ((uint32_t)p[4 * i] << 24) | ((uint32_t)p[4 * i + 1] << 16)
             | ((uint32_t)p[4 * i + 2] << 8) | (uint32_t)p[4 * i + 3];
    for (i = 16; i < 64; i++) {
        uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);

        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    a = s->h[0]; b = s->h[1]; c = s->h[2]; d = s->h[3];
    e = s->h[4]; f = s->h[5]; g = s->h[6]; h = s->h[7];
    for (i = 0; i < 64; i++) {
        t1 = h + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25))
               + ((e & f) ^ (~e & g)) + K[i] + w[i];
        t2 = (rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22))
               + ((a & b) ^ (a & c) ^ (b & c));
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    s->h[0] += a; s->h[1] += b; s->h[2] += c; s->h[3] += d;
    s->h[4] += e; s->h[5] += f; s->h[6] += g; s->h[7] += h;
}

static void sha_update(sha256 *s, const void *data, size_t n)
{
    const unsigned char *p = data;

    s->nbits += (uint64_t)n * 8u;
    while (n > 0) {
        size_t take = 64 - s->nbuf;

        if (take > n) take = n;
        memcpy(s->buf + s->nbuf, p, take);
        s->nbuf += take;
        p       += take;
        n       -= take;
        if (s->nbuf == 64) {
            sha_block(s, s->buf);
            s->nbuf = 0;
        }
    }
}

/* the digest as lower-case hex, all 64 characters. */
static void sha_hex(sha256 *s, char out[65])
{
    static const char digits[] = "0123456789abcdef";
    uint64_t      nbits = s->nbits;
    unsigned char pad   = 0x80, zero = 0, len[8];
    int           i;

    sha_update(s, &pad, 1);
    while (s->nbuf != 56) sha_update(s, &zero, 1);
    for (i = 0; i < 8; i++)
        len[i] = (unsigned char)(nbits >> (56 - 8 * i));
    sha_update(s, len, 8);
    for (i = 0; i < 32; i++) {
        unsigned v = (unsigned)(s->h[i / 4] >> (24 - 8 * (i % 4))) & 0xffu;

        out[2 * i]     = digits[v >> 4];
        out[2 * i + 1] = digits[v & 0xfu];
    }
    out[64] = '\0';
}

/* ---- the file lists ------------------------------------------------ */

typedef struct {
    char *path;                     /* relative to the root */
    char  hex[65];
} entry;

typedef struct {
    entry *v;
    size_t n, cap;
} list;

static void die(const char *what, const char *path)
{
    fprintf(stderr, "%s: %s: %s\n", prog, what, path);
    exit(1);
}

static char *join(const char *a, const char *b)
{
    size_t na = strlen(a), nb = strlen(b);
    char  *s  = malloc(na + nb + 2);

    if (s == NULL) die("out of memory", a);
    memcpy(s, a, na);
    s[na] = '/';
    memcpy(s + na + 1, b, nb + 1);
    return s;
}

static void file_hex(const char *full, char out[65])
{
    unsigned char buf[65536];
    sha256        s;
    size_t        n;
    FILE         *fp = fopen(full, "rb");

    if (fp == NULL) die("cannot read", full);
    sha_init(&s);
    while ((n = fread(buf, 1, sizeof buf, fp)) > 0) sha_update(&s, buf, n);
    if (ferror(fp)) die("cannot read", full);
    fclose(fp);
    sha_hex(&s, out);
}

static void add(list *l, const char *root, const char *rel)
{
    char *full = join(root, rel);

    if (l->n == l->cap) {
        l->cap = l->cap ? 2 * l->cap : 256;
        l->v   = realloc(l->v, l->cap * sizeof *l->v);
        if (l->v == NULL) die("out of memory", rel);
    }
    l->v[l->n].path = malloc(strlen(rel) + 1);
    if (l->v[l->n].path == NULL) die("out of memory", rel);
    strcpy(l->v[l->n].path, rel);
    file_hex(full, l->v[l->n].hex);
    l->n++;
    free(full);
}

static int ends_with(const char *s, const char *tail)
{
    size_t ns = strlen(s), nt = strlen(tail);

    return ns >= nt && strcmp(s + ns - nt, tail) == 0;
}

/* every regular file under rel, or rel itself when it is a file. a
 * name beginning with a dot is skipped, and so is a folder named
 * tests: neither is compiled into gb. only_h keeps the .h files
 * alone. */
static void walk(list *l, const char *root, const char *rel, int only_h)
{
    char          *full = join(root, rel);
    struct stat    st;
    DIR           *d;
    struct dirent *e;

    if (stat(full, &st) != 0) die("no such file", full);
    if (S_ISREG(st.st_mode)) {
        if (!only_h || ends_with(rel, ".h")) add(l, root, rel);
        free(full);
        return;
    }
    if (!S_ISDIR(st.st_mode)) {
        free(full);
        return;
    }
    d = opendir(full);
    if (d == NULL) die("cannot list", full);
    while ((e = readdir(d)) != NULL) {
        char *sub;

        if (e->d_name[0] == '.') continue;
        if (strcmp(e->d_name, "tests") == 0) continue;
        sub = join(rel, e->d_name);
        walk(l, root, sub, only_h);
        free(sub);
    }
    closedir(d);
    free(full);
}

static int by_path(const void *a, const void *b)
{
    return strcmp(((const entry *)a)->path, ((const entry *)b)->path);
}

/* sorted by path, a path listed twice kept once. */
static void settle(list *l)
{
    size_t i, k = 0;

    if (l->n == 0) return;
    qsort(l->v, l->n, sizeof *l->v, by_path);
    for (i = 1; i < l->n; i++) {
        if (strcmp(l->v[i].path, l->v[k].path) == 0) {
            free(l->v[i].path);
            continue;
        }
        l->v[++k] = l->v[i];
    }
    l->n = k + 1;
}

/* the hash of one tool: the shared list and its own, merged by path. */
static void tool_hash(const list *shared, const list *own, const char *cfg,
                      const char *name, char out[HEX_CUT + 1])
{
    sha256 s;
    char   hex[65];
    size_t i = 0, j = 0;

    sha_init(&s);
    sha_update(&s, FORMAT "\n", strlen(FORMAT) + 1);
    sha_update(&s, "config ", 7);
    sha_update(&s, cfg, 64);
    sha_update(&s, "\n", 1);
    while (i < shared->n || j < own->n) {
        const entry *e;
        int          c;

        if (i == shared->n)    c = 1;
        else if (j == own->n)  c = -1;
        else                   c = strcmp(shared->v[i].path, own->v[j].path);
        if (c < 0)       e = &shared->v[i++];
        else if (c > 0)  e = &own->v[j++];
        else           { e = &own->v[j++]; i++; }
        sha_update(&s, e->path, strlen(e->path));
        sha_update(&s, " ", 1);
        sha_update(&s, e->hex, 64);
        sha_update(&s, "\n", 1);
    }
    sha_update(&s, "tool ", 5);
    sha_update(&s, name, strlen(name));
    sha_update(&s, "\n", 1);
    sha_hex(&s, hex);
    memcpy(out, hex, HEX_CUT);
    out[HEX_CUT] = '\0';
}

/* ---- the output ---------------------------------------------------- */

/* the whole of a file, or NULL when there is none. */
static char *slurp(const char *path, size_t *n)
{
    FILE *fp = fopen(path, "rb");
    char *s;
    long  len;

    if (fp == NULL) return NULL;
    if (fseek(fp, 0, SEEK_END) != 0 || (len = ftell(fp)) < 0) {
        fclose(fp);
        return NULL;
    }
    rewind(fp);
    s = malloc((size_t)len + 1);
    if (s == NULL) die("out of memory", path);
    *n = fread(s, 1, (size_t)len, fp);
    s[*n] = '\0';
    fclose(fp);
    return s;
}

/* a progress bar on a terminal; a build log gets the last line only. */
static void progress(size_t done, size_t total)
{
    if (total == 0 || !isatty(2)) return;
    fprintf(stderr, "\r%s: %3u%% (%lu of %lu tools)", prog,
            (unsigned)(100u * done / total), (unsigned long)done,
            (unsigned long)total);
    if (done == total) fputc('\n', stderr);
}

int main(int argc, char **argv)
{
    const char *root = NULL, *cfgpath = NULL, *outpath = NULL;
    const char **names;
    size_t       nnames = 0, i, nold = 0;
    list         shared = { NULL, 0, 0 };
    char         cfg[65], *text, *old, *tmp;
    size_t       cap = 4096, len = 0;
    int          a;
    FILE        *fp;

    t0    = clock();
    names = malloc((size_t)argc * sizeof *names);
    if (names == NULL) die("out of memory", "argv");
    for (a = 1; a < argc; a++) {
        if (a + 1 >= argc) die("a flag needs a value", argv[a]);
        if      (strcmp(argv[a], "-r") == 0) root    = argv[++a];
        else if (strcmp(argv[a], "-c") == 0) cfgpath = argv[++a];
        else if (strcmp(argv[a], "-o") == 0) outpath = argv[++a];
        else if (strcmp(argv[a], "-s") == 0) { a++; }
        else if (strcmp(argv[a], "-t") == 0) names[nnames++] = argv[++a];
        else if (strcmp(argv[a], "-d") == 0) { a++; }
        else die("unknown flag", argv[a]);
    }
    if (root == NULL || cfgpath == NULL || outpath == NULL)
        die("usage", "toolhash -r ROOT -c CONFIG -o OUT [-s PATH]... [-t NAME]...");

    file_hex(cfgpath, cfg);
    for (a = 1; a < argc; a += 2)
        if (strcmp(argv[a], "-s") == 0) walk(&shared, root, argv[a + 1], 0);

    /* a tool may include a header of another tool's folder, so every
     * header under tools/ is shared by all. */
    {
        char          *tdir = join(root, "tools");
        DIR           *d    = opendir(tdir);
        struct dirent *e;

        if (d == NULL) die("cannot list", tdir);
        while ((e = readdir(d)) != NULL) {
            char *sub;

            if (e->d_name[0] == '.') continue;
            sub = join("tools", e->d_name);
            walk(&shared, root, sub, 1);
            free(sub);
        }
        closedir(d);
        free(tdir);
    }
    settle(&shared);

    text = malloc(cap);
    if (text == NULL) die("out of memory", outpath);
    len = (size_t)snprintf(text, cap,
        "/* each tool's build hash (docs/design/per-tool-hash.md), written by\n"
        " * src/toolhash/toolhash.c from %lu shared files and each tool's folder.\n"
        " * generated in the build folder; do not edit. */\n"
        "#include <stddef.h>\n#include <string.h>\n\n#include \"buildhash.h\"\n\n"
        "static const char *const rows[][2] = {\n",
        (unsigned long)shared.n);
    for (i = 0; i < nnames; i++) {
        list  own = { NULL, 0, 0 };
        char  hash[HEX_CUT + 1], *dir = join("tools", names[i]);
        size_t need;

        walk(&own, root, dir, 0);
        settle(&own);
        tool_hash(&shared, &own, cfg, names[i], hash);
        need = len + strlen(names[i]) + HEX_CUT + 32;
        if (need > cap) {
            while (cap < need) cap *= 2;
            text = realloc(text, cap);
            if (text == NULL) die("out of memory", outpath);
        }
        len += (size_t)snprintf(text + len, cap - len,
                                "    { \"%s\", \"%s\" },\n", names[i], hash);
        while (own.n > 0) free(own.v[--own.n].path);
        free(own.v);
        free(dir);
        progress(i + 1, nnames);
    }
    {
        const char *tail =
            "    { NULL, NULL }\n};\n\n"
            "const char *gb_tool_build_hash(const char *name)\n{\n"
            "    size_t i;\n\n"
            "    if (name == NULL) return NULL;\n"
            "    for (i = 0; rows[i][0] != NULL; i++)\n"
            "        if (strcmp(rows[i][0], name) == 0) return rows[i][1];\n"
            "    return NULL;\n}\n";
        size_t need = len + strlen(tail) + 1;

        if (need > cap) {
            text = realloc(text, need);
            if (text == NULL) die("out of memory", outpath);
        }
        memcpy(text + len, tail, strlen(tail) + 1);
        len += strlen(tail);
    }

    old = slurp(outpath, &nold);
    if (old != NULL && nold == len && memcmp(old, text, len) == 0) {
        fprintf(stderr, "%s: %s unchanged (%.2f s)\n", prog, outpath,
                (double)(clock() - t0) / CLOCKS_PER_SEC);
    } else {
        tmp = malloc(strlen(outpath) + 5);
        if (tmp == NULL) die("out of memory", outpath);
        strcpy(tmp, outpath);
        strcat(tmp, ".tmp");
        fp = fopen(tmp, "wb");
        if (fp == NULL || fwrite(text, 1, len, fp) != len || fclose(fp) != 0)
            die("cannot write", tmp);
        if (rename(tmp, outpath) != 0) die("cannot write", outpath);
        free(tmp);
        for (a = 1; a < argc; a += 2)
            if (strcmp(argv[a], "-d") == 0 && remove(argv[a + 1]) == 0)
                fprintf(stderr, "%s: removed %s, to be made again\n",
                        prog, argv[a + 1]);
        fprintf(stderr, "%s: wrote %s (%.2f s)\n", prog, outpath,
                (double)(clock() - t0) / CLOCKS_PER_SEC);
    }

    /* everything freed, so a sanitized build's leak check passes. */
    free(old);
    free(text);
    while (shared.n > 0) free(shared.v[--shared.n].path);
    free(shared.v);
    free(names);
    return 0;
}
