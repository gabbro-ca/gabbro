# T6: attr want=max and want=min print with %g, exponent form and six digits, against the phase 5 rule the same file states for itself.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated October 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
T6: attr want=max and want=min print with %g, exponent form and six
digits, against the phase 5 rule the same file states for itself.

tools/attr/main.c report_one: max and min go through printf("%g\n")
while every other statistic goes through gb_fmt_float; the comment
above num() says "every number this tool prints goes through the
header formatter, positional, never an exponent". a flow that reads
`attr want=max` gets 1.23457e+06 for 1234567.
'''
import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't06')
    bad = 0
    for mag, want, expect in (('1234567', 'max', '1234567'),
                              ('0.00001234', 'max', '0.00001234'),
                              ('-1234567', 'min', '-1234567')):
        rc, spike, _ = e.run([e.gb('spike'), 'n1=6', 'k1=3', f'mag={mag}'])
        rc, out, err = e.run([e.gb('attr'), f'want={want}'], stdin=spike)
        got = out.decode().strip()
        bad += common.verdict(got != expect,
                              f'attr want={want} on a spike of {mag}: printed {got!r}, '
                              f'the formatter would print {expect!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
