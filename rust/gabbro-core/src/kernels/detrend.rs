// detrend: remove a slow trend from each trace, a spline through smoothed
// knots or a Gaussian running mean, in passes.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/detrend/main.c; the transform is
// kernels::fft's.
// Algorithm:  the natural cubic spline after de Boor (1978), A Practical
//             Guide to Splines, Springer; the multi-pass residual scheme
//             after Shragge (2026), MdetrendSpline, a maintainer's
//             program.

//! Each trace along axis 1 is first extended by `h = ceil(3 sigma)`
//! samples at each end along the least-squares line through the `h + 1`
//! samples nearest that end, so every Gaussian window is whole and a line
//! comes off exactly. The trend is then either the natural cubic spline
//! through the Gaussian-weighted means at knots every `knot` (weights
//! truncated at three deviations), or the Gaussian running mean itself.
//! Each pass works on the residual of the last, and the passes stop early
//! once a pass's trend rms falls below `conv` times the data's.
//!
//! The arithmetic is the C tool's, in f64 whatever the samples, with two
//! changes to the running mean that leave the result the same to
//! rounding. The transform is the extended trace's own fast length rather
//! than a power of two at or above twice it (no sample the trend keeps
//! wraps either way), with the kernel's spectrum made once per plan. And
//! the normalization is the kernel's sum rather than a second transform
//! of ones, since every sample the trend keeps has its whole window.

use std::str::FromStr;

use rayon::prelude::*;

use crate::kernels::fft::{Complex, RealFft, RealScratch, good_size};
use crate::token;
use crate::{Positive, Real, Result, bail, mem};

/// How a pass draws the trend.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Kind {
    /// The natural cubic spline through Gaussian means at the knots.
    #[default]
    Spline,
    /// The Gaussian running mean.
    Gauss,
}

impl Kind {
    pub const NAMES: [&'static str; 2] = ["spline", "gauss"];
}

impl FromStr for Kind {
    type Err = String;
    fn from_str(s: &str) -> std::result::Result<Kind, String> {
        match s {
            "spline" => Ok(Kind::Spline),
            "gauss" => Ok(Kind::Gauss),
            _ => Err(format!("--type={s} is not spline or gauss")),
        }
    }
}

/// The options of a detrend, in axis-1 units, before any trace is seen.
#[derive(Debug, Clone, PartialEq)]
pub struct Params {
    pub kind: Kind,
    /// The knot spacing (spline only, and needed there).
    pub knot: Option<Positive>,
    /// The Gaussian's standard deviation; under spline the default is
    /// half the knot spacing, and 0 takes the sample at the knot.
    pub smooth: Option<f64>,
    pub npass: usize,
    pub conv: f64,
    pub taper: f64,
    /// The residual (true) or the trend (false).
    pub subtract: bool,
}

impl Default for Params {
    fn default() -> Params {
        Params {
            kind: Kind::Spline,
            knot: None,
            smooth: None,
            npass: 1,
            conv: 1e-4,
            taper: 0.0,
            subtract: true,
        }
    }
}

impl Params {
    /// The refusals the options make alone, with the knot spacing and the
    /// width settled: `(knot, smooth)`, knot 0 under gauss.
    pub fn check(&self) -> Result<(f64, f64)> {
        let finite = |key: &str, v: f64| -> Result<()> {
            if !v.is_finite() {
                bail!("--{key}={} is not finite", token::double(v));
            }
            Ok(())
        };
        finite("conv", self.conv)?;
        finite("taper", self.taper)?;
        let (knot, smooth) = match self.kind {
            Kind::Spline => {
                let Some(knot) = self.knot.map(Positive::get) else {
                    bail!("--type=spline needs --knot, the knot spacing")
                };
                let smooth = self.smooth.unwrap_or(0.5 * knot);
                finite("smooth", smooth)?;
                if smooth < 0.0 {
                    bail!("--smooth must not be negative");
                }
                (knot, smooth)
            }
            Kind::Gauss => {
                if let Some(s) = self.smooth {
                    finite("smooth", s)?;
                }
                match self.smooth {
                    Some(s) if s > 0.0 => (0.0, s),
                    _ => bail!("--type=gauss needs --smooth positive, the running mean's width"),
                }
            }
        };
        if self.npass < 1 || self.conv < 0.0 || self.taper < 0.0 {
            bail!("--npass must be at least 1, and --conv and --taper not negative");
        }
        Ok((knot, smooth))
    }
}

/// The Gaussian means at the knots, from weights made once: a knot at a
/// whole sample (a knot spacing that is a multiple of d1, the usual case)
/// shares one row, since its weights depend on the offset `i - c` alone,
/// which is exact; any other knot has a row of its own.
struct KnotMeans {
    /// Each knot's first sample, sample count, start in `w`, and weight sum.
    lo: Vec<usize>,
    cnt: Vec<usize>,
    off: Vec<usize>,
    ws: Vec<f64>,
    w: Vec<f64>,
}

/// The samples within three deviations of `c`, clipped to `0..n`.
fn knot_window(c: f64, sig: f64, n: usize) -> (usize, usize) {
    let lo = (c - 3.0 * sig).floor().max(0.0) as usize;
    let hi = ((c + 3.0 * sig).ceil() as usize).min(n - 1);
    (lo, hi)
}

fn weight(i: f64, c: f64, sig: f64) -> f64 {
    let u = (i - c) / sig;
    (-0.5 * u * u).exp()
}

/// The weights of samples `l..=h` about `c`, scaled by the nearest
/// sample's (a constant that the mean divides out), so a width far
/// narrower than the distance to every sample still weighs the nearest
/// one rather than underflowing to no weight at all.
fn row(l: usize, h: usize, c: f64, sig: f64) -> impl Iterator<Item = f64> {
    let near = (l..=h)
        .map(|i| (i as f64 - c).abs())
        .fold(f64::INFINITY, f64::min);
    (l..=h).map(move |i| {
        let d = (i as f64 - c).abs();
        if d == near {
            1.0
        } else {
            (-0.5 * (d - near) * (d + near) / (sig * sig)).exp()
        }
    })
}

impl KnotMeans {
    /// The doubles a table for knots `x` (on `n` samples) would hold.
    fn size(x: &[f64], n: usize, sig: f64) -> usize {
        let (mut jmin, mut jmax, mut own) = (isize::MAX, isize::MIN, 0usize);
        for &c in x {
            let (lo, hi) = knot_window(c, sig, n);
            if c == c.floor() {
                jmin = jmin.min(lo as isize - c as isize);
                jmax = jmax.max(hi as isize - c as isize);
            } else {
                own += hi - lo + 1;
            }
        }
        own + if jmax >= jmin {
            (jmax - jmin + 1) as usize
        } else {
            0
        }
    }

