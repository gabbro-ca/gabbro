// one error type for the core: a message, already worded for the user.
//
// SPDX-License-Identifier: Apache-2.0
// SPDX-FileCopyrightText: 2026 The gabbro authors
// Provenance: original work.

use std::fmt;

/// What kind of failure an error is: the input or the request is not
/// one the core can serve, a file or stream failed, or memory ran out.
/// The message is the same either way; the kind is for a caller that
/// handles them differently (the python bindings raise ValueError,
/// OSError and MemoryError).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ErrorKind {
    Invalid,
    Io,
    OutOfMemory,
}

/// An error from the core. The message is what a tool prints after its
/// name, so it is written for the person running the tool.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Error {
    kind: ErrorKind,
    msg: String,
}

pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    /// An input or request the core refuses.
    pub fn new(msg: impl Into<String>) -> Self {
        Error {
            kind: ErrorKind::Invalid,
            msg: msg.into(),
        }
    }

    /// A file or stream that failed.
    pub fn io(msg: impl Into<String>) -> Self {
        Error {
            kind: ErrorKind::Io,
            msg: msg.into(),
        }
    }

    /// Memory that could not be had.
    pub fn out_of_memory(msg: impl Into<String>) -> Self {
        Error {
            kind: ErrorKind::OutOfMemory,
            msg: msg.into(),
        }
    }

    pub fn kind(&self) -> ErrorKind {
        self.kind
    }

    pub fn message(&self) -> &str {
        &self.msg
    }

    /// The same error, its message led by `who` (the step of a chain
    /// that made it).
    pub fn from_step(self, who: &str) -> Self {
        Error {
            msg: format!("{who}: {}", self.msg),
            ..self
        }
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.msg)
    }
}

impl std::error::Error for Error {}

impl From<std::io::Error> for Error {
    fn from(e: std::io::Error) -> Self {
        match e.kind() {
            std::io::ErrorKind::OutOfMemory => Error::out_of_memory(e.to_string()),
            _ => Error::io(e.to_string()),
        }
    }
}

/// `Err(Error::new(format!(...)))`, shortened.
#[macro_export]
macro_rules! bail {
    ($($arg:tt)*) => {
        return Err($crate::Error::new(format!($($arg)*)))
    };
}
