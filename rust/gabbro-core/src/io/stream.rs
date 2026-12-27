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

/// `path` names the file `f` has open; false when nothing is there. On
/// unix by device and inode from a stat, which opens nothing.
pub(crate) fn names(path: &Path, f: &File) -> bool {
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        match (fs::metadata(path), f.metadata()) {
            (Ok(x), Ok(y)) => x.dev() == y.dev() && x.ino() == y.ino(),
            _ => false,
        }
    }
    #[cfg(not(unix))]
    {
        match (
            Handle::from_path(path),
            f.try_clone().and_then(Handle::from_file),
        ) {
            (Ok(x), Ok(y)) => x == y,
            _ => false,
        }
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
            let (Ok(dir), Some(name)) = (fs::canonicalize(dir), p.file_name()) else {
                return None;
            };
            if holds_descriptors(&dir) {
                // digits and nothing else, as the systems read the name:
                // the number as it is written, or another spelling of it
                // that is there (macOS reads leading zeros, so /dev/fd/01
                // is descriptor 1; Linux has no such name)
                let name = name
                    .to_str()
                    .filter(|s| !s.is_empty() && s.bytes().all(|b| b.is_ascii_digit()))?;
                let n: i32 = name.parse().ok()?;
                return (n.to_string() == name || fs::symlink_metadata(dir.join(name)).is_ok())
                    .then_some(n);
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
    let Some(rest) = dir.to_str().and_then(|s| s.strip_prefix("/proc/")) else {
        return false;
    };
    let pid = std::process::id().to_string();
    let parts: Vec<&str> = rest.split('/').collect();
    matches!(parts.as_slice(), [p, "fd"] | [p, "task", _, "fd"] if *p == pid)
}

// the C library's fcntl, which reads a descriptor's flags (std has no
// call for them): whether it closes on exec, and how it was opened. the
// numbers are the same on Linux, macOS and the BSDs.
#[cfg(unix)]
unsafe extern "C" {
    fn fcntl(fd: std::ffi::c_int, cmd: std::ffi::c_int, ...) -> std::ffi::c_int;
}
#[cfg(unix)]
const F_GETFD: std::ffi::c_int = 1;
#[cfg(unix)]
const FD_CLOEXEC: std::ffi::c_int = 1;
#[cfg(unix)]
const F_GETFL: std::ffi::c_int = 3;
#[cfg(unix)]
const O_ACCMODE: std::ffi::c_int = 3;
#[cfg(unix)]
const O_RDONLY: std::ffi::c_int = 0;

/// `f`'s descriptor made as one a caller passed in is: without the
/// close-on-exec flag, which every file this program opens carries.
#[cfg(all(test, unix))]
pub(crate) fn passed_in(f: &File) -> i32 {
    use std::os::fd::AsRawFd;
    let n = f.as_raw_fd();
    // SAFETY: F_SETFD (2) sets the flags of a descriptor the test owns.
    assert_eq!(unsafe { fcntl(n, 2, 0) }, 0);
    n
}

/// Descriptor `n` of this process, which `path` names ([`descriptor`]),
/// duplicated (C's `dup`): the same open file, so what is written goes
/// where the descriptor stands (after what a `>>` kept) and nothing is
/// opened or emptied. Only a descriptor the caller passed in for writing
/// is taken. A number nothing was redirected to may be a file this run
/// opened itself (its own output, say), which closes on exec as every
/// file this program opens does and as no descriptor that came through
/// an exec can; and one passed for reading would fail at the first flush.
pub(crate) fn duplicate(n: i32, path: &Path) -> Result<File> {
    #[cfg(unix)]
    {
        use std::os::fd::BorrowedFd;
        // SAFETY: these two commands only read the flags of a descriptor,
        // and fail on a number that is not open.
        let (closes, mode) = unsafe { (fcntl(n, F_GETFD), fcntl(n, F_GETFL)) };
        if closes < 0 || mode < 0 {
            bail!(
                "cannot create '{}': descriptor {n} is not open",
                path.display()
            );
        }
        if closes & FD_CLOEXEC != 0 {
            bail!(
                "cannot create '{}': descriptor {n} is not one the caller passed in (this run opened it itself); pass \
                 one with a redirection, as in {n}>file",
                path.display()
            );
        }
        if mode & O_ACCMODE == O_RDONLY {
            bail!(
                "cannot create '{}': descriptor {n} is not open for writing; pass it with {n}>file or {n}>>file",
                path.display()
            );
        }
        // SAFETY: the descriptor is open (fcntl just read its flags) and
        // is only duplicated here, never read, written or closed; a number
        // closed since then fails the duplication and nothing else.
        let fd = unsafe { BorrowedFd::borrow_raw(n) };
        let own = fd
            .try_clone_to_owned()
            .map_err(|e| crate::Error::io(format!("cannot create '{}': {e}", path.display())))?;
        Ok(File::from(own))
    }
    #[cfg(not(unix))]
    {
        bail!(
            "cannot create '{}': this system names no descriptor {n}",
            path.display()
        )
    }
}

/// The path of the regular file `f` is open on, when it is one.
pub(crate) fn file_path(f: &File) -> Option<PathBuf> {
    if !f.metadata().is_ok_and(|m| m.is_file()) {
        return None;
    }
    f.path().ok().map(plain)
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

    #[cfg(unix)]
    #[test]
    fn a_descriptor_is_told_by_its_name_or_its_links_and_no_other_path_is() {
        use std::os::unix::fs::symlink;
        for (p, n) in [
            ("/dev/stdin", 0),
            ("/dev/stdout", 1),
            ("/dev/stderr", 2),
            ("/dev/fd/1", 1),
            ("/dev/fd/7", 7),
        ] {
            assert_eq!(descriptor(Path::new(p)), Some(n), "{p}");
        }
        #[cfg(target_os = "linux")]
        {
            let own = format!("/proc/{}/fd/3", std::process::id());
            for (p, n) in [
                ("/proc/self/fd/1", 1),
                ("/proc/thread-self/fd/2", 2),
                (own.as_str(), 3),
            ] {
                assert_eq!(descriptor(Path::new(p)), Some(n), "{p}");
            }
            // another process's descriptors, and an ordinary file in the
            // memory file system under /dev
            for p in ["/proc/1/fd/1", "/dev/shm/out.arrows"] {
                assert_eq!(descriptor(Path::new(p)), None, "{p}");
            }
        }
        let d =
            std::env::temp_dir().join(format!("gabbro-stream-{}-descriptor", std::process::id()));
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
        for (p, n) in [
            ("out", 1),
            ("sub/chain", 1),
            ("devices/stderr", 2),
            ("devices/fd/4", 4),
            ("three", 3),
        ] {
            assert_eq!(descriptor(&d.join(p)), Some(n), "{p}");
        }
        // a device, a name that is no number, and directories that only
        // look the part
        for p in [
            "/dev/null",
            "/dev/fd/x",
            "/dev/fd/+1",
            "/dev/fd/1 ",
            "/dev/fd/0x1",
            "/dev/fd",
            "/dev",
            "/devices/1",
            "dev/1",
            "1",
        ] {
            assert_eq!(descriptor(Path::new(p)), None, "{p}");
        }
        // the number in every spelling the system takes: macOS reads
        // leading zeros, and Linux has no such name
        for p in ["/dev/fd/01", "/dev/fd/0002"] {
            let n = p.rsplit('/').next().unwrap().parse().unwrap();
            assert_eq!(
                descriptor(Path::new(p)),
                cfg!(target_os = "macos").then_some(n),
                "{p}"
            );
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
        for p in [
            "dev/1", "fd/1", "linked/1", "tofile", "dangling", "new", "sub",
        ] {
            assert_eq!(descriptor(&d.join(p)), None, "{p}");
        }
        let _ = fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn only_a_descriptor_the_caller_passed_in_for_writing_is_duplicated() {
        use std::io::Write;
        use std::os::fd::AsRawFd;
        let d =
            std::env::temp_dir().join(format!("gabbro-stream-{}-duplicate", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        let p = d.join("x");
        fs::write(&p, b"held").unwrap();
        let name = |n: i32| PathBuf::from(format!("/dev/fd/{n}"));
        // a file this program opened closes on exec, which a descriptor
        // that came through an exec cannot: it is not the caller's
        let own = fs::OpenOptions::new().append(true).open(&p).unwrap();
        let n = own.as_raw_fd();
        assert_eq!(
            duplicate(n, &name(n)).unwrap_err().message(),
            format!(
                "cannot create '/dev/fd/{n}': descriptor {n} is not one the caller passed in (this run opened it \
                 itself); pass one with a redirection, as in {n}>file"
            )
        );
        // passed in for appending: what is written goes after what it held
        passed_in(&own);
        duplicate(n, &name(n)).unwrap().write_all(b" more").unwrap();
        assert_eq!(fs::read(&p).unwrap(), b"held more");
        // passed in for reading only, and for reading and writing
        let read = File::open(&p).unwrap();
        let n = passed_in(&read);
        assert_eq!(
            duplicate(n, &name(n)).unwrap_err().message(),
            format!(
                "cannot create '/dev/fd/{n}': descriptor {n} is not open for writing; pass it with {n}>file or {n}>>file"
            )
        );
        let both = fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open(&p)
            .unwrap();
        let n = passed_in(&both);
        assert!(duplicate(n, &name(n)).is_ok());
        // a number no descriptor has
        let e = duplicate(9999, &name(9999)).unwrap_err();
        assert_eq!(
            e.message(),
            "cannot create '/dev/fd/9999': descriptor 9999 is not open"
        );
        let _ = fs::remove_dir_all(&d);
    }

    #[test]
    fn plain_leaves_ordinary_paths() {
        for s in ["/data/x.rsf", "rel/x", "x"] {
            assert_eq!(plain(PathBuf::from(s)), Path::new(s));
        }
    }
}
