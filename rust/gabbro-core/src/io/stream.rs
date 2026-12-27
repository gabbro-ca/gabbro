// the standard streams and paths, portably: is a stream a regular file,
// which path is behind it, is it the same file as a path, and paths in
// their ordinary (non-verbatim) form.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs::{self, File};
use std::io::{self, IsTerminal};
use std::path::{Component, Path, PathBuf, Prefix};

use filepath::FilePath;
use same_file::Handle;

use crate::{bail, Result};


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
        use winapi_util::{file::typ, HandleRef};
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
        bail!("standard output is a terminal, which can't hold binary samples; name the output, or redirect or pipe it");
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
    let Ok(stdin) = Handle::stdin() else { return false };
    if !std_is_file(Std::In, &stdin) {
        return false;
    }
    // a stat first: only a regular file can be the one stdin is, and an
    // open of anything else (a named pipe) would wait for a writer or take
    // the bytes its reader is owed
    fs::metadata(path).is_ok_and(|m| m.is_file()) && Handle::from_path(path).map(|h| h == stdin).unwrap_or(false)
}

/// `path` names the regular file standard output is redirected to.
pub(crate) fn is_stdout(path: &Path) -> bool {
    let Ok(stdout) = Handle::stdout() else { return false };
    if !std_is_file(Std::Out, &stdout) {
        return false;
    }
    // a stat first: only a regular file can be the one stdout is, and an
    // open of anything else (a named pipe) would wait for a writer or take
    // the bytes its reader is owed
    fs::metadata(path).is_ok_and(|m| m.is_file()) && Handle::from_path(path).map(|h| h == stdout).unwrap_or(false)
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

/// The number of the descriptor of this process that `path` names, by its
/// own name or through a link: `/dev/fd/3`, `/dev/stdout` (a link to
/// `fd/1`, or on Linux to `/proc/self/fd/1`), `/proc/self/fd/1`,
/// `/proc/<this pid>/fd/1`, or a link to one of them. An output named so
/// is written through that descriptor ([`duplicate`]) and its name is
/// never opened: on Linux such an open is a new one of the file behind
/// it, which making an output would empty. Links are followed a step at
/// a time and each step's directory is asked for, since
/// `fs::canonicalize` on the whole path goes on through
/// `/proc/self/fd/1` to the file behind it. Nothing is opened. Only the
/// directories of descriptors match: a device (`/dev/null`) or an
/// ordinary file under `/dev` (`/dev/shm/x`) is a path like any other.
/// None on Windows, which has no such names.
pub(crate) fn descriptor(path: &Path) -> Option<i32> {
    #[cfg(unix)]
    {
        let mut p = path.to_path_buf();
        // as many links as a system follows before it calls them a loop
        for _ in 0..40 {
            let dir = match p.parent() {
                Some(d) if !d.as_os_str().is_empty() => d,
                _ => Path::new("."),
            };
            let (Ok(dir), Some(name)) = (fs::canonicalize(dir), p.file_name()) else { return None };
            if holds_descriptors(&dir) {
                // the number as the system writes it, so `01` is no name
                let name = name.to_str()?;
                return name.parse().ok().filter(|n: &i32| *n >= 0 && n.to_string() == name);
            }
            match fs::read_link(dir.join(name)) {
                // a relative target is from the link's own directory
                Ok(to) => p = dir.join(to),
                Err(_) => return None,
            }
        }
        None
    }
    #[cfg(not(unix))]
    {
        let _ = path;
        None
    }
}

/// `dir`, in its canonical form, is where this process's descriptors are
/// named by number: `/dev/fd` (macOS, the BSDs), or on Linux
/// `/proc/<pid>/fd` and `/proc/<pid>/task/<tid>/fd` of this pid, which
/// `/dev/fd`, `/proc/self/fd` and `/proc/thread-self/fd` lead to.
#[cfg(unix)]
fn holds_descriptors(dir: &Path) -> bool {
    if dir == Path::new("/dev/fd") {
        return true;
    }
    let Some(rest) = dir.to_str().and_then(|s| s.strip_prefix("/proc/")) else { return false };
    let pid = std::process::id().to_string();
    let parts: Vec<&str> = rest.split('/').collect();
    matches!(parts.as_slice(), [p, "fd"] | [p, "task", _, "fd"] if *p == pid)
}

/// Descriptor `n` of this process, which `path` names ([`descriptor`]),
/// duplicated (C's `dup`): the same open file, so what is written goes
/// where the descriptor stands (after what a `>>` kept) and nothing is
/// opened or emptied.
pub(crate) fn duplicate(n: i32, path: &Path) -> Result<File> {
    #[cfg(unix)]
    {
        use std::os::fd::BorrowedFd;
        // the name is there only while the descriptor is open
        if fs::metadata(path).is_err() {
            bail!("cannot create '{}': descriptor {n} is not open", path.display());
        }
        // SAFETY: the descriptor is open (its name was just found) and is
        // only duplicated here, never read, written or closed; a number
        // closed since then fails the duplication and nothing else.
        let fd = unsafe { BorrowedFd::borrow_raw(n) };
        let own = fd.try_clone_to_owned().map_err(|e| crate::Error::io(format!("cannot create '{}': {e}", path.display())))?;
        Ok(File::from(own))
    }
    #[cfg(not(unix))]
    {
        bail!("cannot create '{}': this system names no descriptor {n}", path.display())
    }
}

/// The path of the regular file `f` is open on, when it is one.
pub(crate) fn file_path(f: &File) -> Option<PathBuf> {
    if !f.metadata().is_ok_and(|m| m.is_file()) {
        return None;
    }
    f.path().ok().map(plain)
}

/// `path` leads into `/dev` or `/proc`, by its own name or through a link
/// (`/dev/stdout`, `/dev/fd/3`, `/proc/self/fd/1`, or a link to one): a
/// device, or a file a descriptor of the caller's has open, which is not
/// the run's to remove or empty. Links are followed a step at a time and
/// each step's directory is asked for: `fs::canonicalize` on the whole
/// path goes on through `/proc/self/fd/1` to the file behind it.
pub(crate) fn through_dev(path: &Path) -> bool {
    #[cfg(unix)]
    {
        let mut p = path.to_path_buf();
        // as many links as a system follows before it calls them a loop
        for _ in 0..40 {
            let dir = match p.parent() {
                Some(d) if !d.as_os_str().is_empty() => d,
                _ => Path::new("."),
            };
            let (Ok(dir), Some(name)) = (fs::canonicalize(dir), p.file_name()) else { return false };
            if dir.starts_with("/dev") || dir.starts_with("/proc") {
                return true;
            }
            match fs::read_link(dir.join(name)) {
                // a relative target is from the link's own directory
                Ok(to) => p = dir.join(to),
                Err(_) => return false,
            }
        }
        false
    }
    #[cfg(not(unix))]
    {
        let _ = path;
        false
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
            Prefix::VerbatimDisk(d) => return PathBuf::from(format!("{}:", char::from(d))).join(rest),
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

    #[cfg(unix)]
    #[test]
    fn a_descriptor_is_told_by_its_name_or_its_links_and_no_other_path_is() {
        use std::os::unix::fs::symlink;
        for (p, n) in [("/dev/stdin", 0), ("/dev/stdout", 1), ("/dev/stderr", 2), ("/dev/fd/1", 1), ("/dev/fd/7", 7)] {
            assert_eq!(descriptor(Path::new(p)), Some(n), "{p}");
        }
        #[cfg(target_os = "linux")]
        {
            let own = format!("/proc/{}/fd/3", std::process::id());
            for (p, n) in [("/proc/self/fd/1", 1), ("/proc/thread-self/fd/2", 2), (own.as_str(), 3)] {
                assert_eq!(descriptor(Path::new(p)), Some(n), "{p}");
            }
            // another process's descriptors, and an ordinary file in the
            // memory file system under /dev
            for p in ["/proc/1/fd/1", "/dev/shm/out.arrows"] {
                assert_eq!(descriptor(Path::new(p)), None, "{p}");
            }
        }
        let d = std::env::temp_dir().join(format!("gabbro-stream-{}-descriptor", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        for sub in ["sub", "dev", "fd", "real"] {
            fs::create_dir_all(d.join(sub)).unwrap();
        }
        // a link, a link to that link by a relative name from another
        // directory, and names under a link to the directory
        symlink("/dev/stdout", d.join("out")).unwrap();
        symlink("../out", d.join("sub").join("chain")).unwrap();
        symlink("/dev", d.join("devices")).unwrap();
        symlink("/dev/fd/3", d.join("three")).unwrap();
        for (p, n) in [("out", 1), ("sub/chain", 1), ("devices/stderr", 2), ("devices/fd/4", 4), ("three", 3)] {
            assert_eq!(descriptor(&d.join(p)), Some(n), "{p}");
        }
        // a device, a name that is no number, and directories that only
        // look the part
        for p in ["/dev/null", "/dev/fd/x", "/dev/fd/01", "/dev/fd", "/dev", "/devices/1", "dev/1", "1"] {
            assert_eq!(descriptor(Path::new(p)), None, "{p}");
        }
        // ordinary files, however they are named or reached: in a
        // directory called dev or fd, through a link to a directory, by a
        // link, and a link to nothing, a name nothing has and a directory
        for p in ["dev/1", "fd/1", "real/1"] {
            fs::write(d.join(p), b"x").unwrap();
        }
        symlink("real", d.join("linked")).unwrap();
        symlink("fd/1", d.join("tofile")).unwrap();
        symlink("nothing", d.join("dangling")).unwrap();
        for p in ["dev/1", "fd/1", "linked/1", "tofile", "dangling", "new", "sub"] {
            assert_eq!(descriptor(&d.join(p)), None, "{p}");
        }
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn a_path_into_dev_or_proc_is_told_by_its_name_or_its_links() {
        use std::os::unix::fs::symlink;
        for p in ["/dev/stdout", "/dev/fd/1", "/dev/null"] {
            assert!(through_dev(Path::new(p)), "{p}");
        }
        #[cfg(target_os = "linux")]
        assert!(through_dev(Path::new("/proc/self/fd/1")));
        let d = std::env::temp_dir().join(format!("gabbro-stream-{}-dev", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(d.join("sub")).unwrap();
        // a link, a link to that link by a relative name from another
        // directory, and a name under a link to the directory
        symlink("/dev/stdout", d.join("out")).unwrap();
        symlink("../out", d.join("sub").join("chain")).unwrap();
        symlink("/dev", d.join("devices")).unwrap();
        for p in ["out", "sub/chain", "devices/null"] {
            assert!(through_dev(&d.join(p)), "{p}");
        }
        // a file, a link to it, a link to nothing, a name nothing has and
        // a directory
        fs::write(d.join("file"), b"x").unwrap();
        symlink("file", d.join("link")).unwrap();
        symlink("nothing", d.join("dangling")).unwrap();
        for p in ["file", "link", "dangling", "new", "sub"] {
            assert!(!through_dev(&d.join(p)), "{p}");
        }
        assert!(!through_dev(Path::new("new.arrows")));
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn plain_leaves_ordinary_paths() {
        for s in ["/data/x.rsf", "rel/x", "x"] {
            assert_eq!(plain(PathBuf::from(s)), Path::new(s));
        }
    }
}
