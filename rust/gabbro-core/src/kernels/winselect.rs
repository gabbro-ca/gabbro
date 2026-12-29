// winselect: the windows whose rms is at or below one global level.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/winselect/main.c.
// Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
//             doi:10.26182/5d1ad35f77f01;
//             Girard and Shragge (2020), Geophysical Prospecting
//             68(1):293-312, doi:10.1111/1365-2478.12794.

//! The numbers of `gb winselect`: each window's rms, the statistic the
//! windows are ranked by (the rms, or the rms over the mean rms of the
//! windows around it), the level (a percentile of that statistic, or a
//! level given), and the windows at or below it. Nothing here reads a
//! file.

use std::num::NonZeroUsize;

use rayon::prelude::*;

use crate::token;
use crate::{Real, Result, bail};

/// What the windows are ranked by.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Stat {
    /// each window's rms
    #[default]
    Rms,
    /// each window's rms over the mean rms of the windows around it
    Stalta,
}

impl Stat {
    pub const NAMES: [&'static str; 2] = ["rms", "stalta"];
}

impl std::str::FromStr for Stat {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Stat> {
        Ok(match s {
            "rms" => Stat::Rms,
            "stalta" => Stat::Stalta,
            _ => bail!("--stat={s} is not rms or stalta"),
        })
    }
}

/// A selection as asked for.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Select {
    /// the percentile of the statistic that sets the level
    pub keep: f64,
    /// the level itself, which overrides `keep`
    pub thresh: Option<f64>,
    pub stat: Stat,
    /// windows in the long-term average of [`Stat::Stalta`]
    pub lta: NonZeroUsize,
}

/// The windows in the long-term average when --lta is not given.
const LTA: NonZeroUsize = NonZeroUsize::new(120).unwrap();

impl Default for Select {
    fn default() -> Self {
        Select {
            keep: 60.0,
            thresh: None,
            stat: Stat::Rms,
            lta: LTA,
        }
    }
}

impl Select {
    /// The checks the C tool makes before it opens its input, in its
    /// order (--lta is a count, at least 1 by its type): a --keep or
    /// --thresh that is not finite, a --keep outside (0, 100], a negative
    /// --thresh.
    pub fn check(&self) -> Result<()> {
        if !self.keep.is_finite() {
            bail!("--keep={} is not finite", token::double(self.keep));
        }
        if let Some(t) = self.thresh
            && !t.is_finite()
        {
            bail!("--thresh={} is not finite", token::double(t));
        }
        if !(self.keep > 0.0 && self.keep <= 100.0) {
            bail!("--keep={} must lie in (0, 100]", token::double(self.keep));
        }
        if let Some(t) = self.thresh
            && t < 0.0
        {
            bail!("--thresh={} must not be negative", token::double(t));
        }
        Ok(())
    }

    /// The statistic each window is ranked by, from the windows' rms in
    /// order: the rms itself, or under [`Stat::Stalta`] the rms over the
    /// mean rms of the windows from w - (lta - 1)/2 to w + lta/2, clipped
    /// at the ends (centred for an odd lta, one more after than before for
    /// an even one), and 0 where that mean is 0. The mean is summed in
    /// window order.
    pub fn statistic(&self, rms: &[f64]) -> Vec<f64> {
        if self.stat == Stat::Rms {
            return rms.to_vec();
        }
        let lta = self.lta.get();
        let (before, after) = ((lta - 1) / 2, lta / 2);
        let last = rms.len().saturating_sub(1);
        (0..rms.len())
            .map(|w| {
                let (lo, hi) = (w.saturating_sub(before), w.saturating_add(after).min(last));
                let avg = rms[lo..=hi].iter().fold(0.0, |s, &r| s + r) / (hi - lo + 1) as f64;
                if avg > 0.0 { rms[w] / avg } else { 0.0 }
            })
            .collect()
    }

