// fft1: the real-to-complex fourier transform along axis 1, and its inverse.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft1/main.c; the transform is the realfft crate
// in place of the vendored PocketFFT.

//! Traces are contiguous slices in RSF order, axis 1 fastest: trace `t`
//! of a real input is `input[t * n1..(t + 1) * n1]`, and of a half
//! spectrum `spec[t * nc..(t + 1) * nc]` with `nc = nfft / 2 + 1`.
//!
//! The kernels are generic over the sample type `T: Real` (f32 or f64).
//! A complex sample is `Complex<T>`, `#[repr(C)]` `{re, im}`: for f32
//! that is native_complex on disk (interleaved f32 pairs), for f64 it is
//! numpy's complex128. RSF has no double complex format, so the CLI
//! writes a spectrum of f64 input as native_complex (each f64 bin
//! rounded once to f32) and its inverse always reads native_complex and
//! writes f32.
//!
//! As in the C tool, every transform is done in f64 whatever `T` is:
//! samples are widened, transformed, multiplied by the scale of
//! [`scale`], and only then narrowed to `T`. For `T = f32` this is the
//! C tool's arithmetic, step for step. The sign is the negative exponent
//! forward, `X[f] = sum_t x[t] exp(-2 pi i f t / n)`, as numpy.fft.

use std::sync::Arc;

use rayon::prelude::*;
pub use realfft::num_complex::Complex;
use realfft::{ComplexToReal, RealFftPlanner, RealToComplex};

use crate::axis::snap;
use crate::fmt::{parse_double, parse_int64};
use crate::{bail, Axis, Meta, Real, Result};

/// Header keys a forward transform records about the axis it replaced,
/// so the inverse gives axis 1 back as typed: the real length, and the
/// origin, interval, label and unit of the time axis.
pub const KEY_N: &str = "fft1_n";
pub const KEY_O: &str = "fft1_o1";
pub const KEY_D: &str = "fft1_d1";
pub const KEY_LABEL: &str = "fft1_label1";
pub const KEY_UNIT: &str = "fft1_unit1";

/// What a forward transform records about the time axis (the `KEY_*`
/// keys), each part optional on the way back in, since a spectrum may
/// come from elsewhere.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Replaced {
    pub n: Option<usize>,
    pub o: Option<f64>,
    pub d: Option<f64>,
    pub label: Option<String>,
    pub unit: Option<String>,
}

/// Axis 1 of the half spectrum of `ax1` padded to `nfft`, and what to
/// record about `ax1`: frequency from 0 in steps of 1/(nfft d1), labeled
/// Frequency, in Hz for seconds and 1/unit otherwise.
pub fn forward_axis(ax1: &Axis, nfft: usize) -> Result<(Axis, Replaced)> {
    if ax1.d.is_nan() || ax1.d <= 0.0 {
        bail!("axis 1 has no positive sampling interval (d1), so the transformed axis cannot be derived; put d1= first");
    }
    let out = Axis {
        n: half_len(nfft),
        d: snap(1.0 / (nfft as f64 * ax1.d)),
        o: 0.0,
        label: Some("Frequency".into()),
        unit: match ax1.unit.as_deref() {
            None | Some("") => None,
            Some("s") => Some("Hz".into()),
            Some(u) => Some(format!("1/{u}")),
        },
    };
    let rec = Replaced {
        n: Some(nfft),
        o: Some(ax1.o),
        d: Some(ax1.d),
        label: ax1.label.clone(),
        unit: ax1.unit.clone(),
    };
    Ok((out, rec))
}

