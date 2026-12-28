/* what a tool carries from its input's header: a key written as the input read it.
 *
 * Written by Aaron Girard, Center for Wave Phenomena,
 * Colorado School of Mines, December 2026.
 *
 * Copyright 2026 The gabbro authors
 *
 * SPDX-License-Identifier: Apache-2.0
 * SPDX-FileCopyrightText: 2026 The gabbro authors
 * Provenance: implements RSF v1, see docs/specs/rsf-v1.md
 */
#ifndef GB_CARRY_H
#define GB_CARRY_H

#include "gb/error.h"
#include "gb/file.h"

/* bind key in f to val, written as the key src of from was read: bare
 * when from read src bare and val is one bare token
 * (gb_hdr_value_bare), else quoted, as gb_put_string writes it. a key
 * a tool copies from its input keeps its form, so a number the input
 * gave bare is not handed on as text (docs/specs/rsf-v1.md, the
 * grammar; issue #708). src may differ from key, for a key that
 * follows its axis, and val from src's value, for an axis number
 * renumbered; a src that from does not bind is written quoted. 0, or
 * -1 with err set. not part of the public api (libgb.sym). */
int gb_put_carried(gb_file *f, const char *key, const char *val,
                   const gb_file *from, const char *src, gb_error *err);

#endif /* GB_CARRY_H */
