// round trips through the gb binary: where an RSF output's binary goes,
// redirected and piped standard streams, same-file refusals, and cleanup on
// failure. written to run unchanged on linux, macos and windows.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fs::{self, File};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};

use gabbro_core::io::rsf::{Dict, parse};

const GB: &str = env!("CARGO_BIN_EXE_gb");
const GABBRO: &str = env!("CARGO_BIN_EXE_gabbro");
const SEP: &[u8] = b"\x0c\x0c\x04";
const N1: usize = 4;
const N2: usize = 3;

/// A fresh, empty directory for one test, inside the target directory.
fn workdir(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR"))
        .join("roundtrip")
        .join(name);
    let _ = fs::remove_dir_all(&d);
    fs::create_dir_all(&d).unwrap();
    d
}

/// The test samples, trace by trace: sample i of trace j is 10 j + i.
fn samples() -> Vec<f32> {
    (0..N2)
        .flat_map(|j| (0..N1).map(move |i| (10 * j + i) as f32))
        .collect()
}

/// A packed RSF file of `samples()`, n1=4 by n2=3.
fn packed(data: &[f32]) -> Vec<u8> {
    let mut v = format!("n1={N1}\nn2={N2}\nd1=0.004\ndata_format=\"native_float\"\nin=\"stdin\"\n")
        .into_bytes();
    v.extend_from_slice(SEP);
    data.iter()
        .for_each(|x| v.extend_from_slice(&x.to_ne_bytes()));
    v
}

/// gb in `dir`, with a home and cache directories of its own there, and a
/// GB_DATAPATH it must ignore (dp/ stays empty in every test).
fn gb(dir: &Path, args: &[&str]) -> Command {
    gb_as(GB, dir, args)
}

/// As `gb(dir, ..)`, but run as the binary `bin` (`GB` or `GABBRO`).
fn gb_as(bin: &str, dir: &Path, args: &[&str]) -> Command {
    let mut c = Command::new(bin);
    c.args(args)
        .current_dir(dir)
        .env("GB_DATAPATH", dir.join("dp"))
        .env("HOME", dir.join("home"))
        .env("XDG_CACHE_HOME", dir.join("cache"))
        .env("LOCALAPPDATA", dir.join("appdata"));
    c
}

/// gabbro and gb are one program under two names (ADR 0078): the same
/// output from the same call, and each names itself in its usage line.
#[test]
fn gabbro_and_gb_are_one_program() {
    let dir = workdir("two-names");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let mut made = Vec::new();
    for (bin, name) in [(GB, "gb"), (GABBRO, "gabbro")] {
        let out = format!("{name}.rsf");
        let o = gb_as(bin, &dir, &["transp", "in.rsf", &format!("--out={out}")])
            .output()
            .unwrap();
        assert!(
            o.status.success(),
            "{name} transp failed: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        made.push(fs::read(dir.join(&out)).unwrap());
        let help = gb_as(bin, &dir, &["window", "--help"]).output().unwrap();
        let text = String::from_utf8_lossy(&help.stdout);
        assert!(
            text.contains(&format!("Usage: {name}")),
            "{name}'s help should name {name}:\n{text}"
        );
    }
    assert_eq!(
        made[0], made[1],
        "gb and gabbro should write the same bytes"
    );
}

/// Where a split binary goes with no directory named, for `gb(dir, ..)`:
/// gabbro/rsf in the system's per-user cache directory.
fn cache_root(dir: &Path) -> PathBuf {
    let cache = if cfg!(windows) {
        dir.join("appdata")
    } else if cfg!(target_os = "macos") {
        dir.join("home").join("Library").join("Caches")
    } else {
        dir.join("cache")
    };
    cache.join("gabbro").join("rsf")
}

fn ok(o: Output) -> Output {
    assert!(
        o.status.success(),
        "gb failed: {}",
        String::from_utf8_lossy(&o.stderr)
    );
    o
}

/// The header part of an RSF file and the binary it points at: the inline
/// bytes for a packed file, else the file named by its last `in=`.
fn read_rsf(path: &Path) -> (String, PathBuf, Vec<f32>) {
    let raw = fs::read(path).unwrap();
    let (hdr, bin_path, bin) = match raw.windows(3).position(|w| w == SEP) {
        Some(k) => (
            String::from_utf8_lossy(&raw[..k]).into_owned(),
            PathBuf::from("stdin"),
            raw[k + 3..].to_vec(),
        ),
        None => {
            let hdr = String::from_utf8_lossy(&raw).into_owned();
            // the header grammar (quoting, last value wins) is the core's;
            // a relative in= is relative to the header's own directory
            let mut dict = Dict::new();
            parse(&mut dict, &raw).unwrap();
            let p = path
                .parent()
                .unwrap()
                .join(dict.get("in").expect("an in= key"));
            let bin =
                fs::read(&p).unwrap_or_else(|e| panic!("cannot read binary {}: {e}", p.display()));
            (hdr, p, bin)
        }
    };
    let data = bin
        .as_chunks::<4>()
        .0
        .iter()
        .map(|&c| f32::from_ne_bytes(c))
        .collect();
    (hdr, bin_path, data)
}

/// The binary a header names is under the scratch directory `root`, and
/// named by an ordinary path (never Windows' verbatim `\\?\` form, which
/// other programs reading the header can't use).
fn assert_under(bin: &Path, root: &Path) {
    assert!(
        !bin.to_string_lossy().starts_with(r"\\?\"),
        "in= is a verbatim path: {}",
        bin.display()
    );
    let (b, root) = (
        fs::canonicalize(bin).unwrap(),
        fs::canonicalize(root).unwrap(),
    );
    assert!(
        b.starts_with(&root),
        "binary {} is not under {}",
        b.display(),
        root.display()
    );
}

fn transposed(d: &[f32]) -> Vec<f32> {
    (0..N1)
        .flat_map(|i| (0..N2).map(move |j| d[j * N1 + i]))
        .collect()
}

/// Every file left under a directory, recursively.
fn files_under(d: &Path) -> Vec<PathBuf> {
    let mut out = Vec::new();
    if let Ok(rd) = fs::read_dir(d) {
        for e in rd.flatten() {
            let p = e.path();
            if p.is_dir() {
                out.extend(files_under(&p))
            } else {
                out.push(p)
            }
        }
    }
    out
}

#[test]
fn a_named_output_is_packed_whatever_gb_datapath_says() {
    let dir = workdir("named");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["window", "--n=1=2", "in.rsf", "out.rsf"])
        .output()
        .unwrap());

    let (hdr, bin, data) = read_rsf(&dir.join("out.rsf"));
    assert_eq!(
        bin,
        Path::new("stdin"),
        "a named output should be packed:\n{hdr}"
    );
    let want: Vec<f32> = samples().chunks(N1).flat_map(|t| t[..2].to_vec()).collect();
    assert_eq!(data, want);
    assert!(
        files_under(&dir.join("dp")).is_empty(),
        "GB_DATAPATH is not read"
    );
    assert!(files_under(&cache_root(&dir)).is_empty());
}

#[test]
fn rsf_datapath_splits_under_the_directory_it_names() {
    let dir = workdir("named_root");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    // a relative directory is the working directory's, made if missing
    ok(gb(
        &dir,
        &[
            "window",
            "--n=1=2",
            "--rsf-absdatapath=scratch",
            "in.rsf",
            "out.rsf",
        ],
    )
    .output()
    .unwrap());

    let (_, bin, data) = read_rsf(&dir.join("out.rsf"));
    assert_under(&bin, &dir.join("scratch"));
    assert!(bin.to_string_lossy().ends_with("out.rsf@"));
    let want: Vec<f32> = samples().chunks(N1).flat_map(|t| t[..2].to_vec()).collect();
    assert_eq!(data, want);
    assert!(files_under(&dir.join("dp")).is_empty());
}

#[test]
fn datapath_alone_splits_under_the_user_cache_directory() {
    let dir = workdir("cache_root");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(
        gb(&dir, &["transp", "--rsf-absdatapath", "in.rsf", "out.rsf"])
            .output()
            .unwrap(),
    );

    let (_, bin, data) = read_rsf(&dir.join("out.rsf"));
    assert_under(&bin, &cache_root(&dir));
    assert_eq!(data, transposed(&samples()));
    assert!(files_under(&dir.join("dp")).is_empty());
}

#[test]
fn redirected_stdout_splits_under_the_directory_named() {
    let dir = workdir("redirect");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let out = File::create(dir.join("out.rsf")).unwrap();
    ok(gb(
        &dir,
        &[
            "transp",
            "--format=rsf",
            "--rsf-absdatapath=scratch",
            "in.rsf",
        ],
    )
    .stdout(out)
    .output()
    .unwrap());

    let (_, bin, data) = read_rsf(&dir.join("out.rsf"));
    assert_under(&bin, &dir.join("scratch"));
    assert_eq!(data, transposed(&samples()));

    // the name stdout happens to point at doesn't pick the format
    let out = File::create(dir.join("guess.rsf")).unwrap();
    ok(gb(&dir, &["transp", "in.rsf"])
        .stdout(out)
        .output()
        .unwrap());
    assert_eq!(&fs::read(dir.join("guess.rsf")).unwrap()[..4], &[0xff; 4]);
}

#[test]
fn redirected_stdin_reads_a_split_input() {
    // a split input on stdin: its relative in= resolves against the file
    // behind stdin, not the working directory
    let dir = workdir("stdin");
    fs::create_dir_all(dir.join("sub")).unwrap();
    let mut hdr =
        format!("n1={N1}\nn2={N2}\ndata_format=\"native_float\"\nin=\"in.rsf@\"\n").into_bytes();
    hdr.push(b'\n');
    fs::write(dir.join("sub").join("in.rsf"), hdr).unwrap();
    let bin: Vec<u8> = samples().iter().flat_map(|x| x.to_ne_bytes()).collect();
    fs::write(dir.join("sub").join("in.rsf@"), bin).unwrap();

    let inp = File::open(dir.join("sub").join("in.rsf")).unwrap();
    let o = ok(gb(&dir, &["transp", "--format=rsf"])
        .stdin(inp)
        .output()
        .unwrap());
    fs::write(dir.join("out.rsf"), o.stdout).unwrap();
    assert_eq!(read_rsf(&dir.join("out.rsf")).2, transposed(&samples()));
}

#[test]
fn an_rsf_pipe_is_packed() {
    let dir = workdir("pipe");
    let mut child = gb(&dir, &["transp", "--format=rsf"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(&packed(&samples()))
        .unwrap();
    let o = ok(child.wait_with_output().unwrap());
    fs::write(dir.join("out.rsf"), &o.stdout).unwrap();
    let (hdr, bin, data) = read_rsf(&dir.join("out.rsf"));
    assert_eq!(
        bin,
        Path::new("stdin"),
        "a pipe should get a packed file:\n{hdr}"
    );
    assert_eq!(data, transposed(&samples()));
    assert!(files_under(&dir.join("dp")).is_empty());
}

#[test]
fn packed_and_beside() {
    let dir = workdir("layouts");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["transp", "in.rsf", "a.rsf"]).output().unwrap());
    ok(gb(&dir, &["transp", "--rsf-reldatapath", "a.rsf", "b.rsf"])
        .output()
        .unwrap());
    let (_, bin_a, a) = read_rsf(&dir.join("a.rsf"));
    assert_eq!(bin_a, Path::new("stdin"));
    assert_eq!(a, transposed(&samples()));
    // twice transposed is the input again, and the binary sits beside
    let (_, _, b) = read_rsf(&dir.join("b.rsf"));
    assert!(dir.join("b.rsf@").is_file());
    assert_eq!(b, samples());
}

#[test]
fn refuses_to_overwrite_its_input() {
    let dir = workdir("same");
    let bytes = packed(&samples());
    fs::write(dir.join("in.rsf"), &bytes).unwrap();

    let o = gb(&dir, &["transp", "in.rsf", "-o", "in.rsf"])
        .output()
        .unwrap();
    assert!(!o.status.success());
    // the same file reached through stdin
    let inp = File::open(dir.join("in.rsf")).unwrap();
    let o = gb(&dir, &["transp", "-o", "in.rsf"])
        .stdin(inp)
        .output()
        .unwrap();
    assert!(!o.status.success());
    assert_eq!(fs::read(dir.join("in.rsf")).unwrap(), bytes);
}

/// A side input's RSF binary is held as an input's is: neither the
/// output nor a side output may be written over it.
#[test]
fn a_side_inputs_binary_is_never_written_over() {
    let dir = workdir("side-binary");
    fs::create_dir_all(dir.join("dd")).unwrap();
    fs::create_dir_all(dir.join("sub")).unwrap();
    ok(gb(
        &dir,
        &["spike", "--n=1=4", "--n=2=2", "--n=3=5", "--out=in.rsf"],
    )
    .output()
    .unwrap());
    let drop: Vec<u8> = [0i32, 1].iter().flat_map(|v| v.to_ne_bytes()).collect();
    fs::write(dir.join("dd/kk.rsf@"), &drop).unwrap();
    fs::write(
        dir.join("kk.rsf"),
        "n1=2\nin=\"dd/kk.rsf@\"\ndata_format=\"native_int\"\nesize=4\n",
    )
    .unwrap();
    for args in [
        [
            "winselect",
            "in.rsf",
            "--drop=kk.rsf",
            "--rmsout=sub/kk.rsf",
            "--rsf-reldatapath=../dd",
            "--out=o.rsf",
        ],
        [
            "winselect",
            "in.rsf",
            "--drop=kk.rsf",
            "--keep=60",
            "--rsf-reldatapath=../dd",
            "--out=sub/kk.rsf",
        ],
    ] {
        let o = gb(&dir, &args).output().unwrap();
        assert!(!o.status.success(), "{args:?}");
        assert!(
            String::from_utf8_lossy(&o.stderr).contains("is also an input"),
            "{}",
            String::from_utf8_lossy(&o.stderr)
        );
        assert_eq!(fs::read(dir.join("dd/kk.rsf@")).unwrap(), drop, "{args:?}");
    }
}

/// A gather (50 samples by 4 traces) and the side files every tool with a
/// side input reads, each an RSF header in `dir` with its binary in
/// `dir/dd`: offsets `x.rsf`, velocities `vel.rsf`, and a dip field
/// `dip.rsf` of the gather's shape.
fn side_inputs(dir: &Path) {
    fs::create_dir_all(dir.join("dd")).unwrap();
    fs::create_dir_all(dir.join("sub")).unwrap();
    let gather = ["--n=1=50", "--d=1=0.004", "--n=2=4", "--d=2=100"];
    ok(gb(
        dir,
        &[&["spike", "--k=1=20", "--out=in.rsf"][..], &gather].concat(),
    )
    .output()
    .unwrap());
    ok(gb(
        dir,
        &[
            &["spike", "--mag=0", "--out=dip.rsf", "--rsf-reldatapath=dd"][..],
            &gather,
        ]
        .concat(),
    )
    .output()
    .unwrap());
    for (name, v) in [
        ("x.rsf", vec![100.0f32, 200.0, 300.0, 400.0]),
        ("vel.rsf", vec![2000.0; 50]),
    ] {
        fs::write(
            dir.join("dd").join(format!("{name}@")),
            v.iter().flat_map(|x| x.to_ne_bytes()).collect::<Vec<_>>(),
        )
        .unwrap();
        let h = format!(
            "n1={} d1=0.004\nin=\"dd/{name}@\"\ndata_format=\"native_float\"\nesize=4\n",
            v.len()
        );
        fs::write(dir.join(name), h).unwrap();
    }
}

/// Every tool with a side input, as `(call, the side's option, its file)`.
const SIDE_CALLS: &[(&[&str], &str, &str)] = &[
    (&["mutter", "in.rsf", "--v0=2000"], "x", "x.rsf"),
    (
        &["slant", "in.rsf", "--p0=0", "--dp=0.0001", "--np=3"],
        "x",
        "x.rsf",
    ),
    (&["nmo", "in.rsf", "--v=2000"], "x", "x.rsf"),
    (&["nmo", "in.rsf"], "vel", "vel.rsf"),
    (&["inmo", "in.rsf", "--v=2000"], "x", "x.rsf"),
    (&["inmo", "in.rsf"], "vel", "vel.rsf"),
    (
        &["velan", "in.rsf", "--v0=1500", "--dv=100", "--nv=5"],
        "x",
        "x.rsf",
    ),
    (&["pwd", "in.rsf"], "dip", "dip.rsf"),
    (&["pwsmooth", "in.rsf", "--rect=2"], "dip", "dip.rsf"),
];

