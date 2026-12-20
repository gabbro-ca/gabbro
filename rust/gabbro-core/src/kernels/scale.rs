// scale: every sample times a constant, or each block of the first axes
// divided by its own largest magnitude or its euclidean norm.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/scale/main.c.

use std::num::NonZeroUsize;

use rayon::prelude::*;

use crate::Real;

/// What a block is divided by under a normalization.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum BlockNorm {
    /// its largest magnitude
    #[default]
    Max,
    /// its euclidean norm, the square root of its sum of squares
    L2,
}

impl BlockNorm {
    /// The names, as `--norm` takes them.
    pub const NAMES: [&str; 2] = ["max", "l2"];
}

impl std::str::FromStr for BlockNorm {
    type Err = crate::Error;

    fn from_str(s: &str) -> crate::Result<BlockNorm> {
        Ok(match s {
            "max" => BlockNorm::Max,
            "l2" => BlockNorm::L2,
            _ => crate::bail!("norm={s} is not max or l2"),
        })
    }
}

/// What scale does to its input.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Scale {
    /// every sample times this constant
    Factor(f64),
    /// the input cut into blocks spanning axes 1 through this one, each
    /// divided by its own largest magnitude or its euclidean norm
    Normalize(NonZeroUsize, BlockNorm),
}

/// Every sample times `factor`, in double: a float sample is widened,
/// multiplied and narrowed once, as the C tool does.
pub fn multiply<T: Real>(v: &mut [T], factor: f64) {
    for x in v.iter_mut() {
        *x = T::of_f64(factor * x.as_());
    }
}

/// Each run of `block` samples divided by its own largest magnitude, or
/// under `BlockNorm::L2` by the square root of its sum of squares summed
/// in order, in double; an all-zero block stays zero. A NaN is passed
/// over in finding the largest, and leaves its block as it is under L2,
/// as in the C tool.
pub fn normalize<T: Real>(v: &mut [T], block: usize, norm: BlockNorm) {
    v.par_chunks_mut(block.max(1)).for_each(|b| {
        let top = match norm {
            // f64::max keeps the running peak when handed a NaN
            BlockNorm::Max => b.iter().fold(0.0f64, |top, x| top.max(x.as_().abs())),
            BlockNorm::L2 => b.iter().fold(0.0f64, |s, x| s + x.as_() * x.as_()).sqrt(),
        };
        if top > 0.0 {
            for x in b.iter_mut() {
                *x = T::of_f64(x.as_() / top);
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_float_is_multiplied_in_double_and_narrowed_once() {
        let mut v = [0.1f32, -3.0];
        multiply(&mut v, 0.3);
        assert_eq!(v, [(0.3 * (0.1f32 as f64)) as f32, (0.3 * -3.0f64) as f32]);
        let mut v = [0.1f64];
        multiply(&mut v, 0.3);
        assert_eq!(v, [0.3 * 0.1]);
    }

    #[test]
    fn each_block_meets_its_own_peak_and_zeros_stay_zero() {
        let mut v = [1.0f32, -4.0, 2.0, 0.0, 0.0, 0.0, f32::NAN, 2.0, -1.0];
        normalize(&mut v, 3, BlockNorm::Max);
        assert_eq!(&v[..6], &[0.25, -1.0, 0.5, 0.0, 0.0, 0.0]);
        assert!(v[6].is_nan());
        assert_eq!(&v[7..], &[1.0, -0.5]);
    }

    #[test]
    fn under_l2_each_block_has_unit_energy_and_a_nan_block_is_left() {
        let mut v = [3.0f32, 0.0, 4.0, 0.0, 0.0, 0.0, f32::NAN, 1.0, 1.0];
        normalize(&mut v, 3, BlockNorm::L2);
        assert_eq!(&v[..6], &[0.6, 0.0, 0.8, 0.0, 0.0, 0.0]);
        assert!(v[6].is_nan());
        assert_eq!(&v[7..], &[1.0, 1.0]);
        let mut d = [1.0f64, 1.0];
        normalize(&mut d, 2, BlockNorm::L2);
        assert_eq!(d, [1.0 / 2f64.sqrt(); 2]);
    }
}
