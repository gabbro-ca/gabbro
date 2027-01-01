// transp: swap two axes of a hypercube. data movement only.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/transp/main.c (the layout algebra); the
// cache-blocked, chunked transpose is original work.
//
// The swap of axes a < b, seen from the memory: the axes below a are
// contiguous and move whole, a unit of `run` elements. In units, an
// input element sits at
//     ia + na * (im + mid * (ib + nb * io))
// and its output place is
//     ib + nb * (im + mid * (ia + na * io))
// with `mid` the axes between a and b and `outer` the axes above b.
// For a fixed (io, im) that is a plain 2-D transpose of an nb x na
// matrix of units, done here in cache tiles, with the unit copied as a
// fixed-size `[u8; N]` when N is a small power of two (esize 4 and 8 with
// run 1 are the hot cases; run 2 of floats moves as 8-byte units).

use rayon::prelude::*;

use crate::{Axis, Meta, bail};

/// The edge of a cache tile, in units. 32 x 32 of 8-byte units is 8 KiB
/// on each side, comfortably inside L1.
const TILE: usize = 32;

/// Work below this many output bytes is not worth handing to rayon.
const PAR_MIN: usize = 1 << 18;

/// The swap reduced to five counts: `run` elements below a, `na`, `mid`
/// between, `nb`, and `outer` above b.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Plan {
    pub run: usize,
    pub na: usize,
    pub mid: usize,
    pub nb: usize,
    pub outer: usize,
}

impl Plan {
    /// The plan for the swap `plane` of `shape` (axis 1 first). Axes past
    /// the end of `shape` count as one sample, so swapping 1 and 3 of a
    /// 2-D shape is legal.
    pub fn new(shape: &[usize], plane: Plane) -> Plan {
        let (a, b) = (plane.lo(), plane.hi());
        let n = |ax: usize| shape.get(ax - 1).copied().unwrap_or(1);
        let prod = |r: std::ops::Range<usize>| r.map(n).product::<usize>();
        Plan {
            run: prod(1..a),
            na: n(a),
            mid: prod(a + 1..b),
            nb: n(b),
            outer: prod(b + 1..shape.len().max(b) + 1),
        }
    }

    /// Elements in the whole cube.
    pub fn len(&self) -> usize {
        self.run * self.na * self.mid * self.nb * self.outer
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }
}

/// Two distinct axes to swap (1-based), held smaller first, so a swap of
/// 3 and 1 is the swap of 1 and 3.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Plane {
    lo: usize,
    hi: usize,
}

impl Plane {
    /// Axes 1 and 2, the swap `transp` makes when none is named.
    pub const DEFAULT: Plane = Plane { lo: 1, hi: 2 };

    /// The swap of axes `a` and `b`, in either order.
    pub fn new(a: usize, b: usize) -> crate::Result<Plane> {
        if a == 0 || b == 0 || a == b {
            bail!("axes {a} and {b} are not two distinct axes (counted from 1)");
        }
        if a.max(b) > crate::MAX_AXES {
            bail!(
                "axis {} is past the {} axes a cube may have",
                a.max(b),
                crate::MAX_AXES
            );
        }
        Ok(Plane {
            lo: a.min(b),
            hi: a.max(b),
        })
    }

    /// The smaller axis.
    pub fn lo(self) -> usize {
        self.lo
    }

    /// The larger axis.
    pub fn hi(self) -> usize {
        self.hi
    }
}

impl Default for Plane {
    fn default() -> Self {
        Plane::DEFAULT
    }
}

/// `13` (two digits, as the C tools' plane= has it) or `1,12` (any two
/// axes, past the ninth too).
impl std::str::FromStr for Plane {
    type Err = crate::Error;