    fn new(x: &[f64], n: usize, sig: f64) -> KnotMeans {
        let whole: Vec<(isize, isize)> = x
            .iter()
            .filter(|&&c| c == c.floor())
            .map(|&c| {
                let (lo, hi) = knot_window(c, sig, n);
                (lo as isize - c as isize, hi as isize - c as isize)
            })
            .collect();
        let jmin = whole.iter().map(|j| j.0).min().unwrap_or(0);
        let jmax = whole.iter().map(|j| j.1).max().unwrap_or(-1);
        let mut w: Vec<f64> = (jmin..=jmax).map(|j| weight(j as f64, 0.0, sig)).collect();
        let k = x.len();
        let (mut lo, mut cnt, mut off, mut ws) = (
            Vec::with_capacity(k),
            Vec::with_capacity(k),
            Vec::with_capacity(k),
            Vec::with_capacity(k),
        );
        for &c in x {
            let (l, h) = knot_window(c, sig, n);
            let o = if c == c.floor() {
                (l as isize - c as isize - jmin) as usize
            } else {
                let o = w.len();
                w.extend(row(l, h, c, sig));
                o
            };
            lo.push(l);
            cnt.push(h - l + 1);
            off.push(o);
            ws.push(w[o..o + h - l + 1].iter().sum());
        }
        KnotMeans {
            lo,
            cnt,
            off,
            ws,
            w,
        }
    }

