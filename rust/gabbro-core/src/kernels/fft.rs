// fft: the transforms the FFT tools share, real and complex, in f64.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work, over the realfft and rustfft crates in place
// of the vendored PocketFFT.

//! A plan is made once for one length and shared by every thread
//! (`Sync`); each thread works in a [`RealScratch`] or [`ComplexScratch`]
//! of its own, which rayon's `for_each_init` makes once a thread. Every
//! transform is in f64 whatever the samples are: a tool widens its
//! samples into the scratch, transforms, and narrows the result back,
//! as the C tools do. Nothing is scaled here: the forward transform is
//! `X[f] = sum_t x[t] exp(-2 pi i f t / n)`, as numpy.fft, and the inverse
//! its unscaled adjoint, so a round trip multiplies by `n`.

use std::sync::Arc;

pub use realfft::num_complex::Complex;
use realfft::{ComplexToReal, RealFftPlanner, RealToComplex};
use rustfft::{Fft, FftPlanner};

use rayon::prelude::*;

use crate::{Error, Real, Result, bail, mem};

/// Rows of `n` doubles one worker's [`RealScratch`] holds at a length
/// [`good_size`] gives: the samples and the half spectrum (`n/2+1`
/// complex values). The transforms of such a length (even, no prime
/// factor past 31) need no working space past them.
pub const SCRATCH_ROWS: usize = 2;

/// Rows of `n` doubles a filter on a padded transform holds once, for
/// every worker: the plans both ways (realfft's quarter-length table and
/// the half-length complex transform's twiddles, each way, three rows)
/// and the response on the half spectrum (half a row), as measured on a
/// padded length of 2e7.
pub const SHARED_ROWS: f64 = 3.5;

/// The fast length for a zero-padded real transform of `asked` samples
/// (a trace and its filter's effective length), refused before anything
/// is allocated when the transform's buffers do not fit `budget` bytes:
/// `per_worker` rows of n doubles for each of rayon's workers
/// ([`SCRATCH_ROWS`] for one [`RealScratch`] each), and the plans and
/// response they share. `shorter` is what shortens the transform among
/// the tool's own options ("widen the band"); the refusal adds a larger
/// --mem and leaving out --pad. bandpass calls it for --pad, and so can
/// any tool that pads a transform by a filter's length.
pub fn padded_len(asked: f64, per_worker: usize, budget: u64, shorter: &str) -> Result<usize> {
    padded_len_on(
        asked,
        per_worker,
        rayon::current_num_threads(),
        budget,
        shorter,
    )
}

/// [`padded_len`] for `workers` threads.
fn padded_len_on(
    asked: f64,
    per_worker: usize,
    workers: usize,
    budget: u64,
    shorter: &str,
) -> Result<usize> {
    let rows = (per_worker * workers) as f64 + SHARED_ROWS;
    let bytes = |n: f64| rows * n * size_of::<f64>() as f64;
    let refuse = |n: f64, over: String| {
        Error::new(format!(
            "--pad needs a transform of {n} samples (the trace and the filter's effective length), {over}; \
             {shorter}, give a larger --mem (gigabytes), or leave out --pad"
        ))
    };
    if let Err(over) = within(bytes(asked), workers, budget) {
        return Err(refuse(asked, over));
    }
    let n = good_size(asked.max(1.0) as usize);
    within(bytes(n as f64), workers, budget).map_err(|over| refuse(n as f64, over))?;
    Ok(n)
}

/// Whether a transform's buffers of `need` bytes on `workers` threads fit
/// `budget` (and what memory can address, whatever --mem says); if not,
/// the words for the refusal ("about 2.1 GB of buffers on 8 threads, more
/// than the 1 GB budget"). A need that is not a number never fits.
pub fn within(need: f64, workers: usize, budget: u64) -> std::result::Result<(), String> {
    let room = budget.min(isize::MAX as u64) as f64;
    if need <= room {
        return Ok(());
    }
    Err(format!(
        "about {} GB of buffers on {workers} thread{}, more than the {} GB budget",
        mem::gigabytes(need, true),
        if workers == 1 { "" } else { "s" },
        mem::gigabytes(room, false)
    ))
}

