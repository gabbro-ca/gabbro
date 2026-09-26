# T10: per-trace and per-element tools hold the whole cube, and their descriptions do not say so.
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
T10: per-trace and per-element tools hold the whole cube, and their
descriptions do not say so.

CONTRIBUTING.md sect. 3 asks a description to state "what it holds in
memory". agc, clip, convolve, correlate, deburst, deco, dip, dix,
envelope, eventmask, filter, gain, histogram and inmo malloc gb_size()
floats (agc three arrays, 20 bytes per element) and read the cube
before the first output byte; a declared 8 GB input under a 4 GB
address-space cap makes each say "out of memory" at once, where the
streaming tools (bandpass, detrend, fft1, psd, cut, ...) run on. the
script reports every tool that both fails the malloc and has no
"memory" sentence in its tool.toml description.
'''
import resource
import subprocess

import common

WHOLE = {
    'agc': ['rect1=3'], 'clip': ['clip=0.5'], 'deburst': ['domain=time', 'thresh=0.5'],
    'deco': ['nf=2'], 'dip': [], 'dix': [], 'envelope': [],
    'eventmask': ['len=0', 'pct=25', 'ramp=0'], 'filter': ['f=0,60', 'a=0,1'],
    'gain': ['tpow=1'], 'histogram': ['n1=4', 'min=0', 'max=1'], 'inmo': ['v=1'],
}
STREAM = {'bandpass': ['fhi=60'], 'detrend': ['knot=100', 'smooth=0'], 'fft1': [],
          'cut': ['f1=0', 'n1=3']}


def main():
    a = common.parse(__doc__)
    e = common.Env(a.build, 't10')
    hdr = common.rsfw.header_text(common.rsfw.base_keys((1000000, 2000), d=[0.004, 1])
                                  + [('in', '"stdin"')]) + b'\n' + common.rsfw.SEP

    def cap():
        b = 4 << 30
        resource.setrlimit(resource.RLIMIT_AS, (b, b))

    def probe(tool, args):
        p1 = subprocess.Popen(['bash', '-c', 'cat "$0" /dev/zero', e.path('hdr.bin')],
                              stdout=subprocess.PIPE)
        p2 = subprocess.Popen([e.gb(tool)] + args + ['pack=y', '-o', '/dev/null'],
                              stdin=p1.stdout, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, env=e.env, preexec_fn=cap)
        p1.stdout.close()
        try:
            rc = p2.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p2.kill()
            rc = 'ran on'
        err = common.first_line(p2.stderr.read())
        p1.kill()
        p1.wait()
        return rc, err

    open(e.path('hdr.bin'), 'wb').write(hdr)
    root = e.build.parent / 'tools'
    bad  = 0
    for tool, args in WHOLE.items():
        rc, err = probe(tool, args)
        desc = (root / tool / 'tool.toml').read_text()
        says = 'memory' in desc.split('description')[1].split('"""')[1].lower()
        bad += common.verdict(rc == 1 and 'out of memory' in err and not says,
                              f'{tool:<10} 8 GB declared under a 4 GB cap: rc={rc} {err!r}; '
                              f'toml mentions memory: {says}')
    for tool, args in STREAM.items():
        rc, err = probe(tool, args)
        print(f'        {tool:<10} 8 GB declared under a 4 GB cap: rc={rc} {err!r} (streams)')
    return 1 if bad else 0


if __name__ == '__main__':
    raise SystemExit(main())
