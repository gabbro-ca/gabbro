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
    /// an even one), and 0 where that mean is 0. A window whose rms is not
    /// finite, nan or inf (a sample that is not finite, as [`rms`] keeps a
    /// window of finite samples finite), has a nan statistic under either
    /// stat, and each mean is over the windows whose rms is finite, so it
    /// reaches no other window (issue #718). The mean is summed in window
    /// order; a sum past the range of double, of finite rms near its top
    /// (a double input), is summed again scaled by the box's largest rms,
    /// as C does, so its ratio is not 0. A float input's rms is at most
    /// the largest float, and its sums never reach that range.
    pub fn statistic(&self, rms: &[f64]) -> Vec<f64> {
        if self.stat == Stat::Rms {
            return rms
                .iter()
                .map(|&r| if r.is_finite() { r } else { f64::NAN })
                .collect();
        }
        let lta = self.lta.get();
        let (before, after) = ((lta - 1) / 2, lta / 2);
        let last = rms.len().saturating_sub(1);
        (0..rms.len())
            .map(|w| {
                if !rms[w].is_finite() {
                    return f64::NAN;
                }
                let (lo, hi) = (w.saturating_sub(before), w.saturating_add(after).min(last));
                let finite = || rms[lo..=hi].iter().copied().filter(|r| r.is_finite());
                let (sum, n) = finite().fold((0.0, 0usize), |(s, n), r| (s + r, n + 1));
                let avg = if sum.is_infinite() {
                    let big = finite().fold(0.0, |m: f64, r| if r > m { r } else { m });
                    let s = finite().fold(0.0, |s, r| s + r / big);
                    big * (s / n as f64)
                } else {
                    sum / n as f64
                };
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

/// The line said, under either stat, when windows not dropped have a nan
/// statistic (a sample that is not finite, nan or inf), which are left
/// out: how many, and the first (issue #718). None when there are none.
pub fn left_out_note(stat: &[f64], drop: &[bool]) -> Option<String> {
    let mut nan = (0..stat.len()).filter(|&w| !drop[w] && stat[w].is_nan());
    let first = nan.next()?;
    Some(match 1 + nan.count() {
        1 => {
            format!("1 window holds a sample that is not finite and was left out (window {first})")
        }
        n => format!(
            "{n} windows hold a sample that is not finite and were left out (the first is window {first})"
        ),
    })
}

#[cfg(test)]
mod nan_tests {
    use super::*;

    #[test]
    fn a_nan_window_reaches_no_other_window_under_stalta() {
        // issue #718: twelve windows of rms 1 + (5 k mod 12)/2, a nan in window 5
        let mut rms: Vec<f64> = (0..12)
            .map(|k: i32| 1.0 + 0.5 * f64::from((5 * k) % 12))
            .collect();
        rms[5] = f64::NAN;
        let s = Select {
            keep: 50.0,
            stat: Stat::Stalta,
            lta: NonZeroUsize::new(5).unwrap(),
            ..Select::default()
        };
        let stat = s.statistic(&rms);
        assert!(stat[5].is_nan(), "{stat:?}");
        // the boxes of windows 3 and 7 are windows 1 to 5 and 5 to 9
        assert_eq!(
            stat[3],
            rms[3] / ((rms[1] + rms[2] + rms[3] + rms[4]) / 4.0)
        );
        assert_eq!(
            stat[7],
            rms[7] / ((rms[6] + rms[7] + rms[8] + rms[9]) / 4.0)
        );
        let none = [false; 12];
        let level = s.level(&stat, &none).unwrap();
        assert_eq!(
            s.kept(&stat, &none, level).unwrap(),
            vec![0, 1, 3, 6, 8, 10]
        );
        let one = "1 window holds a sample that is not finite and was left out (window 5)";
        assert_eq!(left_out_note(&stat, &none).as_deref(), Some(one));
        let rmsstat = Select::default().statistic(&rms);
        assert_eq!(left_out_note(&rmsstat, &none).as_deref(), Some(one));

        rms[6] = f64::NAN;
        let stat = s.statistic(&rms);
        assert!(stat[5].is_nan() && stat[6].is_nan(), "{stat:?}");
        assert_eq!(stat[7], rms[7] / ((rms[7] + rms[8] + rms[9]) / 3.0));
        let mut drop = [false; 12];
        assert_eq!(
            left_out_note(&stat, &drop).as_deref(),
            Some(
                "2 windows hold a sample that is not finite and were left out (the first is window 5)"
            )
        );
        drop[5] = true;
        assert_eq!(
            left_out_note(&stat, &drop).as_deref(),
            Some("1 window holds a sample that is not finite and was left out (window 6)")
        );
        drop[6] = true;
        assert_eq!(left_out_note(&stat, &drop), None);
    }

    #[test]
    fn an_inf_window_is_left_out_as_a_nan_one() {
        // an inf in window 5 of issue #718's twelve windows: its rms is inf,
        // which made every box holding it a mean of inf and its neighbours'
        // ratio 0, and under --stat=rms a statistic --keep=100 kept
        let mut rms: Vec<f64> = (0..12)
            .map(|k: i32| 1.0 + 0.5 * f64::from((5 * k) % 12))
            .collect();
        rms[5] = f64::INFINITY;
        let s = Select {
            keep: 50.0,
            stat: Stat::Stalta,
            lta: NonZeroUsize::new(5).unwrap(),
            ..Select::default()
        };
        let stat = s.statistic(&rms);
        assert!(stat[5].is_nan(), "{stat:?}");
        assert_eq!(
            stat[3],
            rms[3] / ((rms[1] + rms[2] + rms[3] + rms[4]) / 4.0)
        );
        assert_eq!(
            stat[7],
            rms[7] / ((rms[6] + rms[7] + rms[8] + rms[9]) / 4.0)
        );
        let none = [false; 12];
        let level = s.level(&stat, &none).unwrap();
        assert_eq!(
            s.kept(&stat, &none, level).unwrap(),
            vec![0, 1, 3, 6, 8, 10]
        );
        let one = "1 window holds a sample that is not finite and was left out (window 5)";
        assert_eq!(left_out_note(&stat, &none).as_deref(), Some(one));

        let all = Select {
            keep: 100.0,
            ..Select::default()
        };
        let stat = all.statistic(&rms);
        assert!(stat[5].is_nan(), "{stat:?}");
        let level = all.level(&stat, &none).unwrap();
        assert_eq!(
            all.kept(&stat, &none, level).unwrap(),
            (0..12).filter(|&w| w != 5).collect::<Vec<_>>()
        );
        assert_eq!(left_out_note(&stat, &none).as_deref(), Some(one));

        // a -inf sample squares to an inf rms too
        rms[6] = super::rms(&[1.0, f64::NEG_INFINITY]);
        let stat = s.statistic(&rms);
        assert!(stat[5].is_nan() && stat[6].is_nan(), "{stat:?}");
        assert_eq!(stat[7], rms[7] / ((rms[7] + rms[8] + rms[9]) / 3.0));
    }

    #[test]
    fn squares_past_the_range_of_double_give_a_finite_rms() {
        // samples near 1e200: the squares overflow, the rms is 2e200
        // sqrt(1.335 / 4), and no window of them is left out
        let win = [1e200, -3e199, 2e200, -5e199];
        let got = rms(&win);
        let want = 2e200 * (1.335f64 / 4.0).sqrt();
        assert!(((got - want) / want).abs() < 1e-14, "{got} vs {want}");
        assert!(rms(&[1.0, f64::NEG_INFINITY]).is_infinite());
        assert!(rms(&[f64::INFINITY, f64::NAN]).is_nan());
        assert_eq!(rms(&[3.0f64, 4.0]), 12.5f64.sqrt());
        let mut all = vec![1.0; 12];
        all[5] = got;
        let stat = Select {
            stat: Stat::Stalta,
            lta: NonZeroUsize::new(5).unwrap(),
            ..Select::default()
        }
        .statistic(&all);
        assert!(stat.iter().all(|r| r.is_finite() && *r > 0.0), "{stat:?}");
        assert_eq!(left_out_note(&stat, &[false; 12]), None);
    }

    #[test]
    fn a_box_of_rms_near_the_top_of_double_has_a_finite_mean() {
        // three finite rms near 1.5e308 sum to inf: the box is summed again
        // scaled by its largest, as C does, where the ratio was 0
        let rms = [1.5e308, 1.2e308, 1.7e308];
        let s = Select {
            stat: Stat::Stalta,
            lta: NonZeroUsize::new(3).unwrap(),
            ..Select::default()
        };
        let stat = s.statistic(&rms);
        let scaled = |b: &[f64], r: f64| {
            let big = b.iter().fold(0.0, |m: f64, &x| if x > m { x } else { m });
            let s = b.iter().fold(0.0, |s, &x| s + x / big);
            r / (big * (s / b.len() as f64))
        };
        assert_eq!(stat[0], scaled(&rms[..2], rms[0]));
        assert_eq!(stat[1], scaled(&rms, rms[1]));
        assert_eq!(stat[2], scaled(&rms[1..], rms[2]));
        // 1.2 / (4.4 / 3), the bits of 0.8181818181818181
        assert_eq!(stat[1], 0.8181818181818181);
        assert_eq!(stat[0], 1.1111111111111112);
        assert_eq!(stat[2], 1.1724137931034482);
        // an ordinary box keeps its plain mean, to the bit
        let low = [1.5, 1.2, 1.7];
        let stat = s.statistic(&low);
        assert_eq!(stat[1], low[1] / ((low[0] + low[1] + low[2]) / 3.0));
        assert_eq!(stat[0], low[0] / ((low[0] + low[1]) / 2.0));
    }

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

/// The rms of one window, its squares summed in order in double. Squares
/// past the range of double with every sample finite (samples past about
/// 1e154) are summed again scaled by the largest magnitude, as C does, so
/// only a sample that is not finite gives an rms that is not; any other
/// window gives what it always did.
pub fn rms<T: Real>(win: &[T]) -> f64 {
    let ss = win.iter().fold(0.0, |s, &x| {
        let x: f64 = x.as_();
        s + x * x
    });
    if !ss.is_infinite() {
        return (ss / win.len() as f64).sqrt();
    }
    let big = win.iter().fold(0.0, |m: f64, &x| {
        let x: f64 = x.as_();
        if x.abs() > m { x.abs() } else { m }
    });
    if big.is_infinite() {
        return ss;
    }
    let ss = win.iter().fold(0.0, |s, &x| {
        let x: f64 = x.as_();
        let y = x / big;
        s + y * y
    });
    big * (ss / win.len() as f64).sqrt()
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
