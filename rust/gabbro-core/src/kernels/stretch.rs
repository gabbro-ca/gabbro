// stretch: resample axis 1 onto a stretched coordinate, s = t^p or log t,
// and back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/stretch/main.c.

use std::num::NonZeroUsize;
use std::str::FromStr;

use crate::axis::snap;
use crate::meta::{Meta, Value};
use crate::token;
use crate::{Error, Positive, Real, Result, bail};

const KEY_RULE: &str = "stretch_rule";
const KEY_POWER: &str = "stretch_power";
const KEY_N: &str = "stretch_n";
const KEY_O: &str = "stretch_o1";
const KEY_D: &str = "stretch_d1";
const KEY_LABEL: &str = "stretch_label1";
const KEY_UNIT: &str = "stretch_unit1";

/// The stretched coordinate: s = t^power or s = log t.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Rule {
    #[default]
    Pow,
    Log,
}

impl Rule {
    pub const NAMES: [&'static str; 2] = ["pow", "log"];

    fn name(self) -> &'static str {
        match self {
            Rule::Pow => "pow",
            Rule::Log => "log",
        }
    }
}

impl FromStr for Rule {
    type Err = Error;

    fn from_str(s: &str) -> Result<Rule> {
        match s {
            "pow" => Ok(Rule::Pow),
            "log" => Ok(Rule::Log),
            _ => Err(Error::new(format!("--rule={s} is not pow or log"))),
        }
    }
}

/// The map from t to s and back, under a rule and a power.
#[derive(Debug, Clone, Copy)]
struct Map {
    log: bool,
    power: f64,
}

impl Map {
    fn fwd(self, t: f64) -> f64 {
        if self.log { t.ln() } else { t.powf(self.power) }
    }

    fn inv(self, s: f64) -> f64 {
        if self.log {
            s.exp()
        } else {
            s.powf(1.0 / self.power)
        }
    }
}

/// What `gb stretch` was asked: the rule and power (None where not
/// given), the output count `n1`, and the direction.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct StretchArgs {
    pub rule: Option<Rule>,
    pub power: Option<Positive>,
    pub n1: Option<NonZeroUsize>,
    pub inverse: bool,
}

/// The resampling of every trace: `nin` samples in, and for each output
/// sample the fractional input index it is read at.
#[derive(Debug, Clone, PartialEq)]
pub struct Stretch {
    nin: usize,
    at: Vec<f64>,
}

impl StretchArgs {
    fn power(&self) -> f64 {
        self.power.map_or(2.0, Positive::get)
    }

    /// The refusal that needs no input: a power under the log rule (one
    /// is positive by its type).
    pub fn validate(&self) -> Result<()> {
        if self.rule == Some(Rule::Log) && self.power.is_some() {
            bail!("--power means nothing under --rule=log");
        }
        Ok(())
    }

