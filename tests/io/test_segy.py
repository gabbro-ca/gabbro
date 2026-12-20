#!/usr/bin/env python3
# the segy suite: both directions of every conversion rule in the spec.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements SEG-Y rev 1 and rev 2, see docs/specs/segy-v1.md
'''
the segy suite: both directions of every conversion rule in the spec.

The fixtures here are built by hand with struct.pack and an
independent IBM packer written from the standard's own formula, never
by the module under test, so a bug cannot cancel itself out. The
round-trip checks are the phase 6 exit condition in miniature:
read(write(x)) is byte-identical for every word the standard allows.

    python3 -B tests/io/test_segy.py
'''
import struct
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent
                       / 'python'))

from gabbro.io import segy                                    # noqa: E402

CHECKS = 0
FAILED = 0


def check(cond, what):
    global CHECKS, FAILED
    CHECKS += 1
    if not cond:
        FAILED += 1
        print(f'FAIL: {what}')


def refuses(fn, what, needle=''):
    try:
        fn()
    except segy.SegyError as exc:
        check(needle in str(exc),
              f'{what}: message {str(exc)!r} lacks {needle!r}')
    else:
        check(False, f'{what}: no refusal')


## ---- an independent IBM packer, from the standard's formula ---------

def pack_ibm(x):
    '''sign, excess-64 hexadecimal exponent, normalized 24-bit
    fraction, per rev 1 Appendix E. scalar, slow, and independent of
    the module under test.'''
    if x == 0:
        return 0
    s = 0
    if x < 0:
        s, x = 1, -x
    e = 0
    while x >= 1.0:
        x /= 16.0
        e += 1
    while x < 1.0 / 16.0:
        x *= 16.0
        e -= 1
    frac = int(round(x * 0x1000000))
    if frac == 0x1000000:
        frac = 0x100000
        e += 1
    return (s << 31) | ((e + 64) << 24) | frac


def test_ibm_known_words():
    ## worked examples, each checked by hand from the formula:
    ## value = sign * fraction * 16^(exponent-64).
    known = [
        (0x42640000, 100.0),        # 0x64/2^24 * 16^2 = (100/256)*256
        (0xC276A000, -118.625),
        (0x41100000, 1.0),
        (0x40800000, 0.5),
        (0x3F100000, 1.0 / 256.0),  # (1/16) * 16^-1
        (0x461C4000, 1851392.0),    # frac * 16^6 = the raw fraction
        (0x00000000, 0.0),
    ]
    words = np.array([w for w, _ in known], dtype=np.uint32)
    vals, irregular = segy.ibm_to_ieee(words)
    for (w, want), got in zip(known, vals):
        check(got == np.float32(want), f'ibm {w:#010x} -> {got}, '
              f'want {want}')
    check(irregular == 0, 'known words counted as irregular')

    back = segy.ieee_to_ibm(vals)
    check((back == words).all(), 'known words do not round trip')

    ## the independent packer agrees with the module's encoder.
    for _, want in known:
        check(segy.ieee_to_ibm(np.float32([want]))[0] == pack_ibm(want),
              f'encoder disagrees with the appendix formula on {want}')


def test_ibm_round_trip_random():
    rng = np.random.default_rng(0)
    sign = rng.integers(0, 2, 4096, dtype=np.uint32) << 31
    expo = rng.integers(44, 84, 4096, dtype=np.uint32) << 24
    frac = rng.integers(0x100000, 0x1000000, 4096, dtype=np.uint32)
    words = sign | expo | frac
    vals, irregular = segy.ibm_to_ieee(words)
    check(irregular == 0, 'normalized words counted as irregular')
    back = segy.ieee_to_ibm(vals)
    check((back == words).all(),
          'normalized ibm words do not round trip bit for bit')

    ## every float32 converts to ibm and back within 3 low bits of
    ## the 24-bit significand (the hex alignment loss the spec names).
    f32 = rng.standard_normal(4096).astype(np.float32) * 1e3
    again, _ = segy.ibm_to_ieee(segy.ieee_to_ibm(f32))
    err = np.abs(again.astype(np.float64) - f32.astype(np.float64))
    tol = np.abs(f32) * 2.0 ** -21
    check((err <= tol).all(), 'float32 -> ibm -> float32 error '
          'exceeds 3 low bits')


def test_ibm_edges():
    ## dirty zero and an unnormalized fraction: read, counted, and
    ## corrected on write, per the spec.
    words = np.array([0x41000000, 0x40080000], dtype=np.uint32)
    vals, irregular = segy.ibm_to_ieee(words)
    check(irregular == 2, f'irregular count {irregular}, want 2')
    check(vals[0] == 0.0, 'dirty zero did not read as zero')
    check(vals[1] == np.float32(0.03125),
          'unnormalized fraction read wrong')
    back = segy.ieee_to_ibm(vals)
    check(back[0] == 0 and back[1] == pack_ibm(0.03125),
          'irregular words were not corrected to normal form')

    ## zero of either sign is the all-zero word.
    z = segy.ieee_to_ibm(np.array([0.0, -0.0], dtype=np.float32))
    check((z == 0).all(), 'signed zero did not write as the zero word')

    refuses(lambda: segy.ieee_to_ibm(np.float32([np.nan])),
            'nan into ibm', 'IBM')
    refuses(lambda: segy.ibm_to_ieee(
        np.array([0x7F800001], dtype=np.uint32)),
        'ibm beyond ieee range', 'range')

    ## the float32 subnormal band keeps fewer than 24 bits: a word it
    ## cannot hold exactly is a refusal, never a silent rounding, and
    ## one it can hold (a power of two at 2^-140) reads exactly (the
    ## 2026-09-26 review; spec, conversion rules).
    refuses(lambda: segy.ibm_to_ieee(
        np.array([(64 - 36) << 24 | 0x123457], dtype=np.uint32)),
        'ibm in the subnormal band, inexact', 'exactly')
    exact, _ = segy.ibm_to_ieee(np.array([(64 - 35) << 24 | 0x100000],
                                         dtype=np.uint32))
    check(float(exact[0]) == 2.0 ** -144,
          f'ibm 2^-144 read as {float(exact[0])!r}, want exactly 2^-144')


