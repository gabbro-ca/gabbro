// wavelet: one trace holding a Ricker or an Ormsby wavelet.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/wavelet/main.c; the Ricker wavelet after
// Ricker (1953), the Ormsby trapezoid after Ryan (1994).

use std::f64::consts::PI;
use std::num::NonZeroUsize;
use std::str::FromStr;

use crate::axis::Axis;
use crate::kernels::spike::list;
use crate::meta::Meta;
use crate::token;
use crate::{Error, Result, bail};

/// The wavelet `--type` names.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Kind {
    #[default]
    Ricker,
    Ormsby,
}

impl Kind {
    pub const NAMES: [&'static str; 2] = ["ricker", "ormsby"];
}

impl FromStr for Kind {
    type Err = Error;

    fn from_str(s: &str) -> Result<Kind> {
        match s {
            "ricker" => Ok(Kind::Ricker),
            "ormsby" => Ok(Kind::Ormsby),
            _ => bail!("--type={s} is not ricker or ormsby"),
        }
    }
}

/// What `gb wavelet` is asked for, as given: None where not given.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Wavelet {
    /// [`Kind::Ricker`] unless given.
    pub kind: Option<Kind>,
    pub n1: Option<NonZeroUsize>,
    pub d1: Option<f64>,
    pub o1: Option<f64>,
    pub t0: Option<f64>,
    pub mag: Option<f64>,
    /// The Ricker peak frequency.
    pub freq: Option<f64>,
    /// The Ormsby corners, comma-separated.
    pub f: Option<String>,
}

/// The shape of the wavelet, checked against the trace's Nyquist.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Shape {
    Ricker(f64),
    Ormsby([f64; 4]),
}

/// A wavelet ready to sample.
#[derive(Debug, Clone, PartialEq)]
pub struct WaveletPlan {
    pub n1: usize,
    pub d1: f64,
    pub o1: f64,
    pub t0: f64,
    pub mag: f64,
    pub shape: Shape,
}

/// (sin x / x)^2, 1 at 0.
fn sinc2(x: f64) -> f64 {
    if x == 0.0 {
        return 1.0;
    }
    let s = x.sin() / x;
    s * s
}

/// The Ormsby trapezoid of corners `f` at `t`, before scaling.
fn ormsby(f: &[f64; 4], t: f64) -> f64 {
    let pt = PI * t;
    (PI * f[3] * f[3] / (f[3] - f[2])) * sinc2(pt * f[3])
        - (PI * f[2] * f[2] / (f[3] - f[2])) * sinc2(pt * f[2])
        - (PI * f[1] * f[1] / (f[1] - f[0])) * sinc2(pt * f[1])
        + (PI * f[0] * f[0] / (f[1] - f[0])) * sinc2(pt * f[0])
}

impl Wavelet {
    /// The wavelet, every option checked: a count given and a positive interval,
    /// the options of the one type given, and its frequencies below the
    /// Nyquist 1/(2 d1), the Ormsby corners strictly ascending from zero
    /// or more. The peak is at the middle of the trace unless --t0 says.
    pub fn plan(&self) -> Result<WaveletPlan> {
        let kind = self.kind.unwrap_or_default();
        let Some(n1) = self.n1.map(NonZeroUsize::get) else {
            bail!("no --n1 says how many samples")
        };
        let d1 = self.d1.unwrap_or(0.004);
        if !(d1.is_finite() && d1 > 0.0) {
            bail!(
                "--d1={} is not a finite, positive interval",
                token::double(d1)
            );
        }
        let o1 = self.o1.unwrap_or(0.0);
        let t0 = self.t0.unwrap_or(o1 + 0.5 * (n1 - 1) as f64 * d1);
        let nyq = 1.0 / (2.0 * d1);
        let shape = if kind == Kind::Ricker {
            if self.f.is_some() {
                bail!("--f is ormsby's; ricker takes --freq");
            }
            let freq = self.freq.unwrap_or(25.0);
            if !(freq.is_finite() && freq > 0.0) {
                bail!("--freq={} is not a frequency", token::double(freq));
            }
            if freq >= nyq {
                bail!(
                    "--freq={} is at or past the Nyquist 1/(2 d1) = {}",
                    token::double(freq),
                    token::double(nyq)
                );
            }
            Shape::Ricker(freq)
        } else {
            if self.freq.is_some() {
                bail!("--freq is ricker's; ormsby takes --f=f1,f2,f3,f4");
            }
            let Some(f) = &self.f else {
                bail!("--type=ormsby needs its corners, --f=f1,f2,f3,f4")
            };
            let f = list("--f", f, 4)?;
            let f = [f[0], f[1], f[2], f[3]];
            if f[0] < 0.0 || f[0] >= f[1] || f[1] >= f[2] || f[2] >= f[3] {
                bail!("--f must ascend strictly from zero or more");
            }
            if f[3] >= nyq {
                bail!(
                    "--f has f4={}, at or past the Nyquist 1/(2 d1) = {}",
                    token::double(f[3]),
                    token::double(nyq)
                );
            }
            Shape::Ormsby(f)
        };
        Ok(WaveletPlan {
            n1,
            d1,
            o1,
            t0,
            mag: self.mag.unwrap_or(1.0),
            shape,
        })
    }
}

