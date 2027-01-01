// fft3: the complex transform along one axis, its zero frequency in the
// middle, and back.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft3/main.c.

use std::num::NonZeroUsize;

use rayon::prelude::*;

use super::fft::{
    Complex, ComplexFft, ComplexScratch, Norm, good_complex_size, scale, small_factors,
    spectrum_unit,
};
use crate::axis::snap;
use crate::meta::Value;
use crate::{Axis, Meta, Real, Result, bail, mem};

/// Which way `fft3` goes.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Dir {
    /// Lines to spectra, each zero-padded to `n` (the axis's length by
    /// default), rounded up to a fast length with `opt`.
    Forward { n: Option<NonZeroUsize>, opt: bool },
    /// Spectra back to lines of the length transformed.
    Inverse,
}

/// The transform asked for: the axis (1-based), the direction, which
/// direction carries the 1/n, and whether the zero frequency sits in the
/// middle (None: yes going forward, and what the forward recorded going
/// back).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Fft3 {
    pub axis: usize,
    pub dir: Dir,
    pub norm: Norm,
    pub shift: Option<bool>,
}

/// What a forward transform records about axis `axis` under `part`
/// (`o`, `d`, `shift`, `label`, `unit`), so the inverse restores it.
pub fn key(axis: usize, part: &str) -> String {
    format!("fft3_ax{axis}_{part}")
}

/// A time axis (unit s, or a label starting Time) becomes frequency, any
/// other a wavenumber.
fn is_time(a: &Axis) -> bool {
    a.unit.as_deref() == Some("s")
        || a.label
            .as_deref()
            .is_some_and(|l| l.starts_with("Time") || l.starts_with("time"))
}

/// The spectrum's axis for an axis `a` padded to `nfft`: n bins of
/// 1/(nfft d), from -floor(nfft/2) of them when `shift`, else from 0;
/// Frequency in Hz for seconds, Wavenumber otherwise, in 1/unit.
pub fn forward_axis(a: &Axis, nfft: usize, shift: bool) -> Axis {
    // the origin comes from the unsnapped interval, so -3 * (1/6) is -0.5
    let d = 1.0 / (nfft as f64 * a.d);
    let o = if shift {
        snap(-((nfft / 2) as f64) * d)
    } else {
        0.0
    };
    Axis {
        n: nfft,
        d: snap(d),
        // one bin at zero is 0, not -0
        o: if o == 0.0 { 0.0 } else { o },
        label: Some(
            (if is_time(a) {
                "Frequency"
            } else {
                "Wavenumber"
            })
            .into(),
        ),
        unit: spectrum_unit(a.unit.as_deref()),
    }
}

/// The axis the inverse of a spectrum axis `a` gives: what the forward
/// recorded in `m`, else an interval of 1/(n d) from 0, with no label.
pub fn inverse_axis(m: &Meta, axis: usize, a: &Axis) -> Axis {
    let get = |part: &str| m.get(&key(axis, part));
    Axis {
        n: a.n,
        d: get("d")
            .and_then(Value::as_f64)
            .filter(|d| d.is_finite() && *d > 0.0)
            .unwrap_or_else(|| snap(1.0 / (a.n as f64 * a.d))),
        o: get("o")
            .and_then(Value::as_f64)
            .filter(|o| o.is_finite())
            .unwrap_or(0.0),
        label: get("label").map(Value::to_string),
        unit: get("unit").map(Value::to_string),
    }
}

/// A transform made ready for one input: the output header, and what a
/// slab needs.
#[derive(Debug, Clone, PartialEq)]
pub struct Planned {
    pub meta: Meta,
    /// the samples of a line in, and out (padded)
    pub nin: usize,
    pub nfft: usize,
    /// the samples between two of a line (the axes before the one transformed)
    pub below: usize,
    pub shift: bool,
    pub inverse: bool,
    pub scale: f64,
    /// the most lines transformed at once, each a thread's line and
    /// scratch: every thread unless [`Planned::workers_within`] says fewer
    pub workers: usize,
}

