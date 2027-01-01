// gb winselect: keep the windows whose rms is at or below one global level.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/winselect/main.c.
// Algorithm:  Girard (2019), UWA PhD thesis, ch. 3,
//             doi:10.26182/5d1ad35f77f01;
//             Girard and Shragge (2020), Geophysical Prospecting
//             68(1):293-312, doi:10.1111/1365-2478.12794.

use std::fs::{File, OpenOptions};
use std::io::{Read, Seek, SeekFrom, Write};
use std::num::NonZeroUsize;
use std::path::{Path, PathBuf};
use std::time::SystemTime;

use clap::ArgMatches;
use clap::builder::{PossibleValuesParser, TypedValueParser};
use gabbro_core::io::any::reads_store;
use gabbro_core::io::{Block, Nans, Reader, Sink, Source};
use gabbro_core::kernels::winselect::{Select, Stat, left_out_note, rms_each};
use gabbro_core::pipeline::steps::{self, Windows};
use gabbro_core::pipeline::{Step, side};
use gabbro_core::{Axis, Dtype, Error, Meta, Result, bail};

use crate::cli;
use crate::tools::ToolArgs;

/// Bytes of windows the ranking pass reads at a time, whole windows of
/// them within --mem (one window when a window alone is larger).
const HOLD_BYTES: u64 = 64 << 20;

/// Keep the windows whose rms is at or below one global level
#[derive(clap::Parser)]
#[command(
    name = "winselect",
    allow_negative_numbers = true,
    long_about = "Step 2 of the ambient QC chain (docs/specs/qc-chain-v1.md). The input is a windowed volume, one \
                  window per index of axis 3, and each window's rms is taken over every sample of its n1 by n2 \
                  plane, the squares summed in double. The windows whose rms is at or below one global level are \
                  kept, in their original order, compacted along axis 3; the axis keeps its origin and spacing, \
                  and --keepout records which original indices were kept (int, one per window kept), since the \
                  header cannot say the spacing is no longer uniform. --keep=K sets the level at the K-th \
                  percentile of the window rms values of this input, linearly interpolated as quantile does, so \
                  about K percent of the windows are kept and a tie at the level is kept too; --thresh=T sets the \
                  level in amplitude units instead and overrides --keep, which is how a level found on one hour \
                  is applied unchanged to the rest of a survey. --stat=stalta ranks each window by its rms over \
                  the long-term average, the mean rms of the --lta windows from w - floor((lta - 1)/2) to w + \
                  floor(lta/2) for window w, clipped at the ends of the volume: centred for an odd --lta, and \
                  with one more window after than before for an even one. A window is thus judged against its \
                  own hour rather than the whole input: the level then applies to that ratio, and a quiet hour \
                  keeps every window while a noisy one may keep none. A window holding a sample that is not \
                  finite (nan or inf) has a nan statistic under either --stat (nan in --rmsout): it is never \
                  kept, it is left out of the level and of its neighbours' long-term averages, and stderr \
                  counts such windows. The squares of a double window past the range of double are summed \
                  again scaled by its largest magnitude, and so is a long-term average whose sum passes it, \
                  scaled by the largest rms of its windows: only a sample that is not finite leaves a window \
                  out, and a window of finite rms never ranks 0. --drop names an int file of window \
                  indices left out before the level is set, and never kept. --rmsout writes the statistic the \
                  selection used, rms or ratio, one per window in input order, before any refusal, so the \
                  diagnostic outlives a run that keeps nothing; keeping nothing is refused. An axis beyond 3 \
                  with more than one index is refused; put the windows on axis 3 first. So is an input whose \
                  axis 2 is labelled Window, as segment writes it, since its windows lie where the receivers \
                  belong; transp --plane=23 puts them on axis 3.\n\n\
                  A file input is read twice and never held whole, a few windows at a time in the ranking pass \
                  and one in the copying pass: an RSF file through its one open, so the windows copied are the \
                  ones ranked even if another file is moved onto its name meanwhile, and a store or an arrow file \
                  opened again, refused if any of its files changed between the two reads. A piped input is held \
                  whole within --mem, and past it spilled to \
                  a scratch file in the --rsf-absdatapath directory (or gabbro/rsf in the user's cache \
                  directory), from which the kept windows are read back. Float or double data; run dd first for \
                  anything else. Each sample is held, spilled and copied in the input's own type, so --mem \
                  counts four bytes a sample for float and eight for double, and the kept windows are written in \
                  the input's type. --rmsout is a statistic of the samples, an rms in the data's unit or a ratio \
                  of two, so it follows the input's type too: float for a float input, double for a double one. \
                  --keepout holds window indices and is int for either, and --drop is an int file of indices for \
                  either. --keepout and --rmsout take their format by name, as an output does without --format: \
                  RSF for a .rsf name, an arrow stream for .arrows, a zarr store otherwise. As a step of gb \
                  chain, which has to know the output's header before the data arrives, winselect is refused, \
                  since how many windows are kept is known only once all are read."
)]
pub struct Args {
    /// percentile of the window rms values that sets the level; windows at or below it are kept [default: 60]
    #[arg(long)]
    pub keep: Option<f64>,
    /// the level in amplitude units instead of a percentile; overrides --keep
    #[arg(long)]
    pub thresh: Option<f64>,
    /// rms ranks windows by their rms; stalta by rms over the mean rms of the --lta windows around them [default:
    /// rms]
    #[arg(long, value_parser = PossibleValuesParser::new(Stat::NAMES).try_map(|s| s.parse::<Stat>()))]
    pub stat: Option<Stat>,
    /// --stat=stalta: windows in the long-term average, centred on each window and clipped at the ends [default:
    /// 120]
    #[arg(long, value_parser = cli::count)]
    pub lta: Option<NonZeroUsize>,
    /// an int file of window indices to exclude before the level is set
    #[arg(long, value_name = "FILE")]
    pub drop: Option<PathBuf>,
    /// where to write the kept windows' original indices: int, n1 = windows kept
    #[arg(long, value_name = "FILE")]
    pub keepout: Option<PathBuf>,
    /// where to write the statistic the selection used, rms or ratio, in input order: the input's type, float or
    /// double, n1 = windows
    #[arg(long, value_name = "FILE")]
    pub rmsout: Option<PathBuf>,
    /// gigabytes a piped input may be held in; past it the windows are spilled to a scratch file and the kept
    /// windows read back from there. A file input is read twice and never held; a read of a compressed zarr
    /// input, a row of chunks, is held to it too [default: 70 percent of the tightest of the cgroup, SLURM,
    /// and node limits]
    #[arg(long)]
    pub mem: Option<f64>,
    #[command(flatten)]
    pub common: cli::Common,
}

