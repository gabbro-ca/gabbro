// pad: zeros before and after any axis of a hypercube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/pad/main.c, and gb_copy_meta_rows in
// src/cli/gbutil.c.

use crate::axis::snap_sum;
use crate::meta::row_key;
use crate::{Kv, Meta, Result, bail};

/// What was asked of one axis: zeros before it, zeros after it, and the
/// length once padded (which sets the zeros after when they are not
/// given). Signed, as typed, so a negative one is refused by name.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct AxisPad {
    pub beg: Option<i64>,
    pub end: Option<i64>,
    pub n: Option<i64>,
}

impl AxisPad {
    pub fn is_empty(&self) -> bool {
        *self == AxisPad::default()
    }
}

/// A padding settled on an input: its counts and the output's, and the
/// zeros before each axis (axis 1 first).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Pad {
    pub nin: Vec<usize>,
    pub nout: Vec<usize>,
    pub beg: Vec<usize>,
}

/// The rows of axis 1 named again after a tool moves them: when `m`
/// names its rows (`key1=`, ...), the free keys that do not start with
/// "key" keep their order, the ones that start with it but name no row
/// (`keyword=`) follow, and then the name of each row `k` that `to(k)`
/// keeps, as `key<to(k)>`, in output row order. A header that names no
/// rows is left as it is. As gb_copy_meta_rows does; `to` giving None
/// for every row drops the names.
pub fn move_rows(m: &mut Meta, to: impl Fn(usize) -> Option<usize>) {
    if !m.has_row_names() {
        return;
    }
    let keys = std::mem::take(&mut m.keys);
    let (named, other): (Vec<Kv>, Vec<Kv>) =
        keys.into_iter().partition(|kv| kv.key.starts_with("key"));
    let (rows, words): (Vec<Kv>, Vec<Kv>) =
        named.into_iter().partition(|kv| row_key(&kv.key).is_some());
    let mut moved: Vec<(usize, Kv)> = rows
        .into_iter()
        .filter_map(|kv| {
            let r = to(row_key(&kv.key)?)?;
            Some((r, Kv::new(format!("key{r}"), kv.val)))
        })
        .collect();
    moved.sort_by_key(|(r, _)| *r);
    m.keys = other
        .into_iter()
        .chain(words)
        .chain(moved.into_iter().map(|(_, kv)| kv))
        .collect();
}

impl Pad {
    /// The padding `asked` (axis 1 first; an axis not named is left as
    /// it is) of an input `m`, every refusal of the C tool made here.
    pub fn new(m: &Meta, asked: &[AxisPad]) -> Result<Pad> {
        let nd = m.axes.len();
        if nd == 0 {
            bail!("the input has no axis to pad");
        }
        if let Some((i, _)) = asked
            .iter()
            .enumerate()
            .skip(nd)
            .find(|(_, p)| !p.is_empty())
        {
            bail!("axis {} outside the input's {nd}", i + 1);
        }
        let none = AxisPad::default();
        let (mut nout, mut beg) = (Vec::with_capacity(nd), Vec::with_capacity(nd));
        for (i, a) in m.axes.iter().enumerate() {
            let (ax, p) = (i + 1, asked.get(i).unwrap_or(&none));
            let (b, e) = (p.beg.unwrap_or(0), p.end.unwrap_or(0));
            if b < 0 || e < 0 {
                bail!("negative padding on axis {ax}");
            }
            let Ok(nin) = i64::try_from(a.n) else {
                bail!("axis {ax} has more samples than an int64 counts")
            };
            let Some(mut sum) = b.checked_add(nin).and_then(|s| s.checked_add(e)) else {
                bail!("axis {ax} would hold more samples than an int64 counts");
            };
            if let Some(total) = p.n {
                if p.end.is_some() {
                    if total != sum {
                        bail!("--n={ax}={total} disagrees with beg+n+end={sum}");
                    }
                } else {
                    sum = total;
                    if total < b.saturating_add(nin) {
                        bail!(
                            "--n={ax}={total} holds less than the axis; pad never removes anything"
                        );
                    }
                }
            }
            nout.push(sum as usize);
            beg.push(b as usize);
        }
        if nout
            .iter()
            .try_fold(1i64, |acc, &n| acc.checked_mul(i64::try_from(n).ok()?))
            .is_none()
        {
            bail!("the padded shape n1*..*n{nd} overflows int64");
        }
        Ok(Pad {
            nin: m.counts(),
            nout,
            beg,
        })
    }

    /// The output's header: each axis its padded length, its origin moved
    /// back by the zeros before it, and the rows of a header table named
    /// where the zeros before axis 1 move them (a padded row unnamed).
    pub fn meta(&self, m: &Meta) -> Meta {
        let mut out = m.clone();
        if self.beg.first().is_some_and(|&b| b != 0) {
            let (n1, b1) = (self.nin[0], self.beg[0]);
            move_rows(&mut out, |k| (k <= n1).then_some(k + b1));
        }
        for ((a, &n), &b) in out.axes.iter_mut().zip(&self.nout).zip(&self.beg) {
            a.n = n;
            if b != 0 {
                a.o = snap_sum(a.o, -(b as f64) * a.d);
            }
        }
        out
    }

