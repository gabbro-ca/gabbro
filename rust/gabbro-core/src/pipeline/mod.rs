// a chain of tools run in one pass: each step's header rule, then the data
// a block of whole traces (or whole panels) at a time through the steps,
// materializing only where a step needs the whole cube.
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
//! whole. A step that works on whole slabs of its first k axes
//! ([`SlabRun`]: nmo on a gather, dip on a panel, smooth along axis 2)
//! holds what reaches it until it has whole slabs, and passes on what it
//! makes of them, so it holds a few slabs, never the cube. A step that
//! needs the whole cube ([`WholeRun`]: transp, sort) is a barrier: what
//! comes before it is collected in memory (within the memory budget), and
//! streaming resumes after it.

pub mod side;
pub mod steps;

use std::path::PathBuf;

use crate::io::dtype::Dtype;
use crate::io::one_nan;
pub use crate::io::{Block, Nans, Sink, Source};
use crate::meta::{Meta, Value};
use crate::{Error, Result, bail, mem};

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

    /// Whether the step only moves samples of `input` (copies, permutes,
    /// selects, repeats them, or places them among zeros), so a NaN comes
    /// out with the bits it came in with. A pipeline of such steps keeps
    /// them; any other step makes its output write every NaN as the one
    /// pattern (ADR 0083, amended for issue #707), the safe answer for a
    /// step that does not say.
    fn moves(&self, input: Dtype) -> bool {
        let _ = input;
        false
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
    /// Blocks of whole slabs of the input's first `k` axes (k = 2, a panel
    /// or a gather), so the step holds a few slabs at a time.
    Slab(usize, Box<dyn SlabRun>),
    /// The whole cube at once: a barrier in the stream.
    Whole(Box<dyn WholeRun>),
}

/// A step that works on whole traces: each block it is given is a number
/// of complete traces (axis 1), and it returns complete output traces.
pub trait TraceRun: Send {
    /// `first` is the index, among all the traces this step sees, of the
    /// block's first trace.
    fn block(&self, first: usize, b: Block) -> Result<Block>;

    /// The files it reads as it runs (a side file opened at its start
    /// and read a block at a time), which no output may overwrite.
    fn reads(&self) -> Vec<PathBuf> {
        Vec::new()
    }
}

/// A step that works on whole slabs of its input's first k axes: each
/// block it is given is a number of complete slabs, and it returns their
/// output slabs, the axes past k untouched.
pub trait SlabRun: Send {
    /// `first` is the index, among all the slabs this step sees, of the
    /// block's first slab.
    fn block(&self, first: usize, b: Block) -> Result<Block>;

    /// After the last block: what the step says of all of its data.
    fn finish(&self) -> Result<()> {
        Ok(())
    }

    /// The run failed (here or anywhere else in the pipeline) before its
    /// last block: what the step says of the data it saw, said anyway.
    fn abandon(&self) {}

    /// Bytes it holds past a slab in and its slab out, running `n` slabs
    /// at once (a side file's panel, working copies).
    fn more(&self, n: usize) -> usize {
        let _ = n;
        0
    }

    /// The files it reads as it runs (a side file opened at its start
    /// and read a slab at a time), which no output may overwrite.
    fn reads(&self) -> Vec<PathBuf> {
        Vec::new()
    }
}

/// A step that needs the whole cube at once.
pub trait WholeRun: Send {
    fn run(&self, b: Block) -> Result<Block>;

    /// [`run`](WholeRun::run), and the header keys it could only know once
    /// it had all of its data (dispersion's count of live traces). Each
    /// is one the step's header gave the value [`PENDING`]; the output's
    /// header, which is not started until they are known, takes them
    /// where that key still holds it, so a step after this one that set
    /// the key again or dropped it keeps what it did.
    fn run_keyed(&self, b: Block) -> Result<(Block, Vec<(String, Value)>)> {
        Ok((self.run(b)?, Vec::new()))
    }
}