/// The real length an inverse of `nc` bins restores: `n1` when given,
/// else the recorded one, else 2 (nc - 1).
pub fn inverse_len(nc: usize, n1: Option<usize>, rec: &Replaced) -> Result<usize> {
    let even = 2 * nc.saturating_sub(1);
    // past 2^30 bins no real length fits a header, whatever n1 says
    if even > i32::MAX as usize {
        bail!("a half spectrum of {nc} bins has no real length an int holds ({even} or {} would)", 2 * nc - 1);
    }
    let nfft = n1.or(rec.n).unwrap_or(even);
    if nfft == 0 || nfft > i32::MAX as usize || nfft / 2 + 1 != nc {
        bail!(
            "a real length of {nfft} does not match a half spectrum of {nc} bins ({even} or {} would)",
            (2 * nc).saturating_sub(1)
        );
    }
    Ok(nfft)
}

/// Axis 1 after the inverse of a spectrum axis `ax1` to `nfft` samples:
/// the recorded time axis when there is one, so the round trip gives
/// back the typed values, else one derived from the frequency axis.
pub fn inverse_axis(ax1: &Axis, nfft: usize, rec: &Replaced) -> Axis {
    Axis {
        n: nfft,
        d: match rec.d {
            Some(d) if d > 0.0 => d,
            _ => snap(1.0 / (nfft as f64 * ax1.d)),
        },
        o: rec.o.unwrap_or(0.0),
        label: Some(rec.label.clone().unwrap_or_else(|| "Time".into())),
        unit: match &rec.unit {
            Some(u) => Some(u.clone()),
            None if ax1.unit.as_deref() == Some("Hz") => Some("s".into()),
            None => None,
        },
    }
}

/// What a forward transform recorded in `m`, when it made it.
pub fn recorded(m: &Meta) -> Replaced {
    Replaced {
        n: m.get(KEY_N).and_then(parse_int64).and_then(|n| usize::try_from(n).ok()),
        o: m.get(KEY_O).and_then(parse_double),
        d: m.get(KEY_D).and_then(parse_double),
        label: m.get(KEY_LABEL).map(str::to_string),
        unit: m.get(KEY_UNIT).map(str::to_string),
    }
}

/// The header of the half spectrum of `m` padded to `nfft`: axis 1
/// becomes frequency ([`forward_axis`]) and the axis it replaced is
/// recorded in the `KEY_*` keys.
pub fn forward_meta(m: &Meta, nfft: usize) -> Result<Meta> {
    let Some(ax1) = m.axes.first() else { bail!("the input has no axis 1 to transform") };
    let (oax, rec) = forward_axis(ax1, nfft)?;
    let mut out = m.clone();
    out.axes[0] = oax;
    out.set_int(KEY_N, nfft as i64)?;
    out.set_float(KEY_O, ax1.o)?;
    out.set_float(KEY_D, ax1.d)?;
    if let Some(l) = &rec.label {
        out.set_str(KEY_LABEL, l)?;
    }
    if let Some(u) = &rec.unit {
        out.set_str(KEY_UNIT, u)?;
    }
    Ok(out)
}

/// The real length and header of the inverse of the spectrum `m`: `n1`
/// when given, else what the forward recorded; the recorded axis comes
/// back and the `fft1_` keys go.
pub fn inverse_meta(m: &Meta, n1: Option<usize>) -> Result<(usize, Meta)> {
    let Some(ax1) = m.axes.first() else { bail!("the input has no axis 1 to transform") };
    let rec = recorded(m);
    let nfft = inverse_len(ax1.n, n1, &rec)?;
    let mut out = m.clone();
    out.remove_prefix("fft1_");
    out.axes[0] = inverse_axis(ax1, nfft, &rec);
    Ok((nfft, out))
}

/// Which direction carries the 1/n, in numpy's names.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Norm {
    /// forward unscaled, inverse divided by n
    #[default]
    Backward,
    /// both directions scaled by 1/sqrt(n)
    Ortho,
    /// forward divided by n, inverse unscaled
    Forward,
}

impl Norm {
    /// The names, as numpy has them.
    pub const NAMES: [&str; 3] = ["backward", "ortho", "forward"];
}

impl std::str::FromStr for Norm {
    type Err = crate::Error;