impl Args {
    fn select(&self) -> Select {
        let d = Select::default();
        Select {
            keep: self.keep.unwrap_or(d.keep),
            thresh: self.thresh,
            stat: self.stat.unwrap_or_default(),
            lta: self.lta.unwrap_or(d.lta),
        }
    }
}

/// Where the copying pass finds the windows the ranking pass read: the
/// same open input back at its start (an RSF file, mapped or parsed
/// whole), a store or an arrow file opened again and held to being the
/// files it was, the whole of a pipe in memory, or a pipe's scratch file.
enum Again {
    Rewound,
    Reopened(PathBuf, Vec<FileId>),
    Held(Block),
    Spilled(Spill),
}

/// A file of the input as it is on disk, to tell that a second open of a
/// store or an arrow file reads the files the first did: its path, size,
/// modification time and, on unix, its device and inode.
#[derive(Debug, PartialEq)]
struct FileId {
    path: PathBuf,
    len: Option<u64>,
    modified: Option<SystemTime>,
    node: Option<(u64, u64)>,
}

/// The files `paths` name as they are now, a store's walked whole (not
/// through a link inside it), in path order.
fn file_ids(paths: &[PathBuf]) -> Vec<FileId> {
    let mut ids = Vec::new();
    let mut todo = paths.to_vec();
    while let Some(path) = todo.pop() {
        let m = std::fs::metadata(&path).ok();
        let link = std::fs::symlink_metadata(&path).is_ok_and(|l| l.file_type().is_symlink());
        if m.as_ref().is_some_and(|m| m.is_dir()) && (!link || paths.contains(&path)) {
            todo.extend(
                std::fs::read_dir(&path)
                    .into_iter()
                    .flatten()
                    .flatten()
                    .map(|e| e.path()),
            );
        }
        let (len, modified, node) = match &m {
            Some(m) => (Some(m.len()), m.modified().ok(), node(m)),
            None => (None, None, None),
        };
        ids.push(FileId {
            path,
            len,
            modified,
            node,
        });
    }
    ids.sort_by(|a, b| a.path.cmp(&b.path));
    ids
}

#[cfg(unix)]
fn node(m: &std::fs::Metadata) -> Option<(u64, u64)> {
    use std::os::unix::fs::MetadataExt;
    Some((m.dev(), m.ino()))
}

#[cfg(not(unix))]
fn node(_: &std::fs::Metadata) -> Option<(u64, u64)> {
    None
}

