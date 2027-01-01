// side: the files a step reads whole beside its input, such as the
// offsets of a gather's traces or a velocity trace, and the small arrays
// a tool writes whole beside its output.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of gbcli_read_offsets in src/cli/gbutil.c; the side
// outputs after the gb_open_write calls of tools/winselect/main.c.

//! A side file is named by an option (`--x=offsets.rsf`,
//! `--vel=vrms.rsf`) and read whole when its step starts, after the input
//! is open, so its size can be checked against the input's. It is read by
//! the same reader as any input (RSF, a store, or an Arrow stream), and
//! only real samples are taken.
//!
//! A side output is named by an option too (`--keepout=idx.rsf`) and
//! written whole by [`write`], in the format its name gives, by the same
//! writers as any output.

use std::path::{Path, PathBuf};

use crate::io::any::writes_store;
use crate::io::dtype::{Dtype, Precision};
use crate::io::rsf::check_encoding;
use crate::io::{Block, Encoding, Layout, Reader, Sink, Source, Writer};
use crate::meta::Meta;
use crate::{Result, bail};

/// A side file read whole: its header, the type its samples had, and the
/// samples widened to f64 (a float widens exactly).
pub struct Side {
    pub meta: Meta,
    pub dtype: Dtype,
    pub values: Vec<f64>,
}

impl Side {
    /// Whether the file held double samples, which makes some tools'
    /// output double.
    pub fn is_double(&self) -> bool {
        self.dtype == Dtype::F64
    }

    /// The unit of axis 1, or "" when the file names none.
    pub fn unit1(&self) -> String {
        self.meta
            .axes
            .first()
            .and_then(|a| a.unit.clone())
            .unwrap_or_default()
    }
}

/// The real file `path` named by `--key`, read whole. A file of another
/// type is refused, naming the option.
pub fn read_real(key: &str, path: &Path) -> Result<Side> {
    read_from(key, path, Reader::open(Some(path))?, |_| Ok(()))
}

/// [`read_real`], refused by `check` on the file's header before any
/// sample is read.
pub fn read_real_if(
    key: &str,
    path: &Path,
    check: impl FnOnce(&Meta) -> Result<()>,
) -> Result<Side> {
    read_from(key, path, Reader::open(Some(path))?, check)
}

/// [`read_real`], or standard input when `path` is `-`: the second input
/// of a tool that reads two (correlate, convolve), whose first is then a
/// file.
pub fn read_real_or_stdin(key: &str, path: &Path) -> Result<Side> {
    read_real_or_stdin_if(key, path, |_| Ok(()))
}

/// [`read_real_or_stdin`], refused by `check` on the file's header before
/// any sample is read (a shape the tool cannot take, which may be large).
pub fn read_real_or_stdin_if(
    key: &str,
    path: &Path,
    check: impl FnOnce(&Meta) -> Result<()>,
) -> Result<Side> {
    let stdin = path == Path::new("-");
    read_from(key, path, Reader::open((!stdin).then_some(path))?, check)
}

/// The real samples of the file `path` that `r` has open, read whole once
/// its type and `check` allow it.
fn read_from(
    key: &str,
    path: &Path,
    mut r: Reader,
    check: impl FnOnce(&Meta) -> Result<()>,
) -> Result<Side> {
    let (meta, dtype) = (r.meta(), r.dtype());
    if Precision::of(dtype).is_none() {
        bail!(
            "--{key} must be float or double, and {} is {}",
            path.display(),
            dtype.name()
        );
    }
    check(&meta)?;
    let n: usize = meta.counts().iter().product();
    let mut bytes = vec![0u8; n * dtype.size()];
    r.read(&mut bytes)?;
    r.end()?;
    let values = match Block::decode(dtype, &bytes) {
        Block::F32(v) => v.into_iter().map(f64::from).collect(),
        Block::F64(v) => v,
        _ => bail!("--{key} was read as samples of the wrong type"),
    };
    Ok(Side {
        meta,
        dtype,
        values,
    })
}

/// The int file `path` named by `--key`, read whole, any shape: an int
/// file of `what` (winselect's --drop, of window indices). A file of
/// another type is refused, naming the option and what it should hold,
/// and so is one that ends before its header's count.
pub fn read_ints(key: &str, path: &Path, what: &str) -> Result<Vec<i32>> {
    let mut r = Reader::open(Some(path))?;
    let (meta, dtype) = (r.meta(), r.dtype());
    if dtype != Dtype::I32 {
        bail!(
            "--{key} must be an int file of {what}, and {} is {}",
            path.display(),
            dtype.name()
        );
    }
    let mut v = vec![0i32; meta.counts().iter().product()];
    r.read(bytemuck::cast_slice_mut(&mut v))
        .map_err(|_| crate::Error::new(format!("--{key} ended early")))?;
    r.end()?;
    Ok(v)
}

