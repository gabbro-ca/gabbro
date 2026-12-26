// the standard streams and paths, portably: is a stream a regular file,
// which path is behind it, is it the same file as a path, and paths in
// their ordinary (non-verbatim) form.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs::{self};
use std::io::{self, IsTerminal};
use std::path::{Component, Path, PathBuf, Prefix};

use filepath::FilePath;
use same_file::Handle;

use crate::{Result, bail};

// ---- platform helpers ----------------------------------------------------
//
// three questions about the standard streams, answered portably: is it a
// regular file, which path is behind it (filepath: /proc/self/fd on Linux,
// F_GETPATH on macOS, GetFinalPathNameByHandleW on Windows), and is it the
// same file as a path (same-file: device and inode, or volume and index).

#[derive(Clone, Copy)]
pub(crate) enum Std {
    In,
    Out,
}

/// A standard stream is a regular file (one that can be mapped and has a
/// path), not a pipe or a console. On Windows a pipe's metadata also says
/// `is_file`, so there the handle's type is asked as well.
pub(crate) fn std_is_file(which: Std, h: &Handle) -> bool {
    let file = h.as_file().metadata().map(|m| m.is_file()).unwrap_or(false);
    #[cfg(windows)]
    let file = file && {
        use winapi_util::{HandleRef, file::typ};
        let r = match which {
            Std::In => HandleRef::stdin(),
            Std::Out => HandleRef::stdout(),
        };
        typ(r).map(|t| t.is_disk()).unwrap_or(false)
    };
    #[cfg(not(windows))]
    let _ = which;
    file
}

/// Refuse to write samples to standard output when it is a terminal (a
/// redirect forgotten, or a pipeline that ends without one): a screen of
/// binary is no use to anyone, and a header without its samples is no
/// file. C writes the header alone there; the port writes nothing.
pub(crate) fn refuse_terminal() -> Result<()> {
    if io::stdout().is_terminal() {
        bail!(
            "standard output is a terminal, which can't hold binary samples; name the output, or redirect or pipe it"
        );
    }
    Ok(())
}

/// The path of the regular file behind a standard stream, when there is one.
pub(crate) fn stream_path(which: Std, h: &Handle) -> Option<PathBuf> {
    if !std_is_file(which, h) {
        return None;
    }
    h.as_file().path().ok().map(plain)
}

/// `path` names the regular file on standard input.
pub(crate) fn is_stdin(path: &Path) -> bool {
    let Ok(stdin) = Handle::stdin() else {
        return false;
    };
    if !std_is_file(Std::In, &stdin) {
        return false;
    }
    // a stat first: only a regular file can be the one stdin is, and an
    // open of anything else (a named pipe) would wait for a writer or take
    // the bytes its reader is owed
    fs::metadata(path).is_ok_and(|m| m.is_file())
        && Handle::from_path(path).map(|h| h == stdin).unwrap_or(false)
}

/// `path` names the regular file standard output is redirected to.
pub(crate) fn is_stdout(path: &Path) -> bool {
    let Ok(stdout) = Handle::stdout() else {
        return false;
    };
    if !std_is_file(Std::Out, &stdout) {
        return false;
    }
    // a stat first: only a regular file can be the one stdout is, and an
    // open of anything else (a named pipe) would wait for a writer or take
    // the bytes its reader is owed
    fs::metadata(path).is_ok_and(|m| m.is_file())
        && Handle::from_path(path)
            .map(|h| h == stdout)
            .unwrap_or(false)
}

/// `a` and `b` name one file; false when either is not there. On unix
/// from their device and inode by stat, which never opens them: an open
/// of a named pipe an input was read from waits for a writer that is gone.
pub(crate) fn same_file(a: &Path, b: &Path) -> bool {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        match (fs::metadata(a), fs::metadata(b)) {
            (Ok(x), Ok(y)) => x.dev() == y.dev() && x.ino() == y.ino(),
            _ => false,
        }
    }
    #[cfg(not(unix))]
    {
        same_file::is_same_file(a, b).unwrap_or(false)
    }
}

/// `p` in its ordinary form: on Windows, without the verbatim prefix that
/// `fs::canonicalize` and the handle queries return (`\\?\D:\x` -> `D:\x`,
/// `\\?\UNC\srv\share` -> `\\srv\share`), since these paths end up in `in=`
/// for other programs to read. Elsewhere, `p` itself.
pub(crate) fn plain(p: PathBuf) -> PathBuf {
    let mut c = p.components();
    if let Some(Component::Prefix(pre)) = c.next() {
        let rest = c.as_path();
        match pre.kind() {
            Prefix::VerbatimDisk(d) => {
                return PathBuf::from(format!("{}:", char::from(d))).join(rest);
            }
            Prefix::VerbatimUNC(server, share) => {
                let mut unc = std::ffi::OsString::from(r"\\");
                unc.push(server);
                unc.push(r"\");
                unc.push(share);
                return PathBuf::from(unc).join(rest);
            }
            _ => {}
        }
    }
    p
}

/// `fs::canonicalize`, in the ordinary form ([`plain`]).
pub(crate) fn resolve(p: &Path) -> io::Result<PathBuf> {
    fs::canonicalize(p).map(plain)
}

pub(crate) fn home_dir() -> Option<PathBuf> {
    std::env::home_dir()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(windows)]
    #[test]
    fn plain_windows() {
        let p = |s: &str| plain(PathBuf::from(s));
        assert_eq!(p(r"\\?\D:\data\x.rsf"), Path::new(r"D:\data\x.rsf"));
        assert_eq!(p(r"\\?\UNC\srv\share\x"), Path::new(r"\\srv\share\x"));
        assert_eq!(p(r"D:\data"), Path::new(r"D:\data"));
        assert_eq!(p(r"\\?\Volume{abc}\x"), Path::new(r"\\?\Volume{abc}\x"));
    }

    #[test]
    fn plain_leaves_ordinary_paths() {
        for s in ["/data/x.rsf", "rel/x", "x"] {
            assert_eq!(plain(PathBuf::from(s)), Path::new(s));
        }
    }
}