/// The scratch file a pipe past --mem is spilled to: made new, and its
/// name removed as soon as it is open where the system allows (unix),
/// else when it is dropped, so nothing is left behind either way.
struct Spill {
    file: Option<File>,
    path: Option<PathBuf>,
}

impl Spill {
    /// A new scratch file in the --rsf-absdatapath directory, where
    /// binaries live and there is room, or else in gabbro/rsf of the
    /// user's cache directory, or else here.
    fn open(common: &cli::Common) -> Result<Spill> {
        let dir = match &common.rsf_absdatapath {
            Some(Some(dir)) => dir.clone(),
            _ => gabbro_core::default_scratch().unwrap_or_else(|| PathBuf::from(".")),
        };
        let cannot = |e: std::io::Error| {
            Error::io(format!(
                "cannot open a scratch file for the pipe in '{}': {e}; name another directory with \
                 --rsf-absdatapath, or name the input a file",
                dir.display()
            ))
        };
        std::fs::create_dir_all(&dir).map_err(cannot)?;
        let mut k = 0;
        let (file, path) = loop {
            let path = dir.join(format!("winselect-spill-{}-{k}", std::process::id()));
            match OpenOptions::new()
                .read(true)
                .write(true)
                .create_new(true)
                .open(&path)
            {
                Ok(f) => break (f, path),
                Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists && k < 1000 => k += 1,
                Err(e) => return Err(cannot(e)),
            }
        };
        let path = std::fs::remove_file(&path).is_err().then_some(path);
        Ok(Spill {
            file: Some(file),
            path,
        })
    }

    /// The next windows, after the last.
    fn put(&mut self, bytes: &[u8]) -> Result<()> {
        let f = self
            .file
            .as_mut()
            .ok_or_else(|| Error::new("the scratch file is closed"))?;
        f.write_all(bytes)
            .map_err(|e| Error::io(format!("cannot write the scratch file: {e}")))
    }

    /// Window `w` of `buf.len()` bytes, into `buf`.
    fn get(&mut self, w: usize, buf: &mut [u8]) -> Result<()> {
        let f = self
            .file
            .as_mut()
            .ok_or_else(|| Error::new("the scratch file is closed"))?;
        f.seek(SeekFrom::Start(w as u64 * buf.len() as u64))
            .and_then(|_| f.read_exact(buf))
            .map_err(|e| Error::io(format!("cannot read the scratch file back: {e}")))
    }
}

impl Drop for Spill {
    fn drop(&mut self) {
        drop(self.file.take());
        if let Some(p) = self.path.take() {
            let _ = std::fs::remove_file(p);
        }
    }
}

/// `n` samples of the input's type, float or double, read from `inp`.
fn read_windows(inp: &mut Reader, dtype: Dtype, n: usize) -> Result<Block> {
    let mut b = if dtype == Dtype::F64 {
        Block::F64(vec![0.0; n])
    } else {
        Block::F32(vec![0.0; n])
    };
    inp.read(b.bytes_mut())?;
    Ok(b)
}

/// The rms of each window of `per` samples in `b`.
fn rms_of(b: &Block, per: usize) -> Result<Vec<f64>> {
    Ok(match b {
        Block::F32(v) => rms_each(v, per),
        Block::F64(v) => rms_each(v, per),
        _ => bail!("winselect was handed samples of the wrong type"),
    })
}

/// The windows the input file holds, `bytes` long each, that the ranking
/// pass left out from `at` up to `to`: skipped in a file mapped or read as
/// RSF, read and let go otherwise.
fn pass_over(inp: &mut Reader, at: usize, to: usize, buf: &mut [u8]) -> Result<()> {
    if let Reader::Rsf(r) = inp {
        return r.skip((to - at) * buf.len());
    }
    for _ in at..to {
        inp.read(buf)?;
    }
    Ok(())
}

/// The `kept` windows of a file input, `buf.len()` bytes each and in
/// order, read from `inp` at its start and written to `out`.
fn copy_kept(inp: &mut Reader, kept: &[usize], buf: &mut [u8], out: &mut impl Sink) -> Result<()> {
    let mut at = 0;
    for &w in kept {
        pass_over(inp, at, w, buf)?;
        inp.read(buf)?;
        out.write(buf)?;
        at = w + 1;
    }
    Ok(())
}

/// An axis of `n` windows, labelled Window with d=1 and o=0, as C makes
/// the axis of a side output.
fn window_axis(n: usize) -> Axis {
    Axis {
        label: Some("Window".into()),
        ..Axis::new(n, 1.0, 0.0)
    }
}

