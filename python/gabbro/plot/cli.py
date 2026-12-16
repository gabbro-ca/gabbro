# the plot tools' python side: read a cube, draw it, write the picture.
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

from .. import cliargs                                        # noqa: E402
from .. import plot                                           # noqa: E402
from ..io import rsf                                          # noqa: E402

FORMATS = ('.png', '.pdf', '.svg')

## what makes a picture the same bytes each time it is drawn, as a png
## already is: a pdf and an svg are stamped with the time they were
## written unless told otherwise, and an svg names its paths and clips
## with ids salted at random unless given a salt. without this a
## figure written as either differs on every run, and gb repro
## reports it so.
STABLE_META = {'.pdf': {'CreationDate': None}, '.svg': {'Date': None}}
SVG_SALT    = 'gb-plot'

BOOL_PARAMS  = {'fill'}
VALUE_PARAMS = {'out', 'clip', 'cmap', 'title', 'xcur', 'skip',
                'width', 'height', 'dpi', 'picks', 'picks2', 'events',
                'events2', 'points', 'stations', 'color', 'event'}
TABLE_PARAMS = ('picks', 'picks2', 'events', 'events2', 'points', 'stations')


def fail(msg):
    raise rsf.RsfError(msg)


def parse_args(argv, tool=None):
    '''the C front end's grammar, bound once for every python tool
    (gabbro.cliargs); an unknown option is refused here too, since
    this module also runs on its own. tool is the drawing's name
    (grey, wiggle, graph), by which the files its parameters name
    are held to the same-file rule.'''
    return cliargs.parse_args(argv, bools=BOOL_PARAMS, known=VALUE_PARAMS,
                              fail=fail, doc=__doc__, tool=tool)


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
    return rsf.spool_stdin(scratch)


def main(argv):
    tool = argv[0]
    try:
        opt, pos = parse_args(argv[1:], tool)
        files = [opt.get('input')] if opt.get('input') else []
        files += pos
        out = opt.get('out', opt.get('output'))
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
            ## graph with points= and no cube draws the points alone and
            ## reads no stdin
            alone = tool == 'graph' and opt.get('points') and not files
            f = None if alone else _open_input(files[0] if files else None, scratch)

            kw = {}
            for k in TABLE_PARAMS:
                if opt.get(k) is not None:
                    if k in ('picks', 'picks2', 'events', 'events2') and tool == 'graph' \
                            or k in ('points', 'stations') and tool != 'graph':
                        fail(f'{k}= is not a parameter of {tool}')
                    kw[k] = rsf.open(opt[k])
            if opt.get('color') is not None:
                kw['color'] = opt['color']
            if opt.get('event') is not None:
                kw['event'] = int(opt['event'])
            if tool == 'graph' and opt.get('cmap') is not None:
                kw['cmap'] = opt['cmap']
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
            import matplotlib
            with matplotlib.rc_context({'svg.hashsalt': SVG_SALT}):
                fig.savefig(out, dpi=int(opt.get('dpi', 150)),
                            metadata=STABLE_META.get(suffix))
        if truthy(opt.get('verbose', 'n'), 'verbose'):
            print(f'{tool}: wrote {out}', file=sys.stderr)
        return 0
    except rsf.RsfError as exc:
        print(f'{tool}: {exc}', file=sys.stderr)
        return 1
    except OSError as exc:
        print(f'{tool}: {cliargs.os_line(exc)}', file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f'{tool}: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
