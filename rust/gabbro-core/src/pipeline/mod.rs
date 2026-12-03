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

    /// A block of this one's type holding `bytes` (host order).
    pub fn with_bytes(&self, bytes: Vec<u8>) -> Block {
        match self {
            Block::F32(_) => Block::F32(collect(&bytes)),
            Block::F64(_) => Block::F64(collect(&bytes)),
            Block::C32(_) => Block::C32(collect(&bytes)),
            Block::Raw { esize, .. } => Block::Raw { esize: *esize, bytes },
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

    /// The first `n` samples, taken off the front.
    fn take(&mut self, n: usize) -> Block {
        fn split<T>(v: &mut Vec<T>, n: usize) -> Vec<T> {
            let rest = v.split_off(n.min(v.len()));
            std::mem::replace(v, rest)
        }
        match self {
            Block::F32(v) => Block::F32(split(v, n)),
            Block::F64(v) => Block::F64(split(v, n)),
            Block::C32(v) => Block::C32(split(v, n)),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: split(bytes, n * *esize) },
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

/// A step that works on whole traces: each block it is given is a number
/// of complete traces (axis 1), and it returns complete output traces.
pub trait TraceStep: Send {
    /// The output header and format for an input of `m` in `fmt`; every
    /// refusal happens here, before any output exists, and the step gets
    /// ready (plans) for that input.
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)>;
    /// Whole traces in, whole traces out. `first` is the index, among all
    /// the traces this step sees, of the block's first trace.
    fn block(&self, first: usize, b: Block) -> Result<Block>;
}

/// A step that needs the whole cube at once.
pub trait WholeStep: Send {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)>;
    fn run(&self, b: Block) -> Result<Block>;
}

pub enum Step {
    Trace(Box<dyn TraceStep>),
    Whole(Box<dyn WholeStep>),
}

impl Step {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        match self {
            Step::Trace(s) => s.start(m, fmt),
            Step::Whole(s) => s.start(m, fmt),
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

/// Steps run in order over one source into one sink, each with its tool's
/// name and the history line it adds.
#[derive(Default)]
pub struct Pipeline {
    steps: Vec<(Step, String)>,
    names: Vec<String>,
    named: bool,
}

/// What a step sees: its input's counts and format.
struct Stage {
    counts: Vec<usize>,
    fmt: Format,
}

impl Stage {
    fn traces(&self) -> usize {
        self.counts.iter().skip(1).product()
    }
}

/// Where the next blocks come from: the source, or a whole step's result.
enum Feed<'s> {
    Source(&'s mut dyn Source),
    Memory(Block),
}

impl Feed<'_> {
    fn next(&mut self, fmt: Format, n: usize) -> Result<Block> {
        match self {
            Feed::Source(s) => Block::read(&mut **s, fmt, n),
            Feed::Memory(b) => Ok(b.take(n)),
        }
    }
}

impl Pipeline {
    pub fn new() -> Self {
        Self::default()
    }

    /// Add a step, the tool it is (which names it in a chain's errors),
    /// and the history line it writes.
    pub fn push(&mut self, name: impl Into<String>, step: Step, stamp: impl Into<String>) -> &mut Self {
        self.steps.push((step, stamp.into()));
        self.names.push(name.into());
        self
    }

    /// Say which step a refusal comes from (`gb chain` does; a single
    /// tool's errors already carry its name).
    pub fn name_steps(&mut self) -> &mut Self {
        self.named = true;
        self
    }

    pub fn len(&self) -> usize {
        self.steps.len()
    }

    pub fn is_empty(&self) -> bool {
        self.steps.is_empty()
    }

    /// Start every step on the header its predecessor makes, so that all
    /// refusals come before any output: the input of each step, and the
    /// output's header and format.
    fn start(&mut self, meta: &Meta, fmt: Format) -> Result<(Vec<Stage>, Meta, Format)> {
        let (mut m, mut f) = (meta.clone(), fmt);
        let mut stages = Vec::with_capacity(self.steps.len());
        let named = self.named;
        for ((step, stamp), name) in self.steps.iter_mut().zip(&self.names) {
            let (om, of) = step.start(&m, f).map_err(|e| if named { Error::new(format!("{name}: {e}")) } else { e })?;
            stages.push(Stage { counts: m.counts(), fmt: f });
            m = om;
            m.history.push(stamp.clone());
            f = of;
        }
        Ok((stages, m, f))
    }

    /// The output header and format this pipeline makes from `meta` in
    /// `fmt`, without running it.
    pub fn header(&mut self, meta: &Meta, fmt: Format) -> Result<(Meta, Format)> {
        self.start(meta, fmt).map(|(_, m, f)| (m, f))
    }

    /// Run the steps over the samples of `src` (described by `meta` and
    /// `fmt`) into `sink`.
    pub fn run(&mut self, meta: &Meta, fmt: Format, src: &mut dyn Source, sink: &mut dyn Sink) -> Result<()> {
        let (stages, out_meta, out_fmt) = self.start(meta, fmt)?;
        sink.start(&out_meta, out_fmt)?;
        let mut feed = Feed::Source(src);
        if self.steps.is_empty() {
            let n = meta.counts().iter().product();
            return sink.write(&feed.next(fmt, n)?.encode(fmt));
        }
        let mut i = 0;
        while i < self.steps.len() {
            // the run of trace steps from i, up to a whole step or the end
            let end = (i..self.steps.len()).find(|&j| matches!(self.steps[j].0, Step::Whole(_))).unwrap_or(self.steps.len());
            let mut collected = (end < self.steps.len()).then(|| Block::empty(stages[end].fmt));
            if end > i {
                let n1 = stages[i].counts.first().copied().unwrap_or(1).max(1);
                let ntr = stages[i].traces();
                let per = (BLOCK_BYTES / (n1 * stages[i].fmt.esize())).clamp(1, ntr.max(1));
                let mut seen = vec![0usize; end - i];
                let mut done = 0;
                while done < ntr {
                    let k = per.min(ntr - done);
                    let mut b = feed.next(stages[i].fmt, k * n1)?;
                    for (j, s) in (i..end).enumerate() {
                        let Step::Trace(step) = &self.steps[s].0 else { unreachable!("a run of trace steps") };
                        let n = b.len() / stages[s].counts.first().copied().unwrap_or(1).max(1);
                        b = step.block(seen[j], b)?;
                        seen[j] += n;
                    }
                    match &mut collected {
                        Some(c) => c.append(b)?,
                        None => sink.write(&b.encode(out_fmt))?,
                    }
                    done += k;
                }
            }
            if end == self.steps.len() {
                return Ok(());
            }
            // the whole step: all of its input in memory, then its result
            // feeds whatever follows
            let st = &stages[end];
            let bytes: usize = st.counts.iter().product::<usize>() * st.fmt.esize();
            let budget = mem::default_budget() as usize;
            if bytes > budget {
                bail!(
                    "step {} needs the whole cube in memory ({} MB, past the {} MB budget); split the chain there",
                    end + 1,
                    bytes >> 20,
                    budget >> 20
                );
            }
            let whole = match collected {
                Some(c) if end > i => c,
                _ => feed.next(st.fmt, st.counts.iter().product())?,
            };
            let Step::Whole(step) = &self.steps[end].0 else { unreachable!("found as a whole step") };
            let result = step.run(whole)?;
            if end + 1 == self.steps.len() {
                return sink.write(&result.encode(out_fmt));
            }
            feed = Feed::Memory(result);
            i = end + 1;
        }
        Ok(())
    }
}

/// Run `pipeline` over an opened input into `out` (an output file, as a
/// `gb` tool does, or any other sink).
pub fn run_files(pipeline: &mut Pipeline, inp: &mut Input, out: &mut dyn Sink) -> Result<()> {
    let (meta, fmt) = (inp.header.meta(), inp.header.format);
    pipeline.run(&meta, fmt, inp, out)
}