    fn from_str(s: &str) -> Result<Norm> {
        Ok(match s {
            "backward" => Norm::Backward,
            "ortho" => Norm::Ortho,
            "forward" => Norm::Forward,
            _ => bail!("norm={s} is not backward, ortho, or forward"),
        })
    }
}

/// The factor applied after a transform of length `nfft` in direction
/// `inverse` under `norm`.
pub fn scale(norm: Norm, inverse: bool, nfft: usize) -> f64 {
    match norm {
        Norm::Ortho => 1.0 / (nfft as f64).sqrt(),
        Norm::Forward => {
            if inverse {
                1.0
            } else {
                1.0 / nfft as f64
            }
        }
        Norm::Backward => {
            if inverse {
                1.0 / nfft as f64
            } else {
                1.0
            }
        }
    }
}

/// The next length at or above `n` with no prime factor beyond 11.
pub fn good_size(n: usize) -> usize {
    let mut n = n.max(1);
    loop {
        let mut m = n;
        for p in [2, 3, 5, 7, 11] {
            while m.is_multiple_of(p) {
                m /= p;
            }
        }
        if m == 1 {
            return n;
        }
        n += 1;
    }
}

/// The length `--opt` pads `n` to: [`good_size`], refused when that is
/// past the longest axis a header holds (2146636800 is the last).
pub fn opt_len(n: usize) -> Result<usize> {
    let good = good_size(n);
    if good > i32::MAX as usize {
        bail!("opt=y finds no length at or above {n} with no prime factor beyond 11 that an int holds");
    }
    Ok(good)
}

/// The bins of a half spectrum of a real length `nfft`.
pub fn half_len(nfft: usize) -> usize {
    nfft / 2 + 1
}

/// Both plans of one length, made once and shared by every thread.
pub struct Fft1Plan {
    nfft: usize,
    r2c: Arc<dyn RealToComplex<f64>>,
    c2r: Arc<dyn ComplexToReal<f64>>,
}

/// One thread's working rows.
struct Scratch {
    real: Vec<f64>,
    spec: Vec<Complex<f64>>,
    work: Vec<Complex<f64>>,
}

impl Fft1Plan {
    pub fn new(nfft: usize) -> Fft1Plan {
        assert!(nfft >= 1, "a transform has at least one sample");
        let mut planner = RealFftPlanner::<f64>::new();
        Fft1Plan { nfft, r2c: planner.plan_fft_forward(nfft), c2r: planner.plan_fft_inverse(nfft) }
    }

    pub fn nfft(&self) -> usize {
        self.nfft
    }

    /// Traces per block for a streaming caller with `n1`-sample real
    /// traces and `ntr` in all: a few megabytes, at least a few traces
    /// per thread, never more than there are.
    pub fn block_traces(&self, n1: usize, ntr: usize) -> usize {
        let row = self.nfft.max(n1).max(half_len(self.nfft));
        ((1usize << 22) / row).max(4 * rayon::current_num_threads()).min(ntr)
    }

    fn scratch(&self) -> Scratch {
        Scratch {
            real: vec![0.0; self.nfft],
            spec: vec![Complex::new(0.0, 0.0); half_len(self.nfft)],
            work: vec![Complex::new(0.0, 0.0); self.r2c.get_scratch_len().max(self.c2r.get_scratch_len())],
        }
    }

