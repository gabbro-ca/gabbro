// where a split binary goes under GB_DATAPATH (ADR 0013): the mirror of
// the header's directory, home as myhome/, a windows drive as its letter.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of the GB_DATAPATH rules in src/libgb/file.c.

use std::path::{Component, Path, PathBuf, Prefix};



pub(crate) const HOME_TAG: &str = "myhome";

/// Where a binary for a header in the absolute, resolved directory `dir`
/// goes under GB_DATAPATH, relative to it (ADR 0013): `myhome/<rest>`
/// under the home directory, else the whole path without its root. A
/// Windows drive becomes its letter (`D:\data` -> `D/data`), and a share
/// `unc/<server>/<share>`, so the result is always relative and joining
/// it never replaces the root.
pub(crate) fn mirror_rel(dir: &Path, home: Option<&Path>) -> PathBuf {
    if let Some(rest) = home.and_then(|h| dir.strip_prefix(h).ok()) {
        return Path::new(HOME_TAG).join(rest);
    }
    let mut rel = PathBuf::new();
    for c in dir.components() {
        match c {
            Component::Prefix(p) => match p.kind() {
                Prefix::Disk(d) | Prefix::VerbatimDisk(d) => rel.push(char::from(d).to_ascii_uppercase().to_string()),
                Prefix::UNC(server, share) | Prefix::VerbatimUNC(server, share) => {
                    rel.push("unc");
                    rel.push(server);
                    rel.push(share);
                }
                Prefix::Verbatim(x) | Prefix::DeviceNS(x) => rel.push(x),
            },
            Component::Normal(n) => rel.push(n),
            Component::RootDir | Component::CurDir | Component::ParentDir => {}
        }
    }
    rel
}


#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(unix)]
    #[test]
    fn mirror_unix() {
        let home = Path::new("/home/me");
        assert_eq!(mirror_rel(Path::new("/home/me/proj/a"), Some(home)), Path::new("myhome/proj/a"));
        assert_eq!(mirror_rel(Path::new("/home/me"), Some(home)), Path::new("myhome"));
        assert_eq!(mirror_rel(Path::new("/data/survey"), Some(home)), Path::new("data/survey"));
        assert_eq!(mirror_rel(Path::new("/home/meet"), Some(home)), Path::new("home/meet"));
        assert_eq!(mirror_rel(Path::new("/"), None), Path::new(""));
    }

    #[cfg(windows)]
    #[test]
    fn mirror_windows() {
        let home = Path::new(r"\\?\C:\Users\me");
        assert_eq!(mirror_rel(Path::new(r"\\?\C:\Users\me\proj"), Some(home)), Path::new(r"myhome\proj"));
        assert_eq!(mirror_rel(Path::new(r"\\?\D:\data\survey"), Some(home)), Path::new(r"D\data\survey"));
        assert_eq!(mirror_rel(Path::new(r"d:\data"), None), Path::new(r"D\data"));
        assert_eq!(mirror_rel(Path::new(r"\\?\UNC\srv\share\x"), None), Path::new(r"unc\srv\share\x"));
        assert_eq!(mirror_rel(Path::new(r"\\srv\share\x"), None), Path::new(r"unc\srv\share\x"));
        for d in [r"\\?\D:\data", r"\\?\UNC\srv\share\x"] {
            assert!(mirror_rel(Path::new(d), None).is_relative());
        }
    }
}
