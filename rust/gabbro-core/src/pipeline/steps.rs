// the tools as pipeline steps: each one's checks and header rule, and its
// kernel over a block of traces (or the whole cube).
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: the checks and messages of tools/{bandpass,fft1,window,
// smooth,transp}/main.c, as the gb tools carried them.

use num_complex::Complex;

use super::{Block, Step, TraceStep, WholeStep};
use crate::io::format::{Format, Precision};
use crate::kernels::bandpass::{Bandpass, BandpassPlan};
use crate::kernels::fft1::{forward_meta, good_size, half_len, inverse_meta, Fft1Plan, Norm};
use crate::kernels::smooth::smooth;
use crate::kernels::transp::{transp_into, transp_meta};
use crate::kernels::window::{pick, window_meta, AxisSel, Win};
use crate::meta::Meta;
use crate::{bail, Error, Result, MAX_DIM};

fn wrong_type(tool: &str) -> Error {
    Error::new(format!("{tool} was handed samples of the wrong type"))
}

// ---- bandpass -----------------------------------------------------------------

struct BandpassStep {
    params: Bandpass,
    plan: Option<BandpassPlan>,
}

/// `gb bandpass`: a zero-phase Butterworth filter along axis 1.
pub fn bandpass(params: Bandpass) -> Result<Step> {
    params.validate()?;
    Ok(Step::Trace(Box::new(BandpassStep { params, plan: None })))
}

impl TraceStep for BandpassStep {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        if Precision::of(fmt).is_none() {
            bail!(
                "real data only (float or double); run dd first (a complex spectrum already has fft1's axis to \
                 window)"
            );
        }
        let Some(ax1) = m.axes.first() else { bail!("axis 1 needs at least two samples to filter") };
        // settles every refusal on the axis before the output exists
        self.plan = Some(BandpassPlan::new(ax1.n.max(0) as usize, ax1.d, &self.params)?);
        if m.counts().iter().product::<usize>() == 0 {
            bail!("the input holds nothing to filter");
        }
        Ok((m.clone(), fmt))
    }

    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let plan = self.plan.as_ref().expect("started");
        Ok(match b {
            Block::F32(mut v) => {
                plan.apply(&mut v)?;
                Block::F32(v)
            }
            Block::F64(mut v) => {
                plan.apply(&mut v)?;
                Block::F64(v)
            }
            _ => return Err(wrong_type("bandpass")),
        })
    }
}

// ---- fft1 ---------------------------------------------------------------------

struct Fft1Step {
    inverse: bool,
    norm: Norm,
    n1: Option<i64>,
    opt: bool,
    nin: usize,
    plan: Option<Fft1Plan>,
}

/// `gb fft1`: the half spectrum of every trace, padded to `n1` (a fast
/// length with `opt`), or with `inverse` the traces back from one.
pub fn fft1(inverse: bool, norm: Norm, n1: Option<i64>, opt: bool) -> Step {
    Step::Trace(Box::new(Fft1Step { inverse, norm, n1, opt, nin: 0, plan: None }))
}

impl TraceStep for Fft1Step {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        if self.inverse {
            if fmt != Format::NativeComplex {
                bail!("--inv wants a complex half spectrum; this input is not complex (a forward fft1 makes one)");
            }
        } else if Precision::of(fmt).is_none() {
            bail!("float or double data only; run dd first (--inv takes a complex spectrum back)");
        }
        let Some(ax1) = m.axes.first() else { bail!("the input has no axis 1 to transform") };
        let nin = ax1.n as i64;
        if nin < 1 {
            bail!("the input has no axis 1 to transform");
        }
        if ax1.d.is_nan() || ax1.d <= 0.0 {
            bail!("axis 1 has no positive sampling interval (d1), so the transformed axis cannot be derived; put d1= first");
        }
        let (nfft, out) = if !self.inverse {
            let mut nfft = self.n1.unwrap_or(nin);
            if nfft < nin {
                bail!("--n1 {nfft} is shorter than the input's {nin}: fft1 pads, it never cuts; run window first");
            }
            if nfft > i32::MAX as i64 {
                bail!("--n1 {nfft} is past the longest axis a header holds");
            }
            if self.opt {
                nfft = good_size(nfft as usize) as i64;
            }
            (nfft as usize, forward_meta(m, nfft as usize)?)
        } else {
            // the forward recorded the axis it replaced, so the round trip
            // gives back the typed values; a spectrum from elsewhere is derived
            inverse_meta(m, self.n1)?
        };
        if m.counts().iter().skip(1).product::<usize>() < 1 {
            bail!("the input holds no traces");
        }
        self.nin = nin as usize;
        self.plan = Some(Fft1Plan::new(nfft));
        Ok((out, if self.inverse { Format::NativeFloat } else { Format::NativeComplex }))
    }

    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let plan = self.plan.as_ref().expect("started");
        let (nfft, nc) = (plan.nfft(), half_len(plan.nfft()));
        Ok(match (self.inverse, b) {
            (false, Block::F32(v)) => {
                let mut spec = vec![Complex::new(0.0f32, 0.0); v.len() / self.nin * nc];
                plan.forward_into(&v, self.nin, &mut spec, self.norm);
                Block::C32(spec)
            }
            (false, Block::F64(v)) => {
                // RSF has no double complex: each f64 bin is rounded once, as gb fft1 writes it
                let mut spec = vec![Complex::new(0.0f64, 0.0); v.len() / self.nin * nc];
                plan.forward_into(&v, self.nin, &mut spec, self.norm);
                Block::C32(spec.iter().map(|c| Complex::new(c.re as f32, c.im as f32)).collect())
            }
            (true, Block::C32(v)) => {
                let mut out = vec![0.0f32; v.len() / nc * nfft];
                plan.inverse_into(&v, &mut out, self.norm);
                Block::F32(out)
            }
            _ => return Err(wrong_type("fft1")),
        })
    }
}