    /// Forward, in parallel over traces: each `n1`-sample trace of
    /// `input` is zero-padded to `nfft` and its half spectrum written to
    /// the matching `nfft/2+1` bins of `out`. Wants `n1 <= nfft`.
    pub fn forward_into<T: Real>(&self, input: &[T], n1: usize, out: &mut [Complex<T>], norm: Norm) {
        let (nfft, nc) = (self.nfft, half_len(self.nfft));
        assert!(n1 >= 1 && n1 <= nfft, "fft1 pads, it never cuts");
        assert_eq!(input.len() % n1, 0);
        assert_eq!(out.len(), input.len() / n1 * nc);
        let s = scale(norm, false, nfft);
        input.par_chunks(n1).zip(out.par_chunks_mut(nc)).for_each_init(
            || self.scratch(),
            |w, (src, dst)| {
                for (h, &x) in w.real.iter_mut().zip(src) {
                    *h = x.as_();
                }
                w.real[n1..].fill(0.0);
                self.r2c
                    .process_with_scratch(&mut w.real, &mut w.spec, &mut w.work)
                    .expect("buffers sized by the plan");
                for (o, c) in dst.iter_mut().zip(&w.spec) {
                    *o = Complex::new(T::of_f64(c.re * s), T::of_f64(c.im * s));
                }
            },
        );
    }

    /// Inverse, in parallel over traces: each `nfft/2+1`-bin half
    /// spectrum of `input` becomes `nfft` real samples of `out`. The
    /// imaginary parts of the zero bin and (for even `nfft`) the Nyquist
    /// bin are ignored, since a real trace has none.
    pub fn inverse_into<T: Real>(&self, input: &[Complex<T>], out: &mut [T], norm: Norm) {
        let (nfft, nc) = (self.nfft, half_len(self.nfft));
        assert_eq!(input.len() % nc, 0);
        assert_eq!(out.len(), input.len() / nc * nfft);
        let s = scale(norm, true, nfft);
        input.par_chunks(nc).zip(out.par_chunks_mut(nfft)).for_each_init(
            || self.scratch(),
            |w, (src, dst)| {
                for (c, x) in w.spec.iter_mut().zip(src) {
                    *c = Complex::new(x.re.as_(), x.im.as_());
                }
                w.spec[0].im = 0.0;
                if nfft % 2 == 0 {
                    w.spec[nc - 1].im = 0.0;
                }
                self.c2r
                    .process_with_scratch(&mut w.spec, &mut w.real, &mut w.work)
                    .expect("buffers sized by the plan, edge bins real");
                for (o, &h) in dst.iter_mut().zip(&w.real) {
                    *o = T::of_f64(h * s);
                }
            },
        );
    }
}

/// The half spectra of `ntraces` real traces of `n1` samples, each
/// zero-padded to `nfft` (`n1 <= nfft`): `ntraces * (nfft/2+1)` bins.
pub fn fft1_forward<T: Real>(input: &[T], n1: usize, ntraces: usize, nfft: usize, norm: Norm) -> Vec<Complex<T>> {
    assert_eq!(input.len(), n1 * ntraces);
    let mut out = vec![Complex::new(T::zero(), T::zero()); ntraces * half_len(nfft)];
    if ntraces > 0 {
        Fft1Plan::new(nfft).forward_into(input, n1, &mut out, norm);
    }
    out
}