    /// Traces of the input (axes 2.. multiplied).
    pub fn traces_in(&self) -> usize {
        self.nin.iter().skip(1).product()
    }

    /// Traces of the output.
    pub fn traces_out(&self) -> usize {
        self.nout.iter().skip(1).product()
    }

    /// The output trace input trace `g` becomes.
    fn out_trace(&self, g: usize) -> usize {
        let (mut rest, mut o, mut stride) = (g, 0, 1);
        for ((&ni, &no), &b) in self.nin.iter().zip(&self.nout).zip(&self.beg).skip(1) {
            o += (rest % ni.max(1) + b) * stride;
            rest /= ni.max(1);
            stride *= no;
        }
        o
    }

    /// The output traces that input traces `first..first + k` lead to:
    /// from the one after the trace before `first` (the first output
    /// trace, at the start) through trace `first + k - 1`'s own (the
    /// last output trace, at the end).
    pub fn out_span(&self, first: usize, k: usize) -> (usize, usize) {
        let start = if first == 0 {
            0
        } else {
            self.out_trace(first - 1) + 1
        };
        let end = if first + k >= self.traces_in() {
            self.traces_out()
        } else {
            self.out_trace(first + k - 1) + 1
        };
        (start, end)
    }

    /// Input traces `first..` (the whole traces in `src`, `esize`-byte
    /// samples) placed in `dst`, zeros, as output traces from `start` on.
    pub fn place(&self, first: usize, src: &[u8], esize: usize, start: usize, dst: &mut [u8]) {
        let (n1, o1) = (self.nin[0] * esize, self.nout[0] * esize);
        let at1 = self.beg[0] * esize;
        if n1 == 0 {
            return;
        }
        assert!(src.len().is_multiple_of(n1), "a partial trace");
        for (t, trace) in src.chunks_exact(n1).enumerate() {
            let at = (self.out_trace(first + t) - start) * o1 + at1;
            dst[at..at + n1].copy_from_slice(trace);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Axis;

    fn pads(v: &[(Option<i64>, Option<i64>, Option<i64>)]) -> Vec<AxisPad> {
        v.iter()
            .map(|&(beg, end, n)| AxisPad { beg, end, n })
            .collect()
    }

    #[test]
    fn traces_land_inside_their_zeros() {
        let m = Meta::of_shape(&[2, 2]);
        let pad = Pad::new(
            &m,
            &pads(&[(Some(1), None, None), (Some(1), Some(1), None)]),
        )
        .unwrap();
        assert_eq!(pad.nout, [3, 4]);
        let src: Vec<u8> = vec![1, 2, 3, 4];
        let (start, end) = pad.out_span(0, 2);
        assert_eq!((start, end), (0, 4));
        let mut dst = vec![0u8; (end - start) * 3];
        pad.place(0, &src, 1, start, &mut dst);
        assert_eq!(dst, [0, 0, 0, 0, 1, 2, 0, 3, 4, 0, 0, 0]);
        // one input trace at a time: each block ends at its own trace
        assert_eq!(pad.out_span(0, 1), (0, 2));
        assert_eq!(pad.out_span(1, 1), (2, 4));
    }

    #[test]
    fn the_length_once_padded_sets_the_end() {
        let m = Meta::of_shape(&[4, 3]);
        let pad = Pad::new(&m, &pads(&[(None, None, None), (Some(1), None, Some(7))])).unwrap();
        assert_eq!(pad.nout, [4, 7]);
        let err = |p| Pad::new(&m, &pads(p)).unwrap_err().to_string();
        assert_eq!(
            err(&[(None, None, None), (Some(1), Some(1), Some(7))]),
            "--n=2=7 disagrees with beg+n+end=5"
        );
        assert_eq!(
            err(&[(Some(2), None, Some(5))]),
            "--n=1=5 holds less than the axis; pad never removes anything"
        );
        assert_eq!(err(&[(Some(-1), None, None)]), "negative padding on axis 1");
        assert_eq!(
            err(&[
                (None, None, None),
                (None, None, None),
                (Some(1), None, None)
            ]),
            "axis 3 outside the input's 2"
        );
    }

    #[test]
    fn the_origin_moves_back_and_the_rows_follow() {
        let mut m = Meta {
            axes: vec![Axis::new(3, 0.01, 2.0), Axis::new(2, 1.0, 0.0)],
            ..Meta::default()
        };
        for (k, v) in [
            ("key1", "a"),
            ("keyword", "w"),
            ("x", "1"),
            ("key3", "c"),
            ("key4", "stale"),
        ] {
            m.set(k, v).unwrap();
        }
        let pad = Pad::new(&m, &pads(&[(Some(200), None, None)])).unwrap();
        let out = pad.meta(&m);
        assert_eq!((out.axes[0].n, out.axes[0].o), (203, 0.0));
        let keys: Vec<_> = out
            .keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val))
            .collect();
        assert_eq!(keys, ["x=1", "keyword=w", "key201=a", "key203=c"]);
    }
}