/// What realfft holds for a length, by its factors, as measured on
/// realfft 3.5 (allocations counted while planning and after): rows of
/// `n` complex values of a worker's working space, and rows of `n`
/// doubles of the plans every worker shares, at their peak while they are
/// made.
struct Holds {
    work: f64,
    shared: f64,
}

impl Holds {
    fn of(n: usize) -> Holds {
        if !small_factors(n) {
            // a long prime factor takes Bluestein's transform, padded past
            // 2n to a power of two: up to 7 rows of work (at 4099) and 34
            // shared (at primes just past a power of two)
            Holds {
                work: 7.0,
                shared: 34.0,
            }
        } else if n.is_multiple_of(2) {
            Holds {
                work: 0.0,
                shared: SHARED_ROWS,
            }
        } else {
            // an odd length is a full complex transform: 2 rows at 21 or
            // 3125, one at a prime such as 31
            Holds {
                work: 2.0,
                shared: 4.0,
            }
        }
    }
}

/// The doubles one worker's [`RealScratch`] holds at most for a
/// transform of any length `n`: the samples, the half spectrum, and
/// realfft's working space ([`Holds`]).
pub fn real_scratch_doubles(n: usize) -> f64 {
    let work = Holds::of(n).work;
    let n = n as f64;
    n + 2.0 * (n / 2.0 + 1.0) + 2.0 * work * n
}

/// The bytes a real transform of `n` holds at most on `workers` threads:
/// each worker's [`RealScratch`], and the plans they share.
pub fn real_transform_bytes(n: usize, workers: usize) -> f64 {
    (workers as f64 * real_scratch_doubles(n) + Holds::of(n).shared * n as f64)
        * size_of::<f64>() as f64
}

/// Whether `n` has no prime factor beyond 31.
pub(crate) fn small_factors(n: usize) -> bool {
    let mut m = n;
    for p in [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31] {
        while m.is_multiple_of(p) {
            m /= p;
        }
    }
    m == 1
}

/// The next even length at or above `n` with no prime factor beyond 31 (1
/// stays 1). Those lengths transform about as fast as powers of two with
/// realfft, where any other even length is about 3x slower and an odd one
/// slower again. Twice the least such length at or above half of `n`,
/// found as [`good_complex_size`] finds it, so a long `n` takes no scan;
/// every caller holds `n` to half of `usize` first.
pub fn good_size(n: usize) -> usize {
    if n <= 1 {
        return 1;
    }
    good_complex_size(n.div_ceil(2))
        .and_then(|k| k.checked_mul(2))
        .expect("an even length past usize")
}

/// The next length at or above `n` with no prime factor beyond 31, for
/// a complex transform, which needs no even length (1 stays 1); None
/// when there is none below `usize::MAX`. Built from products of the
/// primes, so a length near `usize::MAX` is found as fast as a short one
/// (a scan one integer at a time takes hours there).
pub fn good_complex_size(n: usize) -> Option<usize> {
    const ODD: [u128; 10] = [31, 29, 23, 19, 17, 13, 11, 7, 5, 3];
    // the least product at or above n of prod and powers of primes and of
    // two, when below best; the power of two is found at once
    fn least(primes: &[u128], prod: u128, n: u128, best: &mut u128) {
        let Some((&p, rest)) = primes.split_first() else {
            *best = (*best).min(prod * n.div_ceil(prod).next_power_of_two());
            return;
        };
        let mut q = prod;
        while q < *best {
            least(rest, q, n, best);
            q *= p;
        }
    }
    let n = n.max(1) as u128;
    let mut best = n.next_power_of_two();
    least(&ODD, 1, n, &mut best);
    usize::try_from(best).ok().filter(|&b| b < usize::MAX)
}

