// the tools as pipeline steps: each one's options, its checks and header
// rule when started on an input, and its kernel over a block of traces (or
// the whole cube) once started.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: the checks and messages of tools/{bandpass,envelope,fft1,
// window,smooth,transp}/main.c, as the gb tools carried them.

use std::num::NonZeroUsize;
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};

use num_complex::Complex;

use super::side;
use super::{
    Block, GatherOp, PENDING, RealOp, Run, SlabRun, Source, Started, Step, StepSpec, TraceRun,
    WholeRun,
};
use crate::axis::{Axis, snap};
use crate::expr::{Eval, Expr, Kind};
use crate::io::dtype::{Dtype, Precision};
use crate::io::rsf::{value_ok, value_plain};
use crate::io::{Sink, Writer};
use crate::kernels::agc::Agc;
use crate::kernels::bandpass::{Bandpass, BandpassPlan};
use crate::kernels::beamsteer::{Beamsteer, Steer};
use crate::kernels::clip::Clip;
use crate::kernels::convolve;
use crate::kernels::correlate::{self, Lags};
use crate::kernels::cut::Cut;
use crate::kernels::deburst::{Deburst, DeburstPlan};
use crate::kernels::deco::Deco;
use crate::kernels::detrend::{DetrendPlan, Params as Detrend};
use crate::kernels::dip::Dip;
use crate::kernels::dispersion::{Dispersion, Transform, frequency_axis};
use crate::kernels::dix::Dix;
use crate::kernels::envelope::{EnvelopePlan, Output};
use crate::kernels::eventmask::{EventMask, MaskPlan};
use crate::kernels::fft::{ComplexFft, real_transform_bytes, within};
use crate::kernels::fft1::{Fft1Plan, Norm, forward_meta, half_len, inverse_meta, opt_len};
use crate::kernels::fft3::{Fft3, Planned};
use crate::kernels::filter::{FilterPlan, Response};
use crate::kernels::firstmotion;
use crate::kernels::gain::Gain;
use crate::kernels::histogram::{Histogram, Range};
use crate::kernels::mask::Mask;
use crate::kernels::matchfilter::{self, Params as MatchParams};
use crate::kernels::math::{self, Math, Name};
use crate::kernels::mutter::{self, Mutter, Weight};
use crate::kernels::nmo::{Correction, Inmo, Moveout, Nmo};
use crate::kernels::noise::{Draws, Noise};
use crate::kernels::pad::{AxisPad, Pad, move_rows};
use crate::kernels::plane::Slope;
use crate::kernels::psd::{PsdPlan, Taper as PsdTaper};
use crate::kernels::put::{Put, key_ok};
use crate::kernels::pwd::Pwd;
use crate::kernels::pwsmooth::{self, Pwsmooth};
use crate::kernels::quantile::{Notes, Quantile};
use crate::kernels::resamp::{Grid, Resamp};
use crate::kernels::reverse::{Reverse, flips, reverse_meta};
use crate::kernels::rotate::Rotate;
use crate::kernels::scale::{BlockNorm, Scale, multiply, normalize};
use crate::kernels::segment::Segment;
use crate::kernels::slant;
use crate::kernels::smooth::smooth;
use crate::kernels::sort::{Order, sort};
use crate::kernels::spray::{Spray, repeat_groups};
use crate::kernels::stack::{Acc, Stack};
use crate::kernels::stretch::{Stretch, StretchArgs};
use crate::kernels::taper::{Shape, Taper};
use crate::kernels::threshold::Threshold;
use crate::kernels::timeshift::{Interp, Shifter, Shifts};
use crate::kernels::transp::{Plan, Plane, transp_meta};
use crate::kernels::velan::{Scan, Velan};
use crate::kernels::window::{AxisSel, Win, pick, window_meta};
use crate::kernels::winselect::Select;
use crate::kernels::zerocross::{self, Fold, Kernel, Pairs, Sides, Zerocross};
use crate::meta::Meta;
use crate::meta::Value;
use crate::meta::parse_double;
use crate::token;
use crate::{Error, Positive, Real, Result, bail, mem};

// ---- filter -------------------------------------------------------------------

struct FilterSpec {
    resp: Response,
    pad: bool,
}

/// `gb filter`: each trace's spectrum scaled by a piecewise-linear
/// amplitude response, along axis 1.
pub fn filter(resp: Response, pad: bool) -> Step {
    Box::new(FilterSpec { resp, pad })
}

impl StepSpec for FilterSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// --pad's transform is held to the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            let more = if dtype.is_complex() {
                " (a complex spectrum already has fft1's axis to shape)"
            } else {
                ""
            };
            bail!(
                "filter works on real samples (float or double), and this input is {}{more}",
                dtype.name()
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to filter along")
        };
        // traces of no samples: none out, as bandpass
        if ax1.n == 0 {
            return Ok(nothing(m.clone(), dtype));
        }
        // settles every refusal on the axis before the output exists
        let plan = FilterPlan::new(ax1.n, ax1.interval(1)?, &self.resp, self.pad, budget)?;
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(FilterRun(plan))),
        })
    }
}

struct FilterRun(FilterPlan);

impl RealOp for FilterRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v)
    }
}

impl TraceRun for FilterRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("filter", self)
    }
}

// ---- psd ----------------------------------------------------------------------

struct PsdSpec(PsdTaper);

/// `gb psd`: the one-sided power spectral density of every trace, axis 1
/// becoming frequency.
pub fn psd(taper: PsdTaper) -> Step {
    Box::new(PsdSpec(taper))
}

impl StepSpec for PsdSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            bail!(
                "psd works on real samples (float or double), and this input is {}",
                dtype.name()
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to transform")
        };
        // settles every refusal on the axis before the output exists
        let plan = PsdPlan::new(ax1.n, ax1.interval(1)?, self.0)?;
        let mut meta = m.clone();
        // the frequency axis fft1 gives the same trace: 0 by 1/(n d1), in
        // Hz for seconds and 1/unit for any other unit
        meta.axes[0] = crate::kernels::fft1::forward_axis(ax1, ax1.n)?.0;
        // no traces: none out, on the frequency axis
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(PsdRun(plan))),
        })
    }
}

struct PsdRun(PsdPlan);

impl TraceRun for PsdRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let p = &self.0;
        Ok(match b {
            Block::F32(v) => {
                let mut out = vec![0f32; v.len() / p.n1() * p.bins()];
                p.apply(&v, &mut out)?;
                Block::F32(out)
            }
            Block::F64(v) => {
                let mut out = vec![0f64; v.len() / p.n1() * p.bins()];
                p.apply(&v, &mut out)?;
                Block::F64(out)
            }
            _ => bail!("psd was handed samples of the wrong type"),
        })
    }
}

// ---- envelope -----------------------------------------------------------------

struct EnvelopeSpec(Output);

/// `gb envelope`: the envelope of each trace along axis 1, or its
/// quadrature trace.
pub fn envelope(output: Output) -> Result<Step> {
    Ok(Box::new(EnvelopeSpec(output)))
}

impl StepSpec for EnvelopeSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            bail!(
                "envelope works on real samples (float or double), and this input is {}",
                dtype.name()
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to transform along")
        };
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let plan = EnvelopePlan::new(ax1.n, self.0)?;
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(EnvelopeRun(plan))),
        })
    }
}

struct EnvelopeRun(EnvelopePlan);

impl RealOp for EnvelopeRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v)
    }
}

impl TraceRun for EnvelopeRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("envelope", self)
    }
}

// ---- detrend ------------------------------------------------------------------

struct DetrendSpec(Detrend);

/// `gb detrend`: a slow trend off each trace along axis 1 (or the trend
/// alone).
pub fn detrend(params: Detrend) -> Result<Step> {
    params.check()?;
    Ok(Box::new(DetrendSpec(params)))
}

impl StepSpec for DetrendSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// The threads' scratch is held to the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        let Some(plan) = detrend_plan(&self.0, budget, m, dtype)? else {
            return Ok(nothing(m.clone(), dtype));
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(DetrendRun(plan))),
        })
    }
}

struct DetrendRun(DetrendPlan);

impl RealOp for DetrendRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v, None)
    }
}

impl TraceRun for DetrendRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("detrend", self)
    }
}

/// The plan of [`detrend`]'s step for an input `m` of `dtype`, with its
/// refusals: `gb detrend --trendout` runs it itself, writing two outputs.
/// None for an input of no samples, which has nothing to detrend.
pub fn detrend_plan(
    params: &Detrend,
    budget: u64,
    m: &Meta,
    dtype: Dtype,
) -> Result<Option<DetrendPlan>> {
    if Precision::of(dtype).is_none() {
        bail!(
            "detrend works on real samples (float or double), and this input is {}",
            dtype.name()
        );
    }
    let Some(ax1) = m.axes.first() else {
        bail!("axis 1 needs at least two samples and a positive d1")
    };
    // traces of no samples: none out, as bandpass
    if ax1.n == 0 {
        return Ok(None);
    }
    let plan = DetrendPlan::new(ax1.n, ax1.interval(1)?, params, budget)?;
    Ok((!holds_nothing(m)).then_some(plan))
}

// ---- deburst ------------------------------------------------------------------

struct DeburstSpec(Deburst);

/// `gb deburst`: each trace's envelope, or its spectral magnitude,
/// brought down to a threshold; every value is checked here.
pub fn deburst(op: Deburst) -> Result<Step> {
    op.check()?;
    Ok(Box::new(DeburstSpec(op)))
}

impl StepSpec for DeburstSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            bail!(
                "deburst works on real samples (float or double), and this input is {}; run dd first",
                dtype.name()
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to deburst along")
        };
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let plan = DeburstPlan::new(ax1.n, self.0)?;
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(DeburstRun(plan))),
        })
    }
}

struct DeburstRun(DeburstPlan);

impl RealOp for DeburstRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v)
    }
}

impl TraceRun for DeburstRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("deburst", self)
    }
}

// ---- bandpass -----------------------------------------------------------------

struct BandpassSpec(Bandpass);

/// `gb bandpass`: a zero-phase Butterworth filter along axis 1.
pub fn bandpass(params: Bandpass) -> Result<Step> {
    params.validate()?;
    Ok(Box::new(BandpassSpec(params)))
}

impl StepSpec for BandpassSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// --pad's transform is held to the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            let more = if dtype.is_complex() {
                " (a complex spectrum already has fft1's axis to window)"
            } else {
                ""
            };
            bail!(
                "bandpass filters real samples (float or double), and this input is {}{more}",
                dtype.name()
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to filter along")
        };
        // traces of no samples are their own filtered traces
        if ax1.n == 0 {
            return Ok(nothing(m.clone(), dtype));
        }
        // settles every refusal on the axis before the output exists
        let plan = BandpassPlan::new(ax1.n, ax1.interval(1)?, &self.0, budget)?;
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(BandpassRun(plan))),
        })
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
        self.start_within(m, dtype, mem::default_budget())
    }

    /// The transform's buffers, every thread's, are held to the
    /// pipeline's budget (--mem) before the transform is planned.
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        let inverse = matches!(self.dir, Fft1::Inverse { .. });
        if inverse {
            if !matches!(dtype, Dtype::C32 | Dtype::C64) {
                bail!(
                    "--inv wants a complex half spectrum; this input is not complex (a forward fft1 makes one)"
                );
            }
        } else if Precision::of(dtype).is_none() {
            bail!(
                "fft1 transforms real samples (float or double), and this input is {} (--inv takes a complex spectrum back)",
                dtype.name()
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to transform")
        };
        let nin = ax1.n;
        // a trace of no samples has no spectrum, and the pipeline can't
        // count traces of none to pad them
        if nin == 0 {
            bail!("axis 1 is empty, so there is no trace to transform");
        }
        ax1.interval(1)?;
        let (nfft, meta) = match self.dir {
            Fft1::Forward { n1, opt } => {
                let mut nfft = n1.map_or(nin, NonZeroUsize::get);
                if nfft < nin {
                    bail!(
                        "--n1 {nfft} is shorter than the input's {nin}: fft1 pads, it never cuts; run window first"
                    );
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
        // double stays double: a double spectrum (which an RSF writer
        // refuses, having no double complex) and a double inverse
        let double = matches!(dtype, Dtype::F64 | Dtype::C64);
        let dtype = match (inverse, double) {
            (true, false) => Dtype::F32,
            (true, true) => Dtype::F64,
            (false, false) => Dtype::C32,
            (false, true) => Dtype::C64,
        };
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        // every thread holds a transform's buffers when they fit, and as
        // many as fit when not (a block's traces then run on that many):
        // refused only when one thread's do not fit
        let threads = rayon::current_num_threads();
        let Some(workers) = (1..=threads)
            .rev()
            .find(|&w| within(real_transform_bytes(nfft, w), w, budget).is_ok())
        else {
            let over = within(real_transform_bytes(nfft, 1), 1, budget)
                .err()
                .unwrap_or_default();
            // what makes the transform shorter, among the options given
            let shorter = match self.dir {
                Fft1::Forward {
                    n1: Some(_),
                    opt: true,
                } => "a shorter --n1, leave out --opt, or ",
                Fft1::Forward {
                    n1: Some(_),
                    opt: false,
                } => "a shorter --n1 or ",
                Fft1::Forward {
                    n1: None,
                    opt: true,
                } => "leave out --opt, or ",
                Fft1::Inverse { n1: Some(_) } => "a shorter --n1 or ",
                _ => "",
            };
            bail!(
                "a transform of {nfft} samples needs {over}; give {shorter}a larger --mem (gigabytes)"
            );
        };
        let run = Fft1Run {
            inverse,
            norm: self.norm,
            nin,
            plan: Fft1Plan::on(nfft, workers),
        };
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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

// ---- fft3 ---------------------------------------------------------------------

struct Fft3Spec(Fft3);

/// `gb fft3`: the complex transform of every line along one axis, its
/// zero frequency in the middle by default, or its inverse. Axis 1 goes
/// trace by trace, any other a slab of the axes up to it at a time.
pub fn fft3(f: Fft3) -> Step {
    Box::new(Fft3Spec(f))
}

impl StepSpec for Fft3Spec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// Along axis 1 the threads' lines and scratch are held to the
    /// pipeline's budget (--mem), on as many threads as it holds; along
    /// another axis the plan holds them to it with the slabs.
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        if !matches!(dtype, Dtype::C32 | Dtype::C64) {
            bail!(
                "complex samples only, and this input is {}; run dd first to make it complex, or fft1 for a \
                 real-to-complex transform along axis 1",
                dtype.name()
            );
        }
        let mut planned = self.0.plan(m)?;
        if holds_nothing(m) {
            return Ok(nothing(planned.meta, dtype));
        }
        if self.0.axis == 1 {
            planned.workers = planned.workers_within(self.0.dir, budget)?;
        }
        let meta = planned.meta.clone();
        let run = Fft3Run {
            plan: OnceLock::new(),
            esize: dtype.size(),
            planned,
        };
        let run = if self.0.axis == 1 {
            Run::Trace(Box::new(run))
        } else {
            Run::Slab(self.0.axis, Box::new(run))
        };
        Ok(Started { meta, dtype, run })
    }
}

struct Fft3Run {
    planned: Planned,
    /// made with the first block, so a length past the budget is refused
    /// before its transform is planned
    plan: OnceLock<ComplexFft>,
    esize: usize,
}

impl Fft3Run {
    fn block(&self, b: Block) -> Result<Block> {
        let p = &self.planned;
        let plan = self.plan.get_or_init(|| ComplexFft::new(p.nfft));
        Ok(match b {
            Block::C32(v) => {
                let mut out = vec![Complex::new(0.0f32, 0.0); v.len() / p.slab_in() * p.slab_out()];
                p.slabs(plan, &v, &mut out);
                Block::C32(out)
            }
            Block::C64(v) => {
                let mut out = vec![Complex::new(0.0f64, 0.0); v.len() / p.slab_in() * p.slab_out()];
                p.slabs(plan, &v, &mut out);
                Block::C64(out)
            }
            _ => bail!("fft3 was handed samples that are not complex"),
        })
    }
}

impl TraceRun for Fft3Run {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Fft3Run::block(self, b)
    }
}

impl SlabRun for Fft3Run {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Fft3Run::block(self, b)
    }

    fn more(&self, n: usize) -> usize {
        self.planned.more(n, self.esize)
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
    Box::new(WindowSpec {
        sels,
        squeeze,
        names,
    })
}

impl StepSpec for WindowSpec {
    fn moves(&self, _: Dtype) -> bool {
        true
    }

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
                        .find(|k| {
                            m.get(&format!("key{k}"))
                                .is_some_and(|v| v.to_string() == *name)
                        })
                        .map(|k| k - 1)
                        .ok_or_else(|| {
                            Error::new(format!(
                                "--rows names \"{name}\" but no key1=..key{n1}= holds it"
                            ))
                        })
                };
                Some(names.iter().map(row).collect::<Result<_>>()?)
            }
        };
        let (wins, meta) = window_meta(m, &self.sels, rows.as_deref(), self.squeeze)?;
        let run = WindowRun {
            nin: m.counts(),
            wins,
            rows,
        };
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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
                pick(
                    trace,
                    unit,
                    &self.run.wins[0],
                    self.run.rows.as_deref(),
                    &mut out,
                );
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
/// along a slower axis it takes whole slabs of the axes up to it.
pub fn smooth_step(rect: Vec<Option<NonZeroUsize>>, repeat: NonZeroUsize) -> Step {
    let along_1 = rect.iter().skip(1).all(|r| r.is_none_or(|r| r.get() == 1));
    Box::new(SmoothSpec {
        rect,
        repeat,
        along_1,
    })
}

impl StepSpec for SmoothSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if Precision::of(dtype).is_none() {
            bail!(
                "smooth works on real samples (float or double), and this input is {}",
                dtype.name()
            );
        }
        let nd = m.axes.len();
        if nd == 0 {
            bail!("the input has no axis to smooth");
        }
        if let Some(k) = self.rect.iter().skip(nd).position(Option::is_some) {
            bail!("axis {} outside the input's {nd}", nd + k + 1);
        }
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let counts = m.counts();
        let rect: Vec<NonZeroUsize> = (0..nd)
            .map(|i| {
                self.rect
                    .get(i)
                    .copied()
                    .flatten()
                    .unwrap_or(NonZeroUsize::MIN)
            })
            .collect();
        let run = if self.along_1 {
            Run::Trace(Box::new(SmoothRun {
                counts,
                rect,
                repeat: self.repeat,
            }))
        } else {
            // slabs of the axes up to the slowest one smoothed along
            let k = rect.iter().rposition(|r| r.get() > 1).map_or(1, |k| k + 1);
            let (counts, rect) = (counts[..k].to_vec(), rect[..k].to_vec());
            Run::Slab(
                k,
                Box::new(SmoothRun {
                    counts,
                    rect,
                    repeat: self.repeat,
                }),
            )
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run,
        })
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
        b.apply_real(
            "smooth",
            &SmoothOp {
                shape: &shape,
                rect: &[self.rect[0], NonZeroUsize::MIN],
                repeat: self.repeat,
            },
        )
    }
}

/// `counts` and `rect` here are the slab's axes alone: a block of slabs
/// is one more axis, smoothed along by nothing.
impl SlabRun for SmoothRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let slab: usize = self.counts.iter().product();
        let shape: Vec<usize> = self
            .counts
            .iter()
            .copied()
            .chain([b.len() / slab.max(1)])
            .collect();
        let rect: Vec<NonZeroUsize> = self
            .rect
            .iter()
            .copied()
            .chain([NonZeroUsize::MIN])
            .collect();
        b.apply_real(
            "smooth",
            &SmoothOp {
                shape: &shape,
                rect: &rect,
                repeat: self.repeat,
            },
        )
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let mut counts = m.counts();
        counts.resize(counts.len().max(self.plane.hi()), 1);
        if holds_nothing(m) {
            return Ok(nothing(transp_meta(m, self.plane), dtype));
        }
        let run = TranspRun {
            plane: self.plane,
            counts,
        };
        Ok(Started {
            meta: transp_meta(m, self.plane),
            dtype,
            run: Run::Whole(Box::new(run)),
        })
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
        bail!(
            "{tool} works on real samples (float or double), and this input is {}",
            dtype.name()
        );
    }
    Ok(())
}

// ---- an input of no samples ----------------------------------------------------

/// Whether a header holds no samples (an axis of length 0).
fn holds_nothing(m: &Meta) -> bool {
    m.counts().iter().product::<usize>() == 0
}

