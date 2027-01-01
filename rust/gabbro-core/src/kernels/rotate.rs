// rotate: rotate axes cyclically, what falls off one end coming back on
// the other.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/rotate/main.c.

use crate::kernels::pad::move_rows;
use crate::{Meta, Result, bail};

/// A rotation settled on an input: its counts, and the samples each
/// axis turns by, from 0 to one less than its count (axis 1 first).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Rotate {
    pub nin: Vec<usize>,
    pub rot: Vec<usize>,
}

impl Rotate {
    /// The rotation `asked` (axis 1 first, signed; an axis not named
    /// stays) of an input `m`; an empty axis has nothing to rotate.
    pub fn new(m: &Meta, asked: &[Option<i64>]) -> Result<Rotate> {
        let nd = m.axes.len();
        if let Some((i, _)) = asked.iter().enumerate().skip(nd).find(|(_, r)| r.is_some()) {
            bail!("axis {} outside the input's {nd}", i + 1);
        }
        let nin = m.counts();
        if nd == 0 {
            bail!("the input has no axis to rotate");
        }
        let rot = nin
            .iter()
            .enumerate()
            .map(|(i, &n)| {
                if n == 0 {
                    0
                } else {
                    asked
                        .get(i)
                        .copied()
                        .flatten()
                        .unwrap_or(0)
                        .rem_euclid(n as i64) as usize
                }
            })
            .collect();
        Ok(Rotate { nin, rot })
    }

    /// The output's header: the input's, with the names of a header
    /// table's rows following them when axis 1 turns.
    pub fn meta(&self, m: &Meta) -> Meta {
        let mut out = m.clone();
        let (n1, r1) = (self.nin[0], self.rot[0]);
        if r1 != 0 {
            move_rows(&mut out, |k| (k <= n1).then(|| (k - 1 + r1) % n1 + 1));
        }
        out
    }

    /// The rotation of `src`, whole slabs of the axes `nin` names (the
    /// whole cube, or any run of them), of `esize`-byte samples, into
    /// `dst`: output sample i of an axis comes from i - rot, wrapped.
    ///
    /// # Panics
    ///
    /// If `src` holds a partial slab, or `dst` is not of its length.
    pub fn apply(&self, src: &[u8], esize: usize, dst: &mut [u8]) {
        let (n1, r1) = (self.nin[0], self.rot[0]);
        let tb = n1 * esize;
        let split = (n1 - r1) * esize;
        assert_eq!(
            dst.len(),
            src.len(),
            "an output of another length than the input"
        );
        let slab = self.nin.iter().product::<usize>() * esize;
        assert!(src.len().is_multiple_of(slab), "a partial slab");
        for (t, out) in dst.chunks_exact_mut(tb).enumerate() {
            let (mut rest, mut s, mut stride) = (t, 0, 1);
            for (&n, &r) in self.nin.iter().zip(&self.rot).skip(1) {
                s += ((rest % n) + n - r) % n * stride;
                rest /= n;
                stride *= n;
            }
            // the slab the trace is in
            s += rest * stride;
            let from = &src[s * tb..(s + 1) * tb];
            out[..tb - split].copy_from_slice(&from[split..]);
            out[tb - split..].copy_from_slice(&from[..split]);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Kv;

    #[test]
    fn each_axis_turns_as_numpy_roll() {
        let m = Meta::of_shape(&[3, 2]);
        let r = Rotate::new(&m, &[Some(1), Some(-1)]).unwrap();
        assert_eq!(r.rot, [1, 1]);
        let src: Vec<u8> = (0..6).collect();
        let mut dst = vec![0u8; 6];
        r.apply(&src, 1, &mut dst);
        assert_eq!(dst, [5, 3, 4, 2, 0, 1]);
    }

    #[test]
    fn the_row_names_follow_their_rows() {
        let mut m = Meta::of_shape(&[3]);
        m.keys = vec![
            Kv::new("key1", "a"),
            Kv::new("key3", "c"),
            Kv::new("key9", "x"),
        ];
        let r = Rotate::new(&m, &[Some(1)]).unwrap();
        let keys: Vec<_> = r
            .meta(&m)
            .keys
            .iter()
            .map(|kv| format!("{}={}", kv.key, kv.val))
            .collect();
        assert_eq!(keys, ["key1=c", "key2=a"]);
    }

    #[test]
    fn an_axis_past_the_input_is_refused_and_an_empty_one_turns_by_nothing() {
        let m = Meta::of_shape(&[3]);
        assert_eq!(
            Rotate::new(&m, &[None, Some(1)]).unwrap_err().to_string(),
            "axis 2 outside the input's 1"
        );
        let r = Rotate::new(&Meta::of_shape(&[0, 2]), &[Some(5), Some(3)]).unwrap();
        assert_eq!(r.rot, [0, 1]);
    }
}