    fn mean(&self, v: &[f64], k: usize) -> f64 {
        let (w, x) = (
            &self.w[self.off[k]..][..self.cnt[k]],
            &v[self.lo[k]..][..self.cnt[k]],
        );
        let vs: f64 = w.iter().zip(x).map(|(a, b)| a * b).sum();
        if self.ws[k] > 0.0 {
            vs / self.ws[k]
        } else {
            0.0
        }
    }
}

/// The Gaussian mean of `v` at `c` with deviation `sig` samples, weights
/// made as it goes; with no width, the trace at `c`, linear between the
/// samples on either side (the sample itself at a whole `c`). The C tool
/// took the nearest sample, so a knot between samples left a line's
/// slope times the distance to it.
fn mean_at(v: &[f64], c: f64, sig: f64) -> f64 {
    if sig <= 0.0 {
        let i = (c.floor().max(0.0) as usize).min(v.len() - 1);
        let f = c - i as f64;
        return if f > 0.0 && i + 1 < v.len() {
            v[i] + f * (v[i + 1] - v[i])
        } else {
            v[i]
        };
    }
    let (lo, hi) = knot_window(c, sig, v.len());
    let (mut ws, mut vs) = (0.0, 0.0);
    for (w, &x) in row(lo, hi, c, sig).zip(&v[lo..=hi]) {
        ws += w;
        vs += w * x;
    }
    if ws > 0.0 { vs / ws } else { 0.0 }
}

/// `v` extended by `h` samples at each end into `ext` (`n + 2h`), each end
/// along the least-squares line through the `h + 1` samples nearest it
/// (the whole trace when shorter).
fn extend_ends(v: &[f64], h: usize, ext: &mut [f64]) {
    let n = v.len();
    ext[h..h + n].copy_from_slice(v);
    if h == 0 {
        return;
    }
    let m = (h + 1).min(n);
    // each end by name: a trace no longer than h+1 starts both at 0
    for (left, start) in [(true, 0), (false, n - m)] {
        let xb = (start..start + m).map(|i| i as f64).sum::<f64>() / m as f64;
        let yb = v[start..start + m].iter().sum::<f64>() / m as f64;
        let (mut sxy, mut sxx) = (0.0, 0.0);
        for (i, &y) in v.iter().enumerate().skip(start).take(m) {
            let dx = i as f64 - xb;
            sxy += dx * (y - yb);
            sxx += dx * dx;
        }
        let b = if sxx > 0.0 { sxy / sxx } else { 0.0 };
        // about the samples' mean, which a long trace would cancel in
        // an intercept at 0
        if left {
            for (e, i) in ext[..h].iter_mut().rev().zip(1usize..) {
                *e = yb + b * (-(i as f64) - xb);
            }
        } else {
            for (e, i) in ext[h + n..][..h].iter_mut().zip(n..) {
                *e = yb + b * (i as f64 - xb);
            }
        }
    }
}

/// How a plan draws each pass's trend.
enum Trend {
    Spline {
        /// The knots in samples of the trace, and on the extended trace.
        kx: Vec<f64>,
        kxe: Vec<f64>,
        /// The weights made once, or None to make them as it goes (a
        /// table past the memory it may take).
        tab: Option<KnotMeans>,
    },
    Gauss {
        fft: RealFft,
        /// The kernel's spectrum over its sum and the length: the running
        /// mean is the inverse transform of the trace's times this.
        kspec: Vec<Complex<f64>>,
    },
}

/// A detrend settled for one trace length, applied to any number of
/// traces.
pub struct DetrendPlan {
    n1: usize,
    h: usize,
    sig: f64,
    ntap: usize,
    npass: usize,
    conv: f64,
    subtract: bool,
    trend: Trend,
    threads: usize,
}

/// What a thread holds of its own.
pub struct Scratch {
    work: Vec<f64>,
    trend: Vec<f64>,
    total: Vec<f64>,
    ext: Vec<f64>,
    ky: Vec<f64>,
    m: Vec<f64>,
    rhs: Vec<f64>,
    sub: Vec<f64>,
    dg: Vec<f64>,
    fft: Option<RealScratch>,
}

/// The bytes of a thread's trace rows for traces of `n1` samples extended
/// to `next`, and `more` besides.
fn one_set(n1: usize, next: usize, more: u64) -> u64 {
    8 * (3 * n1 as u64 + next as u64) + more
}

impl DetrendPlan {
    /// For traces of `n1` samples `d1` apart, with `budget` bytes to hold
    /// the knot table and a scratch set per thread (at least one thread,
    /// whatever the budget).
    pub fn new(n1: usize, d1: Positive, p: &Params, budget: u64) -> Result<DetrendPlan> {
        let d1 = d1.get();
        let (knot, smooth) = p.check()?;
        // a spline's knots need a span; a running mean takes a lone sample
        if n1 < 2 && p.kind == Kind::Spline {
            bail!("a spline trend needs at least two samples on axis 1; --type=gauss takes one");
        }
        let ntap = (p.taper / d1).floor();
        if 2.0 * ntap > n1 as f64 {
            bail!("--taper covers more than the trace");
        }
        let sig = smooth / d1;
        // a running mean of no width in samples has nothing to weigh
        if p.kind == Kind::Gauss && sig <= 0.0 {
            bail!(
                "--smooth={} is no width at d1={}; give a wider --smooth",
                token::double(smooth),
                token::double(d1)
            );
        }
        // the extension and the transform are counted in usize, with room
        if 3.0 * sig > (isize::MAX as usize / 32 - n1) as f64 {
            bail!(
                "--smooth={} reaches further than memory can count samples",
                token::double(smooth)
            );
        }
        let h = if sig > 0.0 {
            (3.0 * sig).ceil() as usize
        } else {
            0
        };
        let next = n1 + 2 * h;
        // one thread's scratch (and the kernel's spectrum) must fit the
        // budget, else a wide --smooth aborts on the allocation
        let fits = |bytes: u64| {
            if bytes > budget {
                bail!(
                    "--smooth={} extends each trace to {next} samples, about {} GB of buffers for one thread, more than \
                     the {} GB budget; give a smaller --smooth or a larger --mem (gigabytes)",
                    token::double(smooth),
                    mem::gigabytes(bytes as f64, true),
                    mem::gigabytes(budget as f64, false)
                );
            }
            Ok(())
        };
        let trend = match p.kind {
            Kind::Spline => {
                let span = (n1 - 1) as f64 * d1;
                let mut nk = (span / knot + 1e-9).floor() + 1.0;
                if span - (nk - 1.0) * knot > 1e-9 * knot {
                    nk += 1.0; // the end knot
                }
                if nk < 2.0 || span < knot {
                    bail!(
                        "a trace of {} is shorter than two knots at --knot={}",
                        token::double(span),
                        token::double(knot)
                    );
                }
                // C's bound was an int's count; a knot closer than a sample
                // is never a trend, and bounds the count by the trace
                if nk > n1 as f64 {
                    bail!(
                        "--knot={} is closer than a sample (d1={}), so there would be more knots than samples",
                        token::double(knot),
                        token::double(d1)
                    );
                }
                let nk = nk as usize;
                fits(one_set(n1, next, 40 * nk as u64))?;
                let mut kx: Vec<f64> = (0..nk - 1).map(|k| k as f64 * knot / d1).collect();
                kx.push((n1 - 1) as f64);
                if kx[nk - 1] < kx[nk - 2] + 0.5 {
                    // a last interval under half a sample: the knot before it
                    // moves halfway between its neighbors
                    kx[nk - 2] = 0.5 * (kx[nk.saturating_sub(3)] + kx[nk - 1]);
                }
                let kxe: Vec<f64> = kx.iter().map(|&x| x + h as f64).collect();
                let tab = (sig > 0.0 && KnotMeans::size(&kxe, next, sig) as u64 * 8 <= budget / 4)
                    .then(|| KnotMeans::new(&kxe, next, sig));
                Trend::Spline { kx, kxe, tab }
            }
            Kind::Gauss => {
                let n = good_size(next) as u64;
                // the transform and the kernel's spectrum
                fits(one_set(n1, next, 8 * n + 48 * (n / 2 + 1)))?;
                let fft = RealFft::new(n as usize);
                let n = fft.len();
                let mut w = fft.scratch();
                let mut sum = 0.0;
                for k in -(h as isize)..=h as isize {
                    let v = weight(k as f64, 0.0, sig);
                    w.real[k.rem_euclid(n as isize) as usize] = v;
                    sum += v;
                }
                fft.forward(&mut w);
                let s = 1.0 / (sum * n as f64);
                let kspec = w.spec.iter().map(|c| c * s).collect();
                Trend::Gauss { fft, kspec }
            }
        };
        let mut plan = DetrendPlan {
            n1,
            h,
            sig,
            ntap: ntap as usize,
            npass: p.npass,
            conv: p.conv,
            subtract: p.subtract,
            trend,
            threads: 1,
        };
        let per = plan.scratch_bytes().max(1);
        plan.threads = ((budget.saturating_sub(plan.table_bytes()) / per) as usize)
            .clamp(1, rayon::current_num_threads());
        Ok(plan)
    }

