// the tools as pipeline steps: each one's options, its checks and header
// rule when started on an input, and its kernel over a block of traces (or
// the whole cube) once started.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: the checks and messages of tools/{bandpass,fft1,window,
// smooth,transp}/main.c, as the gb tools carried them.

use std::num::NonZeroUsize;

use num_complex::Complex;

use super::{Block, GatherOp, RealOp, Run, Started, Step, StepSpec, TraceRun, WholeRun};
use crate::io::dtype::{Dtype, Precision};
use crate::kernels::agc::Agc;
use crate::kernels::bandpass::{Bandpass, BandpassPlan};
use crate::kernels::clip::Clip;
use crate::kernels::deco::Deco;
use crate::kernels::dip::Dip;
use crate::kernels::dix::{self, Dix};
use crate::kernels::fft1::{forward_meta, opt_len, half_len, inverse_meta, Fft1Plan, Norm};
use crate::kernels::smooth::smooth;
use crate::kernels::stretch::{Stretch, StretchArgs};
use crate::kernels::taper::{Shape, Taper};
use crate::kernels::transp::{transp_meta, Plan, Plane};
use crate::kernels::window::{pick, window_meta, AxisSel, Win};
use crate::meta::Meta;
use crate::{bail, Error, Real, Result};

// ---- bandpass -----------------------------------------------------------------

struct BandpassSpec(Bandpass);

/// `gb bandpass`: a zero-phase Butterworth filter along axis 1.
pub fn bandpass(params: Bandpass) -> Result<Step> {
    params.validate()?;
    Ok(Box::new(BandpassSpec(params)))
}

impl StepSpec for BandpassSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            let more = if dtype.is_complex() { " (a complex spectrum already has fft1's axis to window)" } else { "" };
            bail!("bandpass filters real samples (float or double), and this input is {}{more}", dtype.name());
        }
        let Some(ax1) = m.axes.first() else { bail!("axis 1 needs at least two samples to filter") };
        // settles every refusal on the axis before the output exists
        let plan = BandpassPlan::new(ax1.n, ax1.d, &self.0)?;
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to filter");
        }
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(BandpassRun(plan))) })
    }
}

struct BandpassRun(BandpassPlan);

impl RealOp for BandpassRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v)
    }
}

impl TraceRun for BandpassRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("bandpass", self)
    }
}

// ---- fft1 ---------------------------------------------------------------------

/// Which way `fft1` goes, and the length of the transform.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fft1 {
    /// Traces to half spectra, each trace zero-padded to `n1` (the
    /// input's length by default), rounded up to a fast length with `opt`.
    Forward { n1: Option<NonZeroUsize>, opt: bool },
    /// Half spectra back to traces of `n1` samples (by default the length
    /// the forward recorded).
    Inverse { n1: Option<NonZeroUsize> },
}

struct Fft1Spec {
    dir: Fft1,
    norm: Norm,
}

/// `gb fft1`: the half spectrum of every trace, or its inverse.
pub fn fft1(dir: Fft1, norm: Norm) -> Step {
    Box::new(Fft1Spec { dir, norm })
}