/// The run of a step whose input holds no samples, and whose output then
/// holds none either: the empty block it is handed comes back as an
/// empty block of the output's type. It is a whole run, as a tool that
/// reads its whole input itself (nmo, dip) expects of its step, and a
/// whole run of no samples holds no memory.
struct Nothing(Dtype);

impl WholeRun for Nothing {
    fn run(&self, _b: Block) -> Result<Block> {
        Ok(Block::empty(self.0))
    }
}

/// A step started on an input of no samples: its output header `meta`
/// (which holds none either) and type, and nothing to do. Every refusal
/// of the step's options comes before it, as on any other input.
fn nothing(meta: Meta, dtype: Dtype) -> Started {
    debug_assert!(
        holds_nothing(&meta),
        "an empty input's output holds samples"
    );
    Started {
        meta,
        dtype,
        run: Run::Whole(Box::new(Nothing(dtype))),
    }
}

/// The samples of a slab run that are not finite, over all of its
/// blocks: how many, and the first one's place in the whole input, for a
/// note said once the run is done.
#[derive(Default)]
struct NonFinite(Mutex<Seen>);

/// The samples that are not finite seen so far: how many, and the first.
#[derive(Default)]
struct Seen {
    count: usize,
    first: Option<usize>,
}

impl NonFinite {
    /// The counts, whole even if a thread panicked holding them (each
    /// update is one add and one set, never left half done).
    fn seen(&self) -> std::sync::MutexGuard<'_, Seen> {
        self.0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    /// Count those of `v`, whose first sample is sample `at` of the input;
    /// whether it holds any.
    fn count<T: Real>(&self, v: &[T], at: usize) -> bool {
        let mut bad = v.iter().enumerate().filter(|(_, x)| !x.is_finite());
        let Some((first, _)) = bad.next() else {
            return false;
        };
        let n = 1 + bad.count();
        let mut s = self.seen();
        s.count += n;
        s.first.get_or_insert(at + first);
        true
    }

    /// How many, and the first, when there were any, and none after: what
    /// is said once is not said again.
    fn take(&self) -> Option<(usize, usize)> {
        let s = std::mem::take(&mut *self.seen());
        s.first.map(|first| (s.count, first))
    }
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
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(ClipRun(self.0))),
        })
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("cut", dtype)?;
        let run = CutRun(Cut::new(m, &self.0)?);
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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
        b.apply_real(
            "cut",
            &CutBlock {
                cut: &self.0,
                first,
            },
        )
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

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
        Block::Raw { esize, .. } => Block::Raw {
            esize: *esize,
            bytes: vec![0; n * esize],
        },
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
        self.0
            .place(first, b.bytes(), b.esize(), start, out.bytes_mut());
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.0.check(m)?;
        let n1 = m.axes.first().map_or(0, |a| a.n);
        let run = SprayRun {
            per: self.0.group(m),
            n1,
            n: self.0.new.n,
            dtype,
            held: Mutex::new((0, Block::empty(dtype))),
        };
        Ok(Started {
            meta: self.0.meta(m),
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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
        let mut held = self
            .held
            .lock()
            .map_err(|_| Error::new("an earlier block failed"))?;
        let (next, part) = &mut *held;
        if first != *next {
            bail!("spray was handed trace {first} where it expected trace {next}");
        }
        *next = first + b.len() / self.n1;
        let mut all = std::mem::replace(part, Block::empty(self.dtype));
        all.append(b)?;
        let whole = all.len() / self.per * self.per;
        *part = all.slice(whole, all.len() - whole);
        Ok(all.gather(&Groups {
            per: self.per,
            n: self.n,
        }))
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
        // another axis empty: no places to stack
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        let counts = m.counts();
        let (n1, na) = (counts[0], sax.n);
        let inner: usize = counts[..axis - 1].iter().product();
        // along axis 1 one trace at a time, below a slower axis every place
        let (width, o, d) = (if axis == 1 { 1 } else { inner }, sax.o, sax.d);
        let acc = match dtype {
            Dtype::F64 => AccOf::F64(Acc::new(self.stack, width, na, o, d)),
            _ => AccOf::F32(Acc::new(self.stack, width, na, o, d)),
        };
        let run = StackRun {
            axis,
            n1,
            na,
            ti: inner.checked_div(n1).unwrap_or(0),
            held: Mutex::new((0, acc)),
        };
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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
        let mut held = self
            .held
            .lock()
            .map_err(|_| Error::new("an earlier block failed"))?;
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
        let run = QuantileRun {
            q: self.q.clone(),
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta: self.q.meta(),
            dtype,
            run: Run::Whole(Box::new(run)),
        })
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
        Block::F32(v) => h.count(v, r, notes)?,
        Block::F64(v) => h.count(v, r, notes)?,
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
pub fn histogram_of(
    h: &Histogram,
    m: &Meta,
    dtype: Dtype,
    src: &mut dyn Source,
    notes: &Notes,
) -> Result<(Meta, Block)> {
    histogram_input(m, dtype)?;
    h.fits(mem::default_budget())?;
    let b = Block::read(src, dtype, m.counts().iter().product())?;
    let r = match &b {
        Block::F32(v) => h.range_of(v)?,
        Block::F64(v) => h.range_of(v)?,
        _ => bail!("histogram was handed samples of the wrong type"),
    };
    Ok((
        h.meta(&r, dtype == Dtype::F64),
        histogram_counts(h, &b, &r, notes)?,
    ))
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
        self.start_within(m, dtype, mem::default_budget())
    }

    /// The bins are held to the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        histogram_input(m, dtype)?;
        let (Some(lo), Some(hi)) = (self.h.min, self.h.max) else {
            bail!(
                "in a chain the bins need --min and --max, since the data's own extremes are not known before it is read; run histogram alone for those"
            );
        };
        let r = self.h.range(lo, hi)?;
        self.h.fits(budget)?;
        let run = HistogramRun {
            h: self.h,
            r,
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta: self.h.meta(&r, dtype == Dtype::F64),
            dtype: Dtype::I32,
            run: Run::Whole(Box::new(run)),
        })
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let r = Rotate::new(m, &self.0)?;
        if holds_nothing(m) {
            return Ok(nothing(r.meta(m), dtype));
        }
        let meta = r.meta(m);
        // slabs of the axes up to the slowest one turned
        let k = r.rot.iter().rposition(|&x| x != 0).map_or(1, |k| k + 1);
        let r = Rotate {
            nin: r.nin[..k].to_vec(),
            rot: r.rot[..k].to_vec(),
        };
        let run = if k == 1 {
            Run::Trace(Box::new(RotateRun(r)))
        } else {
            Run::Slab(k, Box::new(RotateRun(r)))
        };
        Ok(Started { meta, dtype, run })
    }
}

struct RotateRun(Rotate);

impl RotateRun {
    fn turn(&self, b: Block) -> Block {
        let mut out = b.zeroed_like();
        self.0.apply(b.bytes(), b.esize(), out.bytes_mut());
        out
    }
}

impl TraceRun for RotateRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(self.turn(b))
    }
}

impl SlabRun for RotateRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(self.turn(b))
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
    Ok(Box::new(ResampSpec { r, notes }))
}

impl StepSpec for ResampSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("resamp", dtype)?;
        let Some(a) = m.axes.first() else {
            bail!("the input has no axis 1 to resample along")
        };
        let g = self.r.grid(a, &self.notes)?;
        let mut meta = m.clone();
        meta.axes[0] = Axis {
            n: g.n,
            d: g.dnew,
            o: g.onew,
            ..a.clone()
        };
        // no traces: none to resample (an empty axis 1 is refused by the
        // grid, which has no samples to take its new ones from)
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(ResampRun(g))),
        })
    }
}

struct ResampRun(Grid);

impl ResampRun {
    fn traces<T: Real>(&self, v: &[T]) -> Vec<T> {
        let g = &self.0;
        assert!(v.len().is_multiple_of(g.nin), "a partial trace");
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
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(ThresholdRun(self.0))),
        })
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
            Scale::Normalize(axis, norm) => {
                let nd = m.axes.len();
                if axis.get() > nd {
                    bail!("--axis={axis} outside the input's {nd}");
                }
                if holds_nothing(m) {
                    return Ok(nothing(m.clone(), dtype));
                }
                let run = ScaleRun::Normalize(scale_block(m, axis), norm);
                if axis.get() == 1 {
                    Run::Trace(Box::new(run))
                } else {
                    Run::Slab(axis.get(), Box::new(run))
                }
            }
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run,
        })
    }
}

/// A scale started: the constant, or the samples in one block.
pub enum ScaleRun {
    Factor(f64),
    Normalize(usize, BlockNorm),
}

impl RealOp for ScaleRun {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        match *self {
            ScaleRun::Factor(f) => multiply(v, f),
            ScaleRun::Normalize(block, norm) => normalize(v, block, norm),
        }
        Ok(())
    }
}

impl TraceRun for ScaleRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        b.apply_real("scale", self)
    }
}

impl SlabRun for ScaleRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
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
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to gain along");
        };
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let run = GainRun {
            gain: self.0,
            fac: self.0.factors(ax1),
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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
        Ok(Started {
            meta: m.clone(),
            dtype: Dtype::I32,
            run: Run::Trace(Box::new(MaskRun(self.0))),
        })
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
        Ok(Block::Raw {
            esize: 4,
            bytes: ones.iter().flat_map(|k| k.to_ne_bytes()).collect(),
        })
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let flip = flips(self.which, m.axes.len())?;
        let counts = m.counts();
        if counts.is_empty() {
            bail!("the input has no axis to flip");
        }
        let meta = reverse_meta(m, &flip, self.opt);
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        // slabs of the axes up to the slowest one flipped
        let k = flip.iter().rposition(|f| *f).map_or(1, |k| k + 1);
        let run = ReverseRun(Reverse {
            counts: counts[..k].to_vec(),
            flip: flip[..k].to_vec(),
        });
        let run = if k == 1 {
            Run::Trace(Box::new(run))
        } else {
            Run::Slab(k, Box::new(run))
        };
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

impl SlabRun for ReverseRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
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
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(run)),
        })
    }
}

/// The generator, carried from one block to the next: the draws follow
/// the samples' order, as the pipeline hands the blocks over.
struct NoiseRun(std::sync::Mutex<Draws>);

impl TraceRun for NoiseRun {
    fn block(&self, _first: usize, mut b: Block) -> Result<Block> {
        let mut draws = self
            .0
            .lock()
            .map_err(|_| Error::new("noise's generator was poisoned"))?;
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
    /// A sort moves samples; --abs clears their signs first.
    fn moves(&self, _: Dtype) -> bool {
        !self.absolute
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("sort", dtype)?;
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let run = SortRun {
            order: self.order,
            absolute: self.absolute,
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Whole(Box::new(run)),
        })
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
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let nd = m.axes.len();
        if nd >= crate::MAX_AXES {
            bail!("the input has {nd} axes, no room for the segment axis");
        }
        let meta = self.0.meta(m)?;
        let n1 = m.axes.first().map_or(1, |a| a.n);
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(SegmentRun { seg: self.0, n1 })),
        })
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
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to invert along")
        };
        let d = ax1.interval(1)?;
        if !(ax1.o.is_finite() && ax1.o >= 0.0) {
            bail!(
                "the time axis starts at o1={}; Dix wants zero-offset time, at or after zero",
                token::double(ax1.o)
            );
        }
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let run = Dix {
            n1: ax1.n,
            o: ax1.o,
            d,
            inverse: self.inverse,
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(DixRun(run))),
        })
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
    Ok(Box::new(TaperSpec {
        shape,
        lens,
        beg,
        end,
    }))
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
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let run = TaperRun(Taper::new(self.shape, &counts, &lens, self.beg, self.end));
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(run)),
        })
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
/// input lacks or wider than its axis, and no box wider than one sample.
/// None when the input holds no samples, which leaves nothing to gain.
pub fn agc_kernel(
    rect: &[Option<NonZeroUsize>],
    level: f64,
    m: &Meta,
    dtype: Dtype,
) -> Result<Option<Agc>> {
    if !level.is_finite() {
        bail!("--level={} must be finite", token::double(level));
    }
    real_only("agc", dtype)?;
    let counts = m.counts();
    let nd = counts.len();
    if let Some(k) = rect.iter().skip(nd).position(Option::is_some) {
        bail!("axis {} outside the input's {nd}", nd + k + 1);
    }
    let rect: Vec<usize> = (0..nd)
        .map(|k| rect.get(k).copied().flatten().map_or(1, NonZeroUsize::get))
        .collect();
    for (k, (&r, &n)) in rect.iter().zip(&counts).enumerate() {
        let width = 2 * r as u128 - 1;
        // an empty axis has no window to fit
        if n > 0 && width > n as u128 {
            bail!(
                "--rect={}={r} puts a {width}-sample window on an axis of {n}",
                k + 1
            );
        }
    }
    if rect.iter().all(|&r| r < 2) {
        bail!(
            "no --rect is 2 or more, so the window is one sample and the output would be all --level"
        );
    }
    if holds_nothing(m) {
        return Ok(None);
    }
    Ok(Some(Agc::new(&counts, &rect, level)))
}

impl StepSpec for AgcSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let Some(a) = agc_kernel(&self.rect, self.level, m, dtype)? else {
            return Ok(nothing(m.clone(), dtype));
        };
        let run = if a.along_1() {
            Run::Trace(Box::new(AgcRun(a)))
        } else {
            Run::Slab(a.axes(), Box::new(AgcRun(a)))
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run,
        })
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

impl SlabRun for AgcRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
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
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(StretchRun(plan))),
        })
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
pub fn deco(nf: Option<NonZeroUsize>, gap: NonZeroUsize, eps: f64, ensemble: bool) -> Result<Step> {
    let Some(nf) = nf else {
        bail!("no --nf says how many taps the filter has")
    };
    if !(eps >= 0.0 && eps.is_finite()) {
        bail!(
            "--eps={} must be finite and not negative",
            token::double(eps)
        );
    }
    let deco = Deco {
        nf: nf.get(),
        gap: gap.get(),
        eps,
    };
    Ok(Box::new(DecoSpec { deco, ensemble }))
}

impl StepSpec for DecoSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("deco", dtype)?;
        let Deco { nf, gap, .. } = self.deco;
        let nin = m.axes.first().map_or(1, |a| a.n);
        let nlag = nf as u128 + gap as u128;
        if m.axes.is_empty() || (nin as u128) < nlag {
            bail!(
                "--nf={nf} with --gap={gap} needs {nlag} lags of autocorrelation, and the traces hold only {nin} samples"
            );
        }
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let run = DecoRun {
            deco: self.deco,
            n1: nin,
        };
        let run = if self.ensemble {
            Run::Whole(Box::new(run))
        } else {
            Run::Trace(Box::new(run))
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run,
        })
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
        if self.ensemble {
            deco.ensemble(v, *n1)
        } else {
            deco.traces(v, *n1, self.first)
        }
    }
}

impl TraceRun for DecoRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        b.apply_real(
            "deco",
            &DecoBlock {
                run: self,
                first,
                ensemble: false,
            },
        )
    }
}

impl WholeRun for DecoRun {
    fn run(&self, b: Block) -> Result<Block> {
        b.apply_real(
            "deco",
            &DecoBlock {
                run: self,
                first: 0,
                ensemble: true,
            },
        )
    }
}

// ---- dip ----------------------------------------------------------------------

struct DipSpec {
    rect1: usize,
    rect2: usize,
    niter: usize,
    p0: f64,
    pmax: f64,
    notes: Notes,
}

/// `gb dip`: the local slope of every sample, in samples per trace, of
/// each panel of axes 1 and 2: `niter` smoothed Gauss-Newton passes from
/// `p0` over boxes and triangles of half-widths `rect1 - 1` and `rect2 -
/// 1`, held to |p| <= `pmax`, a few panels at a time. The input's samples
/// that are not finite are said in `notes` once every panel has run.
pub fn dip(
    rect1: NonZeroUsize,
    rect2: NonZeroUsize,
    niter: NonZeroUsize,
    p0: f64,
    pmax: Positive,
    notes: Notes,
) -> Result<Step> {
    let pmax = pmax.get();
    if !p0.is_finite() {
        bail!("--p0={} is not finite", token::double(p0));
    }
    if p0.abs() > pmax {
        bail!(
            "--p0={} starts outside |p| <= --pmax={}",
            token::double(p0),
            token::double(pmax)
        );
    }
    Ok(Box::new(DipSpec {
        rect1: rect1.get(),
        rect2: rect2.get(),
        niter: niter.get(),
        p0,
        pmax,
        notes,
    }))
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
                token::double(self.p0),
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
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let dip = Dip::new(
            n1, n2, self.rect1, self.rect2, self.niter, self.p0, self.pmax,
        );
        let run = DipRun {
            dip,
            n1,
            np: n1 * n2,
            bad: NonFinite::default(),
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Slab(2, Box::new(run)),
        })
    }
}

struct DipRun {
    dip: Dip,
    n1: usize,
    np: usize,
    bad: NonFinite,
    notes: Notes,
}

impl SlabRun for DipRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let at = first * self.np;
        Ok(match b {
            Block::F32(v) => {
                self.bad.count(&v, at);
                Block::F32(self.dip.field(&v))
            }
            Block::F64(v) => {
                self.bad.count(&v, at);
                Block::F64(self.dip.field(&v))
            }
            _ => bail!("dip was handed samples of the wrong type"),
        })
    }

    fn finish(&self) -> Result<()> {
        self.abandon();
        Ok(())
    }

    /// The samples that are not finite among those it saw.
    fn abandon(&self) {
        if let Some((n, first)) = self.bad.take() {
            self.notes
                .say(crate::kernels::dip::nonfinite_line(n, first, self.n1));
        }
    }
}

// ---- cp -----------------------------------------------------------------------

struct CpSpec;

/// `gb cp`: the samples as they are, any type, under the same header.
pub fn cp() -> Step {
    Box::new(CpSpec)
}

impl StepSpec for CpSpec {
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(CpRun)),
        })
    }
}

struct CpRun;

impl TraceRun for CpRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(b)
    }
}

impl WholeRun for CpRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(b)
    }
}

// ---- dd -----------------------------------------------------------------------

struct DdSpec {
    to: Option<Dtype>,
    notes: Notes,
}

/// `gb dd`: the samples as `to` (the input's type when None). A complex
/// input made real is said in `notes`, since its imaginary part is gone.
pub fn dd(to: Option<Dtype>, notes: Notes) -> Step {
    Box::new(DdSpec { to, notes })
}

impl StepSpec for DdSpec {
    /// Same-type samples pass as they are; a conversion computes.
    fn moves(&self, input: Dtype) -> bool {
        self.to.is_none_or(|t| t == input)
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let to = self.to.unwrap_or(dtype);
        if dtype.is_complex() && !to.is_complex() {
            self.notes.say(format!(
                "complex data written as {} keeps the real part only; the imaginary part is dropped",
                crate::kernels::dd::type_name(to)
            ));
        }
        Ok(Started {
            meta: m.clone(),
            dtype: to,
            run: Run::Trace(Box::new(DdRun { from: dtype, to })),
        })
    }
}

struct DdRun {
    from: Dtype,
    to: Dtype,
}

impl TraceRun for DdRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(crate::kernels::dd::convert(b, self.from, self.to))
    }
}

// ---- put ----------------------------------------------------------------------

struct PutSpec(Put);

/// The checks of `gb put` before any input: each value one line without
/// the binary separator, with no double quote and no backslash before
/// another or at its end, since
/// the reference RSF reader honours no escape (rsf-v1), then the keys'
/// own.
pub fn put_check(p: &Put) -> Result<()> {
    for (key, val) in &p.keys {
        let Some(val) = val.as_deref().filter(|_| key_ok(key)) else {
            continue;
        };
        if !value_ok(val) {
            bail!("--{key} holds a newline or the binary separator; a value is one line");
        }
        if !value_plain(val) {
            bail!(
                "--{key} holds a double quote, or a backslash before another or at its end; a value carries neither"
            );
        }
    }
    p.validate()
}

/// `gb put`: header keys bound, the samples as they are. A reshape that
/// changes axis 1 changes what a trace is, so the step takes the whole
/// cube then (gb put itself streams).
pub fn put(p: Put) -> Result<Step> {
    put_check(&p)?;
    Ok(Box::new(PutSpec(p)))
}