    pub fn n1(&self) -> usize {
        self.n1
    }

    fn table_bytes(&self) -> u64 {
        match &self.trend {
            Trend::Spline { kx, tab, .. } => {
                8 * (2 * kx.len() + tab.as_ref().map_or(0, |t| t.w.len() + 4 * t.lo.len())) as u64
            }
            Trend::Gauss { kspec, .. } => 16 * kspec.len() as u64,
        }
    }

    /// The bytes of one thread's scratch.
    fn scratch_bytes(&self) -> u64 {
        one_set(self.n1, self.n1 + 2 * self.h, 0)
            + match &self.trend {
                Trend::Spline { kx, .. } => 40 * kx.len() as u64,
                Trend::Gauss { fft, .. } => 8 * fft.len() as u64 + 32 * fft.bins() as u64,
            }
    }

    fn scratch(&self) -> Scratch {
        let nk = match &self.trend {
            Trend::Spline { kx, .. } => kx.len(),
            Trend::Gauss { .. } => 0,
        };
        Scratch {
            work: vec![0.0; self.n1],
            trend: vec![0.0; self.n1],
            total: vec![0.0; self.n1],
            ext: vec![0.0; self.n1 + 2 * self.h],
            ky: vec![0.0; nk],
            m: vec![0.0; nk],
            rhs: vec![0.0; nk],
            sub: vec![0.0; nk],
            dg: vec![0.0; nk],
            fft: match &self.trend {
                Trend::Gauss { fft, .. } => Some(fft.scratch()),
                Trend::Spline { .. } => None,
            },
        }
    }

