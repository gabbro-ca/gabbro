// a chain of tools run in one pass: each step's header rule, then the data
// a block of whole traces at a time through every step that works on
// traces, materializing only where a step needs the whole cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! A [`Pipeline`] is what a shell pipe of `gb` tools does, in one process:
//! `gb bandpass | gb window | gb fft1` becomes three steps over one source
//! and one sink. Each step converts its output to the format the tool
//! would write (fft1 of float64 gives native_complex, rounded once), so a
//! pipeline writes the same samples as the chain of tools it replaces.
//!
//! Steps that work on whole traces ([`TraceStep`]: bandpass, fft1, window,
//! smooth along axis 1) are fused: a block of traces is read once, passed
//! through each of them, and written, so no intermediate ever exists
//! whole. A step that needs the whole cube ([`WholeStep`]: transp, smooth
//! along a slow axis) is a barrier: what comes before it is collected in
//! memory (within the memory budget), and streaming resumes after it.

pub mod steps;

use std::borrow::Cow;

use num_complex::Complex;

use crate::io::format::{decode, encode, swap_bytes, Format};
use crate::io::{Input, Output};
use crate::meta::Meta;
use crate::{bail, mem, Error, Result};

/// Samples in the type a format holds: float for native and xdr float
/// (held native), double, float complex, or raw elements of any other
/// format (which only the steps that move samples take).
#[derive(Debug, Clone, PartialEq)]
pub enum Block {
    F32(Vec<f32>),
    F64(Vec<f64>),
    C32(Vec<Complex<f32>>),
    Raw { esize: usize, bytes: Vec<u8> },
}

impl Block {
    /// An empty block of the type `fmt` holds.
    pub fn empty(fmt: Format) -> Block {
        match fmt {
            Format::NativeFloat | Format::XdrFloat => Block::F32(Vec::new()),
            Format::NativeDouble => Block::F64(Vec::new()),
            Format::NativeComplex => Block::C32(Vec::new()),
            f => Block::Raw { esize: f.esize(), bytes: Vec::new() },
        }
    }

    /// Samples from bytes in `fmt`.
    pub fn decode(fmt: Format, bytes: &[u8]) -> Block {
        match fmt {
            Format::NativeFloat | Format::XdrFloat => Block::F32(decode::<f32>(bytes, fmt).into_owned()),
            Format::NativeDouble => Block::F64(decode::<f64>(bytes, fmt).into_owned()),
            Format::NativeComplex => Block::C32(collect(bytes)),
            f => Block::Raw { esize: f.esize(), bytes: bytes.to_vec() },
        }
    }

    /// `n` samples of `fmt` read from `src` straight into the block.
    fn read(src: &mut dyn Source, fmt: Format, n: usize) -> Result<Block> {
        let mut b = Block::empty(fmt);
        match &mut b {
            Block::F32(v) => {
                v.resize(n, 0.0);
                src.read(bytemuck::cast_slice_mut(v))?;
                if fmt == Format::XdrFloat {
                    swap_bytes(v);
                }
            }
            Block::F64(v) => {
                v.resize(n, 0.0);
                src.read(bytemuck::cast_slice_mut(v))?;
            }
            Block::C32(v) => {
                v.resize(n, Complex::new(0.0, 0.0));
                src.read(bytemuck::cast_slice_mut(v))?;
            }
            Block::Raw { esize, bytes } => {
                bytes.resize(n * *esize, 0);
                src.read(bytes)?;
            }
        }
        Ok(b)
    }