/// The value a step's header gives a key its whole run learns from the
/// data ([`WholeRun::run_keyed`]), until it does.
pub const PENDING: &str = "pending";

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
            Block::Raw { esize, bytes } => Block::Raw {
                esize: *esize,
                bytes: op.gather(bytes, *esize),
            },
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

/// A sink that keeps everything in memory, its NaNs written as a
/// [`Writer`](crate::io::Writer) writes them.
#[derive(Debug, Default)]
pub struct Collect {
    pub meta: Meta,
    pub dtype: Option<Dtype>,
    pub bytes: Vec<u8>,
    pub nans: Nans,
}

impl Sink for Collect {
    fn nans(&mut self, nans: Nans) {
        self.nans = nans;
    }

    fn start(&mut self, m: &Meta, dtype: Dtype) -> Result<()> {
        self.meta = m.clone();
        self.dtype = Some(dtype);
        Ok(())
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        let at = self.bytes.len();
        self.bytes.extend_from_slice(bytes);
        if let (Some(dtype), Nans::One) = (self.dtype, self.nans) {
            one_nan(dtype, &mut self.bytes[at..]);
        }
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
#[derive(Clone)]
struct Stage {
    counts: Vec<usize>,
    dtype: Dtype,
}

/// The product of `counts`, saturating at usize::MAX.
fn product<'a>(counts: impl Iterator<Item = &'a usize>) -> usize {
    counts.fold(1, |a, &n| a.saturating_mul(n))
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
        self.n1().saturating_mul(self.dtype.size())
    }

    /// Bytes of the whole cube (saturating: a header's counts can claim
    /// more than memory can count, which the budget then refuses).
    fn bytes(&self) -> usize {
        product(self.counts.iter()).saturating_mul(self.dtype.size())
    }

    /// Samples in one slab of the first `k` axes.
    fn slab(&self, k: usize) -> usize {
        product(self.counts.iter().take(k))
    }

    /// How many slabs of the first `k` axes.
    fn slabs(&self, k: usize) -> usize {
        self.counts.iter().skip(k).product()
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
    budget: usize,
    nans: Nans,
}

impl Pipeline {
    pub fn new() -> Self {
        Self::default()
    }

    /// Add a step, the tool it is, and the history line it writes.
    pub fn push(
        &mut self,
        name: impl Into<String>,
        spec: Step,
        stamp: impl Into<String>,
    ) -> &mut Self {
        self.entries.push(Entry {
            spec,
            name: name.into(),
            stamp: stamp.into(),
        });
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
        let mut nans = Nans::Kept;
        for e in &self.entries {
            if !e.spec.moves(f) {
                nans = Nans::One;
            }
            let started = e
                .spec
                .start_within(&m, f, budget)
                .map_err(|err| blame(err, &e.name))?;
            steps.push((
                started.run,
                Stage {
                    counts: m.counts(),
                    dtype: f,
                },
            ));
            m = started.meta;
            m.history.push(e.stamp.clone());
            f = started.dtype;
        }
        let input = Stage {
            counts: meta.counts(),
            dtype,
        };
        let plan = Plan {
            input,
            steps,
            out: Stage {
                counts: m.counts(),
                dtype: f,
            },
            meta: m,
            budget: 0,
            nans,
        };

        // a step that needs the whole cube holds its input and its output
        // (or working copy) at once, and while a run of trace steps sits
        // between it and an earlier one, that one's result too; a slab
        // step holds a slab in and its slab out at the least, and a trace
        // step a trace in and its trace out
        let budget = budget as usize;
        let mut feeding = 0;
        let mut after_whole = false;
        let outs: Vec<&Stage> = plan
            .steps
            .iter()
            .skip(1)
            .map(|(_, s)| s)
            .chain([&plan.out])
            .collect();
        for (((run, stage), e), after) in plan.steps.iter().zip(&self.entries).zip(outs) {
            let held = match run {
                Run::Whole(_) => Some((
                    stage.bytes().saturating_mul(2).saturating_add(feeding),
                    "the whole cube",
                    "its working copy",
                )),
                Run::Slab(k, run) => {
                    let slab = slab_bytes(stage, after, *k).saturating_add(run.more(1));
                    Some((
                        slab,
                        if *k == 2 {
                            "a whole panel"
                        } else {
                            "a whole slab of its first axes"
                        },
                        "its output",
                    ))
                }
                Run::Trace(_) => Some((slab_bytes(stage, after, 1), "a whole trace", "its output")),
            };
            if let Some((need, what, with)) = held
                && need > budget
            {
                let what = format!(
                    "needs {what} in memory, about {} GB with {with}, more than the {} GB budget",
                    mem::gigabytes(need as f64, true),
                    mem::gigabytes(budget as f64, false)
                );
                return Err(if self.named {
                    Error::new(format!(
                        "{what}; raise it with --mem, or split the chain here"
                    ))
                    .from_step(&e.name)
                } else {
                    Error::new(format!("{what}; raise it with --mem (gigabytes)"))
                });
            }
            match run {
                Run::Whole(_) => (feeding, after_whole) = (0, true),
                _ if after_whole => (feeding, after_whole) = (stage.bytes(), false),
                _ => {}
            }
        }
        let plan = Plan { budget, ..plan };
        Ok(plan)
    }