    /// One trace: the residual into `sc.work`, the summed trend into
    /// `sc.total`.
    fn trace<T: Real>(&self, x: &[T], sc: &mut Scratch) {
        let n = self.n1;
        let mut drms = 0.0;
        for ((w, t), &v) in sc.work.iter_mut().zip(sc.total.iter_mut()).zip(x) {
            *w = v.as_();
            *t = 0.0;
            drms += *w * *w;
        }
        let drms = (drms / n as f64).sqrt();
        for _ in 0..self.npass {
            // the copy the trend is estimated from, tapered
            sc.trend.copy_from_slice(&sc.work);
            // new() holds the two tapers apart
            debug_assert!(2 * self.ntap <= n);
            let (head, tail) = sc.trend.split_at_mut(n / 2);
            let ends = head.iter_mut().zip(tail.iter_mut().rev()).take(self.ntap);
            for (i, (a, b)) in ends.enumerate() {
                let w = 0.5
                    * (1.0 - (std::f64::consts::PI * (i as f64 + 0.5) / self.ntap as f64).cos());
                *a *= w;
                *b *= w;
            }
            extend_ends(&sc.trend, self.h, &mut sc.ext);
            match &self.trend {
                Trend::Spline { kx, kxe, tab } => {
                    for (k, (y, &c)) in sc.ky.iter_mut().zip(kxe).enumerate() {
                        *y = match tab {
                            Some(t) => t.mean(&sc.ext, k),
                            None => mean_at(&sc.ext, c, self.sig),
                        };
                    }
                    natural_spline(
                        kx,
                        &sc.ky,
                        &mut sc.trend,
                        &mut sc.m,
                        &mut sc.rhs,
                        &mut sc.sub,
                        &mut sc.dg,
                    );
                }
                Trend::Gauss { fft, kspec } => {
                    let w = sc
                        .fft
                        .as_mut()
                        .expect("a gauss plan's scratch has its transform");
                    fft.load(w, &sc.ext);
                    fft.forward(w);
                    w.spec.iter_mut().zip(kspec).for_each(|(a, k)| *a *= k);
                    fft.inverse(w);
                    sc.trend.copy_from_slice(&w.real[self.h..self.h + n]);
                }
            }
            let mut trms = 0.0;
            for ((w, t), &d) in sc.work.iter_mut().zip(sc.total.iter_mut()).zip(&sc.trend) {
                *w -= d;
                *t += d;
                trms += d * d;
            }
            let trms = (trms / n as f64).sqrt();
            if self.conv > 0.0 && drms > 0.0 && trms / drms < self.conv {
                break;
            }
        }
    }