/// No tool writes its output over the binary of a file a side option
/// reads, wherever that binary is: here an output in sub/ whose datapath
/// is the side file's directory.
#[test]
fn no_tool_writes_over_a_side_inputs_binary() {
    let dir = workdir("side-binary-every");
    side_inputs(&dir);
    for &(call, key, file) in SIDE_CALLS {
        let side = format!("--{key}={file}");
        let to = format!("--out=sub/{file}");
        let args = [call, &[&side, &to, "--rsf-reldatapath=../dd"]].concat();
        let keep = fs::read(dir.join("dd").join(format!("{file}@"))).unwrap();
        // the plain call runs, so the refusal below is the rule's
        ok(gb(&dir, &[call, &[side.as_str(), "--out=o.rsf"]].concat())
            .output()
            .unwrap());
        let o = gb(&dir, &args).output().unwrap();
        assert!(!o.status.success(), "{args:?}");
        assert!(
            String::from_utf8_lossy(&o.stderr).contains("is also an input"),
            "{args:?}: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        assert_eq!(
            fs::read(dir.join("dd").join(format!("{file}@"))).unwrap(),
            keep,
            "{args:?}"
        );
    }
}

/// The packed bytes of the RSF file `name` in `dir`, as a pipe carries it.
#[cfg(unix)]
fn packed_bytes(dir: &Path, name: &str) -> Vec<u8> {
    ok(gb(dir, &["cp", name]).output().unwrap()).stdout
}

/// `c` run to its end, or killed and failed after a minute: a side read
/// that waits on a pipe hangs.
#[cfg(unix)]
fn within_a_minute(mut c: Command, what: &str) -> Output {
    let mut child = c.stderr(Stdio::piped()).spawn().unwrap();
    let start = std::time::Instant::now();
    while child.try_wait().unwrap().is_none() {
        if start.elapsed() > std::time::Duration::from_secs(60) {
            child.kill().unwrap();
            panic!("{what} hung");
        }
        std::thread::sleep(std::time::Duration::from_millis(20));
    }
    child.wait_with_output().unwrap()
}

