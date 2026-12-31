// stack: collapse an axis to one sample, by a mean, a sum, an rms, a
// minimum, a maximum, a product, a median, or where the largest or least
// value lies.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/stack/main.c.

use itertools::izip;

use crate::axis::snap;
use crate::{Real, Result, bail};

/// What a stack makes of the samples along its axis.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Op {
    Mean,
    Sum,
    Rms,
    Min,
    Max,
    Prod,
    Median,
    Argmax,
    Argmin,
}

impl Op {
    pub const NAMES: [&'static str; 9] = [
        "mean", "sum", "rms", "min", "max", "prod", "median", "argmax", "argmin",
    ];
    const ALL: [Op; 9] = [
        Op::Mean,
        Op::Sum,
        Op::Rms,
        Op::Min,
        Op::Max,
        Op::Prod,
        Op::Median,
        Op::Argmax,
        Op::Argmin,
    ];

    pub fn name(self) -> &'static str {
        Op::NAMES[Op::ALL.iter().position(|&o| o == self).unwrap_or(0)]
    }

    fn is_arg(self) -> bool {
        matches!(self, Op::Argmax | Op::Argmin)
    }
}

impl std::str::FromStr for Op {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Op> {
        match Op::NAMES.iter().position(|&n| n == s) {
            Some(i) => Ok(Op::ALL[i]),
            None => bail!(
                "--op={s} is not one of mean, sum, rms, min, max, prod, median, argmax, or argmin"
            ),
        }
    }
}

/// A stack: its op, and whether mean, rms and median take only the live
/// samples (those not exactly zero), dividing by their number.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Stack {
    pub op: Op,
    pub live: bool,
}

impl Stack {
    /// Refuses --count=live with an op that divides by nothing.
    pub fn validate(&self) -> Result<()> {
        if self.live && !matches!(self.op, Op::Mean | Op::Rms | Op::Median) {
            bail!(
                "--count=live changes mean, rms, and median only; --op={} takes every sample",
                self.op.name()
            );
        }
        Ok(())
    }
}

/// The running stack of `inner` positions over the `na` samples of the
/// stacked axis (origin `o`, interval `d`), fed one sample of the axis
/// at a time (`k` from 0), each position in double as the C tool keeps
/// it. A median holds every sample along the axis, in the input's type.
pub struct Acc<T> {
    stack: Stack,
    inner: usize,
    na: usize,
    o: f64,
    d: f64,
    acc: Vec<f64>,
    cnt: Vec<i64>,
    arg: Vec<usize>,
    all: Vec<T>,
    tmp: Vec<f64>,
}

impl<T: Real> Acc<T> {
    pub fn new(stack: Stack, inner: usize, na: usize, o: f64, d: f64) -> Acc<T> {
        let median = stack.op == Op::Median;
        Acc {
            stack,
            inner,
            na,
            o,
            d,
            acc: if median { Vec::new() } else { vec![0.0; inner] },
            cnt: if median { Vec::new() } else { vec![0; inner] },
            arg: if median || !stack.op.is_arg() {
                Vec::new()
            } else {
                vec![0; inner]
            },
            all: if median {
                vec![T::zero(); inner * na]
            } else {
                Vec::new()
            },
            tmp: if median { vec![0.0; na] } else { Vec::new() },
        }
    }

    /// Sample `k` of the axis at positions `at..at + v.len()`.
    pub fn add(&mut self, k: usize, at: usize, v: &[T]) {
        let inner = self.inner;
        if self.stack.op == Op::Median {
            self.all[k * inner + at..k * inner + at + v.len()].copy_from_slice(v);
            return;
        }
        let op = self.stack.op;
        let span = at..at + v.len();
        // arg is empty but for the arg ops, so it is indexed
        let each = izip!(v, &mut self.cnt[span.clone()], &mut self.acc[span]);
        for (j, (x, cnt, acc)) in each.enumerate() {
            let v: f64 = x.as_();
            if k == 0 {
                *cnt = 0;
            }
            if v != 0.0 {
                *cnt += 1;
            }
            if k == 0 {
                *acc = if op == Op::Rms { v * v } else { v };
                if op.is_arg() {
                    self.arg[at + j] = 0;
                }
            } else if op.is_arg() {
                // the first of equal values; a nan anywhere along the
                // axis gives nan, as max and min do
                if acc.is_nan() {
                    continue;
                }
                if v.is_nan() {
                    *acc = v;
                } else if if op == Op::Argmax { v > *acc } else { v < *acc } {
                    *acc = v;
                    self.arg[at + j] = k;
                }
            } else if op == Op::Min {
                if v < *acc || v.is_nan() {
                    *acc = v;
                }
            } else if op == Op::Max {
                if v > *acc || v.is_nan() {
                    *acc = v;
                }
            } else if op == Op::Prod {
                *acc *= v;
            } else {
                *acc += if op == Op::Rms { v * v } else { v };
            }
        }
    }