/// The drop file's windows, one flag each, every index checked against
/// the input's windows.
fn dropped(path: &Path, nwin: usize) -> Result<Vec<bool>> {
    let mut drop = vec![false; nwin];
    for w in side::read_ints("drop", path, "window indices")? {
        match usize::try_from(w).ok().filter(|&w| w < nwin) {
            Some(w) => drop[w] = true,
            None => bail!("--drop names window {w} of {nwin}"),
        }
    }
    Ok(drop)
}

/// A file input is read twice, a few windows at a time to rank them and
/// then the kept ones; a pipe is held whole within --mem, or spilled past
/// it to a scratch file. --rmsout is written before the level is set, so
/// it is kept when nothing is; --keepout after the kept windows, before
/// the output is finished. Every file a side option names is checked
/// before anything opens.
impl ToolArgs for Args {
    const NAME: &'static str = "winselect";

    fn common(&self) -> &cli::Common {
        &self.common
    }

    fn mem(&self) -> Option<f64> {
        self.mem
    }

    fn step(&self) -> Result<Step> {
        steps::winselect(self.select())
    }

    fn run(&self, m: &ArgMatches) -> Result<()> {
        let sel = self.select();
        let drop = self.drop.as_deref();
        // the files the call names, as C's front end holds them as it parses
        cli::side_clash(
            self.common.out.as_deref().or(self.common.o.as_deref()),
            &[drop],
        )?;
        let outs = [
            ("keepout", self.keepout.as_deref()),
            ("rmsout", self.rmsout.as_deref()),
        ];
        cli::side_outputs(&self.common, &[drop], &outs)?;
        cli::side_form(&self.common, "keepout", self.keepout.as_deref(), Dtype::I32)?;
        let (inputs, output) = self.common.files(1)?;
        cli::side_clash(output.as_deref(), &[drop])?;
        let budget = cli::mem_bytes(self.mem)?.unwrap_or_else(gabbro_core::mem::default_budget);
        sel.check()?;

        let mut inp = Reader::open_within(inputs[0].as_deref(), Some(budget))?;
        for note in inp.notes() {
            eprintln!("winselect: {note}");
        }
        let (meta, dtype) = (inp.meta(), inp.dtype());
        let name = inputs[0]
            .as_ref()
            .map_or_else(|| "stdin".to_string(), |p| p.display().to_string());
        let Windows { nwin, per } = steps::winselect_input(&meta, dtype, &name)?;
        // the output holds the input's type, known before the ranking pass;
        // --rmsout holds it too, so the output's refusal speaks for both
        self.common.check_output(output.as_deref(), dtype)?;
        let bytes = per * dtype.size();
        let ins = inp.files();
        let mut files = ins.clone();
        files.extend(cli::side_files(&[drop]));

        // a file is read again: an RSF binary held whole from its start, so
        // the copy is of the very samples ranked even if the name is given
        // to another file meanwhile (a rewind before any read tells that it
        // can go back), and a store or an arrow file opened again. A pipe
        // is held whole, or spilled past --mem
        let mut again = match inputs[0].clone().filter(|p| p.is_file() || reads_store(p)) {
            Some(_) if inp.rewind() => Again::Rewound,
            Some(p) if !matches!(inp, Reader::Rsf(_)) => Again::Reopened(p, file_ids(&ins)),
            _ if nwin as u128 * bytes as u128 <= budget as u128 => Again::Held(Block::empty(dtype)),
            _ => Again::Spilled(Spill::open(&self.common)?),
        };
        let drop = match drop {
            Some(p) => dropped(p, nwin)?,
            None => vec![false; nwin],
        };

        // the ranking pass: the whole of a pipe held, or a few windows at a time
        let rms = if let Again::Held(b) = &mut again {
            *b = read_windows(&mut inp, dtype, nwin * per)?;
            rms_of(b, per)?
        } else {
            let nblk = ((budget.min(HOLD_BYTES) / bytes as u64) as usize).clamp(1, nwin);
            let mut rms = Vec::with_capacity(nwin);
            for first in (0..nwin).step_by(nblk) {
                let b = read_windows(&mut inp, dtype, nblk.min(nwin - first) * per)?;
                if let Again::Spilled(s) = &mut again {
                    s.put(b.bytes())?;
                }
                rms.extend(rms_of(&b, per)?);
            }
            rms
        };
        inp.end()?;

        // the diagnostic first, so a run that keeps nothing still leaves it
        let stat = sel.statistic(&rms);
        let stamp = cli::stamp(Self::NAME, m, &inputs);
        if let Some(path) = &self.rmsout {
            // the input's window axis, or one of C's making when it has none
            let mut axis = meta
                .axes
                .get(2)
                .cloned()
                .unwrap_or_else(|| window_axis(nwin));
            axis.n = nwin;
            let side = Meta {
                axes: vec![axis],
                history: vec![stamp.clone()],
                ..Meta::default()
            };
            let block = if dtype == Dtype::F64 {
                Block::F64(stat.clone())
            } else {
                Block::F32(stat.iter().map(|&s| s as f32).collect())
            };
            cli::write_side(Self::NAME, &self.common, path, &side, dtype, block, &files)?;
        }
        let level = sel.level(&stat, &drop)?;
        let kept = sel.kept(&stat, &drop, level)?;
        let idx = match self.keepout {
            Some(_) => kept
                .iter()
                .map(|&w| i32::try_from(w))
                .collect::<std::result::Result<Vec<i32>, _>>()
                .map_err(|_| {
                    Error::new("--keepout holds int indices, and the windows run past them")
                })?,
            None => Vec::new(),
        };

        // the kept windows, in order, from wherever the ranking pass left them
        let mut out_meta = meta.clone();
        if let Some(a) = out_meta.axes.get_mut(2) {
            a.n = kept.len();
        }
        out_meta.history.push(stamp.clone());
        let mut out = self
            .common
            .writer(output.as_deref(), &out_meta, dtype, &files)?;
        if let Some(note) = out.note() {
            eprintln!("winselect: {note}");
        }
        // samples moved, not computed: each NaN keeps its bits
        out.nans(Nans::Kept);
        out.start(&out_meta, dtype)?;
        let mut buf = vec![0u8; bytes];
        match again {
            Again::Held(b) => {
                for &w in &kept {
                    out.write(&b.bytes()[w * bytes..(w + 1) * bytes])?;
                }
            }
            Again::Spilled(mut s) => {
                for &w in &kept {
                    s.get(w, &mut buf)?;
                    out.write(&buf)?;
                }
            }
            Again::Rewound => {
                inp.rewind();
                copy_kept(&mut inp, &kept, &mut buf, &mut out)?;
            }
            Again::Reopened(p, ranked) => {
                let mut inp = Reader::open_within(Some(&p), Some(budget))?;
                copy_kept(&mut inp, &kept, &mut buf, &mut out)?;
                // before the output is finished, so a refusal leaves none
                if file_ids(&inp.files()) != ranked {
                    bail!(
                        "{name} changed while it was read twice, once to rank the windows and once to copy the kept \
                         ones, so the windows copied may not be the ones ranked; run it again on an input nothing \
                         writes to meanwhile"
                    );
                }
            }
        }

        if let Some(path) = &self.keepout {
            let side = Meta {
                axes: vec![window_axis(kept.len())],
                history: vec![stamp],
                ..Meta::default()
            };
            cli::write_side(
                Self::NAME,
                &self.common,
                path,
                &side,
                Dtype::I32,
                side::int_block(&idx),
                &files,
            )?;
        }
        out.finish()?;
        if let Some(note) = left_out_note(&stat, &drop) {
            eprintln!("winselect: {note}");
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_store_written_again_or_another_file_on_its_name_is_not_what_was_ranked() {
        let dir = std::env::temp_dir().join(format!("gb-winselect-ids-{}", std::process::id()));
        let store = dir.join("s.zarr");
        let chunk = store.join("c").join("0").join("0");
        std::fs::create_dir_all(chunk.parent().unwrap()).unwrap();
        std::fs::write(store.join("zarr.json"), "{}").unwrap();
        std::fs::write(&chunk, [1u8; 8]).unwrap();
        // a link inside the store back to it is listed, not followed
        #[cfg(unix)]
        std::os::unix::fs::symlink(&store, store.join("up")).unwrap();
        let paths = [store.clone()];
        let ranked = file_ids(&paths);
        assert_eq!(ranked.len(), if cfg!(unix) { 6 } else { 5 }, "{ranked:?}");
        assert_eq!(file_ids(&paths), ranked);
        std::fs::write(&chunk, [2u8; 16]).unwrap();
        assert_ne!(file_ids(&paths), ranked);

        // the same bytes under the same name, but another file
        let arrows = dir.join("a.arrows");
        std::fs::write(&arrows, [3u8; 8]).unwrap();
        let ranked = file_ids(std::slice::from_ref(&arrows));
        std::fs::write(dir.join("b.arrows"), [3u8; 8]).unwrap();
        std::fs::rename(dir.join("b.arrows"), &arrows).unwrap();
        if cfg!(unix) {
            assert_ne!(file_ids(std::slice::from_ref(&arrows)), ranked);
        }
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