/// A named pipe as a side input is read once, by the tool's side read: a
/// check that opened it first would wait for a writer or take its bytes.
/// So is standard input named as /dev/stdin.
#[cfg(unix)]
#[test]
fn a_side_input_may_be_a_named_pipe_or_standard_input() {
    let dir = workdir("side-fifo");
    side_inputs(&dir);
    for &(call, key, file) in SIDE_CALLS {
        // the samples: the history line names the file the side was read from
        ok(gb(
            &dir,
            &[call, &[&format!("--{key}={file}"), "--out=want.rsf"]].concat(),
        )
        .output()
        .unwrap());
        let want = read_rsf(&dir.join("want.rsf")).2;
        let bytes = packed_bytes(&dir, file);
        // a named pipe
        let fifo = dir.join("side.fifo");
        let _ = fs::remove_file(&fifo);
        assert!(
            Command::new("mkfifo")
                .arg(&fifo)
                .status()
                .unwrap()
                .success()
        );
        let writer = {
            let (fifo, bytes) = (fifo.clone(), bytes.clone());
            std::thread::spawn(move || {
                let _ = File::create(fifo).and_then(|mut f| f.write_all(&bytes));
            })
        };
        let on_fifo = format!("--{key}=side.fifo");
        let args = [call, &[on_fifo.as_str()]].concat();
        let o = within_a_minute(
            gb(&dir, &[&args[..], &["--out=got.rsf"]].concat()),
            &format!("{args:?}"),
        );
        writer.join().unwrap();
        assert!(
            o.status.success(),
            "{args:?}: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        assert_eq!(read_rsf(&dir.join("got.rsf")).2, want, "{args:?}");
        // standard input, a pipe, named as /dev/stdin
        let side = format!("--{key}=/dev/stdin");
        let mut child = gb(&dir, &[call, &[side.as_str(), "--out=got.rsf"]].concat())
            .stdin(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        let mut pipe = child.stdin.take().unwrap();
        let feed = std::thread::spawn(move || {
            let _ = pipe.write_all(&bytes);
        });
        let o = child.wait_with_output().unwrap();
        feed.join().unwrap();
        assert!(
            o.status.success(),
            "{call:?} {side}: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        assert_eq!(read_rsf(&dir.join("got.rsf")).2, want, "{call:?} {side}");
    }
}

/// A named pipe as a side output beside a redirected standard output is
/// written, not opened by the check that it is not the output.
#[cfg(unix)]
#[test]
fn a_side_output_may_be_a_named_pipe() {
    let dir = workdir("side-out-fifo");
    ok(gb(
        &dir,
        &["spike", "--n=1=4", "--n=2=2", "--n=3=5", "--out=in.rsf"],
    )
    .output()
    .unwrap());
    let fifo = dir.join("r.fifo");
    assert!(
        Command::new("mkfifo")
            .arg(&fifo)
            .status()
            .unwrap()
            .success()
    );
    let reader = std::thread::spawn(move || fs::read(fifo).unwrap());
    let mut c = gb(&dir, &["winselect", "in.rsf", "--rmsout=r.fifo"]);
    c.stdout(File::create(dir.join("o.rsf")).unwrap());
    let o = within_a_minute(c, "winselect --rmsout=r.fifo");
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    assert!(!reader.join().unwrap().is_empty());
}

/// A side output may not be the file standard output, the output, is
/// redirected to.
#[test]
fn a_side_output_is_not_the_redirected_stdout() {
    let dir = workdir("side-stdout");
    ok(gb(
        &dir,
        &["spike", "--n=1=4", "--n=2=2", "--n=3=5", "--out=in.rsf"],
    )
    .output()
    .unwrap());
    let to = File::create(dir.join("s.arrows")).unwrap();
    let o = gb(&dir, &["winselect", "in.rsf", "--rmsout=s.arrows"])
        .stdout(to)
        .output()
        .unwrap();
    assert!(!o.status.success());
    assert!(
        String::from_utf8_lossy(&o.stderr)
            .contains("--rmsout='s.arrows' is also an input or the output")
    );
    // nor standard output by its own name, redirected or piped
    #[cfg(unix)]
    for to in [
        Stdio::from(File::create(dir.join("t.rsf")).unwrap()),
        Stdio::piped(),
    ] {
        let o = gb(
            &dir,
            &[
                "winselect",
                "in.rsf",
                "--format=rsf",
                "--keepout=/dev/stdout",
            ],
        )
        .stdout(to)
        .output()
        .unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success()
                && err.contains("--keepout='/dev/stdout' is also an input or the output"),
            "{err}"
        );
    }
}

/// A side output whose samples are not float has no xdr or ascii form:
/// under --rsf-form it is refused naming its option before any sample is
/// read (the inputs here are pipes that end early, which a read would
/// say first), and nothing is written. Named as a store, which has no
/// form, it is written beside the output in its form.
#[test]
fn a_side_output_the_form_cannot_spell_is_refused_before_any_work() {
    let dir = workdir("side-form");
    // five windows of 2 by 2 floats in the header and three in the pipe
    let mut float =
        b"n1=2\nn2=2\nn3=5\nd1=0.004\ndata_format=\"native_float\"\nin=\"stdin\"\n".to_vec();
    float.extend_from_slice(SEP);
    (0..12).for_each(|i| float.extend_from_slice(&(i as f32).to_ne_bytes()));
    ok(gb(
        &dir,
        &[
            "spike",
            "--n=1=2",
            "--d=1=0.004",
            "--n=2=2",
            "--n=3=5",
            "--out=g.rsf",
        ],
    )
    .output()
    .unwrap());
    let calls: [(&[&str], &str, &str); 2] = [
        (
            &["winselect", "--keep=60", "--keepout=side.rsf"],
            "keepout",
            "int32",
        ),
        (
            &["matchfilter", "--green=g.rsf", "--specout=side.rsf"],
            "specout",
            "complex64",
        ),
    ];
    for form in ["xdr", "ascii"] {
        let as_form = format!("--rsf-form={form}");
        for (call, key, holds) in calls {
            let args = [call, &[as_form.as_str(), "--out=o.rsf"]].concat();
            let mut child = gb(&dir, &args)
                .stdin(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .unwrap();
            // refused before a read, so the pipe may close under the write
            let _ = child.stdin.take().unwrap().write_all(&float);
            let o = child.wait_with_output().unwrap();
            let err = String::from_utf8_lossy(&o.stderr);
            let said = format!(
                "--{key}='side.rsf' would hold {holds} samples, and an RSF {form} binary holds float samples only"
            );
            assert!(
                !o.status.success() && err.contains(&said),
                "{args:?}: {err}"
            );
            assert!(
                !dir.join("o.rsf").exists() && !dir.join("side.rsf").exists(),
                "{args:?}"
            );
        }
    }
    // a store has no form: the side output is written, and the output is xdr
    ok(gb(
        &dir,
        &[
            "spike",
            "--n=1=2",
            "--d=1=0.004",
            "--n=2=2",
            "--n=3=5",
            "--out=in.rsf",
        ],
    )
    .output()
    .unwrap());
    for call in [
        &["winselect", "in.rsf", "--keep=60", "--keepout=side.zarr"][..],
        &[
            "matchfilter",
            "in.rsf",
            "--green=g.rsf",
            "--specout=side.zarr",
        ],
    ] {
        let _ = fs::remove_dir_all(dir.join("side.zarr"));
        ok(
            gb(&dir, &[call, &["--rsf-form=xdr", "--out=o.rsf"]].concat())
                .output()
                .unwrap(),
        );
        assert!(dir.join("side.zarr/zarr.json").is_file(), "{call:?}");
        assert!(
            read_rsf(&dir.join("o.rsf"))
                .0
                .contains("data_format=\"xdr_float\""),
            "{call:?}"
        );
    }
}

/// winselect, firstmotion and histogram make their output once the input
/// is read, and what its options cannot give is refused before that:
/// samples the form has no spelling for, and a form or a datapath on an
/// output that is not RSF. The inputs here are pipes that end early,
/// which a read would say first, and nothing is written: not winselect's
/// --rmsout either, which holds the output's type and so falls with it.
#[test]
fn an_output_its_options_cannot_give_is_refused_before_the_input_is_read() {
    let dir = workdir("output-options-early");
    let short = |shape: &str, format: &str, bytes: Vec<u8>| {
        let mut v =
            format!("{shape}d1=0.004\ndata_format=\"{format}\"\nin=\"stdin\"\n").into_bytes();
        v.extend_from_slice(SEP);
        v.extend_from_slice(&bytes);
        v
    };
    // five windows of 2 by 2 doubles in the header and three in the pipe
    let windows = short(
        "n1=2\nn2=2\nn3=5\n",
        "native_double",
        (0..12).flat_map(|i| (i as f64).to_ne_bytes()).collect(),
    );
    // four traces of 50 floats in the header and one in the pipe
    let record = short(
        "n1=50\nn2=4\n",
        "native_float",
        (0..50).flat_map(|i| (i as f32).to_ne_bytes()).collect(),
    );
    one_pick(&dir);
    // each with the type its output holds: the input's, the labels' and the counts'
    let tools: [(&[&str], &[u8], &str); 3] = [
        (
            &["winselect", "--keep=60", "--rmsout=side.rsf"],
            &windows,
            "float64",
        ),
        (
            &[
                "firstmotion",
                "--picks=pk.rsf",
                "--events=ev.rsf",
                "--up=1",
                "--polout=side.rsf",
            ],
            &record,
            "float64",
        ),
        (
            &["histogram", "--n1=4", "--min=0", "--max=50"],
            &record,
            "int32",
        ),
    ];
    for (tool, input, holds) in tools {
        let unspelled = format!("an RSF xdr binary holds float samples only, not {holds}");
        let refused: [(&[&str], &str); 3] = [
            (&["--rsf-form=xdr", "--out=o.rsf"], &unspelled),
            (
                &["--rsf-form=ascii", "--out=o.zarr"],
                "a zarr store has no RSF form",
            ),
            (
                &["--rsf-reldatapath", "--out=o.zarr"],
                "o.zarr is a zarr store, which has no RSF datapath",
            ),
        ];
        for (opts, said) in refused {
            let args = [tool, opts].concat();
            let mut child = gb(&dir, &args)
                .stdin(Stdio::piped())
                .stderr(Stdio::piped())
                .spawn()
                .unwrap();
            // refused before a read, so the pipe may close under the write
            let _ = child.stdin.take().unwrap().write_all(input);
            let o = child.wait_with_output().unwrap();
            let err = String::from_utf8_lossy(&o.stderr);
            assert!(
                !o.status.success() && err.contains(said) && !err.contains("ended early"),
                "{args:?}: {err}"
            );
            assert!(
                ["o.rsf", "o.zarr", "side.rsf"]
                    .iter()
                    .all(|f| !dir.join(f).exists()),
                "{args:?}"
            );
        }
    }
}

/// correlate and convolve take their second input by position, as C
/// does, or by --with= and --filter=. Beside the option a second file is
/// refused: C reads it as the second input, and taken as the output it
/// would be written over. The output then goes by --out, and the
/// samples are those of the call by position.
#[test]
fn a_second_file_beside_a_named_second_input_is_refused_not_written_over() {
    let dir = workdir("second-input-both-ways");
    ok(gb(
        &dir,
        &[
            "spike",
            "--n=1=16",
            "--d=1=0.004",
            "--n=2=2",
            "--k=1=4",
            "--out=a.rsf",
        ],
    )
    .output()
    .unwrap());
    ok(gb(
        &dir,
        &["spike", "--n=1=16", "--d=1=0.004", "--k=1=6", "--out=b.rsf"],
    )
    .output()
    .unwrap());
    ok(gb(
        &dir,
        &["spike", "--n=1=16", "--d=1=0.004", "--k=1=9", "--out=c.rsf"],
    )
    .output()
    .unwrap());
    let keep = fs::read(dir.join("b.rsf")).unwrap();
    for (tool, key) in [("correlate", "with"), ("convolve", "filter")] {
        let named = format!("--{key}=c.rsf");
        let calls: [&[&str]; 3] = [
            &[tool, "a.rsf", "b.rsf", &named],
            &[tool, "a.rsf", "b.rsf", "o.rsf", &named],
            &[tool, "a.rsf", "b.rsf", &named, "--out=o.rsf"],
        ];
        for args in calls {
            let o = gb(&dir, args).output().unwrap();
            let err = String::from_utf8_lossy(&o.stderr);
            let said = err.contains("'b.rsf' is one file too many")
                && err.contains(&format!("--{key} names"));
            assert!(!o.status.success() && said, "{args:?}: {err}");
            assert_eq!(fs::read(dir.join("b.rsf")).unwrap(), keep, "{args:?}");
            assert!(!dir.join("o.rsf").exists(), "{args:?}");
        }
        ok(gb(&dir, &[tool, "a.rsf", &named, "--out=named.rsf"])
            .output()
            .unwrap());
        ok(gb(&dir, &[tool, "a.rsf", "c.rsf", "placed.rsf"])
            .output()
            .unwrap());
        assert_eq!(
            read_rsf(&dir.join("named.rsf")).2,
            read_rsf(&dir.join("placed.rsf")).2,
            "{tool}"
        );
    }
}

/// eventmask's --maskout named as a store or an arrow stream is written
/// whatever datapath or form the call gives its RSF output, as every
/// other side output is (neither has a datapath or a form), and one
/// named .rsf takes both.
#[test]
fn eventmask_writes_its_masks_to_a_store_or_a_stream_beside_an_rsf_output_with_a_datapath_or_a_form()
 {
    let dir = workdir("eventmask-maskout");
    ok(gb(
        &dir,
        &[
            "spike",
            "--n=1=64",
            "--d=1=0.004",
            "--n=2=3",
            "--n=3=4",
            "--k=1=20",
            "--out=in.rsf",
        ],
    )
    .output()
    .unwrap());
    let masks_of =
        |name: &str| ok(gb(&dir, &["cp", name, "--format=rsf"]).output().unwrap()).stdout;
    ok(gb(
        &dir,
        &[
            "eventmask",
            "in.rsf",
            "--len=8",
            "--out=o.rsf",
            "--maskout=want.rsf",
        ],
    )
    .output()
    .unwrap());
    let want = read_rsf(&dir.join("want.rsf")).2;
    assert_eq!(want.len(), 64 * 4);
    for placed in ["--rsf-reldatapath", "--rsf-form=xdr"] {
        for side in ["m.zarr", "m.arrows", "m.rsf"] {
            let args = [
                "eventmask",
                "in.rsf",
                "--len=8",
                "--out=o.rsf",
                placed,
                &format!("--maskout={side}"),
            ];
            let o = gb(&dir, &args).output().unwrap();
            assert!(
                o.status.success(),
                "{args:?}: {}",
                String::from_utf8_lossy(&o.stderr)
            );
            // read back through gb, whatever it was written as
            let raw = masks_of(side);
            let k = raw
                .windows(3)
                .position(|w| w == SEP)
                .expect("a packed copy");
            let got: Vec<f32> = raw[k + 3..]
                .as_chunks::<4>()
                .0
                .iter()
                .map(|&c| f32::from_ne_bytes(c))
                .collect();
            assert_eq!(got, want, "{args:?}");
        }
        // the .rsf masks took the datapath or the form the call named
        let hdr = String::from_utf8_lossy(&fs::read(dir.join("m.rsf")).unwrap()).into_owned();
        let took = if placed == "--rsf-form=xdr" {
            "data_format=\"xdr_float\""
        } else {
            "in=\"m.rsf@\""
        };
        assert!(hdr.contains(took), "{placed}: {hdr}");
    }
}

/// winselect reads a file twice, an RSF file through its one open and a
/// store opened again, and holds a pipe: each keeps the same windows.
#[test]
fn winselect_keeps_the_same_windows_from_a_file_a_store_and_a_pipe() {
    let dir = workdir("winselect_twice");
    // five windows of 2 by 2, window w all w + 1
    let mut v = b"n1=2\nn2=2\nn3=5\ndata_format=\"native_float\"\nin=\"stdin\"\n".to_vec();
    v.extend_from_slice(SEP);
    (0..5)
        .flat_map(|w| [w as f32 + 1.0; 4])
        .for_each(|x| v.extend_from_slice(&x.to_ne_bytes()));
    fs::write(dir.join("in.rsf"), &v).unwrap();
    ok(gb(&dir, &["cp", "in.rsf", "in.zarr"]).output().unwrap());
    let samples_of = |o: Output| {
        let raw = ok(o).stdout;
        let k = raw
            .windows(3)
            .position(|w| w == SEP)
            .expect("a packed output");
        raw[k + 3..]
            .as_chunks::<4>()
            .0
            .iter()
            .map(|&c| f32::from_ne_bytes(c))
            .collect::<Vec<f32>>()
    };
    let keep = ["--keep=50", "--format=rsf"];
    let file = samples_of(
        gb(&dir, &[&["winselect", "in.rsf"][..], &keep].concat())
            .output()
            .unwrap(),
    );
    let store = samples_of(
        gb(&dir, &[&["winselect", "in.zarr"][..], &keep].concat())
            .output()
            .unwrap(),
    );
    let pipe = samples_of(
        gb(&dir, &[&["winselect"][..], &keep].concat())
            .stdin(File::open(dir.join("in.rsf")).unwrap())
            .output()
            .unwrap(),
    );
    let want: Vec<f32> = [1.0f32, 2.0, 3.0].iter().flat_map(|&x| [x; 4]).collect();
    assert_eq!((&file, &store, &pipe), (&want, &want, &want));
}

#[test]
fn failure_leaves_nothing_behind() {
    // the header promises three traces and the pipe holds two
    let dir = workdir("fail");
    let mut short = packed(&samples());
    short.truncate(short.len() - N1 * 4);
    let mut child = gb(&dir, &["fft1", "--rsf-absdatapath", "-o", "out.rsf"])
        .stdin(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(&short).unwrap();
    let o = child.wait_with_output().unwrap();
    assert!(!o.status.success());
    assert!(
        String::from_utf8_lossy(&o.stderr).contains("ended early"),
        "{}",
        String::from_utf8_lossy(&o.stderr)
    );
    assert!(!dir.join("out.rsf").exists());
    let root = cache_root(&dir);
    assert!(
        files_under(&root).is_empty(),
        "left behind: {:?}",
        files_under(&root)
    );
}

/// A failed run with standard output appended to a file (>> or 1<>)
/// leaves what the file held, and one onto an empty file removes it.
#[test]
fn a_failure_onto_a_redirected_stdout_keeps_what_the_file_held() {
    let dir = workdir("fail-stdout");
    let mut short = packed(&samples());
    short.truncate(short.len() - N1 * 4);
    let held = b"what was here before\n";
    for (name, before) in [("old.rsf", &held[..]), ("empty.rsf", &b""[..])] {
        fs::write(dir.join(name), before).unwrap();
        let to = fs::OpenOptions::new()
            .append(true)
            .open(dir.join(name))
            .unwrap();
        let mut child = gb(&dir, &["fft1", "--format=rsf"])
            .stdin(Stdio::piped())
            .stdout(to)
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        child.stdin.take().unwrap().write_all(&short).unwrap();
        let o = child.wait_with_output().unwrap();
        assert!(!o.status.success());
        assert!(
            String::from_utf8_lossy(&o.stderr).contains("ended early"),
            "{}",
            String::from_utf8_lossy(&o.stderr)
        );
        if before.is_empty() {
            assert!(!dir.join(name).exists());
        } else {
            assert_eq!(fs::read(dir.join(name)).unwrap(), before);
        }
    }
}

/// An output named as one of gb's own descriptors (`-o /dev/stdout`,
/// `-o /dev/fd/3`) is written through that descriptor and its name is
/// never opened, so nothing the file held is emptied, in any format: a
/// run that fails and one that does not leave what the same run leaves
/// on standard output itself.
#[cfg(unix)]
#[test]
fn an_output_named_as_a_descriptor_is_written_through_it_and_empties_nothing() {
    let dir = workdir("descriptor-out");
    // 3000 traces of 1000 samples are more than one block of a pipeline:
    // cut at nine tenths the run fails after it wrote traces, and cut at a
    // hundredth before it wrote any
    ok(gb(
        &dir,
        &[
            "spike",
            "--n=1=1000",
            "--n=2=3000",
            "--format=arrow",
            "-o",
            "good.arrows",
        ],
    )
    .output()
    .unwrap());
    let good = fs::read(dir.join("good.arrows")).unwrap();
    fs::write(dir.join("late.arrows"), &good[..good.len() / 10 * 9]).unwrap();
    fs::write(dir.join("early.arrows"), &good[..good.len() / 100]).unwrap();
    std::os::unix::fs::symlink("/dev/stdout", dir.join("link")).unwrap();
    let held = b"precious\n";
    // whether `gb cp input` ran, and what app.log holds after it, appended
    // to `precious`: through standard output itself (no name), a name for
    // it, or descriptor 3
    let after = |name: &str, format: &str, input: &str| -> (bool, Vec<u8>) {
        let log = dir.join("app.log");
        fs::write(&log, held).unwrap();
        let mut args = vec!["cp", input];
        args.extend((!format.is_empty()).then_some(format));
        let o = if name == "/dev/fd/3" {
            let sh = ["-c", "exec \"$0\" \"$@\" 3>> app.log", GB];
            gb_as("sh", &dir, &[&sh[..], &args, &["-o", name]].concat())
                .output()
                .unwrap()
        } else {
            let to = fs::OpenOptions::new().append(true).open(&log).unwrap();
            args.extend(
                (!name.is_empty())
                    .then_some(["-o", name])
                    .into_iter()
                    .flatten(),
            );
            gb(&dir, &args).stdout(to).output().unwrap()
        };
        (o.status.success(), fs::read(&log).unwrap())
    };
    let same = |a: &(bool, Vec<u8>), b: &(bool, Vec<u8>), what: &str| {
        assert!(
            a == b,
            "{what}: ran {} and left {} bytes, where standard output ran {} and left {}",
            a.0,
            a.1.len(),
            b.0,
            b.1.len()
        );
    };
    let mut names = vec!["/dev/stdout", "/dev/fd/1", "link", "/dev/fd/3"];
    if cfg!(target_os = "linux") {
        names.push("/proc/self/fd/1");
    }
    // macOS reads leading zeros in the number (Linux has no such name)
    if cfg!(target_os = "macos") {
        names.push("/dev/fd/01");
    }
    for format in ["--format=rsf", "--format=arrow"] {
        // standard output itself, which the names are held to
        let (early, late, whole) = (
            after("", format, "early.arrows"),
            after("", format, "late.arrows"),
            after("", format, "good.arrows"),
        );
        assert!(!early.0 && !late.0 && whole.0, "{format}");
        assert_eq!(
            early.1, held,
            "{format}: a run that fails before it writes leaves the file as it was"
        );
        assert!(
            whole.1.starts_with(held) && whole.1.len() > 12_000_000,
            "{format}: {} bytes",
            whole.1.len()
        );
        if format == "--format=rsf" {
            assert_eq!(
                late.1, held,
                "an RSF run that fails part way cuts the file back to what it held"
            );
        } else {
            assert!(
                late.1.starts_with(held) && late.1.len() > 8_000_000,
                "an arrow run that fails part way: {} bytes",
                late.1.len()
            );
        }
        for name in &names {
            same(
                &after(name, format, "early.arrows"),
                &early,
                &format!("{format} -o {name}, failing early"),
            );
            same(
                &after(name, format, "late.arrows"),
                &late,
                &format!("{format} -o {name}, failing late"),
            );
            same(
                &after(name, format, "good.arrows"),
                &whole,
                &format!("{format} -o {name}"),
            );
        }
    }
    // with no format an existing name that is no directory is RSF
    assert_eq!(after("/dev/stdout", "", "late.arrows").1, held);
    assert_eq!(after("/dev/fd/3", "", "late.arrows").1, held);
}

/// gb `args` in `dir` with descriptor 3 as the shell's `redirect` gives
/// it (`3>> log`, `3< file`, or `3>&-` for none).
#[cfg(unix)]
fn with_descriptor_3(dir: &Path, redirect: &str, args: &[&str]) -> Output {
    let line = format!("exec \"$0\" \"$@\" {redirect}");
    gb_as("sh", dir, &[&["-c", line.as_str(), GB][..], args].concat())
        .output()
        .unwrap()
}

/// A descriptor is an output only when the caller passed it in for
/// writing. A number nothing was redirected to is a file gb opened itself
/// (or none), and one passed for reading cannot be written: both are
/// refused as the output is made, in one line, and no file is damaged,
/// removed or emptied.
#[cfg(unix)]
#[test]
fn a_descriptor_not_passed_in_for_writing_is_refused_as_the_output_is_made() {
    let dir = workdir("descriptor-refused");
    ok(gb(
        &dir,
        &[
            "spike",
            "--n=1=200",
            "--n=2=50",
            "--format=rsf",
            "-o",
            "d.rsf",
        ],
    )
    .output()
    .unwrap());
    // no `3>` on the line: the trend is not written into the output,
    // which descriptor 3 happened to be
    let o = with_descriptor_3(
        &dir,
        "3>&-",
        &[
            "detrend",
            "--knot=0.2",
            "d.rsf",
            "dout.rsf",
            "--trendout=/dev/fd/3",
        ],
    );
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && err.contains("cannot create '/dev/fd/3': descriptor 3 is not"),
        "{err}"
    );
    assert!(
        !dir.join("dout.rsf").exists(),
        "no output with the trend in it"
    );
    // nor is a file gb reads taken for one (an arrow stream is read
    // through the descriptor gb opened it on). on linux /dev/fd/3 is a
    // link to that file, so the same-file check refuses it first
    ok(gb(&dir, &["cp", "d.rsf", "d.arrows"]).output().unwrap());
    let held = fs::read(dir.join("d.arrows")).unwrap();
    let o = with_descriptor_3(
        &dir,
        "3>&-",
        &["cp", "d.arrows", "--format=rsf", "-o", "/dev/fd/3"],
    );
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success()
            && ((err.contains("descriptor 3 is not one the caller passed in")
                && err.contains("3>file"))
                || err.contains("output '/dev/fd/3' is also an input")),
        "{err}"
    );
    assert_eq!(
        fs::read(dir.join("d.arrows")).unwrap(),
        held,
        "the input is as it was"
    );
    // passed for reading: refused before anything is read or written,
    // and the file left as it was, an empty one too
    fs::write(dir.join("empty.txt"), b"").unwrap();
    fs::write(dir.join("full.txt"), b"keep\n").unwrap();
    for (file, format) in [
        ("empty.txt", "--format=rsf"),
        ("empty.txt", "--format=arrow"),
        ("full.txt", "--format=rsf"),
    ] {
        let held = fs::read(dir.join(file)).unwrap();
        let o = with_descriptor_3(
            &dir,
            &format!("3< {file}"),
            &["cp", "d.rsf", format, "-o", "/dev/fd/3"],
        );
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(!o.status.success(), "{file} {format}");
        assert_eq!(
            err.trim_end(),
            "cp: cannot create '/dev/fd/3': descriptor 3 is not open for writing; pass it with 3>file or 3>>file",
            "{file} {format}"
        );
        assert_eq!(fs::read(dir.join(file)).unwrap(), held, "{file} {format}");
    }
    // passed for reading and writing, it is written
    ok(with_descriptor_3(
        &dir,
        "3<> rw.rsf",
        &["cp", "d.rsf", "--format=rsf", "-o", "/dev/fd/3"],
    ));
    assert_eq!(read_rsf(&dir.join("rw.rsf")).2.len(), 200 * 50);
}

/// A report (attr, disfil, in) named as a descriptor is written through
/// it as any output is: after what the file held, with nothing emptied.
#[cfg(unix)]
#[test]
fn a_report_named_as_a_descriptor_is_written_through_it() {
    let dir = workdir("descriptor-report");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let log = dir.join("app.log");
    for tool in ["attr", "disfil", "in"] {
        let plain = ok(gb(&dir, &[tool, "in.rsf"]).output().unwrap()).stdout;
        assert!(!plain.is_empty(), "{tool}");
        let whole = [&b"precious\n"[..], &plain].concat();
        fs::write(&log, b"precious\n").unwrap();
        let to = fs::OpenOptions::new().append(true).open(&log).unwrap();
        ok(gb(&dir, &[tool, "in.rsf", "-o", "/dev/stdout"])
            .stdout(to)
            .output()
            .unwrap());
        assert_eq!(fs::read(&log).unwrap(), whole, "{tool} -o /dev/stdout");
        fs::write(&log, b"precious\n").unwrap();
        ok(with_descriptor_3(
            &dir,
            "3>> app.log",
            &[tool, "in.rsf", "-o", "/dev/fd/3"],
        ));
        assert_eq!(fs::read(&log).unwrap(), whole, "{tool} -o /dev/fd/3");
    }
}

#[test]
fn smooth_and_bandpass_round_trip_through_files() {
    // the float tools through split files: smoothing a constant keeps it,
    // and a bandpass of zeros stays zero
    let dir = workdir("float");
    let c = vec![2.5f32; N1 * N2];
    fs::write(dir.join("c.rsf"), packed(&c)).unwrap();
    ok(gb(
        &dir,
        &["smooth", "--rect=1=3", "--rect=2=2", "c.rsf", "s.rsf"],
    )
    .output()
    .unwrap());
    for (x, y) in read_rsf(&dir.join("s.rsf")).2.iter().zip(&c) {
        assert!((x - y).abs() < 1e-6, "{x} != {y}");
    }
    fs::write(dir.join("z.rsf"), packed(&[0.0; N1 * N2])).unwrap();
    ok(
        gb(&dir, &["bandpass", "--flo=5", "--fhi=60", "z.rsf", "b.rsf"])
            .output()
            .unwrap(),
    );
    assert!(read_rsf(&dir.join("b.rsf")).2.iter().all(|&x| x == 0.0));
}

#[test]
fn whole_cube_budget_is_refused_before_any_output() {
    // a transp in a chain needs the cube twice; with --mem below that (but
    // past a trace in and out, which every step holds),
    // the refusal comes first and an existing output is left as it was
    let dir = workdir("budget");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    fs::write(dir.join("out.rsf"), b"keep me").unwrap();
    let o = gb(
        &dir,
        &[
            "chain",
            "in.rsf",
            "out.rsf",
            "--mem=5e-8",
            "--",
            "window",
            "--n=1=3",
            ":",
            "transp",
        ],
    )
    .output()
    .unwrap();
    assert!(!o.status.success());
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        err.contains("transp: needs the whole cube") && err.contains("--mem"),
        "{err}"
    );
    assert_eq!(fs::read(dir.join("out.rsf")).unwrap(), b"keep me");
    // a single tool's message speaks of the tool, not a chain
    let o = gb(
        &dir,
        &["smooth", "--rect=2=2", "--mem=5e-8", "in.rsf", "s.rsf"],
    )
    .output()
    .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && !err.contains("chain") && err.contains("--mem"),
        "{err}"
    );
    assert!(!dir.join("s.rsf").exists());
    // and enough --mem lets both run
    ok(gb(
        &dir,
        &["smooth", "--rect=2=2", "--mem=1", "in.rsf", "s.rsf"],
    )
    .output()
    .unwrap());
}