impl StepSpec for PutSpec {
    fn moves(&self, _: Dtype) -> bool {
        true
    }

    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let meta = self.0.apply(m)?;
        let same_traces = meta.axes.first().map(|a| a.n) == m.axes.first().map(|a| a.n);
        let run = if same_traces {
            Run::Trace(Box::new(CpRun))
        } else {
            Run::Whole(Box::new(CpRun))
        };
        Ok(Started { meta, dtype, run })
    }
}

// ---- the gather tools ---------------------------------------------------------

/// The line a gather tool says when axis 2 of its input is the trace
/// number of a SEG-Y or SU read (label2="Trace" and no unit2), whose o2
/// and d2 it takes for offsets, as gbcli_warn_trace_axis in
/// src/cli/gbutil.c says it.
pub fn trace_axis_note(m: &Meta) -> Option<String> {
    let a = m.axes.get(1)?;
    if a.label.as_deref() != Some("Trace") || a.unit.as_deref().is_some_and(|u| !u.is_empty()) {
        return None;
    }
    Some(
        "axis 2 of the input is a trace number (label2=\"Trace\", no unit2), and its o2 and d2 are taken for \
         the offsets as they are; put the offsets on it first: gbput o2= d2= label2=Offset unit2="
            .into(),
    )
}

// ---- mutter -------------------------------------------------------------------

/// Where a mute's times come from.
#[derive(Debug, Clone, PartialEq)]
pub enum MuteBy {
    /// the line t0 + slope |x - x0|, x the offset of each trace: o2 + j
    /// d2, or the `x` file's
    Line {
        t0: f64,
        slope: f64,
        x0: f64,
        x: Option<PathBuf>,
    },
    /// a file of one time per trace: every trace's, or one gather's
    Times(PathBuf),
}

struct MutterSpec {
    by: MuteBy,
    w: Weight,
    notes: Notes,
}

/// `gb mutter`: each trace zeroed before its mute time (after it with
/// `inner`), sharp or tapered; a trace-number axis 2 taken for offsets
/// is said in `notes`.
pub fn mutter(by: MuteBy, w: Weight, notes: Notes) -> Step {
    Box::new(MutterSpec { by, w, notes })
}

/// The mute times of the `tmute` file for `ntr` traces, `n2` to a
/// gather: a time for each of them, or for each trace of one gather.
fn mute_times(path: &Path, ntr: usize, n2: usize) -> Result<Vec<f64>> {
    let t = side::read_real("tmute", path)?.values;
    if t.len() != ntr && t.len() != n2 {
        bail!(
            "--tmute holds {} times; the input has {ntr} traces, {n2} to a gather, and the file must hold one of \
             those counts",
            t.len()
        );
    }
    if let Some(k) = t.iter().position(|v| !v.is_finite()) {
        bail!(
            "--tmute holds {} at trace {}, not a time",
            token::double(t[k]),
            k + 1
        );
    }
    Ok(t)
}

impl StepSpec for MutterSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("mutter", dtype)?;
        if m.axes.len() < 2 {
            bail!("the input has no axis 2 to carry offsets");
        }
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let total: usize = m.counts().iter().product();
        let (a1, a2) = (&m.axes[0], &m.axes[1]);
        let times = match &self.by {
            MuteBy::Line { t0, slope, x0, x } => {
                let xs = match x {
                    Some(p) => side::offsets(p, a2.n)?.0,
                    None => (0..a2.n).map(|j| a2.o + j as f64 * a2.d).collect(),
                };
                mutter::line(*t0, *slope, *x0, &xs)
            }
            MuteBy::Times(p) => mute_times(p, total / a1.n, a2.n)?,
        };
        if matches!(self.by, MuteBy::Line { x: None, .. })
            && let Some(note) = trace_axis_note(m)
        {
            self.notes.say(note);
        }
        let run = Mutter {
            n1: a1.n,
            o1: a1.o,
            d1: a1.d,
            n2: a2.n,
            times,
            w: self.w,
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(MutterRun(run))),
        })
    }
}

struct MutterRun(Mutter);

/// The mute over one block, whose first trace is `first` among all of
/// them.
struct MutterBlock<'a>(&'a Mutter, usize);

impl RealOp for MutterBlock<'_> {
    fn apply<T: Real>(&self, v: &mut [T]) -> Result<()> {
        self.0.apply(v, self.1);
        Ok(())
    }
}

impl TraceRun for MutterRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        b.apply_real("mutter", &MutterBlock(&self.0, first))
    }
}

// ---- slant --------------------------------------------------------------------

/// What `gb slant` is asked: the forward's slope axis (`p0`, `dp`,
/// `np`), or with `inv` the adjoint's offset axis where the header does
/// not record it (`x0`, `dx`, `nx`), and the `x` file of one offset per
/// trace, the forward's input traces or the adjoint's output ones.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct SlantArgs {
    pub inv: bool,
    pub p0: Option<f64>,
    pub dp: Option<Positive>,
    pub np: Option<NonZeroUsize>,
    pub x0: Option<f64>,
    pub dx: Option<f64>,
    pub nx: Option<NonZeroUsize>,
    pub x: Option<PathBuf>,
}

struct SlantSpec {
    a: SlantArgs,
    notes: Notes,
}

/// `gb slant`: each gather stacked along lines t = tau + p x to the
/// slopes asked, or with `inv` each panel spread back along them; an
/// adjoint without `x` on a panel whose forward took one, and a
/// trace-number axis 2 the forward takes for offsets, are said in
/// `notes`.
pub fn slant(a: SlantArgs, notes: Notes) -> Result<Step> {
    let slopes = a.p0.is_some() || a.dp.is_some() || a.np.is_some();
    if !a.inv && !(a.p0.is_some() && a.dp.is_some() && a.np.is_some()) {
        bail!("--p0, --dp, and --np lay out the slope axis; all three are needed");
    }
    if a.inv && slopes {
        bail!("the slope axis rides in on the input; --p0, --dp, and --np are the forward's");
    }
    if !a.inv && (a.x0.is_some() || a.dx.is_some() || a.nx.is_some()) {
        bail!(
            "--x0, --dx, and --nx are the adjoint's; the forward reads the offsets from the input"
        );
    }
    if let Some(p0) = a.p0.filter(|p| !p.is_finite()) {
        bail!("--p0={} is not finite", token::double(p0));
    }
    Ok(Box::new(SlantSpec { a, notes }))
}

/// A header value the stack indexes with: nan or inf is refused.
fn header_finite(key: &str, v: f64) -> Result<()> {
    if !v.is_finite() {
        bail!("{key}={} is not finite", token::double(v));
    }
    Ok(())
}

/// The value of an option checked against what the forward recorded
/// under `key`: the record wins, the option fills in where there is
/// none, and the two may not differ.
fn recorded<V: Copy + PartialEq>(
    rec: Option<V>,
    opt: Option<V>,
    key: &str,
    name: &str,
    none: &str,
) -> Result<V> {
    match (rec, opt) {
        (Some(r), Some(o)) if o != r => {
            bail!("--{name} contradicts the {key} the forward recorded")
        }
        (Some(r), _) => Ok(r),
        (None, Some(o)) => Ok(o),
        (None, None) => bail!("{none}"),
    }
}

impl StepSpec for SlantSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let a = &self.a;
        real_only("slant", dtype)?;
        if m.axes.len() < 2 {
            bail!("the input has no axis 2 to stack over");
        }
        let (a1, a2) = (&m.axes[0], &m.axes[1]);
        let (n1, n2) = (a1.n, a2.n);
        if n1 < 2 {
            bail!("axis 1 needs at least two samples to share a line between");
        }
        let d1 = a1.interval(1)?;
        if a.inv || a.x.is_none() {
            header_finite("d2", a2.d)?;
            header_finite("o2", a2.o)?;
        }

        // the offset axis to restore: recorded keys win, options fill in
        // for a foreign panel, contradictions are refused
        let (nx, x0, dx) = if a.inv {
            // a recorded count and --nx compare as numbers, so a recorded 0
            // or a negative one is refused below as an empty axis
            let key_int = |k: &str| m.get(k).and_then(Value::as_int).map(i128::from);
            let key_f64 = |k: &str| m.get(k).and_then(Value::as_f64);
            let none = "--inv on a panel with no slant_ keys needs --x0, --dx, and --nx to say the offsets";
            let nx = recorded(
                key_int("slant_n2"),
                a.nx.map(|n| n.get() as i128),
                "slant_n2",
                "nx",
                none,
            )?;
            let x0 = recorded(
                key_f64("slant_o2"),
                a.x0,
                "slant_o2",
                "x0",
                "--inv needs --x0 when the header does not record it",
            )?;
            let dx = recorded(
                key_f64("slant_d2"),
                a.dx,
                "slant_d2",
                "dx",
                "--inv needs --dx when the header does not record it",
            )?;
            for (key, v) in [("x0", x0), ("dx", dx)] {
                if !v.is_finite() {
                    bail!("--{key}={} is not finite", token::double(v));
                }
            }
            if nx < 1 {
                bail!("the offset axis to restore is empty");
            }
            // with --x each trace has its offset, and dx is only the header's
            if dx == 0.0 && a.x.is_none() {
                bail!(
                    "the offsets to restore are x0 + j dx with dx 0, one offset for every trace; give --x with the offsets"
                );
            }
            (nx as usize, x0, dx)
        } else {
            (0, 0.0, 0.0)
        };

        // x gives one offset per trace in place of o2 and d2 (the
        // forward's input traces) or x0 and dx (the adjoint's output
        // ones); the forward's slope unit is then over x's unit1
        let mut xunit = a2.unit.clone();
        let xoff = match &a.x {
            Some(p) => {
                let (v, u) = side::offsets(p, if a.inv { nx } else { n2 })?;
                xunit = Some(u);
                Some(v)
            }
            None => {
                if a.inv
                    && let Some(s) = m.get("slant_x")
                {
                    self.notes.say(format!(
                        "the forward took its offsets from x={s}, and without x= the adjoint spreads to x0 + j dx \
                         of the axis it restores"
                    ));
                }
                None
            }
        };
        if !a.inv
            && a.x.is_none()
            && let Some(note) = trace_axis_note(m)
        {
            self.notes.say(note);
        }
        // --np and --nx are counts of any size, and the panel they lay
        // out must be one memory can be asked for
        let (nout, what) = if a.inv {
            (nx, "offsets to restore")
        } else {
            (a.np.map_or(0, NonZeroUsize::get), "slopes")
        };
        let gathers: usize = m.counts()[2..].iter().product();
        let bytes = gathers
            .checked_mul(n1)
            .and_then(|s| s.checked_mul(nout))
            .and_then(|s| s.checked_mul(dtype.size()));
        if bytes.is_none_or(|b| b > isize::MAX as usize) {
            bail!(
                "{nout} {what} of {n1} samples each, for a gather count of {gathers}, are more than memory can hold"
            );
        }

        let steps =
            |o: f64, d: f64, n: usize| (0..n).map(|k| o + k as f64 * d).collect::<Vec<f64>>();
        let mut meta = m.clone();
        let run = if a.inv {
            let label = m
                .get("slant_label2")
                .map(Value::to_string)
                .unwrap_or_else(|| "Offset".into());
            let unit = m.get("slant_unit2").map(Value::to_string);
            meta.remove_prefix("slant_");
            meta.axes[1] = Axis {
                n: nx,
                d: dx,
                o: x0,
                label: Some(label),
                unit,
            };
            let x = xoff.unwrap_or_else(|| steps(x0, dx, nx));
            SlantRun {
                inv: true,
                n1,
                d1,
                nin: n2,
                p: steps(a2.o, a2.d, n2),
                x,
            }
        } else {
            let (p0, dp, np) = (
                a.p0.unwrap_or(0.0),
                a.dp.map_or(0.0, Positive::get),
                a.np.map_or(0, NonZeroUsize::get),
            );
            let unit = match (a1.unit.as_deref(), xunit.as_deref()) {
                (Some(t), Some(x)) if !t.is_empty() && !x.is_empty() => Some(format!("{t}/{x}")),
                _ => None,
            };
            meta.axes[1] = Axis {
                n: np,
                d: dp,
                o: p0,
                label: Some("Slope".into()),
                unit,
            };
            meta.set("slant_n2", n2 as i64)?;
            meta.set("slant_o2", a2.o)?;
            meta.set("slant_d2", a2.d)?;
            if let Some(l) = &a2.label {
                meta.set("slant_label2", l.as_str())?;
            }
            if let Some(u) = &a2.unit {
                meta.set("slant_unit2", u.as_str())?;
            }
            if let Some(p) = &a.x {
                meta.set("slant_x", p.to_string_lossy().into_owned())?;
            }
            let x = xoff.unwrap_or_else(|| steps(a2.o, a2.d, n2));
            SlantRun {
                inv: false,
                n1,
                d1,
                nin: n2,
                p: steps(p0, dp, np),
                x,
            }
        };
        // no samples in: none out, unless the panel would be made of none
        if holds_nothing(m) {
            if !holds_nothing(&meta) {
                bail!("the input holds nothing to stack");
            }
            return Ok(nothing(meta, dtype));
        }
        Ok(Started {
            meta,
            dtype,
            run: Run::Slab(2, Box::new(run)),
        })
    }
}

/// The stack or its adjoint over every gather: `nin` traces of `n1`
/// samples in, the slopes `p` and the offsets `x`.
struct SlantRun {
    inv: bool,
    n1: usize,
    d1: Positive,
    nin: usize,
    p: Vec<f64>,
    x: Vec<f64>,
}

impl SlantRun {
    fn gathers<T: Real>(&self, v: &[T]) -> Vec<T> {
        use rayon::prelude::*;
        let nout = if self.inv { self.x.len() } else { self.p.len() };
        let (gin, gout) = (self.n1 * self.nin, self.n1 * nout);
        assert!(v.len().is_multiple_of(gin), "a partial gather");
        let mut out = vec![T::zero(); v.len() / gin * gout];
        v.par_chunks_exact(gin)
            .zip(out.par_chunks_exact_mut(gout))
            .for_each(|(g, o)| {
                if self.inv {
                    slant::adjoint(g, &self.p, &self.x, self.n1, self.d1, o);
                } else {
                    slant::forward(g, &self.x, &self.p, self.n1, self.d1, o);
                }
            });
        out
    }
}

impl SlabRun for SlantRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.gathers(&v)),
            Block::F64(v) => Block::F64(self.gathers(&v)),
            _ => bail!("slant was handed samples of the wrong type"),
        })
    }
}

// ---- nmo and inmo -------------------------------------------------------------

/// What `gb nmo` and `gb inmo` are given: one rms velocity (`--v`) or a
/// file of one trace of them (`--vel`), the offsets of `--x` in place of
/// o2 + j d2, and nmo's stretch mute (`--str`, 0 for none, as inmo has
/// it).
#[derive(Debug, Clone, Default)]
pub struct MoveoutArgs {
    pub v: Option<f64>,
    pub vel: Option<String>,
    pub x: Option<PathBuf>,
    pub stretch: f64,
}

impl MoveoutArgs {
    /// The checks before any input: one velocity, a positive one, and a
    /// stretch mute above 1 or none.
    fn check(&self) -> Result<()> {
        match (self.v, &self.vel) {
            (Some(_), Some(_)) => bail!("--v and --vel say the velocity twice; use one"),
            (None, None) => bail!("no --v or --vel names a velocity"),
            _ => {}
        }
        if let Some(v) = self.v {
            if !v.is_finite() {
                bail!("--v={} is not finite", token::double(v));
            }
            if v.is_nan() || v <= 0.0 {
                bail!("--v={} is not a velocity", token::double(v));
            }
        }
        if !self.stretch.is_finite() {
            bail!("--str={} is not finite", token::double(self.stretch));
        }
        if self.stretch != 0.0 && self.stretch <= 1.0 {
            bail!(
                "--str={} must be above 1 (0 mutes nothing)",
                token::double(self.stretch)
            );
        }
        Ok(())
    }

    /// The moveout of an input whose header is `m`: its axes checked,
    /// then `--x` and `--vel` read whole, as the C tools read them after
    /// opening the input. `slip` refuses a number given as `--vel` as
    /// such (nmo); inmo tries it as a file, as its C tool does. The flag
    /// is whether the velocities were double, which makes the output
    /// double.
    fn moveout(&self, m: &Meta, slip: bool) -> Result<(Moveout, bool)> {
        if m.axes.len() < 2 {
            bail!("the input has no axis 2 to carry offsets");
        }
        let (a1, a2) = (&m.axes[0], &m.axes[1]);
        let n1 = a1.n;
        if n1 < 2 {
            bail!("axis 1 needs at least two samples to interpolate between");
        }
        let d1 = a1.interval(1)?;
        let mut keys = vec![("o1", a1.o)];
        if self.x.is_none() {
            keys.extend([("d2", a2.d), ("o2", a2.o)]);
        }
        for (key, v) in keys {
            if !v.is_finite() {
                bail!("{key}={} is not finite", token::double(v));
            }
        }
        if a1.o.is_nan() || a1.o < 0.0 {
            bail!(
                "the time axis starts at o1={}; moveout wants zero-offset time, at or after zero",
                token::double(a1.o)
            );
        }
        let x = match &self.x {
            Some(p) => Some(side::offsets(p, a2.n)?.0),
            None => None,
        };
        let (vel, dbl) = match (&self.vel, self.v) {
            (Some(path), _) => {
                // --vel names a file and --v a number; a number given as
                // --vel is the one slip "cannot open" would not explain
                if slip && parse_double(path).is_some() {
                    bail!(
                        "--vel={path} is a number, and --vel names a velocity file; a constant velocity is \
                         --v={path}"
                    );
                }
                let s = side::read_real("vel", Path::new(path))?;
                let one = s.meta.axes.first().is_some_and(|a| {
                    s.values.len() == a.n && a.n == n1 && a.d == a1.d && a.o == a1.o
                });
                if !one {
                    bail!(
                        "--vel must hold a single trace on the input's exact time axis (same n1, d1, o1)"
                    );
                }
                if let Some(i) = s.values.iter().position(|v| v.is_nan() || *v <= 0.0) {
                    bail!(
                        "--vel holds {} at sample {}, not a velocity",
                        token::double(s.values[i]),
                        i + 1
                    );
                }
                let dbl = s.is_double();
                (s.values, dbl)
            }
            (None, Some(v)) => (vec![v; n1], false),
            (None, None) => bail!("no --v or --vel names a velocity"),
        };
        Ok((
            Moveout {
                n1,
                o1: a1.o,
                d1,
                vel,
                n2: a2.n,
                o2: a2.o,
                d2: a2.d,
                x,
            },
            dbl,
        ))
    }
}

struct MoveoutSpec {
    args: MoveoutArgs,
    inverse: bool,
    notes: Notes,
}

/// `gb nmo`: each gather (axes 1 and 2) corrected for normal moveout,
/// the whole input at once, as the C tool holds it. The lines the tool
/// says of its input go to `notes`.
pub fn nmo(args: MoveoutArgs, notes: Notes) -> Result<Step> {
    args.check()?;
    Ok(Box::new(MoveoutSpec {
        args,
        inverse: false,
        notes,
    }))
}

/// `gb inmo`: each gather's moveout put back, the inverse of nmo under
/// the same velocity, the whole input at once. `args.stretch` is not
/// read. The lines the tool says of its input go to `notes`.
pub fn inmo(args: MoveoutArgs, notes: Notes) -> Result<Step> {
    let args = MoveoutArgs {
        stretch: 0.0,
        ..args
    };
    args.check()?;
    Ok(Box::new(MoveoutSpec {
        args,
        inverse: true,
        notes,
    }))
}

impl StepSpec for MoveoutSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let tool = if self.inverse { "inmo" } else { "nmo" };
        real_only(tool, dtype)?;
        let (mo, dbl) = self.args.moveout(m, !self.inverse)?;
        // the output is double when the gather or --vel is
        let out = if dtype == Dtype::F64 || dbl {
            Dtype::F64
        } else {
            Dtype::F32
        };
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), out));
        }
        let trace = if self.args.x.is_none() {
            trace_axis_note(m)
        } else {
            None
        };
        let notes = self.notes.clone();
        let gathers = m.counts().iter().skip(2).product();
        let run: Box<dyn SlabRun> = if self.inverse {
            Box::new(MoveoutRun {
                kern: Inmo { mo },
                tool,
                notes,
                trace,
                out,
                gathers,
            })
        } else {
            Box::new(MoveoutRun {
                kern: Nmo {
                    mo,
                    stretch: self.args.stretch,
                },
                tool,
                notes,
                trace,
                out,
                gathers,
            })
        };
        Ok(Started {
            meta: m.clone(),
            dtype: out,
            run: Run::Slab(2, run),
        })
    }
}

