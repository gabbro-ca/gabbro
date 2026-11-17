#!/usr/bin/env python3
# make_hero: the site's hero, a synthetic gather drawn as wiggle traces.
#
# Written by Aaron Girard, Center for Wave Phenomena,
# Colorado School of Mines, November 2026.
#
# Copyright 2026 The gabbro authors
#
# SPDX-License-Identifier: Apache-2.0
# SPDX-FileCopyrightText: 2026 The gabbro authors
# Provenance: original work.
'''
make_hero: the site's hero, a synthetic gather drawn as wiggle traces.

A reflectivity series with six dipping events, convolved with a Ricker
wavelet and drawn variable-area: black traces on white paper, the
positive lobes filled red. It is the front door's hero (that site's
make_hero.py) at the portrait shape of the manual's landing page, on a
paper ground of its own so it reads on the dark scheme too.
meta/project.toml names the file it writes.

    scripts/make_hero.py [--out docs/theme/hero.svg] [--traces 16] ...
'''
import argparse
from pathlib import Path

import numpy as np

repo_root = Path(__file__).resolve().parent.parent

## (t0 as a fraction of the trace, dip and curvature in samples per
## trace, amplitude), the front door hero's six events
EVENTS = [
    (0.146,  0.55,  0.95, 0.004),
    (0.288, -0.30,  0.62, 0.000),
    (0.408,  0.18, -0.80, 0.010),
    (0.546,  0.90,  0.70, 0.000),
    (0.663, -0.62, -0.55, 0.006),
    (0.817,  0.25,  0.88, 0.000),
]

COLORS = {'paper': '#fdfdfc', 'trace': '#101418', 'positive': '#a3241d'}


def ricker(f0, dt):
    '''a Ricker wavelet of peak frequency f0 [Hz] at sampling dt [s].'''
    tw = np.arange(-0.06, 0.06 + dt, dt)
    a  = (np.pi * f0 * tw) ** 2
    return (1 - 2 * a) * np.exp(-a)


def gather(ntr, nsmp, f0, dt, seed):
    '''the normalised gather, (nsmp, ntr).'''
    rng  = np.random.default_rng(seed)
    refl = np.zeros((nsmp, ntr))
    scl  = ntr / 40.0                       # dips were set for 40 traces
    for t0, dip, amp, curv in EVENTS:
        for x in range(ntr):
            xc = (x - ntr / 2) / scl
            t  = int(round(t0 * nsmp + dip * xc + curv * xc ** 2))
            if 0 <= t < nsmp:
                refl[t, x] += amp * (1.0 - 0.22 * abs(xc * scl) / (ntr / 2))
    refl += rng.normal(0, 0.02, refl.shape)
    wav   = ricker(f0, dt)
    data  = np.apply_along_axis(
        lambda tr: np.convolve(tr, wav, mode='same'), 0, refl)
    return data / np.abs(data).max()


def fmt(v):
    return f'{v:.1f}'.rstrip('0').rstrip('.')


def paths(data, width, height, pad, gain):
    '''the svg path data of the filled lobes and of the traces.'''
    nsmp, ntr = data.shape
    spacing   = (width - 2 * pad) / (ntr - 1 + gain)   # the last lobe fits
    gain      = spacing * gain              # [px] trace excursion
    ys        = pad + np.linspace(0, height - 2 * pad, nsmp)
    wiggles, fills = [], []
    for x in range(ntr):
        x0 = pad + x * spacing
        tr = data[:, x]
        wiggles.append('M' + ' L'.join(f'{fmt(px)},{fmt(py)}'
                                       for px, py in zip(x0 + tr * gain, ys)))
        ## the positive lobes, each closed back along the zero line
        pos   = np.maximum(tr, 0.0)
        edges = np.flatnonzero(np.diff(np.r_[0, pos > 0.07, 0]))
        for i0, i1 in zip(edges[::2], edges[1::2]):
            pts = ' L'.join(f'{fmt(px)},{fmt(py)}' for px, py
                            in zip(x0 + pos[i0:i1] * gain, ys[i0:i1]))
            fills.append(f'M{fmt(x0)},{fmt(ys[i0])} L{pts} '
                         f'L{fmt(x0)},{fmt(ys[i1 - 1])} Z')
    return ' '.join(fills), ' '.join(wiggles)


def render(data, width, height, pad, gain):
    fills, wiggles = paths(data, width, height, pad, gain)
    c = COLORS
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<!--
  hero.svg: the landing page's one image, a synthetic gather drawn as
  wiggle traces. made by scripts/make_hero.py; edit that, not this.
  SPDX-License-Identifier: Apache-2.0
  SPDX-FileCopyrightText: 2026 The gabbro authors
  Provenance: original work.
-->
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {fmt(width)} {fmt(height)}" role="img"
     aria-labelledby="hero-title">
  <title id="hero-title">A synthetic seismic gather: six dipping reflectors drawn as variable-area wiggle traces</title>
  <style>
    .fill   {{ fill: {c['positive']}; }}
    .wiggle {{ fill: none; stroke: {c['trace']}; stroke-width: 0.75; stroke-linejoin: round; }}
    .sweep  {{ transform-origin: left center; animation: shoot 1.5s cubic-bezier(.2,.7,.2,1) both; }}
    @keyframes shoot {{ from {{ transform: scaleX(0); }} to {{ transform: scaleX(1); }} }}
    @media (prefers-reduced-motion: reduce) {{ .sweep {{ animation: none; }} }}
  </style>
  <rect width="{fmt(width)}" height="{fmt(height)}" rx="6" fill="{c['paper']}"/>
  <clipPath id="sweep"><rect class="sweep" width="{fmt(width)}" height="{fmt(height)}"/></clipPath>
  <g clip-path="url(#sweep)">
    <path class="fill" d="{fills}"/>
    <path class="wiggle" d="{wiggles}"/>
  </g>
</svg>
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument('--out',     default='docs/theme/hero.svg',
                    help='the file written, relative to the repository')
    ap.add_argument('--traces',  type=int,   default=16)
    ap.add_argument('--samples', type=int,   default=150)
    ap.add_argument('--width',   type=float, default=320.0)   # [px]
    ap.add_argument('--height',  type=float, default=400.0)   # [px]
    ap.add_argument('--pad',     type=float, default=14.0)    # [px]
    ap.add_argument('--gain',    type=float, default=1.6,
                    help='the trace excursion, in trace spacings')
    ap.add_argument('--f0',      type=float, default=26.0)    # [Hz]
    ap.add_argument('--dt',      type=float, default=0.004)   # [s]
    ap.add_argument('--seed',    type=int,   default=11)
    args = ap.parse_args()

    data = gather(args.traces, args.samples, args.f0, args.dt, args.seed)
    svg  = render(data, args.width, args.height, args.pad, args.gain)
    out  = repo_root / args.out
    out.write_text(svg)
    print(f'make_hero: {out.relative_to(repo_root)}, {args.traces} traces, '
          f'{len(svg) / 1024:.0f} KB')


if __name__ == '__main__':
    main()
