// attr: statistics over the values of a cube, in one pass.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/attr/main.c; the running variance after
// Welford (1962), and its sums of squares kept in three parts by size
// after Blue (1978), with the thresholds of Anderson (2017), where C's
// overflow past 1e154 and underflow below 1e-154.

use crate::kernels::disfil::{fmt_double, fmt_float, Sample};
use crate::{bail, Error, Result};

/// 2^-511 and 2^486: the square of a term below the first is subnormal
/// or zero, and squares of terms past the second can overflow once added.
const TSML: f64 = f64::from_bits((1023 - 511) << 52);
const TBIG: f64 = f64::from_bits((1023 + 486) << 52);
/// 2^537 and 2^-538, what a term below TSML and one past TBIG are
/// multiplied by before they are squared.
const SSML: f64 = f64::from_bits((1023 + 537) << 52);
const SBIG: f64 = f64::from_bits((1023 - 538) << 52);

/// A sum of squares (or of products a b of terms of one size) that
/// neither overflows nor underflows on its way: a term past 2^486 is
/// scaled down and one below 2^-511 up before it is squared, each into
/// its own sum, and the middle ones go in as they are, so a sum of
/// middle terms alone is the plain one to the bit.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
struct Squares {
    sml: f64,
    med: f64,
    big: f64,
}

impl Squares {
    /// Add `a b`, `b` no larger than `a` in size (a square, or Welford's
    /// two deviations).
    fn add(&mut self, a: f64, b: f64) {
        let m = a.abs();
        if m > TBIG {
            self.big += (a * SBIG) * (b * SBIG);
        } else if m < TSML {
            self.sml += (a * SSML) * (b * SSML);
        } else {
            self.med += a * b;
        }
    }

    /// The sum as `(c, s)`, the sum being c^2 s, with s of a size that
    /// neither overflows nor underflows wherever the sum's root does not.
    /// The small sum is lost below the rounding of a big one; against a
    /// middle one the two roots add as hi^2 (1 + (lo/hi)^2). A nan in
    /// any part (Welford's inf - inf) makes the sum nan.
    fn parts(&self) -> (f64, f64) {
        let med = self.med > 0.0 || self.med.is_nan();
        if self.big.is_nan() || self.sml.is_nan() {
            (1.0, f64::NAN)
        } else if self.big > 0.0 {
            (1.0 / SBIG, if med { self.big + (self.med * SBIG) * SBIG } else { self.big })
        } else if self.sml > 0.0 && med {
            let (a, b) = (self.med.sqrt(), self.sml.sqrt() / SSML);
            let (lo, hi) = if a < b { (a, b) } else { (b, a) };
            (1.0, hi * hi * (1.0 + (lo / hi) * (lo / hi)))
        } else if self.sml > 0.0 {
            (1.0 / SSML, self.sml)
        } else {
            (1.0, self.med)
        }
    }

    /// sqrt(sum / k)
    fn root(&self, k: f64) -> f64 {
        let (c, s) = self.parts();
        c * (s / k).sqrt()
    }

    /// sum / k
    fn over(&self, k: f64) -> f64 {
        let (c, s) = self.parts();
        c * (c * (s / k))
    }
}

/// The statistics one value at a time: of the value, or for complex
/// data of its amplitude, with the extremes of the real and imaginary
/// parts apart.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Stats {
    pub n: u64,
    pub nonzero: u64,
    sum: f64,
    sumsq: Squares,
    mean: f64,
    m2: Squares,
    complex: bool,
    // scalar data: the extremes and where they are
    vmin: f64,
    vmax: f64,
    imin: u64,
    imax: u64,
    // complex data: the value at each extreme of each part, and where
    at_max_re: (f64, f64, u64),
    at_min_re: (f64, f64, u64),
    at_max_im: (f64, f64, u64),
    at_min_im: (f64, f64, u64),
}

/// The one statistic `--want` prints.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Want {
    Rms,
    Mean,
    Norm,
    Variance,
    Stddev,
    Min,
    Max,
    Nonzero,
    Total,
}

