// resamp: resample axis 1 onto a new grid by linear interpolation.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/resamp/main.c.

use std::num::NonZeroUsize;

use crate::axis::{Axis, snap};
use crate::kernels::quantile::Notes;
use crate::token;
use crate::{Positive, Real, Result, bail};

/// The output grid asked for: its interval, and its origin and count
/// (the input's origin, and as many as fit, where not given).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Resamp {
    pub d1: Positive,
    pub o1: Option<f64>,
    pub n1: Option<NonZeroUsize>,
}

/// A grid settled on an input's axis 1: the input's count, origin and
/// interval, and the output's.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Grid {
    pub nin: usize,
    pub o: f64,
    pub d: f64,
    pub n: usize,
    pub onew: f64,
    pub dnew: f64,
}

impl Resamp {
    /// The grid on the input's axis 1, `a`, refused where it reaches
    /// outside the input: resamp interpolates, it never extrapolates. A
    /// grid coarser than the input is said in `notes`, with the remedy.
    /// A one-sample input spans the one point o1, so its grid is that
    /// point and the sample is copied (the C tool refused it); only an
    /// empty axis 1 is refused.
    pub fn grid(&self, a: &Axis, notes: &Notes) -> Result<Grid> {
        let (nin, o, dnew) = (a.n, a.o, self.d1.get());
        if nin == 0 {
            bail!("axis 1 is empty, so there is no trace to resample");
        }
        let d = a.interval(1)?.get();
        if !o.is_finite() {
            bail!("the input's o1={} is not finite", token::double(o));
        }
        // the input's last coordinate, with a hair of tolerance so a grid
        // that lands exactly on the end is inside, not past it
        let tend = o + (nin - 1) as f64 * d;
        let eps = 1e-9 * d;
        let onew = self.o1.unwrap_or(o);
        if !onew.is_finite() {
            bail!("--o1={} is not finite", token::double(onew));
        }
        if !(onew >= o - eps && onew <= tend + eps) {
            bail!(
                "--o1={} lies outside the input's axis, {} to {}",
                token::double(onew),
                token::double(o),
                token::double(tend)
            );
        }
        let n = match self.n1 {
            Some(n) => {
                let n = n.get();
                // every value here is a number (onew and d1 finite), so past is >
                if onew + (n - 1) as f64 * dnew > tend + eps {
                    bail!(
                        "--n1={n} at --d1={} reaches past the input, whose axis ends at {}: resamp interpolates, it never extrapolates",
                        token::double(dnew),
                        token::double(tend)
                    );
                }
                n
            }
            None => {
                let n = ((tend - onew) / dnew + 1e-9).floor() + 1.0;
                // past 2^53 the count itself is no longer exact
                if n > (1u64 << 53) as f64 {
                    bail!(
                        "--d1={} across the input's span gives more samples than a double counts exactly",
                        token::double(dnew)
                    );
                }
                // as C saturates it: nan to the least, which is then 1
                if n >= 1.0 { n as usize } else { 1 }
            }
        };
        // interpolation is not a filter: sampling coarser than the input
        // aliases whatever lies above the new nyquist (one sample has no
        // spectrum to alias)
        if dnew > d && nin > 1 {
            let ny = token::double(snap(0.5 / dnew));
            notes.say(format!(
                "--d1={} is coarser than the input's d1={} and no anti-alias filter is applied: energy above the new Nyquist, {ny}, aliases; run bandpass --fhi at or below {ny} first",
                token::double(dnew),
                token::double(d)
            ));
        }
        Ok(Grid {
            nin,
            o,
            d,
            n,
            onew,
            dnew,
        })
    }
}