impl Fft3 {
    /// The output header of the transform of `m`, and the lengths of its
    /// lines, every refusal made here, before any input is read.
    pub fn plan(&self, m: &Meta) -> Result<Planned> {
        let (axis, nd) = (self.axis, m.axes.len());
        if axis < 1 || axis > nd {
            bail!("--axis={axis} is outside the input's {nd} axes");
        }
        let a = &m.axes[axis - 1];
        if a.n == 0 {
            bail!("axis {axis} is empty, so there is no line to transform");
        }
        a.interval(axis)?;
        let mut meta = m.clone();
        meta.remove_prefix(&key(axis, ""));
        let (nfft, shift, inverse) = match self.dir {
            Dir::Forward { n, opt } => {
                let mut nfft = n.map_or(a.n, NonZeroUsize::get);
                if nfft < a.n {
                    bail!(
                        "--n={nfft} is shorter than axis {axis}'s {}: fft3 pads, it never cuts; run window first",
                        a.n
                    );
                }
                if opt {
                    let Some(good) = good_complex_size(nfft) else {
                        bail!("--opt finds no length at or past {nfft} to pad to");
                    };
                    nfft = good;
                }
                let shift = self.shift.unwrap_or(true);
                meta.axes[axis - 1] = forward_axis(a, nfft, shift);
                meta.set(&key(axis, "o"), a.o)?;
                meta.set(&key(axis, "d"), a.d)?;
                meta.set(&key(axis, "shift"), i64::from(shift))?;
                if let Some(l) = &a.label {
                    meta.set(&key(axis, "label"), l.as_str())?;
                }
                if let Some(u) = &a.unit {
                    meta.set(&key(axis, "unit"), u.as_str())?;
                }
                (nfft, shift, false)
            }
            Dir::Inverse => {
                // the forward recorded whether it centred the axis; a
                // spectrum from elsewhere is read as --shift says
                let recorded = match m.get(&key(axis, "shift")) {
                    None => None,
                    Some(v) => match v.as_int() {
                        Some(v) => Some(v != 0),
                        None => bail!(
                            "{}={v} is not a whole number, so whether the axis is centred is unknown",
                            key(axis, "shift")
                        ),
                    },
                };
                let shift = match (recorded, self.shift) {
                    (Some(r), Some(s)) if r != s => {
                        let asked = if s { "--shift" } else { "--no-shift" };
                        bail!(
                            "{asked} contradicts the fft3_ax{axis}_shift={} the forward recorded",
                            i64::from(r)
                        )
                    }
                    (Some(r), _) => r,
                    (None, s) => s.unwrap_or(true),
                };
                meta.axes[axis - 1] = inverse_axis(m, axis, a);
                (a.n, shift, true)
            }
        };
        let below: usize = m.axes[..axis - 1].iter().map(|a| a.n).product();
        if below
            .checked_mul(nfft)
            .and_then(|n| n.checked_mul(size_of::<Complex<f64>>()))
            .is_none()
        {
            bail!("a slab of {below} lines of {nfft} is past what can be addressed");
        }
        Ok(Planned {
            meta,
            nin: a.n,
            nfft,
            below,
            shift,
            inverse,
            scale: scale(self.norm, inverse, nfft),
            workers: rayon::current_num_threads(),
        })
    }
}

impl Planned {
    /// The samples of one slab in (every line along the axis at one place
    /// on the axes above it), and out.
    pub fn slab_in(&self) -> usize {
        self.below * self.nin
    }

    pub fn slab_out(&self) -> usize {
        self.below * self.nfft
    }

    /// Bytes held past the slabs in and out, running `n` slabs of
    /// samples of `esize` bytes at once: the lines gathered out of them
    /// (when there are axes before this one, so a line is not already in
    /// order), and each thread's line and scratch in double.
    pub fn more(&self, n: usize, esize: usize) -> usize {
        let gathered = if self.below > 1 {
            n.saturating_mul(self.slab_out()).saturating_mul(esize)
        } else {
            0
        };
        let line = ComplexFft::scratch_len(self.nfft).saturating_mul(size_of::<Complex<f64>>());
        gathered.saturating_add(rayon::current_num_threads().saturating_mul(line))
    }