struct MoveoutRun<K> {
    kern: K,
    tool: &'static str,
    notes: Notes,
    trace: Option<String>,
    out: Dtype,
    gathers: usize,
}

/// A few gathers at a time; what the moveout makes of the geometry (the
/// same for every gather) is said with the first, for all of them.
impl<K: Correction> SlabRun for MoveoutRun<K> {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let n = b.len();
        if first == 0 {
            if let Some(line) = &self.trace {
                self.notes.say(line.clone());
            }
            for line in self.kern.notes(self.gathers) {
                self.notes.say(line);
            }
        }
        Ok(match (b, self.out) {
            (Block::F32(v), Dtype::F32) => {
                let mut o = vec![0.0f32; n];
                self.kern.apply(&v, &mut o);
                Block::F32(o)
            }
            (Block::F32(v), _) => {
                let mut o = vec![0.0f64; n];
                self.kern.apply(&v, &mut o);
                Block::F64(o)
            }
            (Block::F64(v), _) => {
                let mut o = vec![0.0f64; n];
                self.kern.apply(&v, &mut o);
                Block::F64(o)
            }
            _ => bail!("{} was handed samples of the wrong type", self.tool),
        })
    }
}

// ---- velan --------------------------------------------------------------------

struct VelanSpec {
    v: Velan,
    x: Option<PathBuf>,
    notes: Notes,
}

/// `gb velan`: the semblance panel of each CMP gather, axis 2 offset in
/// and velocity out, the offsets o2 + j d2 or those of the file `x`
/// (`--x`). A trace-number axis 2 taken for offsets is said in `notes`
/// once the input is read. The whole input is held, as the C tool holds
/// it.
pub fn velan(v: Velan, x: Option<PathBuf>, notes: Notes) -> Result<Step> {
    Ok(Box::new(VelanSpec { v, x, notes }))
}

impl StepSpec for VelanSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("velan", dtype)?;
        if m.axes.len() < 2 {
            bail!("the input has no axis 2 to carry offsets");
        }
        let (a1, a2) = (&m.axes[0], &m.axes[1]);
        if a1.n < 2 {
            bail!("axis 1 needs at least two samples to interpolate between");
        }
        let d1 = a1.interval(1)?;
        let mut header = vec![("o1", a1.o)];
        if self.x.is_none() {
            header.extend([("d2", a2.d), ("o2", a2.o)]);
        }
        if let Some((key, v)) = header.into_iter().find(|(_, v)| !v.is_finite()) {
            bail!("{key}={} is not finite", token::double(v));
        }
        // o1 is finite here
        if a1.o < 0.0 {
            bail!(
                "the time axis starts at o1={}; moveout wants zero-offset time, at or after zero",
                token::double(a1.o)
            );
        }
        // --x gives one offset per trace in place of o2 + j d2, and its
        // unit1 names the velocity unit in place of unit2 (issue #285)
        let (offsets, xunit, note) = match &self.x {
            Some(p) => {
                let (x, unit) = side::offsets(p, a2.n)?;
                (x, Some(unit), None)
            }
            None => (
                (0..a2.n).map(|j| a2.o + j as f64 * a2.d).collect(),
                a2.unit.clone(),
                trace_axis_note(m),
            ),
        };
        let nv = self.v.nv.get();
        if m.counts()[2..]
            .iter()
            .product::<usize>()
            .checked_mul(a1.n)
            .and_then(|s| s.checked_mul(nv))
            .is_none()
        {
            bail!("out of memory");
        }
        let mut meta = m.clone();
        meta.axes[1] = self.v.axis(xunit.as_deref(), a1.unit.as_deref());
        // no gathers: no panels; gathers of no offsets would make panels
        // of nothing, which is refused
        if holds_nothing(m) {
            if !holds_nothing(&meta) {
                bail!("the input holds nothing to scan");
            }
            return Ok(nothing(meta, dtype));
        }
        let scan = Scan {
            n1: a1.n,
            o1: a1.o,
            d1,
            offsets,
            v: self.v,
        };
        let run = VelanRun {
            scan,
            note,
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta,
            dtype,
            run: Run::Slab(2, Box::new(run)),
        })
    }
}

struct VelanRun {
    scan: Scan,
    note: Option<String>,
    notes: Notes,
}

impl SlabRun for VelanRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        if first == 0
            && let Some(note) = &self.note
        {
            self.notes.say(note.clone());
        }
        Ok(match b {
            Block::F32(v) => Block::F32(self.scan.panels(&v)),
            Block::F64(v) => Block::F64(self.scan.panels(&v)),
            _ => bail!("velan was handed samples of the wrong type"),
        })
    }
}

// ---- beamsteer ----------------------------------------------------------------

struct BeamsteerSpec {
    b: Beamsteer,
    recs: PathBuf,
    stack: bool,
}

/// `gb beamsteer`: the slowness panel of each window (time on axis 1,
/// receivers on axis 2, windows on axis 3), the receivers at the
/// coordinates of the file `recs` (`--recs`), or with `stack` the panels
/// of every window summed into one. A window at a time, or with `stack`
/// the whole input at once.
pub fn beamsteer(b: Beamsteer, recs: PathBuf, stack: bool) -> Result<Step> {
    b.check()?;
    Ok(Box::new(BeamsteerSpec { b, recs, stack }))
}

impl StepSpec for BeamsteerSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("beamsteer", dtype)?;
        if m.axes.len() < 2 {
            bail!("a window needs receivers on axis 2");
        }
        if let Some((i, a)) = m.axes.iter().enumerate().skip(3).find(|(_, a)| a.n > 1) {
            bail!(
                "axis {} has {} indices; windows live on axis 3, so put or transp first",
                i + 1,
                a.n
            );
        }
        let (a1, n2) = (&m.axes[0], m.axes[1].n);
        if a1.n < 2 || n2 < 2 {
            bail!("a window needs at least two samples and two receivers");
        }
        let d1 = a1.interval(1)?;
        // recs is a table of coordinates, not samples: its type does not
        // set the output's
        let recs = side::read_real("recs", &self.recs)?;
        if recs.meta.axes.first().is_none_or(|a| a.n != 2) || recs.values.len() != 2 * n2 {
            bail!("--recs must be n1=2 by n2={n2}");
        }
        let steer = self.b.plan(a1.n, d1, recs.values.as_chunks::<2>().0)?;
        let mut meta = m.clone();
        meta.axes[0] = self.b.axis();
        meta.axes[1] = self.b.axis();
        // which way p points goes with the panel, so a reader need not
        // assume it
        meta.set("beamsteer_slowness", "propagation")?;
        let nwin = m.axes.get(2).map_or(1, |a| a.n);
        let npan = if self.stack { 1 } else { nwin };
        match meta.axes.get_mut(2) {
            Some(a) => a.n = npan,
            None => meta.axes.push(Axis {
                n: npan,
                d: 1.0,
                o: 0.0,
                label: Some("Window".into()),
                unit: None,
            }),
        }
        if self.stack {
            // one panel, whatever the axes past 3 held (an empty one too)
            for a in &mut meta.axes[3..] {
                a.n = 1;
            }
            return Ok(Started {
                meta,
                dtype,
                run: Run::Whole(Box::new(BeamsteerRun(steer))),
            });
        }
        if holds_nothing(m) {
            return Ok(nothing(meta, dtype));
        }
        Ok(Started {
            meta,
            dtype,
            run: Run::Slab(2, Box::new(BeamsteerRun(steer))),
        })
    }
}

struct BeamsteerRun(Steer);

/// A few windows at a time, each window's receivers transformed and its
/// grid swept on every thread.
impl SlabRun for BeamsteerRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.0.panels(&v)),
            Block::F64(v) => Block::F64(self.0.panels(&v)),
            _ => bail!("beamsteer was handed samples of the wrong type"),
        })
    }

    fn more(&self, _n: usize) -> usize {
        self.0.bytes(rayon::current_num_threads())
    }
}

/// Every window at once, the panels summed into one.
impl WholeRun for BeamsteerRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.0.stacked(&v)),
            Block::F64(v) => Block::F64(self.0.stacked(&v)),
            _ => bail!("beamsteer was handed samples of the wrong type"),
        })
    }
}

// ---- dispersion ---------------------------------------------------------------

struct DispersionSpec {
    d: Dispersion,
    x: Option<PathBuf>,
    notes: Notes,
}

/// `gb dispersion`: the phase-shift panel of each gather (time on axis 1,
/// traces at offsets on axis 2, gathers on axes 3 and up), the offsets
/// `o2 + j d2` or those of the file `x` (`--x`), a row for every gather
/// or a row per gather. An axis 2 with no unit read as the offsets is said in
/// `notes`. The whole input is held, as the C tool holds it, since the
/// header counts the live traces of every gather.
pub fn dispersion(d: Dispersion, x: Option<PathBuf>, notes: Notes) -> Result<Step> {
    d.check()?;
    Ok(Box::new(DispersionSpec { d, x, notes }))
}

impl StepSpec for DispersionSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// The panels, the transform's rows and the gathers' spectra are held
    /// to the pipeline's budget (--mem) beside the input, before the
    /// transform is planned.
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        real_only("dispersion", dtype)?;
        if m.axes.len() < 2 {
            bail!("a gather needs traces on axis 2");
        }
        let (a1, a2) = (&m.axes[0], &m.axes[1]);
        let (n1, n2) = (a1.n, a2.n);
        if n1 < 2 || n2 < 2 {
            bail!("a gather needs at least two samples and two traces");
        }
        let Some(ng) = m.counts()[2..]
            .iter()
            .try_fold(1usize, |p, &n| p.checked_mul(n))
        else {
            bail!("the input holds more gathers than can be counted")
        };
        let d1 = a1.interval(1)?;
        // time runs from the source: a two-sided lag gather starts before
        // zero, and its acausal lags would be taken for arrivals
        if a1.o < 0.0 {
            bail!(
                "axis 1 starts at o1={}, before zero, as a two-sided lag gather does; run window --min=1=0 first",
                token::double(a1.o)
            );
        }
        let band = self.d.band(n1, d1)?;
        // --x holds one row of n2 offsets for every gather, or a row per
        // gather; it is a table of offsets, so its type does not set the
        // output's
        let (xs, xunit, note) = match &self.x {
            Some(p) => {
                let s = side::read_real("x", p)?;
                let nx = s.values.len();
                let per = n2.checked_mul(ng);
                if nx != n2 && (ng < 2 || Some(nx) != per) {
                    if ng < 2 {
                        bail!("--x holds {nx} offsets for {n2} traces");
                    }
                    bail!(
                        "--x holds {nx} offsets for {ng} gathers of {n2} traces; give {n2}, one row for every \
                         gather, or {}, a row per gather",
                        n2 as u128 * ng as u128
                    );
                }
                let unit = s.unit1();
                (s.values, Some(unit), None)
            }
            None => {
                // a float gather's offsets are held as float, as C holds
                // them, so offsets that one float cannot tell apart are two
                // traces at one offset
                let at = |j: usize| a2.o + j as f64 * a2.d;
                let xs = if dtype == Dtype::F32 {
                    (0..n2).map(|j| at(j) as f32 as f64).collect()
                } else {
                    (0..n2).map(at).collect()
                };
                // an axis 2 with no unit is not known to hold offsets (a
                // Receiver or Trace axis counts traces): say what is read
                let note = a2.unit.as_deref().is_none_or(str::is_empty).then(|| {
                    let label = match a2.label.as_deref() {
                        Some(l) if !l.is_empty() => format!("label2=\"{l}\""),
                        _ => "no label2".into(),
                    };
                    format!(
                        "axis 2 of the input ({label}, o2={}, d2={}, no unit2) is read as the offsets; if it does not \
                         hold them, give one offset per trace with --x",
                        token::double(a2.o),
                        token::double(a2.d)
                    )
                });
                (xs, a2.unit.clone(), note)
            }
        };
        let offsets = self.d.rows(&xs, n2)?;
        // every panel at once beside the input, and per thread a gather's
        // panel in double, spectra and transform rows
        let nv = self.d.nv.get();
        let Some(out) = band.nk.checked_mul(nv).and_then(|p| p.checked_mul(ng)) else {
            bail!(
                "{ng} panels of {} frequencies by {nv} velocities are more samples than can be counted",
                band.nk
            )
        };
        let threads = rayon::current_num_threads().min(ng.max(1));
        let need = out as f64 * dtype.size() as f64
            + self.d.working_bytes(band, offsets.widest(), threads);
        let room = budget.min(isize::MAX as u64) as f64;
        if need > room {
            bail!(
                "the panels and transforms need about {} GB beside the input ({ng} panels of {} frequencies by {nv} \
                 velocities, a transform of {} samples), more than the {} GB budget; narrow the band or the \
                 velocities, shorten --pad, or give a larger --mem (gigabytes)",
                mem::gigabytes(need, true),
                band.nk,
                band.nfft,
                mem::gigabytes(room, false)
            );
        }
        let mut meta = m.clone();
        meta.axes[0] = frequency_axis(band, a1.unit.as_deref());
        meta.axes[1] = self.d.axis(xunit.as_deref(), a1.unit.as_deref());
        // how the panel was normalized goes with it, so a reader knows
        // whether it is a coherence; the live count comes once the data has
        meta.set("dispersion_live", PENDING)?;
        meta.set("dispersion_norm", if self.d.norm { "y" } else { "n" })?;
        meta.set("dispersion_fnorm", if self.d.fnorm { "y" } else { "n" })?;
        let run = DispersionRun {
            t: self.d.plan(n1, d1, n2, band, offsets),
            note,
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta,
            dtype,
            run: Run::Whole(Box::new(run)),
        })
    }
}

struct DispersionRun {
    t: Transform,
    note: Option<String>,
    notes: Notes,
}

/// Every gather at once, in parallel; the header's live count is the
/// fewest over all of them.
impl WholeRun for DispersionRun {
    fn run(&self, b: Block) -> Result<Block> {
        Ok(self.run_keyed(b)?.0)
    }

    fn run_keyed(&self, b: Block) -> Result<(Block, Vec<(String, Value)>)> {
        if let Some(note) = &self.note {
            self.notes.say(note.clone());
        }
        let (out, live) = match b {
            Block::F32(v) => {
                let (p, l) = self.t.panels(&v);
                (Block::F32(p), l)
            }
            Block::F64(v) => {
                let (p, l) = self.t.panels(&v);
                (Block::F64(p), l)
            }
            _ => bail!("dispersion was handed samples of the wrong type"),
        };
        // a count of traces, which an axis bounds far below i64's range
        Ok((
            out,
            vec![("dispersion_live".into(), Value::Int(live as i64))],
        ))
    }
}

// ---- correlate ----------------------------------------------------------------

/// What `gb correlate` is asked: the second input and the window of lags
/// (in samples; left out, every lag at which the traces overlap).
#[derive(Debug, Clone, PartialEq)]
pub struct CorrelateArgs {
    pub with: PathBuf,
    pub maxlag: Option<i64>,
    pub minlag: Option<i64>,
}

struct CorrelateSpec(CorrelateArgs);

/// `gb correlate`: each trace of the input correlated along axis 1 with
/// the second input onto a lag axis, with its one trace or with its trace
/// of the same place. The second input is read whole when the step
/// starts; the first streams.
pub fn correlate(a: CorrelateArgs) -> Result<Step> {
    Ok(Box::new(CorrelateSpec(a)))
}

impl StepSpec for CorrelateSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("correlate", dtype)?;
        let a1 = match m.axes.first() {
            Some(a) if a.n >= 1 => a.clone(),
            _ => bail!("the first input has no axis 1 to correlate along"),
        };
        let d1 = a1.interval(1)?.get();
        let b = side::read_real_or_stdin("with", &self.0.with)?;
        let b1 = match b.meta.axes.first() {
            Some(a) if a.n >= 1 => a.clone(),
            _ => bail!("the second input has no axis 1 to correlate along"),
        };
        if b1.d != a1.d {
            bail!(
                "the second input's d1={} is not the first's d1={}",
                token::double(b1.d),
                token::double(a1.d)
            );
        }
        let (na, nb) = (a1.n, b1.n);
        // pairwise: as many traces as the first, every axis but axis 1 the
        // same; axis 1 may differ in length
        let one_b = b.values.len() == nb;
        if !one_b {
            for k in 1..m.axes.len().max(b.meta.axes.len()) {
                let (ka, kb) = (
                    m.axes.get(k).map_or(1, |x| x.n),
                    b.meta.axes.get(k).map_or(1, |x| x.n),
                );
                if ka != kb {
                    bail!(
                        "the second input must be one trace, or as many traces as the first with every axis but \
                         axis 1 the same; its axis {} has {kb} samples where the first's has {ka}",
                        k + 1
                    );
                }
            }
        }
        let lags = Lags::new(na, nb, self.0.maxlag, self.0.minlag)?;
        let out = if dtype == Dtype::F64 || b.is_double() {
            Dtype::F64
        } else {
            Dtype::F32
        };
        let mut meta = m.clone();
        let o = snap(a1.o - b1.o + lags.min() as f64 * d1);
        meta.axes[0] = Axis {
            n: lags.len(),
            o,
            label: Some("Lag".into()),
            ..a1
        };
        if holds_nothing(m) {
            return Ok(nothing(meta, out));
        }
        Ok(Started {
            meta,
            dtype: out,
            run: Run::Trace(Box::new(CorrelateRun {
                b: b.values,
                nb,
                one_b,
                na,
                lags,
                wide: out == Dtype::F64,
            })),
        })
    }
}

/// The correlation of every trace: the second input's samples in double,
/// `nb` to a trace, one trace for all or one for each.
struct CorrelateRun {
    b: Vec<f64>,
    nb: usize,
    one_b: bool,
    na: usize,
    lags: Lags,
    /// Whether the output is double, as it is for a float input when the
    /// second input is double.
    wide: bool,
}

impl CorrelateRun {
    /// The traces of `v`, the first of them the input's trace `first`,
    /// in parallel, each one's lags summed as on one thread.
    fn traces<T: Real, U: Real>(&self, v: &[T], first: usize) -> Vec<U> {
        use rayon::prelude::*;
        let (na, nb, nl) = (self.na, self.nb, self.lags.len());
        assert!(v.len().is_multiple_of(na), "a partial trace");
        let mut out = vec![U::zero(); v.len() / na * nl];
        out.par_chunks_exact_mut(nl)
            .zip(v.par_chunks_exact(na))
            .enumerate()
            .for_each(|(j, (o, a))| {
                let b = if self.one_b {
                    &self.b[..]
                } else {
                    &self.b[(first + j) * nb..][..nb]
                };
                correlate::lags(a, b, self.lags.min(), o);
            });
        out
    }
}

impl TraceRun for CorrelateRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) if self.wide => Block::F64(self.traces(&v, first)),
            Block::F32(v) => Block::F32(self.traces(&v, first)),
            Block::F64(v) => Block::F64(self.traces(&v, first)),
            _ => bail!("correlate was handed samples of the wrong type"),
        })
    }
}

/// What `gb convolve` is given: the filter's file.
#[derive(Debug, Clone, PartialEq)]
pub struct ConvolveArgs {
    pub filter: PathBuf,
}

struct ConvolveSpec(ConvolveArgs);

/// `gb convolve`: each trace of the input convolved along axis 1 with
/// the one-trace filter, whose o1 is its first tap's lag, on the input's
/// grid. The filter is read when the step starts; the input streams.
pub fn convolve(a: ConvolveArgs) -> Result<Step> {
    Ok(Box::new(ConvolveSpec(a)))
}

impl StepSpec for ConvolveSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("convolve", dtype)?;
        let a1 = match m.axes.first() {
            Some(a) if a.n >= 1 => a.clone(),
            _ => bail!("the input has no axis 1 to convolve along"),
        };
        let single = |m: &Meta| match m.axes.first() {
            Some(a) if a.n >= 1 && m.counts().iter().product::<usize>() == a.n => Ok(a.clone()),
            _ => bail!("the filter must hold a single trace"),
        };
        let f = side::read_real_or_stdin_if("filter", &self.0.filter, |m| single(m).map(drop))?;
        let f1 = single(&f.meta)?;
        let d1 = a1.interval(1)?;
        if f1.d != a1.d {
            bail!(
                "the filter's d1={} is not the data's d1={}",
                token::double(f1.d),
                token::double(a1.d)
            );
        }
        let lag = convolve::first_lag(f1.o, d1, a1.n, f1.n)?;
        let out = if dtype == Dtype::F64 || f.is_double() {
            Dtype::F64
        } else {
            Dtype::F32
        };
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), out));
        }
        let run = ConvolveRun {
            fr: convolve::reversed(&f.values),
            lag,
            n: a1.n,
            wide: out == Dtype::F64,
        };
        Ok(Started {
            meta: m.clone(),
            dtype: out,
            run: Run::Trace(Box::new(run)),
        })
    }
}