## ---- a hand-built rev 1 file ----------------------------------------

def build_file(path, ntraces=3, ns=5, fmt=1, little=False, rev=(1, 0),
               ntext_field=0, xtext_records=(), endian_tag=False,
               trailer=0, maxtrh=0, junk_trace_bytes=False,
               junk_reel_bytes=False, ns_override=None,
               stated_ntraces=0, values=None):
    '''a SEG-Y file from struct.pack alone.'''
    bo = '<' if little else '>'
    cards = [f'C{k:>2d} HAND BUILT TEST LINE'.ljust(80)
             for k in range(1, 41)]
    text = ''.join(cards).encode('cp037')

    reel = bytearray(400)
    reel[12:14] = struct.pack(bo + 'h', ntraces)     # ntrpr
    reel[16:18] = struct.pack(bo + 'h', 4000)        # hdt
    reel[20:22] = struct.pack(bo + 'h', ns)          # hns
    reel[24:26] = struct.pack(bo + 'h', fmt)
    reel[28:30] = struct.pack(bo + 'h', 2)           # tsort
    reel[54:56] = struct.pack(bo + 'h', 1)           # mfeet
    if endian_tag:
        reel[96:100] = struct.pack(bo + 'I', 16909060)
    reel[300] = rev[0]
    reel[301] = rev[1]
    reel[302:304] = struct.pack(bo + 'h', 1)         # fixlen
    reel[304:306] = struct.pack(bo + 'h', ntext_field)
    if maxtrh:
        reel[306:310] = struct.pack(bo + 'I', maxtrh)
    if stated_ntraces:
        reel[312:320] = struct.pack(bo + 'Q', stated_ntraces)
    if trailer:
        reel[328:332] = struct.pack(bo + 'i', trailer)
    if junk_reel_bytes:
        reel[150] = 7                                # inside 3301-3500

    out = bytearray()
    out += text
    out += reel
    for rec in xtext_records:
        out += rec

    for t in range(ntraces):
        hdr = bytearray(240)
        hdr[0:4]     = struct.pack(bo + 'i', t + 1)           # tracl
        hdr[4:8]     = struct.pack(bo + 'i', t + 1)           # tracr
        hdr[28:30]   = struct.pack(bo + 'h', 1)               # trid
        hdr[36:40]   = struct.pack(bo + 'i', 100 * (t + 1))   # offset
        hdr[70:72]   = struct.pack(bo + 'h', -100)            # scalco
        hdr[114:116] = struct.pack(bo + 'h',
                                   ns if ns_override is None
                                   else ns_override[t])
        hdr[116:118] = struct.pack(bo + 'h', 4000)            # dt
        hdr[108:110] = struct.pack(bo + 'h', 120)             # delrt
        hdr[218:220] = struct.pack(bo + 'h', 1)               # sedir hi
        hdr[220:224] = struct.pack(bo + 'I', 2)               # sedir lo
        if junk_trace_bytes:
            hdr[236] = 9                                      # in 233-240
        out += hdr
        for s in range(ns):
            v = values[t][s] if values is not None \
                else (t + 1) * 10.0 + s
            if fmt == 1:
                out += struct.pack(bo + 'I', pack_ibm(v))
            elif fmt == 2:
                out += struct.pack(bo + 'i', int(v))
            elif fmt == 3:
                out += struct.pack(bo + 'h', int(v))
            elif fmt == 5:
                out += struct.pack(bo + 'f', v)
            elif fmt == 8:
                out += struct.pack(bo + 'b', int(v))
            elif fmt == 11:
                out += struct.pack(bo + 'H', int(v))
            elif fmt == 16:
                out += struct.pack(bo + 'B', int(v))
    Path(path).write_bytes(bytes(out))
    return bytes(out)


def test_read_hand_built(tmp_path):
    path = tmp_path / 'line.sgy'
    build_plain(path)
    f = segy.open(path)
    check(f.ntraces == 3 and f.ns == 5, f'geometry {f.ntraces}x{f.ns}')
    check(f.format == 1 and not f.little, 'format or endian wrong')
    check(f.revision == (1, 0), f'revision {f.revision}')
    check(f.ebcdic, 'ebcdic header not recognized')
    check(f.reel['hdt'] == 4000 and f.reel['tsort'] == 2
          and f.reel['mfeet'] == 1, 'reel fields wrong')
    check(f.text().startswith('C 1 HAND BUILT TEST LINE'),
          'text header decode wrong')

    hdr = f.headers
    check(hdr.shape == (3, 92), f'header table shape {hdr.shape}')
    check(list(hdr[:, 11]) == [100, 200, 300], 'offset rows wrong')
    check(hdr[0, 20] == -100, 'scalco row wrong')
    check((hdr[:, 38] == 5).all() and (hdr[:, 39] == 4000).all(),
          'ns or dt rows wrong')
    check((hdr[:, 35] == 120).all(), 'delrt rows wrong')


