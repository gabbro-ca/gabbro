// attr: statistics over the values of a cube, in one pass.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/attr/main.c; the running variance after
// Welford (1962).

use crate::kernels::disfil::{fmt_double, fmt_float, Sample};
use crate::{bail, Error, Result};

/// The statistics one value at a time: of the value, or for complex
/// data of its amplitude, with the extremes of the real and imaginary
/// parts apart.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Stats {
    pub n: u64,
    pub nonzero: u64,
    sum: f64,
    sumsq: f64,
    mean: f64,
    m2: f64,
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
        self.m2 += dx * (v - self.mean);
    }

    pub fn scalar(&mut self, v: f64) {
        if self.n == 0 || v < self.vmin {
            (self.vmin, self.imin) = (v, self.n);
        }
        if self.n == 0 || v > self.vmax {
            (self.vmax, self.imax) = (v, self.n);
        }
        self.sum += v;
        self.sumsq += v * v;
        self.moments(v);
        if v != 0.0 {
            self.nonzero += 1;
        }
        self.n += 1;
    }

    pub fn complex(&mut self, re: f64, im: f64) {
        let amp = (re * re + im * im).sqrt();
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
        self.sumsq += amp * amp;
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
        (self.sumsq / self.n as f64).sqrt()
    }

    pub fn mean(&self) -> f64 {
        self.sum / self.n as f64
    }

    pub fn norm(&self) -> f64 {
        self.sumsq.sqrt()
    }

    /// The sample variance, over n - 1.
    pub fn variance(&self) -> f64 {
        if self.n < 2 { 0.0 } else { self.m2 / (self.n - 1) as f64 }
    }

    pub fn stddev(&self) -> f64 {
        self.variance().sqrt()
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
    /// or an infinity, which json has no number for, is `null`.
    pub fn json(&self, schema: &str) -> String {
        let d = |v: f64| if v.is_finite() { fmt_double(v) } else { "null".to_string() };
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
    fn complex_extremes_go_by_part() {
        let mut s = Stats::new(true);
        s.complex(1.0, -2.0);
        s.complex(-3.0, 4.0);
        assert_eq!(s.max(), 1.0);
        assert!(s.json("gabbro.attr/1").contains("\"min_imag\":[1,-2]"));
    }

    #[test]
    fn a_nan_in_the_json_is_null() {
        let j = of(&[1.0, f32::NAN, f32::INFINITY]).json("gabbro.attr/1");
        assert!(!j.contains("nan") && !j.contains("inf"), "{j}");
        assert!(j.contains("\"max\":null"), "{j}");
    }
}
