# Examples

Standalone Reflex apps that live next to the framework source. Each directory is a
complete app with its own `pyproject.toml` and `rxconfig.py`: copy it anywhere and it
runs with `reflex run` in a fresh virtual environment.

```bash
cd examples/playground
uv run reflex run
```

The examples are not members of the repository's uv workspace, so `uv run` inside an
example installs `reflex` from PyPI into the example's own `.venv`. To run an example
against this checkout instead, use the workspace environment from the repository root:

```bash
uv run --directory examples/playground --project ../.. reflex run
```

## Rules

- **Import Reflex only through the `rx` namespace** (`import reflex as rx`). Module
  paths such as `reflex.state` move between the releases the examples run on, so
  `tests/units/test_examples.py` fails on any other form (`import reflex`,
  `from reflex import App`, `from reflex.state import State`). Never import the packages
  Reflex is split into (`reflex_base`, `reflex_components_*`, `reflex_docgen`, ...):
  they are implementation details, and older releases do not have them.
  `examples/ruff.toml` bans them (ruff `TID251`), so `uv run ruff check examples/` fails
  on such an import. An add-on an app installs on its own, such as `reflex_feedback`,
  is imported by name and declared in the example's `pyproject.toml`.
- **Stay standalone.** Declare dependencies in the example's own `pyproject.toml` (the
  repository ignores `requirements.txt`), and keep the example out of the uv workspace.

## Apps

- [`playground`](playground/): a small multi-page app exercising state, events and
  routing. It is also the app the Reflex macro benchmarks drive, which adds a few rules;
  see its README.
- [`feedback`](feedback/): collects recordings of the current tab, with comments
  pinned to the page, through the `reflex-feedback` add-on. Until it is released, run it
  against this checkout.
- [`pages`](pages/): the apps whose page weight and load the Reflex benchmarks track and
  budget: a blank app from the default template, a stateless and a stateful app of
  `rx.el` elements, a page of one `rx.ui.button`, and a kitchen sink of every component
  `rx` and `rx.ui` both have, once on each. `PAGES_APP` picks one
  (`PAGES_APP=kitchen_sink_ui uv run reflex run`); `uv run reflex-bench run --suite
  pages` measures them all (see `packages/reflex-bench/README.md`, "Page apps"). Its
  `.content-hash` is kept like the playground's.