impl StepSpec for Fft1Spec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let inverse = matches!(self.dir, Fft1::Inverse { .. });
        if inverse {
            if !matches!(dtype, Dtype::C32 | Dtype::C64) {
                bail!("--inv wants a complex half spectrum; this input is not complex (a forward fft1 makes one)");
            }
        } else if Precision::of(dtype).is_none() {
            bail!("fft1 transforms real samples (float or double), and this input is {} (--inv takes a complex spectrum back)", dtype.name());
        }
        let Some(ax1) = m.axes.first() else { bail!("the input has no axis 1 to transform") };
        let nin = ax1.n;
        if nin == 0 {
            bail!("the input has no axis 1 to transform");
        }
        if ax1.d.is_nan() || ax1.d <= 0.0 {
            bail!("axis 1 has no positive sampling interval (d1), so the transformed axis cannot be derived; put d1= first");
        }
        let (nfft, meta) = match self.dir {
            Fft1::Forward { n1, opt } => {
                let mut nfft = n1.map_or(nin, NonZeroUsize::get);
                if nfft < nin {
                    bail!("--n1 {nfft} is shorter than the input's {nin}: fft1 pads, it never cuts; run window first");
                }
                if opt {
                    nfft = opt_len(nfft)?;
                }
                (nfft, forward_meta(m, nfft)?)
            }
            // the forward recorded the axis it replaced, so the round trip
            // gives back the typed values; a spectrum from elsewhere is derived
            Fft1::Inverse { n1 } => inverse_meta(m, n1.map(NonZeroUsize::get))?,
        };
        if m.counts().iter().skip(1).product::<usize>() < 1 {
            bail!("the input holds no traces");
        }
        let run = Fft1Run { inverse, norm: self.norm, nin, plan: Fft1Plan::new(nfft) };
        // double stays double: a double spectrum (which an RSF writer
        // refuses, having no double complex) and a double inverse
        let double = matches!(dtype, Dtype::F64 | Dtype::C64);
        let dtype = match (inverse, double) {
            (true, false) => Dtype::F32,
            (true, true) => Dtype::F64,
            (false, false) => Dtype::C32,
            (false, true) => Dtype::C64,
        };
        Ok(Started { meta, dtype, run: Run::Trace(Box::new(run)) })
    }
}

struct Fft1Run {
    inverse: bool,
    norm: Norm,
    nin: usize,
    plan: Fft1Plan,
}

impl TraceRun for Fft1Run {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let (nfft, nc) = (self.plan.nfft(), half_len(self.plan.nfft()));
        // the sample type changes here, so each case is its own
        Ok(match (self.inverse, b) {
            (false, Block::F32(v)) => {
                let mut spec = vec![Complex::new(0.0f32, 0.0); v.len() / self.nin * nc];
                self.plan.forward_into(&v, self.nin, &mut spec, self.norm);
                Block::C32(spec)
            }
            (false, Block::F64(v)) => {
                let mut spec = vec![Complex::new(0.0f64, 0.0); v.len() / self.nin * nc];
                self.plan.forward_into(&v, self.nin, &mut spec, self.norm);
                Block::C64(spec)
            }
            (true, Block::C32(v)) => {
                let mut out = vec![0.0f32; v.len() / nc * nfft];
                self.plan.inverse_into(&v, &mut out, self.norm);
                Block::F32(out)
            }
            (true, Block::C64(v)) => {
                let mut out = vec![0.0f64; v.len() / nc * nfft];
                self.plan.inverse_into(&v, &mut out, self.norm);
                Block::F64(out)
            }
            _ => bail!("fft1 was handed samples of the wrong type"),
        })
    }
}

// ---- window -------------------------------------------------------------------

struct WindowSpec {
    sels: Vec<AxisSel>,
    squeeze: bool,
    names: Option<Vec<String>>,
}

/// `gb window`: a regular subset of every axis (`sels`, axis 1 first),
/// or with `names` the named rows of axis 1 (keyN= keys) in that order.
pub fn window(sels: Vec<AxisSel>, names: Option<Vec<String>>, squeeze: bool) -> Step {
    Box::new(WindowSpec { sels, squeeze, names })
}

impl StepSpec for WindowSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let rows: Option<Vec<usize>> = match &self.names {
            None => None,
            Some(names) => {
                if self.sels.first().is_some_and(|s| !s.is_empty()) {
                    bail!("--rows replaces the window options on axis 1");
                }
                let n1 = m.axes.first().map(|a| a.n).unwrap_or(0);
                let row = |name: &String| {
                    (1..=n1)
                        .find(|k| m.get(&format!("key{k}")).is_some_and(|v| v.to_string() == *name))
                        .map(|k| k - 1)
                        .ok_or_else(|| Error::new(format!("--rows names \"{name}\" but no key1=..key{n1}= holds it")))
                };
                Some(names.iter().map(row).collect::<Result<_>>()?)
            }
        };
        let (wins, meta) = window_meta(m, &self.sels, rows.as_deref(), self.squeeze)?;
        let run = WindowRun { nin: m.counts(), wins, rows };
        Ok(Started { meta, dtype, run: Run::Trace(Box::new(run)) })
    }
}

