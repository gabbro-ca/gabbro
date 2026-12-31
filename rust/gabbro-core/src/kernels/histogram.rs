// histogram: count every value of the input into bins.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/histogram/main.c.

use std::num::NonZeroUsize;

use crate::axis::{Axis, snap};
use crate::kernels::quantile::Notes;
use crate::token;
use crate::{Meta, Real, Result, bail, mem};

/// The bins asked for: how many, and the range they span (the data's
/// own extremes where not given).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Histogram {
    pub nbin: NonZeroUsize,
    pub min: Option<f64>,
    pub max: Option<f64>,
}

/// Bytes a bin holds while the input is counted: its 64-bit counter, its
/// int32 count, and that count's copy in the output block.
const BIN_BYTES: f64 = 16.0;

/// The range the bins span, and the width of one.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Range {
    pub lo: f64,
    pub hi: f64,
    pub width: f64,
}

impl Histogram {
    /// The range of the bins from the data's extremes `lo` and `hi`,
    /// overridden by --min and --max, with C's refusals.
    pub fn range(&self, lo: f64, hi: f64) -> Result<Range> {
        let lo = self.min.unwrap_or(lo);
        let hi = self.max.unwrap_or(hi);
        if self.min.is_some() && !lo.is_finite() {
            bail!("--min={} is not finite", token::double(lo));
        }
        if self.max.is_some() && !hi.is_finite() {
            bail!("--max={} is not finite", token::double(hi));
        }
        // a nan on either side is no range either
        if lo.partial_cmp(&hi) != Some(std::cmp::Ordering::Less) {
            if self.min.is_some() || self.max.is_some() {
                bail!(
                    "--min={} is not below --max={}",
                    token::double(lo),
                    token::double(hi)
                );
            }
            bail!(
                "the data is constant at {}; give --min and --max to bin it",
                token::double(lo)
            );
        }
        let width = (hi - lo) / self.nbin.get() as f64;
        if !width.is_finite() {
            bail!(
                "the range {} to {} is too wide to bin; give --min and --max",
                token::double(lo),
                token::double(hi)
            );
        }
        // a few denormals over many bins give a width of 0, and every value a bin of inf or nan
        if width <= 0.0 {
            bail!(
                "the range {} to {} is too narrow for --n1={} bins: their width is 0 in a double; give --min and \
                 --max further apart, or fewer bins",
                token::double(lo),
                token::double(hi),
                self.nbin
            );
        }
        Ok(Range { lo, hi, width })
    }

    /// The bins refused before any is made when they do not fit `budget`
    /// bytes (and what memory can address), so a mistyped --n1 is said,
    /// not run out of memory on.
    pub fn fits(&self, budget: u64) -> Result<()> {
        let room = budget.min(isize::MAX as u64) as f64;
        let need = self.nbin.get() as f64 * BIN_BYTES;
        if need > room {
            bail!(
                "--n1={} bins need about {} GB to count, more than the {} GB budget; give a smaller --n1",
                self.nbin,
                mem::gigabytes(need, true),
                mem::gigabytes(room, false)
            );
        }
        Ok(())
    }

    /// The output's header: one axis of the bin centres. A float input's
    /// are written to fifteen figures, a double input's as binned, so
    /// the centres of a narrow double range stay on its bins.
    pub fn meta(&self, r: &Range, double: bool) -> Meta {
        let (d, o) = (r.width, r.lo + r.width / 2.0);
        let (d, o) = if double { (d, o) } else { (snap(d), snap(o)) };
        let axis = Axis {
            label: Some("Value".into()),
            ..Axis::new(self.nbin.get(), d, o)
        };
        Meta {
            axes: vec![axis],
            ..Meta::default()
        }
    }

    /// The range of `v` (the whole input): its extremes over the values
    /// that are not nan, as [`Histogram::range`] settles them.
    pub fn range_of<T: Real>(&self, v: &[T]) -> Result<Range> {
        let (mut lo, mut hi, mut nan) = (f64::INFINITY, f64::NEG_INFINITY, 0usize);
        for x in v {
            let x: f64 = x.as_();
            if x.is_nan() {
                nan += 1;
                continue;
            }
            if x < lo {
                lo = x;
            }
            if x > hi {
                hi = x;
            }
        }
        if nan == v.len() {
            bail!("every value is nan; nothing to count");
        }
        self.range(lo, hi)
    }