    /// The bytes in `fmt` (xdr swapped back to big-endian).
    pub fn encode(&self, fmt: Format) -> Cow<'_, [u8]> {
        match self {
            Block::F32(v) => encode(v, fmt),
            Block::F64(v) => encode(v, fmt),
            Block::C32(v) => Cow::Borrowed(bytemuck::cast_slice(v)),
            Block::Raw { bytes, .. } => Cow::Borrowed(bytes),
        }
    }

    /// The samples' bytes in host order.
    pub fn bytes(&self) -> &[u8] {
        match self {
            Block::F32(v) => bytemuck::cast_slice(v),
            Block::F64(v) => bytemuck::cast_slice(v),
            Block::C32(v) => bytemuck::cast_slice(v),
            Block::Raw { bytes, .. } => bytes,
        }
    }

    /// The samples' bytes in host order, to write into.
    pub fn bytes_mut(&mut self) -> &mut [u8] {
        match self {
            Block::F32(v) => bytemuck::cast_slice_mut(v),
            Block::F64(v) => bytemuck::cast_slice_mut(v),
            Block::C32(v) => bytemuck::cast_slice_mut(v),
            Block::Raw { bytes, .. } => bytes,
        }
    }

    /// A block of this one's type and length, all zeros.
    pub fn zeroed_like(&self) -> Block {
        match self {
            Block::F32(v) => Block::F32(vec![0.0; v.len()]),
            Block::F64(v) => Block::F64(vec![0.0; v.len()]),
            Block::C32(v) => Block::C32(vec![Complex::new(0.0, 0.0); v.len()]),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: vec![0; bytes.len()] },
        }
    }

    /// Bytes per sample.
    pub fn esize(&self) -> usize {
        match self {
            Block::F32(_) => 4,
            Block::F64(_) | Block::C32(_) => 8,
            Block::Raw { esize, .. } => *esize,
        }
    }

    /// The number of samples.
    pub fn len(&self) -> usize {
        self.bytes().len() / self.esize()
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Move `other`'s samples onto the end of this block.
    fn append(&mut self, other: Block) -> Result<()> {
        match (self, other) {
            (Block::F32(a), Block::F32(b)) => a.extend(b),
            (Block::F64(a), Block::F64(b)) => a.extend(b),
            (Block::C32(a), Block::C32(b)) => a.extend(b),
            (Block::Raw { bytes: a, .. }, Block::Raw { bytes: b, .. }) => a.extend(b),
            _ => bail!("a step changed its sample type mid-stream"),
        }
        Ok(())
    }

    /// A copy of `n` samples from sample `at` (fewer at the end).
    fn slice(&self, at: usize, n: usize) -> Block {
        fn part<T: Clone>(v: &[T], at: usize, n: usize) -> Vec<T> {
            v.iter().skip(at).take(n).cloned().collect()
        }
        match self {
            Block::F32(v) => Block::F32(part(v, at, n)),
            Block::F64(v) => Block::F64(part(v, at, n)),
            Block::C32(v) => Block::C32(part(v, at, n)),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: part(bytes, at * esize, n * esize) },
        }
    }
}

/// Host-order bytes as samples of `T`, copied (the bytes need not be
/// aligned for `T`).
fn collect<T: bytemuck::Pod>(bytes: &[u8]) -> Vec<T> {
    let n = bytes.len() / size_of::<T>();
    let mut v = vec![T::zeroed(); n];
    bytemuck::cast_slice_mut(&mut v).copy_from_slice(&bytes[..n * size_of::<T>()]);
    v
}

/// A step as the user asked for it: a tool and its options, not yet
/// fitted to an input. Starting it on a header checks that input (every
/// refusal happens here, before any output exists) and gives the output's
/// header and format and the running step, built for that input.
pub trait StepSpec: Send + Sync {
    fn start(&self, m: &Meta, fmt: Format) -> Result<Started>;
}

/// A step as the user asked for it.
pub type Step = Box<dyn StepSpec>;

/// A started step: the header it makes, and how it runs.
pub struct Started {
    pub meta: Meta,
    pub fmt: Format,
    pub run: Run,
}

/// How a started step takes its samples.
pub enum Run {
    /// A block of whole traces at a time, so these steps are fused.
    Trace(Box<dyn TraceRun>),
    /// The whole cube at once: a barrier in the stream.
    Whole(Box<dyn WholeRun>),
}

