//! JSON between Python objects and bytes, with the output of Python's `json`.
//!
//! The encoder matches `json.JSONEncoder(ensure_ascii=False, default=...)`
//! byte for byte on what it handles. Whatever it does not handle makes it stop
//! with `Stop::Fallback`, and the caller runs Python's encoder instead, which
//! then produces the result or raises the error. The decoder works the same
//! way against `json.loads`.

use std::ffi::{c_char, CString};
use std::io::Write;

use pyo3::ffi;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyFloat, PyList, PyString};

/// The deepest nesting either direction follows before it leaves the value to
/// Python, which reports a recursion or a circular reference properly.
const MAX_DEPTH: u32 = 200;

/// Why native encoding or decoding stopped.
pub enum Stop {
    /// Python's `json` must do this value.
    Fallback,
    /// A Python exception is set, raised by the `default` function.
    Error,
}

/// Writes Python objects as JSON.
pub struct Encoder<'a> {
    pub out: Vec<u8>,
    default: *mut ffi::PyObject,
    item_separator: &'a [u8],
    key_separator: &'a [u8],
    depth: u32,
}

impl<'a> Encoder<'a> {
    pub fn new(
        out: Vec<u8>,
        default: *mut ffi::PyObject,
        item_separator: &'a [u8],
        key_separator: &'a [u8],
    ) -> Self {
        Self {
            out,
            default,
            item_separator,
            key_separator,
            depth: 0,
        }
    }

    /// Write one object, in the order of checks of CPython's C encoder.
    ///
    /// # Safety
    /// The GIL is held and `obj` is a valid object.
    pub unsafe fn encode(&mut self, obj: *mut ffi::PyObject) -> Result<(), Stop> {
        if obj == ffi::Py_None() {
            self.out.extend_from_slice(b"null");
        } else if obj == ffi::Py_True() {
            self.out.extend_from_slice(b"true");
        } else if obj == ffi::Py_False() {
            self.out.extend_from_slice(b"false");
        } else if ffi::PyUnicode_Check(obj) != 0 {
            self.string(obj)?;
        } else if ffi::PyLong_Check(obj) != 0 {
            self.int(obj)?;
        } else if ffi::PyFloat_Check(obj) != 0 {
            self.float(obj)?;
        } else if ffi::PyList_Check(obj) != 0 {
            self.enter()?;
            self.out.push(b'[');
            let mut index = 0;
            // The size is read again each time: `default` runs Python code.
            while index < ffi::PyList_GET_SIZE(obj) {
                if index > 0 {
                    self.out.extend_from_slice(self.item_separator);
                }
                let item = ffi::PyList_GET_ITEM(obj, index);
                ffi::Py_INCREF(item);
                let result = self.encode(item);
                ffi::Py_DECREF(item);
                result?;
                index += 1;
            }
            self.out.push(b']');
            self.depth -= 1;
        } else if ffi::PyTuple_Check(obj) != 0 {
            self.enter()?;
            self.out.push(b'[');
            for index in 0..ffi::PyTuple_GET_SIZE(obj) {
                if index > 0 {
                    self.out.extend_from_slice(self.item_separator);
                }
                self.encode(ffi::PyTuple_GET_ITEM(obj, index))?;
            }
            self.out.push(b']');
            self.depth -= 1;
        } else if ffi::PyDict_CheckExact(obj) != 0 {
            self.dict(obj)?;
        } else if ffi::PyDict_Check(obj) != 0 {
            // A subclass may order or produce its items in its own way.
            return Err(Stop::Fallback);
        } else {
            self.enter()?;
            let converted = ffi::PyObject_CallOneArg(self.default, obj);
            if converted.is_null() {
                return Err(Stop::Error);
            }
            let result = self.encode(converted);
            ffi::Py_DECREF(converted);
            result?;
            self.depth -= 1;
        }
        Ok(())
    }

    fn enter(&mut self) -> Result<(), Stop> {
        self.depth += 1;
        if self.depth > MAX_DEPTH {
            return Err(Stop::Fallback);
        }
        Ok(())
    }

    unsafe fn dict(&mut self, obj: *mut ffi::PyObject) -> Result<(), Stop> {
        self.enter()?;
        self.out.push(b'{');
        let size = ffi::PyDict_Size(obj);
        let mut position: ffi::Py_ssize_t = 0;
        let mut key = std::ptr::null_mut();
        let mut value = std::ptr::null_mut();
        let mut first = true;
        while ffi::PyDict_Next(obj, &mut position, &mut key, &mut value) != 0 {
            if !first {
                self.out.extend_from_slice(self.item_separator);
            }
            first = false;
            // Held across `default`, which could drop them from the dict.
            ffi::Py_INCREF(key);
            ffi::Py_INCREF(value);
            let result = self.key(key).and_then(|()| {
                self.out.extend_from_slice(self.key_separator);
                self.encode(value)
            });
            ffi::Py_DECREF(key);
            ffi::Py_DECREF(value);
            result?;
            if ffi::PyDict_Size(obj) != size {
                // Changed while it was written: Python decides what that means.
                return Err(Stop::Fallback);
            }
        }
        self.out.push(b'}');
        self.depth -= 1;
        Ok(())
    }