    /// The stack at positions `at..at + out.len()`, once every sample
    /// of the axis is in.
    pub fn finish(&mut self, at: usize, out: &mut [T]) {
        let inner = self.inner;
        let op = self.stack.op;
        for (j, y) in out.iter_mut().enumerate() {
            let i = at + j;
            let v = if op == Op::Median {
                median_at(
                    &self.all[i..],
                    inner,
                    self.na,
                    self.stack.live,
                    &mut self.tmp,
                )
            } else {
                let v = self.acc[i];
                let n = if self.stack.live {
                    self.cnt[i] as f64
                } else {
                    self.na as f64
                };
                match op {
                    Op::Argmax | Op::Argmin if v.is_nan() => v,
                    Op::Argmax | Op::Argmin => snap(self.o + self.arg[i] as f64 * self.d),
                    Op::Mean | Op::Rms if n == 0.0 => 0.0,
                    Op::Mean => v / n,
                    Op::Rms => (v / n).sqrt(),
                    _ => v,
                }
            };
            *y = T::of_f64(v);
        }
    }
}

/// The median of the `na` values at stride `inner` from `v`, over every
/// value or (live) the nonzero ones: nan when any taken is nan, the
/// middle two averaged for an even count, 0 when nothing is taken.
fn median_at<T: Real>(v: &[T], inner: usize, na: usize, live: bool, tmp: &mut Vec<f64>) -> f64 {
    tmp.clear();
    debug_assert!(na == 0 || v.len() > (na - 1) * inner);
    for x in v.iter().step_by(inner).take(na) {
        let x: f64 = x.as_();
        if x.is_nan() {
            return f64::NAN;
        }
        if live && x == 0.0 {
            continue;
        }
        tmp.push(x);
    }
    let m = tmp.len();
    if m == 0 {
        return 0.0;
    }
    // no nan is left, so the order is C's comparison of doubles
    tmp.sort_by(|a, b| a.partial_cmp(b).unwrap_or(std::cmp::Ordering::Equal));
    if m % 2 == 1 {
        tmp[m / 2]
    } else {
        0.5 * (tmp[m / 2 - 1] + tmp[m / 2])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The stack of `cols` (each a run of samples along the axis) at
    /// one position each.
    fn stack(op: Op, live: bool, cols: &[&[f64]]) -> Vec<f64> {
        let na = cols[0].len();
        let mut acc = Acc::<f64>::new(Stack { op, live }, cols.len(), na, 10.0, 2.0);
        for k in 0..na {
            let row: Vec<f64> = cols.iter().map(|c| c[k]).collect();
            acc.add(k, 0, &row);
        }
        let mut out = vec![0.0; cols.len()];
        acc.finish(0, &mut out);
        out
    }

    #[test]
    fn each_op_of_a_column() {
        let c: &[f64] = &[1.0, -2.0, 4.0, 0.0];
        assert_eq!(stack(Op::Mean, false, &[c]), [0.75]);
        assert_eq!(stack(Op::Mean, true, &[c]), [1.0]);
        assert_eq!(stack(Op::Sum, false, &[c]), [3.0]);
        assert_eq!(stack(Op::Rms, false, &[c]), [(21.0f64 / 4.0).sqrt()]);
        assert_eq!(stack(Op::Min, false, &[c]), [-2.0]);
        assert_eq!(stack(Op::Max, false, &[c]), [4.0]);
        assert_eq!(stack(Op::Prod, false, &[c]), [-0.0]);
        assert_eq!(stack(Op::Median, false, &[c]), [0.5]);
        assert_eq!(stack(Op::Median, true, &[c]), [1.0]);
        assert_eq!(stack(Op::Argmax, false, &[c]), [14.0]);
        assert_eq!(stack(Op::Argmin, false, &[c]), [12.0]);
    }

    #[test]
    fn nan_wherever_it_falls_and_ties_take_the_first() {
        let n = f64::NAN;
        for op in [Op::Min, Op::Max, Op::Argmax, Op::Median] {
            assert!(stack(op, false, &[&[n, 1.0, 2.0]])[0].is_nan(), "{op:?}");
            assert!(stack(op, false, &[&[1.0, 2.0, n]])[0].is_nan(), "{op:?}");
        }
        assert_eq!(stack(Op::Argmax, false, &[&[1.0, 3.0, 3.0]]), [12.0]);
        assert_eq!(stack(Op::Mean, true, &[&[0.0, 0.0]]), [0.0]);
    }

    #[test]
    fn live_counts_with_the_ops_that_divide_only() {
        assert!(
            Stack {
                op: Op::Sum,
                live: true
            }
            .validate()
            .is_err()
        );
        assert!(
            Stack {
                op: Op::Median,
                live: true
            }
            .validate()
            .is_ok()
        );
        assert_eq!("argmin".parse::<Op>().unwrap(), Op::Argmin);
        assert!("most".parse::<Op>().is_err());
    }
}
