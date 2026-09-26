# item 8: which tools read the whole cube for a per-trace operation.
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
item 8: which tools read the whole cube for a per-trace operation. a
header declaring a large float cube is piped in with /dev/zero behind
it, and the tool's resident set is sampled from /proc for a few
seconds before it is killed. two passes:

    A  8 GB declared (n1=1000000 n2=2000), address space capped at
       4 GB: a whole-cube tool fails its malloc and says so, a
       streaming tool runs on
    B  2.5 GB declared (n1=1000000 n2=625), address space capped at
       6 GB, killed after 3 s: the resident set says who buffers

    python3 mem_probe.py --build <dir>

prints one line per tool and pass. informational: exit 0 always.
'''
import argparse
import os
import resource
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rsfw                                                   # noqa: E402

ARGS = {
    'add':        [], 'agc': ['rect1=3'], 'attr': [], 'bandpass': ['fhi=60'],
    'cat':        ['axis=2'], 'clip': ['clip=0.5'], 'cp': [], 'cut': ['f1=0', 'n1=3'],
    'dd':         ['type=int'], 'deburst': ['domain=time', 'thresh=0.5'],
    'deco':       ['nf=2'], 'detrend': ['knot=100', 'smooth=0'], 'dip': [],
    'disfil':     [], 'dix': [], 'envelope': [], 'eventmask': ['len=0', 'pct=25', 'ramp=0'],
    'fft1':       [], 'fft3': ['axis=1'], 'filter': ['f=0,60', 'a=0,1'],
    'gain':       ['tpow=1'], 'headermath': ['expr=N+1'], 'histogram': ['n1=4', 'min=0', 'max=1'],
    'in':         [], 'inmo': ['v=1'], 'psd': [], 'scale': ['axis=1'],
    'dispersion': ['vmin=1', 'vmax=2', 'nv=2'],
}
COMPLEX = {'fft3'}


def rss_kb(pid):
    try:
        for line in open(f'/proc/{pid}/status'):
            if line.startswith('VmHWM:'):
                return int(line.split()[1])
    except OSError:
        return -1
    return -1


def one(build, tool, hdr, limit_gb, seconds, env):
    argv = [str(build / f'gb{tool}')] + ARGS[tool] + ['pack=y']
    if tool not in ('attr', 'disfil', 'in'):
        argv += ['-o', '/dev/null']

    def cap():
        b = int(limit_gb * (1 << 30))
        resource.setrlimit(resource.RLIMIT_AS, (b, b))

    p1 = subprocess.Popen(['cat', str(hdr), '/dev/zero'], stdout=subprocess.PIPE)
    p2 = subprocess.Popen(argv, stdin=p1.stdout, stdout=subprocess.DEVNULL,
                          stderr=subprocess.PIPE, env=env, preexec_fn=cap)
    p1.stdout.close()
    t0   = time.time()
    peak = 0
    rc   = None
    while time.time() - t0 < seconds:
        rc = p2.poll()
        if rc is not None:
            break
        peak = max(peak, rss_kb(p2.pid))
        time.sleep(0.1)
    if rc is None:
        p2.send_signal(signal.SIGKILL)
        rc = 'killed'
    err = p2.stderr.read().decode('utf-8', 'replace').strip().splitlines()
    p2.wait()
    p1.kill()
    p1.wait()
    return rc, peak, err[0] if err else ''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=str(Path(__file__).resolve().parents[4] / 'build-make'))
    ap.add_argument('--work',  default=str(HERE.parent / 'work' / 'mem'))
    a  = ap.parse_args()
    build = Path(a.build)
    work  = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    dp = work / 'datapath'
    dp.mkdir(exist_ok=True)
    env = dict(os.environ, GB_DATAPATH=str(dp))

    passes = [('A 8GB cap4', (1000000, 2000), 4.0, 6.0),
              ('B 2.5GB cap6', (1000000, 625), 6.0, 3.0)]
    for label, shape, cap, secs in passes:
        print(f'\n== pass {label}: declared {shape[0]}x{shape[1]} floats, '
              f'RLIMIT_AS {cap} GB, {secs} s')
        for fmt in ('native_float', 'native_complex'):
            esz = 8 if fmt == 'native_complex' else 4
            hdr = work / f'hdr_{fmt}_{shape[1]}.bin'
            hdr.write_bytes(rsfw.header_text(rsfw.base_keys(shape, fmt, esz, d=[0.004, 1])
                                             + [('in', '"stdin"')]) + b'\n' + rsfw.SEP)
        for tool in sorted(ARGS):
            fmt = 'native_complex' if tool in COMPLEX else 'native_float'
            hdr = work / f'hdr_{fmt}_{shape[1]}.bin'
            rc, peak, err = one(build, tool, hdr, cap, secs, env)
            verdict = ('streams' if rc == 'killed' and peak < 300000 else
                       'buffers' if rc == 'killed' else
                       'refused' if rc != 0 else 'finished')
            print(f'{tool:<11} rc={rc!s:<7} peak_rss={peak / 1024:8.0f} MB  {verdict:<8} {err[:90]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