#[test]
fn bandpass_pad_past_mem_is_refused_before_any_output() {
    // flo=1e-11 at d1=0.004 asks the 4 samples and 1.4e14 more: refused
    // against the default budget, where it used to abort on the allocation,
    // and an existing output is left as it was
    let dir = workdir("pad-mem");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    fs::write(dir.join("out.rsf"), b"keep me").unwrap();
    let o = gb(
        &dir,
        &["bandpass", "--flo=1e-11", "--pad", "in.rsf", "out.rsf"],
    )
    .output()
    .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert_eq!(o.status.code(), Some(1), "{err}");
    assert!(
        err.starts_with("bandpass: --pad needs a transform of 143643976370307 samples"),
        "{err}"
    );
    assert!(err.trim_end().ends_with("GB budget; raise --flo or lower --nlo, give a larger --mem (gigabytes), or leave out --pad"), "{err}");
    assert_eq!(fs::read(dir.join("out.rsf")).unwrap(), b"keep me");
    // flo=5 pads to a few hundred samples: past --mem=1e-6, within --mem=1
    let o = gb(
        &dir,
        &[
            "bandpass",
            "--flo=5",
            "--pad",
            "--mem=1e-6",
            "in.rsf",
            "b.rsf",
        ],
    )
    .output()
    .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && err.contains("GB budget; raise --flo"),
        "{err}"
    );
    assert!(!dir.join("b.rsf").exists());
    ok(gb(
        &dir,
        &["bandpass", "--flo=5", "--pad", "--mem=1", "in.rsf", "b.rsf"],
    )
    .output()
    .unwrap());
    // in a chain the chain's --mem holds the step
    let chain = |mem: &str| {
        gb(
            &dir,
            &[
                "chain", "in.rsf", "c.rsf", mem, "--", "window", "--n=1=3", ":", "bandpass",
                "--flo=5", "--pad",
            ],
        )
    };
    let o = chain("--mem=1e-6").output().unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && err.contains("bandpass: --pad needs a transform of"),
        "{err}"
    );
    assert!(!dir.join("c.rsf").exists());
    ok(chain("--mem=1").output().unwrap());
}

#[test]
fn an_empty_axis_1_gives_an_empty_output() {
    let dir = workdir("empty1");
    let mut v = b"n1=0\nn2=5\ndata_format=\"native_float\"\nin=\"stdin\"\n".to_vec();
    v.extend_from_slice(SEP);
    fs::write(dir.join("e.rsf"), v).unwrap();
    ok(gb(&dir, &["window", "e.rsf", "w.rsf"]).output().unwrap());
    let (hdr, _, data) = read_rsf(&dir.join("w.rsf"));
    assert!(data.is_empty() && hdr.contains("n1=0"), "{hdr}");
}

/// An RSF header of no samples, axes `n` (d1=0.004, d2=0.1, o2=0.1),
/// whose binary is an empty file beside it.
fn empty_rsf(dir: &Path, name: &str, n: &[usize]) {
    let mut h = String::new();
    for (k, n) in n.iter().enumerate() {
        let d = if k == 0 { 0.004 } else { 0.1 };
        h += &format!(
            "n{0}={n}\nd{0}={d}\no{0}={1}\n",
            k + 1,
            if k == 1 { 0.1 } else { 0.0 }
        );
    }
    fs::write(dir.join(format!("{name}.rsf@")), b"").unwrap();
    h += &format!("esize=4\ndata_format=\"native_float\"\nin=\"{name}.rsf@\"\n");
    fs::write(dir.join(format!("{name}.rsf")), h).unwrap();
}

/// One event at 0.02 s (ev.rsf) with one P pick 0.03 s after it at
/// station 0 (pk.rsf), the two tables firstmotion reads.
fn one_pick(dir: &Path) {
    for (name, n1, row) in [
        ("ev.rsf", 3, &[0.0f32, 0.02, 1.0][..]),
        ("pk.rsf", 5, &[0.0, 0.0, 0.0, 0.03, 0.01]),
    ] {
        let mut v =
            format!("n1={n1}\nn2=1\ndata_format=\"native_float\"\nin=\"stdin\"\n").into_bytes();
        v.extend_from_slice(SEP);
        row.iter()
            .for_each(|x| v.extend_from_slice(&x.to_ne_bytes()));
        fs::write(dir.join(name), v).unwrap();
    }
}

/// A record whose header holds traces on axis 2 and an empty axis past
/// it holds no samples: firstmotion says the input ended early as a step
/// of a chain too, where it is handed the whole record, as it does alone.
#[test]
fn firstmotion_on_an_empty_axis_past_2_ends_early_alone_and_in_a_chain() {
    let dir = workdir("firstmotion-empty-axis");
    empty_rsf(&dir, "rec", &[50, 4, 0]);
    one_pick(&dir);
    let step = ["firstmotion", "--picks=pk.rsf", "--events=ev.rsf", "--up=1"];
    for args in [
        [&step[..], &["rec.rsf", "--out=o.rsf"]].concat(),
        [&["chain", "rec.rsf", "o.rsf", "--"][..], &step].concat(),
    ] {
        let o = gb(&dir, &args).output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success()
                && err.contains("the input ended early")
                && !err.contains("panicked"),
            "{args:?}: {err}"
        );
        assert!(!dir.join("o.rsf").exists(), "{args:?}");
    }
}

/// The n1.. of an RSF header, in order.
fn counts(hdr: &str) -> Vec<usize> {
    let mut dict = Dict::new();
    parse(&mut dict, hdr.as_bytes()).unwrap();
    (1..)
        .map_while(|k| dict.get(&format!("n{k}")).map(|v| v.parse().unwrap()))
        .collect()
}