    /// Plan and run in one go, for a caller that needs no header before
    /// the sink starts (a sink in memory, say).
    pub fn run(
        &self,
        meta: &Meta,
        dtype: Dtype,
        src: &mut dyn Source,
        sink: &mut dyn Sink,
    ) -> Result<()> {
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

    /// The files the steps read as the run goes (pwd's --dip, read a
    /// panel at a time, and matchfilter's --green, a block of traces at
    /// a time), which an output must not overwrite, as the input's own
    /// files.
    pub fn reads(&self) -> Vec<PathBuf> {
        self.steps
            .iter()
            .flat_map(|(run, _)| match run {
                Run::Trace(r) => r.reads(),
                Run::Slab(_, r) => r.reads(),
                Run::Whole(_) => Vec::new(),
            })
            .collect()
    }

    /// Run the steps over the samples of `src` (the input this plan was
    /// made for) into `sink`: the input is read a block of whole traces at
    /// a time and pushed through the steps, each passing what it makes to
    /// the next, a whole step once it has all of its input.
    pub fn run(self, src: &mut dyn Source, sink: &mut dyn Sink) -> Result<()> {
        let Plan {
            input,
            steps,
            out,
            meta: out_meta,
            budget,
            nans,
        } = self;
        sink.nans(nans);
        let dtype = out.dtype;
        // traces per block: sized by the widest trace anywhere (fft1 --n1
        // can make each far wider than it came in), so a block stays near
        // BLOCK_BYTES at every step
        let widest = steps
            .iter()
            .map(|(_, s)| s.trace_bytes())
            .chain([input.trace_bytes(), out.trace_bytes()])
            .max()
            .unwrap_or(1);
        let per = (BLOCK_BYTES / widest.max(1)).max(1);
        // the stages, from the sink back to the first step
        let mut down: Box<dyn Down + '_> = Box::new(ToSink {
            sink,
            start: Some((out_meta, dtype)),
        });
        let mut after = out;
        for (run, stage) in steps.into_iter().rev() {
            down = match run {
                Run::Trace(run) => Box::new(TraceStage {
                    run,
                    n1: stage.n1(),
                    seen: 0,
                    next: down,
                }),
                Run::Slab(k, run) => {
                    let slab = stage.slab(k);
                    // at least one slab a call, as many as fill a block or
                    // keep every thread busy, within the budget (what the
                    // step holds past its slabs counted as if it grew with
                    // them, which only ever runs fewer at once)
                    let bytes = slab_bytes(&stage, &after, k)
                        .saturating_add(run.more(1))
                        .max(1);
                    let fill = (BLOCK_BYTES / bytes).max(rayon::current_num_threads());
                    let group = fill.min(budget / 2 / bytes).clamp(1, stage.slabs(k).max(1));
                    Box::new(SlabStage {
                        run,
                        slab,
                        group,
                        pending: Block::empty(stage.dtype),
                        seen: 0,
                        next: down,
                    })
                }
                Run::Whole(run) => {
                    let chunk = per.max(1) * after.n1();
                    Box::new(WholeStage {
                        run,
                        held: Block::empty(stage.dtype),
                        chunk,
                        next: down,
                    })
                }
            };
            after = stage;
        }
        let (n1, ntr) = (input.n1(), input.traces());
        let per = per.clamp(1, ntr.max(1));
        let mut feed = || -> Result<()> {
            for done in (0..ntr).step_by(per) {
                down.push(Block::read(src, input.dtype, per.min(ntr - done) * n1)?)?;
            }
            down.finish()
        };
        let done = feed();
        if done.is_err() {
            // what the steps saw before the failure is still said
            down.abandon();
        }
        done
    }
}