    /// The threads whose lines and scratch in double fit `budget` bytes
    /// (and what memory can address): every thread when they fit, as
    /// many as fit when not, so a long line runs on fewer threads. Refused
    /// when not even one fits, naming what among `dir`'s options makes
    /// the line need less.
    pub fn workers_within(&self, dir: Dir, budget: u64) -> Result<usize> {
        let room = budget.min(isize::MAX as u64) as f64;
        let line = ComplexFft::scratch_len(self.nfft) as f64 * size_of::<Complex<f64>>() as f64;
        let threads = rayon::current_num_threads();
        let fits = ((room / line) as usize).min(threads);
        if fits >= 1 {
            return Ok(fits);
        }
        let mut give = Vec::new();
        if let Dir::Forward { n, opt } = dir {
            if n.is_some() {
                give.push("a shorter --n");
            }
            if !opt && !small_factors(self.nfft) {
                give.push("--opt (a length with no prime factor past 31 needs far less)");
            }
        }
        give.push("a larger --mem (gigabytes)");
        let last = give.pop().unwrap_or_default();
        let give = if give.is_empty() {
            last.to_string()
        } else {
            format!("{}, or {last}", give.join(", "))
        };
        bail!(
            "a transform of {} samples needs about {} GB of buffers on 1 thread, more than the {} GB budget; give {give}",
            self.nfft,
            mem::gigabytes(line, true),
            mem::gigabytes(room, false)
        );
    }

    /// One line in `w.data`, from `src` at a stride of `below`: widened,
    /// zero-padded, transformed, scaled and (un)centred.
    fn line<T: Real>(
        &self,
        plan: &ComplexFft,
        w: &mut ComplexScratch,
        src: impl Iterator<Item = Complex<T>>,
    ) {
        let data = &mut w.data;
        data.fill(Complex::new(0.0, 0.0));
        for (d, s) in data.iter_mut().zip(src) {
            *d = Complex::new(s.re.as_(), s.im.as_());
        }
        // bin k of the transform sits at (k + nfft/2) mod nfft of a centred axis
        let half = self.nfft / 2;
        if self.inverse {
            if self.shift {
                data.rotate_left(half);
            }
            plan.inverse(w);
        } else {
            plan.forward(w);
            if self.shift {
                w.data.rotate_right(half);
            }
        }
        if self.scale != 1.0 {
            w.data.iter_mut().for_each(|c| *c *= self.scale);
        }
    }