#[test]
fn an_empty_input_gives_an_empty_output_where_the_tool_has_one() {
    let dir = workdir("empty_tools");
    // no traces, traces of no samples, and no gathers
    let shapes: [(&str, &[usize]); 3] = [("e", &[4, 0]), ("z1", &[0, 3]), ("g3", &[50, 6, 0])];
    for (name, n) in shapes {
        empty_rsf(&dir, name, n);
    }
    // each tool's output counts for the three shapes, or the refusal it
    // still makes (a step that needs samples there to make its output)
    type Want = Result<&'static [usize], &'static str>;
    let tools: &[(&[&str], [Want; 3])] = &[
        (
            &["clip", "--clip=1"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["bandpass", "--flo=5"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (&["envelope"], [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])]),
        (
            &["fft1"],
            [Ok(&[3, 0]), Err("axis 1 is empty"), Ok(&[26, 6, 0])],
        ),
        (
            &["filter", "--f=5,10,40,50", "--a=0,1,1,0"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["psd"],
            [Ok(&[3, 0]), Err("axis 1 is empty"), Ok(&[26, 6, 0])],
        ),
        (
            &["detrend", "--knot=0.004"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (&["transp"], [Ok(&[0, 4]), Ok(&[3, 0]), Ok(&[6, 50, 0])]),
        (
            &["transp", "--plane=13"],
            [Ok(&[1, 0, 4]), Ok(&[1, 3, 0]), Ok(&[0, 6, 50])],
        ),
        (
            &["smooth", "--rect=2=2"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["reverse", "--which=3"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["rotate", "--rot=1=2"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["agc", "--rect=1=2"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["agc", "--rect=2=2"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["gain", "--tpow=2"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (&["sort"], [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])]),
        (&["dix"], [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])]),
        (
            &["deco", "--nf=1", "--gap=1"],
            [Ok(&[4, 0]), Err("needs 2 lags"), Ok(&[50, 6, 0])],
        ),
        (
            &["dip"],
            [Err("two traces"), Err("three samples"), Ok(&[50, 6, 0])],
        ),
        (
            &["mutter", "--v0=1000"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["nmo", "--v=2000"],
            [Ok(&[4, 0]), Err("two samples"), Ok(&[50, 6, 0])],
        ),
        (
            &["inmo", "--v=2000"],
            [Ok(&[4, 0]), Err("two samples"), Ok(&[50, 6, 0])],
        ),
        (
            &["velan", "--v0=1000", "--dv=100", "--nv=5"],
            [Err("nothing to scan"), Err("two samples"), Ok(&[50, 5, 0])],
        ),
        (
            &["slant", "--p0=0", "--dp=0.001", "--np=4"],
            [Err("nothing to stack"), Err("two samples"), Ok(&[50, 4, 0])],
        ),
        (
            &["pwd", "--p=0"],
            [Err("two traces"), Err("three samples"), Ok(&[50, 6, 0])],
        ),
        (
            &["pwsmooth", "--p=0", "--rect=2"],
            [Err("two traces"), Err("three samples"), Ok(&[50, 6, 0])],
        ),
        (
            &["stack", "--axis=2"],
            [Err("no samples to stack"), Ok(&[0, 1]), Ok(&[50, 1, 0])],
        ),
        (
            &["scale", "--axis=2"],
            [Ok(&[4, 0]), Ok(&[0, 3]), Ok(&[50, 6, 0])],
        ),
        (
            &["resamp", "--d1=0.002"],
            [Ok(&[7, 0]), Err("axis 1 is empty"), Ok(&[99, 6, 0])],
        ),
        (
            &["stretch", "--rule=pow", "--power=2"],
            [Ok(&[4, 0]), Err("axis 1 is empty"), Ok(&[50, 6, 0])],
        ),
    ];
    for (args, wants) in tools {
        for ((name, _), want) in shapes.iter().zip(wants) {
            // a named input, and the same header on a redirected stdin,
            // which a tool that looks at the header first must not reread
            for stdin in [false, true] {
                let _ = fs::remove_file(dir.join("o.rsf"));
                let input = format!("{name}.rsf");
                let mut cmd = gb(&dir, args);
                if stdin {
                    cmd.stdin(File::open(dir.join(&input)).unwrap());
                } else {
                    cmd.arg(&input);
                }
                let o = cmd.arg("--out=o.rsf").output().unwrap();
                let err = String::from_utf8_lossy(&o.stderr);
                let what = format!("{args:?} on {name} (stdin {stdin})");
                match want {
                    Ok(n) => {
                        assert!(o.status.success(), "{what}: {err}");
                        let (hdr, _, data) = read_rsf(&dir.join("o.rsf"));
                        assert_eq!((counts(&hdr).as_slice(), data.len()), (*n, 0), "{what}");
                    }
                    Err(said) => {
                        assert!(!o.status.success() && err.contains(said), "{what}: {err}")
                    }
                }
            }
        }
    }
}

#[test]
fn detrend_writes_an_empty_trend_beside_an_empty_output() {
    let dir = workdir("empty_trendout");
    for (name, n) in [("e", &[4usize, 0][..]), ("z1", &[0, 3])] {
        empty_rsf(&dir, name, n);
        let input = format!("{name}.rsf");
        ok(gb(
            &dir,
            &[
                "detrend",
                "--knot=0.004",
                &input,
                "--out=d.rsf",
                "--trendout=t.rsf",
            ],
        )
        .output()
        .unwrap());
        for out in ["d.rsf", "t.rsf"] {
            let (hdr, _, data) = read_rsf(&dir.join(out));
            assert_eq!(counts(&hdr), n, "{name} {out}");
            assert!(data.is_empty(), "{name} {out}");
        }
    }
}

#[test]
fn an_empty_input_runs_through_a_chain_and_an_arrow_stream() {
    let dir = workdir("empty_chain");
    empty_rsf(&dir, "z1", &[0, 3]);
    // a trace step, a whole one, then a trace step on what it made
    let args = [
        "chain", "z1.rsf", "o.rsf", "--", "clip", "--clip=1", ":", "transp", ":", "gain",
        "--tpow=1",
    ];
    ok(gb(&dir, &args).output().unwrap());
    let (hdr, _, data) = read_rsf(&dir.join("o.rsf"));
    assert_eq!((counts(&hdr), data.len()), (vec![3, 0], 0));
    // traces of no samples as an arrow stream, and read back
    let o = ok(gb(&dir, &["clip", "--clip=1", "z1.rsf", "--format=arrow"])
        .output()
        .unwrap());
    let mut child = gb(&dir, &["cp", "--out=back.rsf"])
        .stdin(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child.stdin.take().unwrap().write_all(&o.stdout).unwrap();
    ok(child.wait_with_output().unwrap());
    let (hdr, _, data) = read_rsf(&dir.join("back.rsf"));
    assert_eq!((counts(&hdr), data.len()), (vec![0, 3], 0));
}

/// A packed float RSF file of `data` on the axes `n` (d1=0.004, d=0.1 on
/// the rest, every o zero).
fn cube(dir: &Path, name: &str, n: &[usize], data: &[f32]) {
    let mut v = String::new();
    for (k, n) in n.iter().enumerate() {
        v += &format!(
            "n{0}={n}\nd{0}={1}\no{0}=0\n",
            k + 1,
            if k == 0 { 0.004 } else { 0.1 }
        );
    }
    let mut v = (v + "data_format=\"native_float\"\nin=\"stdin\"\n").into_bytes();
    v.extend_from_slice(SEP);
    data.iter()
        .for_each(|x| v.extend_from_slice(&x.to_ne_bytes()));
    fs::write(dir.join(name), v).unwrap();
}

#[test]
fn a_dip_file_is_read_in_step_with_the_panels_it_slopes() {
    // forty panels: a --dip of one slope everywhere gives what --p does in
    // every panel, so each panel took its own part of the field
    let dir = workdir("dip_in_step");
    let n = [16, 5, 40];
    let len = n.iter().product::<usize>();
    let x: Vec<f32> = (0..len)
        .map(|k| ((k * 7919) % 101) as f32 / 50.0 - 1.0)
        .collect();
    cube(&dir, "x.rsf", &n, &x);
    cube(&dir, "p.rsf", &n, &vec![0.5; len]);
    for tool in ["pwd", "pwsmooth"] {
        ok(gb(&dir, &[tool, "--p=0.5", "x.rsf", "a.rsf"])
            .output()
            .unwrap());
        ok(gb(&dir, &[tool, "--dip=p.rsf", "x.rsf", "b.rsf"])
            .output()
            .unwrap());
        assert_eq!(
            read_rsf(&dir.join("a.rsf")).2,
            read_rsf(&dir.join("b.rsf")).2,
            "{tool}"
        );
    }
    // a slope that is not finite in the last panel is named there, and the
    // output it stopped is removed
    let mut p = vec![0.5f32; len];
    p[len - 3] = f32::NAN;
    cube(&dir, "bad.rsf", &n, &p);
    for tool in ["pwd", "pwsmooth"] {
        let o = gb(&dir, &[tool, "--dip=bad.rsf", "x.rsf", "--out=c.rsf"])
            .output()
            .unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(!o.status.success());
        assert!(
            err.contains("--dip holds nan at sample 13 of trace 199"),
            "{tool}: {err}"
        );
        assert!(!dir.join("c.rsf").exists(), "{tool}");
    } // the input's own samples that are not finite, seen before the
    // refusal, are still said
    let mut y = x.clone();
    y[3] = f32::NAN;
    cube(&dir, "y.rsf", &n, &y);
    let o = gb(&dir, &["pwsmooth", "--dip=bad.rsf", "y.rsf", "--out=c.rsf"])
        .output()
        .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(!o.status.success());
    assert!(
        err.contains("1 input sample is not finite, at sample 3 of trace 0"),
        "{err}"
    );
    assert!(err.contains("--dip holds nan"), "{err}");
}

/// A chain never writes over the file --dip reads a panel at a time as it
/// runs: refused before the output exists, as the tool alone refuses it,
/// and the dip is left as it was.
#[test]
fn a_chain_never_writes_over_the_dip_it_reads() {
    let dir = workdir("chain-dip-output");
    let n = [16, 5, 4];
    let len = n.iter().product::<usize>();
    cube(&dir, "x.rsf", &n, &vec![1.0; len]);
    cube(&dir, "p.rsf", &n, &vec![0.5; len]);
    let keep = fs::read(dir.join("p.rsf")).unwrap();
    for step in [
        &["pwd", "--dip=p.rsf"][..],
        &["pwsmooth", "--dip=p.rsf", "--rect=2"],
    ] {
        let o = gb(
            &dir,
            &[&["chain", "x.rsf", "p.rsf", "--"][..], step].concat(),
        )
        .output()
        .unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success() && err.contains("is also an input"),
            "{step:?}: {err}"
        );
        assert_eq!(fs::read(dir.join("p.rsf")).unwrap(), keep, "{step:?}");
    }
}

/// Nothing writes over the gather matchfilter's --green streams beside
/// the input a block at a time: the output is refused before it exists,
/// by the header's name or its binary's, by the tool alone and as a step
/// of a chain, and the gather is left as it was.
#[test]
fn nothing_writes_over_the_green_gather_matchfilter_reads() {
    let dir = workdir("matchfilter-green-output");
    fs::create_dir_all(dir.join("dd")).unwrap();
    fs::create_dir_all(dir.join("sub")).unwrap();
    let gather = ["--n=1=50", "--d=1=0.004", "--n=2=4"];
    ok(gb(
        &dir,
        &[&["spike", "--k=1=20", "--out=in.rsf"][..], &gather].concat(),
    )
    .output()
    .unwrap());
    // one green gather with its binary in dd/, one packed
    ok(gb(
        &dir,
        &[
            &["spike", "--k=1=10", "--out=g.rsf", "--rsf-reldatapath=dd"][..],
            &gather,
        ]
        .concat(),
    )
    .output()
    .unwrap());
    ok(gb(
        &dir,
        &[&["spike", "--k=1=10", "--out=p.rsf"][..], &gather].concat(),
    )
    .output()
    .unwrap());
    // the plain calls run, so the refusals below are the rule's
    ok(gb(
        &dir,
        &["matchfilter", "in.rsf", "--green=g.rsf", "--out=o.rsf"],
    )
    .output()
    .unwrap());
    ok(gb(
        &dir,
        &[
            "chain",
            "in.rsf",
            "o.rsf",
            "--",
            "matchfilter",
            "--green=p.rsf",
        ],
    )
    .output()
    .unwrap());
    let under_dd = ["--out=sub/g.rsf", "--rsf-reldatapath=../dd"];
    let calls: [&[&str]; 5] = [
        &[
            "chain",
            "in.rsf",
            "g.rsf",
            "--",
            "matchfilter",
            "--green=g.rsf",
        ],
        &[
            "chain",
            "in.rsf",
            "p.rsf",
            "--",
            "matchfilter",
            "--green=p.rsf",
        ],
        &[
            "chain",
            "in.rsf",
            under_dd[0],
            under_dd[1],
            "--",
            "matchfilter",
            "--green=g.rsf",
        ],
        &[
            "matchfilter",
            "in.rsf",
            "--green=g.rsf",
            under_dd[0],
            under_dd[1],
        ],
        &["matchfilter", "in.rsf", "--green=p.rsf", "--out=p.rsf"],
    ];
    let held = ["g.rsf", "dd/g.rsf@", "p.rsf"];
    let keep: Vec<Vec<u8>> = held
        .iter()
        .map(|f| fs::read(dir.join(f)).unwrap())
        .collect();
    for call in calls {
        let o = gb(&dir, call).output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success() && err.contains("is also an input"),
            "{call:?}: {err}"
        );
        for (f, was) in held.iter().zip(&keep) {
            assert_eq!(&fs::read(dir.join(f)).unwrap(), was, "{call:?} changed {f}");
        }
    }
}

/// A count of bins past what memory holds (a mistyped --n1) is refused
/// before any bin is made, alone and in a chain, and nothing is written.
#[test]
fn histogram_bins_past_memory_are_refused_before_counting() {
    let dir = workdir("histogram-bins");
    cube(
        &dir,
        "x.rsf",
        &[4, 2],
        &[1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0],
    );
    let many = "--n1=1000000000000000";
    for args in [
        &["histogram", many, "x.rsf", "o.rsf"][..],
        &[
            "chain",
            "x.rsf",
            "o.rsf",
            "--",
            "histogram",
            many,
            "--min=0",
            "--max=9",
        ],
    ] {
        let o = gb(&dir, args).output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success()
                && err.contains("bins need about")
                && err.contains("give a smaller --n1"),
            "{args:?}: {err}"
        );
        assert!(!dir.join("o.rsf").exists(), "{args:?}");
    }
}

/// Two calls that ran before the options were typed, and run in C, run
/// still: --knot is the spline's, so the running mean never reads it,
/// and an infinite --ratio is taken. What each refuses it refuses in a
/// line of its own, at status 1.
#[test]
fn a_knot_under_gauss_is_ignored_and_an_infinite_ratio_is_taken() {
    let dir = workdir("knot-ratio");
    let x: Vec<f32> = (0..3 * 64)
        .map(|i| ((i * 37 % 29) as f32 - 14.0) * 0.25 + 0.01 * (i % 64) as f32)
        .collect();
    cube(&dir, "x.rsf", &[64, 3], &x);
    let run = |args: &[&str], out: &str| {
        gb(&dir, &[args, &["x.rsf", out][..]].concat())
            .output()
            .unwrap()
    };
    let gauss = ["detrend", "--type=gauss", "--smooth=0.02"];
    ok(run(&gauss, "plain.rsf"));
    let plain = read_rsf(&dir.join("plain.rsf")).2;
    for knot in ["0", "-1", "nan", "inf", "0.05"] {
        let o = ok(run(
            &[&gauss[..], &[&format!("--knot={knot}")[..]]].concat(),
            "knot.rsf",
        ));
        assert!(
            o.stderr.is_empty(),
            "--knot={knot}: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        let (hdr, _, data) = read_rsf(&dir.join("knot.rsf"));
        assert_eq!(data, plain, "--knot={knot} under gauss changes nothing");
        assert!(
            hdr.contains(&format!(
                "# detrend {} type:gauss smooth:0.02 knot:",
                gabbro_core::VERSION
            )),
            "{hdr}"
        );
    }
    let local = ["deburst", "--domain=freq", "--back=local", "--rect=3"];
    ok(run(&[&local[..], &["--ratio=inf"]].concat(), "inf.rsf"));
    let (hdr, _, data) = read_rsf(&dir.join("inf.rsf"));
    assert!(hdr.contains("ratio:inf"), "{hdr}");
    // no bin is past an infinite threshold: the trace comes back through its transform
    assert!(
        data.iter().zip(&x).all(|(a, b)| (a - b).abs() < 1e-4),
        "an infinite --ratio brings nothing down"
    );
    // where a running median is 0 the threshold is nan (inf times 0), and
    // the hard clip leaves the bin: a constant trace comes back as it
    // came, where C's hard clip writes it nan
    cube(&dir, "ones.rsf", &[64, 1], &[1.0f32; 64]);
    let args = [&local[..], &["--ratio=inf", "ones.rsf", "ones-out.rsf"]].concat();
    ok(gb(&dir, &args).output().unwrap());
    let ones = read_rsf(&dir.join("ones-out.rsf")).2;
    assert!(ones.iter().all(|v| (v - 1.0).abs() < 1e-6), "{ones:?}");
    for (args, line) in [
        (
            &["detrend", "--knot=0"][..],
            "detrend: --knot=0 must be positive, the spline's knot spacing in axis-1 units\n",
        ),
        (
            &["detrend", "--knot=-0.1"][..],
            "detrend: --knot=-0.1 must be positive, the spline's knot spacing in axis-1 units\n",
        ),
        (
            &["detrend", "--knot=nan"][..],
            "detrend: --knot=nan is not finite\n",
        ),
        (
            &["detrend", "--knot=inf"][..],
            "detrend: --knot=inf is not finite\n",
        ),
        (
            &[&local[..], &["--ratio=0"]].concat()[..],
            "deburst: --ratio=0 must be positive\n",
        ),
        (
            &[&local[..], &["--ratio=-3"]].concat()[..],
            "deburst: --ratio=-3 must be positive\n",
        ),
        (
            &[&local[..], &["--ratio=nan"]].concat()[..],
            "deburst: --ratio=nan must be positive\n",
        ),
    ] {
        let o = run(args, "no.rsf");
        assert_eq!(o.status.code(), Some(1), "{args:?}");
        assert_eq!(String::from_utf8_lossy(&o.stderr), line, "{args:?}");
        assert!(!dir.join("no.rsf").exists(), "{args:?} leaves no output");
    }
}

#[test]
fn a_one_sample_trace_is_resampled_stretched_and_filtered() {
    // three traces of one sample each at t=0.1: resamp and stretch keep the
    // samples, a high cut alone passes them, a low cut takes them to zero
    let dir = workdir("one-sample");
    let mut v =
        b"n1=1\nd1=0.004\no1=0.1\nn2=3\ndata_format=\"native_float\"\nin=\"stdin\"\n".to_vec();
    v.extend_from_slice(SEP);
    [2.5f32, -4.0, 0.75]
        .iter()
        .for_each(|x| v.extend_from_slice(&x.to_ne_bytes()));
    fs::write(dir.join("one.rsf"), v).unwrap();
    for (args, want) in [
        (&["resamp", "--d1=0.002"][..], [2.5f32, -4.0, 0.75]),
        (&["stretch"][..], [2.5, -4.0, 0.75]),
        (&["bandpass", "--fhi=40"][..], [2.5, -4.0, 0.75]),
        (&["bandpass", "--flo=5", "--fhi=40"][..], [0.0, 0.0, 0.0]),
    ] {
        let o = gb(&dir, &[args, &["one.rsf", "out.rsf"][..]].concat())
            .output()
            .unwrap();
        assert!(
            o.status.success(),
            "{args:?}: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        assert!(
            o.stderr.is_empty(),
            "{args:?} says nothing: {}",
            String::from_utf8_lossy(&o.stderr)
        );
        let (hdr, _, data) = read_rsf(&dir.join("out.rsf"));
        assert_eq!(data, want, "{args:?}");
        assert!(hdr.contains("n1=1"), "{args:?}: {hdr}");
    }
    // a second sample over the one point is still refused, saying why
    let o = gb(&dir, &["stretch", "--n1=2", "one.rsf", "s2.rsf"])
        .output()
        .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && err.contains("over one point have no interval"),
        "{err}"
    );
    assert!(!dir.join("s2.rsf").exists());
}

#[test]
fn transp_drops_stray_axis_keys_and_swaps_in_a_unit_axis() {
    // d3=, o3= and label3= with no n3=: keys of no axis, which a reader drops
    let dir = workdir("stray");
    let mut v = format!("n1={N1}\nn2={N2}\nd3=0.5\no3=7\nlabel3=\"depth\"\ndata_format=\"native_float\"\nin=\"stdin\"\n").into_bytes();
    v.extend_from_slice(SEP);
    samples()
        .iter()
        .for_each(|x| v.extend_from_slice(&x.to_ne_bytes()));
    fs::write(dir.join("s.rsf"), v).unwrap();
    ok(gb(&dir, &["transp", "--plane=13", "s.rsf", "a.rsf"])
        .output()
        .unwrap());
    ok(gb(
        &dir,
        &["chain", "s.rsf", "b.rsf", "--", "transp", "--plane=13"],
    )
    .output()
    .unwrap());
    let keys = |p: &str| {
        let (hdr, _, data) = read_rsf(&dir.join(p));
        let mut k: Vec<String> = hdr
            .lines()
            .filter(|l| !l.starts_with('#') && !l.is_empty())
            .map(String::from)
            .collect();
        k.sort();
        (k, data)
    };
    let (a, b) = (keys("a.rsf"), keys("b.rsf"));
    assert!(
        a.0.iter().any(|l| l == "d1=1") && !a.0.iter().any(|l| l.starts_with("label1=")),
        "{:?}",
        a.0
    );
    assert_eq!(a, b);
}

#[test]
fn a_plane_names_two_axes_in_either_order() {
    let dir = workdir("plane");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    for (p, out) in [
        ("--plane=13", "a.rsf"),
        ("--plane=31", "b.rsf"),
        ("--plane=1,3", "c.rsf"),
    ] {
        ok(gb(&dir, &["transp", p, "in.rsf", out]).output().unwrap());
    }
    let read = |p: &str| read_rsf(&dir.join(p)).2;
    assert!(read("a.rsf") == read("b.rsf") && read("a.rsf") == read("c.rsf"));
    for bad in [
        "--plane=11",
        "--plane=10",
        "--plane=123",
        "--plane=1,1",
        "--plane=x",
    ] {
        let o = gb(&dir, &["transp", bad, "in.rsf", "o.rsf"])
            .output()
            .unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(!o.status.success() && !dir.join("o.rsf").exists(), "{bad}");
        assert!(err.contains("is not two"), "{bad}: {err}");
    }
}

#[test]
fn refuses_an_output_whose_binary_is_the_input() {
    // the input's binary sits beside it as y.rsf@; writing y.rsf beside
    // would truncate the binary still being read
    let dir = workdir("samebin");
    let bin: Vec<u8> = samples().iter().flat_map(|x| x.to_ne_bytes()).collect();
    fs::write(dir.join("y.rsf@"), &bin).unwrap();
    fs::write(
        dir.join("x.rsf"),
        format!("n1={N1}\nn2={N2}\ndata_format=\"native_float\"\nin=\"y.rsf@\"\n"),
    )
    .unwrap();
    let o = gb(&dir, &["window", "--rsf-reldatapath", "x.rsf", "y.rsf"])
        .output()
        .unwrap();
    assert!(!o.status.success());
    assert!(String::from_utf8_lossy(&o.stderr).contains("also an input"));
    assert_eq!(fs::read(dir.join("y.rsf@")).unwrap(), bin);
}

#[test]
fn chain_refuses_its_own_options_on_a_step() {
    let dir = workdir("chainopts");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    // --mem on smooth, which has one as a tool; the others on window
    for step in [
        &["window", "--n=1=3", "--rsf-reldatapath"][..],
        &["window", "--format=rsf"],
        &["window", "-v"],
        &["smooth", "--rect=1=2", "--mem=2"],
    ] {
        let opt = step[step.len() - 1];
        let mut words = vec!["chain", "in.rsf", "out.rsf", "--"];
        words.extend(step);
        let o = gb(&dir, &words).output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success() && err.contains("is the chain's"),
            "{opt}: {err}"
        );
        assert!(!dir.join("out.rsf").exists());
    }
}

#[test]
fn chain_history_is_the_pipes() {
    // the same history lines as the tools piped together: the first step
    // reading the file, the rest reading a pipe
    let dir = workdir("history");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let gbp = |args: &str| format!("{GB} {args}");
    let pipe = format!(
        "{} | {} | {} > piped.rsf",
        gbp("window --n=1=3 in.rsf"),
        gbp("smooth --rect=1=2"),
        gbp("transp --format=rsf")
    );
    let shell = if cfg!(windows) {
        ("cmd", "/C")
    } else {
        ("sh", "-c")
    };
    let o = Command::new(shell.0)
        .arg(shell.1)
        .arg(&pipe)
        .current_dir(&dir)
        .env("GB_DATAPATH", dir.join("dp"))
        .output()
        .unwrap();
    assert!(o.status.success(), "{}", String::from_utf8_lossy(&o.stderr));
    ok(gb(
        &dir,
        &[
            "chain",
            "in.rsf",
            "chained.rsf",
            "--",
            "window",
            "--n=1=3",
            ":",
            "smooth",
            "--rect=1=2",
            ":",
            "transp",
        ],
    )
    .output()
    .unwrap());
    let history = |p: &str| -> Vec<String> {
        read_rsf(&dir.join(p))
            .0
            .lines()
            .filter(|l| l.starts_with("# "))
            .map(String::from)
            .collect()
    };
    assert_eq!(history("piped.rsf"), history("chained.rsf"));
}

/// A store's samples, read back through gb as a packed RSF file.
fn store_samples(dir: &Path, store: &str) -> Vec<f32> {
    ok(gb(dir, &["window", store, "back.rsf"]).output().unwrap());
    read_rsf(&dir.join("back.rsf")).2
}

#[test]
fn a_store_round_trips_the_samples_and_header() {
    let dir = workdir("store");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["window", "in.rsf", "out.zarr"])
        .output()
        .unwrap());
    assert!(dir.join("out.zarr").join("zarr.json").is_file());
    assert!(
        files_under(&dir.join("dp")).is_empty(),
        "a store needs no binary under GB_DATAPATH"
    );
    assert_eq!(store_samples(&dir, "out.zarr"), samples());
    let (hdr, _, _) = read_rsf(&dir.join("back.rsf"));
    assert!(hdr.contains("d1=0.004"), "{hdr}");
    assert!(
        hdr.contains("< out.zarr"),
        "the history names the store: {hdr}"
    );
}

#[test]
fn a_store_of_zeros_keeps_every_chunk() {
    // zarr leaves out a chunk of fill values by default (it reads back the
    // same), but a store gb writes has every chunk on disk
    let dir = workdir("store_zeros");
    fs::write(dir.join("in.rsf"), packed(&[0.0; N1 * N2])).unwrap();
    ok(gb(&dir, &["window", "in.rsf", "z.zarr"]).output().unwrap());
    assert_eq!(store_samples(&dir, "z.zarr"), vec![0.0; N1 * N2]);
}

/// A store of float32 zstd chunks as zarr-python writes its metadata,
/// with no chunk stored (they read as zeros): `shape` in `chunk`s,
/// slowest axis first.
fn zstd_store(dir: &Path, name: &str, shape: [u64; 3], chunk: [u64; 3]) {
    fs::create_dir(dir.join(name)).unwrap();
    let json = format!(
        r#"{{"zarr_format": 3, "node_type": "array", "shape": {shape:?}, "data_type": "float32",
            "chunk_grid": {{"name": "regular", "configuration": {{"chunk_shape": {chunk:?}}}}},
            "chunk_key_encoding": {{"name": "default", "configuration": {{"separator": "/"}}}},
            "fill_value": 0.0,
            "codecs": [{{"name": "bytes", "configuration": {{"endian": "little"}}}},
                       {{"name": "zstd", "configuration": {{"level": 0, "checksum": false}}}}],
            "attributes": {{}}}}"#
    );
    fs::write(dir.join(name).join("zarr.json"), json).unwrap();
}

/// A compressed store is decoded a whole chunk at a time, so a read of
/// it takes a row of chunks at the least, and a store whose row of
/// chunks is past --mem is refused as it opens, before any output.
#[test]
fn a_compressed_store_whose_row_of_chunks_is_past_mem_is_refused_before_any_output() {
    // 8 x 6 x 5 floats in chunks of 2 x 3 x 5: a row of chunks is
    // 2 x 6 x 5 floats, 240 bytes, and --mem=2e-7 is 214
    let dir = workdir("store_row_of_chunks");
    zstd_store(&dir, "z.zarr", [8, 6, 5], [2, 3, 5]);
    fs::write(dir.join("out.rsf"), b"keep me").unwrap();
    // refused, an existing output left as it was, and --mem named where
    // one was given
    let refused = |o: Output, what: &str, mem: bool| {
        let err = String::from_utf8_lossy(&o.stderr);
        assert_eq!(o.status.code(), Some(1), "{what}: {err}");
        assert!(err.contains("the array is compressed, so a read decodes whole chunks, a row of them at the least"), "{what}: {err}");
        let advice = if mem {
            "GB budget; give a larger --mem (gigabytes), or rewrite the store"
        } else {
            "GB budget, the default (70 percent of the tightest memory limit); rewrite the store"
        };
        assert!(
            err.contains(advice) && err.contains("--mem") == mem,
            "{what}: {err}"
        );
        assert_eq!(fs::read(dir.join("out.rsf")).unwrap(), b"keep me", "{what}");
    };
    // every tool that takes --mem, however it opens its input
    for tool in [
        &["smooth", "--rect=1=2"][..],
        &["transp"],
        &["detrend", "--knot=2", "--trendout=t.rsf"],
        &["winselect", "--keep=0.5"],
    ] {
        let o = gb(&dir, &[tool, &["--mem=2e-7", "z.zarr", "out.rsf"]].concat())
            .output()
            .unwrap();
        assert!(
            String::from_utf8_lossy(&o.stderr).contains("(2 samples along axis 3, the slowest,"),
            "{tool:?}"
        );
        refused(o, tool[0], true);
    }
    assert!(!dir.join("t.rsf").exists());
    // a chain's --mem also holds the stores its steps read beside the
    // input, a block at a time: matchfilter's --green and the plane-wave
    // tools' --dip
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    for step in [
        &["matchfilter", "--green=z.zarr"][..],
        &["pwd", "--dip=z.zarr"],
        &["pwsmooth", "--dip=z.zarr"],
    ] {
        let o = gb(
            &dir,
            &[
                &["chain", "--mem=2e-7", "in.rsf", "out.rsf", "--"][..],
                step,
            ]
            .concat(),
        )
        .output()
        .unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            err.contains(&format!("chain: {}: z.zarr:", step[0]))
                && err.contains("more than the 0.000000199 GB budget"),
            "{step:?}: {err}"
        );
        refused(o, step[0], true);
    }
    // winselect opens a store a second time, for the windows it keeps
    ok(gb(
        &dir,
        &["winselect", "--keep=0.5", "--mem=1", "z.zarr", "w.rsf"],
    )
    .output()
    .unwrap());
    let kept = read_rsf(&dir.join("w.rsf")).2;
    assert!(
        !kept.is_empty() && kept.len().is_multiple_of(6 * 5) && kept.iter().all(|&x| x == 0.0),
        "{} samples",
        kept.len()
    );
    // enough --mem reads it, and a tool with none reads it on its default budget
    ok(gb(&dir, &["transp", "--mem=1", "z.zarr", "t.rsf"])
        .output()
        .unwrap());
    ok(gb(&dir, &["cp", "z.zarr", "c.rsf"]).output().unwrap());
    assert_eq!(read_rsf(&dir.join("c.rsf")).2, vec![0.0; 8 * 6 * 5]);
    // a row of chunks no machine holds (8e14 bytes) is past that budget
    // too, which no option of cp raises, nor a tool's that was given none
    zstd_store(
        &dir,
        "huge.zarr",
        [8, 10_000_000, 10_000_000],
        [2, 5_000_000, 5_000_000],
    );
    refused(
        gb(&dir, &["cp", "huge.zarr", "out.rsf"]).output().unwrap(),
        "cp",
        false,
    );
    refused(
        gb(&dir, &["transp", "huge.zarr", "out.rsf"])
            .output()
            .unwrap(),
        "transp with no --mem",
        false,
    );
    // gb in reads no sample, and says what any store is, however large
    let o = ok(gb(&dir, &["in", "huge.zarr"]).output().unwrap());
    assert!(
        String::from_utf8_lossy(&o.stdout).contains("n3=8"),
        "{}",
        String::from_utf8_lossy(&o.stdout)
    );
    // (one chunk of 9.6e18 bytes, past what a program can address)
    zstd_store(
        &dir,
        "past.zarr",
        [2, 2_000_000_000, 600_000_000],
        [2, 2_000_000_000, 600_000_000],
    );
    let o = ok(gb(&dir, &["in", "past.zarr"]).output().unwrap());
    assert!(
        String::from_utf8_lossy(&o.stdout).contains("n3=2"),
        "{}",
        String::from_utf8_lossy(&o.stdout)
    );
}