    unsafe fn key(&mut self, key: *mut ffi::PyObject) -> Result<(), Stop> {
        if ffi::PyUnicode_Check(key) != 0 {
            return self.string(key);
        }
        self.out.push(b'"');
        if ffi::PyFloat_Check(key) != 0 {
            self.float(key)?;
        } else if key == ffi::Py_True() {
            self.out.extend_from_slice(b"true");
        } else if key == ffi::Py_False() {
            self.out.extend_from_slice(b"false");
        } else if key == ffi::Py_None() {
            self.out.extend_from_slice(b"null");
        } else if ffi::PyLong_Check(key) != 0 {
            self.int(key)?;
        } else {
            // Python raises its TypeError for the key.
            return Err(Stop::Fallback);
        }
        self.out.push(b'"');
        Ok(())
    }

    unsafe fn int(&mut self, obj: *mut ffi::PyObject) -> Result<(), Stop> {
        let mut overflow = 0;
        let value = ffi::PyLong_AsLongLongAndOverflow(obj, &mut overflow);
        if overflow == 0 {
            if value == -1 && !ffi::PyErr_Occurred().is_null() {
                ffi::PyErr_Clear();
                return Err(Stop::Fallback);
            }
            let mut buffer = itoa::Buffer::new();
            self.out.extend_from_slice(buffer.format(value).as_bytes());
            return Ok(());
        }
        let text = ffi::PyNumber_ToBase(obj, 10);
        if text.is_null() {
            ffi::PyErr_Clear();
            return Err(Stop::Fallback);
        }
        let result = self.raw_text(text);
        ffi::Py_DECREF(text);
        result
    }

    unsafe fn float(&mut self, obj: *mut ffi::PyObject) -> Result<(), Stop> {
        let value = ffi::PyFloat_AS_DOUBLE(obj);
        if value.is_nan() {
            self.out.extend_from_slice(b"NaN");
        } else if value.is_infinite() {
            self.out.extend_from_slice(if value > 0.0 {
                b"Infinity"
            } else {
                b"-Infinity"
            });
        } else {
            // `float.__repr__`, whatever the class of the object.
            let plain = ffi::PyFloat_FromDouble(value);
            if plain.is_null() {
                return Err(Stop::Error);
            }
            let text = ffi::PyObject_Repr(plain);
            ffi::Py_DECREF(plain);
            if text.is_null() {
                return Err(Stop::Error);
            }
            let result = self.raw_text(text);
            ffi::Py_DECREF(text);
            result?;
        }
        Ok(())
    }

    /// Append the text of a `str` as it is.
    unsafe fn raw_text(&mut self, text: *mut ffi::PyObject) -> Result<(), Stop> {
        let mut size: ffi::Py_ssize_t = 0;
        let data = ffi::PyUnicode_AsUTF8AndSize(text, &mut size);
        if data.is_null() {
            ffi::PyErr_Clear();
            return Err(Stop::Fallback);
        }
        self.out
            .extend_from_slice(std::slice::from_raw_parts(data.cast::<u8>(), size as usize));
        Ok(())
    }

    unsafe fn string(&mut self, obj: *mut ffi::PyObject) -> Result<(), Stop> {
        let mut size: ffi::Py_ssize_t = 0;
        let data = ffi::PyUnicode_AsUTF8AndSize(obj, &mut size);
        if data.is_null() {
            // A lone surrogate has no UTF-8: Python writes it as it is.
            ffi::PyErr_Clear();
            return Err(Stop::Fallback);
        }
        let bytes = std::slice::from_raw_parts(data.cast::<u8>(), size as usize);
        write_string(&mut self.out, bytes);
        Ok(())
    }
}

/// Append a quoted JSON string, escaping what `json` escapes without
/// `ensure_ascii`: the quote, the backslash and the control characters.
pub fn write_string(out: &mut Vec<u8>, bytes: &[u8]) {
    out.reserve(bytes.len() + 2);
    out.push(b'"');
    let mut start = 0;
    for (index, &byte) in bytes.iter().enumerate() {
        if byte >= 0x20 && byte != b'"' && byte != b'\\' {
            continue;
        }
        out.extend_from_slice(&bytes[start..index]);
        start = index + 1;
        match byte {
            b'"' => out.extend_from_slice(b"\\\""),
            b'\\' => out.extend_from_slice(b"\\\\"),
            b'\n' => out.extend_from_slice(b"\\n"),
            b'\r' => out.extend_from_slice(b"\\r"),
            b'\t' => out.extend_from_slice(b"\\t"),
            0x08 => out.extend_from_slice(b"\\b"),
            0x0c => out.extend_from_slice(b"\\f"),
            _ => write!(out, "\\u{byte:04x}").expect("a Vec accepts every write"),
        }
    }
    out.extend_from_slice(&bytes[start..]);
    out.push(b'"');
}

