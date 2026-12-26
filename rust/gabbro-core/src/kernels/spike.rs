// spike: a hypercube of spikes on a zero background.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/spike/main.c, with gbcli_list in
// src/cli/gbcli.c.

use crate::axis::Axis;
use crate::meta::{MAX_AXES, Meta};
use crate::token;
use crate::{Result, bail};

/// The `n` numbers of a comma-separated list, read as C's strtod reads
/// each: a list shorter than `n` repeats its last entry, a longer one
/// is refused, and so is one that is not numbers. `what` names the
/// option in the refusal.
pub fn list(what: &str, s: &str, n: usize) -> Result<Vec<f64>> {
    let mut out = Vec::with_capacity(n);
    for tok in s.split(',') {
        let v: f64 = match tok
            .trim_start_matches([' ', '\t', '\n', '\x0b', '\x0c', '\r'])
            .parse()
        {
            Ok(v) => v,
            Err(_) => bail!("{what}: cannot parse '{s}'"),
        };
        if out.len() == n {
            bail!(
                "{what} lists more than {n} entr{}",
                if n == 1 { "y" } else { "ies" }
            );
        }
        out.push(v);
    }
    while let Some(&last) = out.last().filter(|_| out.len() < n) {
        out.push(last);
    }
    Ok(out)
}

/// What `gb spike` is asked for, axis 1 first: each list is as long as
/// the highest axis it names, None where an axis is not given. The k
/// lists and `mag` are as given (comma-separated), read when planned.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct Spike {
    pub n: Vec<Option<i64>>,
    pub d: Vec<Option<f64>>,
    pub o: Vec<Option<f64>>,
    pub label: Vec<Option<String>>,
    pub unit: Vec<Option<String>>,
    pub k: Vec<Option<String>>,
    pub nsp: Option<usize>,
    pub mag: Option<String>,
}

/// A spike cube ready to generate: its header, and each spike's sample
/// on every axis (0 for the whole axis) and magnitude.
#[derive(Debug, Clone, PartialEq)]
pub struct SpikePlan {
    pub meta: Meta,
    k: Vec<Vec<usize>>,
    mag: Vec<f64>,
}

fn at<T: Clone>(v: &[Option<T>], ax: usize) -> Option<T> {
    v.get(ax - 1).cloned().flatten()
}

impl Spike {
    /// The cube, every option checked: the highest axis given an n is
    /// the last, an axis below it not given has one sample, and each k
    /// must name a sample of its axis or 0.
    pub fn plan(&self) -> Result<SpikePlan> {
        if at(&self.n, 1).is_none() {
            bail!("--n=1=N is required: how many samples axis 1 has");
        }
        if self.n.len() > MAX_AXES {
            bail!(
                "--n names axis {}, past the {MAX_AXES} axes a cube may have",
                self.n.len()
            );
        }
        let nd = (1..=self.n.len())
            .rev()
            .find(|&ax| at(&self.n, ax).is_some())
            .unwrap_or(1);
        for (key, len) in [
            ("d", self.d.len()),
            ("o", self.o.len()),
            ("label", self.label.len()),
            ("unit", self.unit.len()),
            ("k", self.k.len()),
        ] {
            if len > nd {
                bail!("--{key} names axis {len}, past the {nd} the --n give the cube");
            }
        }
        let mut n = Vec::with_capacity(nd);
        for ax in 1..=nd {
            let v = at(&self.n, ax).unwrap_or(1);
            if v < 1 {
                bail!("--n={ax}={v} must be positive");
            }
            n.push(v as usize);
        }
        if n.iter()
            .try_fold(1i64, |p, &v| p.checked_mul(v as i64))
            .is_none()
        {
            bail!("the product of the --n of axes 1..{nd} overflows int64");
        }
        let nsp = self.nsp.unwrap_or(1);
        let (mut k, mut mag) = (vec![Vec::new(); nd], Vec::new());
        if nsp > 0 {
            mag = list("--mag", self.mag.as_deref().unwrap_or("1"), nsp)?;
            for ax in 1..=nd {
                let given = at(&self.k, ax);
                for v in list(&format!("--k={ax}"), given.as_deref().unwrap_or("0"), nsp)? {
                    if v.fract() != 0.0 || !(0.0..=n[ax - 1] as f64).contains(&v) {
                        bail!(
                            "--k={ax}={} is outside 0..{}, the samples of axis {ax}",
                            token::double(v),
                            n[ax - 1]
                        );
                    }
                    k[ax - 1].push(v as usize);
                }
            }
        }
        let mut axes = Vec::with_capacity(nd);
        for (ax, &len) in (1..=nd).zip(&n) {
            let d = at(&self.d, ax).unwrap_or(if ax == 1 { 0.004 } else { 0.1 });
            // zero would give every sample one coordinate, and a negative
            // interval reverses the axis, which reverse does
            if !(d.is_finite() && d > 0.0) {
                bail!("--d={ax}={} must be finite and positive", token::double(d));
            }
            let mut a = Axis::new(len, d, at(&self.o, ax).unwrap_or(0.0));
            a.label = Some(
                at(&self.label, ax)
                    .unwrap_or_else(|| (if ax == 1 { "Time" } else { "Distance" }).into()),
            );
            a.unit = Some(
                at(&self.unit, ax).unwrap_or_else(|| (if ax == 1 { "s" } else { "km" }).into()),
            );
            axes.push(a);
        }
        Ok(SpikePlan {
            meta: Meta {
                axes,
                ..Meta::default()
            },
            k,
            mag,
        })
    }
}