#[test]
fn a_store_missing_a_chunk_its_writer_stored_is_read_with_a_note() {
    // a chunk never written holds the fill value, as zarr has it, but gb
    // stores every chunk and counts them, so one lost since (a partial
    // copy) is said on stderr; the store is read all the same, since
    // zarr-python deletes a chunk another writer fills with zeros
    let dir = workdir("store_missing");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["window", "in.rsf", "s.zarr"]).output().unwrap());
    // n1=4 by n2=3 is one chunk, so every sample was in the one removed
    let chunks = files_under(&dir.join("s.zarr").join("c"));
    assert_eq!(chunks.len(), 1);
    fs::remove_file(&chunks[0]).unwrap();
    let o = gb(&dir, &["window", "s.zarr", "t.rsf"]).output().unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        o.status.success() && err.contains("1 of the 1 chunks its writer stored are not there"),
        "{err}"
    );
    assert_eq!(read_rsf(&dir.join("t.rsf")).2, vec![0.0; N1 * N2]);
}

#[test]
fn a_store_takes_no_layout_and_never_replaces_other_data() {
    let dir = workdir("store_refusals");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let o = gb(&dir, &["window", "--rsf-reldatapath", "in.rsf", "p.zarr"])
        .output()
        .unwrap();
    assert!(!o.status.success() && !dir.join("p.zarr").exists());
    fs::create_dir_all(dir.join("mine")).unwrap();
    fs::write(dir.join("mine").join("keep.txt"), b"keep").unwrap();
    let o = gb(&dir, &["window", "in.rsf", "mine"]).output().unwrap();
    assert!(!o.status.success());
    assert_eq!(
        fs::read(dir.join("mine").join("keep.txt")).unwrap(),
        b"keep"
    );
}

#[test]
fn transp_and_chain_read_and_write_stores() {
    let dir = workdir("store_tools");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["window", "in.rsf", "in.zarr"]).output().unwrap());
    ok(gb(&dir, &["transp", "in.zarr", "t.zarr"]).output().unwrap());
    assert_eq!(store_samples(&dir, "t.zarr"), transposed(&samples()));
    ok(gb(
        &dir,
        &["chain", "in.zarr", "c.zarr", "--", "transp", ":", "transp"],
    )
    .output()
    .unwrap());
    assert_eq!(store_samples(&dir, "c.zarr"), samples());
}

/// Run `gb args` with `input` on stdin; its stdout.
fn piped(dir: &Path, args: &[&str], input: &[u8]) -> Vec<u8> {
    let mut child = gb(dir, args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = child.stdin.take().unwrap();
    let input = input.to_vec();
    let feed = std::thread::spawn(move || stdin.write_all(&input));
    let o = ok(child.wait_with_output().unwrap());
    feed.join().unwrap().unwrap();
    o.stdout
}

#[test]
fn a_pipe_is_an_arrow_stream_read_back_by_gb() {
    let dir = workdir("arrow_pipe");
    let stream = piped(&dir, &["transp"], &packed(&samples()));
    assert_eq!(
        &stream[..4],
        &[0xff; 4],
        "an arrow stream starts with its continuation marker"
    );
    assert!(
        files_under(&dir.join("dp")).is_empty(),
        "a stream needs no binary under GB_DATAPATH"
    );
    // gb reads the stream on stdin and writes RSF when asked
    let back = piped(&dir, &["transp", "--format=rsf"], &stream);
    fs::write(dir.join("back.rsf"), back).unwrap();
    assert_eq!(read_rsf(&dir.join("back.rsf")).2, samples());
}

#[test]
fn arrows_files_named_or_redirected_are_the_same_stream() {
    let dir = workdir("arrow_files");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["window", "in.rsf", "named.arrows"])
        .output()
        .unwrap());
    let out = File::create(dir.join("redirected.arrows")).unwrap();
    ok(gb(&dir, &["window", "in.rsf"])
        .stdout(out)
        .output()
        .unwrap());
    assert_eq!(
        fs::read(dir.join("named.arrows")).unwrap(),
        fs::read(dir.join("redirected.arrows")).unwrap()
    );
    ok(gb(&dir, &["window", "named.arrows", "back.rsf"])
        .output()
        .unwrap());
    assert_eq!(read_rsf(&dir.join("back.rsf")).2, samples());
    // a stream has no layouts
    assert!(
        !gb(&dir, &["window", "--rsf-reldatapath", "in.rsf", "p.arrows"])
            .output()
            .unwrap()
            .status
            .success()
    );
    assert!(!dir.join("p.arrows").exists());
}

#[test]
fn a_pipe_cut_before_its_end_marker_fails_downstream() {
    // every sample sent, then the tool died: a shell without pipefail
    // drops its status, so the next tool has to notice
    let dir = workdir("arrow_cut");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["window", "in.rsf", "a.arrows"])
        .output()
        .unwrap());
    let mut a = fs::read(dir.join("a.arrows")).unwrap();
    a.truncate(a.len() - 8);
    fs::write(dir.join("cut.arrows"), &a).unwrap();
    let o = gb(&dir, &["window", "--format=rsf"])
        .stdin(File::open(dir.join("cut.arrows")).unwrap())
        .output()
        .unwrap();
    assert!(!o.status.success());
    assert!(
        String::from_utf8_lossy(&o.stderr).contains("end marker"),
        "{}",
        String::from_utf8_lossy(&o.stderr)
    );
}

#[test]
fn a_dash_output_takes_the_format_it_is_given() {
    let dir = workdir("dash_format");
    let input = packed(&samples());
    // rsf on a pipe, packed since a pipe has no name
    let rsf = piped(&dir, &["transp", "-", "-", "--format=rsf"], &input);
    fs::write(dir.join("rsf.rsf"), &rsf).unwrap();
    let (hdr, bin, data) = read_rsf(&dir.join("rsf.rsf"));
    assert_eq!(
        bin,
        Path::new("stdin"),
        "a pipe should get a packed file:\n{hdr}"
    );
    assert_eq!(data, transposed(&samples()));
    // arrow, also given outright, and through -o
    let arrow = piped(&dir, &["transp", "-o", "-", "--format=arrow"], &input);
    assert_eq!(&arrow[..4], &[0xff; 4]);
    // a store is a directory, which stdout can't be
    let o = gb(&dir, &["transp", "-", "-", "--format=zarr"])
        .stdin(File::open(dir.join("rsf.rsf")).unwrap())
        .output()
        .unwrap();
    assert!(
        !o.status.success() && String::from_utf8_lossy(&o.stderr).contains("standard output"),
        "{}",
        String::from_utf8_lossy(&o.stderr)
    );
}

#[test]
fn format_beats_the_name_and_the_redirect() {
    let dir = workdir("format_wins");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    // a name with no extension would be a store
    ok(gb(&dir, &["window", "--format=rsf", "in.rsf", "plain"])
        .output()
        .unwrap());
    assert!(dir.join("plain").is_file());
    assert_eq!(read_rsf(&dir.join("plain")).2, samples());
    ok(gb(&dir, &["window", "--format=arrow", "in.rsf", "s.out"])
        .output()
        .unwrap());
    assert_eq!(&fs::read(dir.join("s.out")).unwrap()[..4], &[0xff; 4]);
    ok(gb(&dir, &["window", "--format=zarr", "in.rsf", "z.rsf"])
        .output()
        .unwrap());
    assert!(dir.join("z.rsf").join("zarr.json").is_file());
    // stdout redirected onto a .rsf file is written as arrow when asked
    let out = File::create(dir.join("r.rsf")).unwrap();
    ok(gb(&dir, &["window", "--format=arrow", "in.rsf"])
        .stdout(out)
        .output()
        .unwrap());
    assert_eq!(&fs::read(dir.join("r.rsf")).unwrap()[..4], &[0xff; 4]);
}