/// The unit of a spectrum axis over an axis in `unit`: Hz for seconds,
/// else 1/unit, and none for none.
pub fn spectrum_unit(unit: Option<&str>) -> Option<String> {
    match unit {
        None | Some("") => None,
        Some("s") => Some("Hz".into()),
        Some(u) => Some(format!("1/{u}")),
    }
}

/// The bins of a half spectrum of a real length `n`.
pub fn half_len(n: usize) -> usize {
    n / 2 + 1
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

/// The real transform of one length, both ways.
pub struct RealFft {
    n: usize,
    r2c: Arc<dyn RealToComplex<f64>>,
    c2r: Arc<dyn ComplexToReal<f64>>,
}

/// One thread's rows for a [`RealFft`]: `real` (`n` samples) and its half
/// spectrum `spec` (`n/2+1` bins), and the transforms' own scratch.
pub struct RealScratch {
    pub real: Vec<f64>,
    pub spec: Vec<Complex<f64>>,
    work: Vec<Complex<f64>>,
}

impl RealFft {
    pub fn new(n: usize) -> RealFft {
        assert!(n >= 1, "a transform has at least one sample");
        let mut planner = RealFftPlanner::<f64>::new();
        RealFft {
            n,
            r2c: planner.plan_fft_forward(n),
            c2r: planner.plan_fft_inverse(n),
        }
    }

    /// The real length.
    pub fn len(&self) -> usize {
        self.n
    }

    pub fn is_empty(&self) -> bool {
        false
    }

    /// The bins of its half spectrum.
    pub fn bins(&self) -> usize {
        half_len(self.n)
    }

    /// A thread's rows, zeroed.
    pub fn scratch(&self) -> RealScratch {
        RealScratch {
            real: vec![0.0; self.n],
            spec: vec![Complex::new(0.0, 0.0); self.bins()],
            work: vec![
                Complex::new(0.0, 0.0);
                self.r2c.get_scratch_len().max(self.c2r.get_scratch_len())
            ],
        }
    }

    /// `src` widened into `w.real`, zero-padded to the length. Wants
    /// `src.len() <= n`.
    pub fn load<T: Real>(&self, w: &mut RealScratch, src: &[T]) {
        assert!(src.len() <= self.n, "a transform pads, it never cuts");
        for (h, &x) in w.real.iter_mut().zip(src) {
            *h = x.as_();
        }
        w.real[src.len()..].fill(0.0);
    }

    /// `w.real` to its half spectrum in `w.spec`. `w.real` is left as
    /// working space.
    pub fn forward(&self, w: &mut RealScratch) {
        self.r2c
            .process_with_scratch(&mut w.real, &mut w.spec, &mut w.work)
            .expect("buffers sized by the plan");
    }

    /// The half spectrum `w.spec` back to `n` real samples in `w.real`,
    /// unscaled. The imaginary parts of the zero bin and (for an even
    /// length) the Nyquist bin are dropped first, since a real trace has
    /// none. `w.spec` is left as working space.
    pub fn inverse(&self, w: &mut RealScratch) {
        w.spec[0].im = 0.0;
        if self.n.is_multiple_of(2) {
            w.spec[self.n / 2].im = 0.0;
        }
        self.c2r
            .process_with_scratch(&mut w.spec, &mut w.real, &mut w.work)
            .expect("buffers sized by the plan, edge bins real");
    }
}

/// The complex transform of one length, both ways.
pub struct ComplexFft {
    n: usize,
    fwd: Arc<dyn Fft<f64>>,
    inv: Arc<dyn Fft<f64>>,
}

/// One thread's rows for a [`ComplexFft`]: the `n` values transformed in
/// place, and the transforms' own scratch.
pub struct ComplexScratch {
    pub data: Vec<Complex<f64>>,
    work: Vec<Complex<f64>>,
}

impl ComplexFft {
    pub fn new(n: usize) -> ComplexFft {
        assert!(n >= 1, "a transform has at least one sample");
        let mut planner = FftPlanner::<f64>::new();
        ComplexFft {
            n,
            fwd: planner.plan_fft_forward(n),
            inv: planner.plan_fft_inverse(n),
        }
    }

    pub fn len(&self) -> usize {
        self.n
    }

    pub fn is_empty(&self) -> bool {
        false
    }

    /// The most values [`ComplexFft::scratch`] holds for a length `n`,
    /// known before the transform is planned: the line and a scratch of
    /// about the line for a length with no prime factor beyond 31, and up
    /// to several times it otherwise (a long prime factor can take
    /// Bluestein's padded transform, three of a power of two past 2n).
    pub fn scratch_len(n: usize) -> usize {
        let work = if small_factors(n) {
            n
        } else {
            n.saturating_mul(12)
        };
        n.saturating_add(work)
    }

    /// A thread's rows, zeroed.
    pub fn scratch(&self) -> ComplexScratch {
        let work = self
            .fwd
            .get_inplace_scratch_len()
            .max(self.inv.get_inplace_scratch_len());
        ComplexScratch {
            data: vec![Complex::new(0.0, 0.0); self.n],
            work: vec![Complex::new(0.0, 0.0); work],
        }
    }

    /// `w.data` to its transform, in place.
    pub fn forward(&self, w: &mut ComplexScratch) {
        self.fwd.process_with_scratch(&mut w.data, &mut w.work);
    }

    /// `w.data` to its inverse transform, in place and unscaled.
    pub fn inverse(&self, w: &mut ComplexScratch) {
        self.inv.process_with_scratch(&mut w.data, &mut w.work);
    }
}

/// A zero-phase filter settled for traces of `n1` samples: a real
/// response on the bins of a transform of `nfft >= n1` samples (zero
/// padded past n1), built once and applied to any number of traces. The
/// shared body of bandpass and filter, which differ only in the response.
pub struct ZeroPhase {
    n1: usize,
    h: Vec<f64>,
    fft: RealFft,
}

impl ZeroPhase {
    /// The response `at(f)` at each bin's frequency `k / (nfft d1)`.
    pub fn new(n1: usize, nfft: usize, d1: f64, at: impl Fn(f64) -> f64) -> ZeroPhase {
        let h = (0..half_len(nfft))
            .map(|k| at(k as f64 / (nfft as f64 * d1)))
            .collect();
        ZeroPhase {
            n1,
            h,
            fft: RealFft::new(nfft),
        }
    }

    /// The transform length: n1, or the padded length.
    pub fn nfft(&self) -> usize {
        self.fft.len()
    }

    /// The response on the bins, zero frequency first.
    #[cfg(test)]
    pub(crate) fn response(&self) -> &[f64] {
        &self.h
    }

    fn trace<T: Real>(&self, t: &mut [T], w: &mut RealScratch) {
        self.fft.load(w, t);
        self.fft.forward(w);
        for (c, &h) in w.spec.iter_mut().zip(&self.h) {
            *c *= h;
        }
        // the inverse drops the imaginary parts at 0 and Nyquist
        self.fft.inverse(w);
        let scale = 1.0 / self.nfft() as f64;
        for (v, &x) in t.iter_mut().zip(&w.real[..self.n1]) {
            *v = T::of_f64(x * scale);
        }
    }

    /// Filter every trace of `data` (a whole number of n1-sample traces,
    /// axis 1 fastest) in place, traces in parallel. Each trace is
    /// computed alone, so the result does not depend on the threads.
    pub fn apply<T: Real>(&self, data: &mut [T]) -> Result<()> {
        if !data.len().is_multiple_of(self.n1) {
            crate::bail!(
                "{} samples are not a whole number of traces of {}",
                data.len(),
                self.n1
            );
        }
        data.par_chunks_mut(self.n1)
            .for_each_init(|| self.fft.scratch(), |w, t| self.trace(t, w));
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes() {
        assert_eq!(good_size(0), 1);
        assert_eq!(good_size(1), 1);
        assert_eq!(good_size(37), 38);
        assert_eq!(good_size(1000), 1000);
        assert_eq!(good_size(1009), 1012);
        assert_eq!(good_complex_size(0), Some(1));
        assert_eq!(good_complex_size(37), Some(38));
        assert_eq!(good_complex_size(1009), Some(1012));
        assert_eq!(good_complex_size(1013), Some(1014));
        assert_eq!(good_complex_size(961), Some(961));
        assert_eq!(good_complex_size(usize::MAX), None);
        // the least such length, as a scan finds it, near and far
        for n in (0..3000).chain([1_000_000_007, 4_294_967_311]) {
            let scan = (n.max(1)..).find(|&k| small_factors(k)).unwrap();
            assert_eq!(good_complex_size(n), Some(scan), "{n}");
        }
        // past 1e18 at once: a scan there takes hours
        let far = good_complex_size(1_000_000_000_000_000_001).unwrap();
        assert!(
            small_factors(far)
                && far > 1_000_000_000_000_000_000
                && far < 1_000_100_000_000_000_000,
            "{far}"
        );
        assert_eq!(good_complex_size(1 << 63), Some(1 << 63));
        // the even ones: the least as a scan by twos finds it, and far
        // ones at once
        for n in (2..3000).chain([1_000_000_007, 4_294_967_311]) {
            let scan = (n + n % 2..)
                .step_by(2)
                .find(|&k| small_factors(k))
                .unwrap();
            assert_eq!(good_size(n), scan, "{n}");
        }
        let far = good_size(300_000_000_000_000_010);
        assert!(
            far.is_multiple_of(2)
                && small_factors(far)
                && (300_000_000_000_000_010..300_100_000_000_000_000).contains(&far),
            "{far}"
        );
        assert_eq!(good_size(usize::MAX / 2), 1 << 63);
        assert_eq!(half_len(8), 5);
        assert_eq!(half_len(7), 4);
    }

    #[test]
    fn a_workers_scratch_is_never_more_than_counted() {
        for n in [
            1, 2, 7, 21, 31, 37, 64, 101, 1009, 1013, 2018, 3125, 4099, 8198, 1517, 65537, 12288,
            531_441, 1_000_003, 2_000_006,
        ] {
            let w = RealFft::new(n).scratch();
            let doubles = w.real.len() + 2 * (w.spec.len() + w.work.len());
            assert!(doubles as f64 <= real_scratch_doubles(n), "{n}: {doubles}");
        }
    }

    #[test]
    fn a_padded_transform_is_held_to_the_budget_with_every_workers_rows() {
        let gib = 1u64 << 30;
        // 1000 is fast already; its rows are 2 a worker and 3.5 shared
        assert_eq!(padded_len_on(1000.0, SCRATCH_ROWS, 4, gib, "x"), Ok(1000));
        // 1e6 samples on 4 workers: 11.5 rows of 8 MB, 92 MB
        let e = padded_len_on(1e6, SCRATCH_ROWS, 4, 64 << 20, "widen the band").unwrap_err();
        assert_eq!(
            e.to_string(),
            "--pad needs a transform of 1000000 samples (the trace and the filter's effective length), about \
             0.0857 GB of buffers on 4 threads, more than the 0.0625 GB budget; widen the band, give a larger \
             --mem (gigabytes), or leave out --pad"
        );
        // every worker counts: one fits where four do not
        assert!(padded_len_on(1e6, SCRATCH_ROWS, 1, 64 << 20, "x").is_ok());
        assert!(
            padded_len_on(1e6, SCRATCH_ROWS, 1, 1 << 20, "x")
                .unwrap_err()
                .to_string()
                .contains("on 1 thread,")
        );
        // the fast length is what is held: 37 fits 1650 bytes at 5.5 rows, 38 does not
        assert_eq!(padded_len_on(37.0, SCRATCH_ROWS, 1, 1672, "x"), Ok(38));
        let e = padded_len_on(37.0, SCRATCH_ROWS, 1, 1650, "x")
            .unwrap_err()
            .to_string();
        assert!(
            e.starts_with("--pad needs a transform of 38 samples"),
            "{e}"
        );
        // a length past what memory can address, or not a number, never fits
        for asked in [1e18, f64::INFINITY, f64::NAN] {
            assert!(
                padded_len_on(asked, SCRATCH_ROWS, 1, u64::MAX, "x").is_err(),
                "{asked}"
            );
        }
    }

    #[test]
    fn a_padded_transform_counts_the_pool_it_runs_on() {
        let pool = rayon::ThreadPoolBuilder::new()
            .num_threads(3)
            .build()
            .unwrap();
        let e = pool
            .install(|| padded_len(1e9, SCRATCH_ROWS, 1 << 30, "x"))
            .unwrap_err()
            .to_string();
        assert!(e.contains("on 3 threads"), "{e}");
    }

    #[test]
    fn a_fast_length_needs_no_working_space_past_its_rows() {
        // what SCRATCH_ROWS counts: the samples and the half spectrum alone
        for n in [2, 38, 1000, 1012, 4096, 19_952_730 / 10] {
            let n = good_size(n);
            let f = RealFft::new(n);
            let w = f.scratch();
            assert!(
                w.work.is_empty(),
                "n={n}: {} bins of working space",
                w.work.len()
            );
        }
    }

    #[test]
    fn real_round_trip_multiplies_by_the_length() {
        for n in [1, 2, 7, 8, 30] {
            let f = RealFft::new(n);
            let mut w = f.scratch();
            let x: Vec<f32> = (0..n).map(|i| (i as f32 * 0.7).sin() + 0.25).collect();
            f.load(&mut w, &x);
            f.forward(&mut w);
            assert!(
                (w.spec[0].re - x.iter().map(|&v| v as f64).sum::<f64>()).abs() < 1e-9,
                "the zero bin is the sum"
            );
            f.inverse(&mut w);
            for (a, &b) in w.real.iter().zip(&x) {
                assert!((a / n as f64 - b as f64).abs() < 1e-6, "n={n}");
            }
        }
    }

    #[test]
    fn load_pads_with_zeros() {
        let f = RealFft::new(6);
        let mut w = f.scratch();
        w.real.fill(9.0);
        f.load(&mut w, &[1.0f64, 2.0]);
        assert_eq!(w.real, vec![1.0, 2.0, 0.0, 0.0, 0.0, 0.0]);
    }

    #[test]
    fn the_scratch_is_never_more_than_counted() {
        for n in [
            1, 7, 31, 37, 64, 101, 1009, 1517, 4099, 12288, 65537, 1_000_003,
        ] {
            let w = ComplexFft::new(n).scratch();
            assert!(
                w.data.len() + w.work.len() <= ComplexFft::scratch_len(n),
                "{n}: {}",
                w.work.len()
            );
        }
    }

    #[test]
    fn complex_forward_matches_the_sum_and_round_trips() {
        let n = 12;
        let f = ComplexFft::new(n);
        let mut w = f.scratch();
        let x: Vec<Complex<f64>> = (0..n)
            .map(|i| Complex::new(i as f64, (i * i) as f64 * 0.1))
            .collect();
        w.data.copy_from_slice(&x);
        f.forward(&mut w);
        let k = 3;
        let direct: Complex<f64> = x
            .iter()
            .enumerate()
            .map(|(t, v)| {
                v * Complex::from_polar(
                    1.0,
                    -2.0 * std::f64::consts::PI * (k * t) as f64 / n as f64,
                )
            })
            .sum();
        assert!(
            (w.data[k] - direct).norm() < 1e-9,
            "the negative exponent forward"
        );
        f.inverse(&mut w);
        for (a, b) in w.data.iter().zip(&x) {
            assert!((a / n as f64 - b).norm() < 1e-12);
        }
    }
}