def test_sedir(tmp_path):
    ## build_file writes bytes 219-220 as 1 and 221-224 as a 4-byte 2,
    ## which the three-way rev 2 reading of the field decodes as
    ## inclinations (1, 0, 2); the bytes ride the rows verbatim.
    path = tmp_path / 'sedir.sgy'
    build_file(path)
    hdr = segy.open(path).headers
    check((hdr[:, 84] == 1).all() and (hdr[:, 85] == 0).all()
          and (hdr[:, 86] == 2).all(), 'sedir rows decode wrong')


def build_plain(path, **kw):
    '''build_file with a sedir that fits, the common case.'''
    data = build_file(path, **kw)
    raw = bytearray(data)
    ## rewrite the sedir bytes of every trace to hi=0, lo=1234.
    ns = kw.get('ns', 5)
    fmt = kw.get('fmt', 1)
    esize = {1: 4, 2: 4, 3: 2, 5: 4, 8: 1, 16: 1, 11: 2}[fmt]
    little = kw.get('little', False)
    bo = '<' if little else '>'
    off = 3600 + 3200 * len(kw.get('xtext_records', ()))
    block = 240 + ns * esize
    n = kw.get('ntraces', 3)
    for t in range(n):
        base = off + t * block
        raw[base + 218:base + 220] = struct.pack(bo + 'h', 0)
        raw[base + 220:base + 224] = struct.pack(bo + 'I', 1234)
    Path(path).write_bytes(bytes(raw))
    return bytes(raw)


def test_round_trip_ibm(tmp_path):
    path = tmp_path / 'rt.sgy'
    original = build_plain(path)
    f = segy.open(path)
    check((f.headers[:, 86] == 1234).all(), 'sediri rows wrong')
    vals = f.data
    want = np.array([[(t + 1) * 10.0 + s for s in range(5)]
                     for t in range(3)], dtype=np.float32)
    check((vals == want).all(), 'ibm sample values wrong')

    out = tmp_path / 'rt_out.sgy'
    segy.write(out, f.data, headers=f.headers, reel=f.reel,
               text=f.text_bytes)
    check(out.read_bytes() == original,
          'ibm file did not round trip byte for byte')


def test_round_trip_formats(tmp_path):
    for fmt, dtype in [(2, np.int32), (3, np.int32), (5, np.float32),
                       (8, np.int32), (11, np.int32), (16, np.uint8)]:
        path = tmp_path / f'f{fmt}.sgy'
        original = build_plain(path, fmt=fmt)
        f = segy.open(path)
        check(f.data.dtype == dtype,
              f'format {fmt} decoded as {f.data.dtype}')
        check(f.data[2, 4] == 34, f'format {fmt} value wrong')
        out = tmp_path / f'f{fmt}_out.sgy'
        segy.write(out, f.data, headers=f.headers, reel=f.reel,
                   text=f.text_bytes, fmt=fmt)
        check(out.read_bytes() == original,
              f'format {fmt} did not round trip byte for byte')


def test_little_endian(tmp_path):
    path = tmp_path / 'little.sgy'
    build_plain(path, little=True, fmt=5, rev=(2, 0), endian_tag=True)
    f = segy.open(path)
    check(f.little, 'endian constant did not settle little')
    check(f.reel['hdt'] == 4000, 'little-endian reel decode wrong')
    check(f.data[1, 2] == np.float32(22.0),
          'little-endian samples wrong')
    check((f.headers[:, 11] == [100, 200, 300]).all(),
          'little-endian header rows wrong')
    ## the writer emits big-endian only; the round trip back is a
    ## byte-identical read, not byte-identical bytes, so compare reads.
    out = tmp_path / 'little_out.sgy'
    segy.write(out, f.data, headers=f.headers, reel=f.reel,
               text=f.text_bytes, fmt=5)
    g = segy.open(out)
    check(not g.little and (g.data == f.data).all()
          and (g.headers == f.headers).all(),
          'little-endian file did not survive the trip to big')


def test_no_endian_tag_heuristic(tmp_path):
    ## no constant: the format code only reads sensibly one way.
    path = tmp_path / 'heur.sgy'
    build_plain(path, little=True, fmt=5)
    f = segy.open(path)
    check(f.little, 'format-code heuristic did not settle little')
    check(f.data[0, 0] == np.float32(10.0), 'heuristic read wrong')


def test_xtext(tmp_path):
    rec1 = '((Stanza One))\nkey = value'.ljust(3200)[:3200] \
        .encode('cp037')
    endtext = '((SEG: EndText))'.ljust(3200)[:3200].encode('cp037')

    path = tmp_path / 'xt.sgy'
    original = build_plain(path, ntext_field=2,
                           xtext_records=(rec1, endtext))
    f = segy.open(path)
    check(len(f.xtext_bytes) == 2, 'counted extended records wrong')
    check(f.xtext()[0].startswith('((Stanza One))'),
          'extended record decode wrong')
    out = tmp_path / 'xt_out.sgy'
    segy.write(out, f.data, headers=f.headers, reel=f.reel,
               text=f.text_bytes, xtext=f.xtext_bytes)
    check(out.read_bytes() == original,
          'extended textual records did not round trip')

    path2 = tmp_path / 'xtvar.sgy'
    build_plain(path2, ntext_field=-1, xtext_records=(rec1, endtext))
    g = segy.open(path2)
    check(len(g.xtext_bytes) == 2,
          'ntext=-1 EndText scan found the wrong count')