impl Want {
    /// The names `--want` takes, in the order the help lists them.
    pub const NAMES: [&'static str; 9] = ["rms", "mean", "norm", "variance", "stddev", "min", "max", "nonzero", "total"];
    const ALL: [Want; 9] = [
        Want::Rms,
        Want::Mean,
        Want::Norm,
        Want::Variance,
        Want::Stddev,
        Want::Min,
        Want::Max,
        Want::Nonzero,
        Want::Total,
    ];
}

impl std::str::FromStr for Want {
    type Err = Error;

    fn from_str(s: &str) -> Result<Want> {
        match Want::NAMES.iter().position(|&n| n == s) {
            Some(i) => Ok(Want::ALL[i]),
            None => bail!("--want={s} is not one of rms, mean, norm, variance, stddev, min, max, nonzero, or total"),
        }
    }
}

impl Stats {
    /// Statistics of `complex` data or not, before any value.
    pub fn new(complex: bool) -> Stats {
        Stats { complex, ..Stats::default() }
    }

    /// Welford's update of the running mean and of the squared
    /// deviations from it, before `n` counts the value.
    fn moments(&mut self, v: f64) {
        let dx = v - self.mean;
        self.mean += dx / (self.n + 1) as f64;
        self.m2.add(dx, v - self.mean);
    }

    pub fn scalar(&mut self, v: f64) {
        if self.n == 0 || v < self.vmin {
            (self.vmin, self.imin) = (v, self.n);
        }
        if self.n == 0 || v > self.vmax {
            (self.vmax, self.imax) = (v, self.n);
        }
        self.sum += v;
        self.sumsq.add(v, v);
        self.moments(v);
        if v != 0.0 {
            self.nonzero += 1;
        }
        self.n += 1;
    }

    pub fn complex(&mut self, re: f64, im: f64) {
        let amp = re.hypot(im);
        let first = self.n == 0;
        if first || re < self.at_min_re.0 {
            self.at_min_re = (re, im, self.n);
        }
        if first || re > self.at_max_re.0 {
            self.at_max_re = (re, im, self.n);
        }
        if first || im < self.at_min_im.1 {
            self.at_min_im = (re, im, self.n);
        }
        if first || im > self.at_max_im.1 {
            self.at_max_im = (re, im, self.n);
        }
        self.sum += amp;
        self.sumsq.add(amp, amp);
        self.moments(amp);
        if re != 0.0 || im != 0.0 {
            self.nonzero += 1;
        }
        self.n += 1;
    }

    /// One sample, as a double: a complex one by its parts.
    pub fn sample(&mut self, v: Sample) {
        match v {
            Sample::F32(x) => self.scalar(f64::from(x)),
            Sample::F64(x) => self.scalar(x),
            Sample::Int(x) => self.scalar(x as f64),
            Sample::C32(re, im) => self.complex(f64::from(re), f64::from(im)),
            Sample::C64(re, im) => self.complex(re, im),
        }
    }

    pub fn rms(&self) -> f64 {
        self.sumsq.root(self.n as f64)
    }

    pub fn mean(&self) -> f64 {
        self.sum / self.n as f64
    }

    pub fn norm(&self) -> f64 {
        self.sumsq.root(1.0)
    }

    /// The sample variance, over n - 1.
    pub fn variance(&self) -> f64 {
        if self.n < 2 { 0.0 } else { self.m2.over((self.n - 1) as f64) }
    }

    /// The root of the variance, taken from its scaled sum, so it holds
    /// where the variance itself would overflow or underflow.
    pub fn stddev(&self) -> f64 {
        if self.n < 2 { 0.0 } else { self.m2.root((self.n - 1) as f64) }
    }

    /// The largest value (for complex data, the value of largest real part).
    pub fn max(&self) -> f64 {
        if self.complex { self.at_max_re.0 } else { self.vmax }
    }