    /// The counts of `v` in the bins of `r`, each spanning [edge, next
    /// edge) and the last closed, as numpy.histogram does. The values
    /// outside the range and the nan ones are dropped, and how many is
    /// said in `notes`. A bin holding more values than an int32 counts is
    /// refused, where it would otherwise wrap.
    pub fn count<T: Real>(&self, v: &[T], r: &Range, notes: &Notes) -> Result<Vec<i32>> {
        let mut cnt = vec![0u64; self.nbin.get()];
        let (mut dropped, mut nan) = (0usize, 0usize);
        for x in v {
            let x: f64 = x.as_();
            if x.is_nan() {
                nan += 1;
                continue;
            }
            if !(x >= r.lo && x <= r.hi) {
                dropped += 1;
                continue;
            }
            let k = (((x - r.lo) / r.width) as usize).min(self.nbin.get() - 1);
            cnt[k] += 1;
        }
        if dropped > 0 {
            notes.say(format!(
                "{dropped} values outside [{}, {}] dropped",
                token::double(r.lo),
                token::double(r.hi)
            ));
        }
        if nan > 0 {
            notes.say(format!("{nan} nan values dropped"));
        }
        cnt.iter()
            .enumerate()
            .map(|(k, &c)| {
                i32::try_from(c).or_else(|_| {
                    bail!(
                        "bin {} holds {c} values, more than an int32 count holds",
                        k + 1
                    )
                })
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn hist(nbin: usize, min: Option<f64>, max: Option<f64>) -> Histogram {
        Histogram {
            nbin: NonZeroUsize::new(nbin).unwrap(),
            min,
            max,
        }
    }

    #[test]
    fn bins_are_half_open_and_the_last_closed() {
        let v = [0.0f32, 1.0, 2.0, 3.0, 4.0, f32::NAN, 9.0];
        let h = hist(2, Some(0.0), Some(4.0));
        let r = h.range_of(&v).unwrap();
        let notes = Notes::default();
        assert_eq!(h.count(&v, &r, &notes).unwrap(), [2, 3]);
        assert_eq!(
            notes.take(),
            ["1 values outside [0, 4] dropped", "1 nan values dropped"]
        );
        let m = h.meta(&r, false);
        assert_eq!((m.axes[0].n, m.axes[0].d, m.axes[0].o), (2, 2.0, 1.0));
    }

    #[test]
    fn the_data_sets_the_range_unless_told() {
        let v = [1.0f64, 3.0, 2.0];
        assert_eq!(
            hist(4, None, None).range_of(&v).unwrap(),
            Range {
                lo: 1.0,
                hi: 3.0,
                width: 0.5
            }
        );
        let err = |h: Histogram, v: &[f64]| h.range_of(v).unwrap_err().to_string();
        assert_eq!(
            err(hist(2, None, None), &[2.0, 2.0]),
            "the data is constant at 2; give --min and --max to bin it"
        );
        assert_eq!(
            err(hist(2, Some(3.0), Some(1.0)), &v),
            "--min=3 is not below --max=1"
        );
        assert_eq!(
            err(hist(2, None, Some(f64::INFINITY)), &v),
            "--max=inf is not finite"
        );
        assert_eq!(
            err(hist(2, None, None), &[f64::NAN]),
            "every value is nan; nothing to count"
        );
        assert_eq!(
            err(hist(1, None, None), &[-1e308, 1e308]),
            "the range -1".to_string()
                + &"0".repeat(308)
                + " to 1"
                + &"0".repeat(308)
                + " is too wide to bin; give --min and --max"
        );
        // twenty denormals over 101 bins: a width of 0, where every value
        // went to bin 0 at exit 0; over two bins the width is a denormal
        let zeros = [0.0f64; 4];
        let tiny = format!("0.{}1", "0".repeat(321));
        assert_eq!(
            err(hist(101, Some(0.0), Some(1e-322)), &zeros),
            format!(
                "the range 0 to {tiny} is too narrow for --n1=101 bins: their width is 0 in a double; give --min \
                 and --max further apart, or fewer bins"
            )
        );
        let r = hist(2, Some(0.0), Some(1e-322)).range_of(&zeros).unwrap();
        assert!(r.width > 0.0, "{r:?}");
    }

    #[test]
    fn bins_past_the_budget_are_refused_before_any_is_made() {
        assert!(hist(1 << 20, None, None).fits(16 << 20).is_ok());
        let e = hist((1 << 20) + 1, None, None)
            .fits(16 << 20)
            .unwrap_err()
            .to_string();
        assert!(
            e.starts_with(
                "--n1=1048577 bins need about 0.0157 GB to count, more than the 0.0156 GB budget"
            ),
            "{e}"
        );
        let e = hist(usize::MAX, None, None)
            .fits(u64::MAX)
            .unwrap_err()
            .to_string();
        assert!(e.contains("give a smaller --n1"), "{e}");
    }
}