    fn from_str(s: &str) -> crate::Result<Plane> {
        let s = s.trim();
        let axes = match s.split_once(',') {
            Some((a, b)) => a.trim().parse().ok().zip(b.trim().parse().ok()),
            None if s.len() == 2 && s.bytes().all(|c| c.is_ascii_digit()) => {
                let d = s.as_bytes();
                Some((usize::from(d[0] - b'0'), usize::from(d[1] - b'0')))
            }
            None => None,
        };
        match axes {
            Some((a, b)) if a == 0 || b == 0 || a == b => {
                bail!("plane {s} is not two distinct axes")
            }
            Some((a, b)) => Plane::new(a, b),
            None => bail!("plane {s} is not two axes: two digits (13) or two numbers (1,12)"),
        }
    }
}

impl std::fmt::Display for Plane {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        if self.hi <= 9 {
            write!(f, "{}{}", self.lo, self.hi)
        } else {
            write!(f, "{},{}", self.lo, self.hi)
        }
    }
}

/// The header after the swap `plane`: the two axes trade places whole,
/// and an axis past the last is a unit one.
/// The row names `key1..keyN` go when the swap moves axis 1, whose rows
/// they name.
pub fn transp_meta(m: &Meta, plane: Plane) -> Meta {
    let (a, b) = (plane.lo(), plane.hi());
    let mut out = m.clone();
    if a == 1 && m.has_row_names() {
        out.rename_rows(&[]);
    }
    let nd = out.axes.len();
    out.axes.extend((nd..b).map(|_| Axis::default()));
    out.axes.swap(a - 1, b - 1);
    // keys bound to an axis by number go with it (issue #367)
    let mut to: Vec<usize> = (1..=out.axes.len()).collect();
    to.swap(a - 1, b - 1);
    out.move_axis_keys(&to);
    out
}

/// The swap `plane` (axis 1 fastest) of `src`, a cube of `esize`-byte
/// elements with counts `shape`. The whole output
/// is returned; see [`Plan::transpose_chunked`] to stream it instead.
pub fn transp(src: &[u8], esize: usize, shape: &[usize], plane: Plane) -> Vec<u8> {
    let mut out = vec![0u8; src.len()];
    Plan::new(shape, plane).transpose_into(src, &mut out, esize);
    out
}

impl Plan {
    /// The swap of `src`, a cube of `esize`-byte elements, into `dst`, as
    /// long as `src`: for a caller that already holds the output buffer (a
    /// typed one, say, seen as bytes), so the cube is not copied again.
    pub fn transpose_into(&self, src: &[u8], dst: &mut [u8], esize: usize) {
        assert_eq!(
            dst.len(),
            src.len(),
            "transp: the output must be as long as the input"
        );
        check(src, esize, self);
        if !self.is_empty() {
            let u = self.run * esize;
            let span = Span {
                io: 0,
                ia: 0,
                nia: self.na,
                im: 0,
                nim: self.mid,
                ib: 0,
                nib: self.nb,
            };
            for (io, d) in dst.chunks_mut(self.na * self.mid * self.nb * u).enumerate() {
                fill(src, u, self, Span { io, ..span }, d);
            }
        }
    }