    /// Whole slabs `input` to their transforms in `out` (`slab_out` a
    /// slab), every line in parallel.
    ///
    /// # Panics
    ///
    /// If `input` holds a partial slab, or `out` is not a slab out for each in.
    pub fn slabs<T: Real>(&self, plan: &ComplexFft, input: &[Complex<T>], out: &mut [Complex<T>]) {
        let (below, nin, nfft) = (self.below, self.nin, self.nfft);
        assert!(input.len().is_multiple_of(self.slab_in()), "a partial slab");
        assert_eq!(
            out.len(),
            input.len() / self.slab_in() * self.slab_out(),
            "an output of another count of slabs than the input"
        );
        let narrow = |c: Complex<f64>| Complex::new(T::of_f64(c.re), T::of_f64(c.im));
        // lines in order, one after another: axis 1's are already
        let mut gathered = if below > 1 {
            vec![Complex::new(T::zero(), T::zero()); out.len()]
        } else {
            Vec::new()
        };
        let lines = if below > 1 {
            &mut gathered[..]
        } else {
            &mut out[..]
        };
        // no more than `workers` scratches at once: each job takes at
        // least its share of the lines
        let share = if self.workers < rayon::current_num_threads() {
            (lines.len() / nfft).div_ceil(self.workers.max(1))
        } else {
            1
        };
        lines
            .par_chunks_mut(nfft)
            .enumerate()
            .with_min_len(share.max(1))
            .for_each_init(
                || plan.scratch(),
                |w, (l, line)| {
                    let (s, b) = (l / below, l % below);
                    let slab = &input[s * below * nin..(s + 1) * below * nin];
                    self.line(plan, w, slab[b..].iter().step_by(below).copied());
                    line.iter_mut()
                        .zip(&w.data)
                        .for_each(|(o, &c)| *o = narrow(c));
                },
            );
        if below > 1 {
            // each line back to its place, at a stride of below: row j of
            // slab s holds sample j of the slab's every line
            out.par_chunks_mut(below).enumerate().for_each(|(r, row)| {
                let (s, j) = (r / nfft, r % nfft);
                let g = &gathered[s * below * nfft..][..below * nfft];
                row.iter_mut()
                    .zip(g.chunks_exact(nfft))
                    .for_each(|(o, line)| *o = line[j]);
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn meta(counts: &[usize], d: f64) -> Meta {
        let mut m = Meta::of_shape(counts);
        for a in &mut m.axes {
            a.d = d;
        }
        m
    }

    fn fwd(axis: usize) -> Fft3 {
        Fft3 {
            axis,
            dir: Dir::Forward {
                n: None,
                opt: false,
            },
            norm: Norm::Backward,
            shift: None,
        }
    }

    fn inv(axis: usize) -> Fft3 {
        Fft3 {
            axis,
            dir: Dir::Inverse,
            norm: Norm::Backward,
            shift: None,
        }
    }

    /// numpy.fft.fftshift(numpy.fft.fft(x)) of a line, by the sum.
    fn dft_shifted(x: &[Complex<f64>]) -> Vec<Complex<f64>> {
        let n = x.len();
        let k = |k: usize| -> Complex<f64> {
            (0..n)
                .map(|j| {
                    x[j] * Complex::from_polar(
                        1.0,
                        -2.0 * std::f64::consts::PI * (k * j) as f64 / n as f64,
                    )
                })
                .sum()
        };
        let mut v: Vec<_> = (0..n).map(k).collect();
        v.rotate_right(n / 2);
        v
    }

    #[test]
    fn a_wavenumber_axis_runs_from_minus_nyquist_up() {
        let mut m = meta(&[1, 8], 0.5);
        m.axes[1].unit = Some("km".into());
        m.axes[1].label = Some("Distance".into());
        m.axes[1].o = 3.0;
        let p = fwd(2).plan(&m).unwrap();
        let a = &p.meta.axes[1];
        assert_eq!((a.n, a.d, a.o), (8, 0.25, -1.0));
        assert_eq!(
            (a.label.as_deref(), a.unit.as_deref()),
            (Some("Wavenumber"), Some("1/km"))
        );
        assert_eq!(p.meta.get("fft3_ax2_shift"), Some(&Value::Int(1)));
        // and back, as typed
        let back = inv(2).plan(&p.meta).unwrap().meta;
        assert_eq!(back.axes, m.axes);
        assert!(back.keys.is_empty(), "{:?}", back.keys);
    }

    #[test]
    fn time_becomes_frequency_and_one_bin_sits_at_zero() {
        let mut m = meta(&[4], 0.004);
        m.axes[0].unit = Some("s".into());
        let a = &fwd(1).plan(&m).unwrap().meta.axes[0];
        assert_eq!(
            (a.label.as_deref(), a.unit.as_deref()),
            (Some("Frequency"), Some("Hz"))
        );
        let a = &fwd(1).plan(&meta(&[1], 1.0)).unwrap().meta.axes[0];
        assert!(a.o == 0.0 && a.o.is_sign_positive());
    }

    #[test]
    fn what_cannot_be_transformed_is_refused() {
        let plan = |f: Fft3, m: &Meta| f.plan(m).unwrap_err().to_string();
        assert!(plan(fwd(3), &meta(&[4, 4], 1.0)).contains("outside the input's 2"));
        assert!(plan(fwd(2), &meta(&[4, 0], 1.0)).contains("empty"));
        assert!(plan(fwd(1), &meta(&[4], f64::INFINITY)).contains("finite, positive"));
        let short = Fft3 {
            dir: Dir::Forward {
                n: NonZeroUsize::new(3),
                opt: false,
            },
            ..fwd(1)
        };
        assert!(plan(short, &meta(&[4], 1.0)).contains("never cuts"));
        let p = fwd(1).plan(&meta(&[4], 1.0)).unwrap();
        assert!(
            plan(
                Fft3 {
                    shift: Some(false),
                    ..inv(1)
                },
                &p.meta
            )
            .contains("contradicts")
        );
        let mut odd = p.meta.clone();
        odd.set("fft3_ax1_shift", "yes").unwrap();
        assert!(plan(inv(1), &odd).contains("not a whole number"));
    }

    #[test]
    fn every_line_along_axis_2_transforms_as_numpy_does_and_back() {
        // the centring differs between an even and an odd length
        for nfft in [5, 6, 7] {
            lines_along_axis_2(nfft);
        }
    }

    #[test]
    fn lines_past_the_budget_run_on_fewer_threads_or_are_refused() {
        let m = meta(&[1000, 3], 1.0);
        let p = fwd(1).plan(&m).unwrap();
        // 1000 is smooth: a line and its scratch are 2000 complex doubles
        let line = 2000 * 16;
        let threads = rayon::current_num_threads();
        assert_eq!(
            p.workers_within(fwd(1).dir, (threads * line) as u64),
            Ok(threads)
        );
        assert_eq!(p.workers_within(fwd(1).dir, line as u64), Ok(1));
        let e = p
            .workers_within(fwd(1).dir, line as u64 - 1)
            .unwrap_err()
            .to_string();
        assert!(
            e.starts_with("a transform of 1000 samples needs about")
                && e.ends_with("give a larger --mem (gigabytes)"),
            "{e}"
        );
        // a prime length takes Bluestein's transform, which --opt avoids
        let f = Fft3 {
            dir: Dir::Forward {
                n: NonZeroUsize::new(1009),
                opt: false,
            },
            ..fwd(1)
        };
        let e = f
            .plan(&m)
            .unwrap()
            .workers_within(f.dir, 1 << 10)
            .unwrap_err()
            .to_string();
        assert!(e.ends_with("give a shorter --n, --opt (a length with no prime factor past 31 needs far less), or a larger --mem (gigabytes)"), "{e}");
        // one worker transforms every line, as all of them do
        let x: Vec<Complex<f32>> = (0..3000)
            .map(|i| Complex::new((i as f32 * 0.7).sin(), 0.0))
            .collect();
        let plan = ComplexFft::new(p.nfft);
        let (mut a, mut b) = (
            vec![Complex::new(0.0f32, 0.0); 3000],
            vec![Complex::new(0.0f32, 0.0); 3000],
        );
        p.slabs(&plan, &x, &mut a);
        Planned { workers: 1, ..p }.slabs(&plan, &x, &mut b);
        assert_eq!(a, b);
    }

    /// Two slabs of three lines of five along axis 2, padded to `nfft`.
    fn lines_along_axis_2(nfft: usize) {
        let x: Vec<Complex<f32>> = (0..30)
            .map(|i| Complex::new((i as f32 * 0.7).sin(), (i as f32 * 0.3).cos()))
            .collect();
        let m = meta(&[3, 5, 2], 1.0);
        let f = Fft3 {
            dir: Dir::Forward {
                n: NonZeroUsize::new(nfft),
                opt: false,
            },
            ..fwd(2)
        };
        let p = f.plan(&m).unwrap();
        let plan = ComplexFft::new(p.nfft);
        let mut y = vec![Complex::new(0.0f32, 0.0); 2 * p.slab_out()];
        p.slabs(&plan, &x, &mut y);
        for (s, b) in [(0, 0), (0, 2), (1, 1)] {
            let mut line: Vec<Complex<f64>> = (0..5)
                .map(|j| x[s * 15 + j * 3 + b])
                .map(|c| Complex::new(c.re as f64, c.im as f64))
                .collect();
            line.resize(nfft, Complex::new(0.0, 0.0));
            for (j, want) in dft_shifted(&line).into_iter().enumerate() {
                let got = y[s * 3 * nfft + j * 3 + b];
                assert!(
                    (got.re as f64 - want.re).abs() < 1e-5
                        && (got.im as f64 - want.im).abs() < 1e-5,
                    "{nfft}: {s} {b} {j}"
                );
            }
        }
        // the inverse gives the padded lines back, under every norm
        for norm in [Norm::Backward, Norm::Ortho, Norm::Forward] {
            let pf = Fft3 { norm, ..f }.plan(&m).unwrap();
            let mut y = vec![Complex::new(0.0f32, 0.0); 2 * pf.slab_out()];
            pf.slabs(&plan, &x, &mut y);
            let pi = Fft3 { norm, ..inv(2) }.plan(&pf.meta).unwrap();
            let mut z = vec![Complex::new(0.0f32, 0.0); y.len()];
            pi.slabs(&plan, &y, &mut z);
            for s in 0..2 {
                for j in 0..nfft {
                    for b in 0..3 {
                        let want = if j < 5 {
                            x[s * 15 + j * 3 + b]
                        } else {
                            Complex::new(0.0, 0.0)
                        };
                        let got = z[s * 3 * nfft + j * 3 + b];
                        assert!((got - want).norm() < 1e-5, "{nfft} {norm:?} {s} {j} {b}");
                    }
                }
            }
        }
    }
}
