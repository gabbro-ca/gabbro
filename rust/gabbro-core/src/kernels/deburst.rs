// deburst: each trace's envelope, or its spectral magnitude, brought
// down to a threshold.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/deburst/main.c.
// Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
//             doi:10.26182/5d1ad35f77f01;
//             Girard and Shragge (2020), Geophysical Prospecting
//             68(1):293-312, doi:10.1111/1365-2478.12794;
//             after Claerbout (2014), Geophysical Image
//             Estimation by Example, LULU Press.

//! One operator on a nonnegative amplitude `a` of each trace along axis
//! 1, against a threshold `R`: a hard clip gains it by `min(1, R/a)`, a
//! soft one by `1/sqrt(1 + (a/R)^2)`. In time the amplitude is the
//! envelope and the gain multiplies the samples; in frequency it is the
//! magnitude of the half spectrum and the gain multiplies the bins, the
//! phase untouched. Every trace is worked in f64, and a float trace is
//! narrowed after each pass, as the C tool does.

use std::num::NonZeroUsize;
use std::str::FromStr;

use rayon::prelude::*;

use crate::kernels::envelope::envelope_into;
use crate::kernels::fft::{ComplexFft, RealFft};
use crate::kernels::quantile::{percentile, ranked};
use crate::token;
use crate::{Error, Real, Result, bail};

/// How an amplitude past the threshold is brought down.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Clip {
    /// `min(1, R/a)`: exactly R above it, untouched below.
    Hard,
    /// `1/sqrt(1 + (a/R)^2)`, Claerbout's soft clip: 0.71 at R, and a
    /// little below it too.
    Soft,
}

impl Clip {
    pub const NAMES: [&'static str; 2] = ["hard", "soft"];
}

impl FromStr for Clip {
    type Err = Error;
    fn from_str(s: &str) -> Result<Clip> {
        match s {
            "hard" => Ok(Clip::Hard),
            "soft" => Ok(Clip::Soft),
            _ => Err(Error::new(format!("--clip={s} is not hard or soft"))),
        }
    }
}

/// One threshold for a trace: a percentile of its own amplitude, or a
/// value in amplitude units.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Level {
    Percentile(f64),
    Value(f64),
}

/// The thresholds of a spectrum: one for the trace, or one a bin.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Back {
    Global(Level),
    /// `ratio` times the running median of the magnitude over the
    /// `2 rect - 1` bins around a bin, the box clipped at the ends. The
    /// ratio only multiplies, so an infinite one is taken, as C takes
    /// one: no bin is past an infinite threshold. Where a bin's running
    /// median is exactly 0 the threshold is nan (inf times 0): the hard
    /// clip leaves that bin, where C's writes the trace nan, and the
    /// soft clip brings it to zero, as C's does.
    Local {
        rect: NonZeroUsize,
        ratio: f64,
    },
}

/// The domain the amplitude is taken in, and what that domain takes.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Domain {
    /// The envelope, in up to `niter` passes (R held from the first),
    /// stopping once the envelope's maximum is within `tol` of R.
    Time {
        level: Level,
        niter: NonZeroUsize,
        tol: f64,
    },
    /// The half spectrum's magnitude, in one pass.
    Freq(Back),
}

/// The operator: its domain and its clip.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Deburst {
    pub domain: Domain,
    pub clip: Clip,
}

impl Deburst {
    /// Every value refused before any input is read.
    pub fn check(&self) -> Result<()> {
        let level = match self.domain {
            Domain::Time { level, tol, .. } => {
                if tol.is_nan() || tol < 0.0 {
                    bail!("--tol={} must not be negative", token::double(tol));
                }
                Some(level)
            }
            Domain::Freq(Back::Global(level)) => Some(level),
            Domain::Freq(Back::Local { ratio, .. }) => {
                if ratio.is_nan() || ratio <= 0.0 {
                    bail!("--ratio={} must be positive", token::double(ratio));
                }
                None
            }
        };
        match level {
            Some(Level::Percentile(p)) if !(p > 0.0 && p < 100.0) => {
                bail!(
                    "--pct={} must lie strictly between 0 and 100",
                    token::double(p)
                )
            }
            Some(Level::Value(r)) if r.is_nan() || r < 0.0 => {
                bail!("--thresh={} must not be negative", token::double(r))
            }
            _ => Ok(()),
        }
    }
}

/// The gain that brings an amplitude `a` to the threshold `r`.
fn gain(a: f64, r: f64, clip: Clip) -> f64 {
    match clip {
        Clip::Hard => {
            if a <= r {
                1.0
            } else {
                r / a
            }
        }
        Clip::Soft => {
            let q = if r > 0.0 {
                a / r
            } else if a > 0.0 {
                f64::INFINITY
            } else {
                0.0
            };
            1.0 / (1.0 + q * q).sqrt()
        }
    }
}

/// The threshold `level` gives for the amplitudes `a`, sorting a copy
/// in `sorted`.
fn threshold(level: Level, a: &[f64], sorted: &mut Vec<f64>) -> f64 {
    match level {
        Level::Value(r) => r,
        Level::Percentile(p) => {
            sorted.clear();
            sorted.extend_from_slice(a);
            percentile(sorted, p)
        }
    }
}