    /// As [`Plan::transpose_into`], but the output goes to `sink` in order,
    /// in pieces of at most `chunk_bytes` (or one unit of `run * esize`
    /// bytes, when that is larger). Only one piece is held at a time, so a
    /// memory-mapped `src` lets the output of a cube larger than memory be
    /// written in bounded memory. The first error from `sink` stops the
    /// work and is returned.
    pub fn transpose_chunked<E>(
        &self,
        src: &[u8],
        esize: usize,
        chunk_bytes: usize,
        mut sink: impl FnMut(&[u8]) -> Result<(), E>,
    ) -> Result<(), E> {
        check(src, esize, self);
        if self.is_empty() {
            return Ok(());
        }
        let u = self.run * esize;
        let line = self.nb * u; // one (io, ia, im): every ib
        let slab = self.mid * line; // one (io, ia): every im and ib
        let chunk = chunk_bytes.max(u);
        let mut buf = vec![0u8; chunk.min(src.len())];
        let mut emit = |s: Span, buf: &mut Vec<u8>| -> Result<(), E> {
            let bytes = s.nia * s.nim * s.nib * u;
            let dst = &mut buf[..bytes];
            fill(src, u, self, s, dst);
            sink(dst)
        };
        for io in 0..self.outer {
            if slab <= chunk {
                // whole slabs: a run of ia, every im and ib
                let k = chunk / slab;
                for ia in (0..self.na).step_by(k) {
                    let nia = k.min(self.na - ia);
                    emit(
                        Span {
                            io,
                            ia,
                            nia,
                            im: 0,
                            nim: self.mid,
                            ib: 0,
                            nib: self.nb,
                        },
                        &mut buf,
                    )?;
                }
            } else if line <= chunk {
                // whole lines inside one slab: a run of im
                let k = chunk / line;
                for ia in 0..self.na {
                    for im in (0..self.mid).step_by(k) {
                        let nim = k.min(self.mid - im);
                        emit(
                            Span {
                                io,
                                ia,
                                nia: 1,
                                im,
                                nim,
                                ib: 0,
                                nib: self.nb,
                            },
                            &mut buf,
                        )?;
                    }
                }
            } else {
                // pieces of one line: a run of ib
                let k = chunk / u;
                for ia in 0..self.na {
                    for im in 0..self.mid {
                        for ib in (0..self.nb).step_by(k) {
                            let nib = k.min(self.nb - ib);
                            emit(
                                Span {
                                    io,
                                    ia,
                                    nia: 1,
                                    im,
                                    nim: 1,
                                    ib,
                                    nib,
                                },
                                &mut buf,
                            )?;
                        }
                    }
                }
            }
        }
        Ok(())
    }
}

fn check(src: &[u8], esize: usize, plan: &Plan) {
    assert!(esize > 0, "transp: esize must be positive");
    assert_eq!(
        src.len(),
        plan.len() * esize,
        "transp: {} bytes do not hold the shape",
        src.len()
    );
}

/// A box of the output inside one `io`: `nia` slabs from `ia`, `nim`
/// lines from `im`, `nib` units from `ib`. Its output is laid out
/// [ia][im][ib], which is contiguous in the file when the inner ranges
/// are whole wherever an outer one has more than one entry.
#[derive(Debug, Clone, Copy)]
struct Span {
    io: usize,
    ia: usize,
    nia: usize,
    im: usize,
    nim: usize,
    ib: usize,
    nib: usize,
}

/// Fill `dst` with the span, choosing the unit copy by its size.
fn fill(src: &[u8], u: usize, p: &Plan, s: Span, dst: &mut [u8]) {
    match u {
        1 => fill_n::<1>(src, p, s, dst),
        2 => fill_n::<2>(src, p, s, dst),
        4 => fill_n::<4>(src, p, s, dst),
        8 => fill_n::<8>(src, p, s, dst),
        16 => fill_n::<16>(src, p, s, dst),
        32 => fill_n::<32>(src, p, s, dst),
        _ => fill_bytes(src, u, p, s, dst),
    }
}

/// View bytes as `N`-byte units. `[u8; N]` has alignment 1, so any
/// slice whose length is a multiple of N qualifies.
fn units<const N: usize>(b: &[u8]) -> &[[u8; N]] {
    let (units, rest) = b.as_chunks();
    debug_assert!(rest.is_empty());
    units
}

fn units_mut<const N: usize>(b: &mut [u8]) -> &mut [[u8; N]] {
    let (units, rest) = b.as_chunks_mut();
    debug_assert!(rest.is_empty());
    units
}

