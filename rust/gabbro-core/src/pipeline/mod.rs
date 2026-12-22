// a chain of tools run in one pass: each step's header rule, then the data
// a block of whole traces at a time through every step that works on
// traces, materializing only where a step needs the whole cube.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

//! A [`Pipeline`] is what a shell pipe of `gb` tools does, in one process:
//! `gb bandpass | gb window | gb fft1` becomes three steps over one source
//! and one sink. Each step gives its output the type the tool would write
//! (fft1 of float64 gives complex128), so a pipeline writes the same
//! samples as the chain of tools it replaces.
//!
//! Steps that work on whole traces ([`TraceRun`]: bandpass, fft1, window,
//! smooth along axis 1) are fused: a block of traces is read once, passed
//! through each of them, and written, so no intermediate ever exists
//! whole. A step that needs the whole cube ([`WholeRun`]: transp, smooth
//! along a slow axis) is a barrier: what comes before it is collected in
//! memory (within the memory budget), and streaming resumes after it.

pub mod side;
pub mod steps;



use crate::io::dtype::Dtype;
pub use crate::io::{Block, Sink, Source};
use crate::meta::Meta;
use crate::{bail, mem, Error, Result};

/// A step as the user asked for it: a tool and its options, not yet
/// fitted to an input. Starting it on a header checks that input (every
/// refusal happens here, before any output exists) and gives the output's
/// header and format and the running step, built for that input.
pub trait StepSpec: Send + Sync {
    fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started>;

    /// [`start`](StepSpec::start) in a pipeline whose steps may hold
    /// `budget` bytes (`--mem`): a step whose working memory its options
    /// set (bandpass --pad) refuses here what does not fit, before any
    /// output exists; every other step starts as `start` does.
    fn start_within(&self, m: &Meta, dtype: Dtype, budget: u64) -> Result<Started> {
        let _ = budget;
        self.start(m, dtype)
    }
}

/// A step as the user asked for it.
pub type Step = Box<dyn StepSpec>;

/// A started step: the header it makes, and how it runs.
pub struct Started {
    pub meta: Meta,
    pub dtype: Dtype,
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
            Block::C64(v) => Block::C64(op.gather(v, 1)),
            Block::Raw { esize, bytes } => Block::Raw { esize: *esize, bytes: op.gather(bytes, *esize) },
        }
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

/// A sink that keeps everything in memory.
#[derive(Debug, Default)]
pub struct Collect {
    pub meta: Meta,
    pub dtype: Option<Dtype>,
    pub bytes: Vec<u8>,
}

impl Sink for Collect {
    fn start(&mut self, m: &Meta, dtype: Dtype) -> Result<()> {
        self.meta = m.clone();
        self.dtype = Some(dtype);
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
    dtype: Dtype,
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
        self.n1() * self.dtype.size()
    }

    /// Bytes of the whole cube.
    fn bytes(&self) -> usize {
        self.counts.iter().product::<usize>() * self.dtype.size()
    }

    fn samples(&self) -> usize {
        self.counts.iter().product()
    }
}