struct WindowRun {
    nin: Vec<usize>,
    wins: Vec<Win>,
    rows: Option<Vec<usize>>,
}

impl WindowRun {
    /// Trace g (counting from 0 over axes 2..) is kept when each of its
    /// indices is one the window takes.
    fn keeps(&self, g: usize) -> bool {
        let mut rest = g;
        self.nin.iter().zip(&self.wins).skip(1).all(|(&n, w)| {
            let i = rest % n.max(1);
            rest /= n.max(1);
            i >= w.f && (i - w.f).is_multiple_of(w.j) && (i - w.f) / w.j < w.n
        })
    }
}

/// A window over one block: which traces it keeps (by their index among
/// all traces) and which samples of each.
struct WindowBlock<'a> {
    run: &'a WindowRun,
    first: usize,
}

impl GatherOp for WindowBlock<'_> {
    fn gather<T: Copy>(&self, v: &[T], unit: usize) -> Vec<T> {
        let n1 = self.run.nin.first().copied().unwrap_or(1);
        let mut out = Vec::new();
        for (t, trace) in v.chunks_exact((n1 * unit).max(1)).enumerate() {
            if self.run.keeps(self.first + t) {
                pick(trace, unit, &self.run.wins[0], self.run.rows.as_deref(), &mut out);
            }
        }
        out
    }
}

impl TraceRun for WindowRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        Ok(b.gather(&WindowBlock { run: self, first }))
    }
}

// ---- smooth -------------------------------------------------------------------

struct SmoothSpec {
    rect: Vec<Option<NonZeroUsize>>,
    repeat: NonZeroUsize,
    along_1: bool,
}

/// `gb smooth`: triangle smoothing of radius `rect[i]` along axis i+1
/// (None where not asked). Along axis 1 alone it works trace by trace;
/// along a slower axis it needs the whole cube.
pub fn smooth_step(rect: Vec<Option<NonZeroUsize>>, repeat: NonZeroUsize) -> Step {
    let along_1 = rect.iter().skip(1).all(|r| r.is_none_or(|r| r.get() == 1));
    Box::new(SmoothSpec { rect, repeat, along_1 })
}

impl StepSpec for SmoothSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            bail!("smooth works on real samples (float or double), and this input is {}", dtype.name());
        }
        let nd = m.axes.len();
        if nd == 0 {
            bail!("the input has no axis to smooth");
        }
        if let Some(k) = self.rect.iter().skip(nd).position(Option::is_some) {
            bail!("axis {} outside the input's {nd}", nd + k + 1);
        }
        let counts = m.counts();
        if counts.iter().product::<usize>() == 0 {
            bail!("the input holds nothing to smooth");
        }
        let rect: Vec<NonZeroUsize> = (0..nd).map(|i| self.rect.get(i).copied().flatten().unwrap_or(NonZeroUsize::MIN)).collect();
        let run = SmoothRun { counts, rect, repeat: self.repeat };
        let run = if self.along_1 { Run::Trace(Box::new(run)) } else { Run::Whole(Box::new(run)) };
        Ok(Started { meta: m.clone(), dtype, run })
    }
}

struct SmoothRun {
    counts: Vec<usize>,
    rect: Vec<NonZeroUsize>,
    repeat: NonZeroUsize,
}

/// Smoothing of samples laid out as `shape` (axis 1 first).
struct SmoothOp<'a> {
    shape: &'a [usize],
    rect: &'a [NonZeroUsize],
    repeat: NonZeroUsize,
}

impl RealOp for SmoothOp<'_> {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        smooth(v, self.shape, self.rect, self.repeat)
    }
}

impl TraceRun for SmoothRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        // along axis 1 only: this block's traces as a cube of two axes
        let n1 = self.counts[0].max(1);
        let shape = [n1, b.len() / n1];
        b.apply_real("smooth", &SmoothOp { shape: &shape, rect: &[self.rect[0], NonZeroUsize::MIN], repeat: self.repeat })
    }
}

