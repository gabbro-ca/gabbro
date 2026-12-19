// the tools as pipeline steps: each one's options, its checks and header
// rule when started on an input, and its kernel over a block of traces (or
// the whole cube) once started.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: the checks and messages of tools/{bandpass,fft1,window,
// smooth,transp}/main.c, as the gb tools carried them.

use std::num::NonZeroUsize;
use std::sync::Mutex;

use num_complex::Complex;

use super::{Block, GatherOp, RealOp, Run, Source, Started, Step, StepSpec, TraceRun, WholeRun};
use crate::io::dtype::{Dtype, Precision};
use crate::kernels::bandpass::{Bandpass, BandpassPlan};
use crate::kernels::clip::Clip;
use crate::kernels::cut::Cut;
use crate::kernels::fft1::{forward_meta, opt_len, half_len, inverse_meta, Fft1Plan, Norm};
use crate::kernels::histogram::{Histogram, Range};
use crate::kernels::pad::{move_rows, AxisPad, Pad};
use crate::kernels::quantile::{Notes, Quantile};
use crate::kernels::resamp::{Grid, Resamp};
use crate::kernels::rotate::Rotate;
use crate::kernels::smooth::smooth;
use crate::kernels::spray::{repeat_groups, Spray};
use crate::kernels::stack::{Acc, Stack};
use crate::kernels::transp::{transp_meta, Plan, Plane};
use crate::kernels::window::{pick, window_meta, AxisSel, Win};
use crate::axis::Axis;
use crate::meta::Meta;
use crate::{bail, Error, Real, Result};
use crate::kernels::gain::Gain;
use crate::kernels::mask::Mask;
use crate::kernels::noise::{Draws, Noise};
use crate::kernels::reverse::{flips, reverse_meta, Reverse};
use crate::kernels::scale::{multiply, normalize, Scale};
use crate::kernels::segment::Segment;
use crate::kernels::sort::{sort, Order};
use crate::kernels::threshold::Threshold;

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

// ---- cut ----------------------------------------------------------------------

struct CutSpec(Vec<AxisSel>);

/// `gb cut`: zero what window would keep (`sels`, axis 1 first); the
/// shape and the header stay as they are.
pub fn cut(sels: Vec<AxisSel>) -> Step {
    Box::new(CutSpec(sels))
}

impl StepSpec for CutSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("cut", dtype)?;
        let run = CutRun(Cut::new(m, &self.0)?);
        Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(run)) })
    }
}

struct CutRun(Cut);

/// The cut over one block, whose first trace is `first` among all.
struct CutBlock<'a> {
    cut: &'a Cut,
    first: usize,
}

impl RealOp for CutBlock<'_> {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.cut.apply(self.first, v);
        Ok(())
    }
}

impl TraceRun for CutRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        b.apply_real("cut", &CutBlock { cut: &self.0, first })
    }
}

// ---- pad ----------------------------------------------------------------------

struct PadSpec(Vec<AxisPad>);

/// `gb pad`: zeros before and after any axis (`asked`, axis 1 first), on
/// samples of any type.
pub fn pad(asked: Vec<AxisPad>) -> Step {
    Box::new(PadSpec(asked))
}

impl StepSpec for PadSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let pad = Pad::new(m, &self.0)?;
        let meta = pad.meta(m);
        // an input of no samples has no traces to stream, or traces of no
        // samples that a block cannot count, so its zeros come at once
        let run = if m.counts().iter().product::<usize>() == 0 {
            Run::Whole(Box::new(PadRun(pad)))
        } else {
            Run::Trace(Box::new(PadRun(pad)))
        };
        Ok(Started { meta, dtype, run })
    }
}

/// `n` zero samples of `b`'s type.
fn zeros_of(b: &Block, n: usize) -> Block {
    match b {
        Block::F32(_) => Block::F32(vec![0.0; n]),
        Block::F64(_) => Block::F64(vec![0.0; n]),
        Block::C32(_) => Block::C32(vec![Complex::new(0.0, 0.0); n]),
        Block::C64(_) => Block::C64(vec![Complex::new(0.0, 0.0); n]),
        Block::Raw { esize, .. } => Block::Raw { esize: *esize, bytes: vec![0; n * esize] },
    }
}

struct PadRun(Pad);