// ---- window -------------------------------------------------------------------

struct WindowStep {
    sels: Vec<AxisSel>,
    squeeze: bool,
    names: Option<Vec<String>>,
    nin: Vec<usize>,
    wins: Vec<Win>,
    rows: Option<Vec<usize>>,
}

/// `gb window`: a regular subset of every axis (`sels`, axis 1 first),
/// or with `names` the named rows of axis 1 (keyN= keys) in that order.
pub fn window(sels: Vec<AxisSel>, names: Option<Vec<String>>, squeeze: bool) -> Step {
    Step::Trace(Box::new(WindowStep { sels, squeeze, names, nin: Vec::new(), wins: Vec::new(), rows: None }))
}

impl TraceStep for WindowStep {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        let rows: Option<Vec<usize>> = match &self.names {
            None => None,
            Some(names) => {
                if self.sels.first().is_some_and(|s| !s.is_empty()) {
                    bail!("--rows replaces the window options on axis 1");
                }
                let n1 = m.axes.first().map(|a| a.n).unwrap_or(0);
                let mut idx = Vec::new();
                for name in names {
                    let k = (1..=n1 as usize).find(|k| m.get(&format!("key{k}")) == Some(name.as_str())).ok_or_else(
                        || Error::new(format!("--rows names \"{name}\" but no key1=..key{n1}= holds it")),
                    )?;
                    idx.push(k - 1);
                }
                Some(idx)
            }
        };
        let (wins, mut out) = window_meta(m, &self.sels, rows.as_deref(), self.squeeze)?;
        if let Some(names) = &self.names {
            out.remove_prefix("key");
            for (i, name) in names.iter().enumerate() {
                out.set_str(&format!("key{}", i + 1), name)?;
            }
        }
        self.rows = rows;
        self.nin = m.counts();
        self.wins = wins;
        Ok((out, fmt))
    }

    fn block(&self, first: usize, b: Block) -> Result<Block> {
        // trace g (counting from 0 over axes 2..) is kept when each of its
        // indices is one the window takes; its samples are the picks
        let keep = |g: usize| {
            let mut rest = g;
            self.nin.iter().zip(&self.wins).skip(1).all(|(&n, w)| {
                let i = rest % n.max(1);
                rest /= n.max(1);
                i >= w.f && (i - w.f).is_multiple_of(w.j) && (i - w.f) / w.j < w.n
            })
        };
        let (w1, rows) = (&self.wins[0], self.rows.as_deref());
        let n1 = self.nin.first().copied().unwrap_or(1);
        Ok(match b {
            Block::F32(v) => Block::F32(gather_as(&v, 1, n1, first, w1, rows, &keep)),
            Block::F64(v) => Block::F64(gather_as(&v, 1, n1, first, w1, rows, &keep)),
            Block::C32(v) => Block::C32(gather_as(&v, 1, n1, first, w1, rows, &keep)),
            Block::Raw { esize, bytes } => Block::Raw { esize, bytes: gather_as(&bytes, esize, n1, first, w1, rows, &keep) },
        })
    }
}