/// Reads JSON into Python objects.
pub struct Parser<'py, 'a> {
    py: Python<'py>,
    text: &'a [u8],
    at: usize,
    depth: u32,
}

/// Parse a whole document, or `None` where `json.loads` must decide.
pub fn loads<'py>(py: Python<'py>, text: &str) -> PyResult<Option<Bound<'py, PyAny>>> {
    let mut parser = Parser {
        py,
        text: text.as_bytes(),
        at: 0,
        depth: 0,
    };
    let Some(value) = parser.value()? else {
        return Ok(None);
    };
    parser.whitespace();
    Ok((parser.at == parser.text.len()).then_some(value))
}

impl<'py> Parser<'py, '_> {
    fn whitespace(&mut self) {
        while matches!(self.text.get(self.at), Some(b' ' | b'\t' | b'\n' | b'\r')) {
            self.at += 1;
        }
    }

    fn literal(&mut self, word: &[u8]) -> bool {
        let found = self.text[self.at..].starts_with(word);
        if found {
            self.at += word.len();
        }
        found
    }

    fn value(&mut self) -> PyResult<Option<Bound<'py, PyAny>>> {
        self.whitespace();
        let py = self.py;
        Ok(match self.text.get(self.at) {
            Some(b'"') => self.string()?.map(Bound::into_any),
            Some(b'{') => {
                self.depth += 1;
                if self.depth > MAX_DEPTH {
                    return Ok(None);
                }
                self.at += 1;
                let dict = PyDict::new(py);
                self.whitespace();
                if self.text.get(self.at) == Some(&b'}') {
                    self.at += 1;
                } else {
                    loop {
                        self.whitespace();
                        if self.text.get(self.at) != Some(&b'"') {
                            return Ok(None);
                        }
                        let Some(key) = self.string()? else {
                            return Ok(None);
                        };
                        self.whitespace();
                        if self.text.get(self.at) != Some(&b':') {
                            return Ok(None);
                        }
                        self.at += 1;
                        let Some(value) = self.value()? else {
                            return Ok(None);
                        };
                        dict.set_item(key, value)?;
                        self.whitespace();
                        match self.text.get(self.at) {
                            Some(b',') => self.at += 1,
                            Some(b'}') => {
                                self.at += 1;
                                break;
                            }
                            _ => return Ok(None),
                        }
                    }
                }
                self.depth -= 1;
                Some(dict.into_any())
            }
            Some(b'[') => {
                self.depth += 1;
                if self.depth > MAX_DEPTH {
                    return Ok(None);
                }
                self.at += 1;
                let list = PyList::empty(py);
                self.whitespace();
                if self.text.get(self.at) == Some(&b']') {
                    self.at += 1;
                } else {
                    loop {
                        let Some(value) = self.value()? else {
                            return Ok(None);
                        };
                        list.append(value)?;
                        self.whitespace();
                        match self.text.get(self.at) {
                            Some(b',') => self.at += 1,
                            Some(b']') => {
                                self.at += 1;
                                break;
                            }
                            _ => return Ok(None),
                        }
                    }
                }
                self.depth -= 1;
                Some(list.into_any())
            }
            Some(b't') if self.literal(b"true") => {
                Some(true.into_pyobject(py)?.to_owned().into_any())
            }
            Some(b'f') if self.literal(b"false") => {
                Some(false.into_pyobject(py)?.to_owned().into_any())
            }
            Some(b'n') if self.literal(b"null") => Some(py.None().into_bound(py)),
            Some(b'-' | b'0'..=b'9') => self.number()?,
            // NaN, Infinity and every error are Python's.
            _ => None,
        })
    }

    /// Parse a number with the grammar of `json`: an integer without a
    /// fraction or an exponent is an `int` of any size, anything else a float.
    fn number(&mut self) -> PyResult<Option<Bound<'py, PyAny>>> {
        let start = self.at;
        let text = self.text;
        let mut at = start;
        if text.get(at) == Some(&b'-') {
            at += 1;
        }
        match text.get(at) {
            Some(b'0') => at += 1,
            Some(b'1'..=b'9') => {
                while matches!(text.get(at), Some(b'0'..=b'9')) {
                    at += 1;
                }
            }
            _ => return Ok(None),
        }
        let mut is_float = false;
        if text.get(at) == Some(&b'.') && matches!(text.get(at + 1), Some(b'0'..=b'9')) {
            is_float = true;
            at += 1;
            while matches!(text.get(at), Some(b'0'..=b'9')) {
                at += 1;
            }
        }
        if matches!(text.get(at), Some(b'e' | b'E')) {
            let mut end = at + 1;
            if matches!(text.get(end), Some(b'+' | b'-')) {
                end += 1;
            }
            if matches!(text.get(end), Some(b'0'..=b'9')) {
                is_float = true;
                while matches!(text.get(end), Some(b'0'..=b'9')) {
                    end += 1;
                }
                at = end;
            }
        }
        self.at = at;
        let token = std::str::from_utf8(&text[start..at]).expect("a number is ASCII");
        if is_float {
            let Ok(value) = token.parse::<f64>() else {
                return Ok(None);
            };
            return Ok(Some(PyFloat::new(self.py, value).into_any()));
        }
        if let Ok(value) = token.parse::<i64>() {
            return Ok(Some(value.into_pyobject(self.py)?.into_any()));
        }
        let digits = CString::new(token).expect("a number has no NUL");
        // SAFETY: the GIL is held and the text is NUL-terminated digits.
        let value = unsafe {
            Bound::from_owned_ptr_or_err(
                self.py,
                ffi::PyLong_FromString(digits.as_ptr().cast::<c_char>(), std::ptr::null_mut(), 10),
            )
        };
        // A number past the digit limit of `int` is an error Python words.
        Ok(value.ok().or_else(|| {
            let _ = PyErr::take(self.py);
            None
        }))
    }

    /// Parse the string that starts at the current quote.
    fn string(&mut self) -> PyResult<Option<Bound<'py, PyString>>> {
        let text = self.text;
        let start = self.at + 1;
        let mut at = start;
        loop {
            match text.get(at) {
                Some(b'"') => {
                    self.at = at + 1;
                    let plain = std::str::from_utf8(&text[start..at]).expect("the input is a str");
                    return Ok(Some(PyString::new(self.py, plain)));
                }
                Some(b'\\') => break,
                // A control character is an error in a strict decoder.
                Some(0..=0x1f) | None => return Ok(None),
                Some(_) => at += 1,
            }
        }
        let mut decoded = Vec::with_capacity(at - start + 16);
        decoded.extend_from_slice(&text[start..at]);
        loop {
            match text.get(at) {
                Some(b'"') => {
                    self.at = at + 1;
                    let Ok(value) = std::str::from_utf8(&decoded) else {
                        return Ok(None);
                    };
                    return Ok(Some(PyString::new(self.py, value)));
                }
                Some(b'\\') => {
                    at += 1;
                    let escaped = match text.get(at) {
                        Some(b'"') => b'"',
                        Some(b'\\') => b'\\',
                        Some(b'/') => b'/',
                        Some(b'b') => 0x08,
                        Some(b'f') => 0x0c,
                        Some(b'n') => b'\n',
                        Some(b'r') => b'\r',
                        Some(b't') => b'\t',
                        Some(b'u') => {
                            let Some(mut code) = hex4(text, at + 1) else {
                                return Ok(None);
                            };
                            at += 5;
                            if (0xd800..0xdc00).contains(&code) {
                                // The low half must follow, or Python keeps a
                                // lone surrogate that a Rust string cannot.
                                if text.get(at) != Some(&b'\\') || text.get(at + 1) != Some(&b'u') {
                                    return Ok(None);
                                }
                                let Some(low) = hex4(text, at + 2) else {
                                    return Ok(None);
                                };
                                if !(0xdc00..0xe000).contains(&low) {
                                    return Ok(None);
                                }
                                code = 0x10000 + ((code - 0xd800) << 10) + (low - 0xdc00);
                                at += 6;
                            }
                            let Some(character) = char::from_u32(code) else {
                                return Ok(None);
                            };
                            let mut buffer = [0u8; 4];
                            decoded
                                .extend_from_slice(character.encode_utf8(&mut buffer).as_bytes());
                            continue;
                        }
                        _ => return Ok(None),
                    };
                    decoded.push(escaped);
                    at += 1;
                }
                Some(0..=0x1f) | None => return Ok(None),
                Some(&byte) => {
                    decoded.push(byte);
                    at += 1;
                }
            }
        }
    }
}

/// Read four hex digits as `json` does: no sign, no prefix.
fn hex4(text: &[u8], at: usize) -> Option<u32> {
    let digits = text.get(at..at + 4)?;
    let mut code = 0;
    for &digit in digits {
        code = code * 16 + (digit as char).to_digit(16)?;
    }
    Some(code)
}