/// A pipeline started on one input: every step fitted to the header its
/// predecessor makes, each refusal already made, and the memory checked.
/// It knows the output's header and format before it runs, so a caller
/// makes the writer from [`Plan::meta`] and [`Plan::dtype`] and then
/// runs the same plan (each step is started once).
pub struct Plan {
    input: Stage,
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
    fn next(&mut self, dtype: Dtype, n: usize) -> Result<Block> {
        match self {
            Feed::Source(s) => Block::read(&mut **s, dtype, n),
            // all of a whole step's result at once (the next whole step's
            // input): handed over, not copied, so it is not held twice
            Feed::Memory(b, at) if *at == 0 && n == b.len() => {
                *at = n;
                Ok(std::mem::replace(b, Block::empty(dtype)))
            }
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

    /// The bytes the steps that need the whole cube may hold at once, and
    /// a step's own working memory (default: the node's memory budget,
    /// `mem::default_budget`).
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

    /// The first step's name: the one that reads the input.
    pub fn first_name(&self) -> Option<&str> {
        self.entries.first().map(|e| e.name.as_str())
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
    pub fn plan(&self, meta: &Meta, dtype: Dtype) -> Result<Plan> {
        let blame = |e: Error, name: &str| if self.named { e.from_step(name) } else { e };
        let budget = self.budget.unwrap_or_else(mem::default_budget);
        let (mut m, mut f) = (meta.clone(), dtype);
        let mut steps = Vec::with_capacity(self.entries.len());
        for e in &self.entries {
            let started = e.spec.start_within(&m, f, budget).map_err(|err| blame(err, &e.name))?;
            steps.push((started.run, Stage { counts: m.counts(), dtype: f }));
            m = started.meta;
            m.history.push(e.stamp.clone());
            f = started.dtype;
        }
        let input = Stage { counts: meta.counts(), dtype };
        let plan = Plan { input, steps, out: Stage { counts: m.counts(), dtype: f }, meta: m };

        // a step that needs the whole cube holds its input and its output
        // (or working copy) at once, and while a run of trace steps sits
        // between it and an earlier one, that one's result too
        let budget = budget as usize;
        let mut feeding = 0;
        let mut after_whole = false;
        for ((run, stage), e) in plan.steps.iter().zip(&self.entries) {
            match run {
                Run::Whole(_) => {
                    let need = 2 * stage.bytes() + feeding;
                    if need > budget {
                        let what = format!(
                            "needs the whole cube in memory, about {} GB with its working copy, more than the {} GB budget",
                            mem::gigabytes(need as f64, true),
                            mem::gigabytes(budget as f64, false)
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

    /// Plan and run in one go, for a caller that needs no header before
    /// the sink starts (a sink in memory, say).
    pub fn run(&self, meta: &Meta, dtype: Dtype, src: &mut dyn Source, sink: &mut dyn Sink) -> Result<()> {
        self.plan(meta, dtype)?.run(src, sink)
    }
}

impl Plan {
    /// The output's header.
    pub fn meta(&self) -> &Meta {
        &self.meta
    }

    /// The output's format.
    pub fn dtype(&self) -> Dtype {
        self.out.dtype
    }

    /// Run the steps over the samples of `src` (the input this plan was
    /// made for) into `sink`: each run of trace steps streams a block at a
    /// time, into the sink or into the whole step that ends the run, whose
    /// result then feeds what follows.
    pub fn run(self, src: &mut dyn Source, sink: &mut dyn Sink) -> Result<()> {
        let Plan { input, steps, out, meta: out_meta } = self;
        sink.start(&out_meta, out.dtype)?;
        let mut feed = Feed::Source(src);
        let mut steps = steps.into_iter().peekable();
        if steps.peek().is_none() {
            return sink.write_block(feed.next(input.dtype, input.samples())?);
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
            let mut collected = whole.as_ref().map(|(_, s)| Block::empty(s.dtype));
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
                    let mut b = feed.next(first.dtype, k * n1)?;
                    for ((step, stage), seen) in traces.iter().zip(seen.iter_mut()) {
                        // an empty axis 1 still has its traces, of no samples
                        let n = b.len().checked_div(stage.n1()).unwrap_or(k);
                        b = step.block(*seen, b)?;
                        *seen += n;
                    }
                    match &mut collected {
                        Some(c) => c.append(b)?,
                        None => sink.write_block(b)?,
                    }
                }
            }
            let Some((step, stage)) = whole else { return Ok(()) };
            // the whole step (its memory checked in start): all of its input,
            // then its result feeds whatever follows
            let input = match collected {
                Some(c) if !traces.is_empty() => c,
                _ => feed.next(stage.dtype, stage.samples())?,
            };
            let result = step.run(input)?;
            if steps.peek().is_none() {
                return sink.write_block(result);
            }
            feed = Feed::Memory(result, 0);
        }
    }
}

/// Run `plan` over the opened input it was made for into `out` (an output
/// file, as a `gb` tool does, or any other sink).
pub fn run_files(plan: Plan, inp: &mut crate::io::Reader, out: &mut dyn Sink) -> Result<()> {
    plan.run(inp, out)?;
    inp.end()
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A step that passes its traces through and counts its starts.
    struct Counted(std::sync::Arc<std::sync::atomic::AtomicUsize>);

    struct Through;

    impl TraceRun for Through {
        fn block(&self, _first: usize, b: Block) -> Result<Block> {
            Ok(b)
        }
    }

    impl StepSpec for Counted {
        fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
            self.0.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            Ok(Started { meta: m.clone(), dtype, run: Run::Trace(Box::new(Through)) })
        }
    }

    #[test]
    fn each_step_starts_once_for_the_header_and_the_run() {
        let starts = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let mut p = Pipeline::new();
        p.push("a", Box::new(Counted(starts.clone())), "# a").push("b", Box::new(Counted(starts.clone())), "# b");
        let meta = Meta::of_shape(&[4, 2]);
        let data: Vec<u8> = (0..8u32).flat_map(|v| (v as f32).to_ne_bytes()).collect();
        let plan = p.plan(&meta, Dtype::F32).unwrap();
        assert_eq!((plan.meta().history.len(), plan.dtype()), (2, Dtype::F32));
        let mut sink = Collect::default();
        plan.run(&mut Bytes::new(&data), &mut sink).unwrap();
        assert_eq!(sink.bytes, data);
        assert_eq!(starts.load(std::sync::atomic::Ordering::SeqCst), 2);
    }

    #[test]
    fn a_whole_result_taken_whole_is_moved_not_copied() {
        let b = Block::F32(vec![1.0, 2.0, 3.0, 4.0]);
        let at = b.bytes().as_ptr();
        let mut feed = Feed::Memory(b, 0);
        let got = feed.next(Dtype::F32, 4).unwrap();
        assert_eq!(got.bytes().as_ptr(), at);
        assert_eq!(got.len(), 4);
    }

    #[test]
    fn a_whole_result_read_in_parts_comes_in_order() {
        let mut feed = Feed::Memory(Block::F32(vec![1.0, 2.0, 3.0, 4.0]), 0);
        let a = feed.next(Dtype::F32, 2).unwrap();
        let b = feed.next(Dtype::F32, 2).unwrap();
        assert_eq!(a.bytes(), Block::F32(vec![1.0, 2.0]).bytes());
        assert_eq!(b.bytes(), Block::F32(vec![3.0, 4.0]).bytes());
    }
}
