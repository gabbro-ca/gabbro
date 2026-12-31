// gb zerocross: every zero crossing of every pair's cross-spectrum, matched to
// every zero of the kernel.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/zerocross/main.c.
// Algorithm:  after Girard (2026), Kilauea_ambient DELIVERABLES/src
//             Mbessel_disp.c, a maintainer's program; the zero
//             crossings matched to the kernel's zeros after Ekstrom,
//             Abers and Webb (2009), Geophysical Research Letters
//             36(18):L18301, doi:10.1029/2009GL039131; the kernels
//             after Aki (1957), Bull. Earthq. Res. Inst. 35:415-456.

use std::io::IsTerminal;
use std::path::{Path, PathBuf};
use std::time::Instant;

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::io::{Block, Reader, Sink, Source};
use gabbro_core::kernels::quantile::Notes;
use gabbro_core::kernels::zerocross::{self, Fold, Kernel, Master, Scan, Sides, Zerocross};
use gabbro_core::pipeline::{Step, steps};
use gabbro_core::token;
use gabbro_core::{Dtype, Meta, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Every zero crossing of every pair's cross-spectrum, matched to every zero of the kernel
#[derive(clap::Parser)]
#[command(
    name = "zerocross",
    allow_negative_numbers = true,
    long_about = "The zero-crossing candidates of the 2023 Kilauea chain (docs/specs/crossing-heatmap-v1.md sect. \
                  9), ported from the maintainer's own unpublished program for that chain, for pickheatmap. The \
                  input is what xcorr writes: lag on axis 1, receivers on axis 2, masters on axis 3 (every station \
                  a master), blocks on axis 4, --block by name (default ZZ, or the only block) or by index; --recs \
                  is the station coordinates (n1 = 2, x and y in metres). Every pair between --dmin and --dmax \
                  metres is taken in the program's order, master i3 and the receivers i2 below it. Its trace is \
                  folded about zero lag (--fold=even, or odd, or none), its causal part padded to --pad and \
                  transformed, and every sign change of the real part (the imaginary part for --kernel=j1) between \
                  --fmin and --fmax is interpolated to a crossing. A crossing whose narrowband ratio falls below \
                  --smin is dropped; the ratio is the program's, the envelope's peak between r/5000 and r/200 s \
                  over the rms of the earlier samples (spec D13). Each crossing kept at frequency f gives the \
                  velocity 2 pi f r / z on every branch, z the branch's zero of the kernel: j0 for ZZ, dj1 (J0 - \
                  J2) for RR and TT, j1 for ZR and RZ, which a named block decides. Every crossing is matched to \
                  every zero, so the sign of the kernel never enters, and no branch is chosen here: pickheatmap \
                  chooses it. The output is the dots: complex, frequency in Hz as the real part and velocity in m/s \
                  as the imaginary part, the crossings of each branch on axis 1 (--ncross of them at most), the \
                  branches on axis 2 (--nbranch), the pairs on axis 3, zero where there is none, the kernel \
                  recorded as kernel=. --curvesout writes the diagonal-offset curves, the crossing b + k on branch \
                  b for each offset k from --kmin to --kmax, kept while the frequency rises, no velocity is below \
                  --vmin, the first is at least --v0min, and no slope exceeds --slopemax (zero, the default, admits \
                  none that rise); --maskout marks the dots those rules dropped; --pairout is the pair table \
                  (master, receiver, their x and y), the layout raytomo and pickheatmap read; --gvelout is each \
                  kept crossing's group velocity, r over the time of the ratio's envelope peak. --t0mute zeroes \
                  that many samples at zero lag and ramps the next as many back; --t0half halves the zero-lag \
                  sample, which removes a constant offset from the one-sided spectrum of a folded trace. A \
                  trace holding a sample that is not finite gives no dot, its pair kept with zeros, and stderr \
                  counts such traces.\n\n\
                  One master's correlations are held at a time, and its pairs run in parallel; the bytes do not \
                  depend on the thread count. The side outputs are held whole and written once every master is \
                  done, each in the format its name gives. Float or double data: a double volume is read as float, \
                  as dd type=float would narrow it, and one line on stderr says so, since the dots are the \
                  program's binary32 arithmetic (spec D1, D11) and are written as complex float; the outputs are \
                  then those of dd type=float and zerocross, to the byte. --recs is float or double, read in its \
                  own type: the distances are double either way, and --pairout holds the coordinates as float. Run \
                  dd first for anything else. The lag interval d1 is a normal binary32 number, 2^-126 to below \
                  2^128 s. As a step of gb chain it gives the dots alone, from the whole volume at once."
)]
pub struct Args {
    /// station coordinates: float or double, n1 = 2 (x, y in metres), n2 = receivers; must be given; a pair whose
    /// distance r, 2 pi --fmax r or r over d1 passes half the largest float, about 1.7e38, is refused unless --dmax
    /// leaves it out
    #[arg(long, value_name = "FILE")]
    pub recs: Option<PathBuf>,
    /// the block, by its name in xcorr_blocks= or by index; a volume of several blocks, none of them ZZ, needs
    /// --block. A block by index, or read as the only block, takes the kernel of its name in the list; RT, TR, ZT
    /// and TZ are refused, having no diffuse-field kernel [default: ZZ where the list names it, the only block of a
    /// volume of one block, else 0]
    #[arg(long)]
    pub block: Option<String>,
    /// the zeros the crossings are matched to: j0 (ZZ), dj1 (J0 - J2, RR and TT), j1 (ZR and RZ, on the imaginary
    /// part); a named block decides it, and another --kernel is refused there [default: j0]
    #[arg(long, value_parser = PossibleValuesParser::new(Kernel::NAMES).try_map(|s| s.parse::<Kernel>()))]
    pub kernel: Option<Kernel>,
    /// the fold about zero lag: half the sum of the two sides (even), half their difference (odd), or the causal
    /// side alone (none); stderr says when the fold does not match the kernel [default: the kernel's parity, odd for
    /// j1]
    #[arg(long, value_parser = PossibleValuesParser::new(Fold::NAMES).try_map(|s| s.parse::<Fold>()))]
    pub fold: Option<Fold>,
    /// the lowest crossing frequency, Hz [default: 0.05]
    #[arg(long)]
    pub fmin: Option<f64>,
    /// the highest crossing frequency, Hz; below the Nyquist frequency [default: 2]
    #[arg(long)]
    pub fmax: Option<f64>,
    /// the shortest pair, metres; pairs at zero separation are dropped and counted [default: 0]
    #[arg(long)]
    pub dmin: Option<f64>,
    /// the longest pair, metres [default: no limit]
    #[arg(long)]
    pub dmax: Option<f64>,
    /// the transform length, rounded up to a power of 2, from 2 to 2^26 [default: four times n1, rounded up to a
    /// power of 2]
    #[arg(long)]
    pub pad: Option<i32>,
    /// the crossings kept per branch, at most 256 [default: 58]
    #[arg(long)]
    pub ncross: Option<i32>,
    /// the branches, the kernel's first zeros, at most 256 [default: 40]
    #[arg(long)]
    pub nbranch: Option<i32>,
    /// a crossing whose narrowband ratio is below this is dropped; zero keeps every crossing [default: 2]
    #[arg(long)]
    pub smin: Option<f64>,
    /// a dot slower than this is not kept, m/s; zero keeps every dot [default: 0]
    #[arg(long)]
    pub vmin: Option<f64>,
    /// the first point of a curve is at least this, m/s; zero leaves it free [default: 0]
    #[arg(long)]
    pub v0min: Option<f64>,
    /// the largest dc/df a curve's step may have, m/s per Hz; zero, the default, admits no rise [default: 0]
    #[arg(long)]
    pub slopemax: Option<f64>,
    /// the first diagonal offset of --curvesout [default: 0]
    #[arg(long)]
    pub kmin: Option<i32>,
    /// the last diagonal offset of --curvesout [default: 0]
    #[arg(long)]
    pub kmax: Option<i32>,
    /// samples zeroed at zero lag, then ramped back by a half cosine over as many [default: 0]
    #[arg(long)]
    pub t0mute: Option<i32>,
    /// halve the zero-lag sample before the transform, which removes the constant offset x(0)/2 from the folded
    /// trace's spectrum; the ratio sees the trace unhalved
    #[arg(long)]
    pub t0half: bool,
    /// where to write the diagonal-offset curves: complex (f, c), n1 = nbranch, n2 = offsets (o2 = kmin), n3 =
    /// pairs, the points packed from the first
    #[arg(long, value_name = "FILE")]
    pub curvesout: Option<PathBuf>,
    /// where to write 1 for each dot a curve's rules dropped, 0 elsewhere: float, --curvesout's layout
    #[arg(long, value_name = "FILE")]
    pub maskout: Option<PathBuf>,
    /// where to write the pair geometry: float, n1 = 6 (master, receiver, master x, y, receiver x, y), n2 = pairs
    #[arg(long, value_name = "FILE")]
    pub pairout: Option<PathBuf>,
    /// where to write each kept crossing's group velocity: complex (f in Hz, U in m/s), n1 = ncross, n2 = pairs, r
    /// over the time of the ratio's envelope peak
    #[arg(long, value_name = "FILE")]
    pub gvelout: Option<PathBuf>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn options(&self) -> Zerocross {
        let d = Zerocross::default();
        Zerocross {
            block: self.block.clone(),
            kernel: self.kernel,
            fold: self.fold,
            fmin: self.fmin.unwrap_or(d.fmin),
            fmax: self.fmax.unwrap_or(d.fmax),
            dmin: self.dmin.unwrap_or(d.dmin),
            dmax: self.dmax.unwrap_or(d.dmax),
            pad: self.pad,
            ncross: self.ncross.unwrap_or(d.ncross),
            nbranch: self.nbranch.unwrap_or(d.nbranch),
            smin: self.smin.unwrap_or(d.smin),
            vmin: self.vmin.unwrap_or(d.vmin),
            v0min: self.v0min.unwrap_or(d.v0min),
            slopemax: self.slopemax.unwrap_or(d.slopemax),
            kmin: self.kmin.unwrap_or(d.kmin),
            kmax: self.kmax.unwrap_or(d.kmax),
            t0mute: self.t0mute.unwrap_or(d.t0mute),
            t0half: self.t0half,
        }
    }