/// The offset of each of the `n` traces of a gather from the file `path`
/// named by `--x`: a float or double file of exactly `n` values, any
/// shape, with the unit of its axis 1. A file of another type, of other
/// than `n` values, or holding a nan or an infinity is refused.
pub fn offsets(path: &Path, n: usize) -> Result<(Vec<f64>, String)> {
    let side = read_real("x", path)?;
    if side.values.len() != n {
        bail!("--x holds {} offsets for {n} traces", side.values.len());
    }
    if let Some(j) = side.values.iter().position(|x| !x.is_finite()) {
        bail!(
            "--x holds {} at trace {}, not an offset",
            crate::token::double(side.values[j]),
            j + 1
        );
    }
    let unit = side.unit1();
    Ok((side.values, unit))
}

/// Whether `path` names the regular file on standard input, which no
/// output may be.
pub fn names_stdin(path: &Path) -> bool {
    crate::io::stream::is_stdin(path)
}

/// Whether `path` names the regular file standard output is redirected
/// to, or standard output itself (`/dev/stdout`), which a side output may
/// not be when the output goes there.
pub fn names_stdout(path: &Path) -> bool {
    crate::io::stream::is_stdout(path) || crate::io::stream::descriptor(path) == Some(1)
}

/// `v` as a block of int samples, for a side output of indices.
pub fn int_block(v: &[i32]) -> Block {
    Block::decode(Dtype::I32, bytemuck::cast_slice(v))
}

/// Write `block`, the samples of `dtype` that `meta` describes, whole to
/// the side output `path`: a small array a tool writes beside its output
/// (winselect's `--keepout` and `--rmsout`). Its format is by name, as an
/// output's is without `--format` (ADR 0078 sect. 3): RSF for a `.rsf`
/// name, an arrow stream for `.arrows` or `.arrow`, and a zarr store for
/// any other. `layout` places an RSF file's samples, as the output's
/// `--rsf-reldatapath` or `--rsf-absdatapath` does, and is not used for
/// the others, which have no datapath. `inputs` are the files the run
/// reads, which the file may not be. The file is finished when this
/// returns, so it is kept whatever the run does next; a failure leaves
/// nothing behind. Returns the writer's note on where an RSF binary went,
/// when it has one, for the tool to say.
pub fn write(
    path: &Path,
    meta: &Meta,
    dtype: Dtype,
    block: Block,
    layout: Layout,
    form: Encoding,
    inputs: &[PathBuf],
) -> Result<Option<String>> {
    let count: usize = meta.counts().iter().product();
    if block.bytes().len() != count * dtype.size() {
        bail!(
            "{} was handed {} bytes for {count} samples of {}",
            path.display(),
            block.bytes().len(),
            dtype.name()
        );
    }
    let mut out = writer(path, meta, dtype, layout, form, inputs)?;
    let note = out.note().map(str::to_string);
    out.start(meta, dtype)?;
    out.write_block(block)?;
    out.finish()?;
    Ok(note)
}

/// The side output `path` opened for samples of `dtype` that `meta`
/// describes, to be written a block at a time (detrend's `--trendout`,
/// as large as the output), its format and placement as [`write`]'s. The
/// caller starts, writes and finishes it.
pub fn writer(
    path: &Path,
    meta: &Meta,
    dtype: Dtype,
    layout: Layout,
    form: Encoding,
    inputs: &[PathBuf],
) -> Result<Writer> {
    // a store or a stream has no datapath and no form
    let (layout, form) = if writes_rsf(path) {
        (layout, form)
    } else {
        (Layout::Auto, Encoding::Native)
    };
    Writer::create_as(Some(path), meta, dtype, None, layout, form, inputs)
}

/// Whether the side output `path` is written as RSF, which alone has a
/// datapath and a form: a store or an arrow stream has neither.
fn writes_rsf(path: &Path) -> bool {
    let stream = path
        .extension()
        .is_some_and(|e| e == "arrows" || e == "arrow");
    !(writes_store(path) || stream)
}