impl Grid {
    /// One trace of `nin` samples interpolated onto the grid, into `out`
    /// (`n` samples), in double and rounded once; a one-sample trace is
    /// its own value at its one point.
    ///
    /// # Panics
    ///
    /// If `v` is not of the grid's input length, or `out` of its output length.
    pub fn trace<T: Real>(&self, v: &[T], out: &mut [T]) {
        assert_eq!(
            v.len(),
            self.nin,
            "a trace of another length than the grid's input"
        );
        assert_eq!(
            out.len(),
            self.n,
            "an output of another length than the grid"
        );
        if self.nin == 1 {
            out.fill(v[0]);
            return;
        }
        let last = (self.nin - 1) as f64;
        for (i, y) in out.iter_mut().enumerate() {
            let p = ((self.onew + i as f64 * self.dnew - self.o) / self.d).clamp(0.0, last);
            let k = (p as usize).min(self.nin - 2);
            let f = p - k as f64;
            let (a, b): (f64, f64) = (v[k].as_(), v[k + 1].as_());
            *y = T::of_f64((1.0 - f) * a + f * b);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn grid(d1: f64, o1: Option<f64>, n1: Option<usize>, a: &Axis) -> Result<Grid> {
        Resamp {
            d1: pos(d1),
            o1,
            n1: n1.and_then(NonZeroUsize::new),
        }
        .grid(a, &Notes::default())
    }

    #[test]
    fn a_ramp_at_twice_the_sampling() {
        let g = grid(0.5, None, None, &Axis::new(3, 1.0, 0.0)).unwrap();
        assert_eq!(g.n, 5);
        let mut out = [0.0f32; 5];
        g.trace(&[0.0f32, 1.0, 2.0], &mut out);
        assert_eq!(out, [0.0, 0.5, 1.0, 1.5, 2.0]);
    }

    #[test]
    fn a_grid_past_the_input_is_refused() {
        let a = Axis::new(3, 1.0, 0.0);
        let err = |r: Result<Grid>| r.unwrap_err().to_string();
        assert_eq!(
            err(grid(1.0, None, Some(4), &a)),
            "--n1=4 at --d1=1 reaches past the input, whose axis ends at 2: resamp interpolates, it never extrapolates"
        );
        assert_eq!(
            err(grid(1.0, Some(2.5), None, &a)),
            "--o1=2.5 lies outside the input's axis, 0 to 2"
        );
        assert_eq!(
            err(grid(1.0, None, None, &Axis::new(0, 1.0, 0.0))),
            "axis 1 is empty, so there is no trace to resample"
        );
    }

    #[test]
    fn a_header_interval_not_finite_and_above_zero_is_refused_naming_the_axis_and_the_value() {
        for (d, said) in [
            (0.0, "0"),
            (-0.004, "-0.004"),
            (f64::NAN, "nan"),
            (f64::INFINITY, "inf"),
            (f64::NEG_INFINITY, "-inf"),
        ] {
            let e = grid(0.002, None, None, &Axis::new(8, d, 0.0))
                .unwrap_err()
                .to_string();
            assert_eq!(
                e,
                format!(
                    "axis 1 has no finite, positive sampling interval (d1={said}); put d1= first"
                )
            );
            // one sample too: the grid is its one point, and the interval is still the header's
            let e = grid(0.002, None, None, &Axis::new(1, d, 0.0))
                .unwrap_err()
                .to_string();
            assert_eq!(
                e,
                format!(
                    "axis 1 has no finite, positive sampling interval (d1={said}); put d1= first"
                )
            );
        }
    }

    #[test]
    fn a_one_sample_trace_is_its_own_value_at_its_one_point() {
        // the grid is the point o1, whatever --d1 says, and no aliasing note
        let a = Axis::new(1, 0.004, 0.1);
        for d1 in [0.002, 0.004, 0.01] {
            let notes = Notes::default();
            let g = Resamp {
                d1: pos(d1),
                o1: None,
                n1: None,
            }
            .grid(&a, &notes)
            .unwrap();
            assert_eq!((g.n, g.onew, g.dnew), (1, 0.1, d1));
            assert!(
                notes.take().is_empty(),
                "d1={d1}: one sample has nothing to alias"
            );
            let mut out = [0.0f64];
            g.trace(&[-7.25f64], &mut out);
            assert_eq!(out, [-7.25]);
        }
        assert_eq!(grid(0.004, Some(0.1), Some(1), &a).unwrap().n, 1);
        // a second sample would reach past the one point: extrapolation
        let e = grid(0.004, None, Some(2), &a).unwrap_err().to_string();
        assert_eq!(
            e,
            "--n1=2 at --d1=0.004 reaches past the input, whose axis ends at 0.1: resamp interpolates, it never extrapolates"
        );
    }

    #[test]
    fn a_coarser_grid_is_said() {
        let notes = Notes::default();
        Resamp {
            d1: pos(0.01),
            o1: None,
            n1: None,
        }
        .grid(&Axis::new(32, 0.004, 0.1), &notes)
        .unwrap();
        assert_eq!(notes.take().len(), 1);
    }
}