/// The kept traces of a block (each `n1` elements of `unit`), each
/// reduced to the samples the window keeps.
fn gather_as<T: Copy>(
    src: &[T],
    unit: usize,
    n1: usize,
    first: usize,
    w1: &Win,
    rows: Option<&[usize]>,
    keep: &impl Fn(usize) -> bool,
) -> Vec<T> {
    let mut out = Vec::new();
    for (t, trace) in src.chunks_exact((n1 * unit).max(1)).enumerate() {
        if keep(first + t) {
            pick(trace, unit, w1, rows, &mut out);
        }
    }
    out
}

// ---- smooth -------------------------------------------------------------------

struct SmoothStep {
    rect: Vec<Option<usize>>,
    repeat: usize,
    counts: Vec<usize>,
    full: Vec<usize>,
}

/// `gb smooth`: triangle smoothing of radius `rect[i]` along axis i+1
/// (None where not asked). Along axis 1 alone it works trace by trace;
/// along a slower axis it needs the whole cube.
pub fn smooth_step(rect: Vec<Option<usize>>, repeat: usize) -> Step {
    let along_1 = rect.iter().skip(1).all(|r| r.unwrap_or(1) <= 1);
    let s = SmoothStep { rect, repeat, counts: Vec::new(), full: Vec::new() };
    if along_1 { Step::Trace(Box::new(s)) } else { Step::Whole(Box::new(s)) }
}

impl SmoothStep {
    fn begin(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        if Precision::of(fmt).is_none() {
            bail!("real data only; run dd first");
        }
        let nd = m.axes.len();
        if nd == 0 {
            bail!("the input has no axis to smooth");
        }
        if let Some(ax) = (nd + 1..=MAX_DIM).find(|&ax| self.rect.get(ax - 1).is_some_and(Option::is_some)) {
            bail!("axis {ax} outside the input's {nd}");
        }
        self.counts = m.counts();
        self.full = (0..nd).map(|i| self.rect.get(i).copied().flatten().unwrap_or(1)).collect();
        if self.counts.iter().product::<usize>() == 0 {
            bail!("the input holds nothing to smooth");
        }
        Ok((m.clone(), fmt))
    }

    fn apply(&self, b: Block, shape: &[usize], rect: &[usize]) -> Result<Block> {
        Ok(match b {
            Block::F32(mut v) => {
                smooth(&mut v, shape, rect, self.repeat)?;
                Block::F32(v)
            }
            Block::F64(mut v) => {
                smooth(&mut v, shape, rect, self.repeat)?;
                Block::F64(v)
            }
            _ => return Err(wrong_type("smooth")),
        })
    }
}

impl TraceStep for SmoothStep {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        self.begin(m, fmt)
    }

    fn block(&self, _first: usize, b: Block) -> Result<Block> {
        let n1 = self.counts[0].max(1);
        let shape = [n1, b.len() / n1];
        self.apply(b, &shape, &[self.full[0], 1])
    }
}

impl WholeStep for SmoothStep {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        self.begin(m, fmt)
    }

    fn run(&self, b: Block) -> Result<Block> {
        self.apply(b, &self.counts, &self.full)
    }
}

// ---- transp -------------------------------------------------------------------

struct TranspStep {
    a: usize,
    b: usize,
    counts: Vec<usize>,
}

/// `gb transp`: swap axes `a` and `b` (1-based); the whole cube at once.
pub fn transp_step(a: usize, b: usize) -> Result<Step> {
    if a == b || !(1..=MAX_DIM).contains(&a) || !(1..=MAX_DIM).contains(&b) {
        bail!("plane={a}{b} is not two distinct axes");
    }
    Ok(Step::Whole(Box::new(TranspStep { a: a.min(b), b: a.max(b), counts: Vec::new() })))
}

impl WholeStep for TranspStep {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        let mut padded = m.clone();
        padded.axes.resize(padded.axes.len().max(self.b), Default::default());
        self.counts = padded.counts();
        if self.counts.iter().product::<usize>() == 0 || fmt.esize() == 0 {
            bail!("the input holds nothing to move");
        }
        Ok((transp_meta(m, self.a, self.b), fmt))
    }

    fn run(&self, b: Block) -> Result<Block> {
        // straight into a typed output, so the cube is held twice (in and
        // out), not three times
        let mut out = b.zeroed_like();
        transp_into(b.bytes(), out.bytes_mut(), b.esize(), &self.counts, self.a, self.b);
        Ok(out)
    }
}
