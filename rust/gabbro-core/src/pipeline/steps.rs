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
use crate::kernels::bandpass::{Bandpass, BandpassPlan};
use crate::kernels::clip::Clip;
use crate::kernels::fft1::{forward_meta, opt_len, half_len, inverse_meta, Fft1Plan, Norm};
use crate::kernels::gain::Gain;
use crate::kernels::mask::Mask;
use crate::kernels::noise::{Draws, Noise};
use crate::kernels::reverse::{flips, reverse_meta, Reverse};
use crate::kernels::scale::{multiply, normalize, Scale};
use crate::kernels::segment::Segment;
use crate::kernels::smooth::smooth;
use crate::kernels::sort::{sort, Order};
use crate::kernels::threshold::Threshold;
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

// ---- threshold ----------------------------------------------------------------

struct ThresholdSpec(Threshold);

/// `gb threshold`: the samples with |x| below a value zeroed, the rest
/// kept (hard) or shrunk toward zero by it (soft).
pub fn threshold(t: Threshold) -> Result<Step> {
    t.validate()?;
    Ok(Box::new(ThresholdSpec(t)))
}

impl StepSpec for ThresholdSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("threshold", dtype)?;
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to threshold");
        }
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(ThresholdRun(self.0))) })
    }
}

struct ThresholdRun(Threshold);

impl RealOp for ThresholdRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v);
        Ok(())
    }
}

impl TraceRun for ThresholdRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("threshold", self)
    }
}

// ---- scale --------------------------------------------------------------------

struct ScaleSpec(Scale);

/// `gb scale`: every sample times a constant, or each block of axes 1
/// through `axis` divided by its own peak. A constant and a block of one
/// trace work trace by trace; a block of several needs the whole cube
/// here (gb scale itself streams a few blocks at a time instead).
pub fn scale(s: Scale) -> Step {
    Box::new(ScaleSpec(s))
}

/// Samples in one block of a normalization along axes 1..=axis, once
/// the input has passed [`scale`]'s checks.
pub fn scale_block(m: &Meta, axis: NonZeroUsize) -> usize {
    m.axes.iter().take(axis.get()).map(|a| a.n).product()
}

impl StepSpec for ScaleSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("scale", dtype)?;
        let run = match self.0 {
            Scale::Factor(f) => Run::Trace(Box::new(ScaleRun::Factor(f))),
            Scale::Normalize(axis) => {
                let nd = m.axes.len();
                if axis.get() > nd {
                    bail!("--axis={axis} outside the input's {nd}");
                }
                if let Some(k) = m.axes.iter().take(axis.get()).position(|a| a.n == 0) {
                    bail!("axis {} is empty, so there is no block to normalize", k + 1);
                }
                let run = ScaleRun::Normalize(scale_block(m, axis));
                if axis.get() == 1 { Run::Trace(Box::new(run)) } else { Run::Whole(Box::new(run)) }
            }
        };
        Ok(Started { meta: m.clone(), dtype, run })
    }
}

/// A scale started: the constant, or the samples in one block.
pub enum ScaleRun {
    Factor(f64),
    Normalize(usize),
}

impl RealOp for ScaleRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        match *self {
            ScaleRun::Factor(f) => multiply(v, f),
            ScaleRun::Normalize(block) => normalize(v, block),
        }
        Ok(())
    }
}

impl TraceRun for ScaleRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("scale", self)
    }
}

impl WholeRun for ScaleRun {
    fn run(&self, b: Block) -> Result<Block> {
        b.apply_real("scale", self)
    }
}

// ---- gain ---------------------------------------------------------------------

struct GainSpec(Gain);

/// `gb gain`: each sample times t^tpow exp(epow t), then raised to gpow
/// with its sign kept, trace by trace.
pub fn gain(g: Gain) -> Result<Step> {
    g.validate()?;
    Ok(Box::new(GainSpec(g)))
}

impl StepSpec for GainSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("gain", dtype)?;
        let Some(ax1) = m.axes.first().filter(|a| a.n >= 1) else {
            bail!("the input has no axis 1 to gain along");
        };
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to gain");
        }
        let run = GainRun { gain: self.0, fac: self.0.factors(ax1) };
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(run)) })
    }
}

struct GainRun {
    gain: Gain,
    fac: Vec<f64>,
}

impl RealOp for GainRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.gain.apply(&self.fac, v);
        Ok(())
    }
}

impl TraceRun for GainRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("gain", self)
    }
}

// ---- mask ---------------------------------------------------------------------

struct MaskSpec(Mask);

/// `gb mask`: an int32 one where a sample is inside the bounds and zero
/// outside, trace by trace.
pub fn mask(k: Mask) -> Result<Step> {
    k.validate()?;
    Ok(Box::new(MaskSpec(k)))
}

impl StepSpec for MaskSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("mask", dtype)?;
        Ok(Started { meta: m.clone(), dtype: Dtype::I32, run: Run::Trace(Box::new(MaskRun(self.0))) })
    }
}

struct MaskRun(Mask);