/// The convolution of every trace with the filter's taps reversed.
struct ConvolveRun {
    fr: Vec<f64>,
    lag: i64,
    n: usize,
    /// Whether the output is double, as it is for a float input when the
    /// filter is double.
    wide: bool,
}

impl ConvolveRun {
    /// The traces of `v`, in parallel.
    fn traces<T: Real, U: Real>(&self, v: &[T]) -> Vec<U> {
        use rayon::prelude::*;
        let mut out = vec![U::zero(); v.len()];
        out.par_chunks_exact_mut(self.n)
            .zip(v.par_chunks_exact(self.n))
            .for_each(|(o, x)| convolve::trace(x, &self.fr, self.lag, o));
        out
    }
}

impl TraceRun for ConvolveRun {
    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) if self.wide => Block::F64(self.traces(&v)),
            Block::F32(v) => Block::F32(self.traces(&v)),
            Block::F64(v) => Block::F64(self.traces(&v)),
            _ => bail!("convolve was handed samples of the wrong type"),
        })
    }
}

// ---- timeshift ----------------------------------------------------------------

/// What `gb timeshift` is asked: the table of shifts, one for each trace
/// in axis-1 units, the factor on every shift, and how a shift of part of
/// a sample is made.
#[derive(Debug, Clone, PartialEq)]
pub struct TimeshiftArgs {
    pub shifts: PathBuf,
    pub scale: f64,
    pub interp: Interp,
}

struct TimeshiftSpec(TimeshiftArgs, Notes);

/// `gb timeshift`: each trace moved along axis 1 by its own shift. The
/// table is read when the step starts; the input streams. How many traces
/// are shifted wholly past their ends is said to `notes`.
pub fn timeshift(a: TimeshiftArgs, notes: Notes) -> Result<Step> {
    if !a.scale.is_finite() {
        bail!("--scale={} is not finite", token::double(a.scale));
    }
    Ok(Box::new(TimeshiftSpec(a, notes)))
}

impl StepSpec for TimeshiftSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("timeshift", dtype)?;
        let a1 = match m.axes.first() {
            Some(a) if a.n >= 1 => a.clone(),
            _ => bail!("the input holds no samples on axis 1"),
        };
        let d1 = a1.interval(1)?;
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let ntr = m.counts().iter().product::<usize>() / a1.n;
        let table = side::read_real_if("shifts", &self.0.shifts, |t| {
            let held: usize = t.counts().iter().product();
            if held != ntr {
                bail!(
                    "--shifts holds {held} values and the input {ntr} traces: one shift for each trace"
                );
            }
            Ok(())
        })?;
        let shifts = Shifts::new(&table.values, self.0.scale, d1, !table.is_double())?;
        let shifter = Shifter::new(shifts, self.0.interp, a1.n)?;
        let gone = shifter.gone();
        if gone > 0 {
            self.1.say(format!(
                "note: {gone} of {ntr} traces are shifted past their ends by more than {}, and are zero",
                token::double(a1.n as f64 * d1.get())
            ));
        }
        let run = TimeshiftRun { shifter, n: a1.n };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Trace(Box::new(run)),
        })
    }
}

/// Every trace shifted by its own shift.
struct TimeshiftRun {
    shifter: Shifter,
    n: usize,
}

impl TimeshiftRun {
    /// The traces of `v`, the first of them the input's trace `first`,
    /// in parallel.
    fn traces<T: Real>(&self, v: &[T], first: usize) -> Vec<T> {
        use rayon::prelude::*;
        assert!(v.len().is_multiple_of(self.n), "a partial trace");
        let mut out = vec![T::zero(); v.len()];
        out.par_chunks_exact_mut(self.n)
            .zip(v.par_chunks_exact(self.n))
            .enumerate()
            .for_each_init(
                || self.shifter.work(),
                |w, (j, (o, x))| self.shifter.trace(first + j, x, w, o),
            );
        out
    }
}

impl TraceRun for TimeshiftRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        Ok(match b {
            Block::F32(v) => Block::F32(self.traces(&v, first)),
            Block::F64(v) => Block::F64(self.traces(&v, first)),
            _ => bail!("timeshift was handed samples of the wrong type"),
        })
    }
}

// ---- matchfilter -------------------------------------------------------------

/// W of a matchfilter run, complex, with the header it is written under,
/// kept for the tool to write as --specout once the run is done. Clones
/// share it.
#[derive(Debug, Clone, Default)]
pub struct Spectrum(std::sync::Arc<Mutex<Option<Held>>>);

/// W, complex, and the header it is written under.
type Held = (Meta, Vec<Complex<f32>>);

impl Spectrum {
    /// W and its header, once a run has made them.
    pub fn take(&self) -> Option<Held> {
        self.0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .take()
    }

    fn put(&self, held: Held) {
        *self
            .0
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner) = Some(held);
    }
}

/// What `gb matchfilter` is asked: the modelled gather, and the filter's
/// options.
#[derive(Debug, Clone, PartialEq)]
pub struct MatchfilterArgs {
    pub green: PathBuf,
    pub params: MatchParams,
}

struct MatchfilterSpec(MatchfilterArgs, Spectrum);

/// `gb matchfilter`: the one filter that takes every trace of the green
/// gather to the matching trace of the input, at the lags asked for, one
/// trace. Both gathers stream, the green one read beside the input a
/// block at a time; W goes to `spectrum`.
pub fn matchfilter(a: MatchfilterArgs, spectrum: Spectrum) -> Result<Step> {
    Ok(Box::new(MatchfilterSpec(a, spectrum)))
}

impl StepSpec for MatchfilterSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// The transform's buffers are held to the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        let green = crate::io::Reader::open_within(Some(&self.0.green), Some(budget))?;
        real_only("matchfilter", dtype)?;
        let gtype = green.dtype();
        if Precision::of(gtype).is_none() {
            bail!(
                "--green must be float or double, and {} is {}",
                self.0.green.display(),
                gtype.name()
            );
        }
        let a1 = match m.axes.first() {
            Some(a) if a.n >= 2 => a.clone(),
            _ => bail!("a gather needs time on axis 1, two samples or more"),
        };
        let d1 = a1.interval(1)?;
        let gm = green.meta();
        let g1 = gm
            .axes
            .first()
            .cloned()
            .unwrap_or_else(|| Axis::new(1, 1.0, 0.0));
        let (total, gtotal): (usize, usize) =
            (m.counts().iter().product(), gm.counts().iter().product());
        if g1.n != a1.n || g1.d != a1.d || g1.o != a1.o || gtotal != total {
            bail!(
                "--green must have the input's time axis and traces: it has n1={} d1={} o1={} and {gtotal} samples, \
                 the input n1={} d1={} o1={} and {total}",
                g1.n,
                token::double(g1.d),
                token::double(g1.o),
                a1.n,
                token::double(a1.d),
                token::double(a1.o)
            );
        }
        let plan = self.0.params.plan(a1.n, d1, budget)?;
        if holds_nothing(m) {
            bail!("no trace pair holds samples in both gathers, so there is nothing to match");
        }
        let mut meta = m.clone();
        meta.axes[0] = Axis {
            n: plan.nlag(),
            o: snap(d1.get() * plan.jmin() as f64),
            label: Some("Lag".into()),
            ..a1.clone()
        };
        for ax in &mut meta.axes[1..] {
            *ax = Axis::new(1, 1.0, 0.0);
        }
        let (nc, df) = plan.bins();
        let mut spec = m.clone();
        spec.axes[0] = Axis {
            label: Some("Frequency".into()),
            unit: Some("Hz".into()),
            ..Axis::new(nc, df, 0.0)
        };
        for ax in &mut spec.axes[1..] {
            *ax = Axis::new(1, 1.0, 0.0);
        }
        let state = MatchState {
            next: 0,
            green,
            sums: Some(plan.sums()),
        };
        let run = MatchfilterRun {
            plan,
            n1: a1.n,
            ntr: total / a1.n,
            dtype,
            gtype,
            state: Mutex::new(state),
            spec,
            spectrum: self.1.clone(),
        };
        Ok(Started {
            meta,
            dtype,
            run: Run::Trace(Box::new(run)),
        })
    }
}

/// Where a matchfilter run is: the next trace expected, the green gather
/// read up to it, and the sums so far.
struct MatchState {
    next: usize,
    green: crate::io::Reader,
    sums: Option<matchfilter::Sums>,
}

struct MatchfilterRun {
    plan: matchfilter::Plan,
    n1: usize,
    ntr: usize,
    dtype: Dtype,
    gtype: Dtype,
    state: Mutex<MatchState>,
    /// The header W is written under.
    spec: Meta,
    /// Where W goes.
    spectrum: Spectrum,
}

impl MatchfilterRun {
    fn add<T: Real>(&self, sums: &mut matchfilter::Sums, d: &[T], g: &Block) -> Result<()> {
        match g {
            Block::F32(g) => self.plan.add(sums, d, g),
            Block::F64(g) => self.plan.add(sums, d, g),
            _ => bail!("--green was read as samples of the wrong type"),
        }
        Ok(())
    }
}

impl TraceRun for MatchfilterRun {
    /// The files --green reads, which no output may overwrite while the
    /// trace pairs are taken from them.
    fn reads(&self) -> Vec<PathBuf> {
        self.state
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .green
            .files()
    }

    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let mut st = self
            .state
            .lock()
            .map_err(|_| Error::new("an earlier block failed"))?;
        let n = b.len() / self.n1;
        if first != st.next {
            bail!(
                "matchfilter was handed trace {first} where it expected trace {}",
                st.next
            );
        }
        let g = Block::read(&mut st.green, self.gtype, n * self.n1).map_err(|e| {
            if e.message() == "the input ended early" {
                Error::new("--green ended early")
            } else {
                e.from_step("--green")
            }
        })?;
        let mut sums = st
            .sums
            .take()
            .ok_or_else(|| Error::new("matchfilter ran past its last trace"))?;
        match &b {
            Block::F32(d) => self.add(&mut sums, d, &g)?,
            Block::F64(d) => self.add(&mut sums, d, &g)?,
            _ => bail!("matchfilter was handed samples of the wrong type"),
        }
        st.next += n;
        if st.next < self.ntr {
            st.sums = Some(sums);
            return Ok(Block::empty(self.dtype));
        }
        st.green.end().map_err(|e| e.from_step("--green"))?;
        let (w, spectrum) = self.plan.finish(sums)?;
        self.spectrum.put((
            self.spec.clone(),
            spectrum
                .iter()
                .map(|c| Complex::new(c.re as f32, c.im as f32))
                .collect(),
        ));
        Ok(match self.dtype {
            Dtype::F32 => Block::F32(w.iter().map(|&v| v as f32).collect()),
            _ => Block::F64(w),
        })
    }
}

// ---- math --------------------------------------------------------------------

/// What `gb math` is asked: the formula, what each of its other names is
/// bound to, and whether a bound file must sample the input's points too
/// (`grid`: the same origin and interval on every axis, as combine holds
/// its inputs to), not only have its shape.
#[derive(Debug, Clone, PartialEq)]
pub struct MathArgs {
    pub expr: String,
    pub bind: Vec<(String, Bind)>,
    pub grid: bool,
}

/// What a name of a math formula is bound to: a file, or samples a
/// source hands over (an array of Python's, for a cube's operators), each
/// read beside the input a block at a time.
#[derive(Debug, Clone, PartialEq)]
pub enum Bind {
    File(PathBuf),
    Source(Streamed),
}

/// Samples of `dtype` under `meta`, read from a source once: the step
/// takes the source when it starts, so a pipeline holding it runs once.
/// `files` are the files the source reads (a store's directory), which no
/// output may overwrite. Clones share the one source.
#[derive(Clone)]
pub struct Streamed {
    pub meta: Meta,
    pub dtype: Dtype,
    pub files: Vec<PathBuf>,
    /// What a refusal calls it: an array, unless said otherwise.
    label: String,
    source: Arc<Mutex<Option<Box<dyn Source + Send>>>>,
}

impl Streamed {
    pub fn new(
        meta: Meta,
        dtype: Dtype,
        files: Vec<PathBuf>,
        source: Box<dyn Source + Send>,
    ) -> Streamed {
        Streamed {
            meta,
            dtype,
            files,
            label: "an array".to_string(),
            source: Arc::new(Mutex::new(Some(source))),
        }
    }

    /// The same source, called `label` in a refusal (combine's "standard input").
    pub fn labeled(mut self, label: &str) -> Streamed {
        self.label = label.to_string();
        self
    }

    fn take(&self) -> Result<Box<dyn Source + Send>> {
        self.source
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
            .take()
            .ok_or_else(|| Error::new("a bound array is read once, and this one has been"))
    }
}

impl std::fmt::Debug for Streamed {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Streamed")
            .field("dtype", &self.dtype)
            .field("counts", &self.meta.counts())
            .finish_non_exhaustive()
    }
}

impl PartialEq for Streamed {
    /// One source is equal to itself only.
    fn eq(&self, other: &Streamed) -> bool {
        Arc::ptr_eq(&self.source, &other.source)
    }
}

/// A bound name's samples as the run reads them.
enum BoundSrc {
    File(Box<crate::io::Reader>),
    Source {
        source: Box<dyn Source + Send>,
        files: Vec<PathBuf>,
    },
}

impl Source for BoundSrc {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        match self {
            BoundSrc::File(r) => r.read(buf),
            BoundSrc::Source { source, .. } => source.read(buf),
        }
    }

    fn end(&mut self) -> Result<()> {
        match self {
            BoundSrc::File(r) => r.end(),
            BoundSrc::Source { source, .. } => source.end(),
        }
    }
}

impl BoundSrc {
    fn files(&self) -> Vec<PathBuf> {
        match self {
            BoundSrc::File(r) => r.files(),
            BoundSrc::Source { files, .. } => files.clone(),
        }
    }
}

/// A math step: the formula parsed, what each of its names means, and
/// what each of its files is bound to, in the order of [`Name::File`].
struct MathSpec {
    expr: Expr,
    names: Vec<Name>,
    files: Vec<(String, Bind)>,
    grid: bool,
}

/// `gb math`: the formula at every sample of the input, the input, its
/// coordinates and the bound files streamed in step, a block at a time.
/// The formula is parsed here, and every name of it that is not `input`,
/// `x1`..`x9` or `pi` must be bound, and every binding used, before any
/// file is opened.
pub fn math(a: MathArgs) -> Result<Step> {
    let expr = Expr::parse(&a.expr)?;
    let names = math::classify(expr.names());
    let mut files = Vec::new();
    for (name, meaning) in expr.names().iter().zip(&names) {
        if let Name::File(_) = meaning {
            let Some((_, bind)) = a.bind.iter().find(|(n, _)| n == name) else {
                bail!(
                    "'{name}' in the expression is not the input, a coordinate, or pi; bind it with --bind={name}=FILE"
                );
            };
            files.push((name.clone(), bind.clone()));
        }
    }
    for (k, (name, _)) in a.bind.iter().enumerate() {
        if a.bind[..k].iter().any(|(n, _)| n == name) {
            bail!("--bind names {name} twice");
        }
        if !files.iter().any(|(n, _)| n == name) {
            bail!("--bind={name}: the expression has no file named {name} to bind");
        }
    }
    Ok(Box::new(MathSpec {
        expr,
        names,
        files,
        grid: a.grid,
    }))
}

/// Whether the formula `expr` names the input: math refuses it when it
/// generates a cube without one. A formula that does not parse is
/// refused as [`math`] refuses it.
pub fn math_uses_input(expr: &str) -> Result<bool> {
    Ok(Expr::parse(expr)?.names().iter().any(|n| n == "input"))
}

impl StepSpec for MathSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        if !matches!(dtype, Dtype::F32 | Dtype::F64 | Dtype::C32 | Dtype::C64) {
            bail!(
                "the input is {}, and the expression takes float, double or complex data; run dd first",
                dtype.name()
            );
        }
        let nd = m.axes.len();
        math::check_coords(&self.names, nd)?;
        let mut readers = Vec::with_capacity(self.files.len());
        for (name, bind) in &self.files {
            let (r, fm, ftype, what) = match bind {
                Bind::File(path) => {
                    let r = crate::io::Reader::open(Some(path))?;
                    let (fm, ftype) = (r.meta(), r.dtype());
                    (
                        BoundSrc::File(Box::new(r)),
                        fm,
                        ftype,
                        path.display().to_string(),
                    )
                }
                Bind::Source(st) => (
                    BoundSrc::Source {
                        source: st.take()?,
                        files: st.files.clone(),
                    },
                    st.meta.clone(),
                    st.dtype,
                    st.label.clone(),
                ),
            };
            if !matches!(ftype, Dtype::F32 | Dtype::F64 | Dtype::C32 | Dtype::C64) {
                bail!(
                    "{name} ({what}) is {}, and a bound file must be float, double or complex; run dd first",
                    ftype.name()
                );
            }
            for ax in 0..nd.max(fm.axes.len()) {
                let (nf, ni) = (
                    fm.axes.get(ax).map_or(1, |a| a.n),
                    m.axes.get(ax).map_or(1, |a| a.n),
                );
                if nf != ni {
                    bail!("{name} has n{}={nf}, the frame has {ni}", ax + 1);
                }
            }
            if self.grid {
                // an axis a file does not have is one sample at 0, 1 apart
                let at = |axes: &[Axis], ax: usize| axes.get(ax).map_or((0.0, 1.0), |a| (a.o, a.d));
                for ax in 0..nd.max(fm.axes.len()) {
                    let ((of, df), (oi, di)) = (at(&fm.axes, ax), at(&m.axes, ax));
                    for (key, f, i) in [('o', of, oi), ('d', df, di)] {
                        if f != i {
                            bail!(
                                "{name} has {key}{}={}, the frame has {}",
                                ax + 1,
                                token::double(f),
                                token::double(i)
                            );
                        }
                    }
                }
            }
            readers.push(Bound {
                name: name.clone(),
                reader: r,
                dtype: ftype,
            });
        }
        let kinds: Vec<Kind> = self
            .names
            .iter()
            .map(|n| match *n {
                Name::Input => math::kind_of(dtype),
                Name::Coord(_) => Kind::Real,
                Name::File(j) => math::kind_of(readers[j].dtype),
            })
            .collect();
        let prog = self.expr.program(&kinds)?;
        // the input's precision counts whether the formula names it or not,
        // as C's does
        let double = std::iter::once(dtype)
            .chain(readers.iter().map(|r| r.dtype))
            .any(|t| matches!(t, Dtype::F64 | Dtype::C64));
        let out = math::out_dtype(prog.kind(), double);
        let math = Math::new(Eval::new(prog), self.names.clone(), &m.axes, out);
        let total = m.counts().iter().product();
        Ok(Started {
            meta: m.clone(),
            dtype: out,
            run: Run::Trace(Box::new(MathRun {
                state: Mutex::new(MathState {
                    next: 0,
                    done: 0,
                    ended: false,
                    readers,
                    math,
                }),
                total,
            })),
        })
    }
}

/// A file bound to a name of the formula, open, and its samples' type.
struct Bound {
    name: String,
    reader: BoundSrc,
    dtype: Dtype,
}

/// Where a math run is: the next trace expected, the samples done, the
/// bound files read up to them (and whether they have been ended), and
/// the formula with its registers.
struct MathState {
    next: usize,
    done: usize,
    ended: bool,
    readers: Vec<Bound>,
    math: Math,
}

struct MathRun {
    state: Mutex<MathState>,
    /// The samples of the frame.
    total: usize,
}