/// The side output `path` named by `--key`, of `dtype` samples, held to
/// the form the call asks of its RSF files: refused when RSF cannot
/// spell them so (only float has an xdr and an ascii form). The file's
/// writer refuses the same as it is made, which for a side output
/// written whole is once the run is done, so a tool asks here before any
/// work. A store or an arrow stream has no form and holds any samples.
pub fn check_form(key: &str, path: &Path, dtype: Dtype, form: Encoding) -> Result<()> {
    if writes_rsf(path) && check_encoding(dtype, form).is_err() {
        bail!(
            "--{key}='{}' would hold {dtype} samples, and an RSF {} binary holds float samples only; name it as a \
             store or an arrow stream (.zarr, .arrows), which have no form, or leave out --rsf-form",
            path.display(),
            form.name()
        );
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::axis::Axis;
    use crate::io::Sink;
    use crate::io::rsf::{Layout, RsfOut};

    fn write(dir: &Path, name: &str, v: &[f32]) -> std::path::PathBuf {
        let p = dir.join(name);
        let mut m = Meta::default();
        let mut a = Axis::new(v.len(), 1.0, 0.0);
        a.unit = Some("m".into());
        m.axes.push(a);
        let mut out = RsfOut::create(Some(&p), Layout::Packed).unwrap();
        out.start(&m, Dtype::F32).unwrap();
        out.write_block(Block::F32(v.to_vec())).unwrap();
        out.finish().unwrap();
        p
    }

    #[test]
    fn offsets_are_read_whole_and_checked() {
        let dir = std::env::temp_dir().join(format!("gb-side-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let p = write(&dir, "x.rsf", &[10.0, 20.0, 30.0]);
        let (x, unit) = offsets(&p, 3).unwrap();
        assert_eq!((x, unit.as_str()), (vec![10.0, 20.0, 30.0], "m"));
        let e = offsets(&p, 4).unwrap_err().to_string();
        assert!(e.contains("--x holds 3 offsets for 4 traces"), "{e}");
        let q = write(&dir, "nan.rsf", &[1.0, f32::NAN]);
        let e = offsets(&q, 2).unwrap_err().to_string();
        assert!(e.contains("--x holds nan at trace 2, not an offset"), "{e}");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[test]
    fn a_side_output_is_written_whole_in_the_format_its_name_gives() {
        let dir = std::env::temp_dir().join(format!("gb-side-out-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let mut m = Meta::default();
        let mut a = Axis::new(3, 1.0, 0.0);
        a.label = Some("Window".into());
        m.axes.push(a);
        m.history.push("# winselect test".into());
        for name in ["k.rsf", "k.zarr", "k.arrows"] {
            let p = dir.join(name);
            // a layout is the RSF file's alone: a store or a stream ignores it
            let note = super::write(
                &p,
                &m,
                Dtype::I32,
                int_block(&[0, 2, 5]),
                Layout::Packed,
                Encoding::Native,
                &[],
            )
            .unwrap();
            assert!(note.is_none());
            let mut r = Reader::open(Some(&p)).unwrap();
            assert_eq!((r.dtype(), r.meta().counts()), (Dtype::I32, vec![3]));
            assert_eq!(r.meta().axes[0].label.as_deref(), Some("Window"));
            let mut b = vec![0u8; 12];
            r.read(&mut b).unwrap();
            r.end().unwrap();
            assert_eq!(b, int_block(&[0, 2, 5]).bytes());
            assert_eq!(
                matches!(r, Reader::Zarr(_)),
                name.ends_with(".zarr"),
                "{name}"
            );
        }
        // a block that is not what the header says is refused, and nothing is made
        let p = dir.join("short.rsf");
        let e = super::write(
            &p,
            &m,
            Dtype::F32,
            Block::F32(vec![1.0]),
            Layout::Auto,
            Encoding::Native,
            &[],
        )
        .unwrap_err()
        .to_string();
        assert!(
            e.contains("was handed 4 bytes for 3 samples of float32"),
            "{e}"
        );
        assert!(!p.exists());
        // an input is never written over
        let x = dir.join("k.rsf");
        let held = std::fs::read(&x).unwrap();
        assert!(
            super::write(
                &x,
                &m,
                Dtype::I32,
                int_block(&[1, 1, 1]),
                Layout::Auto,
                Encoding::Native,
                std::slice::from_ref(&x)
            )
            .is_err()
        );
        assert_eq!(std::fs::read(&x).unwrap(), held);
        // read back as a side input of ints, and a float file refused
        assert_eq!(
            read_ints("drop", &x, "window indices").unwrap(),
            vec![0, 2, 5]
        );
        let f = write(&dir, "f.rsf", &[1.0]);
        let e = read_ints("drop", &f, "window indices")
            .unwrap_err()
            .to_string();
        assert!(
            e.contains("--drop must be an int file of window indices, and")
                && e.ends_with("is float32"),
            "{e}"
        );
        std::fs::remove_dir_all(&dir).unwrap();
    }
}