    pub fn min(&self) -> f64 {
        if self.complex { self.at_min_re.0 } else { self.vmin }
    }

    /// One statistic as `--want` prints it, bare.
    pub fn one(&self, want: Want) -> String {
        let f = |v: f64| fmt_float(v as f32);
        match want {
            Want::Rms => f(self.rms()),
            Want::Mean => f(self.mean()),
            Want::Norm => f(self.norm()),
            Want::Variance => f(self.variance()),
            Want::Stddev => f(self.stddev()),
            Want::Nonzero => self.nonzero.to_string(),
            Want::Total => self.n.to_string(),
            Want::Max => f(self.max()),
            Want::Min => f(self.min()),
        }
    }

    /// The text report: each statistic to the nine digits a float holds,
    /// an extreme with its place, axis 1 first and counted from 1, in a
    /// cube of `counts`.
    pub fn text(&self, counts: &[usize]) -> String {
        let f = |v: f64| fmt_float(v as f32);
        let at = |pos: u64| {
            let mut s = String::from(" at");
            let mut rest = pos;
            for &n in counts {
                let n = n.max(1) as u64;
                s.push_str(&format!(" {}", rest % n + 1));
                rest /= n;
            }
            s
        };
        let mut s = String::new();
        for (name, v) in [("rms", self.rms()), ("mean", self.mean()), ("2-norm", self.norm()), ("variance", self.variance()), ("std dev", self.stddev())] {
            s.push_str(&format!("{name:>9} = {}\n", f(v)));
        }
        if self.complex {
            for (name, (re, im, i)) in [("max real", self.at_max_re), ("max imag", self.at_max_im), ("min real", self.at_min_re), ("min imag", self.at_min_im)] {
                s.push_str(&format!("{name:>9} = ({},{}){}\n", f(re), f(im), at(i)));
            }
        } else {
            s.push_str(&format!("{:>9} = {}{}\n", "max", f(self.vmax), at(self.imax)));
            s.push_str(&format!("{:>9} = {}{}\n", "min", f(self.vmin), at(self.imin)));
        }
        s.push_str(&format!("{:>9} = {}\n{:>9} = {}\n", "nonzero", self.nonzero, "total", self.n));
        s
    }