def test_refusals(tmp_path):
    path = tmp_path / 'base.sgy'
    build_plain(path)

    try:
        segy.open(tmp_path / 'nothere.sgy')
        check(False, 'opening a missing file did not raise')
    except FileNotFoundError:
        check(True, '')

    ## truncated: cut the last ten bytes.
    cut = tmp_path / 'cut.sgy'
    cut.write_bytes(path.read_bytes()[:-10])
    refuses(lambda: segy.open(cut), 'truncated file', 'whole number')

    ## varying trace lengths.
    vary = tmp_path / 'vary.sgy'
    build_plain(vary, ns_override=[5, 5, 4])
    refuses(lambda: segy.open(vary).headers, 'varying ns',
            'varying trace lengths')

    ## format 4 (obsolete) and format 0.
    f4 = tmp_path / 'f4.sgy'
    build_plain(f4, fmt=1)
    raw = bytearray(f4.read_bytes())
    raw[3224:3226] = struct.pack('>h', 4)
    f4.write_bytes(bytes(raw))
    refuses(lambda: segy.open(f4), 'format 4', 'format code 4')
    raw[3224:3226] = struct.pack('>h', 0)
    f4.write_bytes(bytes(raw))
    refuses(lambda: segy.open(f4), 'format 0', 'format code 0')

    ## vendor content in trace bytes 233-240 rides the thn rows
    ## verbatim and round-trips: every byte of the 240 has a row.
    jt = tmp_path / 'junktrace.sgy'
    jt_bytes = build_plain(jt, junk_trace_bytes=True)
    fj = segy.open(jt)
    check((fj.headers[:, 91] == 9 << 24).all(),
          'trace bytes 233-240 not carried in the thn rows')
    jt_out = tmp_path / 'junktrace_out.sgy'
    segy.write(jt_out, fj.data, headers=fj.headers, reel=fj.reel,
               text=fj.text_bytes)
    check(jt_out.read_bytes() == jt_bytes,
          'thn bytes did not round trip')

    ## vendor content in the rowless reel ranges: the raw block is
    ## carried and, supplied back, round-trips byte for byte; left
    ## out, the vendor bytes are zeroed (the named fields still
    ## rebuild the rest).
    jr = tmp_path / 'junkreel.sgy'
    jr_bytes = build_plain(jr, junk_reel_bytes=True)
    fr = segy.open(jr)
    check(fr.ntraces == 3, 'vendor reel bytes stopped the read')
    check(fr.binhdr_needed and fr.binhdr[150] == 7,
          'vendor reel bytes not flagged for carrying')
    jr_out = tmp_path / 'junkreel_out.sgy'
    segy.write(jr_out, fr.data, headers=fr.headers, reel=fr.reel,
               text=fr.text_bytes, binhdr=fr.binhdr)
    check(jr_out.read_bytes() == jr_bytes,
          'carried reel block did not round trip')
    jr_out2 = tmp_path / 'junkreel_out2.sgy'
    segy.write(jr_out2, fr.data, headers=fr.headers, reel=fr.reel,
               text=fr.text_bytes)
    check(jr_out2.read_bytes() != jr_bytes
          and jr_out2.read_bytes()[3350] == 0,
          'without the block the vendor bytes should be zeros')

    ## rev 2 features not yet implemented, refused by name; the same
    ## bytes under a rev 0 declaration are vendor content and refuse
    ## nothing, and rev 2 interpretations never apply (the planted
    ## xhns is carried, not believed).
    build_plain(tmp_path / 'trail.sgy', rev=(2, 0), trailer=1)
    refuses(lambda: segy.open(tmp_path / 'trail.sgy'),
            'data trailer', 'trailer')
    build_plain(tmp_path / 'mth.sgy', rev=(2, 0), maxtrh=1)
    refuses(lambda: segy.open(tmp_path / 'mth.sgy'),
            'additional trace headers', 'additional')
    r0_bytes = build_plain(tmp_path / 'rev0.sgy', rev=(0, 0), maxtrh=9,
                           stated_ntraces=777)
    raw = bytearray(r0_bytes)
    raw[3268:3272] = (362927).to_bytes(4, 'big')     # vendor "xhns"
    ## vendor bytes where rev 2 put a float64: reads as a subnormal
    ## double and must come back byte for byte (the scalar-astype
    ## byte-order regression a real vendor file exposed).
    raw[3272:3280] = bytes.fromhex('0000059000e60aa2')
    (tmp_path / 'rev0.sgy').write_bytes(bytes(raw))
    f0 = segy.open(tmp_path / 'rev0.sgy')
    check(f0.ntraces == 3 and f0.ns == 5 and not f0.rev2,
          'rev 0 file did not gate the rev 2 fields')
    check(f0.reel['xhns'] == 362927 and f0.reel['rmajor'] == 0,
          'vendor xhns bytes not carried in the reel dict')
    out0 = tmp_path / 'rev0_out.sgy'
    segy.write(out0, f0.data, headers=f0.headers, reel=f0.reel,
               text=f0.text_bytes)
    check(out0.read_bytes() == bytes(raw),
          'rev 0 file did not round trip byte for byte (revision '
          'stamp or vendor xhns drifted)')

    ## a real rev 2 extended sample count is honoured.
    big = tmp_path / 'rev2ns.sgy'
    b2 = bytearray(build_plain(big, rev=(2, 0)))
    b2[3220:3222] = (0).to_bytes(2, 'big')           # hns = 0
    b2[3268:3272] = (5).to_bytes(4, 'big')           # xhns = 5
    big.write_bytes(bytes(b2))
    f2 = segy.open(big)
    check(f2.ns == 5 and f2.ntraces == 3,
          'rev 2 xhns not honoured when declared')

    ## a stated trace count that disagrees with the file.
    sn = tmp_path / 'stated.sgy'
    build_plain(sn, rev=(2, 0), stated_ntraces=7)
    refuses(lambda: segy.open(sn), 'stated ntraces', 'states 7')

    ## writer refusals.
    f = segy.open(path)
    refuses(lambda: segy.write(tmp_path / 'w.sgy', f.data,
                               headers=f.headers[:2], reel=f.reel),
            'table trace count', 'traces')
    refuses(lambda: segy.write(tmp_path / 'w.sgy',
                               np.full((2, 3), 40000.0), fmt=3),
            'int16 overflow', 'outside')
    refuses(lambda: segy.write(tmp_path / 'w.sgy',
                               np.float32([[np.nan, 1, 2]]), fmt=1),
            'nan into format 1', 'IBM')
    refuses(lambda: segy.write(tmp_path / 'w.sgy', f.data,
                               reel={'nosuch': 1}),
            'unknown reel field', 'nosuch')
    refuses(lambda: segy.write(tmp_path / 'w.sgy',
                               np.zeros((0, 5), dtype=np.float32)),
            'no traces', 'no traces')


