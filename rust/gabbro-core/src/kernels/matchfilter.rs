// matchfilter: the Wiener matching filter that takes one gather to
// another, as a source wavelet from recorded and modelled traces.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/matchfilter/main.c; the sums over the trace
// pairs are made a fixed number of pairs at a time in parallel and added
// in order, where C adds them one pair at a time, and the default padded
// length is fft::good_size's rather than C's next length of factors 2 to
// 11.

//! W(f) = sum_i conj(G_i) D_i / (sum_i |G_i|^2 + eps <sum_i |G_i|^2>),
//! the sums over the trace pairs and <> the mean over the band from fmin
//! to fmax, and the filter w its inverse transform at the lags asked for,
//! tapered by a cosine at each end.

use std::f64::consts::PI;

use rayon::prelude::*;

use super::fft::{Complex, RealFft, RealScratch, SCRATCH_ROWS, SHARED_ROWS, good_size};
use crate::token;
use crate::{Error, Positive, Real, Result, bail, mem};

/// What the filter is asked: the damping, the band its mean power is
/// taken over, the lags written and their taper (seconds), the padded
/// length, and whether each trace is divided by its own norm first. A
/// bound left out is the whole range.
#[derive(Debug, Clone, PartialEq)]
pub struct Params {
    pub eps: f64,
    pub fmin: f64,
    pub fmax: Option<f64>,
    pub tmin: Option<f64>,
    pub tmax: Option<f64>,
    pub taper: f64,
    pub nfft: Option<usize>,
    pub norm: bool,
}

impl Default for Params {
    fn default() -> Params {
        Params {
            eps: 0.01,
            fmin: 0.0,
            fmax: None,
            tmin: None,
            tmax: None,
            taper: 0.0,
            nfft: None,
            norm: false,
        }
    }
}

/// The filter's plan for gathers of `n1` samples at `d1`: the transform,
/// the band, the lags and the taper, every one checked.
pub struct Plan {
    n1: usize,
    fft: RealFft,
    df: f64,
    eps: f64,
    band: (f64, f64),
    jmin: i64,
    nlag: usize,
    ntap: usize,
    norm: bool,
}

/// The sums over some trace pairs at every bin, how many pairs they span,
/// and how many of those held samples in both gathers.
struct Part {
    num: Vec<Complex<f64>>,
    den: Vec<f64>,
    pairs: usize,
    used: usize,
}

impl Part {
    fn new(nc: usize) -> Part {
        Part {
            num: vec![Complex::new(0.0, 0.0); nc],
            den: vec![0.0; nc],
            pairs: 0,
            used: 0,
        }
    }

    fn add(&mut self, o: &Part) {
        for (a, b) in self.num.iter_mut().zip(&o.num) {
            *a += b;
        }
        for (a, b) in self.den.iter_mut().zip(&o.den) {
            *a += b;
        }
        self.pairs += o.pairs;
        self.used += o.used;
    }
}

/// The running sums over the trace pairs: those of every whole group of
/// [`PAIRS`] pairs so far, added in order, and the group still open.
pub struct Sums {
    done: Part,
    open: Part,
}

impl Sums {
    /// The open group added to the rest.
    fn close(&mut self) {
        self.done.add(&self.open);
        self.open.num.fill(Complex::new(0.0, 0.0));
        self.open.den.fill(0.0);
        self.open.pairs = 0;
        self.open.used = 0;
    }
}

/// Trace pairs summed together, from the first trace on, before the
/// groups are added in order: a fixed number, so the sums are the same on
/// any number of threads and whatever the blocks the traces come in.
const PAIRS: usize = 16;

/// Groups in flight at once on each thread, the most partial sums held.
const WAVE: usize = 2;

/// Rows of `nf` doubles the filter holds: on each thread two transforms'
/// scratch ([`SCRATCH_ROWS`] each) and [`WAVE`] groups' sums (1.5 rows
/// each), and once the plans ([`SHARED_ROWS`]) and the running sums.
fn rows(workers: usize) -> f64 {
    (workers * 2 * SCRATCH_ROWS) as f64 + 1.5 * (workers * WAVE) as f64 + SHARED_ROWS + 2.0 * 1.5
}