    /// The level: --thresh when given, else the --keep percentile of the
    /// statistic of the windows not dropped. A window whose statistic is
    /// nan (a nan sample) has no rank, so it is left out of the level as a
    /// dropped one is, and never kept. A --drop that leaves no window is
    /// refused, and so is an input whose every window is nan.
    ///
    /// # Panics
    ///
    /// If `drop` is not of the length of `stat`.
    pub fn level(&self, stat: &[f64], drop: &[bool]) -> Result<f64> {
        assert_eq!(
            drop.len(),
            stat.len(),
            "a drop list of another length than the windows"
        );
        if let Some(t) = self.thresh {
            return Ok(t);
        }
        let mut left: Vec<f64> = stat
            .iter()
            .zip(drop)
            .filter(|&(_, &d)| !d)
            .map(|(&s, _)| s)
            .collect();
        if left.is_empty() {
            bail!("--drop excludes every window");
        }
        left.retain(|s| !s.is_nan());
        if left.is_empty() {
            bail!("every window left has a nan statistic, so none can be ranked");
        }
        left.sort_by(f64::total_cmp);
        Ok(percentile(&left, self.keep))
    }

    /// The windows kept, in order: those not dropped whose statistic is at
    /// or below `level`. Keeping none is refused, naming the level and the
    /// quietest window's statistic.
    ///
    /// # Panics
    ///
    /// If `drop` is not of the length of `stat`.
    pub fn kept(&self, stat: &[f64], drop: &[bool], level: f64) -> Result<Vec<usize>> {
        assert_eq!(
            drop.len(),
            stat.len(),
            "a drop list of another length than the windows"
        );
        let kept: Vec<usize> = stat
            .iter()
            .zip(drop)
            .enumerate()
            .filter(|&(_, (&s, &d))| !d && s <= level)
            .map(|(w, _)| w)
            .collect();
        if kept.is_empty() {
            // f64::min passes over a nan window
            let quiet = stat.iter().copied().fold(f64::NAN, f64::min);
            let what = if self.stat == Stat::Stalta {
                "rms/lta"
            } else {
                "rms"
            };
            bail!(
                "no window has {what} at or below {}; the quietest is {}",
                token::double(level),
                token::double(quiet)
            );
        }
        Ok(kept)
    }
}

#[cfg(test)]
mod nan_tests {
    use super::*;

    #[test]
    fn a_nan_window_has_no_rank() {
        let s = Select {
            thresh: None,
            ..Select::default()
        };
        let mut stat: Vec<f64> = (1..=10).map(f64::from).collect();
        stat[3] = f64::NAN;
        let level = s.level(&stat, &[false; 10]).unwrap();
        assert!(level.is_finite(), "{level}");
        let kept = s.kept(&stat, &[false; 10], level).unwrap();
        assert!(!kept.contains(&3), "{kept:?}");
        assert!(s.level(&[f64::NAN, f64::NAN], &[false; 2]).is_err());
    }
}

/// The rms of one window, its squares summed in order in double.
pub fn rms<T: Real>(win: &[T]) -> f64 {
    let ss = win.iter().fold(0.0, |s, &x| {
        let x: f64 = x.as_();
        s + x * x
    });
    (ss / win.len() as f64).sqrt()
}

/// The rms of each window of `per` samples in `v`, the windows in
/// parallel (each one's sum is in order, so the threads change nothing).
pub fn rms_each<T: Real>(v: &[T], per: usize) -> Vec<f64> {
    v.par_chunks(per).map(rms).collect()
}