    /// The json report, `schema` naming it, every number in full. A nan
    /// or an infinity, which json has no number for, is the string
    /// `"nan"`, `"inf"` or `"-inf"`, so a reader can still tell them apart.
    pub fn json(&self, schema: &str) -> String {
        let d = |v: f64| if v.is_finite() { fmt_double(v) } else { format!("\"{}\"", fmt_double(v)) };
        let mut s = format!("{{\"schema\":\"{schema}\"");
        for (name, v) in [("rms", self.rms()), ("mean", self.mean()), ("norm", self.norm()), ("variance", self.variance()), ("stddev", self.stddev())] {
            s.push_str(&format!(",\"{name}\":{}", d(v)));
        }
        if self.complex {
            for (name, (re, im, _)) in [("max_real", self.at_max_re), ("max_imag", self.at_max_im), ("min_real", self.at_min_re), ("min_imag", self.at_min_im)] {
                s.push_str(&format!(",\"{name}\":[{},{}]", d(re), d(im)));
            }
        } else {
            s.push_str(&format!(",\"max\":{},\"min\":{}", d(self.vmax), d(self.vmin)));
        }
        s.push_str(&format!(",\"nonzero\":{},\"total\":{}}}\n", self.nonzero, self.n));
        s
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn of(v: &[f32]) -> Stats {
        let mut s = Stats::new(false);
        v.iter().for_each(|&x| s.sample(Sample::F32(x)));
        s
    }

    #[test]
    fn a_spike_is_found_where_it_is() {
        let s = of(&[0.0, 0.0, 2.0, 0.0, 0.0, 0.0]);
        let t = s.text(&[6]);
        assert!(t.contains("      max = 2 at 3\n"), "{t}");
        assert!(t.contains("  nonzero = 1\n    total = 6\n"), "{t}");
        assert_eq!(of(&[0.0, 0.0, 1.0, 0.0, 0.0, 0.0]).one("rms".parse().unwrap()), "0.4082483");
        assert_eq!(s.one(Want::Nonzero), "1");
        assert!("nope".parse::<Want>().is_err());
    }

    #[test]
    fn the_variance_holds_when_the_mean_is_large() {
        let v: Vec<f32> = (0..4000).map(|i| 1.0e7 + (i % 4) as f32).collect();
        let s = of(&v);
        let mean = v.iter().map(|&x| f64::from(x)).sum::<f64>() / 4000.0;
        let want = v.iter().map(|&x| (f64::from(x) - mean).powi(2)).sum::<f64>() / 3999.0;
        assert!((s.variance() - want).abs() < 1e-9 * want, "{} vs {want}", s.variance());
    }

    #[test]
    fn squares_past_1e154_and_below_1e_minus_154_keep_their_size() {
        let close = |got: f64, want: f64| (got - want).abs() <= 4.0 * f64::EPSILON * want.abs();
        for k in [1e200, 1e-200, 1e300, 1e-300] {
            let mut s = Stats::new(false);
            s.scalar(3.0 * k);
            s.scalar(4.0 * k);
            // the variance (k^2 / 2) itself is out of a double's range here,
            // and its root is not
            assert!(close(s.norm(), 5.0 * k), "{k}: norm {}", s.norm());
            assert!(close(s.rms(), 12.5f64.sqrt() * k), "{k}: rms {}", s.rms());
            assert!(close(s.stddev(), 0.5f64.sqrt() * k), "{k}: stddev {}", s.stddev());
            let mut c = Stats::new(true);
            c.complex(3.0 * k, 4.0 * k);
            c.complex(-4.0 * k, 3.0 * k);
            assert!(close(c.rms(), 5.0 * k) && close(c.mean(), 5.0 * k), "{k}: complex {} {}", c.rms(), c.mean());
            assert_eq!(c.stddev(), 0.0, "{k}");
        }
        // the three sums together: the middle term against a big one and
        // against a small one
        let mut s = Stats::new(false);
        [1e200, 1.0, 1e-200].iter().for_each(|&v| s.scalar(v));
        assert!(close(s.norm(), 1e200), "{}", s.norm());
        let mut s = Stats::new(false);
        [3.0, 1e-200, 4.0].iter().for_each(|&v| s.scalar(v));
        assert_eq!(s.norm(), 5.0);
        // a middle sum alone is the plain one, to the bit
        let v: Vec<f64> = (0..50).map(|i| (i as f64 * 0.37).sin() * 1e3).collect();
        let mut s = Stats::new(false);
        v.iter().for_each(|&x| s.scalar(x));
        let plain = v.iter().fold(0.0, |a, &x| a + x * x);
        assert_eq!(s.norm().to_bits(), plain.sqrt().to_bits());
        // an infinity: the rms is inf, and the deviation (inf - inf) nan
        let mut s = Stats::new(false);
        [1.0, f64::INFINITY].iter().for_each(|&v| s.scalar(v));
        assert!(s.rms() == f64::INFINITY && s.stddev().is_nan() && s.variance().is_nan());
    }

    #[test]
    fn complex_extremes_go_by_part() {
        let mut s = Stats::new(true);
        s.complex(1.0, -2.0);
        s.complex(-3.0, 4.0);
        assert_eq!(s.max(), 1.0);
        assert!(s.json("gabbro.attr/1").contains("\"min_imag\":[1,-2]"));
    }

    #[test]
    fn a_nan_or_an_infinity_in_the_json_is_a_string() {
        let j = of(&[1.0, f32::NAN, f32::INFINITY, -2.0]).json("gabbro.attr/1");
        assert!(j.contains("\"max\":\"inf\"") && j.contains("\"rms\":\"nan\"") && j.contains("\"min\":-2"), "{j}");
    }
}
