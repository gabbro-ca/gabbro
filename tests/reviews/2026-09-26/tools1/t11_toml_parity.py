# T11: sentences in tool.toml that the code does not honour.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
#
# Copyright 2026 The gabbro authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.

#!/usr/bin/env python3
'''
T11: sentences in tool.toml that the code does not honour.

  deburst    "Any length of axis 1 is accepted": main.c refuses n1 < 2
  beamsteer  ref= is "the reference receiver's index, 0-based": a
             negative ref is silently the centroid (main.c ref >= 0)
  disfil     count= "0 means all", number= "values per line": a
             negative count is silently all, a non-positive number
             is silently 1
  gain, dip  a nan parameter (tpow=nan, p0=nan) writes an all-nan
             output with exit 0 where the toml promises refusals for
             what "changes nothing" and for a start "outside |p| <= pmax"
'''
import common


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't11')
    root = e.build.parent / 'tools'
    bad  = 0

    ## deburst
    toml = (root / 'deburst' / 'tool.toml').read_text()
    rc, one, _ = e.run([e.gb('spike'), 'n1=1'])
    rc, _, err = e.run([e.gb('deburst'), 'domain=time', 'thresh=0.5'], stdin=one)
    bad += common.verdict('Any length of axis 1 is accepted' in ' '.join(toml.split()) and rc != 0,
                          f'deburst on n1=1: rc={rc} {common.first_line(err)!r}; the toml says '
                          f'"Any length of axis 1 is accepted"')

    ## beamsteer ref=-3
    recs = e.path('recs.rsf')
    common.rsfw.write_packed(recs, common.rsfw.base_keys((2, 2), d=[1, 1]),
                             common.rsfw.np.array([0, 0, 100, 0], '<f4').tobytes())
    rc, spk, _ = e.run([e.gb('spike'), 'n1=2', 'n2=2', 'k1=1', 'd1=1'])
    rc, out, err = e.run([e.gb('beamsteer'), f'recs={recs}', 'pmax=0.01', 'np=3', 'ref=-3',
                          'pack=y'], stdin=spk)
    bad += common.verdict(rc == 0,
                          f'beamsteer ref=-3 on two receivers: rc={rc} {common.first_line(err)!r} '
                          f'(accepted as the centroid, no message)')

    ## disfil count=-1 number=0
    rc, spk, _ = e.run([e.gb('spike'), 'n1=5'])
    rc, out, err = e.run([e.gb('disfil'), 'count=-1', 'number=0'], stdin=spk)
    bad += common.verdict(rc == 0,
                          f'disfil count=-1 number=0: rc={rc}, printed {len(out.splitlines())} lines')

    ## gain tpow=nan and dip p0=nan
    rc, spk, _ = e.run([e.gb('spike'), 'n1=4', 'd1=1'])
    rc, out, err = e.run([e.gb('gain'), 'tpow=nan', 'pack=y'], stdin=spk)
    rc2, txt, _ = e.run([e.gb('disfil')], stdin=out)
    bad += common.verdict(rc == 0 and b'nan' in txt,
                          f'gain tpow=nan: rc={rc}, output {txt.decode().strip()!r}')
    rc, spk, _ = e.run([e.gb('spike'), 'n1=4', 'n2=3'])
    rc, out, err = e.run([e.gb('dip'), 'p0=nan', 'pack=y'], stdin=spk)
    rc2, txt, _ = e.run([e.gb('disfil')], stdin=out)
    bad += common.verdict(rc == 0 and b'nan' in txt,
                          f'dip p0=nan: rc={rc}, output {txt.decode().strip().splitlines()[0]!r}')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