impl WaveletPlan {
    /// The trace's header: one time axis.
    pub fn meta(&self) -> Meta {
        let mut a = Axis::new(self.n1, self.d1, self.o1);
        a.label = Some("Time".into());
        a.unit = Some("s".into());
        Meta {
            axes: vec![a],
            ..Meta::default()
        }
    }

    /// The samples, each computed in double and rounded once to float.
    pub fn samples(&self) -> Vec<f32> {
        let t = |i: usize| self.o1 + i as f64 * self.d1 - self.t0;
        match self.shape {
            Shape::Ricker(freq) => (0..self.n1)
                .map(|i| {
                    let u = PI * freq * t(i);
                    let q = u * u;
                    (self.mag * (1.0 - 2.0 * q) * (-q).exp()) as f32
                })
                .collect(),
            Shape::Ormsby(f) => {
                let peak = ormsby(&f, 0.0);
                (0..self.n1)
                    .map(|i| (self.mag * ormsby(&f, t(i)) / peak) as f32)
                    .collect()
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_peak_is_mag_at_t0() {
        let w = Wavelet {
            n1: NonZeroUsize::new(3),
            d1: Some(1.0),
            freq: Some(0.1),
            mag: Some(2.0),
            ..Wavelet::default()
        };
        let s = w.plan().unwrap().samples();
        assert_eq!(s[1], 2.0);
        assert_eq!(s[0], s[2]);
        let w = Wavelet {
            kind: Some(Kind::Ormsby),
            n1: NonZeroUsize::new(5),
            f: Some("5,10,40,50".into()),
            ..Wavelet::default()
        };
        assert_eq!(w.plan().unwrap().samples()[2], 1.0);
    }

    #[test]
    fn what_does_not_fit_the_trace_is_refused() {
        let plan = |w: Wavelet| {
            w.plan()
                .err()
                .map(|e| e.message().to_string())
                .unwrap_or_default()
        };
        let w = Wavelet {
            n1: NonZeroUsize::new(101),
            ..Wavelet::default()
        };
        assert_eq!(
            plan(Wavelet {
                freq: Some(200.0),
                ..w.clone()
            }),
            "--freq=200 is at or past the Nyquist 1/(2 d1) = 125"
        );
        assert!(
            plan(Wavelet {
                kind: Some(Kind::Ormsby),
                f: Some("5,4,40,50".into()),
                ..w.clone()
            })
            .contains("ascend")
        );
        assert!(
            plan(Wavelet {
                kind: Some(Kind::Ormsby),
                ..w.clone()
            })
            .contains("needs its corners")
        );
        assert!(
            plan(Wavelet {
                f: Some("1,2,3,4".into()),
                ..w.clone()
            })
            .contains("ormsby's")
        );
        assert!(plan(Wavelet::default()).contains("--n1"));
    }
}