impl TraceRun for MaskRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let ones = match &b {
            Block::F32(v) => self.0.apply(v),
            Block::F64(v) => self.0.apply(v),
            _ => bail!("mask was handed samples of the wrong type"),
        };
        Ok(Block::Raw { esize: 4, bytes: ones.iter().flat_map(|k| k.to_ne_bytes()).collect() })
    }
}

// ---- reverse ------------------------------------------------------------------

struct ReverseSpec {
    which: usize,
    opt: bool,
}

/// `gb reverse`: the axes the bitmask `which` names flipped (1 is axis 1,
/// 2 is axis 2, 3 both), any sample type; with `opt` the coordinates
/// follow. Axis 1 alone flips trace by trace; any other axis needs the
/// whole cube.
pub fn reverse(which: usize, opt: bool) -> Step {
    Box::new(ReverseSpec { which, opt })
}

impl StepSpec for ReverseSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let flip = flips(self.which, m.axes.len())?;
        let counts = m.counts();
        if counts.is_empty() || counts.iter().product::<usize>() == 0 {
            bail!("the input holds nothing to flip");
        }
        let meta = reverse_meta(m, &flip, self.opt);
        let whole = flip.iter().skip(1).any(|f| *f);
        let run = ReverseRun(Reverse { counts, flip });
        let run = if whole { Run::Whole(Box::new(run)) } else { Run::Trace(Box::new(run)) };
        Ok(Started { meta, dtype, run })
    }
}

struct ReverseRun(Reverse);

impl GatherOp for ReverseRun {
    fn gather<T: Copy>(&self, v: &[T], unit: usize) -> Vec<T> {
        self.0.apply(v, unit)
    }
}

impl TraceRun for ReverseRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(b.gather(self))
    }
}

impl WholeRun for ReverseRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(b.gather(self))
    }
}

// ---- noise --------------------------------------------------------------------

struct NoiseSpec(Noise);

/// `gb noise`: seeded noise added to every sample or put in its place,
/// drawn in the samples' order, trace by trace.
pub fn noise(k: Noise) -> Result<Step> {
    k.validate()?;
    Ok(Box::new(NoiseSpec(k)))
}

impl StepSpec for NoiseSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("noise", dtype)?;
        let run = NoiseRun(std::sync::Mutex::new(Draws::new(self.0)));
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(run)) })
    }
}

/// The generator, carried from one block to the next: the draws follow
/// the samples' order, as the pipeline hands the blocks over.
struct NoiseRun(std::sync::Mutex<Draws>);

impl TraceRun for NoiseRun {
    fn block(&self, _first: usize, mut b: Block) -> Result<Block> {
        let mut draws = self.0.lock().map_err(|_| Error::new("noise's generator was poisoned"))?;
        match &mut b {
            Block::F32(v) => draws.apply(v),
            Block::F64(v) => draws.apply(v),
            _ => bail!("noise was handed samples of the wrong type"),
        }
        Ok(b)
    }
}

// ---- sort ---------------------------------------------------------------------

struct SortSpec {
    order: Order,
    absolute: bool,
}

/// `gb sort`: every value of the input sorted as one sequence (their
/// magnitudes when `absolute`), refilling the same shape; the whole cube
/// at once.
pub fn sort_step(order: Order, absolute: bool) -> Step {
    Box::new(SortSpec { order, absolute })
}

impl StepSpec for SortSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("sort", dtype)?;
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to sort");
        }
        let run = SortRun { order: self.order, absolute: self.absolute };
        Ok(Started { meta: m.clone(), dtype, run: Run::Whole(Box::new(run)) })
    }
}

struct SortRun {
    order: Order,
    absolute: bool,
}

impl RealOp for SortRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        sort(v, self.order, self.absolute);
        Ok(())
    }
}

impl WholeRun for SortRun {
    fn run(&self, b: Block) -> Result<Block> {
        b.apply_real("sort", self)
    }
}

// ---- segment ------------------------------------------------------------------

struct SegmentSpec(Segment);

/// `gb segment`: every trace cut into segments on a new axis 2, any
/// sample type, trace by trace (gb segment itself writes each trace's
/// segments as it cuts them, so an overlapping cut is never held whole).
pub fn segment(s: Segment) -> Step {
    Box::new(SegmentSpec(s))
}

impl StepSpec for SegmentSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let nd = m.axes.len();
        if nd >= crate::io::rsf::MAX_DIM {
            bail!("the input has {nd} axes, no room for the segment axis");
        }
        let meta = self.0.meta(m)?;
        let n1 = m.axes.first().map_or(1, |a| a.n);
        Ok(Started { meta, dtype, run: Run::Trace(Box::new(SegmentRun { seg: self.0, n1 })) })
    }
}

struct SegmentRun {
    seg: Segment,
    n1: usize,
}

impl GatherOp for SegmentRun {
    fn gather<T: Copy>(&self, v: &[T], unit: usize) -> Vec<T> {
        self.seg.apply(v, self.n1, unit)
    }
}

impl TraceRun for SegmentRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(b.gather(self))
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
