Fix an `on_upload_progress` lambda that uses a var of another state. It failed with a `ReferenceError` in the browser unless the component used that state elsewhere.