/// Bytes of a slab of the first `k` axes into a step and of its slab out.
fn slab_bytes(stage: &Stage, after: &Stage, k: usize) -> usize {
    stage
        .slab(k)
        .saturating_mul(stage.dtype.size())
        .saturating_add(after.slab(k).saturating_mul(after.dtype.size()))
}

/// Where a running step's output goes: the next step, or the sink.
trait Down {
    fn push(&mut self, b: Block) -> Result<()>;

    /// The input has all been pushed.
    fn finish(&mut self) -> Result<()>;

    /// The run failed: every slab step says what it saw.
    fn abandon(&mut self);

    /// Header keys a whole step knows only once it has run, on their way
    /// to the output's header.
    fn late(&mut self, keys: Vec<(String, Value)>) -> Result<()>;

    /// Whether it takes a whole step's result in one piece (it holds all
    /// of it anyway) rather than block by block.
    fn takes_whole(&self) -> bool {
        false
    }
}

/// The sink, started with the output's header at its first block (or at
/// the end, for an output of none), so the keys a whole step learns from
/// its data are in it.
struct ToSink<'s> {
    sink: &'s mut dyn Sink,
    start: Option<(Meta, Dtype)>,
}

impl ToSink<'_> {
    fn started(&mut self) -> Result<()> {
        if let Some((m, dtype)) = self.start.take() {
            self.sink.start(&m, dtype)?;
        }
        Ok(())
    }
}

impl Down for ToSink<'_> {
    fn push(&mut self, b: Block) -> Result<()> {
        self.started()?;
        self.sink.write_block(b)
    }

    fn finish(&mut self) -> Result<()> {
        self.started()
    }

    fn abandon(&mut self) {}

    fn late(&mut self, keys: Vec<(String, Value)>) -> Result<()> {
        let Some((m, _)) = &mut self.start else {
            bail!("a header key came after the output was started")
        };
        for (key, val) in keys {
            if m.get(&key) == Some(&Value::Str(PENDING.into())) {
                m.set(&key, val)?;
            }
        }
        Ok(())
    }

    fn takes_whole(&self) -> bool {
        true
    }
}

/// A trace step: each block it is pushed is whole traces of `n1`.
struct TraceStage<'s> {
    run: Box<dyn TraceRun>,
    n1: usize,
    seen: usize,
    next: Box<dyn Down + 's>,
}

impl Down for TraceStage<'_> {
    fn push(&mut self, b: Block) -> Result<()> {
        // traces of no samples are only ever empty blocks
        let n = b.len().checked_div(self.n1).unwrap_or(0);
        let out = self.run.block(self.seen, b)?;
        self.seen += n;
        self.next.push(out)
    }

    fn finish(&mut self) -> Result<()> {
        self.next.finish()
    }

    fn abandon(&mut self) {
        self.next.abandon()
    }

    fn late(&mut self, keys: Vec<(String, Value)>) -> Result<()> {
        self.next.late(keys)
    }
}

