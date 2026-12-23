// quantile: percentiles of the whole input, one value per request.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/quantile/main.c, and gbcli_list in
// src/cli/gbcli.c.

use std::sync::{Arc, Mutex};

use rayon::prelude::*;

use crate::axis::Axis;
use crate::{bail, Meta, Real, Result};

/// What a step has to say about the data it ran on (the values it left
/// out, say), kept for the tool to print under its name: a step prints
/// nothing itself. Clones share the lines.
#[derive(Debug, Clone, Default)]
pub struct Notes(Arc<Mutex<Vec<String>>>);

impl Notes {
    pub fn say(&self, line: impl Into<String>) {
        if let Ok(mut v) = self.0.lock() {
            v.push(line.into());
        }
    }

    /// The lines said so far, in order, and none kept.
    pub fn take(&self) -> Vec<String> {
        self.0.lock().map(|mut v| std::mem::take(&mut *v)).unwrap_or_default()
    }
}

/// A number for a message as a header writes it: the shortest token that
/// reads back, never in exponent form, and C's nan and inf.
pub fn num(v: f64) -> String {
    if v.is_nan() {
        "nan".into()
    } else if v.is_infinite() {
        if v > 0.0 { "inf".into() } else { "-inf".into() }
    } else {
        v.to_string()
    }
}

/// The percentiles asked for, each from 0 to 100, and whether they are
/// of |x|.
#[derive(Debug, Clone, PartialEq)]
pub struct Quantile {
    pub pct: Vec<f64>,
    pub abs: bool,
}

impl Quantile {
    /// The most percentiles one call reads.
    pub const MAX: usize = 128;

    /// The comma list `list` (`--pct`), every entry a number from 0 to
    /// 100.
    pub fn parse(list: &str, abs: bool) -> Result<Quantile> {
        let n = list.split(',').count();
        if n > Quantile::MAX {
            bail!("--pct holds {n} entries; at most {}", Quantile::MAX);
        }
        let mut pct = Vec::with_capacity(n);
        for s in list.split(',') {
            match s.trim_start().parse::<f64>() {
                Ok(v) => pct.push(v),
                Err(_) => bail!("--pct: cannot parse '{list}'"),
            }
        }
        if let Some(&p) = pct.iter().find(|&&p| !(0.0..=100.0).contains(&p)) {
            bail!("--pct={} is not between 0 and 100", num(p));
        }
        Ok(Quantile { pct, abs })
    }

    /// The output's header: one sample per percentile on a bare index
    /// axis, and nothing of the input's.
    pub fn meta(&self) -> Meta {
        let axis = Axis { label: Some("Quantile".into()), ..Axis::new(self.pct.len(), 1.0, 0.0) };
        Meta { axes: vec![axis], ..Meta::default() }
    }

    /// The percentiles of `v` (all of the input, which is sorted in
    /// place, in parallel, -0 as 0): the finite values alone, how many
    /// others were left out said in `notes`. A float input is
    /// interpolated in double and rounded once; a double one in numpy's
    /// form.
    pub fn of<T: Real>(&self, v: &mut Vec<T>, notes: &Notes) -> Result<Vec<T>> {
        let total = v.len();
        v.retain_mut(|x| {
            if self.abs {
                *x = x.abs();
            }
            // -0 as 0, so values that compare equal are equal bits; a plain
            // add, since an algebraic one (Real::fadd) may be dropped
            *x = *x + T::zero();
            x.is_finite()
        });
        let kept = v.len();
        if kept < total {
            notes.say(format!("{} nan or inf values left out; the percentiles are of the {kept} finite values", total - kept));
        }
        if kept == 0 {
            bail!("no value is finite; nothing to rank");
        }
        // equal values are equal bits, so an unstable sort orders them as a
        // stable one would, whatever the threads
        v.par_sort_unstable_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
        let double = size_of::<T>() == size_of::<f64>();
        Ok(self
            .pct
            .iter()
            .map(|&p| {
                let h = p / 100.0 * (kept - 1) as f64;
                let lo = h as usize;
                let f = h - lo as f64;
                if lo + 1 >= kept {
                    v[lo]
                } else if double {
                    T::of_f64(lerp(v[lo].as_(), v[lo + 1].as_(), f))
                } else {
                    T::of_f64((1.0 - f) * v[lo].as_() + f * v[lo + 1].as_())
                }
            })
            .collect())
    }
}