    /// The output's header and the resampling for an input of header `m`
    /// (float or double, its type already checked), every refusal made.
    /// A one-sample trace lies at one point, so it maps to one sample,
    /// itself, at the mapped point, and the interval is the mapped width
    /// of its own step d1 (the C tool refused it); more samples than one
    /// over that point have no interval and are refused, as is one sample
    /// for a longer trace, which cannot hold both ends of the axis.
    pub fn plan(&self, m: &Meta) -> Result<(Meta, Stretch)> {
        let Some(ax1) = m.axes.first().filter(|a| a.n > 0) else {
            bail!("axis 1 is empty, so there is no trace to stretch")
        };
        let d = ax1.interval(1)?.get();
        if !ax1.o.is_finite() {
            bail!("o1={} is not finite", token::double(ax1.o));
        }
        let (nin, o) = (ax1.n, ax1.o);
        let mut out = m.clone();
        let (nout, at) = if !self.inverse {
            let rule = self.rule.unwrap_or_default();
            let map = Map {
                log: rule == Rule::Log,
                power: self.power(),
            };
            let t0 = o;
            let t1 = o + (nin - 1) as f64 * d;
            if map.log && (t0.is_nan() || t0 <= 0.0) {
                bail!("--rule=log needs an axis that starts after t=0");
            }
            if !map.log && (t0.is_nan() || t0 < 0.0) {
                bail!("--rule=pow needs an axis that starts at or after t=0");
            }
            let nout = self.n1.map_or(nin, NonZeroUsize::get);
            if nin == 1 && nout > 1 {
                bail!(
                    "a one-sample trace lies at the one point t={}, and --n1={nout} samples over one point have no \
                     interval; leave --n1 out, or give 1",
                    token::double(t0)
                );
            }
            let s0 = snap(map.fwd(t0));
            let s1 = map.fwd(t1);
            if nout == 1 && nin > 1 {
                bail!(
                    "--n1=1 is one sample, and the stretched axis runs from s={} to s={}, two ends one sample \
                     cannot hold; give 2 or more",
                    token::double(s0),
                    token::double(s1)
                );
            }
            // a one-sample trace takes the mapped width of its own step
            let ds = if nin == 1 {
                snap(map.fwd(t0 + d) - map.fwd(t0))
            } else {
                snap((s1 - s0) / (nout - 1) as f64)
            };
            if !s0.is_finite() || !s1.is_finite() || !ds.is_finite() {
                bail!(
                    "--power={} maps the axis past the largest double; the stretched interval is not finite",
                    token::double(map.power)
                );
            }
            if nin == 1 && ds <= 0.0 {
                bail!(
                    "d1={} at t={} maps to no width under the stretch, so the one sample has no interval",
                    token::double(d),
                    token::double(t0)
                );
            }
            let at = (0..nout)
                .map(|j| (map.inv(s0 + j as f64 * ds) - o) / d)
                .collect();
            let t = ax1.label.as_deref().unwrap_or("t");
            let label = if map.log {
                format!("log({t})")
            } else {
                format!("{t}^{}", token::double(map.power))
            };
            out.axes[0].n = nout;
            out.axes[0].o = s0;
            out.axes[0].d = ds;
            out.axes[0].label = Some(label);
            out.axes[0].unit = None;
            out.set(KEY_RULE, rule.name())?;
            if !map.log {
                out.set(KEY_POWER, map.power)?;
            }
            out.set(KEY_N, nin as i64)?;
            out.set(KEY_O, o)?;
            out.set(KEY_D, d)?;
            if let Some(l) = &ax1.label {
                out.set(KEY_LABEL, l.as_str())?;
            }
            if let Some(u) = &ax1.unit {
                out.set(KEY_UNIT, u.as_str())?;
            }
            (nout, at)
        } else {
            // the recorded rule wins; what is given may repeat it but must
            // not contradict it (a rule the forward never writes reads as pow)
            let mut log = self.rule == Some(Rule::Log);
            if let Some(v) = m.get(KEY_RULE) {
                let rec = v.to_string().parse::<Rule>().ok();
                if self.rule.is_some() && rec != self.rule {
                    bail!("--rule contradicts the stretch_rule the forward recorded");
                }
                log = rec == Some(Rule::Log);
            }
            let mut power = self.power();
            if let Some(p) = m.get(KEY_POWER).and_then(Value::as_f64) {
                if self.power.is_some() && p != power {
                    bail!("--power contradicts the stretch_power the forward recorded");
                }
                let Some(p) = Positive::new(p) else {
                    bail!("the recorded stretch_power is not a positive finite number")
                };
                power = p.get();
            }
            let rec_n = m.get(KEY_N).and_then(Value::as_int);
            // a recorded count and --n1 compare as numbers, so a recorded 0
            // or a negative one is refused below
            let nout = match (rec_n.map(i128::from), self.n1.map(|n| n.get() as i128)) {
                (Some(r), Some(n)) if n != r => {
                    bail!("--n1 contradicts the stretch_n the forward recorded")
                }
                (Some(r), _) => r,
                (None, Some(n)) => n,
                (None, None) => bail!(
                    "--inv on a file with no stretch_ keys needs --n1 to say the count to restore"
                ),
            };
            if nout < 1 {
                bail!("the recorded count leaves nothing to sample");
            }
            if nin == 1 && nout > 1 {
                bail!(
                    "a one-sample trace lies at the one point s={}, and {nout} samples to restore over one point have \
                     no interval; it restores to one (--n1=1)",
                    token::double(o)
                );
            }
            let nout = nout as usize;
            let map = Map { log, power };
            // the grid to restore: as typed when recorded, else derived from
            // the mapped ends of the stretched axis and snapped (a one-sample
            // trace's from the mapped width of its own step)
            let (t0, td) = match m.get(KEY_O).and_then(Value::as_f64) {
                Some(t0) => match m.get(KEY_D).and_then(Value::as_f64) {
                    Some(td) => (t0, td),
                    None => bail!("the header records stretch_o1 without stretch_d1"),
                },
                None if nin == 1 => (snap(map.inv(o)), snap(map.inv(o + d) - map.inv(o))),
                None => {
                    let s1 = o + (nin - 1) as f64 * d;
                    let t0 = snap(map.inv(o));
                    if nout == 1 {
                        bail!(
                            "--n1=1 is one sample, and the axis to restore runs from t={} to t={}, two ends one \
                             sample cannot hold; give 2 or more",
                            token::double(t0),
                            token::double(map.inv(s1))
                        );
                    }
                    (t0, snap((map.inv(s1) - t0) / (nout - 1) as f64))
                }
            };
            if !t0.is_finite() || !(td.is_finite() && td > 0.0) {
                bail!("the grid to restore has no finite origin and positive finite interval");
            }
            let at = (0..nout)
                .map(|j| (map.fwd(t0 + j as f64 * td) - o) / d)
                .collect();
            let label = m.get(KEY_LABEL).map(Value::to_string);
            let unit = m.get(KEY_UNIT).map(Value::to_string);
            out.remove_prefix("stretch_");
            out.axes[0].n = nout;
            out.axes[0].o = t0;
            out.axes[0].d = td;
            out.axes[0].label = label;
            out.axes[0].unit = unit;
            (nout, at)
        };
        debug_assert_eq!(nout, out.axes[0].n);
        Ok((out, Stretch { nin, at }))
    }
}