impl WholeRun for SmoothRun {
    fn run(&self, b: Block) -> Result<Block> {
        b.apply_real("smooth", &SmoothOp { shape: &self.counts, rect: &self.rect, repeat: self.repeat })
    }
}

// ---- transp -------------------------------------------------------------------

struct TranspSpec {
    plane: Plane,
}

/// `gb transp`: the swap `plane`; the whole cube at once.
pub fn transp_step(plane: Plane) -> Step {
    Box::new(TranspSpec { plane })
}

impl StepSpec for TranspSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let mut counts = m.counts();
        counts.resize(counts.len().max(self.plane.hi()), 1);
        if counts.iter().product::<usize>() == 0 || dtype.size() == 0 {
            bail!("the input holds nothing to move");
        }
        let run = TranspRun { plane: self.plane, counts };
        Ok(Started { meta: transp_meta(m, self.plane), dtype, run: Run::Whole(Box::new(run)) })
    }
}

struct TranspRun {
    plane: Plane,
    counts: Vec<usize>,
}

impl WholeRun for TranspRun {
    fn run(&self, b: Block) -> Result<Block> {
        // straight into a typed output, so the cube is held twice (in and
        // out), not three times
        let mut out = b.zeroed_like();
        Plan::new(&self.counts, self.plane).transpose_into(b.bytes(), out.bytes_mut(), b.esize());
        Ok(out)
    }
}

// ---- the tools of one real input, sample by sample -----------------------------

/// The refusal of a tool that works on real samples alone.
fn real_only(tool: &str, dtype: Dtype) -> Result<()> {
    if Precision::of(dtype).is_none() {
        bail!("{tool} works on real samples (float or double), and this input is {}", dtype.name());
    }
    Ok(())
}

// ---- clip ---------------------------------------------------------------------

struct ClipSpec(Clip);

/// `gb clip`: every sample held to a range, on one side or both.
pub fn clip(c: Clip) -> Result<Step> {
    c.validate()?;
    Ok(Box::new(ClipSpec(c)))
}

impl StepSpec for ClipSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("clip", dtype)?;
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to clip");
        }
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(ClipRun(self.0))) })
    }
}

struct ClipRun(Clip);

impl RealOp for ClipRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v);
        Ok(())
    }
}

impl TraceRun for ClipRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("clip", self)
    }
}

// ---- dix ----------------------------------------------------------------------

struct DixSpec {
    inverse: bool,
}

/// `gb dix`: interval velocity from rms velocity along axis 1, or with
/// `inverse` back.
pub fn dix(inverse: bool) -> Step {
    Box::new(DixSpec { inverse })
}

impl StepSpec for DixSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("dix", dtype)?;
        let Some(ax1) = m.axes.first().filter(|a| a.n >= 1) else { bail!("the input has no axis 1 to invert along") };
        if ax1.d.is_nan() || ax1.d <= 0.0 {
            bail!("axis 1 has no positive sampling interval (d1); put d1= first");
        }
        if ax1.o.is_nan() || ax1.o < 0.0 {
            bail!("the time axis starts at o1={}; Dix wants zero-offset time, at or after zero", dix::num(ax1.o));
        }
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to invert");
        }
        let run = Dix { n1: ax1.n, o: ax1.o, d: ax1.d, inverse: self.inverse };
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(DixRun(run))) })
    }
}

struct DixRun(Dix);

/// Dix over one block, whose first trace is `first` among all of them.
struct DixBlock<'a>(&'a Dix, usize);

impl RealOp for DixBlock<'_> {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v, self.1)
    }
}

impl TraceRun for DixRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        b.apply_real("dix", &DixBlock(&self.0, first))
    }
}

// ---- taper --------------------------------------------------------------------

struct TaperSpec {
    shape: Shape,
    lens: Vec<Option<i64>>,
    beg: bool,
    end: bool,
}

