//! Native versions of hot functions of the event path.
//!
//! Each one does what its Python original does, on the same objects, so the
//! Python code around it needs no change. `reflex_rs_transport.accel` puts
//! them in place of the originals.

use pyo3::intern;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PySet, PyString};
use rand::RngCore;

use crate::json::{self, Encoder, Stop};

/// Encode an object as `json.JSONEncoder(ensure_ascii=False, default=default)`.
///
/// Returns:
///     The JSON, or None when Python's encoder must handle the object.
#[pyfunction]
#[pyo3(signature = (obj, default, item_separator=", ", key_separator=": "))]
pub fn dumps<'py>(
    py: Python<'py>,
    obj: &Bound<'py, PyAny>,
    default: &Bound<'py, PyAny>,
    item_separator: &str,
    key_separator: &str,
) -> PyResult<Option<Bound<'py, PyString>>> {
    let mut encoder = Encoder::new(
        Vec::with_capacity(256),
        default.as_ptr(),
        item_separator.as_bytes(),
        key_separator.as_bytes(),
    );
    // SAFETY: the GIL is held and both objects are alive for the call.
    match unsafe { encoder.encode(obj.as_ptr()) } {
        Ok(()) => Ok(std::str::from_utf8(&encoder.out)
            .ok()
            .map(|text| PyString::new(py, text))),
        Err(Stop::Fallback) => Ok(None),
        Err(Stop::Error) => Err(PyErr::fetch(py)),
    }
}

/// Decode a JSON document as `json.loads`.
///
/// Returns:
///     `(True, value)`, or `(False, None)` when Python's decoder must handle
///     the document.
#[pyfunction]
pub fn loads<'py>(
    py: Python<'py>,
    text: &Bound<'py, PyString>,
) -> PyResult<(bool, Option<Bound<'py, PyAny>>)> {
    // A str with a lone surrogate has no UTF-8: Python's decoder reads it.
    let Ok(text) = text.to_str() else {
        return Ok((false, None));
    };
    Ok(match json::loads(py, text)? {
        Some(value) => (true, Some(value)),
        None => (false, None),
    })
}

/// Generate a transaction id: 12 hex digits from 48 random bits.
///
/// The bits come from a ChaCha generator that the operating system seeds, in
/// place of one system call for each id.
#[pyfunction]
pub fn txid() -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut bytes = [0u8; 6];
    rand::rng().fill_bytes(&mut bytes);
    let mut text = String::with_capacity(12);
    for byte in bytes {
        text.push(HEX[(byte >> 4) as usize] as char);
        text.push(HEX[(byte & 15) as usize] as char);
    }
    text
}

/// `reflex_base.state.delta.build_delta` for the states it is simple for.
///
/// A state with uncached computed vars, and a replay of client storage, go to
/// the Python function.
#[pyclass(module = "reflex_rs_transport._native")]
pub struct DeltaBuilder {
    replay_client_storage: Py<PyAny>,
    fallback: Py<PyAny>,
    field_marker: String,
    /// The delta key of each var name.
    keys: Py<PyDict>,
}

#[pymethods]
impl DeltaBuilder {
    #[new]
    fn new(
        py: Python<'_>,
        replay_client_storage: Py<PyAny>,
        fallback: Py<PyAny>,
        field_marker: String,
    ) -> Self {
        Self {
            replay_client_storage,
            fallback,
            field_marker,
            keys: PyDict::new(py).unbind(),
        }
    }

    fn __call__<'py>(
        &self,
        py: Python<'py>,
        state: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyAny>> {
        if state
            .getattr(intern!(py, "_always_dirty_computed_vars"))?
            .is_truthy()?
            || self
                .replay_client_storage
                .bind(py)
                .call_method0(intern!(py, "get"))?
                .is_truthy()?
        {
            return self.fallback.bind(py).call1((state,));
        }
        state.call_method0(intern!(py, "_mark_dirty_computed_vars"))?;
        // The set operation of the original, for the same order of keys.
        let delta_vars = state
            .getattr(intern!(py, "dirty_vars"))?
            .bitand(state.getattr(intern!(py, "_frontend_var_names"))?)?;
        let delta = PyDict::new(py);
        let full_name = state.call_method0(intern!(py, "get_full_name"))?;
        let values = state
            .getattr(intern!(py, "__dict__"))?
            .cast_into::<PyDict>()?;
        let keys = self.keys.bind(py);
        let subdelta = PyDict::new(py);
        for prop in delta_vars.try_iter()? {
            let prop = prop?;
            let key = match keys.get_item(&prop)? {
                Some(key) => key,
                None => {
                    let name: String = prop.extract()?;
                    let key = PyString::new(py, &(name + &self.field_marker)).into_any();
                    keys.set_item(&prop, &key)?;
                    key
                }
            };
            let value = match values.get_item(&prop)? {
                Some(value) => value,
                None => state.call_method1(intern!(py, "get_value"), (&prop,))?,
            };
            subdelta.set_item(key, value)?;
        }
        if !subdelta.is_empty() {
            delta.set_item(full_name, subdelta)?;
        }
        let substates = state.getattr(intern!(py, "substates"))?;
        let dirty = state
            .getattr(intern!(py, "dirty_substates"))?
            .call_method1(
                intern!(py, "union"),
                (state.getattr(intern!(py, "_always_dirty_substates"))?,),
            )?;
        for name in dirty.try_iter()? {
            let substate = substates.get_item(name?)?;
            delta.call_method1(
                intern!(py, "update"),
                (substate.call_method0(intern!(py, "get_delta"))?,),
            )?;
        }
        Ok(delta.into_any())
    }
}