def test_fresh_write(tmp_path):
    ## a fresh write with no table and no text: minimal headers, a
    ## generated textual header, rev 1 stamp, and a clean read-back.
    ## float data is code 5, IEEE, bit for bit; code 1 only when the
    ## reel says it was read so or fmt=1 asks (F1, ruled 2026-09-26).
    data = np.arange(12, dtype=np.float32).reshape(3, 4) / 7.0
    path = tmp_path / 'fresh.sgy'
    segy.write(path, data, reel={'hdt': 2000})
    f = segy.open(path)
    check(f.revision == (1, 0), 'fresh write is not stamped rev 1')
    check(f.format == 5, f'fresh float write is format {f.format}, not 5')
    check(f.ns == 4 and f.ntraces == 3, 'fresh geometry wrong')
    check((f.headers[:, 0] == [1, 2, 3]).all(), 'minimal tracl wrong')
    check((f.headers[:, 38] == 4).all() and
          (f.headers[:, 39] == 2000).all(), 'minimal ns or dt wrong')
    check(np.array_equal(f.data.view(np.uint32), data.view(np.uint32)),
          'fresh ieee write is not bit for bit')
    check('END TEXTUAL HEADER' in f.text(), 'generated text missing')
    check(f.reel['endian'] == 0, 'a rev 1 write filled bytes 3297-3300')

    ## a rev 2 write states its byte order with the constant, whatever
    ## the carried reel said; rev 1 keeps those bytes as carried, since
    ## they are unassigned there and may be a vendor's.
    for rev, carried, want in ((2, 0, segy.ENDIAN_TAG),
                               (2, 12345, segy.ENDIAN_TAG),
                               (1, 12345, 12345)):
        rpath = tmp_path / f'fresh_rev{rev}_{carried}.sgy'
        segy.write(rpath, data, reel={'hdt': 2000, 'rmajor': rev,
                                      'endian': carried})
        g = segy.open(rpath)
        check(g.reel['endian'] == want and g.revision[0] == rev,
              f'rev {rev} carrying {carried}: wrote {g.reel["endian"]}, '
              f'rev {g.revision}, not {want}')
    for how, reel, fmt in (('asked', {'hdt': 2000}, 1),
                           ('read', {'hdt': 2000, 'format': 1}, None)):
        ipath = tmp_path / f'fresh_ibm_{how}.sgy'
        segy.write(ipath, data, reel=reel, fmt=fmt)
        g   = segy.open(ipath)
        err = np.abs(g.data.astype(np.float64) - data.astype(np.float64))
        check(g.format == 1 and (err <= np.abs(data) * 2.0 ** -21).all(),
              f'ibm {how}: format {g.format}, or lost more than hex '
              f'alignment')

    ## int data defaults to format 2 and reads back exactly.
    idata = np.arange(-6, 6, dtype=np.int32).reshape(3, 4)
    ipath = tmp_path / 'fresh_int.sgy'
    segy.write(ipath, idata)
    g = segy.open(ipath)
    check(g.format == 2 and (g.data == idata).all(),
          'fresh int write wrong')


