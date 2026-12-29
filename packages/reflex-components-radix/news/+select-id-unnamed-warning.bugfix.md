When a submit handler reads form data, Reflex warns if an enabled `rx.select` has a static trigger `id` and a missing or empty `name`. Set `name` on the select even inside a named `rx.form.field`.