    /// Detrend every whole trace of `data` in place: the residual, or the
    /// trend when the plan does not subtract; with `trend`, the trend is
    /// written there too. The traces are shared among as many threads as
    /// the budget allows, each with one scratch set, and the result is the
    /// same at any thread count.
    pub fn apply<T: Real>(&self, data: &mut [T], trend: Option<&mut [T]>) -> Result<()> {
        let n1 = self.n1;
        if !data.len().is_multiple_of(n1) {
            bail!("{} samples are not whole traces of {n1}", data.len());
        }
        let ntr = data.len() / n1;
        if ntr == 0 {
            return Ok(());
        }
        let group = ntr.div_ceil(self.threads.min(ntr)) * n1;
        let one = |d: &mut [T], t: Option<&mut [T]>| {
            let mut sc = self.scratch();
            // the trend's traces, as many as the data's
            let mut t = t.map(|t| t.chunks_mut(n1));
            for row in d.chunks_mut(n1) {
                self.trace(row, &mut sc);
                let keep = if self.subtract { &sc.work } else { &sc.total };
                row.iter_mut()
                    .zip(keep)
                    .for_each(|(r, &v)| *r = T::of_f64(v));
                if let Some(trow) = t.as_mut().and_then(Iterator::next) {
                    trow.iter_mut()
                        .zip(&sc.total)
                        .for_each(|(r, &v)| *r = T::of_f64(v));
                }
            }
        };
        match trend {
            Some(t) => {
                if t.len() != data.len() {
                    bail!(
                        "the trend holds {} samples for {} of data",
                        t.len(),
                        data.len()
                    );
                }
                data.par_chunks_mut(group)
                    .zip(t.par_chunks_mut(group))
                    .for_each(|(d, t)| one(d, Some(t)));
            }
            None => data.par_chunks_mut(group).for_each(|d| one(d, None)),
        }
        Ok(())
    }
}

/// The natural cubic spline through `(x[k], y[k])` evaluated at every
/// sample `0..out.len()`; the rest are scratch of `x.len()`.
fn natural_spline(
    x: &[f64],
    y: &[f64],
    out: &mut [f64],
    m: &mut [f64],
    rhs: &mut [f64],
    sub: &mut [f64],
    dg: &mut [f64],
) {
    let nk = x.len();
    m[0] = 0.0;
    m[nk - 1] = 0.0;
    if nk > 2 {
        // the tridiagonal system in the second derivatives
        for k in 1..nk - 1 {
            let (h0, h1) = (x[k] - x[k - 1], x[k + 1] - x[k]);
            dg[k] = 2.0 * (h0 + h1);
            sub[k] = h1;
            rhs[k] = 6.0 * ((y[k + 1] - y[k]) / h1 - (y[k] - y[k - 1]) / h0);
        }
        for k in 2..nk - 1 {
            let f = (x[k] - x[k - 1]) / dg[k - 1];
            dg[k] -= f * sub[k - 1];
            rhs[k] -= f * rhs[k - 1];
        }
        m[nk - 2] = rhs[nk - 2] / dg[nk - 2];
        for k in (1..nk - 2).rev() {
            m[k] = (rhs[k] - sub[k] * m[k + 1]) / dg[k];
        }
    }
    let mut k = 0;
    for (i, o) in out.iter_mut().enumerate() {
        let t = i as f64;
        while k < nk - 2 && t > x[k + 1] {
            k += 1;
        }
        let h = x[k + 1] - x[k];
        let (a, b) = (x[k + 1] - t, t - x[k]);
        *o = m[k] * a * a * a / (6.0 * h)
            + m[k + 1] * b * b * b / (6.0 * h)
            + (y[k] / h - m[k] * h / 6.0) * a
            + (y[k + 1] / h - m[k + 1] * h / 6.0) * b;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    fn spline(knot: f64, smooth: Option<f64>) -> Params {
        Params {
            knot: Some(pos(knot)),
            smooth,
            ..Params::default()
        }
    }

    fn gauss(smooth: f64) -> Params {
        Params {
            kind: Kind::Gauss,
            smooth: Some(smooth),
            ..Params::default()
        }
    }

    const BIG: u64 = 1 << 30;

    #[test]
    fn a_line_comes_off_exactly_ends_included() {
        let n = 600;
        let line: Vec<f64> = (0..n).map(|i| 0.01 * i as f64 * 0.5 + 3.0).collect();
        for p in [
            spline(30.0, Some(15.0)),
            spline(7.0, None),
            spline(3.0, Some(0.0)),
            spline(8.65, Some(0.0)),
            gauss(15.0),
        ] {
            let mut v = line.clone();
            DetrendPlan::new(n, pos(0.5), &p, BIG)
                .unwrap()
                .apply(&mut v, None)
                .unwrap();
            let worst = v.iter().fold(0.0f64, |a, &b| a.max(b.abs()));
            assert!(worst < 1e-9, "{p:?}: {worst}");
        }
    }

    #[test]
    fn the_running_mean_is_the_direct_sum_over_the_extended_trace() {
        let n = 97;
        let x: Vec<f64> = (0..n)
            .map(|i| ((i * 37 % 11) as f64).sin() + 0.1 * i as f64)
            .collect();
        let (sig, h) = (4.0, 12usize);
        let mut ext = vec![0.0; n + 2 * h];
        extend_ends(&x, h, &mut ext);
        let want: Vec<f64> = (0..n)
            .map(|i| {
                let (mut ws, mut vs) = (0.0, 0.0);
                for k in -(h as isize)..=h as isize {
                    let w = weight(k as f64, 0.0, sig);
                    ws += w;
                    vs += w * ext[((i + h) as isize - k) as usize];
                }
                x[i] - vs / ws
            })
            .collect();
        let mut v = x.clone();
        DetrendPlan::new(n, pos(1.0), &gauss(4.0), BIG)
            .unwrap()
            .apply(&mut v, None)
            .unwrap();
        for (a, b) in v.iter().zip(&want) {
            assert!((a - b).abs() < 1e-12, "{a} {b}");
        }
    }

    #[test]
    fn the_trend_and_the_residual_add_to_the_input() {
        let n = 200;
        let x: Vec<f32> = (0..2 * n)
            .map(|i| (i as f32 * 0.07).sin() * 3.0 + (i % 7) as f32 * 0.1)
            .collect();
        for p in [spline(10.0, None), gauss(6.0)] {
            let mut res = x.clone();
            let mut tr = vec![0.0f32; x.len()];
            let plan = DetrendPlan::new(
                n,
                pos(1.0),
                &Params {
                    npass: 3,
                    ..p.clone()
                },
                BIG,
            )
            .unwrap();
            plan.apply(&mut res, Some(&mut tr)).unwrap();
            let mut only = x.clone();
            let p2 = Params {
                npass: 3,
                subtract: false,
                ..p
            };
            DetrendPlan::new(n, pos(1.0), &p2, BIG)
                .unwrap()
                .apply(&mut only, None)
                .unwrap();
            assert_eq!(only, tr);
            for ((a, b), c) in res.iter().zip(&tr).zip(&x) {
                assert!((a + b - c).abs() < 1e-5);
            }
        }
    }

    #[test]
    fn traces_are_detrended_alone_at_any_thread_count() {
        let n = 64;
        let x: Vec<f64> = (0..5 * n)
            .map(|i| ((i * 13 % 17) as f64) + 0.02 * (i % n) as f64)
            .collect();
        let p = Params {
            npass: 2,
            ..spline(9.0, Some(3.3))
        };
        let mut all = x.clone();
        DetrendPlan::new(n, pos(1.0), &p, BIG)
            .unwrap()
            .apply(&mut all, None)
            .unwrap();
        // one thread: a budget of a single scratch set
        let mut one = x.clone();
        let big = DetrendPlan::new(n, pos(1.0), &p, BIG).unwrap();
        let plan =
            DetrendPlan::new(n, pos(1.0), &p, big.table_bytes() + big.scratch_bytes()).unwrap();
        assert_eq!(plan.threads, 1);
        plan.apply(&mut one, None).unwrap();
        assert_eq!(all, one);
        for (k, row) in x.chunks(n).enumerate() {
            let mut r = row.to_vec();
            DetrendPlan::new(n, pos(1.0), &p, BIG)
                .unwrap()
                .apply(&mut r, None)
                .unwrap();
            assert_eq!(r, all[k * n..][..n]);
        }
    }

    #[test]
    fn the_table_and_the_weights_made_as_it_goes_agree() {
        let n = 300;
        let x: Vec<f64> = (0..n)
            .map(|i| (i as f64 * 0.05).cos() * 2.0 + (i % 5) as f64)
            .collect();
        // a knot at whole samples (shared row) and one between them (rows of their own)
        for knot in [20.0, 13.7] {
            let p = spline(knot, Some(6.0));
            let (mut a, mut b) = (x.clone(), x.clone());
            DetrendPlan::new(n, pos(1.0), &p, BIG)
                .unwrap()
                .apply(&mut a, None)
                .unwrap();
            let mut plan = DetrendPlan::new(n, pos(1.0), &p, BIG).unwrap();
            let Trend::Spline { tab, .. } = &mut plan.trend else {
                unreachable!()
            };
            assert!(tab.take().is_some());
            plan.apply(&mut b, None).unwrap();
            for (u, v) in a.iter().zip(&b) {
                assert!((u - v).abs() < 1e-12, "{knot}: {u} {v}");
            }
        }
    }

    #[test]
    fn a_narrow_mean_between_samples_takes_the_nearest_sample() {
        // weights far below the smallest double at every sample: the
        // nearest one still counts, where they once summed to 0 and the
        // knot read 0
        let v: Vec<f64> = (0..20).map(|i| 10.0 + i as f64).collect();
        assert_eq!(mean_at(&v, 13.7, 0.005), v[14]);
        assert_eq!(mean_at(&v, 13.2, 0.005), v[13]);
        let m = KnotMeans::new(&[13.7, 4.0], v.len(), 0.005);
        assert_eq!(m.mean(&v, 0), v[14]);
        assert_eq!(m.mean(&v, 1), v[4]);
    }

    #[test]
    fn a_running_mean_takes_a_trace_shorter_than_its_reach() {
        // a line comes off whole, a lone sample included, and the right
        // end is extended as well as the left
        for n in 1..8 {
            for s in [0.5, 2.0] {
                let mut v: Vec<f64> = (0..n).map(|i| 3.5 - 0.25 * i as f64).collect();
                DetrendPlan::new(n, pos(1.0), &gauss(s), BIG)
                    .unwrap()
                    .apply(&mut v, None)
                    .unwrap();
                assert!(v.iter().all(|r| r.abs() < 1e-12), "n={n} s={s}: {v:?}");
            }
        }
    }

    #[test]
    fn refusals() {
        let e = |n: usize, d: f64, p: Params| {
            DetrendPlan::new(n, pos(d), &p, BIG)
                .err()
                .unwrap()
                .to_string()
        };
        assert!(
            e(10, 1.0, spline(20.0, Some(0.0)))
                .contains("a trace of 9 is shorter than two knots at --knot=20")
        );
        assert!(e(10, 1.0, Params::default()).contains("needs --knot"));
        assert!(
            e(
                10,
                1.0,
                Params {
                    kind: Kind::Gauss,
                    ..Params::default()
                }
            )
            .contains("needs --smooth positive")
        );
        assert!(e(10, 1.0, gauss(0.0)).contains("needs --smooth positive"));
        assert!(
            e(
                10,
                1.0,
                Params {
                    conv: f64::INFINITY,
                    ..spline(2.0, None)
                }
            )
            .contains("--conv=inf is not finite")
        );
        assert!(
            e(
                10,
                1.0,
                Params {
                    npass: 0,
                    ..spline(2.0, None)
                }
            )
            .contains("--npass must be at least 1")
        );
        assert!(
            e(
                10,
                1.0,
                Params {
                    taper: 6.0,
                    ..spline(2.0, None)
                }
            )
            .contains("--taper covers more")
        );
        assert!(e(1, 1.0, spline(2.0, None)).contains("at least two samples"));
        assert!(e(10, 2.0, gauss(5e-324)).contains("is no width at d1=2"));
        assert!(e(10, 1.0, spline(0.5, None)).contains("closer than a sample"));
        assert!(e(10, 1.0, gauss(1e300)).contains("reaches further"));
        // a wide --smooth that memory could count but the budget can't hold
        for p in [gauss(1e9), spline(2.0, Some(1e9))] {
            let m = DetrendPlan::new(10, pos(1.0), &p, 1 << 30)
                .err()
                .unwrap()
                .to_string();
            assert!(
                m.contains("--smooth=1000000000 extends each trace to 6000000010 samples"),
                "{m}"
            );
            assert!(
                m.contains("give a smaller --smooth or a larger --mem"),
                "{m}"
            );
        }
        // a knot spacing of exactly d1 puts a knot on every sample
        assert!(DetrendPlan::new(10, pos(1.0), &spline(1.0, None), BIG).is_ok());
    }
}