/// Split the span over rayon when it is big enough: by slabs, else by
/// lines, else by pieces of the one line. `dst` holds `w` items per unit
/// of `ub` bytes; `body` fills a sub-span.
fn split<T: Send>(
    s: Span,
    dst: &mut [T],
    w: usize,
    ub: usize,
    body: &(dyn Fn(Span, &mut [T]) + Sync),
) {
    let total = s.nia * s.nim * s.nib;
    if total * ub < PAR_MIN {
        return body(s, dst);
    }
    let per = (PAR_MIN / ub).max(1); // units per task, at least
    if s.nia > 1 {
        let slab = s.nim * s.nib;
        let k = per.div_ceil(slab).max(TILE.min(s.nia)).min(s.nia);
        dst.par_chunks_mut(k * slab * w)
            .enumerate()
            .for_each(|(i, d)| {
                let ia = s.ia + i * k;
                body(
                    Span {
                        ia,
                        nia: k.min(s.ia + s.nia - ia),
                        ..s
                    },
                    d,
                )
            });
    } else if s.nim > 1 {
        let k = per.div_ceil(s.nib).min(s.nim);
        dst.par_chunks_mut(k * s.nib * w)
            .enumerate()
            .for_each(|(i, d)| {
                let im = s.im + i * k;
                body(
                    Span {
                        im,
                        nim: k.min(s.im + s.nim - im),
                        ..s
                    },
                    d,
                )
            });
    } else {
        let k = per.max(TILE).min(s.nib);
        dst.par_chunks_mut(k * w).enumerate().for_each(|(i, d)| {
            let ib = s.ib + i * k;
            body(
                Span {
                    ib,
                    nib: k.min(s.ib + s.nib - ib),
                    ..s
                },
                d,
            )
        });
    }
}

fn fill_n<const N: usize>(src: &[u8], p: &Plan, s: Span, dst: &mut [u8]) {
    let src = units::<N>(src);
    let dst = units_mut::<N>(dst);
    split(s, dst, 1, N, &|s, d| tile_n::<N>(src, p, s, d));
}

/// The serial tiled copy of one span. For each im, tiles of TILE ia by
/// TILE ib: the input rows (fixed ib) are contiguous in ia, the output
/// lines (fixed ia) contiguous in ib.
fn tile_n<const N: usize>(src: &[[u8; N]], p: &Plan, s: Span, dst: &mut [[u8; N]]) {
    let (na, mid, nb) = (p.na, p.mid, p.nb);
    // input index of (ia, im, ib) = ia + na * (im + mid * (ib + nb * io))
    let sb = na * mid; // input stride of ib
    let base = na * mid * nb * s.io;
    for a0 in (0..s.nia).step_by(TILE) {
        let a1 = (a0 + TILE).min(s.nia);
        for jm in 0..s.nim {
            let im = s.im + jm;
            for b0 in (0..s.nib).step_by(TILE) {
                let b1 = (b0 + TILE).min(s.nib);
                // one slice of the input per tile, from its first unit; row
                // ja of the tile starts ja - a0 units on and runs down a
                // column, one unit every sb. rows and columns are walked
                // with skip and step_by: they cannot panic, so the copy has
                // no index check per unit, though step_by still compares
                // against the slice's end at each step
                let tile = &src[base + s.ia + a0 + na * im + sb * (s.ib + b0)..];
                // the zips below stop at the shorter side: the tile must
                // reach the last unit of its last row, or a row comes out short
                debug_assert!(
                    tile.len() > (a1 - a0 - 1) + (b1 - b0 - 1) * sb,
                    "transp: tile past the input"
                );
                let rows = dst
                    .chunks_exact_mut(s.nib)
                    .skip(a0 * s.nim + jm)
                    .step_by(s.nim)
                    .take(a1 - a0);
                for (k, row) in rows.enumerate() {
                    let col = tile.iter().skip(k).step_by(sb);
                    for (d, x) in row.iter_mut().skip(b0).take(b1 - b0).zip(col) {
                        *d = *x;
                    }
                }
            }
        }
    }
}

