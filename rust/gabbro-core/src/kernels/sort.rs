// sort: the values of a whole file sorted as one sequence, refilling the
// same shape.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/sort/main.c.

use std::cmp::Ordering;

use rayon::prelude::*;

use crate::{bail, Real, Result};

/// Which way a sort runs.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Order {
    /// largest first
    #[default]
    Desc,
    /// smallest first
    Asc,
}

impl Order {
    /// The names, as the C tool's order= has them.
    pub const NAMES: [&str; 2] = ["desc", "asc"];
}

impl std::str::FromStr for Order {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Order> {
        Ok(match s {
            "desc" => Order::Desc,
            "asc" => Order::Asc,
            _ => bail!("no --order named '{s}'"),
        })
    }
}

/// The samples sorted in place, in their own type: magnitudes when
/// `absolute`, and every NaN after every number in either order. The
/// sort is stable, so values that compare equal (-0 and 0) keep their
/// order.
pub fn sort<T: Real>(v: &mut [T], order: Order, absolute: bool) {
    if absolute {
        for x in v.iter_mut() {
            *x = x.abs();
        }
    }
    v.par_sort_by(|x, y| match (x.is_nan(), y.is_nan()) {
        (false, false) => {
            let o = x.partial_cmp(y).unwrap_or(Ordering::Equal);
            if order == Order::Desc { o.reverse() } else { o }
        }
        (a, b) => a.cmp(&b),
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn magnitudes_largest_first_and_nans_last() {
        let mut v = [1.0f32, -3.0, f32::NAN, 2.0];
        sort(&mut v, Order::Desc, true);
        assert_eq!(&v[..3], &[3.0, 2.0, 1.0]);
        assert!(v[3].is_nan() && v[3].is_sign_positive());
        let mut v = [f64::NAN, 1.0, -3.0, 2.0];
        sort(&mut v, Order::Asc, false);
        assert_eq!(&v[..3], &[-3.0, 1.0, 2.0]);
        assert!(v[3].is_nan());
        assert!("up".parse::<Order>().is_err());
    }
}
