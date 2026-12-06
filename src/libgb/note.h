/* who hears what an open has to say: the sink for a handle's note.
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
#ifndef GB_NOTE_H
#define GB_NOTE_H

/* the library writes nothing to stderr, so what a reader has to say
 * about a header it read all the same (a d<i> or o<i> that is not a
 * number and reads as its default, docs/specs/rsf-v1.md) is kept on
 * the handle, for gb_open_note. a tool opens its inputs itself and
 * would have to print each note; the cli layer names one function
 * here instead, once, and every gb_open_read and gb_open_header that
 * succeeds hands it each line of the note, without a newline, before
 * it returns. a process-wide setting, as gb_layout_set is: null, the
 * default, tells nobody, and a caller that sets it from two threads
 * locks for itself. not part of the public api (libgb.sym). */
void gb_note_sink_set(void (*fn)(const char *line));

#endif /* GB_NOTE_H */