/// The real traces of length `nfft` whose half spectra are `input`,
/// `ntraces` of `nfft/2+1` bins each: `ntraces * nfft` samples.
pub fn fft1_inverse<T: Real>(input: &[Complex<T>], ntraces: usize, nfft: usize, norm: Norm) -> Vec<T> {
    assert_eq!(input.len(), ntraces * half_len(nfft));
    let mut out = vec![T::zero(); ntraces * nfft];
    if ntraces > 0 {
        Fft1Plan::new(nfft).inverse_into(input, &mut out, norm);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_half_spectrum_past_2_30_bins_is_refused_naming_both_lengths() {
        let none = Replaced::default();
        let msg = |nc, n1| inverse_len(nc, n1, &none).unwrap_err().to_string();
        assert_eq!(msg(1073741826, None), "a half spectrum of 1073741826 bins has no real length an int holds (2147483650 or 2147483651 would)");
        assert_eq!(msg(1073741825, Some(5)), "a half spectrum of 1073741825 bins has no real length an int holds (2147483648 or 2147483649 would)");
        assert_eq!(msg(1073741824, Some(5)), "a real length of 5 does not match a half spectrum of 1073741824 bins (2147483646 or 2147483647 would)");
        assert_eq!(inverse_len(1073741824, None, &none).unwrap(), 2147483646);
    }

    #[test]
    fn sizes() {
        assert_eq!(good_size(13), 14);
        assert_eq!(good_size(1), 1);
        assert_eq!(good_size(17), 18);
        assert_eq!(good_size(2 * 13), 27);
        assert_eq!(opt_len(2146636800).unwrap(), 2146636800);
        assert!(opt_len(2146636801).unwrap_err().to_string().contains("no length at or above 2146636801"));
        assert_eq!(half_len(8), 5);
        assert_eq!(half_len(7), 4);
    }

    #[test]
    fn spike_and_constant() {
        // a constant has its whole spectrum in the zero bin
        let s = fft1_forward(&[1.0f32; 8], 8, 1, 8, Norm::Backward);
        assert_eq!(s[0], Complex::new(8.0, 0.0));
        assert!(s[1..].iter().all(|c| c.re.abs() < 1e-6 && c.im.abs() < 1e-6));
        // a delayed spike: X[f] = exp(-2 pi i f k / n), the negative exponent
        let mut x = vec![0.0f32; 6];
        x[1] = 1.0;
        let s = fft1_forward(&x, 6, 1, 6, Norm::Backward);
        let w = -2.0 * std::f64::consts::PI / 6.0;
        for (f, c) in s.iter().enumerate() {
            assert!((c.re as f64 - (w * f as f64).cos()).abs() < 1e-6);
            assert!((c.im as f64 - (w * f as f64).sin()).abs() < 1e-6);
        }
    }

    #[test]
    fn round_trips_every_norm_and_length() {
        for nfft in [1usize, 2, 3, 7, 8, 13, 64] {
            for norm in [Norm::Backward, Norm::Ortho, Norm::Forward] {
                let ntr = 3;
                let x: Vec<f32> = (0..nfft * ntr).map(|i| ((i * 7919) % 101) as f32 / 10.0 - 5.0).collect();
                let s = fft1_forward(&x, nfft, ntr, nfft, norm);
                let y = fft1_inverse(&s, ntr, nfft, norm);
                for (a, b) in x.iter().zip(&y) {
                    assert!((a - b).abs() < 1e-5, "nfft={nfft} {norm:?}: {a} vs {b}");
                }
            }
        }
    }

    #[test]
    fn padding() {
        // n1=3 padded to 8 is the transform of the zero-extended trace
        let a = fft1_forward(&[1.0f32, 2.0, 3.0], 3, 1, 8, Norm::Ortho);
        let b = fft1_forward(&[1.0f32, 2.0, 3.0, 0.0, 0.0, 0.0, 0.0, 0.0], 8, 1, 8, Norm::Ortho);
        assert_eq!(a, b);
    }

    #[test]
    fn double_precision() {
        // f64 in, complex128 out, and back: a round trip to f64 precision
        let x64: Vec<f64> = (0..30).map(|i| (i as f64 * 0.37).sin() + 1e-9 * i as f64).collect();
        let x32: Vec<f32> = x64.iter().map(|&v| v as f32).collect();
        let s64 = fft1_forward(&x64, 10, 3, 10, Norm::Backward);
        let s32 = fft1_forward(&x32, 10, 3, 10, Norm::Backward);
        assert_eq!(s64.len(), s32.len());
        let y = fft1_inverse(&s64, 3, 10, Norm::Backward);
        for (a, b) in x64.iter().zip(&y) {
            assert!((a - b).abs() < 1e-14, "{a} vs {b}");
        }
        // the round trip through f32 cannot hold the 1e-9 ramp
        let y32 = fft1_inverse(&s32, 3, 10, Norm::Backward);
        assert!(x64.iter().zip(&y32).any(|(a, &b)| (a - b as f64).abs() > 1e-10));
    }
}
