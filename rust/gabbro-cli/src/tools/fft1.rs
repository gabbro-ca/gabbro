// gb fft1: the real-to-complex fourier transform along axis 1, and its inverse.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: port of tools/fft1/main.c.

use clap::{Arg, ArgMatches, Command};
use gabbro_core::kernels::fft1::{
    forward_axis, good_size, half_len, inverse_axis, inverse_len, Complex, Fft1Plan, Norm, Replaced, KEY_D, KEY_LABEL,
    KEY_N, KEY_O, KEY_UNIT,
};
use gabbro_core::rsf::decode;
use gabbro_core::{bail, Format, Input, Output, Precision, Result, Sample};

use crate::cli;


pub fn command() -> Command {
    let cmd = Command::new("fft1")
        .about("Fourier transform along axis 1: real in, complex half spectrum out, and back")
        .long_about(
            "Forward, a real trace of n samples becomes the n/2+1 complex values of its non-negative \
             frequencies, X[f] = sum over t of x[t] exp(-2 pi i f t / n), the sign numpy.fft uses. Axis 1 \
             becomes frequency: o1=0, d1=1/(n d1), label1=\"Frequency\", and unit1 \"Hz\" when the input's \
             unit was \"s\" (otherwise \"1/<unit>\", or none). Every other axis is untouched. The forward \
             records the length it used, and the origin, interval, label and unit it replaced, as fft1_ \
             keys in the header.\n\n\
             --n1 zero-pads each trace to that length first (it never cuts: run window for that), and \
             --opt rounds the length up to the next one whose prime factors are 2, 3, 5, 7 and 11.\n\n\
             --inv takes a half spectrum back to a real trace of the recorded length (or --n1, or twice \
             the spectrum's length less two when the file says nothing), restoring the recorded axis. The \
             imaginary parts of the zero and Nyquist bins are ignored.\n\n\
             --norm names which direction carries the 1/n, as in numpy: backward (the default) divides \
             the inverse, ortho scales both by 1/sqrt(n), forward divides the forward. The transform is \
             done in double precision, a block of traces at a time.",
        )
        .arg(cli::flag("inv", "inverse: complex half spectrum in, real trace out"))
        .arg(
            Arg::new("norm")
                .long("norm")
                .value_parser(["backward", "ortho", "forward"])
                .default_value("backward")
                .help("which direction carries the 1/n, as in numpy"),
        )
        .arg(cli::int(
            "n1",
            "forward: zero-pad each trace to this length; inverse: the real length to restore when the header \
             does not say",
        ))
        .arg(cli::flag("opt", "forward: round the length up to the next one whose prime factors are 2, 3, 5, 7, 11"));
    cli::common(cmd, "the input")
}

fn decode_complex(bytes: &[u8], out: &mut [Complex<f32>]) {
    bytemuck::cast_slice_mut(out).copy_from_slice(bytes);
}

/// The next `buf.len()` bytes of the binary: borrowed from the map, or
/// read from the pipe into `buf`.
fn next_bytes<'a>(inp: &'a mut Input, pos: &mut usize, buf: &'a mut [u8]) -> Result<&'a [u8]> {
    let n = buf.len();
    if inp.mapped().is_some() {
        let m = inp.mapped().expect("mapped");
        if *pos + n > m.len() {
            bail!("the input ended early");
        }
        let s = &m[*pos..*pos + n];
        *pos += n;
        return Ok(s);
    }
    inp.read_exact(buf)?;
    Ok(buf)
}

