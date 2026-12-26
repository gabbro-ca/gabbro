// mask: one where a value is inside the bounds, zero outside.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/mask/main.c.

use crate::{Real, Result, bail};

/// The bounds of a mask, inclusive, as given; either may be absent.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Mask {
    pub min: Option<f64>,
    pub max: Option<f64>,
}

impl Mask {
    /// Refuses a mask with no bound.
    pub fn validate(&self) -> Result<()> {
        if self.min.is_none() && self.max.is_none() {
            bail!("at least one of --min and --max");
        }
        Ok(())
    }

    /// A bound as samples of `T` meet it: rounded to `T` first, so a float
    /// sample written as 0.1 is at a bound of 0.1, unless it lies past
    /// the largest `T`, where it stays as given (finite stays finite).
    fn bound<T: Real>(b: f64) -> f64 {
        let top: f64 = T::max_value().as_();
        if b.abs() <= top {
            T::of_f64(b).as_()
        } else {
            b
        }
    }

    /// One (1) for each sample inside the bounds, zero (0) for each one
    /// outside; a NaN sample is outside any bound.
    pub fn apply<T: Real>(&self, v: &[T]) -> Vec<i32> {
        let lo = self.min.map(Self::bound::<T>);
        let hi = self.max.map(Self::bound::<T>);
        v.iter()
            .map(|x| {
                let x: f64 = x.as_();
                i32::from(lo.is_none_or(|lo| x >= lo) && hi.is_none_or(|hi| x <= hi))
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inclusive_bounds_on_either_side_or_both() {
        let v = [-1.0f32, 0.0, 0.5, 1.0, 2.0, f32::NAN];
        assert_eq!(
            Mask {
                min: Some(0.0),
                max: Some(1.0)
            }
            .apply(&v),
            [0, 1, 1, 1, 0, 0]
        );
        assert_eq!(
            Mask {
                min: None,
                max: Some(0.0)
            }
            .apply(&v),
            [1, 1, 0, 0, 0, 0]
        );
        assert_eq!(
            Mask {
                min: Some(1.0),
                max: None
            }
            .apply(&v),
            [0, 0, 0, 1, 1, 0]
        );
        assert!(Mask::default().validate().is_err());
    }

    #[test]
    fn a_bound_is_met_in_the_input_type() {
        let m = Mask {
            min: None,
            max: Some(0.1),
        };
        assert_eq!(m.apply(&[0.1f32]), [1]);
        assert_eq!(m.apply(&[0.1f64, 0.1 + 1e-12]), [1, 0]);
        // past the largest float a bound stays finite, so inf is outside
        let m = Mask {
            min: None,
            max: Some(1e39),
        };
        assert_eq!(m.apply(&[f32::MAX, f32::INFINITY]), [1, 0]);
    }
}