/// A step that works on whole traces: each block it is given is a number
/// of complete traces (axis 1), and it returns complete output traces.
pub trait TraceRun: Send {
    /// `first` is the index, among all the traces this step sees, of the
    /// block's first trace.
    fn block(&self, first: usize, b: Block) -> Result<Block>;
}

/// A step that needs the whole cube at once.
pub trait WholeRun: Send {
    fn run(&self, b: Block) -> Result<Block>;
}

/// An operation in place on real samples of either precision: the steps
/// that only do arithmetic (bandpass, smooth) are this, once for both.
pub trait RealOp {
    fn apply<T: crate::Real>(&self, v: &mut [T]) -> Result<()>;
}

/// An operation that keeps some samples of each trace, whatever their
/// type (window): `unit` elements of `T` make one sample.
pub trait GatherOp {
    fn gather<T: Copy>(&self, v: &[T], unit: usize) -> Vec<T>;
}

impl Block {
    /// `op` on the samples in place, when they are real; `tool` names the
    /// step for the error when they are not.
    pub fn apply_real(mut self, tool: &str, op: &impl RealOp) -> Result<Block> {
        match &mut self {
            Block::F32(v) => op.apply(v)?,
            Block::F64(v) => op.apply(v)?,
            _ => bail!("{tool} was handed samples of the wrong type"),
        }
        Ok(self)
    }

    /// The samples `op` keeps, in a block of the same type.
    pub fn gather(&self, op: &impl GatherOp) -> Block {
        match self {
            Block::F32(v) => Block::F32(op.gather(v, 1)),
            Block::F64(v) => Block::F64(op.gather(v, 1)),
            Block::C32(v) => Block::C32(op.gather(v, 1)),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: op.gather(bytes, *esize) },
        }
    }
}

/// Where samples come from: a file or pipe, or bytes in memory.
pub trait Source {
    /// Fill `buf` with the next bytes, or fail if they run out.
    fn read(&mut self, buf: &mut [u8]) -> Result<()>;
}

impl Source for Input {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        self.read_exact(buf)
    }
}

/// Bytes in memory as a source.
pub struct Bytes<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> Bytes<'a> {
    pub fn new(data: &'a [u8]) -> Self {
        Bytes { data, pos: 0 }
    }
}

impl Source for Bytes<'_> {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        let end = self.pos + buf.len();
        if end > self.data.len() {
            bail!("the input ended early");
        }
        buf.copy_from_slice(&self.data[self.pos..end]);
        self.pos = end;
        Ok(())
    }
}

/// Where a pipeline's result goes.
pub trait Sink {
    /// The output's header, before any samples.
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<()>;
    fn write(&mut self, bytes: &[u8]) -> Result<()>;
}

impl Sink for Output {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<()> {
        self.header.set_format(fmt);
        self.header.set_meta(m)
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        Output::write(self, bytes)
    }
}

/// A sink that keeps everything in memory.
#[derive(Debug, Default)]
pub struct Collect {
    pub meta: Meta,
    pub format: Option<Format>,
    pub bytes: Vec<u8>,
}

impl Sink for Collect {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<()> {
        self.meta = m.clone();
        self.format = Some(fmt);
        Ok(())
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        self.bytes.extend_from_slice(bytes);
        Ok(())
    }
}

/// Bytes of input per block of traces: enough to keep every core busy,
/// small enough to stay in cache-friendly pieces.
const BLOCK_BYTES: usize = 8 << 20;

/// One step of a pipeline: what was asked, the tool it is (which names
/// it in a chain's errors), and the history line it writes.
struct Entry {
    spec: Step,
    name: String,
    stamp: String,
}

/// Steps run in order over one source into one sink.
#[derive(Default)]
pub struct Pipeline {
    entries: Vec<Entry>,
    named: bool,
    budget: Option<u64>,
}

/// What a step sees: its input's counts and format.
struct Stage {
    counts: Vec<usize>,
    fmt: Format,
}

impl Stage {
    /// Samples along axis 1 (0 for an empty axis).
    fn n1(&self) -> usize {
        self.counts.first().copied().unwrap_or(1)
    }