/// The running median of `v` over the box of `2 r - 1` values around
/// each, clipped at the ends, into `out`; `held` is the box's copy. An
/// `r` at or past the values makes every box the whole of them, however
/// large it is.
fn running_median(v: &[f64], r: usize, out: &mut [f64], held: &mut Vec<f64>) {
    let n = v.len();
    assert_eq!(out.len(), n, "medians of another count than the values");
    for (i, o) in out.iter_mut().enumerate() {
        held.clear();
        held.extend_from_slice(&v[i.saturating_sub(r - 1)..i.saturating_add(r).min(n)]);
        let m = held.len();
        let (below, &mut upper, _) = held.select_nth_unstable_by(m / 2, ranked);
        *o = match below.iter().max_by(|a, b| ranked(a, b)) {
            Some(&lower) if m.is_multiple_of(2) => 0.5 * (lower + upper),
            _ => upper,
        };
    }
}

/// The operator settled for one trace length, applied to any number of
/// traces.
pub struct DeburstPlan {
    n1: usize,
    clip: Clip,
    domain: Planned,
}

/// A domain with the transform its amplitude takes.
enum Planned {
    Time {
        fft: ComplexFft,
        level: Level,
        niter: NonZeroUsize,
        tol: f64,
    },
    Freq {
        fft: RealFft,
        back: Back,
    },
}

impl DeburstPlan {
    /// For traces of `n1` samples. One sample is its own envelope and
    /// spectrum, where the C tool wanted two; only an empty axis is
    /// refused.
    pub fn new(n1: usize, op: Deburst) -> Result<DeburstPlan> {
        op.check()?;
        if n1 == 0 {
            bail!("axis 1 is empty, so there is no trace to deburst");
        }
        let domain = match op.domain {
            Domain::Time { level, niter, tol } => Planned::Time {
                fft: ComplexFft::new(n1),
                level,
                niter,
                tol,
            },
            Domain::Freq(back) => Planned::Freq {
                fft: RealFft::new(n1),
                back,
            },
        };
        Ok(DeburstPlan {
            n1,
            clip: op.clip,
            domain,
        })
    }

