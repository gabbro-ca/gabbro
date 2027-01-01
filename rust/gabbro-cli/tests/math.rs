// gb math through the binary: a generated frame with a complex bound
// file, the output's type following the expression, and the refusals of
// the command line.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use gabbro_core::Dtype;
use gabbro_core::io::{Block, Reader, Source};

const GB: &str = env!("CARGO_BIN_EXE_gb");

fn workdir(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR"))
        .join("math")
        .join(name);
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    d
}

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

fn ok(dir: &Path, args: &[&str]) {
    let o = gb(dir, args);
    assert!(
        o.status.success(),
        "gb {args:?}: {}",
        String::from_utf8_lossy(&o.stderr)
    );
}

/// The one line `gb args` refuses with.
fn refusal(dir: &Path, args: &[&str]) -> String {
    let o = gb(dir, args);
    assert!(!o.status.success(), "gb {args:?} ran");
    String::from_utf8_lossy(&o.stderr).trim_end().to_string()
}

/// A file's type and samples.
fn read(path: &Path) -> (Dtype, Block) {
    let mut r = Reader::open(Some(path)).unwrap();
    let (meta, dtype) = (r.meta(), r.dtype());
    let mut bytes = vec![0u8; meta.counts().iter().product::<usize>() * dtype.size()];
    r.read(&mut bytes).unwrap();
    (dtype, Block::decode(dtype, &bytes))
}

#[test]
fn a_generated_frame_takes_a_complex_bound_file_and_writes_what_the_expression_makes() {
    let d = workdir("generated");
    ok(
        &d,
        &["spike", "--n=1=8", "--k=1=2", "--mag=2", "-o", "s.rsf"],
    );
    ok(&d, &["fft1", "s.rsf", "sp.rsf"]);
    let (dtype, sp) = read(&d.join("sp.rsf"));
    assert_eq!(dtype, Dtype::C32);
    let Block::C32(sp) = sp else { unreachable!() };
    // fft1 of 8 samples has 5 bins, on a frame of its own axis
    ok(
        &d,
        &[
            "math",
            "--n=1=5",
            "--d=1=1",
            "--bind=z=sp.rsf",
            "--result=z*x1",
            "c.rsf",
        ],
    );
    let (dtype, c) = read(&d.join("c.rsf"));
    assert_eq!(dtype, Dtype::C32);
    let Block::C32(c) = c else { unreachable!() };
    for (i, (c, z)) in c.iter().zip(&sp).enumerate() {
        let x = i as f64;
        assert_eq!(c.re, (f64::from(z.re) * x) as f32, "bin {i}");
        assert_eq!(c.im, (f64::from(z.im) * x) as f32, "bin {i}");
    }
    ok(&d, &["math", "--result=abs(input)^2", "sp.rsf", "p.rsf"]);
    let (dtype, p) = read(&d.join("p.rsf"));
    assert_eq!(dtype, Dtype::F32);
    let Block::F32(p) = p else { unreachable!() };
    for (p, z) in p.iter().zip(&sp) {
        let (re, im) = (f64::from(z.re), f64::from(z.im));
        assert_eq!(*p, re.hypot(im).powf(2.0) as f32);
    }
}

#[test]
fn the_command_line_is_refused_before_anything_is_written() {
    let d = workdir("refused");
    ok(&d, &["spike", "--n=1=3", "-o", "y.rsf"]);
    for (args, want) in [
        (
            &["math", "--n=1=3", "--result=input*2"][..],
            "math: the expression uses input but --n generates a frame without one",
        ),
        (
            &[
                "math",
                "--bind=q=y.rsf",
                "--result=input*q",
                "y.rsf",
                "q.rsf",
            ][..],
            "",
        ),
        (
            &[
                "math",
                "--bind=q=y.rsf",
                "--result=input*q",
                "q.rsf",
                "y.rsf",
            ][..],
            "math: output 'y.rsf' is also an input; a tool cannot read and overwrite one file. write to another name, then mv",
        ),
        (
            &["math", "--result=input", "--expr=input", "y.rsf"][..],
            "math: --result and --expr together; they are the same thing",
        ),
        (
            &["math", "y.rsf"][..],
            "math: --result names the expression and is required (--expr says the same)",
        ),
        (
            &["math", "--bind=q=y.rsf", "--result=input", "y.rsf"][..],
            "math: --bind=q: the expression has no file named q to bind",
        ),
        (
            &[
                "math",
                "--bind=q=y.rsf",
                "--bind=q=y.rsf",
                "--result=input*q",
                "y.rsf",
            ][..],
            "math: --bind names q twice",
        ),
    ] {
        if want.is_empty() {
            ok(&d, args);
        } else {
            assert_eq!(refusal(&d, args), want, "gb {args:?}");
        }
    }
    let bad = refusal(&d, &["math", "--bind=x2=y.rsf", "--result=input", "y.rsf"]);
    assert!(
        bad.contains("the expression gives it its own meaning"),
        "{bad}"
    );
}