/// The `q`-th percentile of the sorted values, linearly interpolated
/// between order statistics as quantile and numpy.percentile do.
pub fn percentile(sorted: &[f64], q: f64) -> f64 {
    let n = sorted.len();
    let pos = q / 100.0 * (n - 1) as f64;
    let lo = pos.floor() as usize;
    let fr = pos - lo as f64;
    if lo >= n - 1 {
        return sorted[n - 1];
    }
    sorted[lo] + fr * (sorted[lo + 1] - sorted[lo])
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keep_50_puts_the_level_at_the_median_and_keeps_a_tie() {
        let s = Select {
            keep: 50.0,
            ..Select::default()
        };
        let rms = [1.0, 2.0, 3.0, 2.0];
        let none = [false; 4];
        let level = s.level(&rms, &none).unwrap();
        assert_eq!(level, 2.0);
        assert_eq!(s.kept(&rms, &none, level).unwrap(), vec![0, 1, 3]);
        assert_eq!(percentile(&[1.0, 2.0, 3.0, 4.0], 50.0), 2.5);
        assert_eq!(percentile(&[1.0, 2.0, 3.0, 4.0], 100.0), 4.0);
    }

    #[test]
    fn a_dropped_window_is_out_of_the_level_and_never_kept() {
        let s = Select {
            keep: 100.0,
            ..Select::default()
        };
        let rms = [1.0, 9.0, 2.0];
        let drop = [false, true, false];
        let level = s.level(&rms, &drop).unwrap();
        assert_eq!(level, 2.0);
        assert_eq!(s.kept(&rms, &drop, level).unwrap(), vec![0, 2]);
        let e = s.level(&rms, &[true; 3]).unwrap_err().to_string();
        assert_eq!(e, "--drop excludes every window");
    }

    #[test]
    fn stalta_is_centred_for_an_odd_lta_and_one_more_after_for_an_even_one() {
        let rms = [1.0, 2.0, 4.0, 1.0];
        let lta = |n| NonZeroUsize::new(n).unwrap();
        let odd = Select {
            stat: Stat::Stalta,
            lta: lta(3),
            ..Select::default()
        }
        .statistic(&rms);
        assert_eq!(
            odd,
            vec![1.0 / 1.5, 2.0 / (7.0 / 3.0), 4.0 / (7.0 / 3.0), 1.0 / 2.5]
        );
        let even = Select {
            stat: Stat::Stalta,
            lta: lta(2),
            ..Select::default()
        }
        .statistic(&rms);
        assert_eq!(even, vec![1.0 / 1.5, 2.0 / 3.0, 4.0 / 2.5, 1.0]);
        let quiet = Select {
            stat: Stat::Stalta,
            lta: lta(3),
            ..Select::default()
        }
        .statistic(&[0.0, 0.0]);
        assert_eq!(quiet, vec![0.0, 0.0]);
    }

    #[test]
    fn keeping_nothing_names_the_level_and_the_quietest() {
        let s = Select {
            thresh: Some(0.5),
            ..Select::default()
        };
        let e = s
            .kept(&[1.0, 2.0, 3.0], &[false; 3], 0.5)
            .unwrap_err()
            .to_string();
        assert_eq!(e, "no window has rms at or below 0.5; the quietest is 1");
    }

    #[test]
    fn the_options_are_checked_in_c_order() {
        let bad = |s: Select| s.check().unwrap_err().to_string();
        assert_eq!(
            bad(Select {
                keep: f64::NAN,
                ..Select::default()
            }),
            "--keep=nan is not finite"
        );
        assert_eq!(
            bad(Select {
                keep: 0.0,
                ..Select::default()
            }),
            "--keep=0 must lie in (0, 100]"
        );
        assert_eq!(
            bad(Select {
                thresh: Some(-1.0),
                ..Select::default()
            }),
            "--thresh=-1 must not be negative"
        );
    }

    #[test]
    fn rms_sums_squares_in_double() {
        let v: Vec<f32> = vec![3.0, 4.0, 0.0, 0.0];
        assert_eq!(rms_each(&v, 2), vec![(12.5f64).sqrt(), 0.0]);
    }

    #[test]
    #[should_panic(expected = "drop list")]
    fn a_drop_list_short_of_the_windows_is_a_bug() {
        let s = Select {
            thresh: None,
            ..Select::default()
        };
        let _ = s.level(&[1.0, 2.0, 3.0], &[false; 2]);
    }
}
