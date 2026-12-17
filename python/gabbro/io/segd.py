# SEG-D from Python: one demultiplexed field record, revisions 1 to 3.1, read only.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: implements SEG-D rev 1, rev 2.0, rev 2.1, rev 3.0 and rev 3.1, see docs/specs/segd-v1.md
'''
SEG-D from Python: one demultiplexed field record, revisions 1 to 3.1, read only.

A SEG-D file holds a record: general header blocks, a scan type header
of channel set descriptors, extended and external header blocks, the
traces (a 20-byte header, its 32-byte extensions, the samples), and a
general trailer. This module reads that layout as SEG-D revisions 1
(Geophysics, 1994), 2.0 (1996), 2.1 (2006) and 3.1 (2015) state it,
revision 3.0 by the 3.1 text (3.1 adds only little-endian samples and
a coordinate block), and nothing else: docs/specs/segd-v1.md gives
every field read and every refusal. No other reader's source was
consulted.

    from gabbro.io import segd

    rec = segd.open('rec.sgd')
    rec.rev             # (2, 1): byte 11 and byte 12 of block 2
    rec.format          # 8058, 8038, 8036; in rev 3 also 8080, 90xx
    rec.t0              # [ns] time zero since 1970, UTC; None when the
                        # record states no absolute time (rev 3)
    rec.chansets        # one dict a channel set descriptor
    rec.traces          # one Trace a trace, in file order
    rec.samples(tr)     # its samples: float32, float64 or int32
    rec.notes           # sentences about fields left unread, for stderr
'''
from dataclasses import dataclass

import numpy as np

## the demultiplexed formats read: the bytes a sample and the dtype it
## is read as. revision 1 states the first three; 3.0 adds 8080 and 3.1
## the little-endian 90xx, its samples only (every header stays big).
FORMATS = {8058: (4, 'float32'), 8038: (4, 'int32'), 8036: (3, 'int32'),
           8080: (8, 'float64'), 9058: (4, 'float32'), 9038: (4, 'int32'),
           9036: (3, 'int32'), 9080: (8, 'float64')}
SINCE   = {8080: (3, 0), 9058: (3, 1), 9038: (3, 1), 9036: (3, 1),
           9080: (3, 1)}
## every other format code of revision 1's list, refused by name
REFUSED = {
    15:   '20-bit binary multiplexed',
    22:   '8-bit quaternary multiplexed',
    24:   '16-bit quaternary multiplexed',
    36:   '24-bit two\'s complement integer multiplexed',
    38:   '32-bit two\'s complement integer multiplexed',
    42:   '8-bit hexadecimal multiplexed',
    44:   '16-bit hexadecimal multiplexed',
    48:   '32-bit hexadecimal multiplexed',
    58:   '32-bit IEEE multiplexed',
    8015: '20-bit binary demultiplexed',
    8022: '8-bit quaternary demultiplexed',
    8024: '16-bit quaternary demultiplexed',
    8042: '8-bit hexadecimal demultiplexed',
    8044: '16-bit hexadecimal demultiplexed',
    8048: '32-bit hexadecimal demultiplexed',
}
CHANNEL_TYPES = {
    0:  'unused', 1: 'seismic', 2: 'time break', 3: 'uphole',
    4:  'water break', 5: 'time counter', 6: 'external data',
    7:  'other', 8: 'signature unfiltered', 9: 'signature filtered',
    12: 'auxiliary data trailer',
}
## revision 3's one-byte channel types (sect. 8.16, byte 4), the ones
## a refusal names; the rest by number
CHANNEL_TYPES3 = {
    0x00: 'unused', 0x10: 'seismic', 0x11: 'electromagnetic',
    0x20: 'time break', 0x21: 'clock time break', 0x22: 'field time break',
    0x30: 'uphole', 0x40: 'water break', 0x50: 'time counter',
    0x60: 'external data', 0x70: 'other', 0x80: 'signature unfiltered',
    0x90: 'signature filtered', 0xF0: 'calibration trace',
}
## the leap seconds UTC took, as the UTC day after each (rev 3.1 sect.
## 3.1, its table to 2015, and IERS Bulletin C 52 for 31 December 2016;
## Bulletin C 72 of July 2026 announces none at the end of 2026). the
## standard counts 1970 and 1971 as having none, so GPS time less UTC
## is the count of these before an instant, less 9.
LEAPS = ('1972-07-01', '1973-01-01', '1974-01-01', '1975-01-01',
         '1976-01-01', '1977-01-01', '1978-01-01', '1979-01-01',
         '1980-01-01', '1981-07-01', '1982-07-01', '1983-07-01',
         '1985-07-01', '1988-01-01', '1990-01-01', '1991-01-01',
         '1992-07-01', '1993-07-01', '1994-07-01', '1996-01-01',
         '1997-07-01', '1999-01-01', '2006-01-01', '2009-01-01',
         '2012-07-01', '2015-07-01', '2017-01-01')