/// `gb taper`: `lens[k]` samples at the ends of axis k+1 (None where not
/// asked) tapered with `shape`, at the near end with `beg` and the far
/// end with `end`. Each sample's weights depend on its own indices, so
/// the traces stream through whatever axes are tapered.
pub fn taper(shape: Shape, lens: Vec<Option<i64>>, beg: bool, end: bool) -> Result<Step> {
    if !beg && !end {
        bail!("--no-beg --no-end tapers nothing");
    }
    Ok(Box::new(TaperSpec { shape, lens, beg, end }))
}

impl StepSpec for TaperSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("taper", dtype)?;
        let counts = m.counts();
        let nd = counts.len();
        if let Some(k) = self.lens.iter().skip(nd).position(Option::is_some) {
            bail!("axis {} outside the input's {nd}", nd + k + 1);
        }
        let mut lens = vec![0usize; nd];
        for (k, (&len, &n)) in self.lens.iter().zip(&counts).enumerate() {
            let Some(len) = len else { continue };
            let ax = k + 1;
            if len < 0 {
                bail!("--len={ax}={len} must not be negative");
            }
            if len as u64 > n as u64 {
                bail!("--len={ax}={len} reaches past the axis, which holds {n} samples");
            }
            lens[k] = len as usize;
        }
        if lens.iter().all(|&l| l == 0) {
            bail!("no --len names an axis to taper");
        }
        if counts.iter().product::<usize>() == 0 {
            bail!("the input holds nothing to taper");
        }
        let run = TaperRun(Taper::new(self.shape, &counts, &lens, self.beg, self.end));
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(run)) })
    }
}

struct TaperRun(Taper);

/// The taper over one block, whose first trace is `first` among all of them.
struct TaperBlock<'a>(&'a Taper, usize);

impl RealOp for TaperBlock<'_> {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v, self.1);
        Ok(())
    }
}

impl TraceRun for TaperRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        b.apply_real("taper", &TaperBlock(&self.0, first))
    }
}

// ---- agc ----------------------------------------------------------------------

struct AgcSpec {
    rect: Vec<Option<NonZeroUsize>>,
    level: f64,
}

/// `gb agc`: every sample scaled to the rms `level` over its box, of
/// half-width `rect[k] - 1` on axis k+1 (None where not asked). With a
/// box on axis 1 alone it works trace by trace; with one on a slower
/// axis the step needs the whole cube (`gb agc` itself streams it, see
/// [`agc_kernel`]).
pub fn agc(rect: Vec<Option<NonZeroUsize>>, level: f64) -> Step {
    Box::new(AgcSpec { rect, level })
}

/// The gain `gb agc` makes of an input of header `m` and type `dtype`,
/// every refusal made: a type it does not take, a box on an axis the
/// input lacks or wider than its axis, no box wider than one sample, and
/// an empty input.
pub fn agc_kernel(rect: &[Option<NonZeroUsize>], level: f64, m: &Meta, dtype: Dtype) -> Result<Agc> {
    real_only("agc", dtype)?;
    let counts = m.counts();
    let nd = counts.len();
    if let Some(k) = rect.iter().skip(nd).position(Option::is_some) {
        bail!("axis {} outside the input's {nd}", nd + k + 1);
    }
    let rect: Vec<usize> = (0..nd).map(|k| rect.get(k).copied().flatten().map_or(1, NonZeroUsize::get)).collect();
    for (k, (&r, &n)) in rect.iter().zip(&counts).enumerate() {
        let width = 2 * r as u128 - 1;
        if width > n as u128 {
            bail!("--rect={}={r} puts a {width}-sample window on an axis of {n}", k + 1);
        }
    }
    if rect.iter().all(|&r| r < 2) {
        bail!("no --rect is 2 or more, so the window is one sample and the output would be all --level");
    }
    if counts.iter().product::<usize>() == 0 {
        bail!("the input holds nothing to gain");
    }
    Ok(Agc::new(&counts, &rect, level))
}