impl TraceRun for MathRun {
    /// The bound files, which no output may overwrite while they are read.
    fn reads(&self) -> Vec<PathBuf> {
        self.state
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .readers
            .iter()
            .flat_map(|b| b.reader.files())
            .collect()
    }

    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let mut st = self
            .state
            .lock()
            .map_err(|_| Error::new("an earlier block failed"))?;
        if first != st.next {
            bail!(
                "math was handed trace {first} where it expected trace {}",
                st.next
            );
        }
        let n = b.len();
        let mut files = Vec::with_capacity(st.readers.len());
        for b in &mut st.readers {
            files.push(Block::read(&mut b.reader, b.dtype, n).map_err(|e| {
                if e.message() == "the input ended early" {
                    Error::new(format!("{} ended early", b.name))
                } else {
                    e.from_step(&b.name)
                }
            })?);
        }
        let out = st.math.block(first, &b, &files);
        let n1 = st.math.n1();
        st.next += n.checked_div(n1).unwrap_or(0);
        st.done += n;
        if st.done == self.total && !st.ended {
            st.ended = true;
            for b in &mut st.readers {
                b.reader.end().map_err(|e| e.from_step(&b.name))?;
            }
        }
        Ok(out)
    }
}

// ---- the plane-wave tools -----------------------------------------------------

/// The slope a plane-wave tool is given, in time samples per trace: one
/// for every sample (`--p`), or a file of one a sample, of the input's
/// exact shape and axes (`--dip`).
#[derive(Debug, Clone, PartialEq)]
pub enum SlopeBy {
    P(f64),
    Dip(PathBuf),
}

impl SlopeBy {
    /// The check before any input: a finite --p.
    fn check(&self) -> Result<()> {
        if let SlopeBy::P(p) = self
            && !p.is_finite()
        {
            bail!("--p={} is not finite", token::double(*p));
        }
        Ok(())
    }

    /// The panels of an input whose header is `m`, n1 by n2, and their
    /// slope, checked in the C tools' order: the panel's axes, a --p that
    /// steps past the whole trace, then --dip's type and its every axis
    /// against the input's (its samples are held to the trace as each
    /// panel reads them). `words` end the refusals: what the tool does
    /// along axis 2 and between two traces. --dip is read beside the
    /// input a block at a time, so a store is opened under the pipeline's
    /// `budget` (--mem), as the input is.
    fn slope(&self, m: &Meta, words: [&str; 2], budget: u64) -> Result<Panels> {
        let [along, between] = words;
        if m.axes.len() < 2 {
            bail!("the input has no axis 2 to {along}");
        }
        let (n1, n2) = (m.axes[0].n, m.axes[1].n);
        if n1 < 3 {
            bail!("axis 1 needs at least three samples for the three-point shift");
        }
        if n2 < 2 {
            bail!("axis 2 needs at least two traces to {between} between");
        }
        // a slope past n1-1 samples per trace steps past the whole trace
        // and reads nothing of it
        let lim = (n1 - 1) as f64;
        if let SlopeBy::P(p) = self
            && p.abs() > lim
        {
            bail!(
                "--p={} steps past the whole trace; |p| must be at most n1-1 = {} samples per trace",
                token::double(*p),
                n1 - 1
            );
        }
        let path = match self {
            SlopeBy::P(p) => {
                return Ok(Panels {
                    n1,
                    n2,
                    slope: SlopeSrc::Const(*p),
                });
            }
            SlopeBy::Dip(path) => path,
        };
        let file = crate::io::Reader::open_within(Some(path), Some(budget))?;
        let dtype = file.dtype();
        if Precision::of(dtype).is_none() {
            bail!(
                "--dip must be float or double, and {} is {}",
                path.display(),
                dtype.name()
            );
        }
        if !same_axes(m, &file.meta()) {
            bail!("--dip must have the input's exact shape and axes");
        }
        Ok(Panels {
            n1,
            n2,
            slope: SlopeSrc::Dip {
                file: Box::new(Mutex::new(file)),
                dtype,
                n1,
                lim,
            },
        })
    }
}

/// A plane-wave tool's panels, `n1` samples by `n2` traces, and where
/// their slopes come from.
struct Panels {
    n1: usize,
    n2: usize,
    slope: SlopeSrc,
}

/// Where a plane-wave tool's slopes come from as its panels run: one --p,
/// or --dip read in step with the input, a block at a time, so the field
/// is never held whole.
enum SlopeSrc {
    Const(f64),
    Dip {
        file: Box<Mutex<crate::io::Reader>>,
        dtype: Dtype,
        n1: usize,
        lim: f64,
    },
}

impl SlopeSrc {
    /// The slopes of `n` samples from sample `at` of the input, each held
    /// to the trace: a slope past n1-1 samples per trace, or nan, is
    /// refused, naming where it is.
    fn take(&self, at: usize, n: usize) -> Result<Slope> {
        let (file, dtype, n1, lim) = match self {
            SlopeSrc::Const(p) => return Ok(Slope::Const(*p)),
            SlopeSrc::Dip {
                file,
                dtype,
                n1,
                lim,
            } => (file, dtype, n1, lim),
        };
        let mut bytes = vec![0u8; n * dtype.size()];
        file.lock()
            .map_err(|_| Error::new("--dip was left unreadable"))?
            .read(&mut bytes)?;
        let values: Vec<f64> = match Block::decode(*dtype, &bytes) {
            Block::F32(v) => v.into_iter().map(f64::from).collect(),
            Block::F64(v) => v,
            _ => bail!("--dip was read as samples of the wrong type"),
        };
        if let Some(k) = values.iter().position(|v| v.is_nan() || v.abs() > *lim) {
            let (v, i, j) = (values[k], (at + k) % n1, (at + k) / n1);
            if v.is_finite() {
                bail!(
                    "--dip holds {} at sample {i} of trace {j}, past the whole trace; |p| must be at most n1-1 = \
                     {} samples per trace",
                    token::double(v),
                    n1 - 1
                );
            }
            bail!(
                "--dip holds {} at sample {i} of trace {j}; a slope must be finite",
                token::double(v)
            );
        }
        Ok(Slope::Field(values))
    }

    /// Whether the slopes are double, which makes the output double.
    fn double(&self) -> bool {
        matches!(
            self,
            SlopeSrc::Dip {
                dtype: Dtype::F64,
                ..
            }
        )
    }

    /// Bytes held for each sample's slope as a block runs: --dip's own
    /// and its double copy.
    fn bytes_per_sample(&self) -> usize {
        match self {
            SlopeSrc::Const(_) => 0,
            SlopeSrc::Dip { dtype, .. } => dtype.size() + 8,
        }
    }

    /// Every slope has been taken: --dip must end there.
    fn end(&self) -> Result<()> {
        match self {
            SlopeSrc::Dip { file, .. } => file
                .lock()
                .map_err(|_| Error::new("--dip was left unreadable"))?
                .end(),
            SlopeSrc::Const(_) => Ok(()),
        }
    }

    /// The files --dip reads, which no output may overwrite while the
    /// slopes are taken from them.
    fn files(&self) -> Vec<PathBuf> {
        match self {
            SlopeSrc::Dip { file, .. } => file.lock().unwrap_or_else(|e| e.into_inner()).files(),
            SlopeSrc::Const(_) => Vec::new(),
        }
    }
}

/// Whether two headers have the same axes, n, d and o alike on every one:
/// an axis past a header's last is read as n=1 d=1 o=0, so a trailing
/// axis of one sample written out matches its absence.
fn same_axes(a: &Meta, b: &Meta) -> bool {
    let one = Axis::new(1, 1.0, 0.0);
    (0..a.axes.len().max(b.axes.len())).all(|i| {
        let (x, y) = (a.axes.get(i).unwrap_or(&one), b.axes.get(i).unwrap_or(&one));
        x.n == y.n && x.d == y.d && x.o == y.o
    })
}

/// The output type of a plane-wave tool: double when the input or --dip
/// is, and float when both are float.
fn plane_out(dtype: Dtype, dbl: bool) -> Dtype {
    if dtype == Dtype::F64 || dbl {
        Dtype::F64
    } else {
        Dtype::F32
    }
}

// ---- eventmask ----------------------------------------------------------------

/// What makes eventmask's mask file from its header and type.
type OpenMasks = dyn Fn(&Meta, Dtype) -> Result<Writer> + Send + Sync;

/// Where an eventmask run writes its masks as the windows go by, one trace
/// a window: `open` makes the file from its header and type, which the
/// step knows once it starts, and so before the output is made. The tool
/// finishes the file once the output is done; one left unfinished (a run
/// that failed) is removed when dropped, as an output is.
pub struct MaskOut {
    open: Box<OpenMasks>,
    file: Mutex<Option<Writer>>,
}

impl MaskOut {
    pub fn new(
        open: impl Fn(&Meta, Dtype) -> Result<Writer> + Send + Sync + 'static,
    ) -> Arc<MaskOut> {
        Arc::new(MaskOut {
            open: Box::new(open),
            file: Mutex::new(None),
        })
    }

    /// The file once the run is done, for the tool to finish.
    pub fn take(&self) -> Option<Writer> {
        self.file.lock().unwrap_or_else(|p| p.into_inner()).take()
    }

    fn write(&self, b: Block) -> Result<()> {
        match self.file.lock().unwrap_or_else(|p| p.into_inner()).as_mut() {
            Some(f) => f.write_block(b),
            None => bail!("eventmask's mask file was not made before its first window"),
        }
    }
}

struct EventMaskSpec {
    op: EventMask,
    masks: Option<Arc<MaskOut>>,
}

/// `gb eventmask`: each window (the first two axes) multiplied by the
/// mask of its loudest stretch of time, its masks written to `masks` when
/// it is given. A few windows are held at a time.
pub fn eventmask(op: EventMask, masks: Option<Arc<MaskOut>>) -> Result<Step> {
    op.check()?;
    Ok(Box::new(EventMaskSpec { op, masks }))
}

impl StepSpec for EventMaskSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        real_only("eventmask", dtype)?;
        if m.axes.get(1).and_then(|a| a.label.as_deref()) == Some("Window") {
            bail!(
                "the input has axis 2 labeled Window, as segment writes it, but the QC chain reads receivers on axis \
                 2 and windows last; run transp --plane=23 first"
            );
        }
        let Some(ax1) = m.axes.first() else {
            bail!("the input has no axis 1 to mask along")
        };
        let plan = self.op.plan(ax1.n)?;
        let window = m.counts().iter().take(2).product::<usize>();
        if let Some(masks) = &self.masks {
            // axis 2 the windows: the input's axis 3 when it has three, else
            // one of unit interval; none when a window holds no samples
            let mut axw = match m.axes.as_slice() {
                [_, _, a3] => a3.clone(),
                _ => Axis {
                    label: Some("Window".into()),
                    ..Axis::new(0, 1.0, 0.0)
                },
            };
            axw.n = if window == 0 {
                0
            } else {
                m.counts().iter().skip(2).product()
            };
            let meta = Meta {
                axes: vec![ax1.clone(), axw],
                ..Meta::default()
            };
            let mut file = (masks.open)(&meta, dtype)?;
            file.start(&meta, dtype)?;
            *masks.file.lock().unwrap_or_else(|p| p.into_inner()) = Some(file);
        }
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), dtype));
        }
        let run = EventMaskRun {
            plan,
            window,
            masks: self.masks.clone(),
        };
        Ok(Started {
            meta: m.clone(),
            dtype,
            run: Run::Slab(2, Box::new(run)),
        })
    }
}

struct EventMaskRun {
    plan: MaskPlan,
    window: usize,
    masks: Option<Arc<MaskOut>>,
}

impl SlabRun for EventMaskRun {
    /// Each thread's rows, and the masks of the windows run at once.
    fn more(&self, n: usize) -> usize {
        let rows = rayon::current_num_threads().saturating_mul(self.plan.rows() * size_of::<f64>());
        rows.saturating_add(n.saturating_mul(self.plan.n1() * size_of::<f64>()))
    }

    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let (b, masks) = match b {
            Block::F32(mut v) => {
                let m = self.plan.apply(&mut v, self.window);
                (Block::F32(v), Block::F32(m))
            }
            Block::F64(mut v) => {
                let m = self.plan.apply(&mut v, self.window);
                (Block::F64(v), Block::F64(m))
            }
            _ => bail!("eventmask was handed samples that are not real"),
        };
        if let Some(out) = &self.masks {
            out.write(masks)?;
        }
        Ok(b)
    }
}

// ---- pwd ----------------------------------------------------------------------

struct PwdSpec(SlopeBy);

/// `gb pwd`: each trace's residual against the one before it, shifted
/// along the slope by the three-point all-pass destructor, the last trace
/// of each panel zero. A few panels are held at a time.
pub fn pwd(args: SlopeBy) -> Result<Step> {
    args.check()?;
    Ok(Box::new(PwdSpec(args)))
}

impl StepSpec for PwdSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// --dip is opened under the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        real_only("pwd", dtype)?;
        let Panels { n1, n2, slope } = self.0.slope(m, ["predict along", "predict"], budget)?;
        let out = plane_out(dtype, slope.double());
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), out));
        }
        let run = PwdRun { n1, n2, slope, out };
        Ok(Started {
            meta: m.clone(),
            dtype: out,
            run: Run::Slab(2, Box::new(run)),
        })
    }
}

struct PwdRun {
    n1: usize,
    n2: usize,
    slope: SlopeSrc,
    out: Dtype,
}

impl SlabRun for PwdRun {
    fn finish(&self) -> Result<()> {
        self.slope.end()
    }

    fn reads(&self) -> Vec<PathBuf> {
        self.slope.files()
    }

    /// The panels of --dip.
    fn more(&self, n: usize) -> usize {
        n * self.n1 * self.n2 * self.slope.bytes_per_sample()
    }

    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let n = b.len();
        let (n1, n2) = (self.n1, self.n2);
        let kern = Pwd {
            n1,
            n2,
            slope: self.slope.take(first * n1 * n2, n)?,
        };
        Ok(match (b, self.out) {
            (Block::F32(v), Dtype::F32) => {
                let mut o = vec![0.0f32; n];
                kern.apply(&v, &mut o);
                Block::F32(o)
            }
            (Block::F32(v), _) => {
                let mut o = vec![0.0f64; n];
                kern.apply(&v, &mut o);
                Block::F64(o)
            }
            (Block::F64(v), _) => {
                let mut o = vec![0.0f64; n];
                kern.apply(&v, &mut o);
                Block::F64(o)
            }
            _ => bail!("pwd was handed samples of the wrong type"),
        })
    }
}

// ---- pwsmooth -----------------------------------------------------------------

struct PwsmoothSpec {
    args: SlopeBy,
    rect: usize,
    notes: Notes,
}

/// `gb pwsmooth`: each sample the triangle-weighted average of its
/// neighbours along the local plane, `rect` reaching rect-1 traces to
/// each side, each neighbour moved to the output trace one trace a step
/// by the explicit form of pwd's shift. Input samples that are not finite
/// are said in `notes` once the output is written (or the run fails). A
/// few panels are held at a time.
pub fn pwsmooth(args: SlopeBy, rect: NonZeroUsize, notes: Notes) -> Result<Step> {
    args.check()?;
    if rect.get() < 2 {
        bail!("--rect={rect} reaches no neighbour and changes nothing");
    }
    Ok(Box::new(PwsmoothSpec {
        args,
        rect: rect.get(),
        notes,
    }))
}

impl StepSpec for PwsmoothSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        self.start_within(m, dtype, mem::default_budget())
    }

    /// --dip is opened under the pipeline's budget (--mem).
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        real_only("pwsmooth", dtype)?;
        let Panels { n1, n2, slope } = self.args.slope(m, ["smooth across", "smooth"], budget)?;
        let out = plane_out(dtype, slope.double());
        if holds_nothing(m) {
            return Ok(nothing(m.clone(), out));
        }
        let run = PwsmoothRun {
            n1,
            n2,
            rect: self.rect,
            slope,
            out,
            notes: self.notes.clone(),
            bad: NonFinite::default(),
        };
        Ok(Started {
            meta: m.clone(),
            dtype: out,
            run: Run::Slab(2, Box::new(run)),
        })
    }
}

struct PwsmoothRun {
    n1: usize,
    n2: usize,
    rect: usize,
    slope: SlopeSrc,
    out: Dtype,
    notes: Notes,
    bad: NonFinite,
}

impl PwsmoothRun {
    /// `x`, whole panels, smoothed along `slope` into a new block of type
    /// `U`; `bad` when it holds samples that are not finite.
    fn smooth<T: Real, U: Real>(&self, x: &[T], bad: bool, slope: Slope) -> Vec<U> {
        let kern = Pwsmooth {
            n1: self.n1,
            n2: self.n2,
            rect: self.rect,
            slope,
        };
        let mut o = vec![U::zero(); x.len()];
        kern.apply(x, &mut o, bad);
        o
    }
}

impl SlabRun for PwsmoothRun {
    fn block(&self, first: usize, b: Block) -> Result<Block> {
        let at = first * self.n1 * self.n2;
        // counted before --dip is read, so a refused slope still finds
        // these samples said
        let bad = match &b {
            Block::F32(v) => self.bad.count(v, at),
            Block::F64(v) => self.bad.count(v, at),
            _ => false,
        };
        let slope = self.slope.take(at, b.len())?;
        Ok(match (b, self.out) {
            (Block::F32(v), Dtype::F32) => Block::F32(self.smooth(&v, bad, slope)),
            (Block::F32(v), _) => Block::F64(self.smooth(&v, bad, slope)),
            (Block::F64(v), _) => Block::F64(self.smooth(&v, bad, slope)),
            _ => bail!("pwsmooth was handed samples of the wrong type"),
        })
    }

    /// The input's samples that are not finite, said once for them all.
    fn finish(&self) -> Result<()> {
        self.abandon();
        self.slope.end()
    }

    fn abandon(&self) {
        if let Some((n, first)) = self.bad.take() {
            self.notes.say(pwsmooth::nonfinite_line(n, first, self.n1));
        }
    }

    /// The panels of --dip, and four panels of double work for each panel
    /// smoothed at once (one a thread).
    fn more(&self, n: usize) -> usize {
        let panel = self.n1 * self.n2;
        n * panel * self.slope.bytes_per_sample()
            + n.min(rayon::current_num_threads()) * 4 * 8 * panel
    }

    fn reads(&self) -> Vec<PathBuf> {
        self.slope.files()
    }
}

// ---- winselect ----------------------------------------------------------------

/// The windows of a winselect input: how many (axis 3), and the samples
/// in each.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Windows {
    pub nwin: usize,
    pub per: usize,
}

/// The checks `gb winselect` makes of its input `name` (a file, or stdin)
/// once it is open, as the C tool makes them: real samples; windows not on
/// axis 2 as segment writes them (the QC chain reads receivers there,
/// issue #366); no axis past 3 with more than one index; and something to
/// select from. Gives the windows, one when there is no axis 3.
pub fn winselect_input(m: &Meta, dtype: Dtype, name: &str) -> Result<Windows> {
    real_only("winselect", dtype)?;
    if m.axes.get(1).and_then(|a| a.label.as_deref()) == Some("Window") {
        bail!(
            "{name} has axis 2 labelled Window, as segment writes it, but the QC chain reads receivers on axis 2 \
             and windows last; run transp plane=23 first"
        );
    }
    if let Some((k, a)) = m.axes.iter().enumerate().skip(3).find(|(_, a)| a.n > 1) {
        bail!(
            "axis {} has {} indices; windows live on axis 3, so put or transp first",
            k + 1,
            a.n
        );
    }
    let total: usize = m.counts().iter().product();
    if total == 0 {
        bail!("the input holds nothing to select from");
    }
    let nwin = m.axes.get(2).map_or(1, |a| a.n);
    Ok(Windows {
        nwin,
        per: total / nwin,
    })
}

struct WinselectSpec;

/// `gb winselect` as a step of a chain, which has to know its output's
/// header before the data arrives: how many windows are kept is known
/// only once every one is read, so the step is refused once the input's
/// own checks pass. `sel` is checked first, as the tool checks it.
pub fn winselect(sel: Select) -> Result<Step> {
    sel.check()?;
    Ok(Box::new(WinselectSpec))
}

impl StepSpec for WinselectSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        winselect_input(m, dtype, "the input")?;
        bail!(
            "in a chain the windows kept are not known before the data is read, and the output's header needs their count; run winselect alone"
        )
    }
}

// ---- firstmotion --------------------------------------------------------------

/// What `gb firstmotion` is asked: its parameters, and the files of
/// `--picks` (pickphase's picks) and `--events` (its `--eventsout`).
#[derive(Debug, Clone)]
pub struct FirstmotionArgs {
    pub params: firstmotion::Params,
    pub picks: PathBuf,
    pub events: PathBuf,
}

