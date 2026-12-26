// clip: amplitudes held to a range, on one side or both.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/clip/main.c.

use crate::{Real, Result, bail};

/// The bounds of a clip, as given. A float input is clipped at them
/// narrowed to float, a double one at them as they are, as the C tool
/// does. A side with no bound is left alone.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Clip {
    pub lower: Option<f64>,
    pub upper: Option<f64>,
}

impl Clip {
    /// Refuses a lower bound above the upper one, an empty range.
    pub fn validate(&self) -> Result<()> {
        if let (Some(lo), Some(hi)) = (self.lower, self.upper)
            && lo > hi
        {
            bail!("--lower is above --upper, an empty range");
        }
        Ok(())
    }

    /// Every sample below the lower bound becomes it, and every one above
    /// the upper bound; a NaN stays a NaN.
    pub fn apply<T: Real>(&self, v: &mut [T]) {
        let lo = self.lower.map(T::of_f64);
        let hi = self.upper.map(T::of_f64);
        for x in v.iter_mut() {
            if let Some(lo) = lo
                && *x < lo
            {
                *x = lo;
            }
            if let Some(hi) = hi
                && *x > hi
            {
                *x = hi;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_sides_one_side_and_nan() {
        let mut v = [-3.0f32, -0.5, 0.0, 2.5, f32::NAN];
        Clip {
            lower: Some(-1.0),
            upper: Some(2.0),
        }
        .apply(&mut v);
        assert_eq!(&v[..4], &[-1.0, -0.5, 0.0, 2.0]);
        assert!(v[4].is_nan());
        let mut v = [-3.0f64, 3.0];
        Clip {
            lower: None,
            upper: Some(0.0),
        }
        .apply(&mut v);
        assert_eq!(v, [-3.0, 0.0]);
    }

    #[test]
    fn a_float_input_meets_the_bound_narrowed_to_float() {
        let mut v = [1.0f32];
        Clip {
            lower: None,
            upper: Some(0.1),
        }
        .apply(&mut v);
        assert_eq!(v[0], 0.1f64 as f32);
        let mut v = [1.0f64];
        Clip {
            lower: None,
            upper: Some(0.1),
        }
        .apply(&mut v);
        assert_eq!(v[0], 0.1);
    }

    #[test]
    fn an_empty_range_is_refused() {
        assert!(
            Clip {
                lower: Some(2.0),
                upper: Some(1.0)
            }
            .validate()
            .is_err()
        );
        assert!(
            Clip {
                lower: Some(1.0),
                upper: Some(1.0)
            }
            .validate()
            .is_ok()
        );
    }
}