impl StepSpec for AgcSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let a = agc_kernel(&self.rect, self.level, m, dtype)?;
        let run = if a.along_1() { Run::Trace(Box::new(AgcRun(a))) } else { Run::Whole(Box::new(AgcRun(a))) };
        Ok(Started { meta: m.clone(), dtype, run })
    }
}

struct AgcRun(Agc);

impl RealOp for AgcRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.traces(v);
        Ok(())
    }
}

impl TraceRun for AgcRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("agc", self)
    }
}

impl WholeRun for AgcRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.0.whole(&v)?),
            Block::F64(v) => Block::F64(self.0.whole(&v)?),
            _ => bail!("agc was handed samples of the wrong type"),
        })
    }
}

// ---- stretch ------------------------------------------------------------------

struct StretchSpec(StretchArgs);

/// `gb stretch`: axis 1 resampled onto s = t^power or log t, or back.
pub fn stretch(args: StretchArgs) -> Result<Step> {
    args.validate()?;
    Ok(Box::new(StretchSpec(args)))
}

impl StepSpec for StretchSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("stretch", dtype)?;
        let (meta, plan) = self.0.plan(m)?;
        Ok(Started { meta, dtype, run: Run::Trace(Box::new(StretchRun(plan))) })
    }
}

struct StretchRun(Stretch);

impl TraceRun for StretchRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let (nin, nout) = (self.0.nin(), self.0.nout());
        Ok(match b {
            Block::F32(v) => {
                let mut out = vec![0.0f32; v.len() / nin * nout];
                self.0.apply(&v, &mut out);
                Block::F32(out)
            }
            Block::F64(v) => {
                let mut out = vec![0.0f64; v.len() / nin * nout];
                self.0.apply(&v, &mut out);
                Block::F64(out)
            }
            _ => bail!("stretch was handed samples of the wrong type"),
        })
    }
}

// ---- deco ---------------------------------------------------------------------

struct DecoSpec {
    deco: Deco,
    ensemble: bool,
}

/// `gb deco`: a prediction-error filter of `nf` taps at prediction
/// distance `gap`, prewhitened by `eps`, designed per trace or, with
/// `ensemble`, once from every trace (which needs the whole cube).
pub fn deco(nf: Option<i64>, gap: i64, eps: f64, ensemble: bool) -> Result<Step> {
    let Some(nf) = nf else { bail!("no --nf says how many taps the filter has") };
    if nf < 1 {
        bail!("--nf={nf} must be positive");
    }
    if gap < 1 {
        bail!("--gap={gap} must be at least 1");
    }
    if eps < 0.0 {
        bail!("--eps={} must not be negative", dix::num(eps));
    }
    let deco = Deco { nf: nf as usize, gap: gap as usize, eps };
    Ok(Box::new(DecoSpec { deco, ensemble }))
}

impl StepSpec for DecoSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("deco", dtype)?;
        let Deco { nf, gap, .. } = self.deco;
        let nin = m.axes.first().map_or(1, |a| a.n);
        let nlag = nf as u128 + gap as u128;
        if m.axes.is_empty() || (nin as u128) < nlag {
            bail!("--nf={nf} with --gap={gap} needs {nlag} lags of autocorrelation, and the traces hold only {nin} samples");
        }
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to deconvolve");
        }
        let run = DecoRun { deco: self.deco, n1: nin };
        let run = if self.ensemble { Run::Whole(Box::new(run)) } else { Run::Trace(Box::new(run)) };
        Ok(Started { meta: m.clone(), dtype, run })
    }
}

struct DecoRun {
    deco: Deco,
    n1: usize,
}

/// The filters over one block of traces, whose first is `first` among
/// all of them, or with `ensemble` one filter over the whole cube.
struct DecoBlock<'a> {
    run: &'a DecoRun,
    first: usize,
    ensemble: bool,
}

impl RealOp for DecoBlock<'_> {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        let DecoRun { deco, n1 } = self.run;
        if self.ensemble { deco.ensemble(v, *n1) } else { deco.traces(v, *n1, self.first) }
    }
}

