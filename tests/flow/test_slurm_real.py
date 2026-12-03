#!/usr/bin/env python3
# the executors against a real SLURM (the phase 4 ci criterion).
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, September 2026.
# Updated December 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
the executors against a real SLURM (the phase 4 ci criterion).

Everything else in the battery drives sbatch stubs; this file needs
the real thing: a map fanned into one real array with a throttle, a
stack gated by real afterok, workers on real compute nodes dropping
records the next driving-side plan absorbs, a resubmission that
finds nothing to do, gb status over the drained queue (scraping
peak rss where the site keeps accounting), and the same flow again
as srun steps inside an allocation, the driver alive. In ci the
cluster is the runner itself (a one-node slurm-wlm install, no
containers); on a real site export GB_SLURM_PARTITION and
GB_SLURM_ACCOUNT and point --workdir at a directory the compute
nodes can see. No sbatch here means skip (exit 77), never failure.

    tests/flow/test_slurm_real.py --build build-make [--workdir DIR]
'''
import argparse
import atexit
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import time
import tempfile
from pathlib import Path


def tidy(path):
    '''at exit, remove a folder this run made; leave it and say where
    when a check failed or the run ended in a traceback (#207).'''
    if hasattr(sys, 'last_value') or fails:
        print(f'real_slurm: left in {path}')
    else:
        shutil.rmtree(path, ignore_errors=True)


## where the tools put the binaries of named outputs during this run
GB_DATAPATH_DIR = tempfile.mkdtemp(prefix='gb-datapath-')
os.environ['GB_DATAPATH'] = GB_DATAPATH_DIR
atexit.register(tidy, GB_DATAPATH_DIR)

fails  = []
checks = 0


def check(name, ok, detail=''):
    global checks
    checks += 1
    if not ok:
        fails.append(name)
        print(f'  FAIL {name}: {detail}')


def sh(*argv, cwd=None, env=None):
    return subprocess.run([str(a) for a in argv], capture_output=True,
                          text=True, cwd=cwd, env=env)


def seed(path, value, n=32):
    Path(f'{path}@').write_bytes(struct.pack(f'<{n}f', *([value] * n)))
    path.write_text(f'n1={n}\nd1=1\no1=0\nesize=4\n'
                    f'data_format="native_float"\nin="{path.name}@"\n')


FLOW = '''\
from gabbro.flow import Resources


def build(f):
    f.resources = Resources(cpus=1, mem='200M', time='00:05:00',
                            partition=%(part)r, account=%(acct)r)
    raws  = f.fetch('raw/s*.rsf')
    shots = f.map('proc-{stem}.rsf', raws, name='proc',
                  pipeline=[('smooth', {'rect1': 3})])
    f.run('stack.rsf', inputs=shots, pipeline=[('add', {})])
    f.result('all', [shots[0], 'stack.rsf'])
'''


def seed_dir(work, part, acct):
    if work.exists():
        shutil.rmtree(work)
    (work / 'raw').mkdir(parents=True)
    for i in range(6):
        seed(work / 'raw' / f's{i:02d}.rsf', 1.0)
    (work / 'flow.py').write_text(FLOW % {'part': part, 'acct': acct})


def has_accounting(jobid):
    p = sh('sacct', '-n', '-P', '-j', jobid, '--format=JobID')
    return p.returncode == 0 and p.stdout.strip() != ''


def dump_state(work):
    print('--- squeue ---')
    print(sh('squeue', '-u', os.environ.get('USER', '')).stdout)
    for log in sorted((work / '.gabbro' / 'logs').rglob('*.err')):
        text = log.read_text().strip()
        if text:
            print(f'--- {log.name} ---\n{text}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--build', default=os.environ.get('GB_BUILD', 'build-make'))
    ap.add_argument('--workdir', default=None,
                    help='a directory the compute nodes can see '
                         '(default: a fresh tempdir; fine on a '
                         'one-node cluster only). WIPED first.')
    ap.add_argument('--timeout', type=int, default=300)
    args = ap.parse_args()

    if shutil.which('sbatch') is None:
        print('no sbatch on this machine; skipping')
        return 77
    build = Path(args.build).absolute()
    if not (build / 'gb').exists():
        print(f'no gb in {build}; run make first', file=sys.stderr)
        return 77
    gb = build / 'gb'

    work = (Path(args.workdir) if args.workdir
            else Path(tempfile.mkdtemp(prefix='gb-slurm-real-')))
    if not args.workdir:
        atexit.register(tidy, work)
    else:
        ## a work directory's outputs read their binaries from the
        ## datapath, so a run given one keeps that as well (#207)
        atexit.unregister(tidy)
        print(f'real_slurm: keeps the datapath {GB_DATAPATH_DIR}')
    part = os.environ.get('GB_SLURM_PARTITION') or None
    acct = os.environ.get('GB_SLURM_ACCOUNT') or None
    seed_dir(work, part, acct)
    env = {**os.environ, 'GB_DATAPATH': GB_DATAPATH_DIR}

    p = sh(gb, 'run', '--executor', 'slurm', '--throttle', '2',
           cwd=work, env=env)
    check('submission exits 0', p.returncode == 0,
          p.stderr.strip() or p.stdout.strip())
    if p.returncode != 0:
        print(f'real_slurm: {checks} checks, {len(fails)} failed')
        return 1

    ## the newest id per task, under jobs since the file became an
    ## append-only record (ADR 0011's 2026-09-26 amendment).
    ids   = json.loads((work / '.gabbro' / 'slurm_jobs.json').read_text())['jobs']
    bases = sorted({v.split('_')[0] for v in ids.values()})
    check('seven tasks ride two submissions',
          len(ids) == 7 and len(bases) == 2, f'{sorted(ids)} {bases}')
    check('the map is one array, element-indexed',
          sorted(v.split('_')[0] for k, v in ids.items()
                 if k.startswith('proc-')) == [bases[0]] * 6
          or sorted(v.split('_')[0] for k, v in ids.items()
                    if k.startswith('proc-')) == [bases[1]] * 6,
          repr(ids))

    deadline = time.time() + args.timeout
    while time.time() < deadline:
        q = sh('squeue', '-h', '-j', ','.join(bases))
        if not q.stdout.strip():
            break
        time.sleep(3)
    else:
        check('the queue drains in time', False, 'timeout')
        dump_state(work)
        print(f'real_slurm: {checks} checks, {len(fails)} failed')
        return 1

    p = sh(gb, 'plan', cwd=work, env=env)
    check('a fresh plan absorbs everything', '0 of 7' in p.stdout,
          p.stdout + p.stderr)
    p = sh(build / 'gbattr', 'want=mean', 'stack.rsf', cwd=work, env=env)
    check('the stack is exact', p.stdout.strip() == '6', p.stdout)
    p = sh(gb, 'run', '--executor', 'slurm', cwd=work, env=env)
    check('a resubmission finds nothing to do',
          'nothing to submit' in p.stdout, p.stdout + p.stderr)

    ## status over the drained queue: every task done from the
    ## cache, the result reported, and where the site keeps
    ## accounting, peak rss scraped into the sidecars.
    p = sh(gb, 'status', cwd=work, env=env)
    check('status exits 0 after the drain', p.returncode == 0,
          p.stderr.strip() or p.stdout.strip())
    check('status reports every task done', '7 done' in p.stdout, p.stdout)
    check('status reports the result',
          'all: 2 of 2 up to date' in p.stdout, p.stdout)
    prov = json.loads((work / 'stack.rsf.prov.json').read_text())
    check('the sidecar names the job that built the stack',
          prov.get('slurm_job') == ids['stack'], repr(prov.get('slurm_job')))
    check('the sidecar names a host', bool(prov.get('host')), repr(prov))
    if has_accounting(bases[0]):
        check('status scrapes peak rss into the sidecar',
              isinstance(prov.get('max_rss_mb'), (int, float)) and
              prov['max_rss_mb'] > 0, repr(prov.get('max_rss_mb')))
        p = sh(gb, 'resources', 'suggest', cwd=work, env=env)
        check('suggest works from the scraped peaks',
              p.returncode == 0 and 'no data' not in p.stdout,
              p.stdout + p.stderr)
    else:
        print('no accounting on this site; the rss scrape is not checked')

    ## the same flow as srun steps: inside an allocation already if
    ## there is one, else one sbatch that runs the driver and waits.
    swork = work / 'srun'
    seed_dir(swork, part, acct)
    if os.environ.get('SLURM_JOB_ID'):
        p = sh(gb, 'run', '--executor', 'srun', '--jobs', '2',
               cwd=swork, env=env)
        out = p.stdout + p.stderr
        rc  = p.returncode
    else:
        argv = ['sbatch', '--wait', '--parsable', '-n1', '-c2',
                '--time=00:10:00', f'--chdir={swork}',
                f'--output={swork}/driver.out']
        if part:
            argv.append(f'--partition={part}')
        if acct:
            argv.append(f'--account={acct}')
        argv.append(f'--wrap={gb} run --executor srun --jobs 2')
        p   = sh(*argv, cwd=swork, env=env)
        rc  = p.returncode
        out = (swork / 'driver.out').read_text() \
            if (swork / 'driver.out').exists() else p.stderr
    check('the srun driver exits 0', rc == 0, out)
    check('every task ran as a step', '7 task(s) ran as srun steps' in out,
          out)
    p = sh(gb, 'plan', cwd=swork, env=env)
    check('the srun run left a clean plan', '0 of 7' in p.stdout,
          p.stdout + p.stderr)
    p = sh(build / 'gbattr', 'want=mean', 'stack.rsf', cwd=swork, env=env)
    check('the srun stack is exact', p.stdout.strip() == '6', p.stdout)
    sprov = json.loads((swork / 'stack.rsf.prov.json').read_text())
    check('the sidecar names the step',
          re.fullmatch(r'\d+\.\d+', str(sprov.get('slurm_job'))) is not None,
          repr(sprov.get('slurm_job')))
    check('step logs land under .gabbro/logs/<task>/',
          list((swork / '.gabbro' / 'logs' / 'stack').glob('*.out')) != [],
          repr(list((swork / '.gabbro' / 'logs').rglob('*'))))
    p = sh(gb, 'status', cwd=swork, env=env)
    check('status over the srun run reports every task done',
          p.returncode == 0 and '7 done' in p.stdout, p.stdout + p.stderr)

    if fails:
        dump_state(work)
    print(f'real_slurm: {checks} checks, {len(fails)} failed')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