/// `gb firstmotion` fitted to its record: the P picks by station, the
/// samples of a trace, and the headers of the labels and of `--polout`.
pub struct FirstmotionPlan {
    pub picks: firstmotion::Picks,
    /// samples in a trace
    pub n1: usize,
    /// the labels' header: n1 = 6, n2 = events, double
    pub meta: Meta,
    /// `--polout`'s header: n1 = 4, n2 = P picks, double
    pub pol_meta: Meta,
    nmin: i32,
    frac: f64,
}

impl FirstmotionPlan {
    /// The labels and first motions of the picks whose motions `m` holds.
    pub fn labels(&self, m: &firstmotion::Motions) -> firstmotion::Labels {
        self.picks.labels(m, self.nmin, self.frac)
    }
}

/// A table of `n` columns of pickphase's, `--key` names its file: read
/// whole, float or double, and refused unless it is n1 = `n` with a row
/// or more, its columns not those another table of pickphase's or
/// stalta's names.
fn fm_table(key: &str, path: &Path, n: usize, cols: &str, layout: &str) -> Result<side::Side> {
    let t = side::read_real(key, path)?;
    if t.meta.axes.first().map_or(1, |a| a.n) != n {
        bail!("--{key} must be n1 = {n} ({layout}), as pickphase writes it");
    }
    if t.values.len() < n {
        bail!(
            "--{key} holds no rows, so there is no pick to label (pickphase --none=empty writes it so for a record \
             with no event)"
        );
    }
    let pc = firstmotion::text(&t.meta, "pickphase_columns");
    let sc = firstmotion::text(&t.meta, "stalta_columns");
    if pc.as_deref().is_some_and(|p| p != cols) || sc.is_some() {
        let which = if pc.is_some() { "pickphase" } else { "stalta" };
        let named = pc.or(sc).unwrap_or_default();
        bail!(
            "--{key} is a table of {which}_columns={named}, not the {key} pickphase writes, n1 = {n} ({layout})"
        );
    }
    if t.values.len() / n > 2147483647 / n {
        bail!("a table holds more rows than this tool counts");
    }
    Ok(t)
}

/// The checks `gb firstmotion` makes once its record is open, in C's
/// order: real samples, time in seconds on axis 1, one trace per station
/// on axis 2 and nothing beyond, a positive d1, and `--after` a sample or
/// more; then `--events` and `--picks` read whole, each held to the
/// record (where it is not checked, a line in `notes` says so) and its
/// rows checked. The tables carry the record's epoch1 and mseed_ids into
/// the headers, or else those of whichever table binds them.
pub fn firstmotion_plan(
    a: &FirstmotionArgs,
    m: &Meta,
    dtype: Dtype,
    notes: &Notes,
) -> Result<FirstmotionPlan> {
    real_only("firstmotion", dtype)?;
    let epoch = firstmotion::text(m, "epoch1");
    let ids = firstmotion::text(m, "mseed_ids");
    let ax1 = m.axes.first().cloned().unwrap_or_default();
    let n1 = ax1.n;
    if let Some(u) = ax1.unit.as_deref().filter(|u| !u.is_empty() && *u != "s") {
        bail!(
            "axis 1 is in unit1=\"{u}\", not seconds; --before, --after and the picks need time in seconds, unit1=\"s\""
        );
    }
    if let Some((k, ax)) = m.axes.iter().enumerate().skip(2).find(|(_, ax)| ax.n > 1) {
        bail!(
            "axis {} has {} indices; the record is time on axis 1 and one trace per station on axis 2, nothing beyond",
            k + 1,
            ax.n
        );
    }
    let ntr = m.axes.get(1).map_or(1, |ax| ax.n);
    let d1 = ax1.interval(1)?;
    let p = &a.params;
    let nb = firstmotion::span(p.before, d1, n1 + 1);
    let na = firstmotion::span(p.after, d1, n1 + 1);
    if na < 1 {
        bail!(
            "--after={} is shorter than one sample of {}; the first motion is searched for in the samples it spans \
             from each pick",
            p.after,
            token::double(ax1.d)
        );
    }
    if nb < firstmotion::NNOISE {
        notes.say(format!(
            "--before={} spans fewer than three samples of {}, so no pick has a noise window and every event is \
             unknown",
            p.before,
            token::double(ax1.d)
        ));
    }
    let ev = fm_table(
        "events",
        &a.events,
        3,
        "event,start,picks",
        "event, start, picks",
    )?;
    firstmotion::hold(
        &ev.meta,
        "events",
        epoch.as_deref(),
        ids.as_deref(),
        true,
        false,
        notes,
    )?;
    firstmotion::check_events(&ev.values, ax1.o, d1.get(), n1)?;
    let pk = fm_table(
        "picks",
        &a.picks,
        5,
        "event,station,phase,time,unc",
        "event, station, phase, time, unc",
    )?;
    firstmotion::hold(
        &pk.meta,
        "picks",
        epoch.as_deref(),
        ids.as_deref(),
        false,
        true,
        notes,
    )?;
    let bound = |key: &str, own: Option<String>| {
        own.or_else(|| firstmotion::text(&ev.meta, key))
            .or_else(|| firstmotion::text(&pk.meta, key))
    };
    let (oepoch, oids) = (
        bound("record_epoch1", epoch),
        bound("record_mseed_ids", ids),
    );
    let nev = ev.values.len() / 3;
    let picks = firstmotion::Picks::new(ev.values, pk.values, ntr, ax1.o, d1, nb, na, p)?;
    let table = |n1: usize, n2: usize, key: &str, cols: &str| {
        firstmotion::table_meta(n1, n2, key, cols, oepoch.as_deref(), oids.as_deref())
    };
    let meta = table(
        6,
        nev,
        "firstmotion_columns",
        "event,start,label,up,down,frac",
    )?;
    let pol_meta = table(
        4,
        picks.np0,
        "firstmotion_polcolumns",
        "event,station,motion,ratio",
    )?;
    Ok(FirstmotionPlan {
        picks,
        n1,
        meta,
        pol_meta,
        nmin: p.nmin,
        frac: p.frac,
    })
}

struct FirstmotionSpec {
    args: FirstmotionArgs,
    notes: Notes,
}

/// `gb firstmotion` as a step: the record whole, and the labels out, the
/// line that ends the run said in `notes`. `--polout` is the command's
/// alone.
pub fn firstmotion(args: FirstmotionArgs, notes: Notes) -> Result<Step> {
    args.params.check()?;
    Ok(Box::new(FirstmotionSpec { args, notes }))
}

impl StepSpec for FirstmotionSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let plan = firstmotion_plan(&self.args, m, dtype, &self.notes)?;
        let meta = plan.meta.clone();
        let run = FirstmotionRun {
            plan,
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta,
            dtype: Dtype::F64,
            run: Run::Whole(Box::new(run)),
        })
    }
}

struct FirstmotionRun {
    plan: FirstmotionPlan,
    notes: Notes,
}

impl WholeRun for FirstmotionRun {
    fn run(&self, b: Block) -> Result<Block> {
        let t0 = std::time::Instant::now();
        let n1 = self.plan.n1;
        // an empty axis past 2 leaves no samples for the traces axis 2
        // counts, which the tool alone finds as it reads the first
        if b.len() < self.plan.picks.ntr * n1 {
            bail!("the input ended early");
        }
        let mut x = vec![0.0; n1];
        let mut m = self.plan.picks.motions();
        for tr in 0..self.plan.picks.ntr {
            let at = tr * n1;
            match &b {
                Block::F32(v) => x
                    .iter_mut()
                    .zip(&v[at..at + n1])
                    .for_each(|(x, &s)| *x = f64::from(s)),
                Block::F64(v) => x.copy_from_slice(&v[at..at + n1]),
                _ => bail!("firstmotion was handed samples of the wrong type"),
            }
            self.plan.picks.trace(tr, &x, &mut m);
        }
        let lab = self.plan.labels(&m);
        self.notes.say(lab.summary(t0.elapsed().as_secs_f64()));
        Ok(Block::F64(lab.rows))
    }
}

// ---- zerocross ----------------------------------------------------------------

/// What `gb zerocross` reads of its correlation volume: nt lags from o1
/// in steps of d1 on axis 1, nrec receivers on axis 2 and as many masters
/// on axis 3, the block chosen on the axes past them, and that block's
/// kernel and fold.
#[derive(Debug, Clone, PartialEq)]
pub struct Correlations {
    pub nt: usize,
    pub o1: f64,
    pub d1: Positive,
    pub nrec: usize,
    pub block: usize,
    /// the block as given, or its name (or 0) when not
    pub label: String,
    pub kernel: Kernel,
    pub fold: Fold,
    /// the line to say when the fold cancels the kernel
    pub note: Option<String>,
}

/// The checks `gb zerocross` makes of its volume `name` (a file, or
/// stdin) once it is open, in C's order: real samples, the three axes,
/// every station a master, d1 in binary32's normal range (#720), a lag
/// axis of 2 to 2^26 samples d1 apart, the zero lag on it (#683), fmax
/// below its Nyquist frequency; then the block (by name or index in
/// xcorr_blocks=, issues #270 and #368) and its kernel and fold (ADR
/// 0072).
pub fn zerocross_input(m: &Meta, dtype: Dtype, name: &str, z: &Zerocross) -> Result<Correlations> {
    real_only("zerocross", dtype)?;
    if m.axes.len() < 3 {
        bail!("the volume needs lag, receiver, and master axes");
    }
    let (a1, nrec, n3) = (&m.axes[0], m.axes[1].n, m.axes[2].n);
    if n3 != nrec {
        bail!("every station must be a master: n3={n3} but n2={nrec}");
    }
    let d1 = a1.interval(1)?;
    if !a1.o.is_finite() {
        bail!("axis 1 must be lag, with a finite o1");
    }
    // the lags are binary32: a d1 it holds as 0 or inf made every window nan
    let d = d1.get();
    if !(d >= f64::from(f32::MIN_POSITIVE) && d <= f64::from(f32::MAX)) {
        bail!(
            "d1={} is outside the normal range of binary32, 2^-126 to below 2^128 s: the lags are the program's \
             binary32 arithmetic (the manual's description says what the input holds)",
            token::double(d)
        );
    }
    if a1.n < 2 || a1.n > 1 << 26 {
        bail!("the lag axis is too short or too long");
    }
    // as ftan refuses it; it was taken as the last sample (#683). o1 is finite
    // and d1 normal, so -o1/d1 is never nan
    if a1.o < 0.0 && -a1.o / d >= a1.n as f64 - 0.5 {
        bail!(
            "the zero lag lies outside axis 1: -o1/d1 = {:.0} is past its {} samples; axis 1 is the lag, with the \
             zero lag on it, as xcorr domain=time writes it (the manual's description says what the input holds)",
            -a1.o / d,
            a1.n
        );
    }
    let nyq = 0.5 / d1.get();
    if z.fmax.is_nan() || z.fmax >= nyq {
        bail!(
            "--fmax={} is not below the Nyquist frequency {} Hz",
            token::double(z.fmax),
            token::double(nyq)
        );
    }
    let names = m.get("xcorr_blocks").map(|v| v.to_string());
    let nblk = m.axes[3..].iter().map(|a| a.n).product();
    let n4 = m.axes.get(3).map_or(1, |a| a.n);
    let (block, bname) = zerocross::block(name, names.as_deref(), z.block.as_deref(), nblk, n4)?;
    let label = z.block.clone().unwrap_or_else(|| {
        if names.is_some() {
            bname.clone()
        } else {
            "0".into()
        }
    });
    let (kernel, fold, note) =
        zerocross::kernel_of(names.is_some(), &label, &bname, z.kernel, z.fold)?;
    Ok(Correlations {
        nt: a1.n,
        o1: a1.o,
        d1,
        nrec,
        block,
        label,
        kernel,
        fold,
        note,
    })
}

/// zerocross's `--recs`, `path`: the x and y in metres of each of the
/// `nrec` stations (n1 = 2), float or double and held in double, every
/// one finite; and the pairs between `z.dmin` and `z.dmax`, each one's
/// velocities finite in float at `z.fmax` and the lag interval `d1`.
pub fn zerocross_recs(
    path: &Path,
    nrec: usize,
    d1: Positive,
    z: &Zerocross,
) -> Result<(Vec<f64>, Pairs)> {
    let s = side::read_real("recs", path)?;
    if s.meta.axes.first().map_or(1, |a| a.n) != 2 || s.values.len() != 2 * nrec {
        bail!("--recs must hold n1 = 2 and n2 = {nrec} stations");
    }
    if let Some(k) =
        (0..nrec).find(|&k| !s.values[2 * k].is_finite() || !s.values[2 * k + 1].is_finite())
    {
        bail!("station {k} of --recs is not finite");
    }
    let pairs = Pairs::of(&s.values, z.dmin, z.dmax, z.fmax, d1)?;
    Ok((s.values, pairs))
}

/// The line `gb zerocross` says when its volume `name` is double: it is
/// read as float, as the program's arithmetic is binary32 (spec D1, D11).
pub fn zerocross_double_note(name: &str) -> String {
    format!(
        "{name} is double and is read as float, as gbdd type=float would narrow it: the dots are the program's \
         binary32 arithmetic, written as complex float (docs/specs/crossing-heatmap-v1.md D1, D11)"
    )
}

struct ZerocrossSpec {
    z: Zerocross,
    recs: PathBuf,
    notes: Notes,
}

/// `gb zerocross` as a step: the dots of every pair of the stations of
/// `recs` (`--recs`, which must be given), complex float, from the whole
/// volume, float or double (narrowed to float, as C reads it). The side
/// outputs are the command's alone. What the tool says on stderr goes to
/// `notes`. The options are checked here, before any file is opened.
pub fn zerocross(z: Zerocross, recs: Option<PathBuf>, notes: Notes) -> Result<Step> {
    let Some(recs) = recs else {
        bail!("--recs must be given")
    };
    z.check()?;
    Ok(Box::new(ZerocrossSpec { z, recs, notes }))
}

impl StepSpec for ZerocrossSpec {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
        let vol = zerocross_input(m, dtype, "the input", &self.z)?;
        if let Some(note) = &vol.note {
            self.notes.say(note.clone());
        }
        let (_, pairs) = zerocross_recs(&self.recs, vol.nrec, vol.d1, &self.z)?;
        if pairs.same > 0 {
            self.notes.say(zerocross::same_note(pairs.same));
        }
        let scan = zerocross::Scan::new(
            &self.z,
            vol.kernel,
            vol.fold,
            vol.nt,
            vol.o1,
            vol.d1,
            Sides::default(),
        )?;
        let meta = scan.dots_meta(pairs.len());
        let run = ZerocrossRun {
            scan,
            pairs,
            vol,
            smin: self.z.smin,
            notes: self.notes.clone(),
        };
        Ok(Started {
            meta,
            dtype: Dtype::C32,
            run: Run::Whole(Box::new(run)),
        })
    }
}

struct ZerocrossRun {
    scan: zerocross::Scan,
    pairs: Pairs,
    vol: Correlations,
    smin: f64,
    notes: Notes,
}