impl SpikePlan {
    /// The number of traces (the product of axes 2 and up).
    pub fn traces(&self) -> usize {
        self.meta.counts().iter().skip(1).product()
    }

    /// Trace `t` (counting from 0, axis 2 fastest) into `out`, which holds
    /// axis 1: zeros, and each spike whose samples on axes 2 and up hit
    /// this trace added at its sample, or along the whole trace for k1 of 0.
    /// Coincident spikes add, in float, as the C tool adds them.
    pub fn trace(&self, t: usize, out: &mut [f32]) {
        let counts = self.meta.counts();
        let mut idx = vec![0usize; counts.len()];
        let mut rest = t;
        for (ax, &len) in counts.iter().enumerate().skip(1) {
            idx[ax] = rest % len + 1;
            rest /= len;
        }
        out.fill(0.0);
        for (s, &mag) in self.mag.iter().enumerate() {
            if (1..counts.len()).any(|ax| self.k[ax][s] != 0 && self.k[ax][s] != idx[ax]) {
                continue;
            }
            match self.k[0][s] {
                0 => out.iter_mut().for_each(|x| *x += mag as f32),
                k1 => out[k1 - 1] += mag as f32,
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_option_past_the_last_axis_is_refused() {
        let s = Spike {
            n: vec![Some(4)],
            label: vec![None, Some("x".into())],
            ..Spike::default()
        };
        let e = s.plan().unwrap_err().to_string();
        assert!(e.contains("--label names axis 2, past the 1"), "{e}");
    }

    #[test]
    fn coincident_spikes_add_and_a_zero_k_covers_its_axis() {
        let s = Spike {
            n: vec![Some(7), Some(5)],
            k: vec![Some("2,5,5".into()), Some("0,3,3".into())],
            nsp: Some(3),
            mag: Some("1.5,-2,0.25".into()),
            ..Spike::default()
        };
        let p = s.plan().unwrap();
        assert_eq!(p.traces(), 5);
        let mut tr = [0f32; 7];
        p.trace(2, &mut tr);
        assert_eq!(tr, [0.0, 1.5, 0.0, 0.0, -1.75, 0.0, 0.0]);
        p.trace(0, &mut tr);
        assert_eq!(tr, [0.0, 1.5, 0.0, 0.0, 0.0, 0.0, 0.0]);
        assert_eq!(p.meta.axes[1].d, 0.1);
        assert_eq!(p.meta.axes[1].label.as_deref(), Some("Distance"));
    }

    #[test]
    fn a_short_list_repeats_its_last_entry() {
        assert_eq!(list("--mag", "1,2", 4).unwrap(), [1.0, 2.0, 2.0, 2.0]);
        assert!(
            list("--mag", "1,2,3", 2)
                .unwrap_err()
                .message()
                .contains("more than 2 entries")
        );
        assert!(list("--mag", "1,,3", 3).is_err());
    }

    #[test]
    fn what_cannot_be_a_cube_is_refused() {
        let plan = |s: Spike| {
            s.plan()
                .err()
                .map(|e| e.message().to_string())
                .unwrap_or_default()
        };
        assert!(plan(Spike::default()).contains("required"));
        assert!(
            plan(Spike {
                n: vec![Some(0)],
                ..Spike::default()
            })
            .contains("must be positive")
        );
        assert!(
            plan(Spike {
                n: vec![Some(4)],
                k: vec![Some("5".into())],
                ..Spike::default()
            })
            .contains("outside 0..4")
        );
        assert!(
            plan(Spike {
                n: vec![Some(4)],
                d: vec![Some(0.0)],
                ..Spike::default()
            })
            .contains("--d=1=0")
        );
        assert!(
            plan(Spike {
                n: vec![Some(4)],
                d: vec![Some(f64::INFINITY)],
                ..Spike::default()
            })
            .contains("finite")
        );
    }
}
