// reverse: flip one or more axes, the samples and the header together.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/reverse/main.c.

use crate::axis::snap_sum;
use crate::meta::row_key;
use crate::{Meta, Result, bail};

/// Which axes a reverse flips: a bitmask, 1 for axis 1, 2 for axis 2, 3
/// for both, and so on, checked against an input of `nd` axes.
pub fn flips(which: usize, nd: usize) -> Result<Vec<bool>> {
    if which.checked_shr(nd as u32).unwrap_or(0) != 0 {
        bail!("--which={which} names an axis outside the input's {nd}");
    }
    Ok((0..nd).map(|ax| (which >> ax) & 1 == 1).collect())
}

/// The header of the flipped cube: with `opt` a flipped axis keeps its
/// coordinates (o moves to the far end, d changes sign); the names
/// key1..keyN of a header table follow their rows when axis 1 is
/// flipped, whatever `opt` says. An empty axis has no far end, so it
/// keeps its coordinates.
pub fn reverse_meta(m: &Meta, flip: &[bool], opt: bool) -> Meta {
    let mut out = m.clone();
    if flip.first() == Some(&true) && m.has_row_names() {
        let n1 = m.axes[0].n;
        let names: Vec<_> = (0..n1)
            .map(|r| m.get(&format!("key{}", n1 - r)).cloned())
            .collect();
        out.rename_rows(&names);
        // in C's order: the other keys, then those that only start with
        // "key" (keyword), then the rows
        let (rows, rest): (Vec<_>, Vec<_>) = out
            .keys
            .drain(..)
            .partition(|kv| row_key(&kv.key).is_some());
        let (keyish, other): (Vec<_>, Vec<_>) =
            rest.into_iter().partition(|kv| kv.key.starts_with("key"));
        out.keys = other.into_iter().chain(keyish).chain(rows).collect();
    }
    if opt {
        for (ax, _) in out
            .axes
            .iter_mut()
            .zip(flip)
            .filter(|(a, f)| **f && a.n > 0)
        {
            ax.o = snap_sum(ax.o, (ax.n - 1) as f64 * ax.d);
            ax.d = -ax.d;
        }
    }
    out
}

/// Where each output sample of a flipped cube comes from: the counts,
/// axis 1 first, and the axes flipped.
#[derive(Debug, Clone)]
pub struct Reverse {
    pub counts: Vec<usize>,
    pub flip: Vec<bool>,
}

impl Reverse {
    /// The input trace output trace `t` is (traces counted over axes 2..).
    /// Past the axes `counts` names, whole runs of them follow unflipped.
    fn source(&self, t: usize) -> usize {
        let (mut rest, mut src, mut stride) = (t, 0, 1);
        for (&n, &f) in self.counts.iter().zip(&self.flip).skip(1) {
            let i = rest % n;
            rest /= n;
            src += if f { n - 1 - i } else { i } * stride;
            stride *= n;
        }
        src + rest * stride
    }

    /// Whole traces of `v` flipped, `unit` elements of `T` a sample. The
    /// traces given are any number of whole slabs of the axes `counts`
    /// names (any run of traces when only axis 1 flips).
    pub fn apply<T: Copy>(&self, v: &[T], unit: usize) -> Vec<T> {
        let w = self.counts[0] * unit;
        let slab = self.counts.iter().product::<usize>() * unit;
        assert!(v.len().is_multiple_of(slab), "a partial slab");
        let mut out = Vec::with_capacity(v.len());
        for t in 0..v.len().checked_div(w).unwrap_or(0) {
            let tr = &v[self.source(t) * w..][..w];
            if self.flip[0] {
                for s in tr.chunks_exact(unit).rev() {
                    out.extend_from_slice(s);
                }
            } else {
                out.extend_from_slice(tr);
            }
        }
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{Axis, Kv};

    #[test]
    fn each_bit_flips_its_axis() {
        // a 3 x 2 cube, axis 1 fastest
        let v = [0, 1, 2, 10, 11, 12];
        let r = |which| Reverse {
            counts: vec![3, 2],
            flip: flips(which, 2).unwrap(),
        };
        assert_eq!(r(1).apply(&v, 1), [2, 1, 0, 12, 11, 10]);
        assert_eq!(r(2).apply(&v, 1), [10, 11, 12, 0, 1, 2]);
        assert_eq!(r(3).apply(&v, 1), [12, 11, 10, 2, 1, 0]);
        assert_eq!(r(0).apply(&v, 1), v);
        // a sample of two elements (complex) moves whole
        let r1 = Reverse {
            counts: vec![2, 1],
            flip: vec![true, false],
        };
        assert_eq!(r1.apply(&[1, 2, 3, 4], 2), [3, 4, 1, 2]);
        assert!(flips(4, 2).is_err());
    }

    #[test]
    fn the_coordinates_and_the_row_names_follow_the_flip() {
        let m = Meta {
            axes: vec![Axis::new(3, 0.5, -1.0), Axis::new(2, 1.0, 0.0)],
            keys: vec![
                Kv::new("key1", "a"),
                Kv::new("keyword", "w"),
                Kv::new("key3", "c"),
                Kv::new("x", "1"),
            ],
            ..Meta::default()
        };
        let out = reverse_meta(&m, &[true, false], true);
        assert_eq!((out.axes[0].o, out.axes[0].d), (0.0, -0.5));
        assert_eq!((out.axes[1].o, out.axes[1].d), (0.0, 1.0));
        let keys: Vec<_> = out
            .keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val))
            .collect();
        assert_eq!(keys, ["x=1", "keyword=w", "key1=c", "key3=a"]);
        let kept = reverse_meta(&m, &[true, false], false);
        assert_eq!((kept.axes[0].o, kept.axes[0].d), (-1.0, 0.5));
    }
}