#[test]
fn rsf_datapaths_are_only_for_rsf_and_named_outputs() {
    let dir = workdir("rsf_datapaths");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    // with a named rsf output they pick where the samples go
    ok(gb(
        &dir,
        &["window", "--format=rsf", "--rsf-reldatapath", "in.rsf", "b"],
    )
    .output()
    .unwrap());
    assert!(dir.join("b@").is_file());
    // with another format they are refused, before anything is written
    for (fmt, name) in [("zarr", "z.zarr"), ("arrow", "a.arrows")] {
        let o = gb(
            &dir,
            &[
                "window",
                &format!("--format={fmt}"),
                "--rsf-reldatapath",
                "in.rsf",
                name,
            ],
        )
        .output()
        .unwrap();
        assert!(
            !o.status.success(),
            "--format {fmt} with --rsf-reldatapath should be refused"
        );
        assert!(!dir.join(name).exists());
    }
    // the old flags are gone
    for old in [
        &["--pack"][..],
        &["--rsf-binary", "beside"],
        &["--rsf-datapath", "s"],
    ] {
        let o = gb(
            &dir,
            &[&["window"][..], old, &["in.rsf", "old.rsf"]].concat(),
        )
        .output()
        .unwrap();
        assert!(!o.status.success(), "{old:?} should be refused");
    }
    // both at once put the binary in two places
    let o = gb(
        &dir,
        &[
            "window",
            "--rsf-reldatapath",
            "--rsf-absdatapath=s",
            "in.rsf",
            "c.rsf",
        ],
    )
    .output()
    .unwrap();
    assert!(
        !o.status.success(),
        "--rsf-reldatapath with --rsf-absdatapath should be refused"
    );
    assert!(!dir.join("c.rsf").exists());
    // on a pipe either is refused: a pipe has no name to place a binary by
    for flag in ["--rsf-reldatapath", "--rsf-absdatapath"] {
        let o = gb(&dir, &["transp", "--format=rsf", flag])
            .stdin(File::open(dir.join("in.rsf")).unwrap())
            .stdout(Stdio::piped())
            .output()
            .unwrap();
        assert!(!o.status.success(), "{flag} on a pipe should be refused");
        assert!(
            String::from_utf8_lossy(&o.stderr).contains("a pipe has no name"),
            "{}",
            String::from_utf8_lossy(&o.stderr)
        );
    }
}

#[test]
fn a_relative_datapath_moves_with_its_header() {
    let dir = workdir("reldatapath");
    fs::create_dir_all(dir.join("proj")).unwrap();
    fs::write(dir.join("proj").join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(
        &dir.join("proj"),
        &["transp", "--rsf-reldatapath=bin/sub", "in.rsf", "out.rsf"],
    )
    .output()
    .unwrap());
    let hdr = fs::read_to_string(dir.join("proj").join("out.rsf")).unwrap();
    let want = Path::new("bin").join("sub").join("out.rsf@");
    assert!(
        hdr.contains(&format!("in=\"{}\"", want.display())),
        "in= should be relative:\n{hdr}"
    );
    // the whole project moved: the header still finds its samples
    fs::rename(dir.join("proj"), dir.join("moved")).unwrap();
    assert_eq!(
        read_rsf(&dir.join("moved").join("out.rsf")).2,
        transposed(&samples())
    );
    // a sibling directory is still relative
    ok(gb(
        &dir.join("moved"),
        &["transp", "--rsf-reldatapath=../bins", "in.rsf", "up.rsf"],
    )
    .output()
    .unwrap());
    assert!(dir.join("bins").join("up.rsf@").is_file());
    assert_eq!(
        read_rsf(&dir.join("moved").join("up.rsf")).2,
        transposed(&samples())
    );
    assert!(files_under(&dir.join("dp")).is_empty() && files_under(&cache_root(&dir)).is_empty());
}

#[test]
fn a_d_or_o_that_is_not_a_number_reads_as_its_default_and_says_so() {
    let dir = workdir("not_a_number");
    let bin: Vec<u8> = (0..8).flat_map(|k| (k as f32).to_ne_bytes()).collect();
    fs::write(dir.join("x.bin"), &bin).unwrap();
    for (key, tok, dflt) in [("d1", "0,004", "1"), ("o1", "4e-3s", "0")] {
        let other = if key == "d1" { "o1=2" } else { "d1=0.5" };
        let fmt = "esize=4 data_format=\"native_float\" in=\"x.bin\"";
        fs::write(
            dir.join("in.rsf"),
            format!("n1=8 {key}={tok} {other} {fmt}\n"),
        )
        .unwrap();
        let o = ok(gb(&dir, &["window", "--n=1=4", "in.rsf", "out.rsf"])
            .output()
            .unwrap());
        let err = String::from_utf8_lossy(&o.stderr).to_string();
        let said = format!(
            "window: note: 'in.rsf' has {key}={tok}, which is not a number, so it reads as the default, {key}={dflt};"
        );
        assert_eq!(err.lines().count(), 1, "{err}");
        assert!(err.starts_with(&said), "{err}");
        // in a chain, the step that read it says it
        let o = ok(gb(
            &dir,
            &[
                "chain",
                "in.rsf",
                "c.rsf",
                "--",
                "smooth",
                "--rect=1=2",
                ":",
                "window",
                "--n=1=4",
            ],
        )
        .output()
        .unwrap());
        let err = String::from_utf8_lossy(&o.stderr).to_string();
        assert!(
            err.starts_with(&said.replace("window:", "smooth:")) && err.lines().count() == 1,
            "{err}"
        );
        let hdr = String::from_utf8_lossy(&fs::read(dir.join("out.rsf")).unwrap()).to_string();
        assert!(
            hdr.contains(&format!("{key}={dflt}")) && hdr.contains(other),
            "{hdr}"
        );
        // what was written holds the default, so the next tool says nothing
        let o = ok(gb(&dir, &["window", "--n=1=2", "out.rsf", "out2.rsf"])
            .output()
            .unwrap());
        assert!(
            o.stderr.is_empty(),
            "{}",
            String::from_utf8_lossy(&o.stderr)
        );
    }
}

#[test]
fn a_file_too_many_is_named_and_refused() {
    let dir = workdir("too_many");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let named =
        "the output is named by --out (or -o), so every file is an input, and one input is read";
    for (args, extra, why) in [
        (
            &["window", "in.rsf", "--out=o.rsf", "b.rsf"][..],
            "b.rsf",
            named,
        ),
        (
            &["window", "in.rsf", "b.rsf", "-o", "o.rsf"],
            "b.rsf",
            named,
        ),
        (
            &["window", "in.rsf", "b.rsf", "o.rsf"],
            "o.rsf",
            "one input is read and one output written",
        ),
    ] {
        let o = gb(&dir, args).output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(!o.status.success() && !dir.join("o.rsf").exists() && !dir.join("b.rsf").exists());
        assert!(
            err.contains(&format!("'{extra}' is one file too many: {why}")),
            "{err}"
        );
    }
}

#[test]
fn a_count_of_zero_is_refused_where_it_is_given() {
    // counts are NonZeroUsize from the command line on, so the refusal is
    // clap's, before any file is opened, and names the value
    let dir = workdir("zero_count");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    for args in [
        &["window", "--n=1=0", "in.rsf", "o.rsf"][..],
        &["window", "--j=2=0", "in.rsf", "o.rsf"],
        &["smooth", "--rect=1=0", "in.rsf", "o.rsf"],
        &["smooth", "--repeat=0", "in.rsf", "o.rsf"],
        &["bandpass", "--flo=1", "--nlo=0", "in.rsf", "o.rsf"],
        &["fft1", "--n1=0", "in.rsf", "o.rsf"],
        &["smooth", "--repeat=-2", "in.rsf", "o.rsf"],
    ] {
        let o = gb(&dir, args).output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(
            !o.status.success() && !dir.join("o.rsf").exists(),
            "{args:?}"
        );
        assert!(
            err.contains("is not a count; it must be at least 1"),
            "{args:?}: {err}"
        );
    }
}

#[test]
fn an_option_takes_its_value_after_an_equals_sign() {
    let dir = workdir("equals");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    // as the next word the value is refused, on a tool and on a chain's step
    for args in [
        &["window", "--n", "1=2", "in.rsf", "o.rsf"][..],
        &["chain", "in.rsf", "o.rsf", "--", "smooth", "--rect", "1=2"],
    ] {
        let o = gb(&dir, args).output().unwrap();
        assert!(!o.status.success(), "{args:?}");
        assert!(
            String::from_utf8_lossy(&o.stderr).contains("equal sign"),
            "{}",
            String::from_utf8_lossy(&o.stderr)
        );
        assert!(!dir.join("o.rsf").exists());
    }
    ok(gb(
        &dir,
        &["window", "--n=1=2", "--format=rsf", "in.rsf", "o.rsf"],
    )
    .output()
    .unwrap());
    // -o is the short one, and takes its file either way
    for o in [&["-o", "p.rsf"][..], &["-o=q.rsf"]] {
        let args: Vec<&str> = ["window", "--n=1=2", "in.rsf"]
            .iter()
            .chain(o)
            .copied()
            .collect();
        ok(gb(&dir, &args).output().unwrap());
    }
    assert!(dir.join("p.rsf").exists() && dir.join("q.rsf").exists());
    assert!(
        !gb(&dir, &["window", "-o", "p.rsf", "--out=q.rsf", "in.rsf"])
            .output()
            .unwrap()
            .status
            .success()
    );
}

#[test]
fn a_relative_datapath_refuses_an_absolute_directory() {
    let dir = workdir("reldatapath_abs");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let abs = dir.join("elsewhere");
    let o = gb(
        &dir,
        &[
            "window",
            &format!("--rsf-reldatapath={}", abs.display()),
            "in.rsf",
            "o.rsf",
        ],
    )
    .output()
    .unwrap();
    assert!(!o.status.success());
    assert!(
        String::from_utf8_lossy(&o.stderr).contains("absolute"),
        "{}",
        String::from_utf8_lossy(&o.stderr)
    );
    assert!(!dir.join("o.rsf").exists() && !abs.exists());
}

#[test]
fn a_failed_relative_datapath_removes_only_the_directories_it_made() {
    // the header promises three traces and the pipe holds two
    let dir = workdir("reldatapath_fail");
    fs::create_dir_all(dir.join("kept")).unwrap();
    let mut short = packed(&samples());
    short.truncate(short.len() - N1 * 4);
    let mut child = gb(
        &dir,
        &["fft1", "--rsf-reldatapath=kept/new/deeper", "-o", "out.rsf"],
    )
    .stdin(Stdio::piped())
    .stderr(Stdio::piped())
    .spawn()
    .unwrap();
    child.stdin.take().unwrap().write_all(&short).unwrap();
    assert!(!child.wait_with_output().unwrap().status.success());
    assert!(!dir.join("out.rsf").exists());
    assert!(
        !dir.join("kept").join("new").exists(),
        "the directories it made should be gone"
    );
    assert!(
        dir.join("kept").is_dir(),
        "a directory that was there stays"
    );
}

#[test]
fn the_environment_does_not_pick_a_pipes_format() {
    // GB_STREAM is gone: a pipe is an arrow stream unless the command says
    let dir = workdir("no_gb_stream");
    let mut child = gb(&dir, &["transp"])
        .env("GB_STREAM", "rsf")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(&packed(&samples()))
        .unwrap();
    let o = ok(child.wait_with_output().unwrap());
    assert_eq!(&o.stdout[..4], &[0xff; 4]);
}

/// A python to run the compat shim with, if there is one.
fn python() -> Option<&'static str> {
    ["python3", "python"].into_iter().find(|p| {
        Command::new(p)
            .arg("--version")
            .output()
            .is_ok_and(|o| o.status.success())
    })
}

#[test]
fn the_compat_shim_writes_rsf_whatever_the_name() {
    // the C tools write RSF to any name and any pipe, so the shim in front
    // of the rust gb has to as well
    let Some(py) = python() else {
        eprintln!("no python, skipping the compat shim");
        return;
    };
    let shim = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("..")
        .join("compat")
        .join("gb");
    let dir = workdir("compat_rsf");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let shim_cmd = |args: &[&str]| {
        let mut c = Command::new(py);
        c.arg(&shim)
            .args(args)
            .current_dir(&dir)
            .env("GB_RUST", GB)
            .env("GB_DATAPATH", dir.join("dp"));
        c
    };
    // the C rule, made by the shim: a named output splits under GB_DATAPATH
    ok(shim_cmd(&["window", "in.rsf", "split.rsf"])
        .output()
        .unwrap());
    let (_, bin, data) = read_rsf(&dir.join("split.rsf"));
    assert_under(&bin, &dir.join("dp"));
    assert_eq!(data, samples());
    ok(shim_cmd(&["window", "in.rsf", "out=plain", "pack=y"])
        .output()
        .unwrap());
    assert!(
        dir.join("plain").is_file(),
        "out=plain should be an RSF file, not a store"
    );
    assert_eq!(read_rsf(&dir.join("plain")).2, samples());
    let o = ok(shim_cmd(&["transp"])
        .stdin(File::open(dir.join("in.rsf")).unwrap())
        .stdout(Stdio::piped())
        .output()
        .unwrap());
    fs::write(dir.join("piped.rsf"), &o.stdout).unwrap();
    assert_eq!(read_rsf(&dir.join("piped.rsf")).2, transposed(&samples()));
}

#[test]
fn an_empty_axis_1_into_a_store_is_a_store_of_nothing() {
    let dir = workdir("empty1_store");
    let mut v = b"n1=0\nn2=5\ndata_format=\"native_float\"\nin=\"stdin\"\n".to_vec();
    v.extend_from_slice(SEP);
    fs::write(dir.join("e.rsf"), v).unwrap();
    ok(gb(&dir, &["window", "--f=2=1", "e.rsf", "w.zarr"])
        .output()
        .unwrap());
    ok(gb(&dir, &["window", "w.zarr", "back.rsf"])
        .output()
        .unwrap());
    let (hdr, _, data) = read_rsf(&dir.join("back.rsf"));
    assert!(
        data.is_empty() && hdr.contains("n1=0") && hdr.contains("n2=4"),
        "{hdr}"
    );
}

#[test]
fn an_in_naming_a_directory_is_refused() {
    let dir = workdir("dir_bin");
    fs::create_dir_all(dir.join("adir")).unwrap();
    fs::write(
        dir.join("h.rsf"),
        "n1=4\nn2=3\ndata_format=\"native_float\"\nin=\"adir\"\n",
    )
    .unwrap();
    let o = gb(&dir, &["window", "h.rsf", "out.rsf"]).output().unwrap();
    let e = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && e.contains("in= names a directory, not a file"),
        "{e}"
    );
}

/// A named pipe at `p`.
#[cfg(unix)]
fn mkfifo(p: &Path) {
    assert!(
        Command::new("mkfifo").arg(p).status().unwrap().success(),
        "mkfifo {}",
        p.display()
    );
}

