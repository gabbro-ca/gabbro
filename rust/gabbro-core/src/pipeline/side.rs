// side: the files a step reads whole beside its input, such as the
// offsets of a gather's traces or a velocity trace.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of gbcli_read_offsets in src/cli/gbutil.c.

//! A side file is named by an option (`--x=offsets.rsf`,
//! `--vel=vrms.rsf`) and read whole when its step starts, after the input
//! is open, so its size can be checked against the input's. It is read by
//! the same reader as any input (RSF, a store, or an Arrow stream), and
//! only real samples are taken.

use std::path::Path;

use crate::io::dtype::{Dtype, Precision};
use crate::io::{Block, Reader, Source};
use crate::meta::Meta;
use crate::{bail, Result};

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
        self.meta.axes.first().and_then(|a| a.unit.clone()).unwrap_or_default()
    }
}

/// The real file `path` named by `--key`, read whole. A file of another
/// type is refused, naming the option.
pub fn read_real(key: &str, path: &Path) -> Result<Side> {
    let mut r = Reader::open(Some(path))?;
    let (meta, dtype) = (r.meta(), r.dtype());
    if Precision::of(dtype).is_none() {
        bail!("--{key} must be float or double, and {} is {}", path.display(), dtype.name());
    }
    let n: usize = meta.counts().iter().product();
    let mut bytes = vec![0u8; n * dtype.size()];
    r.read(&mut bytes)?;
    r.end()?;
    let values = match Block::decode(dtype, &bytes) {
        Block::F32(v) => v.into_iter().map(f64::from).collect(),
        Block::F64(v) => v,
        _ => bail!("--{key} was read as samples of the wrong type"),
    };
    Ok(Side { meta, dtype, values })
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
        bail!("--x holds {} at trace {}, not an offset", crate::kernels::spike::num(side.values[j]), j + 1);
    }
    let unit = side.unit1();
    Ok((side.values, unit))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::axis::Axis;
    use crate::io::rsf::{Layout, RsfOut};
    use crate::io::Sink;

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
}