    /// Every trace of `data` (a whole number of traces, axis 1 fastest)
    /// brought down in place, traces in parallel, each on its own.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        let n1 = self.n1;
        if !data.len().is_multiple_of(n1) {
            bail!(
                "{} samples are not a whole number of traces of {n1}",
                data.len()
            );
        }
        let clip = self.clip;
        match self.domain {
            Planned::Time {
                ref fft,
                level,
                niter,
                tol,
            } => data.par_chunks_mut(n1).for_each_init(
                || (fft.scratch(), vec![0.0; n1], Vec::with_capacity(n1)),
                |(w, env, sorted), t| {
                    let mut r = None;
                    for _ in 0..niter.get() {
                        envelope_into(fft, w, t, env);
                        let r = *r.get_or_insert_with(|| threshold(level, env, sorted));
                        let top = env.iter().copied().fold(0.0, f64::max);
                        if clip == Clip::Hard && top <= r * (1.0 + tol) {
                            break;
                        }
                        for (x, &a) in t.iter_mut().zip(env.iter()) {
                            let g = gain(a, r, clip);
                            if g < 1.0 {
                                *x = T::of_f64(x.as_() * g);
                            }
                        }
                        // a soft gain is below one everywhere, so another
                        // pass would only shrink the trace again
                        if clip == Clip::Soft {
                            break;
                        }
                    }
                },
            ),
            Planned::Freq { ref fft, back } => {
                let (nf, s) = (fft.bins(), 1.0 / n1 as f64);
                data.par_chunks_mut(n1).for_each_init(
                    || {
                        (
                            fft.scratch(),
                            vec![0.0; nf],
                            vec![0.0; nf],
                            Vec::with_capacity(nf),
                        )
                    },
                    |(w, mag, thr, held), t| {
                        fft.load(w, t);
                        fft.forward(w);
                        mag.iter_mut().zip(&w.spec).for_each(|(m, c)| *m = c.norm());
                        match back {
                            Back::Global(level) => thr.fill(threshold(level, mag, held)),
                            Back::Local { rect, ratio } => {
                                running_median(mag, rect.get(), thr, held);
                                thr.iter_mut().for_each(|r| *r *= ratio);
                            }
                        }
                        for (c, (&m, &r)) in w.spec.iter_mut().zip(mag.iter().zip(thr.iter())) {
                            let g = gain(m, r, clip);
                            if g < 1.0 {
                                *c *= g;
                            }
                        }
                        fft.inverse(w);
                        t.iter_mut()
                            .zip(&w.real)
                            .for_each(|(x, &v)| *x = T::of_f64(v * s));
                    },
                );
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn time(level: Level, clip: Clip) -> Deburst {
        Deburst {
            domain: Domain::Time {
                level,
                niter: NonZeroUsize::MIN,
                tol: 1e-3,
            },
            clip,
        }
    }

    fn run(op: Deburst, x: &[f32]) -> Vec<f32> {
        let mut v = x.to_vec();
        DeburstPlan::new(x.len(), op)
            .unwrap()
            .apply(&mut v)
            .unwrap();
        v
    }

    fn spike(n: usize, k: usize) -> Vec<f32> {
        let mut v = vec![0.0; n];
        v[k] = 1.0;
        v
    }

    #[test]
    fn a_spikes_envelope_is_brought_to_the_threshold() {
        assert_eq!(
            run(time(Level::Value(0.5), Clip::Hard), &spike(8, 3))[..5],
            [0.0, 0.0, 0.0, 0.5, 0.0]
        );
        let soft = run(time(Level::Value(1.0), Clip::Soft), &spike(8, 3));
        assert!(
            (soft[3] - std::f32::consts::FRAC_1_SQRT_2).abs() < 1e-6,
            "{soft:?}"
        );
    }

    #[test]
    fn a_spike_at_zero_has_a_flat_spectrum_that_comes_down_together() {
        let op = Deburst {
            domain: Domain::Freq(Back::Global(Level::Value(0.5))),
            clip: Clip::Hard,
        };
        let got = run(op, &spike(8, 0));
        assert!(
            (got[0] - 0.5).abs() < 1e-6 && got[1..].iter().all(|x| x.abs() < 1e-6),
            "{got:?}"
        );
    }

    #[test]
    fn a_lone_tone_comes_down_to_its_empty_neighborhood() {
        let x: Vec<f32> = (0..16)
            .map(|i| (2.0 * std::f32::consts::PI * i as f32 / 4.0).cos())
            .collect();
        let rect = NonZeroUsize::new(3).unwrap();
        let op = Deburst {
            domain: Domain::Freq(Back::Local { rect, ratio: 2.0 }),
            clip: Clip::Hard,
        };
        assert!(run(op, &x).iter().all(|v| v.abs() < 1e-6));
    }

    #[test]
    fn a_trace_below_its_threshold_passes_unchanged() {
        let x: Vec<f32> = (0..32).map(|i| (i as f32 * 0.4).sin()).collect();
        assert_eq!(run(time(Level::Value(10.0), Clip::Hard), &x), x);
    }

    #[test]
    fn more_passes_bring_the_envelope_closer_and_a_double_trace_stays_double() {
        let x: Vec<f64> = (0..64)
            .map(|i| (i as f64 * 0.37).sin() * if i == 20 { 8.0 } else { 1.0 })
            .collect();
        let top = |niter: usize| {
            let op = Deburst {
                domain: Domain::Time {
                    level: Level::Value(1.0),
                    niter: NonZeroUsize::new(niter).unwrap(),
                    tol: 0.0,
                },
                clip: Clip::Hard,
            };
            let mut v = x.clone();
            DeburstPlan::new(64, op).unwrap().apply(&mut v).unwrap();
            let fft = ComplexFft::new(64);
            let mut env = vec![0.0; 64];
            envelope_into(&fft, &mut fft.scratch(), &v, &mut env);
            env.into_iter().fold(0.0, f64::max)
        };
        let (one, five) = (top(1), top(5));
        assert!(one > 1.0 && five < one, "{one} {five}");
    }

    #[test]
    fn the_running_median_clips_its_box_at_the_ends() {
        let mut out = [0.0; 5];
        running_median(&[5.0, 1.0, 4.0, 2.0, 3.0], 2, &mut out, &mut Vec::new());
        assert_eq!(out, [3.0, 4.0, 2.0, 3.0, 2.5]);
    }

    #[test]
    fn a_running_median_box_past_the_values_is_the_whole_of_them() {
        // the last is a rect no index can be added to in usize
        let v = [5.0, 1.0, 4.0, 2.0, 3.0];
        for r in [5, usize::MAX] {
            let mut out = [0.0; 5];
            running_median(&v, r, &mut out, &mut Vec::new());
            assert_eq!(out, [3.0; 5], "{r}");
        }
    }

    #[test]
    fn values_out_of_range_are_refused() {
        let msg = |op: Deburst| op.check().unwrap_err().to_string();
        assert!(msg(time(Level::Percentile(100.0), Clip::Hard)).contains("strictly between"));
        assert!(msg(time(Level::Value(f64::NAN), Clip::Hard)).contains("negative"));
        let local = |ratio: f64| Deburst {
            domain: Domain::Freq(Back::Local {
                rect: NonZeroUsize::MIN,
                ratio,
            }),
            clip: Clip::Hard,
        };
        for (ratio, said) in [
            (0.0, "--ratio=0 must be positive"),
            (-3.0, "--ratio=-3 must be positive"),
            (f64::NAN, "--ratio=nan must be positive"),
        ] {
            assert_eq!(msg(local(ratio)), said);
        }
        // an infinite ratio ran before the options were typed, and runs in C
        assert!(local(f64::INFINITY).check().is_ok());
        assert!(DeburstPlan::new(0, time(Level::Percentile(70.0), Clip::Hard)).is_err());
    }
}