/// Units of any other size: each one a slice copy. Units this odd are
/// either small and rare (run 3 of floats) or large enough that the
/// copy, not the gather, is the cost.
fn fill_bytes(src: &[u8], u: usize, p: &Plan, s: Span, dst: &mut [u8]) {
    let body = |s: Span, d: &mut [u8]| {
        let (na, mid, nb) = (p.na, p.mid, p.nb);
        // each output line (all ib of one ia, im) is a column of the input,
        // one unit every na*mid: both walked as chunk iterators
        for (l, line) in d.chunks_exact_mut(s.nib * u).enumerate() {
            let (ja, jm) = (l / s.nim, l % s.nim);
            let start = (s.ia + ja + na * (s.im + jm + mid * (s.ib + nb * s.io))) * u;
            let col = src[start..].chunks_exact(u).step_by(na * mid);
            for (o, i) in line.chunks_exact_mut(u).zip(col) {
                o.copy_from_slice(i);
            }
        }
    };
    split(s, dst, u, u, &body);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pl(a: usize, b: usize) -> Plane {
        Plane::new(a, b).unwrap()
    }

    /// The definition, one element at a time, any esize.
    fn naive(src: &[u8], esize: usize, shape: &[usize], a: usize, b: usize) -> Vec<u8> {
        let nd = shape.len().max(a).max(b);
        let n: Vec<usize> = (0..nd)
            .map(|i| shape.get(i).copied().unwrap_or(1))
            .collect();
        let total: usize = n.iter().product();
        let mut out = vec![0u8; total * esize];
        let mut on = n.clone();
        on.swap(a - 1, b - 1);
        let mut idx = vec![0usize; nd];
        for (i, unit) in src.chunks_exact(esize).enumerate() {
            let mut r = i;
            for (k, &nk) in idx.iter_mut().zip(&n) {
                *k = r % nk;
                r /= nk;
            }
            idx.swap(a - 1, b - 1);
            let o = on.iter().zip(&idx).rev().fold(0, |o, (&nk, &k)| o * nk + k);
            out[o * esize..][..esize].copy_from_slice(unit);
        }
        out
    }

    fn data(len: usize) -> Vec<u8> {
        (0..len).map(|i| (i * 131 + i / 251) as u8).collect()
    }

    #[test]
    fn a_plane_is_two_distinct_axes_in_either_order() {
        let p = |s: &str| s.parse::<Plane>().map(|p| (p.lo(), p.hi()));
        assert_eq!(p("13").unwrap(), (1, 3));
        assert_eq!(p("31").unwrap(), (1, 3));
        assert_eq!(p("1,12").unwrap(), (1, 12));
        assert_eq!(p(" 12 , 1 ").unwrap(), (1, 12));
        for bad in [
            "11", "10", "1", "123", "1,1", "0,2", "a3", "", "1,x", "-1,2",
        ] {
            assert!(p(bad).is_err(), "{bad}");
        }
        assert_eq!(Plane::default(), Plane::new(2, 1).unwrap());
        assert_eq!(Plane::new(3, 1).unwrap().to_string(), "13");
        assert_eq!(Plane::new(1, 12).unwrap().to_string(), "1,12");
    }

    #[test]
    fn axis_keys_follow_the_swap() {
        let mut m = Meta {
            axes: vec![Axis::default(); 2],
            ..Meta::default()
        };
        m.set("epoch1", "t").unwrap();
        m.set("coord_lat_axis", "2").unwrap();
        let out = transp_meta(&m, pl(2, 3));
        assert_eq!(out.get("epoch1").and_then(|v| v.as_str()), Some("t"));
        assert_eq!(
            out.get("coord_lat_axis").and_then(|v| v.as_str()),
            Some("3")
        );
    }

    #[test]
    fn plan_counts() {
        assert_eq!(
            Plan::new(&[2, 3, 4, 5], pl(2, 4)),
            Plan {
                run: 2,
                na: 3,
                mid: 4,
                nb: 5,
                outer: 1
            }
        );
        assert_eq!(
            Plan::new(&[2, 3], pl(3, 1)),
            Plan {
                run: 1,
                na: 2,
                mid: 3,
                nb: 1,
                outer: 1
            }
        );
        assert_eq!(
            Plan::new(&[2, 3, 4], pl(1, 2)),
            Plan {
                run: 1,
                na: 2,
                mid: 1,
                nb: 3,
                outer: 4
            }
        );
    }

    #[test]
    fn small_by_hand() {
        // n1=2 n2=3, esize 1: rows [0 1] [2 3] [4 5] -> [0 2 4] [1 3 5]
        let src: Vec<u8> = (0..6).collect();
        assert_eq!(transp(&src, 1, &[2, 3], pl(1, 2)), vec![0, 2, 4, 1, 3, 5]);
        // plane 13 of a 2-D file: the data do not move
        assert_eq!(transp(&src, 1, &[2, 3], pl(1, 3)), vec![0, 2, 4, 1, 3, 5]);
    }

    #[test]
    fn matches_definition() {
        let shapes: &[&[usize]] = &[
            &[7],
            &[1, 1],
            &[37, 45],
            &[64, 33, 5],
            &[3, 1, 70, 2],
            &[5, 6, 7, 8],
            &[1, 300, 1, 41],
            &[2, 33, 1, 29, 3],
        ];
        for &shape in shapes {
            for esize in [1, 2, 3, 4, 8, 16] {
                let len: usize = shape.iter().product::<usize>() * esize;
                let src = data(len);
                for a in 1..=shape.len() + 1 {
                    for b in a + 1..=shape.len() + 1 {
                        let want = naive(&src, esize, shape, a, b);
                        assert_eq!(
                            transp(&src, esize, shape, pl(a, b)),
                            want,
                            "{shape:?} esize {esize} {a}{b}"
                        );
                        assert_eq!(transp(&src, esize, shape, pl(b, a)), want);
                        for chunk in [1, 5, 64, 1000, 1 << 30] {
                            let mut got = Vec::new();
                            Plan::new(shape, pl(a, b))
                                .transpose_chunked(&src, esize, chunk, |c| {
                                    assert!(
                                        c.len()
                                            <= chunk.max(esize * Plan::new(shape, pl(a, b)).run)
                                    );
                                    got.extend_from_slice(c);
                                    Ok::<(), ()>(())
                                })
                                .unwrap();
                            assert_eq!(got, want, "{shape:?} esize {esize} {a}{b} chunk {chunk}");
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn large_enough_to_go_parallel() {
        for (shape, esize) in [
            (&[513usize, 1029][..], 4),
            (&[300, 7, 211][..], 8),
            (&[3, 900, 300][..], 1),
        ] {
            let len: usize = shape.iter().product::<usize>() * esize;
            let src = data(len);
            for (a, b) in [(1, 2), (1, 3), (2, 3)] {
                let want = naive(&src, esize, shape, a, b);
                assert_eq!(
                    transp(&src, esize, shape, pl(a, b)),
                    want,
                    "{shape:?} {a}{b}"
                );
                let mut got = Vec::new();
                Plan::new(shape, pl(a, b))
                    .transpose_chunked(&src, esize, 100_000, |c| {
                        got.extend_from_slice(c);
                        Ok::<(), ()>(())
                    })
                    .unwrap();
                assert_eq!(got, want);
            }
        }
    }

    #[test]
    fn sink_error_stops() {
        let src = data(64);
        let mut calls = 0;
        let r = Plan::new(&[8, 8], pl(1, 2)).transpose_chunked(&src, 1, 8, |_| {
            calls += 1;
            Err("full")
        });
        assert_eq!(r, Err("full"));
        assert_eq!(calls, 1);
    }

    #[test]
    fn empty_cube() {
        assert!(transp(&[], 4, &[0, 5], pl(1, 2)).is_empty());
    }

    #[test]
    fn a_plane_past_the_most_axes_a_cube_may_have_is_refused() {
        assert!(Plane::new(1, crate::MAX_AXES).is_ok());
        for p in [
            format!("1,{}", crate::MAX_AXES + 1),
            format!("1,{}", usize::MAX),
        ] {
            let e = p.parse::<Plane>().unwrap_err().to_string();
            assert!(
                e.contains(&format!("past the {} axes", crate::MAX_AXES)),
                "{p}: {e}"
            );
        }
        assert!(
            "1,1"
                .parse::<Plane>()
                .unwrap_err()
                .to_string()
                .contains("not two distinct axes")
        );
    }
}
