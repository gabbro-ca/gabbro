# the plot tools' python side: read a cube, draw it, write the picture.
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
'''
the plot tools' python side: read a cube, draw it, write the picture.

The C shims (tools/grey, tools/wiggle, tools/graph) validate the
call against the registry and exec this module with the tool name as
the first argument. A picture file is the product here, the one
place that is true (the phase 6 handoff); the backend is forced to
Agg before matplotlib loads, so no tool ever opens a window.
'''
import os
import sys
import tempfile
from pathlib import Path

## before any matplotlib import anywhere below (PLAN sect. 5.4:
## nothing that opens a window). respects an explicit override.
os.environ.setdefault('MPLBACKEND', 'Agg')

from .. import plot                                           # noqa: E402
from ..io import rsf                                          # noqa: E402

FORMATS = ('.png', '.pdf', '.svg')

BOOL_PARAMS = {'fill', 'verbose', 'pack'}
VALUE_PARAMS = {'out', 'clip', 'cmap', 'title', 'xcur', 'skip',
                'width', 'height', 'dpi', 'input', 'output'}


def fail(msg):
    raise rsf.RsfError(msg)


def parse_args(argv):
    opt, pos = {}, []
    k = 0
    while k < len(argv):
        tok = argv[k]
        if tok in ('-i', '--input'):
            k += 1
            opt['input'] = argv[k] if k < len(argv) else fail(
                f'{tok} needs a file')
        elif tok in ('-o', '--output'):
            k += 1
            opt['out'] = argv[k] if k < len(argv) else fail(
                f'{tok} needs a file')
        elif tok.startswith('--'):
            name = tok[2:]
            if name in BOOL_PARAMS:
                opt[name] = 'y'
            elif name in VALUE_PARAMS and k + 1 < len(argv):
                k += 1
                opt[name] = argv[k]
            else:
                fail(f'unknown option {tok}')
        elif '=' in tok and tok[0].isalpha():
            name, _, val = tok.partition('=')
            opt[name] = val
        else:
            pos.append(tok)
        k += 1
    return opt, pos


def truthy(val, name):
    if val in ('y', '1', 'true', 'yes'):
        return True
    if val in ('n', '0', 'false', 'no'):
        return False
    fail(f'{name}= takes y or n, not {val!r}')


def _open_input(name, scratch):
    '''the cube: a named file, or stdin spooled to a scratch file,
    since the reader wants something seekable to map.'''
    if name not in (None, '-'):
        return rsf.open(name)
    if sys.stdin.isatty():
        fail('no input: name an rsf file or pipe one in')
    spool = Path(scratch) / 'stdin.rsf'
    spool.write_bytes(sys.stdin.buffer.read())
    return rsf.open(spool)


def main(argv):
    tool = argv[0]
    try:
        opt, pos = parse_args(argv[1:])
        files = [opt.get('input')] if opt.get('input') else []
        files += pos
        out = opt.get('out')
        if out is None and len(files) > 1:
            out = files.pop()
        if out is None:
            fail('a picture file is the product: name it with '
                 'out=fig.png (.png, .pdf, or .svg)')
        suffix = Path(out).suffix.lower()
        if suffix not in FORMATS:
            fail(f'{out}: pictures are written by extension, one of '
                 + ', '.join(FORMATS))
        if len(files) > 1:
            fail(f'one input cube; got {len(files)}')

        with tempfile.TemporaryDirectory(prefix='gb-plot-') as scratch:
            f = _open_input(files[0] if files else None, scratch)

            kw = {}
            if opt.get('title') is not None:
                kw['title'] = opt['title']
            if tool in ('grey', 'wiggle') and opt.get('clip') is not None:
                kw['clip'] = float(opt['clip'])
            if tool == 'grey' and opt.get('cmap') is not None:
                kw['cmap'] = opt['cmap']
            if tool == 'wiggle':
                if opt.get('xcur') is not None:
                    kw['xcur'] = float(opt['xcur'])
                if opt.get('skip') is not None:
                    kw['skip'] = int(opt['skip'])
                if opt.get('fill') is not None:
                    kw['fill'] = truthy(opt['fill'], 'fill')

            draw = {'grey': plot.grey, 'wiggle': plot.wiggle,
                    'graph': plot.graph}[tool]
            ax = draw(f, **kw)

            fig = ax.figure
            width  = float(opt.get('width', 6.0))    # [in]
            height = float(opt.get('height', 6.0))   # [in]
            fig.set_size_inches(width, height)
            fig.tight_layout()
            fig.savefig(out, dpi=int(opt.get('dpi', 150)))
        if truthy(opt.get('verbose', 'n'), 'verbose'):
            print(f'{tool}: wrote {out}', file=sys.stderr)
        return 0
    except rsf.RsfError as exc:
        print(f'{tool}: {exc}', file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f'{tool}: {exc.filename}: no such file', file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f'{tool}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
