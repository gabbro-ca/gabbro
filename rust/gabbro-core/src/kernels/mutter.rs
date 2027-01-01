// mutter: a mute before or after a time on each trace, a line in offset
// or a time given per trace, cut sharp or tapered.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/mutter/main.c.

use std::f64::consts::PI;

use crate::{Error, Real, Result, bail};

/// The shape of the taper over `tlen` past the mute time.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Taper {
    /// u itself, u from zero on the mute time to one tlen past it
    #[default]
    Linear,
    /// 0.5 (1 - cos(pi u))
    Cosine,
}

impl Taper {
    pub const NAMES: [&'static str; 2] = ["linear", "cosine"];

    pub fn name(self) -> &'static str {
        match self {
            Taper::Linear => "linear",
            Taper::Cosine => "cosine",
        }
    }
}

impl std::str::FromStr for Taper {
    type Err = Error;

    fn from_str(s: &str) -> Result<Taper> {
        match s {
            "linear" => Ok(Taper::Linear),
            "cosine" => Ok(Taper::Cosine),
            _ => bail!("--taper={s} is not linear or cosine"),
        }
    }
}

/// The weight of a sample by its time against its trace's mute time:
/// zero before it (after it with `inner`) and one past it, a sample on
/// it kept, or with `tlen` > 0 a taper rising from zero on it to one
/// `tlen` past it.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Weight {
    pub tlen: f64,
    pub inner: bool,
    pub taper: Taper,
}

impl Weight {
    /// The weight of a sample at time `t` on a trace muted at `tmute`.
    pub fn at(&self, t: f64, tmute: f64) -> f64 {
        let s = if self.inner { tmute - t } else { t - tmute };
        if self.tlen > 0.0 {
            // below zero, then above one, as the C tool tests them: a nan
            // stays a nan
            let mut w = (s / self.tlen).clamp(0.0, 1.0);
            if self.taper == Taper::Cosine {
                w = 0.5 - 0.5 * (PI * w).cos();
            }
            w
        } else if s >= 0.0 {
            1.0
        } else {
            0.0
        }
    }
}

/// The mute times of the line t0 + slope |x - x0| at the offsets `x`.
pub fn line(t0: f64, slope: f64, x0: f64, x: &[f64]) -> Vec<f64> {
    x.iter().map(|&x| t0 + slope * (x - x0).abs()).collect()
}

/// A mute laid on gathers of `n2` traces of `n1` samples, time o1 + i
/// d1: `times` holds a mute time for each trace of one gather (n2 of
/// them, used again for every gather) or for each trace of the input.
#[derive(Debug, Clone, PartialEq)]
pub struct Mutter {
    pub n1: usize,
    pub o1: f64,
    pub d1: f64,
    pub n2: usize,
    pub times: Vec<f64>,
    pub w: Weight,
}

impl Mutter {
    /// The mute on whole traces in place, the first of them trace
    /// `first` of the input. Each sample is scaled by its weight in
    /// double and rounded once to its type.
    pub fn apply<T: Real>(&self, v: &mut [T], first: usize) {
        for (k, tr) in v.chunks_exact_mut(self.n1).enumerate() {
            let g = first + k;
            let tmute = if self.times.len() == self.n2 {
                self.times[g % self.n2]
            } else {
                self.times[g]
            };
            for (i, s) in tr.iter_mut().enumerate() {
                let t = self.o1 + i as f64 * self.d1;
                *s = T::of_f64(s.as_() * self.w.at(t, tmute));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SHARP: Weight = Weight {
        tlen: 0.0,
        inner: false,
        taper: Taper::Linear,
    };

    #[test]
    fn a_sharp_mute_keeps_the_sample_on_the_line() {
        assert_eq!(SHARP.at(1.0, 1.0), 1.0);
        assert_eq!(SHARP.at(0.5, 1.0), 0.0);
        let inner = Weight {
            inner: true,
            ..SHARP
        };
        assert_eq!((inner.at(1.0, 1.0), inner.at(1.5, 1.0)), (1.0, 0.0));
    }

    #[test]
    fn the_tapers_rise_from_the_line_to_one_tlen_past_it() {
        let lin = Weight { tlen: 2.0, ..SHARP };
        assert_eq!(
            [0.0, 1.0, 2.0, 3.0, 4.0].map(|t| lin.at(t, 1.0)),
            [0.0, 0.0, 0.5, 1.0, 1.0]
        );
        let cos = Weight {
            taper: Taper::Cosine,
            ..lin
        };
        assert_eq!(
            [1.0, 2.0, 3.0].map(|t| cos.at(t, 1.0)),
            [0.0, 0.5 - 0.5 * (PI * 0.5).cos(), 1.0]
        );
    }

    #[test]
    fn the_line_on_a_gather_of_ones_and_times_per_gather() {
        let m = Mutter {
            n1: 4,
            o1: 0.0,
            d1: 1.0,
            n2: 3,
            times: line(0.0, 1.0, 0.0, &[0.0, 1.0, 2.0]),
            w: SHARP,
        };
        let mut v = vec![1.0f32; 24];
        m.apply(&mut v, 0);
        let one: Vec<f32> = vec![1., 1., 1., 1., 0., 1., 1., 1., 0., 0., 1., 1.];
        assert_eq!(&v[..12], &one[..]);
        assert_eq!(&v[12..], &one[..]);
        // a block that starts on the gather's second trace
        let mut w = vec![1.0f64; 8];
        m.apply(&mut w, 4);
        assert_eq!(w, [0., 1., 1., 1., 0., 0., 1., 1.]);
    }

    #[test]
    fn a_time_for_every_trace_of_the_input() {
        let m = Mutter {
            n1: 2,
            o1: 0.0,
            d1: 1.0,
            n2: 1,
            times: vec![0.0, 1.0, 2.0],
            w: SHARP,
        };
        let mut v = vec![3.0f32; 6];
        m.apply(&mut v, 0);
        assert_eq!(v, [3., 3., 0., 3., 0., 0.]);
    }

    #[test]
    fn a_float_sample_is_scaled_in_double_and_rounded_once() {
        let m = Mutter {
            n1: 3,
            o1: 0.0,
            d1: 1.0,
            n2: 1,
            times: vec![0.0],
            w: Weight { tlen: 3.0, ..SHARP },
        };
        let mut v = [0.1f32; 3];
        m.apply(&mut v, 0);
        assert_eq!(v[1], (0.1f32 as f64 * (1.0 / 3.0)) as f32);
    }
}