    fn traces(&self) -> usize {
        self.counts.iter().skip(1).product()
    }

    /// Bytes of one trace.
    fn trace_bytes(&self) -> usize {
        self.n1() * self.fmt.esize()
    }

    /// Bytes of the whole cube.
    fn bytes(&self) -> usize {
        self.counts.iter().product::<usize>() * self.fmt.esize()
    }

    fn samples(&self) -> usize {
        self.counts.iter().product()
    }
}

/// Every step started: each one's running form and what it is given, and
/// the output's header and format (its stage too, for sizing blocks).
struct Plan {
    steps: Vec<(Run, Stage)>,
    out: Stage,
    meta: Meta,
}

/// Where the next blocks come from: the source, or a whole step's result
/// and how far into it the blocks have got.
enum Feed<'s> {
    Source(&'s mut dyn Source),
    Memory(Block, usize),
}

impl Feed<'_> {
    fn next(&mut self, fmt: Format, n: usize) -> Result<Block> {
        match self {
            Feed::Source(s) => Block::read(&mut **s, fmt, n),
            Feed::Memory(b, at) => {
                let out = b.slice(*at, n);
                *at += n;
                Ok(out)
            }
        }
    }
}

impl Pipeline {
    pub fn new() -> Self {
        Self::default()
    }

    /// Add a step, the tool it is, and the history line it writes.
    pub fn push(&mut self, name: impl Into<String>, spec: Step, stamp: impl Into<String>) -> &mut Self {
        self.entries.push(Entry { spec, name: name.into(), stamp: stamp.into() });
        self
    }

    /// The bytes the steps that need the whole cube may hold at once
    /// (default: the node's memory budget, `mem::default_budget`).
    pub fn budget(&mut self, bytes: u64) -> &mut Self {
        self.budget = Some(bytes);
        self
    }