impl Params {
    /// The plan for gathers of `n1` samples at `d1`, refused where an
    /// option is out of its range or the transform's buffers do not fit
    /// `budget` bytes.
    pub fn plan(&self, n1: usize, d1: Positive, budget: u64) -> Result<Plan> {
        let d1 = d1.get();
        if n1 < 2 {
            bail!("a gather needs time on axis 1, two samples or more");
        }
        let nf = match self.nfft {
            None => good_size(2 * n1),
            Some(nf) if nf + 1 < 2 * n1 => bail!(
                "--nfft is the padded length of the transform, at least {} (twice the trace's {n1} samples less \
                 one), so that no lag wraps",
                2 * n1 - 1
            ),
            Some(nf) => nf,
        };
        let workers = rayon::current_num_threads();
        let bytes = rows(workers) * nf as f64 * size_of::<f64>() as f64;
        let room = budget.min(isize::MAX as u64) as f64;
        if bytes > room {
            return Err(Error::out_of_memory(format!(
                "the transform of {nf} samples needs about {} GB of buffers on {workers} thread{}, more than the {} \
                 GB budget; give a larger --mem (gigabytes){}",
                mem::gigabytes(bytes, true),
                if workers == 1 { "" } else { "s" },
                mem::gigabytes(room, false),
                if self.nfft.is_some() {
                    " or a smaller --nfft"
                } else {
                    ""
                }
            )));
        }
        let nc = nf / 2 + 1;
        let df = 1.0 / (nf as f64 * d1);
        let fmax = self.fmax.unwrap_or(df * (nc - 1) as f64);
        let span = d1 * (n1 - 1) as f64;
        let (tmin, tmax) = (self.tmin.unwrap_or(-span), self.tmax.unwrap_or(span));
        if self.eps.is_nan() || self.eps < 0.0 {
            bail!("--eps must not be negative: 0 divides by the green's functions' power alone");
        }
        if fmax.is_nan() || self.fmin.is_nan() || fmax <= self.fmin || self.fmin < 0.0 {
            bail!(
                "--fmin and --fmax give the band whose mean power --eps scales, --fmin from 0 and below --fmax"
            );
        }
        let (jmin, jmax) = ((tmin / d1).round(), (tmax / d1).round());
        let reach = (n1 - 1) as f64;
        if jmax.is_nan() || jmin.is_nan() || jmax < jmin || jmin < -reach || jmax > reach {
            bail!(
                "--tmin and --tmax give the lags written, --tmin at or below --tmax, within the {} s each way that \
                 traces of {n1} samples hold",
                token::double(span)
            );
        }
        let (jmin, jmax) = (jmin as i64, jmax as i64);
        let nlag = (jmax - jmin + 1) as usize;
        let ntap = (self.taper / d1).round();
        if self.taper.is_nan() || self.taper < 0.0 || 2.0 * ntap > nlag as f64 {
            bail!(
                "--taper is the length of the cosine at each end of the window, from 0 to half of it"
            );
        }
        Ok(Plan {
            n1,
            fft: RealFft::new(nf),
            df,
            eps: self.eps,
            band: (self.fmin, fmax),
            jmin,
            nlag,
            ntap: ntap as usize,
            norm: self.norm,
        })
    }
}

impl Plan {
    /// How many lags the filter holds.
    pub fn nlag(&self) -> usize {
        self.nlag
    }

    /// The first lag, in samples.
    pub fn jmin(&self) -> i64 {
        self.jmin
    }

    /// The bins of W and their step in frequency.
    pub fn bins(&self) -> (usize, f64) {
        (self.fft.bins(), self.df)
    }

    /// Sums of no pairs.
    pub fn sums(&self) -> Sums {
        let nc = self.fft.bins();
        Sums {
            done: Part::new(nc),
            open: Part::new(nc),
        }
    }