/// A slab step: what it is pushed is held until there are `group` whole
/// slabs of `slab` samples, and then every whole slab held is run.
struct SlabStage<'s> {
    run: Box<dyn SlabRun>,
    slab: usize,
    group: usize,
    pending: Block,
    seen: usize,
    next: Box<dyn Down + 's>,
}

impl SlabStage<'_> {
    /// Run the first `n` slabs held.
    fn run_slabs(&mut self, n: usize) -> Result<()> {
        let rest = self.pending.split_off(n * self.slab);
        let these = std::mem::replace(&mut self.pending, rest);
        let out = self.run.block(self.seen, these)?;
        self.seen += n;
        self.next.push(out)
    }
}

impl Down for SlabStage<'_> {
    fn push(&mut self, b: Block) -> Result<()> {
        self.pending.extend(b)?;
        let whole = self.pending.len().checked_div(self.slab).unwrap_or(0);
        if whole >= self.group {
            self.run_slabs(whole)?;
        }
        Ok(())
    }

    fn finish(&mut self) -> Result<()> {
        let whole = self.pending.len().checked_div(self.slab).unwrap_or(0);
        if whole > 0 {
            self.run_slabs(whole)?;
        }
        if !self.pending.is_empty() {
            bail!("the input ended inside a slab");
        }
        self.run.finish()?;
        self.next.finish()
    }

    fn abandon(&mut self) {
        self.run.abandon();
        self.next.abandon()
    }

    fn late(&mut self, keys: Vec<(String, Value)>) -> Result<()> {
        self.next.late(keys)
    }
}

/// A whole step: everything it is pushed is held, run at the end, and the
/// result passed on in blocks of `chunk` samples (whole output traces),
/// or in one piece to a step that holds it all anyway.
struct WholeStage<'s> {
    run: Box<dyn WholeRun>,
    held: Block,
    chunk: usize,
    next: Box<dyn Down + 's>,
}