GPS0 = 315964800                    # [s] 1980-01-06 00:00:00 UTC since 1970
## the header table's rows, in order (spec sect. 6)
TRACE_ROWS = ('file', 'scantype', 'chanset', 'trace', 'tw256', 'nthe',
              'skew256', 'edit', 'tbw256', 'rline', 'rlinef', 'rpoint',
              'rpointf', 'rindex', 'ns', 'sensor', 'chantype')
BLOCK = 32                          # [bytes] every header block
CSD3  = 96                          # [bytes] a revision 3 channel set descriptor
THEAD = 20                          # [bytes] the demultiplexed trace header
LABEL = 128                         # [bytes] revisions 2 and 3's storage unit label
READ  = ((1, None), (2, 0), (2, 1), (3, 0), (3, 1))  # None: any minor


class SegdError(ValueError):
    pass


def fail(msg):
    raise SegdError(msg)


@dataclass
class Trace:
    '''one trace: its header fields by the table's names, where its
    samples start in the file, and its first sample after time zero.'''
    row:    dict                    # the TRACE_ROWS fields
    offset: int                     # [bytes] the first sample
    ns:     int                     # samples
    d:      float                   # [s] sample interval
    t:      float                   # [s] first sample after time zero


## ---- the field codings -------------------------------------------------