impl Stretch {
    /// Samples a trace has on the way in.
    pub fn nin(&self) -> usize {
        self.nin
    }

    /// Samples a trace has on the way out.
    pub fn nout(&self) -> usize {
        self.at.len()
    }

    /// Every trace of `v` resampled into `out` by linear interpolation at
    /// its fractional indices, clamped to the trace, in double; a float
    /// sample takes the result narrowed once. A one-sample trace is its
    /// own value.
    ///
    /// # Panics
    ///
    /// If `v` holds a partial trace, or `out` is not a trace out for each in.
    pub fn apply<T: Real>(&self, v: &[T], out: &mut [T]) {
        let n = self.nin;
        assert!(v.len().is_multiple_of(n), "a partial trace");
        assert_eq!(
            out.len(),
            v.len() / n * self.at.len(),
            "an output of another count of traces"
        );
        for (src, dst) in v.chunks_exact(n).zip(out.chunks_exact_mut(self.at.len())) {
            if n == 1 {
                dst.fill(src[0]);
                continue;
            }
            for (o, &p) in dst.iter_mut().zip(&self.at) {
                // as C clamps: a NaN index stays NaN, and reads as 0
                let p = if p < 0.0 { 0.0 } else { p };
                let p = if p > (n - 1) as f64 {
                    (n - 1) as f64
                } else {
                    p
                };
                let k = (p as usize).min(n - 2);
                let f = p - k as f64;
                let (a, b): (f64, f64) = (src[k].as_(), src[k + 1].as_());
                *o = T::of_f64((1.0 - f) * a + f * b);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Axis;
    use crate::positive::pos;

    fn ramp_meta(n: usize, d: f64, o: f64) -> Meta {
        let mut a = Axis::new(n, d, o);
        a.label = Some("Time".into());
        a.unit = Some("s".into());
        Meta {
            axes: vec![a, Axis::new(2, 1.0, 0.0)],
            ..Meta::default()
        }
    }

    #[test]
    fn the_ramp_t_on_t_1_to_4_under_t_squared() {
        let (m, s) = StretchArgs::default()
            .plan(&ramp_meta(4, 1.0, 1.0))
            .unwrap();
        let ax = &m.axes[0];
        assert_eq!(
            (ax.n, ax.o, ax.d, ax.label.as_deref(), ax.unit.as_deref()),
            (4, 1.0, 5.0, Some("Time^2"), None)
        );
        let x = [1.0f32, 2.0, 3.0, 4.0, 1.0, 2.0, 3.0, 4.0];
        let mut out = [0.0f32; 8];
        s.apply(&x, &mut out);
        assert_eq!(
            out[..4],
            [1.0, 6.0f64.sqrt() as f32, 11.0f64.sqrt() as f32, 4.0]
        );
        assert_eq!(m.get(KEY_RULE), Some(&Value::from("pow")));
        assert_eq!(m.get(KEY_N), Some(&Value::Int(4)));
    }

    #[test]
    fn the_inverse_restores_the_axis_as_recorded() {
        let (mid, _) = StretchArgs {
            rule: Some(Rule::Log),
            ..Default::default()
        }
        .plan(&ramp_meta(48, 0.004, 0.1))
        .unwrap();
        let (back, s) = StretchArgs {
            inverse: true,
            ..Default::default()
        }
        .plan(&mid)
        .unwrap();
        let ax = &back.axes[0];
        assert_eq!(
            (ax.n, ax.o, ax.d, ax.label.as_deref(), ax.unit.as_deref()),
            (48, 0.1, 0.004, Some("Time"), Some("s"))
        );
        assert!(back.keys.iter().all(|kv| !kv.key.starts_with("stretch_")));
        assert_eq!(s.nout(), 48);
        let e = |a: StretchArgs| a.plan(&mid).unwrap_err().message().to_string();
        assert_eq!(
            e(StretchArgs {
                inverse: true,
                rule: Some(Rule::Pow),
                ..Default::default()
            }),
            "--rule contradicts the stretch_rule the forward recorded"
        );
        assert_eq!(
            e(StretchArgs {
                inverse: true,
                n1: NonZeroUsize::new(7),
                ..Default::default()
            }),
            "--n1 contradicts the stretch_n the forward recorded"
        );
    }

    #[test]
    fn a_header_interval_not_finite_and_above_zero_is_refused_naming_the_axis_and_the_value() {
        let rules = [
            StretchArgs::default(),
            StretchArgs {
                rule: Some(Rule::Log),
                ..Default::default()
            },
            StretchArgs {
                inverse: true,
                n1: NonZeroUsize::new(4),
                ..Default::default()
            },
        ];
        for (d, said) in [
            (0.0, "0"),
            (-0.004, "-0.004"),
            (f64::NAN, "nan"),
            (f64::INFINITY, "inf"),
            (f64::NEG_INFINITY, "-inf"),
        ] {
            for a in &rules {
                let e = a.plan(&ramp_meta(4, d, 1.0)).unwrap_err();
                assert_eq!(
                    e.message(),
                    format!(
                        "axis 1 has no finite, positive sampling interval (d1={said}); put d1= first"
                    ),
                    "{a:?}"
                );
            }
        }
    }

    #[test]
    fn refusals() {
        let e = |a: StretchArgs| a.validate().unwrap_err().message().to_string();
        assert_eq!(
            e(StretchArgs {
                rule: Some(Rule::Log),
                power: Some(pos(2.0)),
                ..Default::default()
            }),
            "--power means nothing under --rule=log"
        );
        let p = |a: StretchArgs, m: &Meta| a.plan(m).unwrap_err().message().to_string();
        assert_eq!(
            p(
                StretchArgs {
                    rule: Some(Rule::Log),
                    ..Default::default()
                },
                &ramp_meta(4, 1.0, 0.0)
            ),
            "--rule=log needs an axis that starts after t=0"
        );
        assert_eq!(
            p(
                StretchArgs {
                    inverse: true,
                    ..Default::default()
                },
                &ramp_meta(4, 1.0, 0.0)
            ),
            "--inv on a file with no stretch_ keys needs --n1 to say the count to restore"
        );
        assert_eq!(
            p(StretchArgs::default(), &ramp_meta(0, 1.0, 0.0)),
            "axis 1 is empty, so there is no trace to stretch"
        );
        assert_eq!(
            p(
                StretchArgs {
                    n1: NonZeroUsize::new(1),
                    ..Default::default()
                },
                &ramp_meta(4, 1.0, 1.0)
            ),
            "--n1=1 is one sample, and the stretched axis runs from s=1 to s=16, two ends one sample cannot hold; give 2 or more"
        );
        assert_eq!(
            p(
                StretchArgs {
                    inverse: true,
                    n1: NonZeroUsize::new(1),
                    ..Default::default()
                },
                &ramp_meta(4, 1.0, 1.0)
            ),
            "--n1=1 is one sample, and the axis to restore runs from t=1 to t=2, two ends one sample cannot hold; give 2 or more"
        );
    }

    #[test]
    fn a_one_sample_trace_is_itself_at_the_mapped_point() {
        // t=0.1 under t^2 is s=0.01, and its step 0.004 maps to 0.104^2 - 0.1^2
        let one = ramp_meta(1, 0.004, 0.1);
        let (m, s) = StretchArgs::default().plan(&one).unwrap();
        let ax = &m.axes[0];
        let width = snap((0.1f64 + 0.004).powf(2.0) - 0.1f64.powf(2.0));
        assert_eq!(
            (ax.n, ax.o, ax.d, ax.label.as_deref()),
            (1, 0.01, width, Some("Time^2"))
        );
        assert!((width - 0.000816).abs() < 1e-15, "{width}");
        let mut out = [0.0f32; 2];
        s.apply(&[-3.5f32, 8.0], &mut out);
        assert_eq!(out, [-3.5, 8.0]);
        // under log the point is ln 0.1, the width ln(0.104/0.1)
        let (m, _) = StretchArgs {
            rule: Some(Rule::Log),
            ..Default::default()
        }
        .plan(&one)
        .unwrap();
        assert_eq!(
            (m.axes[0].n, m.axes[0].o, m.axes[0].d),
            (
                1,
                snap(0.1f64.ln()),
                snap((0.1f64 + 0.004).ln() - 0.1f64.ln())
            )
        );
        // and back to the axis as typed, the sample unchanged
        let (back, s) = StretchArgs {
            inverse: true,
            ..Default::default()
        }
        .plan(&m)
        .unwrap();
        let ax = &back.axes[0];
        assert_eq!(
            (ax.n, ax.o, ax.d, ax.label.as_deref(), ax.unit.as_deref()),
            (1, 0.1, 0.004, Some("Time"), Some("s"))
        );
        let mut out = [0.0f64; 2];
        s.apply(&[6.25f64, -1.0], &mut out);
        assert_eq!(out, [6.25, -1.0]);
        // with no stretch_ keys --n1=1 restores the mapped width of the step
        let (back, _) = StretchArgs {
            inverse: true,
            n1: NonZeroUsize::new(1),
            ..Default::default()
        }
        .plan(&ramp_meta(1, 0.5, 4.0))
        .unwrap();
        assert_eq!(
            (back.axes[0].n, back.axes[0].o, back.axes[0].d),
            (1, 2.0, snap((4.0f64 + 0.5).powf(0.5) - 4.0f64.powf(0.5)))
        );
        // more samples than one over one point have no interval
        let e = |a: StretchArgs, m: &Meta| a.plan(m).unwrap_err().message().to_string();
        assert_eq!(
            e(
                StretchArgs {
                    n1: NonZeroUsize::new(3),
                    ..Default::default()
                },
                &one
            ),
            "a one-sample trace lies at the one point t=0.1, and --n1=3 samples over one point have no interval; leave --n1 out, or give 1"
        );
        assert_eq!(
            e(
                StretchArgs {
                    inverse: true,
                    n1: NonZeroUsize::new(3),
                    ..Default::default()
                },
                &ramp_meta(1, 0.5, 4.0)
            ),
            "a one-sample trace lies at the one point s=4, and 3 samples to restore over one point have no interval; it restores to one (--n1=1)"
        );
    }
}
