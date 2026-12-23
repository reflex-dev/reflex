"""Tests for the reflex_otel browser plugin."""

import shutil
import subprocess
from pathlib import Path

import pytest
from reflex_base.compiler.templates import vite_config_template
from reflex_base.constants.base import ReactRouter
from reflex_base.constants.compiler import Embed
from reflex_otel.plugin import (
    _BROWSER_MODULE_SOURCE,
    BROWSER_MODULE,
    FRONTEND_DEPENDENCIES,
    OtelPlugin,
    _patch_entry_client,
    _patch_vite_config,
)


def test_endpoint_is_explicit(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    """The browser endpoint never comes from the backend's OTEL_EXPORTER_OTLP_* variables."""
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4318/")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://x/t")
    plugin = OtelPlugin()
    assert plugin.endpoint is None
    assert plugin.update_env_json()["OTEL"]["endpoint"] is None
    with caplog.at_level("WARNING"):
        _pre_compile_tasks(plugin)
    assert "no endpoint" in caplog.text
    assert OtelPlugin(endpoint="http://y").endpoint == "http://y"


def test_frontend_dependencies_and_asset():
    plugin = OtelPlugin()
    assert plugin.get_frontend_dependencies() == FRONTEND_DEPENDENCIES
    ((path, source),) = plugin.get_static_assets()
    assert path == Path(BROWSER_MODULE)
    assert "window.__reflex_otel" in source
    # Socket events and uploads both carry a traceparent.
    assert "onEventSend(" in source
    assert "onUploadSend(" in source
    # Export failures are forwarded through the frontend exception path.
    assert "setGlobalErrorHandler" in source
    assert "window.onerror(" in source
    assert "export const OtelRoot" in source
    # Without an endpoint nothing is sampled, exported, or propagated.
    assert "AlwaysOffSampler" in source
    # Unsampled browser spans must not hand the backend a "not sampled" parent.
    assert "TraceFlags.SAMPLED" in source


def test_env_json_entry():
    plugin = OtelPlugin(
        endpoint="http://c/v1/traces", headers={"x": "y"}, web_vitals=False
    )
    entry = plugin.update_env_json()["OTEL"]
    assert entry["endpoint"] == "http://c/v1/traces"
    assert entry["headers"] == {"x": "y"}
    assert entry["web_vitals"] is False
    assert entry["render_timing"] is False
    assert entry["sample_rate"] is OtelPlugin.sample_rate
    rate = 0.5
    assert OtelPlugin(sample_rate=rate).update_env_json()["OTEL"]["sample_rate"] is rate
    assert entry["service_name"].endswith("-frontend")
    assert (
        OtelPlugin(service_name="web").update_env_json()["OTEL"]["service_name"]
        == "web"
    )


def _pre_compile_tasks(plugin: OtelPlugin) -> list:
    tasks = []
    plugin.pre_compile(
        add_save_task=None,
        add_modify_task=lambda path, fn: tasks.append((path, fn)),
        radix_themes_plugin=None,
        unevaluated_pages=[],
    )
    return tasks


def test_pre_compile_patches_entry(caplog: pytest.LogCaptureFixture):
    ((path, fn),) = _pre_compile_tasks(OtelPlugin())
    assert path == Embed.ENTRY_PATH
    entry = "import x;\nhydrateRoot(document, createElement(HydratedRouter));\n"
    patched = fn(entry)
    assert patched.startswith('import { OtelRoot } from "$/utils/otel";\n')
    assert "createElement(OtelRoot, null, createElement(HydratedRouter))" in patched
    assert fn(patched) == patched
    # The embed entry renders a second root into the host page.
    embed = (
        "createRoot(target).render(createElement(RouterProvider, { router }));\n"
        "hydrateRoot(document, createElement(HydratedRouter));\n"
    )
    assert fn(embed).count("createElement(OtelRoot, null, ") == 2
    with caplog.at_level("WARNING"):
        assert _patch_entry_client("other();\n") == (
            'import { OtelRoot } from "$/utils/otel";\nother();\n'
        )
    assert "render timing is disabled" in caplog.text


def test_render_timing_aliases_react_dom_profiling():
    (_, (path, fn)) = _pre_compile_tasks(OtelPlugin(render_timing=True))
    assert path == ReactRouter.VITE_CONFIG_FILE
    config = vite_config_template(
        base="/",
        hmr=False,
        force_full_reload=False,
        experimental_hmr=False,
        sourcemap=False,
    )
    patched = fn(config)
    # A single `resolve` key: a duplicate one would be overridden by the last.
    assert patched.count("resolve: {") == 1
    resolve_block = patched[patched.index("resolve: {") :]
    assert (
        'find: "react-dom/client", replacement: "react-dom/profiling"' in resolve_block
    )
    assert fn(patched) == patched
    # Whitespace changes in the template must not break the anchor.
    reflowed = config.replace("resolve: {\n", "resolve:  {\n\n").replace(
        "alias: [\n", "alias:\t[\n"
    )
    assert "react-dom/profiling" in fn(reflowed)
    with pytest.raises(RuntimeError, match="render_timing"):
        _patch_vite_config("export default {};\n")


def test_plugin_repr_and_hash_hide_headers():
    plugin = OtelPlugin(endpoint="http://c", headers={"authorization": "secret"})
    assert "secret" not in repr(plugin)
    assert hash(plugin) == hash(plugin)


@pytest.mark.parametrize("rate", [-0.1, 1.5])
def test_sample_rate_out_of_range(rate: float):
    with pytest.raises(ValueError, match="sample_rate"):
        OtelPlugin(sample_rate=rate)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is unavailable")
def test_browser_hooks_end_send_spans():
    """Run the event and upload send hooks of the browser module under node."""
    result = subprocess.run(
        [
            "node",
            "--experimental-vm-modules",
            str(Path(__file__).parent / "otel_hooks.mjs"),
            str(_BROWSER_MODULE_SOURCE),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