/// What `c` gives, or a failure when it is still running after `secs`
/// (waiting on a pipe, the fault these tests are about).
#[cfg(unix)]
fn within(mut c: Command, secs: u64) -> Output {
    use std::time::{Duration, Instant};
    let mut child = c
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let end = Instant::now() + Duration::from_secs(secs);
    while child.try_wait().unwrap().is_none() {
        if Instant::now() > end {
            let _ = child.kill();
            panic!("gb still running after {secs} s, waiting on a pipe");
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    child.wait_with_output().unwrap()
}

/// gb `args` in `dir` reading `bytes` through the named pipe `in.fifo`,
/// with stdin empty, so a read from stdin instead would come up short.
#[cfg(unix)]
fn through_fifo(dir: &Path, args: &[&str], bytes: Vec<u8>) -> Output {
    let fifo = dir.join("in.fifo");
    mkfifo(&fifo);
    let writer = {
        let fifo = fifo.clone();
        std::thread::spawn(move || {
            let _ = File::create(&fifo).and_then(|mut f| f.write_all(&bytes));
        })
    };
    let o = within(gb(dir, args), 20);
    // a gb that never opened the pipe leaves the writer waiting for a reader
    if !writer.is_finished() {
        let _ = File::open(&fifo);
    }
    writer.join().unwrap();
    o
}

#[cfg(unix)]
#[test]
fn a_packed_input_through_a_named_pipe_is_read_from_that_pipe() {
    let dir = workdir("fifo_packed");
    ok(through_fifo(
        &dir,
        &["window", "in.fifo", "out.rsf", "--format=rsf"],
        packed(&samples()),
    ));
    assert_eq!(read_rsf(&dir.join("out.rsf")).2, samples());
}

#[cfg(unix)]
#[test]
fn an_arrow_stream_through_a_named_pipe_is_read_from_that_pipe() {
    let dir = workdir("fifo_arrow");
    let stream = piped(&dir, &["window"], &packed(&samples()));
    ok(through_fifo(
        &dir,
        &["window", "in.fifo", "out.rsf", "--format=rsf"],
        stream,
    ));
    assert_eq!(read_rsf(&dir.join("out.rsf")).2, samples());
}

#[cfg(unix)]
#[test]
fn an_in_naming_a_named_pipe_is_refused_without_waiting() {
    let dir = workdir("fifo_bin");
    mkfifo(&dir.join("bin.fifo"));
    fs::write(
        dir.join("h.rsf"),
        "n1=4\nn2=3\ndata_format=\"native_float\"\nin=\"bin.fifo\"\n",
    )
    .unwrap();
    let o = within(gb(&dir, &["window", "h.rsf", "out.rsf"]), 20);
    let e = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && e.contains("in= names a named pipe, not a file"),
        "{e}"
    );
}

#[test]
fn an_arrow_input_named_stdin_is_still_an_input() {
    let dir = workdir("arrow_named_stdin");
    let stream = piped(&dir, &["window"], &packed(&samples()));
    fs::write(dir.join("stdin"), &stream).unwrap();
    // a second name for the same file, which only the reader's own list
    // of the files it reads can tell (the command line names differ)
    fs::hard_link(dir.join("stdin"), dir.join("alias")).unwrap();
    let o = gb(&dir, &["window", "stdin", "alias"]).output().unwrap();
    let e = String::from_utf8_lossy(&o.stderr);
    assert!(!o.status.success() && e.contains("also an input"), "{e}");
    assert_eq!(
        fs::read(dir.join("stdin")).unwrap(),
        stream,
        "the input is untouched"
    );
}

/// gb in `dir` as `gb(dir, ..)` runs it, but with its standard streams on
/// a terminal, through the system's `script`: what the terminal showed
/// (stdout and stderr both) and whether gb succeeded. Linux's `script`
/// (util-linux) takes the command as one shell line, so each word is
/// quoted for `sh`. The BSDs' and macOS's take it as words after the file.
/// `w` as one word for `sh`: in single quotes, a single quote in it
/// closed, escaped and reopened.
#[cfg(unix)]
fn sh_quote(w: &str) -> String {
    format!("'{}'", w.replace('\'', r"'\''"))
}

#[cfg(unix)]
fn on_a_terminal(dir: &Path, args: &[&str]) -> (bool, Vec<u8>) {
    let mut c = Command::new("script");
    if cfg!(target_os = "linux") {
        let line = std::iter::once(GB)
            .chain(args.iter().copied())
            .map(sh_quote)
            .collect::<Vec<_>>()
            .join(" ");
        c.args(["-qec", &line, "/dev/null"]);
    } else {
        c.args(["-q", "/dev/null", GB]).args(args);
    }
    let o = c
        .current_dir(dir)
        .env("GB_DATAPATH", dir.join("dp"))
        .env("HOME", dir.join("home"))
        .env("XDG_CACHE_HOME", dir.join("cache"))
        .stdin(Stdio::null())
        .output()
        .unwrap();
    (o.status.success(), o.stdout)
}

#[cfg(unix)]
#[test]
fn format_rsf_to_a_terminal_is_refused() {
    let dir = workdir("tty-rsf");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let (ok, shown) = on_a_terminal(&dir, &["transp", "--format=rsf", "in.rsf"]);
    let shown_text = String::from_utf8_lossy(&shown);
    assert!(!ok, "gb should refuse a terminal:\n{shown_text}");
    assert!(
        !shown_text.contains("n1="),
        "no header should reach a terminal:\n{shown_text}"
    );
    assert!(
        shown_text.contains("name the output"),
        "the refusal should say what to do:\n{shown_text}"
    );
}

/// Standard output named as a file (`-o /dev/stdout`) is standard output:
/// refused on a terminal, in words for someone who did name an output.
#[cfg(unix)]
#[test]
fn standard_output_by_its_name_is_refused_on_a_terminal() {
    let dir = workdir("tty-named");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    for format in ["--format=rsf", "--format=arrow"] {
        let (ok, shown) = on_a_terminal(&dir, &["transp", format, "in.rsf", "-o", "/dev/stdout"]);
        let shown_text = String::from_utf8_lossy(&shown);
        assert!(!ok, "gb should refuse a terminal:\n{shown_text}");
        assert!(
            shown_text.contains("'/dev/stdout' is standard output, which is a terminal"),
            "{format}:\n{shown_text}"
        );
        assert!(
            !shown_text.contains("name the output") && !shown_text.contains("n1="),
            "{format}:\n{shown_text}"
        );
    }
}

#[cfg(unix)]
#[test]
fn arrow_to_a_terminal_is_refused() {
    let dir = workdir("tty-arrow");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    let (ok, shown) = on_a_terminal(&dir, &["transp", "in.rsf"]);
    let shown_text = String::from_utf8_lossy(&shown);
    assert!(!ok, "gb should refuse a terminal:\n{shown_text}");
    assert!(
        !shown_text.contains("ARROW1"),
        "no arrow stream should reach a terminal:\n{shown_text}"
    );
    assert!(
        shown_text.contains("name the output"),
        "the refusal should say what to do:\n{shown_text}"
    );
}

#[test]
fn in_describes_a_store_and_an_arrow_file_from_their_header() {
    let dir = workdir("in_any_format");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(&dir, &["put", "--shot=7", "in.rsf", "s.zarr"])
        .output()
        .unwrap());
    ok(
        gb(&dir, &["window", "--format=arrow", "in.rsf", "a.arrows"])
            .output()
            .unwrap(),
    );
    let rsf = String::from_utf8(ok(gb(&dir, &["in", "in.rsf"]).output().unwrap()).stdout).unwrap();
    // the counts: an RSF header may leave a d unstated (?), a store states it
    let axes = |t: &str| {
        t.split_whitespace()
            .filter(|w| w.starts_with('n') && w.contains('='))
            .map(str::to_string)
            .collect::<Vec<_>>()
    };
    for (name, form) in [("s.zarr", "zarr"), ("a.arrows", "arrow")] {
        let t = String::from_utf8(ok(gb(&dir, &["in", name]).output().unwrap()).stdout).unwrap();
        assert!(t.contains(&format!("type=float32 form={form}")), "{t}");
        assert_eq!(axes(&t), axes(&rsf), "{t}");
        assert_eq!(t.lines().last(), rsf.lines().last());
    }
    let j = String::from_utf8(ok(gb(&dir, &["in", "--json", "s.zarr"]).output().unwrap()).stdout)
        .unwrap();
    assert!(
        j.contains("\"in\":null") && j.contains("\"keys\":{\"shot\":\"7\"}"),
        "{j}"
    );
}

/// gb in reads a pipe on its standard input to its end, so the program
/// writing a binary far past a pipe's buffer finishes (issue #583): 8 MB
/// after the header, where gb in was done after its first 64 KiB.
#[test]
fn in_reads_a_pipe_to_its_end_so_its_writer_finishes() {
    let dir = workdir("in_pipe");
    let n = 2_000_000;
    let mut bytes =
        format!("n1={n}\nesize=4\ndata_format=\"native_float\"\nin=\"stdin\"\n\n").into_bytes();
    bytes.extend_from_slice(SEP);
    bytes.resize(bytes.len() + 4 * n, 0);
    let mut child = gb(&dir, &["in"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut stdin = child.stdin.take().unwrap();
    let wrote = stdin.write_all(&bytes);
    drop(stdin);
    let o = child.wait_with_output().unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(wrote.is_ok(), "{wrote:?}: {err}");
    assert!(o.status.success(), "{err}");
    assert!(
        String::from_utf8_lossy(&o.stdout).contains("n1=2000000"),
        "{err}"
    );
}

/// An arrow stream on gb in's standard input is refused by name at any
/// length: one past 1 MiB was refused as a header over the cap, before
/// its marker was looked at.
#[test]
fn in_names_an_arrow_stream_on_its_standard_input_at_any_length() {
    let dir = workdir("in_arrow_stdin");
    for n in ["100", "400000"] {
        let arrow = ok(gb(&dir, &["spike", &format!("--n=1={n}")])
            .output()
            .unwrap())
        .stdout;
        assert_eq!(&arrow[..4], &[0xff; 4]);
        let mut child = gb(&dir, &["in"])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        let mut stdin = child.stdin.take().unwrap();
        // gb in stops reading once it refuses, so the write may break
        let _ = stdin.write_all(&arrow);
        drop(stdin);
        let o = child.wait_with_output().unwrap();
        let err = String::from_utf8_lossy(&o.stderr);
        assert!(!o.status.success(), "{n} samples: {err}");
        assert!(
            err.contains("'stdin' is an arrow stream"),
            "{n} samples: {err}"
        );
    }
}

#[test]
fn what_rsf_cannot_hold_or_memory_cannot_take_is_refused_before_any_output() {
    let dir = workdir("refused_first");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    fs::write(dir.join("out.rsf"), b"keep me").unwrap();
    // a label with the binary separator is refused before the output is touched
    let o = gb(
        &dir,
        &["put", "--label1=a\x0c\x0c\x04b", "in.rsf", "out.rsf"],
    )
    .output()
    .unwrap();
    assert!(!o.status.success());
    assert!(
        String::from_utf8_lossy(&o.stderr).contains("binary separator"),
        "{}",
        String::from_utf8_lossy(&o.stderr)
    );
    assert_eq!(fs::read(dir.join("out.rsf")).unwrap(), b"keep me");
    // one trace past the memory budget is refused, not allocated
    let o = gb(&dir, &["resamp", "--d1=1e-15", "in.rsf", "out.rsf"])
        .output()
        .unwrap();
    assert!(!o.status.success());
    assert!(
        String::from_utf8_lossy(&o.stderr).contains("a whole trace"),
        "{}",
        String::from_utf8_lossy(&o.stderr)
    );
    assert_eq!(fs::read(dir.join("out.rsf")).unwrap(), b"keep me");
}

/// gb fft3 holds each thread's line and scratch along axis 1 to --mem: a
/// prime length past it is refused before the output exists, naming
/// --opt, and --opt's fast length then runs within the same budget.
#[test]
fn fft3_holds_its_lines_along_axis_1_to_mem() {
    let dir = workdir("fft3-mem");
    let mut v =
        b"n1=64\nd1=0.004\nn2=2\ndata_format=\"native_complex\"\nesize=8\nin=\"stdin\"\n".to_vec();
    v.extend_from_slice(SEP);
    for i in 0..128 {
        v.extend_from_slice(&(i as f32 * 0.3).sin().to_ne_bytes());
        v.extend_from_slice(&0f32.to_ne_bytes());
    }
    fs::write(dir.join("c.rsf"), v).unwrap();
    let o = gb(
        &dir,
        &[
            "fft3",
            "--axis=1",
            "--n=1000003",
            "--mem=0.1",
            "c.rsf",
            "s.rsf",
        ],
    )
    .output()
    .unwrap();
    let err = String::from_utf8_lossy(&o.stderr);
    assert!(
        !o.status.success() && err.contains("on 1 thread") && err.contains("--opt (a length"),
        "{err}"
    );
    assert!(!dir.join("s.rsf").exists());
    ok(gb(
        &dir,
        &[
            "fft3",
            "--axis=1",
            "--n=1000003",
            "--opt",
            "--mem=0.1",
            "c.rsf",
            "s.rsf",
        ],
    )
    .output()
    .unwrap());
    let (hdr, _, data) = read_rsf(&dir.join("s.rsf"));
    assert!(
        hdr.contains("n1=1000065") && data.len() == 2 * 2 * 1000065,
        "{hdr}"
    );
}

#[test]
fn a_refusal_of_the_parser_is_one_line_that_names_the_tool() {
    // the line every refusal of a tool's own takes, at the same status,
    // and the program's name where no tool is named; help still shows
    let dir = workdir("clap-line");
    for (bin, args, line) in [
        (
            GB,
            &["firstmotion", "--before=0"][..],
            "firstmotion: invalid value '0' for '--before=<BEFORE>': 0 is not a finite number above zero; gb firstmotion --help lists what it takes\n",
        ),
        (
            GB,
            &["resamp", "--d1", "0"][..],
            "resamp: equal sign is needed when assigning values to '--d1=<D1>'; gb resamp --help lists what it takes\n",
        ),
        (
            GB,
            &["detrend", "--type=bogus"][..],
            "detrend: invalid value 'bogus' for '--type=<type>' [possible values: spline, gauss]; gb detrend --help lists what it takes\n",
        ),
        (
            GB,
            &["nosie"][..],
            "gb: unrecognized subcommand 'nosie' (a similar subcommand exists: 'noise'); gb --help lists the tools\n",
        ),
        (
            GABBRO,
            &["nosie"][..],
            "gabbro: unrecognized subcommand 'nosie' (a similar subcommand exists: 'noise'); gabbro --help lists the tools\n",
        ),
        (
            GB,
            &["chain", "--", "resamp", "--d1=0"][..],
            "chain: resamp: invalid value '0' for '--d1=<D1>': 0 is not a finite number above zero; gb resamp --help lists what it takes\n",
        ),
        (
            GB,
            &["firstmotion", "--before=a  b"][..],
            "firstmotion: invalid value 'a  b' for '--before=<BEFORE>': 'a  b' is not a number; gb firstmotion --help lists what it takes\n",
        ),
        (
            GB,
            &["chain", "--", "resamp", "--help"][..],
            "chain: resamp: a step takes no --help or --version; run gb resamp --help\n",
        ),
        (
            GB,
            &["chain", "--", "nosie"][..],
            "chain: no tool named 'nosie'; gb --help lists the tools\n",
        ),
    ] {
        let o = gb_as(bin, &dir, args)
            .stdin(Stdio::null())
            .output()
            .unwrap();
        assert_eq!(o.status.code(), Some(1), "{args:?}");
        assert_eq!(String::from_utf8_lossy(&o.stderr), line, "{args:?}");
        assert!(o.stdout.is_empty(), "{args:?}");
    }
    let o = gb(&dir, &["resamp", "--help"]).output().unwrap();
    assert_eq!(o.status.code(), Some(0));
    assert!(String::from_utf8_lossy(&o.stdout).contains("--d1"));
}

/// spray's `--o` is the new axis's origin and `-o` names the output: the
/// two used to share an id, so `-o` was read as the origin and refused.
#[test]
fn spray_takes_its_origin_and_names_its_output() {
    let dir = workdir("spray_origin");
    fs::write(dir.join("in.rsf"), packed(&samples())).unwrap();
    ok(gb(
        &dir,
        &["spray", "--n=2", "--o=5", "in.rsf", "-o", "out.rsf"],
    )
    .output()
    .unwrap());
    let (hdr, _, data) = read_rsf(&dir.join("out.rsf"));
    // the new axis is axis 2 by default, so each trace comes twice
    assert!(hdr.contains("n2=2\nd2=1\no2=5\n"), "{hdr}");
    // the history names it as typed, so the line types back
    assert!(hdr.contains(" n:2 o:5 < "), "{hdr}");
    let want: Vec<f32> = samples().chunks(N1).flat_map(|t| [t, t].concat()).collect();
    assert_eq!(data, want);
}