impl PadRun {
    /// The output traces input traces `first..first + k` (in `b`) lead
    /// to: the zero traces before them, theirs, and at the end the zero
    /// traces after the last.
    fn traces(&self, first: usize, k: usize, b: &Block) -> Block {
        let (start, end) = self.0.out_span(first, k);
        let mut out = zeros_of(b, (end - start) * self.0.nout[0]);
        self.0.place(first, b.bytes(), b.esize(), start, out.bytes_mut());
        out
    }
}

impl TraceRun for PadRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        // a trace run has samples on axis 1 (start makes it so)
        let k = b.len() / self.0.nin[0];
        Ok(self.traces(first, k, &b))
    }
}

impl WholeRun for PadRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(self.traces(0, self.0.traces_in(), &b))
    }
}

// ---- spray --------------------------------------------------------------------

struct SpraySpec(Spray);

/// `gb spray`: every sample copied along a new axis, on samples of any
/// type.
pub fn spray(s: Spray) -> Step {
    Box::new(SpraySpec(s))
}

impl StepSpec for SpraySpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.0.check(m)?;
        let n1 = m.axes.first().map_or(0, |a| a.n);
        let run = SprayRun { per: self.0.group(m), n1, n: self.0.new.n, dtype, held: Mutex::new((0, Block::empty(dtype))) };
        Ok(Started { meta: self.0.meta(m), dtype, run: Run::Trace(Box::new(run)) })
    }
}

/// The traces of a spray stream through in order: the samples below the
/// new axis are held until the last of them arrives (one trace's worth
/// when the new axis is 1 or 2, more for a slower one, the whole input
/// for a new last axis), then written `n` times.
struct SprayRun {
    per: usize,
    n1: usize,
    n: usize,
    dtype: Dtype,
    /// the next trace expected, and the samples of an unfinished group
    held: Mutex<(usize, Block)>,
}

/// Every whole group of `per` samples written `n` times.
struct Groups {
    per: usize,
    n: usize,
}

impl GatherOp for Groups {
    fn gather<T: Copy>(&self, v: &[T], unit: usize) -> Vec<T> {
        repeat_groups(v, unit, self.per, self.n)
    }
}

impl TraceRun for SprayRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        // an empty axis below the new one leaves nothing to copy
        if self.per == 0 || self.n1 == 0 {
            return Ok(Block::empty(self.dtype));
        }
        let mut held = self.held.lock().map_err(|_| Error::new("an earlier block failed"))?;
        let (next, part) = &mut *held;
        if first != *next {
            bail!("spray was handed trace {first} where it expected trace {next}");
        }
        *next = first + b.len() / self.n1;
        let mut all = std::mem::replace(part, Block::empty(self.dtype));
        all.append(b)?;
        let whole = all.len() / self.per * self.per;
        *part = all.slice(whole, all.len() - whole);
        Ok(all.gather(&Groups { per: self.per, n: self.n }))
    }
}

// ---- stack --------------------------------------------------------------------

struct StackSpec {
    stack: Stack,
    axis: usize,
}

/// `gb stack`: axis `axis` (1-based) collapsed to one sample.
pub fn stack(stack: Stack, axis: usize) -> Result<Step> {
    stack.validate()?;
    Ok(Box::new(StackSpec { stack, axis }))
}

impl StepSpec for StackSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("stack", dtype)?;
        let (nd, axis) = (m.axes.len(), self.axis);
        if axis < 1 || axis > nd {
            bail!("--axis={axis} outside the input's {nd}");
        }
        let sax = &m.axes[axis - 1];
        if sax.n == 0 {
            bail!("axis {axis} holds no samples to stack");
        }
        // the row names key1..keyN name the rows of axis 1, which a stack
        // along it collapses (issue #155)
        let mut meta = m.clone();
        if axis == 1 {
            move_rows(&mut meta, |_| None);
        }
        meta.axes[axis - 1].n = 1;
        let counts = m.counts();
        let (n1, na) = (counts[0], sax.n);
        let inner: usize = counts[..axis - 1].iter().product();
        // along axis 1 one trace at a time, below a slower axis every place
        let (width, o, d) = (if axis == 1 { 1 } else { inner }, sax.o, sax.d);
        let acc = match dtype {
            Dtype::F64 => AccOf::F64(Acc::new(self.stack, width, na, o, d)),
            _ => AccOf::F32(Acc::new(self.stack, width, na, o, d)),
        };
        let run = StackRun { axis, n1, na, ti: inner.checked_div(n1).unwrap_or(0), held: Mutex::new((0, acc)) };
        Ok(Started { meta, dtype, run: Run::Trace(Box::new(run)) })
    }
}