impl WholeRun for ZerocrossRun {
    fn run(&self, b: Block) -> Result<Block> {
        let slabn = self.vol.nrec * self.vol.nt;
        let at = self.vol.block * self.vol.nrec * slabn;
        if b.len() < at + self.vol.nrec * slabn {
            bail!("zerocross was handed fewer samples than its volume holds");
        }
        let mut all = zerocross::Master::default();
        let mut narrow = Vec::new();
        if matches!(b, Block::F64(_)) {
            self.notes.say(zerocross_double_note("the input"));
        }
        for m in 0..self.vol.nrec {
            let span = at + m * slabn..at + (m + 1) * slabn;
            let slab: &[f32] = match &b {
                Block::F32(v) => &v[span],
                Block::F64(v) => {
                    narrow.clear();
                    narrow.extend(v[span].iter().map(|&x| x as f32));
                    &narrow
                }
                _ => bail!("zerocross was handed samples of the wrong type"),
            };
            let one = self.scan.master(slab, &self.pairs.of_master(m));
            all.dots.extend(one.dots);
            all.crossings += one.crossings;
            all.low += one.low;
            all.kept += one.kept;
            all.bad += one.bad;
        }
        if all.bad > 0 {
            self.notes.say(zerocross::bad_note(all.bad));
        }
        self.notes
            .say(zerocross::summary(self.pairs.len(), &all, self.smin));
        Ok(Block::C32(all.dots))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::Axis;
    use crate::positive::pos;

    #[test]
    fn a_trace_number_axis_is_noted_and_an_offset_axis_is_not() {
        let mut m = Meta::of_shape(&[8, 3]);
        assert_eq!(trace_axis_note(&m), None);
        m.axes[1].label = Some("Trace".into());
        assert!(trace_axis_note(&m).is_some_and(|s| s.contains("put o2= d2=")));
        m.axes[1].unit = Some(String::new());
        assert!(trace_axis_note(&m).is_some());
        m.axes[1].unit = Some("m".into());
        assert_eq!(trace_axis_note(&m), None);
    }

    #[test]
    fn rows_are_named_as_the_header_spells_them() {
        let text = "n1=4\nn2=2\nkey1=0.50\nkey2=1.0\nkey3=7\nkey4=007\n";
        let m = crate::io::rsf::Header::read(text.as_bytes())
            .unwrap()
            .meta();
        let rows = |m: &Meta, name: &str| {
            window(Vec::new(), Some(vec![name.to_string()]), false).start(m, Dtype::F32)
        };
        for name in ["0.50", "1.0", "7", "007"] {
            let st = rows(&m, name).unwrap_or_else(|e| panic!("--rows={name}: {e}"));
            // the one row kept is key1 now, named as it was
            assert_eq!(st.meta.counts(), [1, 2], "--rows={name}");
            assert_eq!(
                st.meta.get("key1").map(Value::to_string).as_deref(),
                Some(name)
            );
        }
        // another spelling of the number names no row, as in C
        for name in ["0.5", "1", "7.0", "07"] {
            let e = rows(&m, name)
                .err()
                .map(|e| e.to_string())
                .unwrap_or_default();
            assert_eq!(
                e,
                format!("--rows names \"{name}\" but no key1=..key4= holds it")
            );
        }
        // a float a store or a caller holds is named as a header would write it
        let mut m = Meta::of_shape(&[2, 2]);
        m.set("key1", 1.0).unwrap();
        m.set("key2", 0.5).unwrap();
        assert!(rows(&m, "1.0").is_ok() && rows(&m, "0.5").is_ok() && rows(&m, "1").is_err());
    }

    #[test]
    fn bandpass_says_what_to_do_with_a_complex_input() {
        let step = bandpass(Bandpass {
            flo: Some(pos(0.1)),
            ..Bandpass::default()
        })
        .unwrap();
        let m = Meta {
            axes: vec![Axis::new(64, 1.0, 0.0)],
            ..Meta::default()
        };
        let err = |d| {
            step.start(&m, d)
                .err()
                .map(|e| e.to_string())
                .unwrap_or_default()
        };
        assert!(
            err(Dtype::C64)
                .ends_with("is complex128 (a complex spectrum already has fft1's axis to window)"),
            "{}",
            err(Dtype::C64)
        );
        assert!(err(Dtype::I32).ends_with("is int32"), "{}", err(Dtype::I32));
    }

    #[test]
    fn bandpass_pad_is_held_to_the_pipelines_budget() {
        // flo=5 at d1=0.004 pads 1000 samples to a few hundred more: tens of
        // kilobytes, past a kilobyte budget and within a megabyte one
        let meta = Meta {
            axes: vec![Axis::new(1000, 0.004, 0.0), Axis::new(3, 1.0, 0.0)],
            ..Meta::default()
        };
        let plan = |budget: u64| {
            let mut p = crate::pipeline::Pipeline::new();
            p.push(
                "bandpass",
                bandpass(Bandpass {
                    flo: Some(pos(5.0)),
                    pad: true,
                    ..Bandpass::default()
                })
                .unwrap(),
                "# bandpass",
            );
            p.budget(budget);
            p.plan(&meta, Dtype::F32).err().map(|e| e.to_string())
        };
        let e = plan(1 << 10).unwrap_or_default();
        assert!(
            e.starts_with("--pad needs a transform of ") && e.contains("--mem"),
            "{e}"
        );
        assert_eq!(plan(1 << 20), None);
    }

    #[test]
    fn an_fft1_length_is_held_to_the_pipelines_budget_before_it_is_planned() {
        let meta = Meta {
            axes: vec![Axis::new(1000, 0.004, 0.0), Axis::new(3, 1.0, 0.0)],
            ..Meta::default()
        };
        let plan = |n1: usize, budget: u64| {
            let mut p = crate::pipeline::Pipeline::new();
            p.push(
                "fft1",
                fft1(
                    Fft1::Forward {
                        n1: NonZeroUsize::new(n1),
                        opt: false,
                    },
                    Norm::Backward,
                ),
                "# fft1",
            );
            p.budget(budget);
            p.plan(&meta, Dtype::F32).err().map(|e| e.to_string())
        };
        // a length that could not be addressed, let alone planned
        let e = plan(1 << 60, u64::MAX).unwrap_or_default();
        assert!(
            e.contains("a transform of 1152921504606846976 samples")
                && e.contains("a shorter --n1 or a larger --mem"),
            "{e}"
        );
        // and one that could, past the budget but within a larger one
        assert!(
            plan(1 << 24, 64 << 20).is_some_and(|e| e.contains("more than the 0.0625 GB budget"))
        );
        assert_eq!(plan(1 << 24, 1 << 34), None);
        assert_eq!(plan(4099, 1 << 30), None);
        // a budget that holds one thread's buffers runs on one thread,
        // never refused for the threads it would otherwise use
        assert_eq!(plan(1 << 24, real_transform_bytes(1 << 24, 1) as u64), None);
        let e = plan(1 << 24, real_transform_bytes(1 << 24, 1) as u64 - 1).unwrap_or_default();
        assert!(e.contains("of buffers on 1 thread, more than"), "{e}");
    }

    #[test]
    fn winselect_checks_its_input_and_is_refused_in_a_chain() {
        let mut m = Meta::of_shape(&[4, 2, 3]);
        assert_eq!(
            winselect_input(&m, Dtype::F64, "in.rsf").unwrap(),
            Windows { nwin: 3, per: 8 }
        );
        assert_eq!(
            winselect_input(&Meta::of_shape(&[4, 2]), Dtype::F32, "in.rsf").unwrap(),
            Windows { nwin: 1, per: 8 }
        );
        let err = |m: &Meta, d| winselect_input(m, d, "in.rsf").unwrap_err().to_string();
        assert!(err(&m, Dtype::I32).ends_with("is int32"));
        m.axes[1].label = Some("Window".into());
        assert!(
            err(&m, Dtype::F32)
                .starts_with("in.rsf has axis 2 labelled Window, as segment writes it")
        );
        assert_eq!(
            err(&Meta::of_shape(&[4, 2, 3, 1, 2]), Dtype::F32),
            "axis 5 has 2 indices; windows live on axis 3, so put or transp first"
        );
        assert_eq!(
            err(&Meta::of_shape(&[4, 0, 3]), Dtype::F32),
            "the input holds nothing to select from"
        );
        let step = winselect(Select::default()).unwrap();
        let e = step
            .start(&Meta::of_shape(&[4, 2, 3]), Dtype::F32)
            .err()
            .map(|e| e.to_string())
            .unwrap_or_default();
        assert!(
            e.starts_with("in a chain the windows kept are not known"),
            "{e}"
        );
        assert!(
            winselect(Select {
                keep: 0.0,
                ..Select::default()
            })
            .is_err()
        );
    }

    /// A table of `n1` columns written whole to `dir/name`, double, with
    /// the keys `keys`.
    fn fm_write(dir: &Path, name: &str, n1: usize, v: &[f64], keys: &[(&str, &str)]) -> PathBuf {
        use crate::io::Sink;
        use crate::io::rsf::{Layout, RsfOut};
        let p = dir.join(name);
        let mut m = Meta::of_shape(&[n1, v.len() / n1]);
        for (k, x) in keys {
            m.set(k, *x).unwrap();
        }
        let mut out = RsfOut::create(Some(&p), Layout::Packed).unwrap();
        out.start(&m, Dtype::F64).unwrap();
        out.write_block(Block::F64(v.to_vec())).unwrap();
        out.finish().unwrap();
        p
    }

    #[test]
    fn matchfilter_refuses_a_header_interval_not_finite_and_above_zero_naming_the_axis_and_the_value()
     {
        let dir = std::env::temp_dir().join(format!("gb-matchfilter-d1-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let green = fm_write(&dir, "g.rsf", 8, &[0.0; 16], &[]);
        // the band and the lags given, so nothing but the interval is left to refuse
        let params = MatchParams {
            fmax: Some(10.0),
            tmin: Some(0.0),
            tmax: Some(0.0),
            ..MatchParams::default()
        };
        for params in [params, MatchParams::default()] {
            let step = matchfilter(
                MatchfilterArgs {
                    green: green.clone(),
                    params,
                },
                Spectrum::default(),
            )
            .unwrap();
            for (d, said) in [
                (0.0, "0"),
                (-0.004, "-0.004"),
                (f64::NAN, "nan"),
                (f64::INFINITY, "inf"),
                (f64::NEG_INFINITY, "-inf"),
            ] {
                let mut m = Meta::of_shape(&[8, 2]);
                m.axes[0].d = d;
                let e = step
                    .start(&m, Dtype::F64)
                    .err()
                    .map(|e| e.to_string())
                    .unwrap_or_default();
                assert_eq!(
                    e,
                    format!(
                        "axis 1 has no finite, positive sampling interval (d1={said}); put d1= first"
                    )
                );
            }
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn firstmotion_labels_a_record_as_a_step_and_refuses_tables_not_pickphase_s() {
        let dir = std::env::temp_dir().join(format!("gb-firstmotion-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let cols = [("pickphase_columns", "event,start,picks")];
        let ev = fm_write(&dir, "ev.rsf", 3, &[4.0, 1.0, 2.0], &cols);
        let pcols = [("pickphase_columns", "event,station,phase,time,unc")];
        let pk = fm_write(
            &dir,
            "pk.rsf",
            5,
            &[0.0, 0.0, 0.0, 0.0, 0.05, 0.0, 1.0, 0.0, 0.0, 0.05],
            &pcols,
        );
        let params = firstmotion::Params {
            up: -1,
            before: pos(0.1),
            after: pos(0.02),
            snr: pos(3.0),
            nmin: 2,
            frac: 0.78,
        };
        let args = FirstmotionArgs {
            params,
            picks: pk.clone(),
            events: ev.clone(),
        };

        // two stations at 0.01 s, a downward onset at 1 s on each, read with up=-1
        let mut m = Meta::of_shape(&[300, 2]);
        m.axes[0].d = 0.01;
        m.axes[0].unit = Some("s".into());
        m.set("epoch1", "2013-03-01T06:00:00Z").unwrap();
        let mut x: Vec<f32> = (0..600)
            .map(|k| if k % 2 == 0 { -1.0 } else { 1.0 })
            .collect();
        x[100] = -10.0;
        x[400] = -10.0;
        let notes = Notes::default();
        let step = firstmotion(args.clone(), notes.clone()).unwrap();
        let started = step.start(&m, Dtype::F32).unwrap();
        assert_eq!(
            (started.meta.counts(), started.dtype),
            (vec![6, 1], Dtype::F64)
        );
        assert_eq!(
            started
                .meta
                .get("record_epoch1")
                .map(|v| v.to_string())
                .as_deref(),
            Some("2013-03-01T06:00:00Z")
        );
        assert_eq!(
            notes.take(),
            [
                "the record has epoch1 and events= no record_epoch1, so whether events= was made on \
                                   this record's times is not checked"
            ]
        );
        let Run::Whole(run) = started.run else {
            panic!("firstmotion is a whole step")
        };
        let Block::F64(lab) = run.run(Block::F32(x.clone())).unwrap() else {
            panic!("the labels are double")
        };
        assert_eq!(lab, [0.0, 1.0, 1.0, 2.0, 0.0, 1.0]);
        assert!(
            notes.take()[0].starts_with(
                "1 event labelled, 1 blast, 0 not blasts and 0 unknown; 2 of 2 P picks"
            )
        );
        // a double record gives the float record's labels
        let xd: Vec<f64> = x.iter().map(|&v| f64::from(v)).collect();
        let Run::Whole(run) = step.start(&m, Dtype::F64).unwrap().run else {
            panic!("firstmotion is a whole step")
        };
        assert!(matches!(run.run(Block::F64(xd)).unwrap(), Block::F64(v) if v == lab));

        // the record's checks, then the tables'
        let err = |a: &FirstmotionArgs, m: &Meta| {
            firstmotion_plan(a, m, Dtype::F32, &Notes::default())
                .err()
                .map(|e| e.to_string())
                .unwrap_or_default()
        };
        let mut ms = m.clone();
        ms.axes[0].unit = Some("ms".into());
        assert!(err(&args, &ms).starts_with("axis 1 is in unit1=\"ms\", not seconds"));
        let mut m3 = m.clone();
        m3.axes.push(Axis::new(2, 1.0, 0.0));
        assert!(err(&args, &m3).starts_with("axis 3 has 2 indices"));
        // a header interval that is not finite and above zero, the whole line
        for (d, said) in [
            (0.0, "0"),
            (-0.01, "-0.01"),
            (f64::NAN, "nan"),
            (f64::INFINITY, "inf"),
        ] {
            let mut md = m.clone();
            md.axes[0].d = d;
            let want = format!(
                "axis 1 has no finite, positive sampling interval (d1={said}); put d1= first"
            );
            assert_eq!(err(&args, &md), want);
        }
        let short = FirstmotionArgs {
            params: firstmotion::Params {
                after: pos(0.0099),
                ..params
            },
            ..args.clone()
        };
        assert!(err(&short, &m).starts_with("--after=0.0099 is shorter than one sample of 0.01"));
        let swapped = FirstmotionArgs {
            picks: ev.clone(),
            events: pk.clone(),
            ..args.clone()
        };
        assert_eq!(
            err(&swapped, &m),
            "--events must be n1 = 3 (event, start, picks), as pickphase writes it"
        );
        let none = fm_write(&dir, "none.rsf", 3, &[], &cols);
        let empty = FirstmotionArgs {
            events: none,
            ..args.clone()
        };
        assert!(
            err(&empty, &m).starts_with("--events holds no rows, so there is no pick to label")
        );
        let sev = fm_write(
            &dir,
            "sev.rsf",
            3,
            &[2.0, 2.5, 4.0],
            &[("stalta_columns", "start,end,stations")],
        );
        let stalta = FirstmotionArgs {
            events: sev,
            ..args.clone()
        };
        assert_eq!(
            err(&stalta, &m),
            "--events is a table of stalta_columns=start,end,stations, not the events pickphase writes, n1 = 3 (event, \
             start, picks)"
        );
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn zerocross_checks_its_volume_and_gives_the_dots_as_a_step() {
        use crate::io::Sink;
        use crate::io::rsf::{Layout, RsfOut};
        let z = Zerocross {
            fmin: 1.0,
            fmax: 20.0,
            smin: 0.0,
            ncross: 4,
            nbranch: 2,
            pad: Some(1024),
            ..Zerocross::default()
        };
        let mut m = Meta::of_shape(&[201, 2, 2]);
        (m.axes[0].d, m.axes[0].o) = (0.01, -1.0);
        let err = |m: &Meta, z: &Zerocross| {
            zerocross_input(m, Dtype::F32, "v.rsf", z)
                .unwrap_err()
                .to_string()
        };
        assert_eq!(
            err(&Meta::of_shape(&[201, 2, 3]), &z),
            "every station must be a master: n3=3 but n2=2"
        );
        assert_eq!(
            err(
                &m,
                &Zerocross {
                    fmax: 60.0,
                    ..z.clone()
                }
            ),
            "--fmax=60 is not below the Nyquist frequency 50 Hz"
        );
        assert!(zerocross_input(&m, Dtype::I32, "v.rsf", &z).is_err());
        // the lag axis: an interval that is not finite and above zero, then
        // an origin that is not finite, each in its whole line
        for (d, said) in [
            (0.0, "0"),
            (-0.01, "-0.01"),
            (f64::NAN, "nan"),
            (f64::INFINITY, "inf"),
        ] {
            let mut md = m.clone();
            md.axes[0].d = d;
            let want = format!(
                "axis 1 has no finite, positive sampling interval (d1={said}); put d1= first"
            );
            assert_eq!(err(&md, &z), want);
        }
        for o in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
            let mut mo = m.clone();
            mo.axes[0].o = o;
            assert_eq!(err(&mo, &z), "axis 1 must be lag, with a finite o1");
        }
        let mut named = m.clone();
        named.axes.push(Axis::new(2, 1.0, 0.0));
        named.set("xcorr_blocks", "ZZ,RR").unwrap();
        let vol = zerocross_input(
            &named,
            Dtype::F32,
            "v.rsf",
            &Zerocross {
                block: Some("1".into()),
                ..z.clone()
            },
        )
        .unwrap();
        assert_eq!(
            (vol.block, vol.kernel, vol.fold, vol.label.as_str()),
            (1, Kernel::Dj1, Fold::Even, "1")
        );
        assert!(
            err(
                &named,
                &Zerocross {
                    kernel: Some(Kernel::J0),
                    block: Some("RR".into()),
                    ..z.clone()
                }
            )
            .ends_with("reads with --kernel=dj1, not --kernel=j0")
        );

        // two stations 1 km apart, the pair's trace two spikes 0.1 s either side of zero lag
        let dir = std::env::temp_dir().join(format!("gb-zerocross-step-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let recs = dir.join("recs.rsf");
        let rm = Meta::of_shape(&[2, 2]);
        let mut out = RsfOut::create(Some(&recs), Layout::Packed).unwrap();
        out.start(&rm, Dtype::F32).unwrap();
        out.write_block(Block::F32(vec![0.0, 0.0, 1000.0, 0.0]))
            .unwrap();
        out.finish().unwrap();
        let mut v = vec![0.0f32; 2 * 2 * 201];
        // master 1, receiver 0
        v[2 * 201 + 90] = 1.0;
        v[2 * 201 + 110] = 1.0;
        let notes = Notes::default();
        let step = zerocross(z.clone(), Some(recs), notes.clone()).unwrap();
        let st = step.start(&m, Dtype::F32).unwrap();
        assert_eq!(
            (st.meta.counts(), st.dtype, st.meta.get("kernel")),
            (vec![4, 2, 1], Dtype::C32, Some(&"j0".into()))
        );
        let Run::Whole(run) = st.run else {
            panic!("zerocross runs on the whole volume")
        };
        let Block::C32(d) = run
            .run(Block::F64(v.iter().map(|&x| f64::from(x)).collect()))
            .unwrap()
        else {
            panic!("the dots are complex float")
        };
        // the crossings of cos(2 pi f 0.1 s) between 1 and 20 Hz: 2.5, 7.5, 12.5 and 17.5 Hz
        assert!(
            d[..4]
                .iter()
                .zip([2.5, 7.5, 12.5, 17.5])
                .all(|(c, f)| (c.re - f).abs() < 0.05),
            "{d:?}"
        );
        let said = notes.take();
        assert!(
            said[0].starts_with("the input is double and is read as float"),
            "{said:?}"
        );
        assert_eq!(said[1], "1 pair(s), 4 crossings, 4 kept (no ratio gate)");
        std::fs::remove_dir_all(&dir).unwrap();
        assert_eq!(
            zerocross(z, None, Notes::default())
                .err()
                .map(|e| e.to_string())
                .unwrap_or_default(),
            "--recs must be given"
        );
    }

    #[test]
    fn zerocross_refuses_a_double_recs_pair_too_far_apart_for_velocities_in_float() {
        use crate::io::Sink;
        use crate::io::rsf::{Layout, RsfOut};
        // a double --recs: stations 0 and 1 are 1e39 m apart, 0 and 2 1e38 m,
        // and 3 is 500 m from 0, which --dmax=1e3 keeps alone
        let dir = std::env::temp_dir().join(format!("gb-zerocross-far-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let write = |name: &str, xy: Vec<f64>| {
            let path = dir.join(name);
            let mut out = RsfOut::create(Some(&path), Layout::Packed).unwrap();
            out.start(&Meta::of_shape(&[2, xy.len() / 2]), Dtype::F64)
                .unwrap();
            out.write_block(Block::F64(xy)).unwrap();
            out.finish().unwrap();
            path
        };
        let far = |i2: usize, i3: usize| {
            format!(
                "stations {i2} and {i3} of --recs are too far apart for velocities in float: their distance r must \
                 keep r, 2 pi --fmax r and r over d1 below half the largest float, about 1.7e38, or a velocity of \
                 the pair is inf; --recs holds x and y in metres, and --dmax leaves out longer pairs (--recs in the \
                 manual)"
            )
        };
        let err = |path: &Path, n: usize, d1: f64| {
            zerocross_recs(path, n, pos(d1), &Zerocross::default())
                .unwrap_err()
                .to_string()
        };
        let recs = write("recs.rsf", vec![0.0, 0.0, 1e39, 0.0, 1e38, 0.0, 500.0, 0.0]);
        assert_eq!(err(&recs, 4, 0.01), far(0, 1));
        // 1e38 m alone, at the default --fmax and d1 = 1 s
        let r38 = write("r38.rsf", vec![0.0, 0.0, 1e38, 0.0]);
        assert_eq!(err(&r38, 2, 1.0), far(0, 1));
        let z = Zerocross {
            dmax: 1e3,
            ..Zerocross::default()
        };
        let (_, pairs) = zerocross_recs(&recs, 4, pos(0.01), &z).unwrap();
        assert_eq!(
            (pairs.master, pairs.receiver, pairs.dist),
            (vec![3], vec![0], vec![500.0])
        );
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn zerocross_refuses_a_d1_outside_the_normal_range_of_binary32() {
        // C's checks: 1e-50 is 0 in binary32, 1e-40 a denormal, 1e39 inf
        let z = Zerocross {
            fmin: 1e-60,
            fmax: 2e-60,
            ..Zerocross::default()
        };
        let vol = |d1: f64| {
            let mut m = Meta::of_shape(&[401, 2, 2]);
            (m.axes[0].d, m.axes[0].o) = (d1, -200.0 * d1);
            zerocross_input(&m, Dtype::F32, "v.rsf", &z)
        };
        let line = |said: &str| {
            format!(
                "d1={said} is outside the normal range of binary32, 2^-126 to below 2^128 s: the lags are the \
                 program's binary32 arithmetic (the manual's description says what the input holds)"
            )
        };
        let err = |d1: f64| vol(d1).unwrap_err().to_string();
        assert_eq!(err(1e-50), line(&format!("0.{}1", "0".repeat(49))));
        assert_eq!(err(1e-40), line(&format!("0.{}1", "0".repeat(39))));
        assert_eq!(err(1e39), line(&format!("1{}", "0".repeat(39))));
        // the ends of the range are taken, the doubles just past them refused
        let (lo, hi) = (f64::from(f32::MIN_POSITIVE), f64::from(f32::MAX));
        assert!(vol(lo).is_ok() && vol(hi).is_ok());
        for d1 in [lo.next_down(), hi.next_up()] {
            assert_eq!(err(d1), line(&token::double(d1)));
        }
    }

    #[test]
    fn zerocross_refuses_a_zero_lag_past_axis_1() {
        let z = Zerocross {
            fmin: 0.5,
            fmax: 2.0,
            ..Zerocross::default()
        };
        let vol = |n1: usize, o1: f64, d1: f64| {
            let mut m = Meta::of_shape(&[n1, 2, 2]);
            (m.axes[0].d, m.axes[0].o) = (d1, o1);
            zerocross_input(&m, Dtype::F32, "v.rsf", &z)
        };
        let line = |at: &str, n1: usize| {
            format!(
                "the zero lag lies outside axis 1: -o1/d1 = {at} is past its {n1} samples; axis 1 is the lag, with \
                 the zero lag on it, as xcorr domain=time writes it (the manual's description says what the input \
                 holds)"
            )
        };
        // C's check: o1=-30 on 2001 samples of 0.01 s, the zero lag at sample 3000; o1=-10 runs
        assert_eq!(
            vol(2001, -30.0, 0.01).unwrap_err().to_string(),
            line("3000", 2001)
        );
        assert!(vol(2001, -10.0, 0.01).is_ok());
        // the last of 11 samples is on the axis, half a sample past it is not,
        // and the half is printed as C's %.0f prints it, to the even 10
        assert!(vol(11, -1.25, 0.125).is_ok());
        assert_eq!(
            vol(11, -1.3125, 0.125).unwrap_err().to_string(),
            line("10", 11)
        );
        // a zero lag before the axis is the first sample, as before
        assert!(vol(11, 0.5, 0.125).is_ok());
    }
}