    /// Say which step a refusal comes from (`gb chain` does; a single
    /// tool's errors already carry its name).
    pub fn name_steps(&mut self) -> &mut Self {
        self.named = true;
        self
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    /// Start every step on the header its predecessor makes, so that all
    /// refusals come before any output, then check the memory the steps
    /// that need the whole cube will hold.
    fn start(&self, meta: &Meta, fmt: Format) -> Result<Plan> {
        let blame = |e: Error, name: &str| if self.named { e.from_step(name) } else { e };
        let (mut m, mut f) = (meta.clone(), fmt);
        let mut steps = Vec::with_capacity(self.entries.len());
        for e in &self.entries {
            let started = e.spec.start(&m, f).map_err(|err| blame(err, &e.name))?;
            steps.push((started.run, Stage { counts: m.counts(), fmt: f }));
            m = started.meta;
            // a written header never carries stray keys past its last axis
            m.beyond.clear();
            m.history.push(e.stamp.clone());
            f = started.fmt;
        }
        let plan = Plan { steps, out: Stage { counts: m.counts(), fmt: f }, meta: m };

        // a step that needs the whole cube holds its input and its output
        // (or working copy) at once, and while a run of trace steps sits
        // between it and an earlier one, that one's result too
        let budget = self.budget.unwrap_or_else(mem::default_budget) as usize;
        let mut feeding = 0;
        let mut after_whole = false;
        for ((run, stage), e) in plan.steps.iter().zip(&self.entries) {
            match run {
                Run::Whole(_) => {
                    let need = 2 * stage.bytes() + feeding;
                    if need > budget {
                        let mb = |b: usize| b.div_ceil(1 << 20);
                        let what = format!(
                            "needs the whole cube in memory, {} MB with its working copy, past the {} MB budget",
                            mb(need),
                            mb(budget)
                        );
                        return Err(if self.named {
                            Error::new(format!("{what}; raise it with --mem, or split the chain here")).from_step(&e.name)
                        } else {
                            Error::new(format!("{what}; raise it with --mem (gigabytes)"))
                        });
                    }
                    (feeding, after_whole) = (0, true);
                }
                Run::Trace(_) if after_whole => (feeding, after_whole) = (stage.bytes(), false),
                Run::Trace(_) => {}
            }
        }
        Ok(plan)
    }

    /// The output header and format this pipeline makes from `meta` in
    /// `fmt`, without running it.
    pub fn header(&self, meta: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        let plan = self.start(meta, fmt)?;
        Ok((plan.meta, plan.out.fmt))
    }

    /// Run the steps over the samples of `src` (described by `meta` and
    /// `fmt`) into `sink`: each run of trace steps streams a block at a
    /// time, into the sink or into the whole step that ends the run, whose
    /// result then feeds what follows.
    pub fn run(&self, meta: &Meta, fmt: Format, src: &mut dyn Source, sink: &mut dyn Sink) -> Result<()> {
        let Plan { steps, out, meta: out_meta } = self.start(meta, fmt)?;
        sink.start(&out_meta, out.fmt)?;
        let mut feed = Feed::Source(src);
        let mut steps = steps.into_iter().peekable();
        if steps.peek().is_none() {
            let n = meta.counts().iter().product();
            return sink.write(&feed.next(fmt, n)?.encode(fmt));
        }
        loop {
            // a segment: the trace steps up to the next whole step (or the end)
            let mut traces = Vec::new();
            while let Some((Run::Trace(t), stage)) = steps.next_if(|(run, _)| matches!(run, Run::Trace(_))) {
                traces.push((t, stage));
            }
            // the next step, if any, is the whole step that ends the segment
            let whole = steps.next().map(|(run, stage)| match run {
                Run::Whole(w) => (w, stage),
                Run::Trace(_) => unreachable!("next_if took every trace step"),
            });
            let after = whole.as_ref().map(|(_, s)| s).unwrap_or(&out);
            let mut collected = whole.as_ref().map(|(_, s)| Block::empty(s.fmt));
            if let Some((_, first)) = traces.first() {
                // traces per block: sized by the widest trace anywhere in the
                // segment (fft1 --n1 can make each far wider than it came in),
                // so a block stays near BLOCK_BYTES at every step
                let widest = traces.iter().map(|(_, s)| s.trace_bytes()).chain([after.trace_bytes()]).max().unwrap_or(1);
                let (n1, ntr) = (first.n1(), first.traces());
                let per = (BLOCK_BYTES / widest.max(1)).clamp(1, ntr.max(1));
                let mut seen = vec![0usize; traces.len()];
                for done in (0..ntr).step_by(per) {
                    let k = per.min(ntr - done);
                    let mut b = feed.next(first.fmt, k * n1)?;
                    for ((step, stage), seen) in traces.iter().zip(seen.iter_mut()) {
                        // an empty axis 1 still has its traces, of no samples
                        let n = b.len().checked_div(stage.n1()).unwrap_or(k);
                        b = step.block(*seen, b)?;
                        *seen += n;
                    }
                    match &mut collected {
                        Some(c) => c.append(b)?,
                        None => sink.write(&b.encode(out.fmt))?,
                    }
                }
            }
            let Some((step, stage)) = whole else { return Ok(()) };
            // the whole step (its memory checked in start): all of its input,
            // then its result feeds whatever follows
            let input = match collected {
                Some(c) if !traces.is_empty() => c,
                _ => feed.next(stage.fmt, stage.samples())?,
            };
            let result = step.run(input)?;
            if steps.peek().is_none() {
                return sink.write(&result.encode(out.fmt));
            }
            feed = Feed::Memory(result, 0);
        }
    }
}

/// Run `pipeline` over an opened input into `out` (an output file, as a
/// `gb` tool does, or any other sink).
pub fn run_files(pipeline: &Pipeline, inp: &mut Input, out: &mut dyn Sink) -> Result<()> {
    let (meta, fmt) = (inp.header.meta(), inp.header.format);
    pipeline.run(&meta, fmt, inp, out)
}
