/* the header text grammar: parsing and emitting key=value lines.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, August 2026.
 * Updated December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#include <ctype.h>
#include <stdlib.h>
#include <string.h>

#include "hdr.h"

/* the grammar is deliberately permissive, because a header is both
 * metadata and a provenance log: free-form prose is interleaved with
 * key=value tokens and a reader must skip what it does not recognize
 * rather than reject the file. tokens are matched one line at a time,
 * so an unterminated quote can spoil at most its own line. */

static int is_key_start(int c) { return isalpha(c) || c == '_'; }
static int is_key_char (int c) { return isalnum(c) || c == '_'; }
static int is_blank    (int c) { return c == ' '  || c == '\t'; }

/* copy a quoted token body into out, resolving backslash escapes.
 * an escape of anything other than a backslash or a quote is kept
 * verbatim, both characters, so that a windows path or a latex label
 * survives unchanged. */
static void unescape(char *out, const char *src, size_t len, char quote)
{
    size_t i;
    size_t j = 0;

    for (i = 0; i < len; i++) {
        if (src[i] == '\\' && i + 1 < len &&
            (src[i + 1] == '\\' || src[i + 1] == quote)) {
            out[j++] = src[++i];
        } else {
            out[j++] = src[i];
        }
    }
    out[j] = '\0';
}

/* find the closing quote for a token opening at src[0], honouring
 * backslash escapes. returns its index, or -1 if the line ends first. */
static long find_close(const char *src, size_t len, char quote)
{
    size_t i;

    for (i = 1; i < len; i++) {
        if (src[i] == '\\') { i++; continue; }
        if (src[i] == quote) return (long)i;
    }
    return -1;
}

/* the key=value token starting at s[i], if one does: the index just
 * past its '=' (with blanks skipped either side), or 0. */
static size_t token_at(const char *s, size_t len, size_t i)
{
    if (i >= len || !is_key_start((unsigned char)s[i])) return 0;
    while (i < len && is_key_char((unsigned char)s[i])) i++;
    while (i < len && is_blank((unsigned char)s[i])) i++;
    if (i >= len || s[i] != '=') return 0;
    return i + 1;
}

gb_line_kind gb_hdr_line_kind(const char *s, size_t len)
{
    size_t i = 0;

    while (i < len && is_blank((unsigned char)s[i])) i++;
    if (i + 1 < len && s[i] == '#' && s[i + 1] == ' ') return GB_LINE_HISTORY;
    if (token_at(s, len, i) != 0) return GB_LINE_KEYS;
    for (; i < len; i++) {
        if (token_at(s, len, i) != 0) return GB_LINE_HISTORY;
    }
    return GB_LINE_PROSE;
}

static int parse_line(gb_dict *d, const char *s, size_t len, gb_error *err)
{
    size_t i = 0;

    if (gb_hdr_line_kind(s, len) != GB_LINE_KEYS) return 0;
    while (i < len) {
        size_t kbeg;
        size_t kend;
        size_t vbeg;
        char   key[GB_HDR_KEY_MAX];
        size_t klen;
        int    rc;

        if (!is_key_start((unsigned char)s[i])) { i++; continue; }

        kbeg = i;
        while (i < len && is_key_char((unsigned char)s[i])) i++;
        kend = i;

        while (i < len && is_blank((unsigned char)s[i])) i++;
        if (i >= len || s[i] != '=') { i = kend; continue; }
        i++;
        while (i < len && is_blank((unsigned char)s[i])) i++;
        if (i >= len) break;

        klen = kend - kbeg;
        if (klen >= sizeof key) { i = kend; continue; }
        memcpy(key, s + kbeg, klen);
        key[klen] = '\0';

        vbeg = i;
        if (s[i] == '"' || s[i] == '\'') {
            char quote = s[i];
            long close = find_close(s + i, len - i, quote);

            if (close > 0) {
                size_t body = (size_t)close - 1;
                char  *val  = malloc(body + 1);

                if (val == NULL)
                    return gb_error_set(err, GB_E_NOMEM,
                                        "cannot hold value of key '%s'", key);
                unescape(val, s + i + 1, body, quote);
                rc = gb_dict_set(d, key, val, 1, err);
                free(val);
                if (rc != 0) return rc;
                i += (size_t)close + 1;
                continue;
            }
            /* unterminated: a damaged line, refused by its key, since
             * the bare token it would make (a quote and the text after
             * it) would read as the value and travel through every
             * copy. */
            return gb_error_set(err, GB_E_PARSE, "the value of '%s' opens "
                                "a quote that never closes", key);
        }

        while (i < len && !isspace((unsigned char)s[i])) i++;
        if (i > vbeg) {
            size_t vlen = i - vbeg;
            char  *val  = malloc(vlen + 1);

            if (val == NULL)
                return gb_error_set(err, GB_E_NOMEM,
                                    "cannot hold value of key '%s'", key);
            memcpy(val, s + vbeg, vlen);
            val[vlen] = '\0';
            rc = gb_dict_set(d, key, val, 0, err);
            free(val);
            if (rc != 0) return rc;
        }
    }
    return 0;
}

int gb_hdr_key_ok(const char *k)
{
    size_t i;

    if (k == NULL || k[0] == '\0') return 0;
    for (i = 0; k[i] != '\0'; i++) {
        char c = k[i];

        if (i >= GB_HDR_KEY_MAX - 1) return 0;
        if (c == '_' || (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))
            continue;
        if (i > 0 && c >= '0' && c <= '9') continue;
        return 0;
    }
    return 1;
}

int gb_hdr_value_ok(const char *v)
{
    if (v == NULL) return 0;
    return strchr(v, '\n') == NULL && strstr(v, GB_SEP) == NULL;
}

int gb_hdr_value_plain(const char *v)
{
    const char *p;

    if (!gb_hdr_value_ok(v)) return 0;
    for (p = v; *p != '\0'; p++) {
        if (*p == '"') return 0;
        if (*p == '\\' && (p[1] == '\\' || p[1] == '\0')) return 0;
    }
    return 1;
}

int gb_hdr_value_bare(const char *v)
{
    const char *p;

    if (v == NULL || v[0] == '\0' || v[0] == '"' || v[0] == '\'') return 0;
    for (p = v; *p != '\0'; p++)
        if (strchr(" \t\n\v\f\r", *p) != NULL) return 0;
    return 1;
}

int gb_hdr_parse(gb_dict *d, const char *text, size_t len, gb_error *err)
{
    size_t beg = 0;
    size_t i;

    for (i = 0; i <= len; i++) {
        if (i == len || text[i] == '\n') {
            if (i > beg && parse_line(d, text + beg, i - beg, err) != 0)
                return -1;
            beg = i + 1;
        }
    }
    return 0;
}

/* 1 when the byte at p is written behind a backslash: a quote, or a
 * backslash the reader would otherwise pair with what follows it. */
static int escaped(const char *p)
{
    return *p == '"' ||
           (*p == '\\' && (p[1] == '\\' || p[1] == '"' || p[1] == '\0'));
}

size_t gb_hdr_quoted_len(const char *val)
{
    const char *p;
    size_t      n = 2;

    for (p = val; *p != '\0'; p++) n += escaped(p) ? 2 : 1;
    return n;
}

void gb_hdr_quote(char *dst, const char *val)
{
    const char *p;

    *dst++ = '"';
    for (p = val; *p != '\0'; p++) {
        if (escaped(p)) *dst++ = '\\';
        *dst++ = *p;
    }
    *dst++ = '"';
    *dst   = '\0';
}