    /// The side outputs, in the order of C's table.
    fn outs(&self) -> [(&'static str, Option<&Path>); 4] {
        [
            ("curvesout", self.curvesout.as_deref()),
            ("maskout", self.maskout.as_deref()),
            ("pairout", self.pairout.as_deref()),
            ("gvelout", self.gvelout.as_deref()),
        ]
    }
}

/// The masters done: a line each under --verbose (mode 1), one updating
/// line when stderr is a terminal (mode 2), nothing otherwise.
fn progress(mode: u8, done: usize, total: usize, t0: Instant) {
    if mode == 0 {
        return;
    }
    let now = t0.elapsed().as_secs_f64();
    let left = if done > 0 {
        now * (total - done) as f64 / done as f64
    } else {
        0.0
    };
    let (cr, pad) = if mode == 2 {
        ("\r", "      ")
    } else {
        ("", "")
    };
    let nl = if mode == 2 && done < total { "" } else { "\n" };
    eprint!(
        "{cr}zerocross: {done} of {total} masters, {now:.0} s elapsed, about {left:.0} s left{pad}{nl}"
    );
}

/// Past `n` bytes of the input: a seek or a skip where it is RSF, reads
/// of `buf` (whole slabs) otherwise.
fn pass_over(inp: &mut Reader, n: usize, buf: &mut [u8]) -> Result<()> {
    if let Reader::Rsf(r) = inp {
        return r.skip(n);
    }
    for _ in 0..n / buf.len().max(1) {
        inp.read(buf)?;
    }
    Ok(())
}

/// The checks and refusals are C's, in C's order: the files every option
/// names, then the options, then the volume, its block and kernel, then
/// the stations. One master's slab is read at a time (the blocks before
/// the chosen one skipped), its pairs run in parallel, and its dots are
/// written as they are made; the side outputs are held and written whole
/// at the end, before the output is finished.
impl ToolArgs for Args {
    const NAME: &'static str = "zerocross";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn step(&self) -> Result<Step> {
        let step = steps::zerocross(self.options(), self.recs.clone(), Notes::default())?;
        if let Some((key, _)) = self.outs().into_iter().find(|(_, p)| p.is_some()) {
            bail!("--{key} is written by zerocross run alone; as a step it gives the dots only");
        }
        Ok(step)
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let recs = self.recs.as_deref();
        // the files the call names, as C's front end holds them as it parses
        cli::side_clash(
            self.common.out.as_deref().or(self.common.o.as_deref()),
            &[recs],
        )?;
        cli::side_outputs(&self.common, &[recs], &self.outs())?;
        let Some(recs) = recs else {
            bail!("--recs must be given")
        };
        let z = self.options();
        z.check()?;
        let (inputs, output) = self.common.files(1)?;

