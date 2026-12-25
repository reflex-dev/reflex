"""Tests for reflex_components_ui.components.file_input."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_core.core.upload import Upload
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.components.file_input import FileInputTrigger
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

FILE_INPUT = "@ui-sdk/react@0.1.0-beta.17/file-input"

# A file, as an event hands it to Python.
FILE = (
    "((file) => ({ name: file.name, size: file.size, type: file.type, "
    "last_modified: file.lastModified }))"
)

STATE = "reflex___state____state.tests___units___reflex_components_ui___components___test_file_input____file_input_state"


class FileInputState(rx.State):
    """What a file input hands its files to."""

    names: list[str] = []

    @rx.event
    def change(self, files: list[dict[str, Any]]):
        """Keep the names of the files.

        Args:
            files: The files the input holds.
        """
        self.names = [file["name"] for file in files]

    @rx.event
    def reject(self, rejected: list[dict[str, Any]]):
        """Keep the names of the files turned down.

        Args:
            rejected: The files and the reasons.
        """
        self.names = [rejection["file"]["name"] for rejection in rejected]


def _svg(name: str, class_name: str) -> dict[str, Any]:
    """The render of an icon of a file input.

    Args:
        name: The icon.
        class_name: The expression of its class names.

    Returns:
        The render.
    """
    return {
        "name": '"svg"',
        "props": [
            '"aria-hidden":true',
            f"className:{class_name}",
            'fill:"currentcolor"',
            'height:"15"',
            'viewBox:"0 0 15 15"',
            'width:"15"',
            'xmlns:"http://www.w3.org/2000/svg"',
        ],
        "children": [
            {
                "name": '"path"',
                "props": [
                    'clipRule:"evenodd"',
                    f'd:"{PATHS[name]}"',
                    'fillRule:"evenodd"',
                ],
                "children": [],
            }
        ],
    }


def _jsx_svg(name: str, class_name: str) -> str:
    """The code of an icon of a file input, inside the function of an item.

    Args:
        name: The icon.
        class_name: The expression of its class names.

    Returns:
        The code.
    """
    return (
        f'(jsx("svg", ({{"aria-hidden":true,className:{class_name},'
        'fill:"currentcolor",height:"15",viewBox:"0 0 15 15",width:"15",'
        'xmlns:"http://www.w3.org/2000/svg"}), (jsx("path", ({clipRule:"evenodd",'
        f'd:"{PATHS[name]}",fillRule:"evenodd"}})))))'
    )


def test_file_input_parts(ui_plugin: UIPlugin):
    """Each part is the one of UI SDK, with its props under UI SDK's names.

    The events hand Python a description of each file, which cannot be sent
    as it is, and an item's children are a function of the file it shows.
    """
    component = rx.ui.file_input.root(
        rx.ui.file_input.dropzone(
            rx.ui.file_input.trigger("Browse", variant="outline"),
            target="document",
            paste_target="#notes",
        ),
        rx.ui.file_input.list(
            rx.ui.file_input.item(
                rx.ui.file_input.file_name(),
                rx.ui.file_input.file_size(),
                rx.ui.file_input.file_type(),
                rx.ui.file_input.item_remove("Remove"),
            ),
            aria_label="Files",
        ),
        accept=["image/*", ".pdf"],
        max_files=3,
        max_size=1000,
        min_size=1,
        multiple=True,
        directory=False,
        capture="user",
        name="files",
        form="f",
        required=True,
        disabled=False,
        size="3",
        color_scheme="green",
        radius="full",
        id="files",
        on_value_change=FileInputState.change,
        on_reject=FileInputState.reject,
    )
    assert component.render() == {
        "name": "UISDKFileInput",
        "props": [
            'accept:["image/*", ".pdf"]',
            'capture:"user"',
            (
                'className:sx_e0276290ab_c + " " + reflexUIClasses_e970788578 + " " '
                "+ reflexUIClasses_4c7cd6a7ce"
            ),
            "directory:false",
            "disabled:false",
            'form:"f"',
            'id:"files"',
            "maxFiles:3",
            "maxSize:1000",
            "minSize:1",
            "multiple:true",
            'name:"files"',
            (
                f'onReject:((_rejected) => (addEvents([(ReflexEvent("{STATE}.reject", '
                '({ ["rejected"] : (_rejected).map((rejection) => ({ file: '
                f"{FILE}(rejection.file), reasons: rejection.reasons }})) }}), "
                "({  })))], [_rejected], ({  }))))"
            ),
            (
                f'onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{STATE}.change", '
                f'({{ ["files"] : (_ev_0).map({FILE}) }}), ({{  }})))], [_ev_0, _ev_1], '
                "({  }))))"
            ),
            "ref:ref_files",
            "required:true",
        ],
        "children": [
            {
                "name": "UISDKFileInputDropzone",
                "props": [
                    "className:sx_4ab76d6654_c",
                    'pasteTarget:"#notes"',
                    'target:"document"',
                ],
                "children": [
                    {
                        "name": "UISDKFileInputTrigger",
                        "props": ["className:sx_9705867a6c_c"],
                        "children": [{"contents": '"Browse"'}],
                    }
                ],
            },
            {
                "name": "UISDKFileInputList",
                "props": ['"aria-label":"Files"', "className:sx_268672ce64_c"],
                "children": [
                    {
                        "name": "UISDKFileInputItem",
                        "props": ["className:sx_81f4490121_c"],
                        "children": [
                            {
                                "contents": (
                                    "((fileInputItem) => (jsx(Fragment, ({}), "
                                    "fileInputItem.file.name, "
                                    "UISDKformatFileSize(fileInputItem.file.size), "
                                    "fileInputItem.file.type, "
                                    "(jsx(UISDKFileInputItemRemove, ({className:"
                                    'sx_7a81983bc8_c + " " + reflexUIClasses_fe8edd03f8}), '
                                    '"Remove")))))'
                                )
                            }
                        ],
                    }
                ],
            },
        ],
    }


def test_file_input_with_the_usual_parts(ui_plugin: UIPlugin):
    """The one-call form is a drop zone with a trigger, and a list whose items show the file."""
    component = rx.ui.file_input(
        label="Drop a photo", trigger_label="Choose", multiple=True
    )
    item = (
        "((fileInputItem) => (jsx(Fragment, ({}), "
        f"{_jsx_svg('file', 'sx_c2fe1a4226_c')}, "
        '(jsx("span", ({className:sx_d506e70f4a_c}), fileInputItem.file.name)), '
        '(jsx("span", ({className:sx_61ba753823_c}), '
        "UISDKformatFileSize(fileInputItem.file.size))), "
        '(jsx(UISDKFileInputItemRemove, ({className:sx_7a81983bc8_c + " " + '
        f"reflexUIClasses_fe8edd03f8}}), {_jsx_svg('cross', 'sx_c2fe1a4226_c')})))))"
    )
    assert component.render() == {
        "name": "UISDKFileInput",
        "props": ["className:sx_832840c55a_c", "multiple:true"],
        "children": [
            {
                "name": "UISDKFileInputDropzone",
                "props": ["className:sx_4ab76d6654_c"],
                "children": [
                    _svg("upload", "sx_c2fe1a4226_c"),
                    {
                        "name": '"span"',
                        "props": [],
                        "children": [{"contents": '"Drop a photo"'}],
                    },
                    {
                        "name": "UISDKFileInputTrigger",
                        "props": ["className:sx_fe2149b2a6_c"],
                        "children": [{"contents": '"Choose"'}],
                    },
                ],
            },
            {
                "name": "UISDKFileInputList",
                "props": ["className:sx_268672ce64_c"],
                "children": [
                    {
                        "name": "UISDKFileInputItem",
                        "props": ["className:sx_81f4490121_c"],
                        "children": [{"contents": item}],
                    }
                ],
            },
        ],
    }


def test_file_input_hands_its_files_to_an_upload(
    ui_plugin: UIPlugin, monkeypatch: pytest.MonkeyPatch
):
    """A file input with an ``upload_id`` puts its files where ``rx.upload_files`` reads them.

    Its handler still runs, and the app serves the endpoint of uploads once a
    page renders it: creating it alone, as the API reference does when it
    tries a prop, serves nothing.
    """
    monkeypatch.setattr(Upload, "is_used", False)
    component = rx.ui.file_input.root(
        upload_id="photos", on_value_change=FileInputState.change
    )
    assert not Upload.is_used
    rendered = component.render()
    assert Upload.is_used
    assert rendered["props"] == [
        "className:sx_832840c55a_c",
        (
            "onValueChange:((value, details) => { (e => setFilesById(filesById => {\n"
            "    const updatedFilesById = Object.assign({}, filesById);\n"
            '    updatedFilesById["photos"] = e;\n'
            "    return updatedFilesById;\n"
            "  })\n"
            f'    )(value); (((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{STATE}.change", '
            f'({{ ["files"] : (_ev_0).map({FILE}) }}), ({{  }})))], [_ev_0, _ev_1], '
            "({  })))))(value, details); })"
        ),
    ]
    assert (
        "const [filesById, setFilesById] = useContext(UploadFilesContext);"
        in component._get_all_hooks()
    )


def test_file_input_imports_its_parts(ui_plugin: UIPlugin):
    """A page with a file input imports what it renders from UI SDK's entry, the size formatter included."""
    imports = rx.ui.file_input()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        FILE_INPUT: [
            ImportVar(tag="FileInput", alias="UISDKFileInput"),
            ImportVar(tag="FileInputDropzone", alias="UISDKFileInputDropzone"),
            ImportVar(tag="FileInputTrigger", alias="UISDKFileInputTrigger"),
            ImportVar(tag="FileInputList", alias="UISDKFileInputList"),
            ImportVar(tag="FileInputItem", alias="UISDKFileInputItem"),
            ImportVar(tag="formatFileSize", alias="UISDKformatFileSize"),
            ImportVar(tag="FileInputItemRemove", alias="UISDKFileInputItemRemove"),
        ],
    }