/// A stack's running sums, in the input's precision.
enum AccOf {
    F32(Acc<f32>),
    F64(Acc<f64>),
}

/// The traces of a stack stream through in order. Along axis 1 each
/// trace is one output sample; along a slower axis each trace is added
/// to the running stack of its place below the axis, and that place is
/// written when the last sample along the axis is in, so only the
/// positions below the axis are held (and under a median every sample
/// along it there).
struct StackRun {
    axis: usize,
    n1: usize,
    na: usize,
    /// traces below the stacked axis (axis >= 2)
    ti: usize,
    /// the next trace expected, and the running stack
    held: Mutex<(usize, AccOf)>,
}

impl StackRun {
    fn traces<T: Real>(&self, acc: &mut Acc<T>, first: usize, v: &[T]) -> Vec<T> {
        let mut out = Vec::new();
        if self.n1 == 0 {
            return out;
        }
        if self.axis == 1 {
            let mut y = [T::zero()];
            for trace in v.chunks_exact(self.n1) {
                for (k, x) in trace.iter().enumerate() {
                    acc.add(k, 0, std::slice::from_ref(x));
                }
                acc.finish(0, &mut y);
                out.push(y[0]);
            }
            return out;
        }
        for (t, trace) in v.chunks_exact(self.n1).enumerate() {
            let g = first + t;
            let (i, k) = (g % self.ti, g / self.ti % self.na);
            acc.add(k, i * self.n1, trace);
            if k + 1 == self.na {
                let at = out.len();
                out.resize(at + self.n1, T::zero());
                acc.finish(i * self.n1, &mut out[at..]);
            }
        }
        out
    }
}

impl TraceRun for StackRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let mut held = self.held.lock().map_err(|_| Error::new("an earlier block failed"))?;
        let (next, acc) = &mut *held;
        if first != *next {
            bail!("stack was handed trace {first} where it expected trace {next}");
        }
        *next = first + b.len().checked_div(self.n1).unwrap_or(0);
        Ok(match (acc, b) {
            (AccOf::F32(a), Block::F32(v)) => Block::F32(self.traces(a, first, &v)),
            (AccOf::F64(a), Block::F64(v)) => Block::F64(self.traces(a, first, &v)),
            _ => bail!("stack was handed samples of the wrong type"),
        })
    }
}

// ---- quantile -----------------------------------------------------------------

struct QuantileSpec {
    q: Quantile,
    notes: Notes,
}

/// `gb quantile`: percentiles of the whole input, every axis flattened;
/// how many values were not finite is said in `notes`.
pub fn quantile(q: Quantile, notes: Notes) -> Step {
    Box::new(QuantileSpec { q, notes })
}

impl StepSpec for QuantileSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("quantile", dtype)?;
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to rank");
        }
        let run = QuantileRun { q: self.q.clone(), notes: self.notes.clone() };
        Ok(Started { meta: self.q.meta(), dtype, run: Run::Whole(Box::new(run)) })
    }
}

struct QuantileRun {
    q: Quantile,
    notes: Notes,
}

impl WholeRun for QuantileRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(mut v) => Block::F32(self.q.of(&mut v, &self.notes)?),
            Block::F64(mut v) => Block::F64(self.q.of(&mut v, &self.notes)?),
            _ => bail!("quantile was handed samples of the wrong type"),
        })
    }
}

// ---- histogram ----------------------------------------------------------------

/// The input's samples refused unless real and present, for histogram.
fn histogram_input(m: &Meta, dtype: Dtype) -> Result<()> {
    real_only("histogram", dtype)?;
    if m.counts().iter().product::<usize>() == 0 {
        bail!("the input holds nothing to count");
    }
    Ok(())
}

/// The counts of a real block in the bins of `r`, as int samples.
fn histogram_counts(h: &Histogram, b: &Block, r: &Range, notes: &Notes) -> Result<Block> {
    let counts = match b {
        Block::F32(v) => h.count(v, r, notes),
        Block::F64(v) => h.count(v, r, notes),
        _ => bail!("histogram was handed samples of the wrong type"),
    };
    Ok(Block::decode(Dtype::I32, bytemuck::cast_slice(&counts)))
}