        // the volume: lag, receiver, master, blocks
        let mut inp = Reader::open(inputs[0].as_deref())?;
        for note in inp.notes() {
            eprintln!("zerocross: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let name = inputs[0]
            .as_ref()
            .map_or_else(|| "stdin".to_string(), |p| p.display().to_string());
        let vol = steps::zerocross_input(&meta, dtype, &name, &z)?;
        if let Some(note) = &vol.note {
            eprintln!("zerocross: {note}");
        }

        // the stations and the pairs, the transform and the zeros
        let (xy, pairs) = steps::zerocross_recs(recs, vol.nrec, vol.d1, &z)?;
        if pairs.same > 0 {
            eprintln!("zerocross: {}", zerocross::same_note(pairs.same));
        }
        let sides = Sides {
            curves: self.curvesout.is_some() || self.maskout.is_some(),
            gvel: self.gvelout.is_some(),
        };
        let scan = Scan::new(&z, vol.kernel, vol.fold, vol.nt, vol.o1, vol.d1, sides)?;
        let npair = pairs.len();

        // the output, before the work, so a bad name costs nothing
        cli::side_clash(output.as_deref(), &[Some(recs)])?;
        let stamp = cli::stamp(Self::NAME, m, &inputs);
        let stamped = |mut meta: Meta| {
            meta.history.push(stamp.clone());
            meta
        };
        let out_meta = stamped(scan.dots_meta(npair));
        let mut files = inp.files();
        files.push(recs.to_path_buf());
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, Dtype::C32, &files)?;
        if let Some(note) = out.note() {
            eprintln!("zerocross: {note}");
        }
        out.start(&out_meta, Dtype::C32)?;
        if dtype == Dtype::F64 {
            eprintln!("zerocross: {}", steps::zerocross_double_note(&name));
        }
        if self.common.verbose {
            let kz = scan.zeros();
            eprintln!(
                "zerocross: {npair} pairs of {} stations, block {}, kernel={}, fold={}, {} to {} Hz, nfft {}, first \
                 zeros {:.4} {:.4}, {} thread(s)",
                vol.nrec,
                vol.label,
                vol.kernel.name(),
                vol.fold.name(),
                token::double(z.fmin),
                token::double(z.fmax),
                scan.nfft(),
                kz[0],
                kz[kz.len().min(2) - 1],
                zerocross::threads()
            );
        }

        // the masters, one slab at a time
        let (nrec, slabn) = (vol.nrec, vol.nrec * vol.nt);
        let mut buf = if dtype == Dtype::F64 {
            Block::F64(vec![0.0; slabn])
        } else {
            Block::F32(vec![0.0; slabn])
        };
        pass_over(
            &mut inp,
            vol.block * nrec * slabn * dtype.size(),
            buf.bytes_mut(),
        )?;
        let mode = if self.common.verbose {
            1
        } else if std::io::stderr().is_terminal() {
            2
        } else {
            0
        };
        let t0 = Instant::now();
        let mut all = Master::default();
        let mut table = Vec::new();
        let mut narrow = Vec::new();
        for k in 0..nrec {
            inp.read(buf.bytes_mut())?;
            let list = pairs.of_master(k);
            if !list.is_empty() {
                let slab: &[f32] = match &buf {
                    Block::F32(v) => v,
                    Block::F64(v) => {
                        narrow.clear();
                        narrow.extend(v.iter().map(|&x| x as f32));
                        &narrow
                    }
                    _ => bail!("zerocross was handed samples of the wrong type"),
                };
                let one = scan.master(slab, &list);
                out.write_block(Block::C32(one.dots))?;
                all.curves.extend(one.curves);
                all.mask.extend(one.mask);
                all.gvel.extend(one.gvel);
                all.crossings += one.crossings;
                all.low += one.low;
                all.kept += one.kept;
                all.bad += one.bad;
                if self.pairout.is_some() {
                    table.extend(pairs.table(k, &xy));
                }
            }
            if k % 50 == 0 || k == nrec - 1 {
                progress(mode, k + 1, nrec, t0);
            }
        }

        // the side outputs, whole, in C's order, then the line that sums up
        let said = zerocross::summary(npair, &all, z.smin);
        let side = |path: &Option<PathBuf>, meta: Meta, dtype: Dtype, block: Block| match path {
            Some(p) => cli::write_side(
                Self::NAME,
                &self.common,
                p,
                &stamped(meta),
                dtype,
                block,
                &files,
            ),
            None => Ok(()),
        };
        side(
            &self.curvesout,
            scan.curves_meta(npair, true),
            Dtype::C32,
            Block::C32(all.curves),
        )?;
        side(
            &self.maskout,
            scan.curves_meta(npair, false),
            Dtype::F32,
            Block::F32(all.mask),
        )?;
        side(
            &self.pairout,
            scan.pairs_meta(npair),
            Dtype::F32,
            Block::F32(table),
        )?;
        side(
            &self.gvelout,
            scan.gvel_meta(npair),
            Dtype::C32,
            Block::C32(all.gvel),
        )?;
        if all.bad > 0 {
            eprintln!("zerocross: {}", zerocross::bad_note(all.bad));
        }
        eprintln!("zerocross: {said}");
        out.finish()
    }
}