def test_unsigned_rows(tmp_path):
    ## ns and dt, and the reel's hns and hdt, are unsigned in rev 2
    ## and in SU's published header: 40000 reads as 40000, not -25536,
    ## and writes back to the same bytes (the 2026-09-26 review, F3).
    path = tmp_path / 'u.sgy'
    raw = bytearray(build_plain(path, ns=4))
    raw[3216:3218] = struct.pack('>H', 40000)                   # hdt
    for t in range(3):
        off = 3600 + t * (240 + 16)
        raw[off + 116:off + 118] = struct.pack('>H', 40000)     # dt
    path.write_bytes(bytes(raw))
    f = segy.open(path)
    check(f.reel['hdt'] == 40000, f'hdt read as {f.reel["hdt"]}')
    check((f.headers[:, 39] == 40000).all(),
          f'dt row read signed: {f.headers[0, 39]}')
    out = tmp_path / 'u_out.sgy'
    segy.write(out, f.data, headers=f.headers, reel=f.reel,
               text=f.text_bytes)
    check(out.read_bytes() == bytes(raw),
          'unsigned rows did not round trip byte for byte')

    ## a trace of 40000 samples fits the unsigned ns row under rev 1.
    big = np.zeros((2, 40000), dtype=np.float32)
    bpath = tmp_path / 'big.sgy'
    segy.write(bpath, big, reel={'hdt': 2000}, fmt=5)
    g = segy.open(bpath)
    check(g.ns == 40000 and g.revision == (1, 0)
          and (g.headers[:, 38] == 40000).all() and g.reel['hns'] == 40000,
          f'ns=40000 wrote ns row {g.headers[0, 38]}, hns {g.reel["hns"]}, '
          f'rev {g.revision}')


def test_swapped_revision(tmp_path):
    ## a little-endian writer put rev 1.0 on bytes 3501-3502 as 0, 1
    ## and rev 2.0 as 0, 2: both read as they were meant (issue #162).
    ## [control] the four revisions the SEG published read as written.
    for pair, want in (((0, 1), (1, 0)), ((0, 2), (2, 0)),
                       ((0, 0), (0, 0)), ((1, 0), (1, 0)),
                       ((2, 0), (2, 0)), ((2, 1), (2, 1))):
        path = tmp_path / f'rev{pair[0]}{pair[1]}.sgy'
        build_plain(path, rev=pair)
        f = segy.open(path)
        check(f.revision == want,
              f'revision bytes {pair} read as {f.revision}, want {want}')
        check(f.rev2 == (want >= (2, 0)),
              f'revision bytes {pair}: rev2 is {f.rev2}')
        check((f.reel['rmajor'], f.reel['rminor']) == pair,
              f'revision bytes {pair} not carried as read')


def test_unsigned_8_byte(tmp_path):
    ## format 12 holds 0 to 2^64 - 1: a sample at or above 2^63 has no
    ## int64, so its range test runs on the unsigned values, and both
    ## ends are written and read back (issue #161).
    big  = np.array([[0, 2 ** 63 - 1, 2 ** 63, 2 ** 64 - 1]], dtype=np.uint64)
    path = tmp_path / 'u8.sgy'
    segy.write(path, big, fmt=12)
    f = segy.open(path)
    check(f.format == 12 and f.data.dtype == np.uint64
          and np.array_equal(f.data, big),
          f'format 12 read back {f.data.dtype} {f.data.tolist()}')
    check(path.read_bytes()[-16:] == bytes([0x80] + [0] * 7 + [0xff] * 8),
          'format 12 did not write 2^63 and 2^64 - 1 as their eight bytes')
    ## the same values as whole floats, and with no fmt= at all.
    segy.write(path, np.array([[0.0, 2.0 ** 63]]), fmt=12)
    check(segy.open(path).data.tolist() == [[0, 2 ** 63]],
          'format 12 from whole floats read back wrong')
    segy.write(path, big)
    check(segy.open(path).format == 12, 'uint64 data is not format 12')
    ## [control] the ranges still refuse: a negative sample and 2^64
    ## under format 12, 2^63 under the signed format 9, and a uint64
    ## above a narrow format.
    for data, fmt, what in ((np.array([[-1, 5]]), 12, 'a negative sample'),
                            (np.array([[2.0 ** 64]]), 12, '2^64'),
                            (big, 9, '2^63 under format 9'),
                            (np.array([[2.0 ** 63]]), 9, 'float 2^63 under format 9'),
                            (big, 11, 'a uint64 above uint16')):
        refuses(lambda: segy.write(tmp_path / 'w.sgy', data, fmt=fmt),
                f'format {fmt}, {what}', 'outside')
    ## [control] format 9 keeps both of its ends.
    ends = np.array([[-2 ** 63, 2 ** 63 - 1]], dtype=np.int64)
    segy.write(path, ends, fmt=9)
    check(np.array_equal(segy.open(path).data, ends),
          'format 9 did not keep the ends of int64')


