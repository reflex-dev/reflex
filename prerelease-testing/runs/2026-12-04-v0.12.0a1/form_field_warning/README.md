# False "has no `name`" warning on 0.12.0a1 (user report, 2026-12-06)

Cause: package skew. `pip install reflex==0.12.0a1` (fresh or -U) keeps reflex-components-radix 0.11.0,
because a1 floors radix>=0.11.0. Core 0.12.0a1 learns that rx.form.field passes its name to the control
through the `_is_form_field` / `_is_form_field_control` class flags, which only radix 0.12.0a1 sets.
Fixed for a2 by #8130 (reflex floors radix>=0.12.0a1).

Repro (bmapp/ is the user's snippet in a form with an on_submit handler):
- user graph: `uv venv --seed --python 3.12 user && user/bin/python -m pip install reflex==0.12.0a1`
  -> radix 0.11.0; importing the page logs the warning.
- matched: `uv pip install --prerelease=allow reflex==0.12.0a1 reflex-components-radix==0.12.0a1` -> no warning.
- `reflex run --frontend-port 3471 --backend-port 8471` in the user graph, then `node drive.js http://localhost:3471/`:
  input has id=BookmarkEditorTitle, name=BookmarkTitle, is focused on mount; submit gives
  [('BookmarkTitle', 'Edited title')]. dev-user-graph-warning.txt is the compile warning from that run.

On a2: `pip install -U reflex==0.12.0a2` should pull radix>=0.12.0a1 and print no warning.