impl Down for WholeStage<'_> {
    fn push(&mut self, b: Block) -> Result<()> {
        self.held.extend(b)
    }

    fn finish(&mut self) -> Result<()> {
        let held = std::mem::replace(&mut self.held, Block::F32(Vec::new()));
        let (result, keys) = self.run.run_keyed(held)?;
        self.next.late(keys)?;
        if self.next.takes_whole() || result.len() <= self.chunk || self.chunk == 0 {
            self.next.push(result)?;
        } else {
            // a copied piece at a time, so the result and one piece are
            // all that is held
            for at in (0..result.len()).step_by(self.chunk) {
                self.next
                    .push(result.slice(at, self.chunk.min(result.len() - at)))?;
            }
            drop(result);
        }
        self.next.finish()
    }

    fn abandon(&mut self) {
        self.next.abandon()
    }

    fn late(&mut self, keys: Vec<(String, Value)>) -> Result<()> {
        self.next.late(keys)
    }

    fn takes_whole(&self) -> bool {
        true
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
            Ok(Started {
                meta: m.clone(),
                dtype,
                run: Run::Trace(Box::new(Through)),
            })
        }
    }

    #[test]
    fn each_step_starts_once_for_the_header_and_the_run() {
        let starts = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let mut p = Pipeline::new();
        p.push("a", Box::new(Counted(starts.clone())), "# a").push(
            "b",
            Box::new(Counted(starts.clone())),
            "# b",
        );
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
    fn a_nan_keeps_its_bits_only_through_steps_that_say_they_move_samples() {
        let bits = [0xFFC0_0001u32, 0x7F80_0001, 0x3F80_0000, 0x7FC0_0000];
        let data: Vec<u8> = bits.iter().flat_map(|b| b.to_ne_bytes()).collect();
        let meta = Meta::of_shape(&[4]);
        let run = |p: &Pipeline| {
            let mut sink = Collect::default();
            p.run(&meta, Dtype::F32, &mut Bytes::new(&data), &mut sink)
                .unwrap();
            sink.bytes
        };
        let mut p = Pipeline::new();
        p.push("cp", crate::pipeline::steps::cp(), "# cp");
        assert_eq!(run(&p), data);
        // a step that does not say it only moves samples (this one passes
        // them through, but does not say so) makes the one NaN
        let starts = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
        p.push("counted", Box::new(Counted(starts)), "# counted");
        let one: Vec<u8> = [0x7FC0_0000u32, 0x7FC0_0000, 0x3F80_0000, 0x7FC0_0000]
            .iter()
            .flat_map(|b| b.to_ne_bytes())
            .collect();
        assert_eq!(run(&p), one);
    }

    /// A whole step that passes its input on as it is.
    struct Held;

    impl WholeRun for Held {
        fn run(&self, b: Block) -> Result<Block> {
            Ok(b)
        }
    }

    /// A slab step that tags each slab with its index, and records the
    /// size of every block it is given.
    struct Tag(usize, std::sync::Arc<std::sync::Mutex<Vec<usize>>>);

    impl SlabRun for Tag {
        fn block(&self, first: usize, b: Block) -> Result<Block> {
            self.1.lock().unwrap().push(b.len() / self.0);
            let Block::F32(mut v) = b else {
                bail!("not float")
            };
            for (k, s) in v.chunks_mut(self.0).enumerate() {
                s.iter_mut().for_each(|x| *x += 1000.0 * (first + k) as f32);
            }
            Ok(Block::F32(v))
        }
    }

    struct Spec(fn(&Meta) -> Run);

    impl StepSpec for Spec {
        fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
            Ok(Started {
                meta: m.clone(),
                dtype,
                run: (self.0)(m),
            })
        }
    }

    fn run(p: &Pipeline, shape: &[usize]) -> Vec<f32> {
        let meta = Meta::of_shape(shape);
        let n: usize = shape.iter().product();
        let data: Vec<u8> = (0..n).flat_map(|v| (v as f32).to_ne_bytes()).collect();
        let mut sink = Collect::default();
        p.run(&meta, Dtype::F32, &mut Bytes::new(&data), &mut sink)
            .unwrap();
        bytemuck::pod_collect_to_vec(&sink.bytes)
    }

    #[test]
    fn a_slab_step_sees_whole_slabs_in_order_whatever_the_blocks() {
        // panels of 3 traces of 5, more panels than a block holds
        let shape = [5, 3, 200_000];
        let sizes = std::sync::Arc::new(std::sync::Mutex::new(Vec::new()));
        let s2 = sizes.clone();
        let mut p = Pipeline::new();
        p.push("t", Box::new(Spec(|_| Run::Trace(Box::new(Through)))), "#");
        let tag: Box<dyn StepSpec> = Box::new(TagSpec(s2));
        p.push("s", tag, "#")
            .push("w", Box::new(Spec(|_| Run::Whole(Box::new(Held)))), "#");
        let got = run(&p, &shape);
        assert_eq!(got.len(), 15 * 200_000);
        for (i, x) in got.iter().enumerate() {
            assert_eq!(*x, i as f32 + 1000.0 * (i / 15) as f32, "sample {i}");
        }
        let sizes = sizes.lock().unwrap();
        assert!(
            sizes.len() > 1 && sizes.iter().sum::<usize>() == 200_000,
            "{sizes:?}"
        );
    }

    struct TagSpec(std::sync::Arc<std::sync::Mutex<Vec<usize>>>);

    impl StepSpec for TagSpec {
        fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
            Ok(Started {
                meta: m.clone(),
                dtype,
                run: Run::Slab(2, Box::new(Tag(15, self.0.clone()))),
            })
        }
    }

    #[test]
    fn a_whole_result_flows_on_through_trace_and_whole_steps() {
        let mut p = Pipeline::new();
        p.push("w", Box::new(Spec(|_| Run::Whole(Box::new(Held)))), "#")
            .push("t", Box::new(Spec(|_| Run::Trace(Box::new(Through)))), "#")
            .push("w2", Box::new(Spec(|_| Run::Whole(Box::new(Held)))), "#")
            .push("t2", Box::new(Spec(|_| Run::Trace(Box::new(Through)))), "#");
        let shape = [300, 20_000];
        let got = run(&p, &shape);
        assert!(got.iter().enumerate().all(|(i, &x)| x == i as f32));
    }

    /// A whole step that passes its input on and then knows its count.
    struct Counts;

    impl WholeRun for Counts {
        fn run(&self, b: Block) -> Result<Block> {
            Ok(b)
        }

        fn run_keyed(&self, b: Block) -> Result<(Block, Vec<(String, Value)>)> {
            Ok((b, vec![("seen".into(), Value::Int(7))]))
        }
    }

    /// A step that sets the key `seen` to `v` (None drops every key).
    struct Sets(Option<i64>);

    impl StepSpec for Sets {
        fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
            let mut meta = m.clone();
            match self.0 {
                Some(v) => meta.set("seen", v)?,
                None => meta.keys.clear(),
            }
            Ok(Started {
                meta,
                dtype,
                run: Run::Trace(Box::new(Through)),
            })
        }
    }

    struct Pends;

    impl StepSpec for Pends {
        fn start(&self, m: &Meta, dtype: Dtype) -> Result<Started> {
            let mut meta = m.clone();
            meta.set("seen", PENDING)?;
            Ok(Started {
                meta,
                dtype,
                run: Run::Whole(Box::new(Counts)),
            })
        }
    }

    #[test]
    fn a_key_a_whole_step_learns_from_its_data_reaches_the_header() {
        // through the steps after it, and for an output of none too; a step
        // after it that sets the key again or drops it keeps what it did
        for (after, shape, want) in [
            (
                Spec(|_| Run::Trace(Box::new(Through))),
                [300, 4],
                Some(Value::Int(7)),
            ),
            (
                Spec(|_| Run::Trace(Box::new(Through))),
                [300, 0],
                Some(Value::Int(7)),
            ),
        ] {
            let mut p = Pipeline::new();
            p.push("t", Box::new(Spec(|_| Run::Trace(Box::new(Through)))), "#")
                .push("w", Box::new(Pends), "#")
                .push("t2", Box::new(after), "#");
            let meta = Meta::of_shape(&shape);
            let data: Vec<u8> = (0..shape[0] * shape[1])
                .flat_map(|v| (v as f32).to_ne_bytes())
                .collect();
            let mut sink = Collect::default();
            p.run(&meta, Dtype::F32, &mut Bytes::new(&data), &mut sink)
                .unwrap();
            assert_eq!(sink.meta.get("seen"), want.as_ref(), "{shape:?}");
            assert_eq!(sink.bytes, data);
        }
        for (after, want) in [(Sets(Some(99)), Some(Value::Int(99))), (Sets(None), None)] {
            let mut p = Pipeline::new();
            p.push("w", Box::new(Pends), "#")
                .push("s", Box::new(after), "#");
            let mut sink = Collect::default();
            p.run(
                &Meta::of_shape(&[2, 2]),
                Dtype::F32,
                &mut Bytes::new(&[0u8; 16]),
                &mut sink,
            )
            .unwrap();
            assert_eq!(sink.meta.get("seen"), want.as_ref());
        }
    }

    #[test]
    fn a_slab_past_the_budget_is_refused_before_any_output() {
        let mut p = Pipeline::new();
        p.push("s", Box::new(TagSpec(Default::default())), "#")
            .budget(100);
        let e = p
            .plan(&Meta::of_shape(&[5, 3, 4]), Dtype::F32)
            .err()
            .unwrap()
            .to_string();
        assert!(e.contains("needs a whole panel in memory"), "{e}");
    }
}