/// `gb histogram` on the whole of `src` (an input `m` describes, of
/// `dtype`), read here: the bins span the data's own extremes unless
/// --min and --max say, so the output's header (its int counts and the
/// bin centres) is known only once every value is in. Every refusal
/// comes before any output exists; the values dropped are said in
/// `notes`.
pub fn histogram_of(h: &Histogram, m: &Meta, dtype: Dtype, src: &mut dyn Source, notes: &Notes) -> Result<(Meta, Block)> {
    histogram_input(m, dtype)?;
    let b = Block::read(src, dtype, m.counts().iter().product())?;
    let r = match &b {
        Block::F32(v) => h.range_of(v)?,
        Block::F64(v) => h.range_of(v)?,
        _ => bail!("histogram was handed samples of the wrong type"),
    };
    Ok((h.meta(&r, dtype == Dtype::F64), histogram_counts(h, &b, &r, notes)?))
}

struct HistogramSpec {
    h: Histogram,
    notes: Notes,
}

/// `gb histogram` as a step of a chain, which has to know its output's
/// header before the data arrives: the bins need --min and --max there.
pub fn histogram(h: Histogram, notes: Notes) -> Step {
    Box::new(HistogramSpec { h, notes })
}

impl StepSpec for HistogramSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        histogram_input(m, dtype)?;
        let (Some(lo), Some(hi)) = (self.h.min, self.h.max) else {
            bail!("in a chain the bins need --min and --max, since the data's own extremes are not known before it is read; run histogram alone for those");
        };
        let r = self.h.range(lo, hi)?;
        let run = HistogramRun { h: self.h, r, notes: self.notes.clone() };
        Ok(Started { meta: self.h.meta(&r, dtype == Dtype::F64), dtype: Dtype::I32, run: Run::Whole(Box::new(run)) })
    }
}

struct HistogramRun {
    h: Histogram,
    r: Range,
    notes: Notes,
}

impl WholeRun for HistogramRun {
    fn run(&self, b: Block) -> Result<Block> {
        histogram_counts(&self.h, &b, &self.r, &self.notes)
    }
}

// ---- rotate -------------------------------------------------------------------

struct RotateSpec(Vec<Option<i64>>);

/// `gb rotate`: each axis turned cyclically by `rot` samples (axis 1
/// first, signed), on samples of any type; the whole cube at once.
pub fn rotate(rot: Vec<Option<i64>>) -> Step {
    Box::new(RotateSpec(rot))
}

impl StepSpec for RotateSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let r = Rotate::new(m, &self.0)?;
        Ok(Started { meta: r.meta(m), dtype, run: Run::Whole(Box::new(RotateRun(r))) })
    }
}

struct RotateRun(Rotate);

impl WholeRun for RotateRun {
    fn run(&self, b: Block) -> Result<Block> {
        let mut out = b.zeroed_like();
        self.0.apply(b.bytes(), b.esize(), out.bytes_mut());
        Ok(out)
    }
}

// ---- resamp -------------------------------------------------------------------

struct ResampSpec {
    r: Resamp,
    notes: Notes,
}

/// `gb resamp`: axis 1 of every trace interpolated onto a new grid; a
/// grid coarser than the input is said in `notes`.
pub fn resamp(r: Resamp, notes: Notes) -> Result<Step> {
    r.check()?;
    Ok(Box::new(ResampSpec { r, notes }))
}

impl StepSpec for ResampSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("resamp", dtype)?;
        let Some(a) = m.axes.first() else { bail!("axis 1 needs at least two samples to interpolate between") };
        let g = self.r.grid(a, &self.notes)?;
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to resample");
        }
        let mut meta = m.clone();
        meta.axes[0] = Axis { n: g.n, d: g.dnew, o: g.onew, ..a.clone() };
        Ok(Started { meta, dtype, run: Run::Trace(Box::new(ResampRun(g))) })
    }
}

struct ResampRun(Grid);

impl ResampRun {
    fn traces<T: Real>(&self, v: &[T]) -> Vec<T> {
        let g = &self.0;
        let mut out = vec![T::zero(); v.len() / g.nin * g.n];
        for (tr, o) in v.chunks_exact(g.nin).zip(out.chunks_exact_mut(g.n)) {
            g.trace(tr, o);
        }
        out
    }
}

impl TraceRun for ResampRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.traces(&v)),
            Block::F64(v) => Block::F64(self.traces(&v)),
            _ => bail!("resamp was handed samples of the wrong type"),
        })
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