pub fn run(m: &ArgMatches) -> Result<()> {
    let (inputs, output) = cli::files(m, 1)?;
    let inverse = m.get_flag("inv");
    let opt = m.get_flag("opt");
    let norm = Norm::parse(m.get_one::<String>("norm").map(String::as_str).unwrap_or("backward"))?;
    let n1_arg = m.get_one::<i64>("n1").copied();

    let mut inp = Input::open(inputs[0].as_deref())?;
    let fmt = inp.header.format;
    if inverse {
        if fmt != Format::NativeComplex {
            bail!("--inv wants a complex half spectrum; this input is not complex (a forward fft1 makes one)");
        }
    } else if Precision::of(fmt).is_none() {
        bail!("float or double data only; run dd first (--inv takes a complex spectrum back)");
    }

    let ax1 = inp.header.axis(1);
    let nin = ax1.n as i64;
    if inp.header.ndim() < 1 || nin < 1 {
        bail!("the input has no axis 1 to transform");
    }
    if ax1.d.is_nan() || ax1.d <= 0.0 {
        bail!(
            "axis 1 has no positive sampling interval (d1), so the transformed axis cannot be derived; put d1= \
             first"
        );
    }

    let nfft = if !inverse {
        let mut nfft = n1_arg.unwrap_or(nin);
        if nfft < nin {
            bail!("--n1 {nfft} is shorter than the input's {nin}: fft1 pads, it never cuts; run window first");
        }
        if nfft > i32::MAX as i64 {
            bail!("--n1 {nfft} is past the longest axis a header holds");
        }
        if opt {
            nfft = good_size(nfft as usize) as i64;
        }
        nfft
    } else {
        let nc = nin;
        let nfft = inverse_len(nc as usize, n1_arg, &recorded(&inp))? as i64;
        if opt {
            eprintln!("gb fft1: --opt means nothing on the inverse; ignored");
        }
        nfft
    };
    let (nfft, nin) = (nfft as usize, nin as usize);

    let ntr = match inp.header.size() {
        Some(s) => s as usize / nin,
        None => bail!("the input's size overflows"),
    };
    if ntr < 1 {
        bail!("the input holds no traces");
    }

    let plan = Fft1Plan::new(nfft);

    let mut out = cli::create_output("fft1", m, &inputs, output.as_deref())?;
    if !inverse {
        let (oax, rec) = forward_axis(&ax1, nfft)?;
        out.header.copy_meta(&inp.header, None)?;
        out.header.set_format(Format::NativeComplex);
        out.header.set_axis(1, &oax)?;
        out.header.put_int(KEY_N, nfft as i64);
        out.header.put_float(KEY_O, ax1.o);
        out.header.put_float(KEY_D, ax1.d);
        if let Some(l) = &rec.label {
            out.header.put_string(KEY_LABEL, l)?;
        }
        if let Some(u) = &rec.unit {
            out.header.put_string(KEY_UNIT, u)?;
        }
    } else {
        // the forward recorded the axis it replaced, so the round trip
        // gives back the typed values; a spectrum from elsewhere is derived
        let oax = inverse_axis(&ax1, nfft, &recorded(&inp));
        out.header.copy_meta(&inp.header, Some("fft1_"))?;
        out.header.set_format(Format::NativeFloat);
        out.header.set_axis(1, &oax)?;
    }

    // a block of traces at a time, so memory is a few megabytes, not the file
    let block = plan.block_traces(nin, ntr);
    if inverse {
        inverse_blocks(&mut inp, &mut out, &plan, norm, ntr, block)?;
    } else {
        match inp.precision()? {
            Precision::Single => forward_blocks::<f32>(&mut inp, &mut out, &plan, norm, nin, ntr, block)?,
            Precision::Double => forward_blocks::<f64>(&mut inp, &mut out, &plan, norm, nin, ntr, block)?,
        }
    }
    out.finish()
}

/// What a forward transform recorded in this header, if it made it.
fn recorded(inp: &Input) -> Replaced {
    let h = &inp.header;
    Replaced {
        n: h.get_int(KEY_N),
        o: h.get_float(KEY_O),
        d: h.get_float(KEY_D),
        label: h.get(KEY_LABEL).map(str::to_string),
        unit: h.get(KEY_UNIT).map(str::to_string),
    }
}

/// Forward over `T` samples; the spectrum goes out as native_complex,
/// each f64 bin rounded once to f32 (RSF has no double complex).
fn forward_blocks<T: Sample>(
    inp: &mut Input,
    out: &mut Output,
    plan: &Fft1Plan,
    norm: Norm,
    nin: usize,
    ntr: usize,
    block: usize,
) -> Result<()> {
    let fmt = inp.header.format;
    let nc = half_len(plan.nfft());
    let zero = Complex::new(T::zero(), T::zero());
    let mut spec = vec![zero; block * nc];
    let mut spec32 = vec![Complex::new(0.0f32, 0.0); block * nc];
    let mut raw = vec![0u8; block * nin * size_of::<T>()];
    let (mut pos, mut done) = (0usize, 0usize);
    while done < ntr {
        let nb = (ntr - done).min(block);
        let bytes = next_bytes(inp, &mut pos, &mut raw[..nb * nin * size_of::<T>()])?;
        let reals = decode::<T>(bytes, fmt);
        plan.forward_into(&reals, nin, &mut spec[..nb * nc], norm);
        for (o, c) in spec32.iter_mut().zip(&spec[..nb * nc]) {
            *o = Complex::new(c.re.as_() as f32, c.im.as_() as f32);
        }
        out.write(bytemuck::cast_slice(&spec32[..nb * nc]))?;
        done += nb;
    }
    Ok(())
}

/// Inverse of a native_complex spectrum to f32 traces.
fn inverse_blocks(inp: &mut Input, out: &mut Output, plan: &Fft1Plan, norm: Norm, ntr: usize, block: usize) -> Result<()> {
    let (nfft, nc) = (plan.nfft(), half_len(plan.nfft()));
    let mut spec = vec![Complex::new(0.0f32, 0.0); block * nc];
    let mut reals = vec![0.0f32; block * nfft];
    let mut raw = vec![0u8; block * nc * 8];
    let (mut pos, mut done) = (0usize, 0usize);
    while done < ntr {
        let nb = (ntr - done).min(block);
        let bytes = next_bytes(inp, &mut pos, &mut raw[..nb * nc * 8])?;
        decode_complex(bytes, &mut spec[..nb * nc]);
        plan.inverse_into(&spec[..nb * nc], &mut reals[..nb * nfft], norm);
        out.write_reals(&reals[..nb * nfft])?;
        done += nb;
    }
    Ok(())
}