impl TraceRun for DecoRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        b.apply_real("deco", &DecoBlock { run: self, first, ensemble: false })
    }
}

impl WholeRun for DecoRun {
    fn run(&self, b: Block) -> Result<Block> {
        b.apply_real("deco", &DecoBlock { run: self, first: 0, ensemble: true })
    }
}

// ---- dip ----------------------------------------------------------------------

struct DipSpec {
    rect1: usize,
    rect2: usize,
    niter: usize,
    p0: f64,
    pmax: f64,
}

/// `gb dip`: the local slope of every sample, in samples per trace, of
/// each panel of axes 1 and 2: `niter` smoothed Gauss-Newton passes from
/// `p0` over boxes and triangles of half-widths `rect1 - 1` and `rect2 -
/// 1`, held to |p| <= `pmax`. Each panel is the whole of its passes, so
/// the step holds the whole cube, as the C tool does.
pub fn dip(rect1: i64, rect2: i64, niter: i64, p0: f64, pmax: f64) -> Result<Step> {
    if rect1 < 1 || rect2 < 1 {
        bail!("--rect1 and --rect2 must be positive");
    }
    if niter < 1 {
        bail!("--niter must be at least 1");
    }
    for (key, v) in [("p0", p0), ("pmax", pmax)] {
        if !v.is_finite() {
            bail!("--{key}={} is not finite", dix::num(v));
        }
    }
    if pmax <= 0.0 {
        bail!("--pmax must be positive");
    }
    if p0.abs() > pmax {
        bail!("--p0={} starts outside |p| <= --pmax={}", dix::num(p0), dix::num(pmax));
    }
    Ok(Box::new(DipSpec { rect1: rect1 as usize, rect2: rect2 as usize, niter: niter as usize, p0, pmax }))
}

impl StepSpec for DipSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("dip", dtype)?;
        if m.axes.len() < 2 {
            bail!("the input has no axis 2 to estimate across");
        }
        let (n1, n2) = (m.axes[0].n, m.axes[1].n);
        if n1 < 3 {
            bail!("axis 1 needs at least three samples for the three-point shift");
        }
        if n2 < 2 {
            bail!("axis 2 needs at least two traces to predict between");
        }
        // a slope past n1-1 samples per trace steps past the whole trace
        // and reads nothing of it
        if self.p0.abs() > (n1 - 1) as f64 {
            bail!(
                "--p0={} steps past the whole trace; |p0| must be at most n1-1 = {} samples per trace",
                dix::num(self.p0),
                n1 - 1
            );
        }
        let (b1, b2) = (2 * self.rect1 as u128 - 1, 2 * self.rect2 as u128 - 1);
        if b1 > n1 as u128 || b2 > n2 as u128 {
            bail!(
                "--rect1={} --rect2={} puts a {b1} by {b2} box on a panel of {n1} by {n2}",
                self.rect1,
                self.rect2
            );
        }
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to estimate from");
        }
        let run = Dip::new(n1, n2, self.rect1, self.rect2, self.niter, self.p0, self.pmax);
        Ok(Started { meta: m.clone(), dtype, run: Run::Whole(Box::new(DipRun(run))) })
    }
}

struct DipRun(Dip);

impl WholeRun for DipRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.0.field(&v)),
            Block::F64(v) => Block::F64(self.0.field(&v)),
            _ => bail!("dip was handed samples of the wrong type"),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Axis;

    #[test]
    fn bandpass_says_what_to_do_with_a_complex_input() {
        let step = bandpass(Bandpass { flo: Some(0.1), ..Bandpass::default() }).unwrap();
        let m = Meta { axes: vec![Axis::new(64, 1.0, 0.0)], ..Meta::default() };
        let err = |d| step.start(&m, d).err().map(|e| e.to_string()).unwrap_or_default();
        assert!(err(Dtype::C64).ends_with("is complex128 (a complex spectrum already has fft1's axis to window)"), "{}", err(Dtype::C64));
        assert!(err(Dtype::I32).ends_with("is int32"), "{}", err(Dtype::I32));
    }
}