/// `reflex_base.state.delta.clean_state`.
#[pyfunction]
pub fn clean_state(py: Python<'_>, state: &Bound<'_, PyAny>) -> PyResult<()> {
    let substates = state.getattr(intern!(py, "substates"))?;
    for name in state.getattr(intern!(py, "dirty_substates"))?.try_iter()? {
        let name = name?;
        if substates.contains(&name)? {
            substates
                .get_item(&name)?
                .call_method0(intern!(py, "_clean"))?;
        }
    }
    state.setattr(intern!(py, "dirty_vars"), PySet::empty(py)?)?;
    state.setattr(intern!(py, "dirty_substates"), PySet::empty(py)?)?;
    Ok(())
}

/// The part of `EventNamespace.on_event` between the frame and the enqueue:
/// it makes the `Event` and completes its router data.
///
/// It returns None for a frame the Python method must handle, before it
/// changes anything, so that method can still run on the same data.
#[pyclass(module = "reflex_rs_transport._native")]
pub struct EventPreparer {
    event_class: Py<PyAny>,
    format_query_params: Py<PyAny>,
    max_request_id_length: usize,
}

#[pymethods]
impl EventPreparer {
    #[new]
    fn new(
        event_class: Py<PyAny>,
        format_query_params: Py<PyAny>,
        max_request_id_length: usize,
    ) -> Self {
        Self {
            event_class,
            format_query_params,
            max_request_id_length,
        }
    }

    #[allow(clippy::type_complexity)]
    fn __call__<'py>(
        &self,
        py: Python<'py>,
        fields: &Bound<'py, PyAny>,
        static_router_data: &Bound<'py, PyAny>,
        token: &Bound<'py, PyAny>,
        router: &Bound<'py, PyAny>,
    ) -> PyResult<Option<(Bound<'py, PyAny>, Option<Bound<'py, PyAny>>)>> {
        let (Ok(fields), Ok(static_router_data)) = (
            fields.cast_exact::<PyDict>(),
            static_router_data.cast_exact::<PyDict>(),
        ) else {
            return Ok(None);
        };
        let Some(name) = fields.get_item(intern!(py, "name"))? else {
            return Ok(None);
        };
        let router_data = match fields.get_item(intern!(py, "router_data"))? {
            Some(value) => match value.cast_into_exact::<PyDict>() {
                Ok(router_data) => router_data,
                Err(_) => return Ok(None),
            },
            None => PyDict::new(py),
        };
        let request_id = match fields.get_item(intern!(py, "id"))? {
            Some(value) if !value.is_none() => {
                let Ok(text) = value.cast_exact::<PyString>() else {
                    return Ok(None);
                };
                let length = text.len()?;
                if length == 0 || length > self.max_request_id_length {
                    return Ok(None);
                }
                Some(value)
            }
            _ => None,
        };
        let Some(headers) = static_router_data.get_item(intern!(py, "headers"))? else {
            return Ok(None);
        };
        let Ok(headers) = headers.cast_into_exact::<PyDict>() else {
            return Ok(None);
        };

        let arguments = PyDict::new(py);
        arguments.set_item(intern!(py, "name"), name)?;
        arguments.set_item(intern!(py, "router_data"), &router_data)?;
        if let Some(payload) = fields.get_item(intern!(py, "payload"))? {
            arguments.set_item(intern!(py, "payload"), payload)?;
        }
        let event = self.event_class.bind(py).call((), Some(&arguments))?;

        router_data.update(static_router_data.as_mapping())?;
        // A copy: a handler may change the headers of its own event.
        router_data.set_item(intern!(py, "headers"), headers.copy()?)?;
        let query = self.format_query_params.bind(py).call1((&router_data,))?;
        router_data.set_item(intern!(py, "query"), query)?;
        router_data.set_item(intern!(py, "token"), token)?;
        let route = match router_data.get_item(intern!(py, "pathname"))? {
            Some(path) if path.is_truthy()? => {
                let route = router.call1((path,))?;
                if route.is_truthy()? {
                    route.extract::<String>()?
                } else {
                    "404".to_owned()
                }
            }
            _ => "404".to_owned(),
        };
        let path = format!("/{}", route.strip_prefix('/').unwrap_or(&route));
        router_data.set_item(intern!(py, "pathname"), path)?;
        Ok(Some((event, request_id)))
    }
}