    /// The pairs of traces of `d` (recorded) and `g` (modelled), `n1`
    /// samples each, added to `part` one at a time. A pair with a trace of
    /// no samples or one not finite is left out.
    fn pairs<T: Real, U: Real>(
        &self,
        part: &mut Part,
        (wd, wg): &mut (RealScratch, RealScratch),
        d: &[T],
        g: &[U],
    ) {
        let n1 = self.n1;
        let norm = |x: &[f64]| x.iter().map(|v| v * v).sum::<f64>().sqrt();
        for (d, g) in d.chunks_exact(n1).zip(g.chunks_exact(n1)) {
            part.pairs += 1;
            self.fft.load(wd, d);
            self.fft.load(wg, g);
            let (dn, gn) = (norm(&wd.real[..n1]), norm(&wg.real[..n1]));
            if !(dn > 0.0 && gn > 0.0 && dn.is_finite() && gn.is_finite()) {
                continue;
            }
            if self.norm {
                wd.real[..n1].iter_mut().for_each(|v| *v /= dn);
                wg.real[..n1].iter_mut().for_each(|v| *v /= gn);
            }
            self.fft.forward(wd);
            self.fft.forward(wg);
            for (((nu, de), dk), gk) in part
                .num
                .iter_mut()
                .zip(&mut part.den)
                .zip(&wd.spec)
                .zip(&wg.spec)
            {
                *nu += gk.conj() * dk;
                *de += gk.norm_sqr();
            }
            part.used += 1;
        }
    }

    /// The next pairs of traces of `d` (recorded) and `g` (modelled), `n1`
    /// samples each, added to `sums`: the open group is filled first, then
    /// whole groups are summed in parallel and added in order, and what is
    /// left opens the next group.
    ///
    /// # Panics
    ///
    /// If `d` and `g` differ in length or hold a partial trace.
    pub fn add<T: Real, U: Real>(&self, sums: &mut Sums, d: &[T], g: &[U]) {
        let n1 = self.n1;
        assert_eq!(
            d.len(),
            g.len(),
            "recorded and modeled traces of two lengths"
        );
        assert!(d.len().is_multiple_of(n1), "a partial trace");
        let npairs = d.len() / n1;
        let head = ((PAIRS - sums.open.pairs) % PAIRS).min(npairs);
        if head > 0 {
            let mut w = (self.fft.scratch(), self.fft.scratch());
            self.pairs(&mut sums.open, &mut w, &d[..head * n1], &g[..head * n1]);
            if sums.open.pairs == PAIRS {
                sums.close();
            }
        }
        let (d, g) = (&d[head * n1..npairs * n1], &g[head * n1..npairs * n1]);
        let wave = n1 * PAIRS * WAVE * rayon::current_num_threads();
        for (d, g) in d.chunks(wave).zip(g.chunks(wave)) {
            let parts: Vec<Part> = d
                .par_chunks(n1 * PAIRS)
                .zip(g.par_chunks(n1 * PAIRS))
                .map_init(
                    || (self.fft.scratch(), self.fft.scratch()),
                    |w, (d, g)| {
                        let mut part = Part::new(self.fft.bins());
                        self.pairs(&mut part, w, d, g);
                        part
                    },
                )
                .collect();
            for p in parts {
                if p.pairs == PAIRS {
                    sums.done.add(&p);
                } else {
                    sums.open = p;
                }
            }
        }
    }

