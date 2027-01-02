// gb combine through the binary: every positional an input, standard
// input where a '-' names it, --with after them, and the refusals.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

const GB: &str = env!("CARGO_BIN_EXE_gb");

fn workdir(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR"))
        .join("combine")
        .join(name);
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    d
}

/// `gb args` in `dir`, with `stdin` on its standard input.
fn gb(dir: &Path, args: &[&str], stdin: &[u8]) -> Output {
    let mut c = Command::new(GB)
        .args(args)
        .current_dir(dir)
        .env("HOME", dir.join("home"))
        .env("XDG_CACHE_HOME", dir.join("cache"))
        .env("LOCALAPPDATA", dir.join("appdata"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    c.stdin.take().unwrap().write_all(stdin).unwrap();
    c.wait_with_output().unwrap()
}

fn ok(dir: &Path, args: &[&str]) {
    let o = gb(dir, args, b"");
    assert!(
        o.status.success(),
        "gb {args:?}: {}",
        String::from_utf8_lossy(&o.stderr)
    );
}

/// The one line `gb args` refuses with.
fn refusal(dir: &Path, args: &[&str]) -> String {
    let o = gb(dir, args, b"");
    assert!(!o.status.success(), "gb {args:?} ran");
    String::from_utf8_lossy(&o.stderr).trim_end().to_string()
}

/// The samples disfil prints of `file`, without the index.
fn values(dir: &Path, file: &str) -> String {
    let o = gb(dir, &["disfil", file], b"");
    assert!(o.status.success());
    String::from_utf8_lossy(&o.stdout)
        .split_whitespace()
        .skip(1)
        .collect::<Vec<_>>()
        .join(" ")
}

#[test]
fn every_positional_is_an_input_and_stdin_joins_where_a_dash_names_it() {
    let d = workdir("inputs");
    ok(&d, &["spike", "--n=1=3", "--mag=1", "-o", "a.rsf"]);
    ok(&d, &["spike", "--n=1=3", "--mag=4", "-o", "b.rsf"]);
    ok(
        &d,
        &["combine", "--scale=1,-1", "a.rsf", "b.rsf", "-o", "s.rsf"],
    );
    assert_eq!(values(&d, "s.rsf"), "-3 -3 -3");
    let b = fs::read(d.join("b.rsf")).unwrap();
    let o = gb(
        &d,
        &["combine", "--mode=div", "a.rsf", "-", "-o", "q.rsf"],
        &b,
    );
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    assert_eq!(values(&d, "q.rsf"), "0.25 0.25 0.25");
    // --with follows the positionals, and the history names every input
    ok(
        &d,
        &[
            "combine",
            "--mode=mul",
            "--add=1",
            "a.rsf",
            "--with=b.rsf",
            "-o",
            "m.rsf",
        ],
    );
    assert_eq!(values(&d, "m.rsf"), "10 10 10");
    let head = String::from_utf8_lossy(&fs::read(d.join("m.rsf")).unwrap()).into_owned();
    assert!(head.contains("# combine "), "{head}");
    assert!(head.contains("< a.rsf b.rsf"), "{head}");
}

#[test]
fn the_refusals() {
    let d = workdir("refusals");
    ok(&d, &["spike", "--n=1=3", "-o", "a.rsf"]);
    ok(&d, &["spike", "--n=1=4", "-o", "n.rsf"]);
    ok(&d, &["spike", "--n=1=3", "--d=1=0.5", "-o", "g.rsf"]);
    assert_eq!(
        refusal(&d, &["combine", "a.rsf", "n.rsf"]),
        "combine: input2 has n1=4, the frame has 3"
    );
    assert_eq!(
        refusal(&d, &["combine", "a.rsf", "a.rsf", "g.rsf"]),
        "combine: input3 has d1=0.5, the frame has 0.004"
    );
    assert_eq!(
        refusal(&d, &["combine", "a.rsf", "-", "-"]),
        "combine: standard input is named twice; it can be read once"
    );
    let e = refusal(&d, &["combine", "a.rsf", "n.rsf", "-o", "n.rsf"]);
    assert!(e.contains("output 'n.rsf' is also an input"), "{e}");
    assert_eq!(
        refusal(&d, &["combine", "--scale=1,2,3", "a.rsf", "a.rsf"]),
        "combine: --scale lists more than 2 entries"
    );
    ok(&d, &["spike", "--n=1=3", "-o", "i.rsf"]);
    ok(&d, &["dd", "--type=int", "i.rsf", "-o", "int.rsf"]);
    let int = fs::read(d.join("int.rsf")).unwrap();
    let o = gb(&d, &["combine", "a.rsf", "-"], &int);
    assert_eq!(
        String::from_utf8_lossy(&o.stderr).trim_end(),
        "combine: input2 (standard input) is int32, and a bound file must be float, double or complex; run dd first"
    );
    // the lists are read before any file is opened
    assert_eq!(
        refusal(&d, &["combine", "--scale=x", "missing.rsf"]),
        "combine: --scale: cannot parse 'x'"
    );
    let e = refusal(&d, &["chain", "a.rsf", "--", "combine", "--with=-"]);
    assert!(e.contains("reads --with=- from a file"), "{e}");
}

#[test]
fn a_shift_of_zero_turns_minus_zero_to_plus_zero_as_c_does() {
    let d = workdir("zero");
    ok(&d, &["spike", "--n=1=2", "--mag=1", "-o", "one.rsf"]);
    ok(
        &d,
        &["math", "--result=-0*input", "one.rsf", "-o", "mz.rsf"],
    );
    ok(
        &d,
        &["combine", "--mode=div", "one.rsf", "mz.rsf", "-o", "q.rsf"],
    );
    assert_eq!(values(&d, "q.rsf"), "inf inf");
}