class _Buf:
    '''the file's bytes, with the codings of the standard and the
    refusals that name a byte offset.'''

    def __init__(self, path):
        self.path = path
        try:
            self.mm = np.memmap(path, dtype=np.uint8, mode='r')
        except ValueError:
            fail(f'{path}: the file is empty')
        self.size = self.mm.size

    def need(self, off, n, what):
        if off + n > self.size:
            fail(f'{self.path}: the record is cut short in {what}, at '
                 f'byte offset {off}: it needs {n} bytes and {self.size - off} '
                 f'are left')
        return bytes(self.mm[off:off + n])

    def bcd(self, blk, off, byte, nib, ndig, what, ptr=False):
        '''ndig BCD digits from byte (counted from 1) of a block at off,
        from its high nibble (nib 0) or low (nib 1). with ptr, all F is
        the standard's pointer elsewhere, read as None.'''
        nibs = []
        for k in range(nib, nib + ndig):
            b = blk[byte - 1 + k // 2]
            nibs.append(b >> 4 if k % 2 == 0 else b & 15)
        if ptr and all(x == 15 for x in nibs):
            return None
        for k, x in enumerate(nibs):
            if x > 9:
                at = off + byte - 1 + (nib + k) // 2
                fail(f'{self.path}: {what} (byte offset {at}) holds the nibble '
                     f'{x:X}, not a BCD digit')
        val = 0
        for x in nibs:
            val = 10 * val + x
        return val


def _u(blk, byte, n):
    '''n bytes of unsigned binary from byte (counted from 1).'''
    return int.from_bytes(blk[byte - 1:byte - 1 + n], 'big')


def _s(blk, byte, n):
    '''n bytes of two's complement from byte (counted from 1).'''
    return int.from_bytes(blk[byte - 1:byte - 1 + n], 'big', signed=True)


def _epoch_ns(year, doy, hh, mm, ss):
    day = np.datetime64(f'{year:04d}-01-01', 'D') + np.timedelta64(doy - 1, 'D')
    sec = int(day.astype('datetime64[s]').astype(np.int64))
    return (sec + 3600 * hh + 60 * mm + ss) * 1_000_000_000


LEAP_S = [int(np.datetime64(d, 's').astype(np.int64)) for d in LEAPS]


def _gps_utc_ns(tz):
    '''a SEG-D timestamp, microseconds of GPS time since 6 January
    1980, as nanoseconds of UTC since 1970: GPS time less the leap
    seconds UTC took before that instant (rev 3.1 sect. 3.1).'''
    us  = GPS0 * 1_000_000 + tz
    off = 0
    for _ in range(3):
        utc = (us - off * 1_000_000) // 1_000_000
        off = sum(1 for s in LEAP_S if s <= utc) - 9
    return (us - off * 1_000_000) * 1000


## ---- the record ---------------------------------------------------------

class Record:
    '''one SEG-D record, its headers read and its traces located.'''

    def __init__(self, path):
        self.path  = path
        self.notes = []
        self.relative, self.tz = False, 0
        self._b    = _Buf(path)
        b          = self._b
        head       = b.need(0, min(b.size, LABEL), 'the first block')
        self.label = None
        if len(head) == LABEL and head[4:6] == b'SD' and head[7:8] == b'.':
            self.label = head[4:9].decode('ascii', 'replace').strip()
        q          = LABEL if self.label else 0
        gh1        = b.need(q, BLOCK, 'general header block 1')
        self.nadd  = gh1[11] >> 4
        if self.nadd == 0:
            fail(f'{path}: general header block 1 counts no additional '
                 f'block (byte 12), so the record has no block 2 and '
                 f'states no revision; revisions 1 to 3.1 are read, and '
                 f'the original SEG-D before revision 1 is not')
        gh2        = b.need(q + BLOCK, BLOCK, 'general header block 2')
        self.rev   = (gh2[10], gh2[11])
        if not any(self.rev[0] == mj and mn in (None, self.rev[1])
                   for mj, mn in READ):
            fail(f'{path} states SEG-D revision {self._rev_text()} '
                 f'(general header block 2, bytes 11-12); revisions 1, 2.0, '
                 f'2.1, 3.0 and 3.1 are read (docs/specs/segd-v1.md)')
        self.rev3  = self.rev[0] >= 3
        if self.rev3 and self.nadd == 15:
            self.nadd = _u(gh2, 23, 2)
        ghs        = [gh2] + [b.need(q + BLOCK * k, BLOCK,
                                     f'general header block {k + 1}')
                              for k in range(2, 1 + self.nadd)]
        if self.rev3:
            self._general3(gh1, ghs, q)
            self.sources = []
        else:
            self._general(gh1, gh2, q)
            self.sources = [self._source(blk) for blk in ghs[1:]
                            if blk[19] != 0]
        p = q + BLOCK * (1 + self.nadd)
        size = CSD3 if self.rev3 else BLOCK
        self.chansets = []
        for k in range(self.ncs):
            blk = b.need(p, size, f'channel set descriptor {k + 1}')
            self.chansets.append(self._chanset3(blk, p, k + 1) if self.rev3
                                 else self._chanset(blk, p))
            p += size
        p += BLOCK * (self.nskew + self.nextended + self.nexternal)
        self._agrees(p - q, 'headers', 0, 'bytes 25-28')
        self.traces = []
        for cs in self.chansets:
            for _ in range(cs['channels']):
                tr = self._trace3(p, cs) if self.rev3 else self._trace(p, cs)
                self.traces.append(tr)
                p = tr.offset + tr.ns * self.bps
        self._agrees(p - q, 'headers and data', 1, 'bytes 17-24')
        if self.ntrailer is None:
            ## a trailer of unstated length runs to the record's end,
            ## which block 3 states or the file's end is
            end = q + self.sizes[2] if self.sizes[2] else b.size
            if end < p:
                fail(f'{self.path}: general header block 3 states a record '
                     f'of {self.sizes[2]} bytes (bytes 9-16), and its headers '
                     f'and traces take {p - q}')
            self.ntrailer_bytes = end - p
            p = end
        else:
            self.ntrailer_bytes = BLOCK * self.ntrailer
            p += self.ntrailer_bytes
        b.need(p - self.ntrailer_bytes, self.ntrailer_bytes,
               'the general trailer')
        self._agrees(p - q, 'the record', 2, 'bytes 9-16')
        if p != b.size:
            fail(f'{path}: {b.size - p} bytes follow the general trailer, '
                 f'at byte offset {p}; a file of more than one record is not read')

    def _agrees(self, got, what, k, where):
        '''a size a revision 3 record states in block 3 (header, data,
        record; 0 is unstated) against the one its counts lay out.'''
        if not self.rev3 or not self.sizes[k] or self.sizes[k] == got:
            return
        fail(f'{self.path}: general header block 3 states {self.sizes[k]} '
             f'bytes of {what} ({where}), and the blocks and traces the '
             f'headers count take {got}, so a count or a size is not as '
             f'revision 3 lays the record out')

    def _rev_text(self):
        return f'{self.rev[0]}.{self.rev[1]}'

    def _general(self, h, gh2, q):
        b, path = self._b, self.path

        def via2(val, byte, n):
            '''a field of block 1, or of block 2 where block 1 is all F.'''
            return _u(gh2, byte, n) if val is None else val

        self.file = via2(b.bcd(h, q, 1, 0, 4, 'the file number', ptr=True),
                         1, 3)
        self.format = b.bcd(h, q, 3, 0, 4, 'the format code')
        self._format_read()
        year = b.bcd(h, q, 11, 0, 2, 'the year')
        doy  = b.bcd(h, q, 12, 1, 3, 'the day of the year')
        hh   = b.bcd(h, q, 14, 0, 2, 'the hour')
        mm   = b.bcd(h, q, 15, 0, 2, 'the minute')
        ss   = b.bcd(h, q, 16, 0, 2, 'the second')
        if not (1 <= doy <= 366 and hh <= 23 and mm <= 59 and ss <= 59):
            fail(f'{path}: general header block 1 states day {doy}, '
                 f'{hh:02d}:{mm:02d}:{ss:02d}, not a time of day of a '
                 f'year')
        self.year = year + (1900 if year >= 70 else 2000)
        self.t0   = _epoch_ns(self.year, doy, hh, mm, ss)
        self.base = h[22] / 16                          # [ms] base scan interval
        if self.base == 0:
            fail(f'{path}: general header block 1 states a base scan '
                 f'interval of 0 (byte 23), so no sample interval')
        self.polarity    = h[23] >> 4
        self.record_type = h[25] >> 4
        rl = b.bcd(h, q, 26, 1, 3, 'the record length', ptr=True)
        if rl is None:
            self.record_length = via2(None, 15, 3) / 1000
        else:
            self.record_length = rl / 10 * 1.024        # [s]
        nst = b.bcd(h, q, 28, 0, 2, 'the scan types per record')
        if nst != 1:
            fail(f'{path} states {nst} scan types per record (byte 28); '
                 f'a record of one scan type is read')
        self.ncs = via2(b.bcd(h, q, 29, 0, 2, 'the channel sets per scan '
                              'type', ptr=True), 4, 2)
        self.nskew = b.bcd(h, q, 30, 0, 2, 'the sample skew blocks')
        self.nextended = via2(b.bcd(h, q, 31, 0, 2, 'the extended header '
                                    'blocks', ptr=True), 6, 2)
        self.nexternal = via2(b.bcd(h, q, 32, 0, 2, 'the external header '
                                    'blocks', ptr=True), 8, 2)
        self.ntrailer = _u(gh2, 13, 2)
        self.sequence = _u(gh2, 21, 2) if self.rev >= (2, 1) else None
        self.manufacturer = self._lenient(h, q, 17, 0, 2, 'manufacturer code')
        self.serial       = self._lenient(h, q, 18, 0, 4, 'serial number')
        self.constants    = self._lenient(h, q, 5, 0, 12, 'general constants')

    def _general3(self, h, ghs, q):
        '''general header blocks 1 to 3 as revision 3 lays them out
        (rev 3.1 sect. 8.1 to 8.3); the further blocks, each named by
        its byte 32, are stepped over.'''
        b, path = self._b, self.path
        if len(ghs) < 2:
            fail(f'{path}: general header block 1 counts {len(ghs)} '
                 f'additional block (byte 12), and revision 3 requires '
                 f'blocks 2 and 3')
        gh2, gh3 = ghs[0], ghs[1]
        for k, blk, want in ((2, gh2, 2), (3, gh3, 3)):
            if blk[31] != want:
                fail(f'{path}: general header block {k} is of type '
                     f'{blk[31]:02X} (byte 32), not {want:02X} as revision '
                     f'3 lays it out')

        def via2(val, byte, n):
            return _u(gh2, byte, n) if val is None else val

        self.file = via2(b.bcd(h, q, 1, 0, 4, 'the file number', ptr=True),
                         1, 3)
        self.format = b.bcd(h, q, 3, 0, 4, 'the format code')
        self._format_read()
        year = b.bcd(h, q, 11, 0, 2, 'the year')
        doy  = b.bcd(h, q, 12, 1, 3, 'the day of the year')
        hh   = b.bcd(h, q, 14, 0, 2, 'the hour')
        mm   = b.bcd(h, q, 15, 0, 2, 'the minute')
        ss   = b.bcd(h, q, 16, 0, 2, 'the second')
        ## the value 60 is legal during a leap second (sect. 8.1)
        if not (1 <= doy <= 366 and hh <= 23 and mm <= 59 and ss <= 60):
            fail(f'{path}: general header block 1 states day {doy}, '
                 f'{hh:02d}:{mm:02d}:{ss:02d}, not a time of day of a '
                 f'year')
        self.year = year + (1900 if year >= 70 else 2000)
        gh1_ns    = _epoch_ns(self.year, doy, hh, mm, ss)
        tz        = _s(gh3, 1, 8)                       # [us] GPS time
        self.sizes = (_u(gh3, 25, 4), _u(gh3, 17, 8), _u(gh3, 9, 8))
        if gh3[28] == 1:
            fail(f'{path}: general header block 3 states extended '
                 f'recording mode (byte 29), whose traces each start at '
                 f'their own timestamp and may hold gaps; it is not read '
                 f'(docs/specs/segd-v1.md, "What is not yet read")')
        self.relative = gh3[29] == 1 or tz == 0
        self.tz       = 0 if self.relative else tz
        if self.relative:
            self.t0 = None
            self.notes.append(
                f'{path}: general header block 3 states no absolute time '
                f'(relative time mode, byte 30, or a time zero of 0 in bytes '
                f'1-8), so the record has no epoch1 and its times count '
                f'from its own time zero; block 1\'s '
                f'{np.datetime_as_string(np.datetime64(gh1_ns, "ns"), "s")}Z '
                f'is not taken for it')
        else:
            self.t0 = _gps_utc_ns(tz)
            if self.t0 // 1_000_000_000 != gh1_ns // 1_000_000_000:
                gps = np.datetime64(GPS0 * 10**9 + tz * 1000, 'ns')
                self.notes.append(
                    f'{path}: general header block 1 states '
                    f'{np.datetime_as_string(np.datetime64(gh1_ns, "ns"), "s")}'
                    f'Z UTC, and block 3\'s time zero is '
                    f'{np.datetime_as_string(np.datetime64(self.t0, "ns"), "us")}'
                    f'Z UTC (GPS time {np.datetime_as_string(gps, "us")}, '
                    f'less the leap seconds); block 3\'s is read, the '
                    f'record\'s time in revision 3')
        base = h[22]
        self.base = _u(gh2, 25, 3) / 1000 if base == 0xFF else base / 16
        self.polarity    = h[23] >> 4
        self.record_type = h[25] >> 4
        rl = b.bcd(h, q, 26, 1, 3, 'the record length', ptr=True)
        self.record_length = _u(gh2, 17, 4) / 1e6 if rl is None \
            else rl / 10 * 1.024                         # [s]
        nst = b.bcd(h, q, 28, 0, 2, 'the scan types per record')
        if nst != 1:
            fail(f'{path} states {nst} scan types per record (byte 28); '
                 f'a record of one scan type is read')
        self.ncs = via2(b.bcd(h, q, 29, 0, 2, 'the channel sets per scan '
                              'type', ptr=True), 4, 2)
        self.nskew = via2(b.bcd(h, q, 30, 0, 2, 'the sample skew blocks',
                                ptr=True), 9, 2)
        self.nextended = via2(b.bcd(h, q, 31, 0, 2, 'the extended header '
                                    'blocks', ptr=True), 6, 3)
        self.nexternal = via2(b.bcd(h, q, 32, 0, 2, 'the external header '
                                    'blocks', ptr=True), 28, 3)
        ntr = _u(gh2, 13, 4)
        self.ntrailer = None if ntr == 0xFFFFFFFF else ntr
        self.sequence = _u(gh2, 21, 2)
        self.manufacturer = self._lenient(h, q, 17, 0, 2, 'manufacturer code')
        self.serial       = self._lenient(h, q, 18, 0, 4, 'serial number')
        self.constants    = self._lenient(h, q, 5, 0, 12, 'general constants')

    def _format_read(self):
        '''the format code read, or refused by name.'''
        fmt, path = self.format, self.path
        if fmt in FORMATS and self.rev >= SINCE.get(fmt, (1, 0)):
            self.bps = FORMATS[fmt][0]
            return
        if fmt in FORMATS:
            mj, mn = SINCE[fmt]
            fail(f'{path}: format code {fmt:04d} is a code of revision '
                 f'{mj}.{mn} on, and the record states revision '
                 f'{self._rev_text()}')
        what = REFUSED.get(fmt, 'not a code of the revisions read')
        fail(f'{path}: format code {fmt:04d} ({what}) is not read; the '
             f'formats read are 8058 (IEEE), 8038 and 8036 (two\'s '
             f'complement), demultiplexed, and in revision 3 8080 (64-bit '
             f'IEEE) and 3.1\'s little-endian 9058, 9038, 9036 and 9080 '
             f'(docs/specs/segd-v1.md sect. 5)')

    def _lenient(self, blk, off, byte, nib, ndig, what):
        '''a BCD field no structure rests on: a bad nibble leaves it
        unread, with a note, rather than refusing the file.'''
        try:
            return self._b.bcd(blk, off, byte, nib, ndig, what)
        except SegdError as exc:
            self.notes.append(f'{exc}; {what} left unread')
            return None

    def _source(self, blk):
        return {'set':           blk[19],
                'line':          _s(blk, 4, 3) + _u(blk, 7, 2) / 65536,
                'point':         _s(blk, 9, 3) + _u(blk, 12, 2) / 65536,
                'index':         blk[13],
                'phase_control': blk[14],
                'vibrator':      blk[15],
                'phase_angle':   _s(blk, 17, 2)}

    def _chanset(self, blk, off):
        b  = self._b
        st = b.bcd(blk, off, 1, 0, 2, 'a channel set\'s scan type')
        cs = b.bcd(blk, off, 2, 0, 2, 'a channel set\'s number', ptr=True)
        if cs is None:
            cs = _u(blk, 27, 2)
        sc = b.bcd(blk, off, 12, 0, 1, f'channel set {cs}\'s S/C')
        mp = ((blk[7] & 0x7F) * 256 + blk[6]) / 1024
        notch = [self._lenient(blk, off, byte, 0, 4, f'channel set {cs}\'s '
                               f'notch {k + 1}') for k, byte in
                 enumerate((21, 23, 25))]
        return {
            'scantype': st,
            'number':   cs,
            'start':    _u(blk, 3, 2) * 2,              # [ms]
            'end':      _u(blk, 5, 2) * 2,              # [ms]
            'mp':       -mp if blk[7] & 0x80 else mp,
            'channels': b.bcd(blk, off, 9, 0, 4, f'channel set {cs}\'s '
                              f'number of channels'),
            'type':     blk[10] >> 4,
            'sc':       sc,
            'gain':     blk[11] & 15,
            'alias':    self._lenient(blk, off, 13, 0, 4, f'channel set '
                                      f'{cs}\'s alias filter frequency'),
            'alias_slope':  self._lenient(blk, off, 15, 1, 3, f'channel set '
                                          f'{cs}\'s alias filter slope'),
            'lowcut':   self._lenient(blk, off, 17, 0, 4, f'channel set '
                                      f'{cs}\'s low cut frequency'),
            'lowcut_slope': self._lenient(blk, off, 19, 1, 3, f'channel set '
                                          f'{cs}\'s low cut slope'),
            'notch':    [None if x is None else x / 10 for x in notch],
            'stack':    blk[29],
            'cable':    blk[30],
            'array':    blk[31],
            'd':        self.base / 2 ** sc / 1000,     # [s] sample interval
        }

    def _chanset3(self, blk, off, k):
        '''a revision 3 channel set descriptor, its three blocks
        (sect. 8.16): times in microseconds, binary counts, IEEE filters.'''
        b = self._b
        for j, want in ((0, 0x30), (1, 0x31), (2, 0x32)):
            if blk[BLOCK * j + 31] != want:
                fail(f'{self.path}: channel set descriptor {k} has block '
                     f'{j + 1} of type {blk[BLOCK * j + 31]:02X} (byte '
                     f'{BLOCK * j + 32}, byte offset {off + BLOCK * j + 31}), '
                     f'not {want:02X} as revision 3 lays it out')
        st = b.bcd(blk, off, 1, 0, 2, 'a channel set\'s scan type')
        cs = _u(blk, 2, 2)

        def f4(byte):
            return float(np.frombuffer(blk[byte - 1:byte + 3], '>f4')[0])

        sr       = _u(blk, 24, 3)                       # [us] sampling interval
        channels = _u(blk, 21, 3)
        nthe     = blk[27]
        if channels and sr == 0:
            fail(f'{self.path}: channel set {cs} states a sampling interval '
                 f'of 0 (bytes 24-26 of its descriptor), so its {channels} '
                 f'channels have no time axis')
        if channels and nthe == 0:
            fail(f'{self.path}: channel set {cs} states no trace header '
                 f'extension (byte 28), and revision 3 requires one')
        desc = bytes(blk[68:95]).decode('ascii', 'replace').rstrip(' \x00')
        return {
            'scantype': st,
            'number':   cs,
            'start':    _s(blk, 5, 4) / 1000,           # [ms]
            'end':      _s(blk, 9, 4) / 1000,           # [ms]
            'ns':       _u(blk, 13, 4),
            'descale':  f4(17),
            'channels': channels,
            'sr':       sr,
            'array':    blk[26],
            'nthe':     nthe,
            'gain':     blk[28] & 15,
            'stack':    blk[29],
            'cable':    blk[30],
            'type':     blk[3],
            'mp':       None,
            'sc':       None,
            'alias':    f4(33),
            'lowcut':   f4(37),
            'alias_slope':  f4(41),
            'lowcut_slope': f4(45),
            'notch':    [f4(49), f4(53), f4(57)],
            'filter_phase': blk[60],
            'unit':     blk[61],
            'filter_delay': _u(blk, 65, 4),
            'description':  desc or None,
            'd':        sr / 1e6,                       # [s] sample interval
        }

    def _trace3(self, p, cs):
        '''a revision 3 trace (sect. 8.17, 8.18, 8.20): the timing word
        signed, the skew a fraction of the channel set's interval, and a
        timestamp header among the extensions, when there is one, the
        time zero the trace's start counts from.'''
        b   = self._b
        k   = len(self.traces) + 1
        h   = b.need(p, THEAD, f'the header of trace {k}')
        st  = b.bcd(h, p, 3, 0, 2, f'the scan type of trace {k}', ptr=True)
        csn = b.bcd(h, p, 4, 0, 2, f'the channel set of trace {k}', ptr=True)
        if csn is None:
            csn = _u(h, 16, 2)
        if csn != cs['number'] or (st is not None and st != cs['scantype']):
            fail(f'{self.path}: trace {k} (byte offset {p}) names scan type {st}, '
                 f'channel set {csn}, but its place in the record is in '
                 f'channel set {cs["number"]} of scan type {cs["scantype"]}, '
                 f'as the descriptors count the traces')
        fno = b.bcd(h, p, 1, 0, 4, f'the file number of trace {k}', ptr=True)
        if fno is None:
            fno = _u(h, 18, 3)
        num  = b.bcd(h, p, 5, 0, 4, f'the trace number of trace {k}', ptr=True)
        nthe = h[9]
        if nthe != cs['nthe']:
            fail(f'{self.path}: trace {k} (byte offset {p}) has {nthe} trace '
                 f'header extensions (byte 10), and its channel set states '
                 f'{cs["nthe"]} (byte 28 of its descriptor)')
        x = b.need(p + THEAD, BLOCK * nthe,
                   f'the trace header extensions of trace {k}')
        if x[31] != 0x40:
            fail(f'{self.path}: trace {k}\'s first trace header extension is '
                 f'of type {x[31]:02X} (byte 32, byte offset '
                 f'{p + THEAD + 31}), not 40 as revision 3 lays it out')
        if num is None:
            num = _u(x, 22, 3)
        ns = _u(x, 25, 4)
        if ns != cs['ns']:
            fail(f'{self.path}: trace {k} (byte offset {p}) states {ns} '
                 f'samples (extension 1, bytes 25-28), and its channel set '
                 f'{cs["number"]} states {cs["ns"]} (bytes 13-16 of its '
                 f'descriptor)')
        off = p + THEAD + BLOCK * nthe
        b.need(off, ns * self.bps, f'the samples of trace {k}')
        tw, skew = _s(h, 7, 3), h[10]
        rline, rlinef   = _s(x, 1, 3), 0
        rpoint, rpointf = _s(x, 4, 3), 0
        if x[0:3] == b'\xff\xff\xff':
            rline, rlinef = _s(x, 11, 3), _u(x, 14, 2)
        if x[3:6] == b'\xff\xff\xff':
            rpoint, rpointf = _s(x, 16, 3), _u(x, 19, 2)
        t = tw / 256 / 1000 + skew / 256 * cs['d']     # [s]
        for j in range(1, nthe):
            if x[BLOCK * j + 31] == 0x42:
                ## its time is the trace's time zero (sect. 8.20): since
                ## the record's own time zero when that is absolute, or
                ## since the record's start when it is relative
                t += (_s(x[BLOCK * j:BLOCK * (j + 1)], 1, 8) - self.tz) / 1e6
                break
        row = {'file': fno, 'scantype': cs['scantype'], 'chanset': csn,
               'trace': num, 'tw256': tw, 'nthe': nthe, 'skew256': skew,
               'edit': h[11], 'tbw256': _u(h, 13, 3), 'rline': rline,
               'rlinef': rlinef, 'rpoint': rpoint, 'rpointf': rpointf,
               'rindex': _s(x, 7, 1), 'ns': ns, 'sensor': x[20],
               'chantype': cs['type']}
        return Trace(row=row, offset=off, ns=ns, d=cs['d'], t=t)

    def _trace(self, p, cs):
        b   = self._b
        k   = len(self.traces) + 1
        h   = b.need(p, THEAD, f'the header of trace {k}')
        num = b.bcd(h, p, 5, 0, 4, f'the trace number of trace {k}')
        st  = b.bcd(h, p, 3, 0, 2, f'the scan type of trace {k}', ptr=True)
        csn = b.bcd(h, p, 4, 0, 2, f'the channel set of trace {k}', ptr=True)
        if csn is None:
            csn = _u(h, 16, 2)
        if csn != cs['number'] or (st is not None and st != cs['scantype']):
            fail(f'{self.path}: trace {k} (byte offset {p}) names scan type {st}, '
                 f'channel set {csn}, but its place in the record is in '
                 f'channel set {cs["number"]} of scan type {cs["scantype"]}, '
                 f'as the descriptors count the traces')
        fno = b.bcd(h, p, 1, 0, 4, f'the file number of trace {k}', ptr=True)
        if fno is None:
            fno = _u(h, 18, 3)
        nthe = h[9]
        if nthe == 0:
            fail(f'{self.path}: trace {k} (byte offset {p}) has no trace header '
                 f'extension, so the record does not state its sample '
                 f'count (revision 1 states it in extension 1, bytes 8-10)')
        x   = b.need(p + THEAD, BLOCK * nthe,
                     f'the trace header extensions of trace {k}')
        ns  = _u(x, 8, 3)
        off = p + THEAD + BLOCK * nthe
        b.need(off, ns * self.bps, f'the samples of trace {k}')
        ## the first timing word: unsigned in revisions 1 and 2, which
        ## let it wrap at 65536 ms, and signed in revision 3; read as
        ## signed, -32768 to 32768 ms, unless the channel set starts
        ## later than that (spec sect. 4).
        tw, skew = _u(h, 7, 3), h[10]
        if tw >= 1 << 23 and cs['start'] < 32768:
            tw -= 1 << 24
        rline, rlinef   = _s(x, 1, 3), 0
        rpoint, rpointf = _s(x, 4, 3), 0
        sensor = 0
        if self.rev[0] >= 2:
            if x[0:3] == b'\xff\xff\xff':
                rline, rlinef = _s(x, 11, 3), _u(x, 14, 2)
            if x[3:6] == b'\xff\xff\xff':
                rpoint, rpointf = _s(x, 16, 3), _u(x, 19, 2)
            sensor = x[20]
        row = {'file': fno, 'scantype': cs['scantype'], 'chanset': csn,
               'trace': num, 'tw256': tw, 'nthe': nthe, 'skew256': skew,
               'edit': h[11], 'tbw256': _u(h, 13, 3), 'rline': rline,
               'rlinef': rlinef, 'rpoint': rpoint, 'rpointf': rpointf,
               'rindex': _s(x, 7, 1), 'ns': ns, 'sensor': sensor,
               'chantype': cs['type']}
        t = (tw / 256 + skew / 256 * self.base) / 1000  # [s]
        return Trace(row=row, offset=off, ns=ns, d=cs['d'], t=t)

    def samples(self, tr):
        '''the samples of a trace as they are on tape: float32 for 8058
        and 9058, float64 for 8080 and 9080, int32 for 8038, 9038, 8036
        and 9036 (sign extended); 80xx big-endian, 90xx little.'''
        fmt = self.format
        raw = self._b.mm[tr.offset:tr.offset + tr.ns * self.bps]
        if fmt not in (8036, 9036):
            end = '<' if fmt > 9000 else '>'
            kind = {58: 'f4', 38: 'i4', 80: 'f8'}[fmt % 100]
            return raw.view(end + kind).astype(FORMATS[fmt][1])
        t = raw.reshape(tr.ns, 3).astype(np.int32)
        if fmt == 9036:
            t = t[:, ::-1]
        v = (t[:, 0] << 16) | (t[:, 1] << 8) | t[:, 2]
        return np.where(v & 0x800000, v - 0x1000000, v).astype(np.int32)

    def type_name(self, code):
        '''a channel type's name, by the list of the record's revision.'''
        names = CHANNEL_TYPES3 if self.rev3 else CHANNEL_TYPES
        return names.get(code, f'type {code}')

    def keys(self, numbers):
        '''the cube's segd_ keys: the general header, the source sets,
        and the channel sets whose numbers are given.'''
        keys = {'segd_rev': self._rev_text(), 'segd_format': self.format,
                'segd_file': self.file, 'segd_base_scan': self.base,
                'segd_polarity': self.polarity,
                'segd_record_type': self.record_type,
                'segd_record_length': round(self.record_length, 6),
                'segd_extended_blocks': self.nextended,
                'segd_external_blocks': self.nexternal,
                'segd_trailer_blocks': self.ntrailer_bytes // BLOCK}
        if self.relative:
            keys['segd_relative_time'] = 1
        for name in ('manufacturer', 'serial', 'sequence'):
            if getattr(self, name) is not None:
                keys[f'segd_{name}'] = getattr(self, name)
        if self.label is not None:
            keys['segd_label_rev'] = self.label
        if self.constants is not None:
            keys['segd_constants'] = f'{self.constants:012d}'
        for src in self.sources:
            for name in ('line', 'point', 'index', 'phase_control',
                         'vibrator', 'phase_angle'):
                keys[f'segd_source{src["set"]}_{name}'] = src[name]
        for cs in self.chansets:
            if cs['number'] not in numbers:
                continue
            pre = f'segd_cs{cs["number"]}_'
            for name in ('type', 'channels', 'start', 'end', 'mp', 'sc',
                         'gain', 'alias', 'alias_slope', 'lowcut',
                         'lowcut_slope', 'stack', 'cable', 'array',
                         'descale', 'filter_phase', 'unit', 'filter_delay',
                         'description'):
                if cs.get(name) is not None:
                    keys[pre + name] = cs[name]
            for k, x in enumerate(cs['notch'], start=1):
                if x is not None:
                    keys[f'{pre}notch{k}'] = x
        return keys


def open(path):                     # noqa: A001, the module's verb
    '''one SEG-D record, read as docs/specs/segd-v1.md states.'''
    return Record(path)