def test_file_input_trigger_takes_the_size_of_its_input(ui_plugin: UIPlugin):
    """A trigger without a size takes the one of its file input; one with a size keeps it."""
    component = rx.ui.file_input.root(
        rx.ui.file_input.trigger("A"),
        rx.ui.file_input.dropzone(rx.ui.file_input.trigger("B", size="1")),
        size="3",
    )
    first, second = component.children[0], component.children[1].children[0]
    assert isinstance(first, FileInputTrigger)
    assert isinstance(second, FileInputTrigger)
    # The stub of a part leaves out what its base classes declare.
    sizes = (str(first.size), str(second.size))  # pyright: ignore[reportAttributeAccessIssue]
    assert sizes == ('"3"', '"1"')
    heights = [
        part._element_styles().style.style["--base-button-height"]  # pyright: ignore[reportAttributeAccessIssue]
        for part in (first, second)
    ]
    assert heights == ["var(--space-7)", "var(--space-5)"]


def test_file_input_dropzone_shows_what_a_drop_would_do(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The edge and the fill of the drop zone follow the drag UI SDK reports."""
    style = declared_styles(rx.ui.file_input.dropzone())[0]
    assert (style["borderTopColor"], style["backgroundColor"], style["color"]) == (
        {
            "default": "var(--gray-a7)",
            "[data-dragging]": "var(--accent-8)",
            "[data-drag-accept]": "var(--accent-8)",
            "[data-drag-reject]": "var(--gray-a6)",
            "[data-disabled]": "var(--gray-a6)",
        },
        {
            "default": "var(--color-surface)",
            "[data-drag-accept]": "var(--accent-a2)",
            "[data-drag-reject]": "var(--gray-a3)",
            "[data-disabled]": "var(--gray-a2)",
        },
        {
            "default": "var(--gray-a11)",
            "[data-drag-accept]": "var(--accent-a11)",
            "[data-disabled]": "var(--gray-a8)",
        },
    )


def test_file_input_size_reaches_the_items_through_custom_properties(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """An item renders where no prop of its input reaches: the input's size sets what it reads."""
    style = declared_styles(rx.ui.file_input.root(size="1"))[0]
    assert {key: value for key, value in style.items() if key.startswith("--")} == {
        "--rx-file-input-font-size": "var(--font-size-1)",
        "--rx-file-input-line-height": "var(--line-height-1)",
        "--rx-file-input-letter-spacing": "var(--letter-spacing-1)",
        "--rx-file-input-gap": "var(--space-2)",
        "--rx-file-input-padding": "var(--space-4)",
        "--rx-file-input-radius": "max(var(--radius-3), var(--radius-full))",
        "--rx-file-input-item-height": "var(--space-6)",
    }


def test_file_input_item_refuses_a_hook_that_reads_the_file(ui_plugin: UIPlugin):
    """An item renders its children inside a function of its file: a hook of them that reads the file is refused."""
    with pytest.raises(StyleError) as error:
        rx.ui.file_input.item(
            rx.el.span(on_mount=rx.console_log(rx.ui.file_input.file_name().contents))  # pyright: ignore[reportAttributeAccessIssue]
        )
    assert str(error.value) == (
        "rx.ui.file_input.item: what it renders for each file runs a hook "
        "that reads the file, such as an on_mount handler given it. UI SDK "
        "renders it inside a function, where a hook cannot run: handle an "
        "event of the component instead."
    )
