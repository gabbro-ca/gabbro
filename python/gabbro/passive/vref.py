# What a table's depth or elevation is counted from.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, January 2027.
#
# Copyright 2027 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2027 The gabbro authors
# Provenance: original work.

# the vertical reference of a table of positions: what its depth or elevation is counted from (issue #713).
'''
What a table's depth or elevation is counted from.

The header key vertical_from, beside vertical, names it
(docs/specs/earthquake-location-v1.md sect. 2, issue #713, ruled by the
maintainer 2026-12-28): "ground" (the ground surface at each point),
"sealevel" (mean sea level), "ellipsoid" (the ellipsoid of the
horizontal datum) or "datum" (a level vertical_datum metres above sea
level). A table without the key says nothing. Two tables of one run
that say different things are refused, naming both; ttfield holds the
same rule in C, in the same words.
'''
import math

FROMS = ('ground', 'sealevel', 'ellipsoid', 'datum')
DOC   = 'the section "Where a depth or an elevation is counted from" of docs/specs/earthquake-location-v1.md'


def _text(v):
    return None if v is None else str(v).strip('"')


def fmt(d):
    '''a datum's height as the messages write it'''
    from ..io import rsf
    return rsf._fmt(float(d))


def said(header, what, fail):
    '''
    The reference a table's header says.

    Args:
        header (dict):     the table's free keys
        what   (str):      the table as the messages name it, stations= or hypo=
        fail   (callable): the tool's refusal, given the line

    Returns:
        (tuple): (from, datum), datum the level's height above sea level [m] where from is "datum", else None;
        None where the header says nothing
    '''
    v = _text(header.get('vertical_from'))
    if not v:
        return None
    if v not in FROMS:
        fail(f'{what} says vertical_from="{v}", which is none of "ground" (the ground surface at each point), '
             f'"sealevel" (mean sea level), "ellipsoid" (the ellipsoid of the horizontal datum) and "datum" (a level '
             f'vertical_datum metres above sea level) ({DOC})')
    if v != 'datum':
        return (v, None)
    try:
        d = float(_text(header.get('vertical_datum')))
    except (TypeError, ValueError):
        d = math.nan
    if not math.isfinite(d):
        fail(f'{what} says vertical_from="datum" and gives no finite vertical_datum, the datum\'s height in metres '
             f'above sea level ({DOC})')
    return ('datum', d)


def words(ref):
    '''a reference in words: from the ground surface, from a datum 1000 m above sea level'''
    if ref[0] == 'datum':
        return f'from a datum {fmt(ref[1])} m above sea level'
    return {'ground': 'from the ground surface', 'sealevel': 'from sea level', 'ellipsoid': 'from the ellipsoid'}[ref[0]]


def agree(tables, fail):
    '''
    The one reference the tables of a run say.

    Args:
        tables (list):     (what, ref) pairs, ref as said() gives it, None for a table that says nothing
        fail   (callable): the tool's refusal, given the line

    Returns:
        (tuple or None): the reference every table that says one says; None where none does
    '''
    stated = [(w, r) for w, r in tables if r is not None]
    for w, r in stated[1:]:
        w0, r0 = stated[0]
        if r != r0:
            put = f'vertical_from={r0[0]}' + (f' vertical_datum={fmt(r0[1])}' if r0[0] == 'datum' else '')
            fail(f'{w0} counts its vertical {words(r0)} (vertical_from="{r0[0]}") and {w} {words(r)} '
                 f'(vertical_from="{r[0]}"), so the two would be read in one frame, off by the difference; shift '
                 f'the depths of {w} to the reference of {w0} and set its key with gb put {put} ({DOC})')
    return stated[0][1] if stated else None


def gather(inputs, fail):
    '''
    The one reference a tool's inputs say, each input's header read
    without writing the input anywhere.

    Args:
        inputs (list):     (name, src) pairs, the parameter's name and its path or store, None where not given
        fail   (callable): the tool's refusal, given the line

    Returns:
        (tuple or None): as agree() gives it
    '''
    from ..io import store
    return agree([(f'{k}=', said(store.as_store(v).header, f'{k}=', fail)) for k, v in inputs if v is not None],
                 fail)


def keys(ref):
    '''the header keys that write a reference; none for None'''
    if ref is None:
        return {}
    out = {'vertical_from': ref[0]}
    if ref[0] == 'datum':
        out['vertical_datum'] = float(ref[1])
    return out