def test_carried_table(tmp_path):
    ## the ns and dt rows of a carried table are derived as hns and hdt
    ## are: an array windowed and resampled, written with the headers
    ## of the full file, reads back (issue #160).
    full = tmp_path / 'full.sgy'
    segy.write(full, np.arange(300, dtype=np.float32).reshape(3, 100),
               reel={'hdt': 4000})
    f     = segy.open(full)
    table = f.headers.copy()
    win   = tmp_path / 'win.sgy'
    segy.write(win, f.data[:, :50:2], headers=f.headers, reel={'hdt': 8000})
    try:
        hdr = segy.open(win).headers
    except segy.SegyError as exc:
        check(False, f'a windowed write with the full table: {exc}')
        return
    rest = [k for k in range(92) if k not in (38, 39)]
    check((hdr[:, 38] == 25).all() and (hdr[:, 39] == 8000).all(),
          f'carried ns, dt rows are {hdr[0, 38]}, {hdr[0, 39]}, not 25, 8000')
    check(np.array_equal(hdr[:, rest], table[:, rest]),
          'a row other than ns and dt changed')
    check(np.array_equal(f.headers, table),
          'the table given to the writer was changed in place')
    ## [control] a row that states nothing stays zero; with no interval
    ## given the dt rows are the only statement and are kept; a count
    ## past two bytes leaves the row stating nothing.
    zero = table.copy()
    zero[:, 38:40] = 0
    segy.write(win, f.data[:, :50], headers=zero, reel={'hdt': 8000})
    hz = segy.open(win).headers
    check((hz[:, 38:40] == 0).all(), 'ns, dt rows of zero were filled')
    segy.write(win, f.data[:, :50], headers=table)
    hn = segy.open(win).headers
    check((hn[:, 38] == 50).all() and (hn[:, 39] == 4000).all(),
          f'with no interval given the rows are {hn[0, 38]}, {hn[0, 39]}')
    segy.write(win, np.zeros((1, 70000), dtype=np.float32),
               headers=table[:1], reel={'hdt': 4000})
    g = segy.open(win)
    check(g.ns == 70000 and g.headers[0, 38] == 0 and g.headers[0, 39] == 4000,
          f'70000 samples wrote ns row {g.headers[0, 38]}')


## ---- traces longer than a 16-bit count (issue #502) ------------------

TRACE_NS = segy.TRACE_NAMES['ns'] - 1     # the ns row of the table


def build_long(path, ns, ntraces, rev2=False, trace_ns=65535, quiet=None, hns=None):
    '''a big-endian IEEE file (format 5, 2 ms) whose traces hold ns
    samples, sample k of trace i being k + 1e6 i; the binary header's
    count (3221-3222) is ns clipped at 65535, as a rev 0 or rev 1
    writer leaves it, and every trace header's (115-116) trace_ns.
    rev2 adds the extended count (3269-3272) and revision 2.0; quiet
    zeroes the samples from quiet[0] up to quiet[1]; hns, when given,
    is the binary header's count instead.'''
    reel = bytearray(400)
    reel[16:18] = struct.pack('>H', 2000)
    reel[20:22] = struct.pack('>H', min(ns, 65535) if hns is None else hns)
    reel[24:26] = struct.pack('>H', 5)
    if rev2:
        reel[68:72] = struct.pack('>I', ns)
        reel[300], reel[301] = 2, 0
    out = bytearray(b'\x40' * 3200) + reel
    for t in range(ntraces):
        hdr = bytearray(240)
        hdr[28:30]   = struct.pack('>H', 1)
        hdr[114:116] = struct.pack('>H', trace_ns)
        hdr[116:118] = struct.pack('>H', 2000)
        x = np.arange(ns, dtype=np.float64) + 1e6 * t
        if quiet:
            x[quiet[0]:quiet[1]] = 0.0
        out += hdr + x.astype('>f4').tobytes()
    Path(path).write_bytes(bytes(out))


