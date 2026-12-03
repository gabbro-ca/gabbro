// an input or output that is either RSF or a Zarr store, picked by name,
// so a tool reads and writes both the same way.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::path::{Path, PathBuf};

use super::zarr::{ZarrIn, ZarrOut};
use super::{Format, Input, Layout, Output, Sink, Source};
use crate::meta::Meta;
use crate::{bail, Result};

/// Whether a named output is written as a store: any name but `.rsf`,
/// unless it is an existing file (an old RSF header without the
/// extension, or a device such as /dev/null), which keeps its format.
pub fn writes_store(path: &Path) -> bool {
    path.extension().is_none_or(|e| e != "rsf") && (!path.exists() || path.is_dir())
}

/// Whether a named input is a store (a directory with a zarr.json).
pub fn reads_store(path: &Path) -> bool {
    path.join("zarr.json").is_file()
}

/// An opened input.
#[allow(clippy::large_enum_variant, reason = "one per tool run")]
pub enum Reader {
    Rsf(Input),
    Zarr(ZarrIn),
}

impl Reader {
    /// Open `path` (stdin for None): a store when it is one, else RSF.
    pub fn open(path: Option<&Path>) -> Result<Reader> {
        match path {
            Some(p) if reads_store(p) => Ok(Reader::Zarr(ZarrIn::open(p)?)),
            _ => Ok(Reader::Rsf(Input::open(path)?)),
        }
    }

    pub fn meta(&self) -> Meta {
        match self {
            Reader::Rsf(i) => i.header.meta(),
            Reader::Zarr(z) => z.meta.clone(),
        }
    }

    pub fn format(&self) -> Format {
        match self {
            Reader::Rsf(i) => i.header.format,
            Reader::Zarr(z) => z.fmt,
        }
    }

    /// The files this input reads, which an output must not overwrite.
    pub fn files(&self) -> Vec<PathBuf> {
        match self {
            Reader::Rsf(i) => i.path.iter().cloned().chain(i.binary.iter().map(|(p, _)| p.clone())).collect(),
            Reader::Zarr(z) => vec![z.path.clone()],
        }
    }
}

impl Source for Reader {
    fn read(&mut self, buf: &mut [u8]) -> Result<()> {
        match self {
            Reader::Rsf(i) => i.read(buf),
            Reader::Zarr(z) => z.read(buf),
        }
    }
}

/// An output being written.
#[allow(clippy::large_enum_variant, reason = "one per tool run")]
pub enum Writer {
    Rsf(Output),
    Zarr(ZarrOut),
}

impl Writer {
    /// The output at `path` (stdout for None), refused when it would
    /// overwrite one of `inputs`. A store takes no layout: its chunks are
    /// its own files.
    pub fn create(path: Option<&Path>, layout: Layout, inputs: &[PathBuf]) -> Result<Writer> {
        match path {
            Some(p) if writes_store(p) => {
                if !matches!(layout, Layout::Auto) {
                    bail!("{} is a zarr store, which has no packed or split layout; name it .rsf for one", p.display());
                }
                Ok(Writer::Zarr(ZarrOut::create(p, inputs)?))
            }
            _ => Ok(Writer::Rsf(Output::create_guarded(path, layout, inputs)?)),
        }
    }

    /// Where an RSF output's binary went, when worth saying.
    pub fn note(&self) -> Option<&str> {
        match self {
            Writer::Rsf(o) => o.note.as_deref(),
            Writer::Zarr(_) => None,
        }
    }

    pub fn finish(self) -> Result<()> {
        match self {
            Writer::Rsf(o) => o.finish(),
            Writer::Zarr(z) => z.finish(),
        }
    }
}

impl Sink for Writer {
    fn start(&mut self, m: &Meta, fmt: Format) -> Result<Format> {
        match self {
            Writer::Rsf(o) => o.start(m, fmt),
            Writer::Zarr(z) => z.start(m, fmt),
        }
    }

    fn write(&mut self, bytes: &[u8]) -> Result<()> {
        match self {
            Writer::Rsf(o) => Sink::write(o, bytes),
            Writer::Zarr(z) => z.write(bytes),
        }
    }
}