    /// The filter at the lags asked for, tapered, and W, from the sums of
    /// every pair; refused when no pair held samples, or the band holds
    /// no bin or no power.
    pub fn finish(&self, mut sums: Sums) -> Result<(Vec<f64>, Vec<Complex<f64>>)> {
        sums.close();
        let s = sums.done;
        if s.used == 0 {
            bail!("no trace pair holds samples in both gathers, so there is nothing to match");
        }
        let (lo, hi) = self.band;
        let (total, count) = s
            .den
            .iter()
            .enumerate()
            .filter(|&(k, _)| (lo..=hi).contains(&(self.df * k as f64)))
            .fold((0.0, 0usize), |(t, c), (_, &p)| (t + p, c + 1));
        if count == 0 {
            bail!("--fmin to --fmax holds no frequency of the transform");
        }
        let mean = total / count as f64;
        if mean.is_nan() || mean <= 0.0 {
            bail!("the green's functions hold no power in --fmin to --fmax");
        }
        let w: Vec<Complex<f64>> = s
            .num
            .iter()
            .zip(&s.den)
            .map(|(nu, de)| {
                let s = de + self.eps * mean;
                if s > 0.0 {
                    nu / s
                } else {
                    Complex::new(0.0, 0.0)
                }
            })
            .collect();
        let mut scratch = self.fft.scratch();
        scratch.spec.copy_from_slice(&w);
        self.fft.inverse(&mut scratch);
        let nf = self.fft.len() as i64;
        let scale = 1.0 / nf as f64;
        let mut lags: Vec<f64> = (0..self.nlag as i64)
            .map(|k| scratch.real[(self.jmin + k).rem_euclid(nf) as usize] * scale)
            .collect();
        let (front, back) = lags.split_at_mut(self.ntap);
        for (k, (a, b)) in front.iter_mut().zip(back.iter_mut().rev()).enumerate() {
            let t = 0.5 - 0.5 * (PI * k as f64 / self.ntap as f64).cos();
            *a *= t;
            *b *= t;
        }
        Ok((lags, w))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::positive::pos;

    #[test]
    fn a_trace_and_itself_two_samples_later_give_a_spike_at_two() {
        let mut g = vec![0.0f64; 8];
        let mut d = vec![0.0f64; 8];
        g[2] = 1.0;
        d[4] = 1.0;
        let p = Params {
            eps: 0.0,
            tmin: Some(0.0),
            tmax: Some(0.012),
            ..Params::default()
        }
        .plan(8, pos(0.004), u64::MAX)
        .unwrap();
        let mut s = p.sums();
        p.add(&mut s, &d, &g);
        let (w, _) = p.finish(s).unwrap();
        let want = [0.0, 0.0, 1.0, 0.0];
        assert!(
            w.iter().zip(want).all(|(a, b)| (a - b).abs() < 1e-12),
            "{w:?}"
        );
    }

    #[test]
    fn the_sums_are_the_same_whatever_the_blocks() {
        let n1 = 20;
        let d: Vec<f64> = (0..n1 * 40)
            .map(|k| ((k * 37) % 23) as f64 - 11.0)
            .collect();
        let g: Vec<f64> = (0..n1 * 40).map(|k| ((k * 13) % 17) as f64 - 8.0).collect();
        let p = Params::default().plan(n1, pos(0.004), u64::MAX).unwrap();
        let mut whole = p.sums();
        p.add(&mut whole, &d, &g);
        let want = p.finish(whole).unwrap().0;
        for k in [1, 7, PAIRS, 23] {
            let mut parts = p.sums();
            for (dc, gc) in d.chunks(n1 * k).zip(g.chunks(n1 * k)) {
                p.add(&mut parts, dc, gc);
            }
            assert_eq!(p.finish(parts).unwrap().0, want, "blocks of {k} traces");
        }
    }

    #[test]
    fn options_out_of_range_are_refused() {
        let e = |p: Params| p.plan(200, pos(0.004), u64::MAX).err().unwrap().to_string();
        assert!(
            e(Params {
                nfft: Some(398),
                ..Params::default()
            })
            .contains("at least 399")
        );
        assert!(
            e(Params {
                eps: -1.0,
                ..Params::default()
            })
            .contains("--eps must not be negative")
        );
        assert!(
            e(Params {
                tmin: Some(0.1),
                tmax: Some(0.0),
                ..Params::default()
            })
            .contains("--tmin at or below --tmax")
        );
        assert!(
            e(Params {
                tmax: Some(1.0),
                ..Params::default()
            })
            .contains("within the 0.796 s each way")
        );
        assert!(
            e(Params {
                fmin: 50.0,
                fmax: Some(40.0),
                ..Params::default()
            })
            .contains("--fmin from 0 and below --fmax")
        );
        assert!(
            e(Params {
                taper: 1.0,
                ..Params::default()
            })
            .contains("--taper")
        );
        assert!(
            Params::default()
                .plan(1, pos(0.004), u64::MAX)
                .err()
                .unwrap()
                .to_string()
                .contains("two samples or more")
        );
        let big = Params {
            nfft: Some(1 << 30),
            ..Params::default()
        }
        .plan(200, pos(0.004), 1 << 30)
        .err()
        .unwrap();
        assert_eq!(big.kind(), crate::ErrorKind::OutOfMemory);
        assert!(big.to_string().contains("or a smaller --nfft"), "{big}");
    }

    #[test]
    #[should_panic(expected = "two lengths")]
    fn recorded_and_modeled_traces_of_two_lengths_are_a_bug() {
        let p = Params::default().plan(8, pos(0.004), u64::MAX).unwrap();
        let mut s = p.sums();
        p.add(&mut s, &[0.0f64; 16], &[0.0f64; 8]);
    }
}
