// free header keys through the gb binary, held to the rule that a header
// goes through a tool as it came.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

const GB: &str = env!("CARGO_BIN_EXE_gb");
const SEP: &[u8] = b"\x0c\x0c\x04";

/// The free keys of the test header, each as a header carries it: numbers
/// in the writer's spelling and in others, words, a zero-padded ID, a
/// decimal epoch, and two quoted values.
const KEYS: [&str; 22] = [
    "z=42",
    "t0=1362117600.123456789",
    "date=2013.10",
    "ver=1.10",
    "rev=1234e56",
    "sta=NAN",
    "x=2.0",
    "y=1e5",
    "q=inf",
    "w=nan",
    "big=1e20",
    "long=12345678901234567891",
    "id=007",
    "p=+5",
    "m=-0.0",
    "flag=y",
    "name=\"AB 01\"",
    "num=\"42\"",
    "key1=0.50",
    "key2=1.0",
    "key3=7",
    "key4=8",
];

/// A fresh, empty directory for one test, inside the target directory.
fn workdir(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join("header-keys").join(name);
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    d
}

/// gb in `dir`, with a home and cache directories of its own there.
fn gb(dir: &Path, args: &[&str]) -> Output {
    Command::new(GB)
        .args(args)
        .current_dir(dir)
        .env("HOME", dir.join("home"))
        .env("XDG_CACHE_HOME", dir.join("cache"))
        .env("LOCALAPPDATA", dir.join("appdata"))
        .output()
        .unwrap()
}

/// gb run to success.
fn ok(dir: &Path, args: &[&str]) {
    let o = gb(dir, args);
    assert!(o.status.success(), "gb {args:?} failed: {}", String::from_utf8_lossy(&o.stderr));
}

/// `h.rsf` in `dir`: four float samples under the test header, packed.
fn input(dir: &Path) {
    let mut v = format!("n1=4\nd1=0.004\no1=0\n{}\nesize=4\ndata_format=\"native_float\"\nin=\"stdin\"\n", KEYS.join("\n")).into_bytes();
    v.extend_from_slice(SEP);
    v.extend_from_slice(&[0u8; 16]);
    fs::write(dir.join("h.rsf"), v).unwrap();
}

/// The header text of an RSF file, line by line.
fn header(path: &Path) -> Vec<String> {
    let raw = fs::read(path).unwrap();
    let at = raw.windows(SEP.len()).position(|w| w == SEP).unwrap_or(raw.len());
    String::from_utf8(raw[..at].to_vec()).unwrap().lines().map(str::to_string).collect()
}

/// The free keys' lines of an RSF file a tool wrote: what comes after the
/// history lines and before the axes' keys.
fn free_keys(path: &Path) -> Vec<String> {
    header(path).into_iter().filter(|l| !l.starts_with('#')).take_while(|l| !l.starts_with("n1=")).collect()
}

#[test]
fn a_header_goes_through_two_passes_as_it_came() {
    let dir = workdir("two-passes");
    input(&dir);
    ok(&dir, &["cp", "h.rsf", "p1.rsf"]);
    ok(&dir, &["cp", "p1.rsf", "p2.rsf"]);
    assert_eq!(free_keys(&dir.join("p1.rsf")), KEYS);
    assert_eq!(free_keys(&dir.join("p2.rsf")), KEYS);
}