def test_long_traces(tmp_path):
    '''the conversion rule Sample counts above 65535: a clipped count
    is refused by name, ns= gives the length, rev 2's extended count
    reads with the traces' 65535, and a file whose size fits records
    of 65535 is refused, not read wrong.'''
    want = np.arange(70000)[None, :] + 1e6 * np.arange(2)[:, None]

    rev1 = tmp_path / 'long_rev1.sgy'
    build_long(rev1, 70000, 2)
    refuses(lambda: segy.open(rev1), 'a count clipped at 65535',
            'states 65535 samples a trace, the most its 16 bits hold')
    refuses(lambda: segy.open(rev1), 'the clipped refusal says how',
            'give ns=, the samples of each trace')
    f = segy.open(rev1, ns=70000)
    check(f.ns == 70000 and f.ntraces == 2,
          f'rev1 with ns=70000: {f.ntraces} traces of {f.ns}')
    check(np.array_equal(f.data, want), 'rev1 with ns=70000: samples wrong')
    check(int(f.headers[0, TRACE_NS]) == 65535,
          'rev1 with ns=70000: the rows of 65535 not kept')

    rev2 = tmp_path / 'long_rev2.sgy'
    build_long(rev2, 70000, 2, rev2=True)
    f = segy.open(rev2)
    check(f.ns == 70000 and np.array_equal(f.data, want)
          and int(f.headers[1, TRACE_NS]) == 65535,
          'rev2 with xhns and traces of 65535 does not read')

    zero = tmp_path / 'long_rev2ns0.sgy'
    build_long(zero, 70000, 2, rev2=True, trace_ns=0)
    f = segy.open(zero)
    check(f.ns == 70000 and np.array_equal(f.data, want),
          'rev2 with traces of 0 does not read')

    ## one trace of 131130 samples is exactly two records of 65535:
    ## a reader of 65535 takes samples 65535 to 65594 for a header
    fits = tmp_path / 'fits.sgy'
    build_long(fits, 131130, 1)
    refuses(lambda: segy.open(fits).headers, 'fits: sample bytes for '
            'a header', 'trace 2 states 3456 samples')
    quiet = tmp_path / 'fitsquiet.sgy'
    build_long(quiet, 131130, 1, quiet=(65500, 65700))
    refuses(lambda: segy.open(quiet).headers, 'fitsquiet: counts of '
            '65535 and 0', 'trace 2 states 0 samples and trace 1 '
            'states 65535')
    f = segy.open(quiet, ns=131130)
    x = np.arange(131130, dtype=np.float64)
    x[65500:65700] = 0.0
    check(f.ntraces == 1 and np.array_equal(f.data[0], x),
          'fitsquiet with ns=131130 is not its one trace')

    refuses(lambda: segy.open(rev1, ns=69999), 'ns= one sample short',
            'or ns= is not its length')
    small = tmp_path / 'small.sgy'
    build_file(small, ntraces=2, ns=5, fmt=5)
    refuses(lambda: segy.open(small, ns=7), 'ns= against a stated count',
            'states 5 samples a trace and ns= gives 7')
    for bad in (0, -3, True, 2.5):
        refuses(lambda: segy.open(rev1, ns=bad), f'ns={bad!r}',
                'ns= takes a positive whole number')
    check(segy.open(small, ns=5).ns == 5, 'ns= equal to the count refused')

    ## the round trip: read with ns=, written as rev 2 with xhns,
    ## read back with nothing given
    f = segy.open(rev1, ns=70000)
    back = tmp_path / 'long_back.sgy'
    segy.write(back, f.data, headers=f.headers, reel={'hdt': 2000}, fmt=5)
    g = segy.open(back)
    check(g.revision >= (2, 0) and g.reel['xhns'] == 70000
          and g.reel['hns'] == 0 and not g.headers[:, TRACE_NS].any(),
          f'written back as rev {g.revision}, xhns {g.reel["xhns"]}, '
          f'hns {g.reel["hns"]}, ns rows {set(g.headers[:, TRACE_NS])}')
    check(g.ns == 70000 and np.array_equal(g.data, want),
          'written back, it does not read to the same samples')
    check(g.reel['endian'] == segy.ENDIAN_TAG and g.endian_from == 'constant',
          f'promoted to rev 2 without the byte-order constant: '
          f'{g.reel["endian"]}, settled by {g.endian_from}')


def test_wrapped_counts(tmp_path):
    '''a writer that keeps the low 16 bits of a longer count wraps it
    (70000 reads as 4464) where one of rev 0 or rev 1 clips it at
    65535: under rev 2's extended count the wrapped trace rows agree
    with it, ns= gives the length of a rev 1 file whose counts wrapped,
    each read says where the wrapped count was, and a count that is
    neither the length, nor clipped, nor wrapped is still refused.'''
    want = np.arange(70000)[None, :] + 1e6 * np.arange(2)[:, None]
    low  = 70000 % 65536

    rev2 = tmp_path / 'wrap_rev2.sgy'
    build_long(rev2, 70000, 2, rev2=True, trace_ns=low, hns=low)
    f = segy.open(rev2)
    check(f.ns == 70000 and np.array_equal(f.data, want)
          and int(f.headers[1, TRACE_NS]) == low
          and f.wrapped == ('the trace headers state', low),
          f'rev2 with xhns and wrapped rows: ns {f.ns}, wrapped {f.wrapped}')

    rev1 = tmp_path / 'wrap_rev1.sgy'
    build_long(rev1, 70000, 2, trace_ns=low, hns=low)
    refuses(lambda: segy.open(rev1), 'a wrapped count with no ns=',
            'a 16-bit count kept only the low bits of their length, which '
            'ns= gives')
    f = segy.open(rev1, ns=70000)
    check(f.ns == 70000 and np.array_equal(f.data, want)
          and f.wrapped == ('the reel header states', low),
          f'rev1 wrapped with ns=70000: ns {f.ns}, wrapped {f.wrapped}')
    refuses(lambda: segy.open(rev1, ns=70001), 'a count neither clipped '
            'nor wrapped', f'states {low} samples a trace and ns= gives 70001')

    clip = tmp_path / 'clip_rev2.sgy'
    build_long(clip, 70000, 2, rev2=True)
    f = segy.open(clip)
    check(f.headers is not None and f.wrapped is None, 'a clipped count is said to be wrapped')


def main():
    with tempfile.TemporaryDirectory(prefix='gb-segy-') as td:
        tmp_path = Path(td)
        test_read_hand_built(tmp_path)
        test_ibm_known_words()
        test_ibm_round_trip_random()
        test_ibm_edges()
        test_sedir(tmp_path)
        test_round_trip_ibm(tmp_path)
        test_round_trip_formats(tmp_path)
        test_little_endian(tmp_path)
        test_no_endian_tag_heuristic(tmp_path)
        test_xtext(tmp_path)
        test_refusals(tmp_path)
        test_fresh_write(tmp_path)
        test_unsigned_rows(tmp_path)
        test_swapped_revision(tmp_path)
        test_unsigned_8_byte(tmp_path)
        test_carried_table(tmp_path)
        test_long_traces(tmp_path)
        test_wrapped_counts(tmp_path)
    print(f'test_segy: {CHECKS} checks, {FAILED} failed')
    return 1 if FAILED else 0


if __name__ == '__main__':
    sys.exit(main())