/// A double percentile between the order statistics a <= b in numpy's
/// form: exactly a tie's value where a == b, and never outside [a, b];
/// where b - a overflows, the weighted sum, which cannot.
fn lerp(a: f64, b: f64, f: f64) -> f64 {
    let d = b - a;
    if !d.is_finite() {
        return (1.0 - f) * a + f * b;
    }
    if f < 0.5 { a + d * f } else { b - d * (1.0 - f) }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn percentiles_interpolate_between_order_statistics() {
        let q = Quantile::parse("0,50,100,12.5", false).unwrap();
        let mut v = vec![4.0f32, 0.0, 2.0, 1.0, 3.0];
        assert_eq!(q.of(&mut v, &Notes::default()).unwrap(), [0.0, 2.0, 4.0, 0.5]);
        let mut v = vec![0.1f64, 0.1, 0.1, 0.2];
        let q = Quantile::parse("33.3", false).unwrap();
        assert_eq!(q.of(&mut v, &Notes::default()).unwrap(), [0.1]);
    }

    #[test]
    fn the_values_not_finite_are_left_out_and_said() {
        let notes = Notes::default();
        let q = Quantile::parse("100", true).unwrap();
        let mut v = vec![f64::NAN, -3.0, f64::INFINITY, 1.0];
        assert_eq!(q.of(&mut v, &notes).unwrap(), [3.0]);
        assert_eq!(notes.take(), ["2 nan or inf values left out; the percentiles are of the 2 finite values"]);
        let mut v = vec![f32::NAN];
        assert_eq!(q.of(&mut v, &notes).unwrap_err().to_string(), "no value is finite; nothing to rank");
    }

    #[test]
    fn a_negative_zero_ranks_as_zero_and_the_threads_change_nothing() {
        let q = Quantile::parse("0,25,50", false).unwrap();
        let v: Vec<f64> = (0..10_000).map(|k| if k % 2 == 0 { -0.0 } else { 0.0 }).chain([1.0, -1.0]).collect();
        let one = rayon::ThreadPoolBuilder::new().num_threads(1).build().unwrap();
        let serial = one.install(|| q.of(&mut v.clone(), &Notes::default()).unwrap());
        let parallel = q.of(&mut v.clone(), &Notes::default()).unwrap();
        assert_eq!(serial.iter().map(|x| x.to_bits()).collect::<Vec<_>>(), [(-1.0f64).to_bits(), 0, 0]);
        assert_eq!(serial.iter().map(|x| x.to_bits()).collect::<Vec<_>>(), parallel.iter().map(|x| x.to_bits()).collect::<Vec<_>>());
    }

    #[test]
    fn a_span_past_the_largest_double_is_weighed() {
        assert_eq!(lerp(-1e308, 1e308, 0.5), 0.0);
        assert!(lerp(-1e308, 1e308, 0.1).is_finite());
    }

    #[test]
    fn a_percentile_outside_0_to_100_is_refused() {
        assert_eq!(Quantile::parse("150", false).unwrap_err().to_string(), "--pct=150 is not between 0 and 100");
        assert_eq!(Quantile::parse("nan", false).unwrap_err().to_string(), "--pct=nan is not between 0 and 100");
        assert_eq!(Quantile::parse("5,", false).unwrap_err().to_string(), "--pct: cannot parse '5,'");
        assert_eq!(num(1e-5), "0.00001");
    }
}
