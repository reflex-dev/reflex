"""Validate JSON records at the compile cache boundary before using any of them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypedDict, TypeGuard

if TYPE_CHECKING:
    from reflex.compiler.dependencies import DeclaredInputs


#: A manifest file-table entry: ``[content sha256, *stat_key]``, or
#: :data:`ABSENT_ENTRY` for a dependency that did not exist, or
#: :data:`RACY_ENTRY` for one that changed while the compile ran.
FileEntry = list

#: The file-table entry of a dependency that was absent when recorded. It is
#: unchanged while the file stays absent.
ABSENT_ENTRY: FileEntry = ["<absent>"]

#: The file-table entry of a dependency modified at or after the compile
#: started (the racy-git rule): the content the compile read is unknown, so
#: the next compile always counts the file as changed and records it afresh.
RACY_ENTRY: FileEntry = ["<racy>", -1, -1]


class PageRecord(TypedDict):
    """A page's inputs and contributions to shared compiler outputs."""

    deps: list[str]
    declared: DeclaredInputs | None
    observed: dict[str, str]
    registration: str
    app_wraps: dict[str, str]
    component_counts: dict[str, int]
    is_stateful: bool
    state_slice: dict[str, dict[str, Any]] | None
    added_members: dict[str, dict[str, Any]] | None
    dynamic_claims: list[list[str]]
    memo_keys: list[str]
    radix: bool
    enabled_upload: bool


class MemoRecord(TypedDict):
    """Definitions and input files for a generated memo module."""

    import_defs: list[list[str]]
    root_defs: list[list[str]]
    route_defs: dict[str, list[list[str]]]
    deps: list[str]


def _strings(value: object) -> TypeGuard[list[str]]:
    """Check a JSON string array.

    Args:
        value: Decoded JSON field.

    Returns:
        True for an array of strings.
    """
    return isinstance(value, list) and all(
        isinstance(v, str) and "\0" not in v for v in value
    )


def _pairs(value: object) -> bool:
    """Check the arity of entries that the compiler unpacks as pairs.

    Args:
        value: Decoded JSON field.

    Returns:
        True for an array of string pairs.
    """
    return isinstance(value, list) and all(
        _strings(pair) and len(pair) == 2 for pair in value
    )


def _named_items(value: object) -> bool:
    """Check entries that the compiler looks up by their first element, a name.

    Args:
        value: Decoded JSON field.

    Returns:
        True for an array of pairs, each starting with a string.
    """
    return isinstance(value, list) and all(
        isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)
        for item in value
    )


def _mapping(value: object, kind: type = str) -> bool:
    """Check values of an object whose keys are strings by JSON construction.

    Args:
        value: Decoded JSON field.
        kind: Required type of each value.

    Returns:
        Whether the object has the expected value type.
    """
    return isinstance(value, dict) and all(isinstance(v, kind) for v in value.values())


def _observations(values: Any) -> bool:
    """Validate the non-file inputs shared by pages and app factories.

    Args:
        values: Decoded observation keys and digests.

    Returns:
        Whether the keys describe supported inputs.
    """
    return _mapping(values) and all(
        key.startswith(("env:", "config:", "dir:", "list:", "exists:", "lexists:"))
        and "\0" not in key
        for key in values
    )


def _page(entry: object) -> TypeGuard[PageRecord]:
    """Validate the inputs, dynamic state claims and context data of a route.

    Args:
        entry: Page record from the manifest.

    Returns:
        Whether this record can be used for a route.
    """
    if not isinstance(entry, dict):
        return False
    declared = entry["declared"]
    state = entry["state_slice"]
    added = entry["added_members"]
    return (
        _strings(entry["deps"])
        and _observations(entry["observed"])
        and (
            declared is None
            or (
                isinstance(declared, dict)
                and isinstance(declared["digest"], str | None)
                and _strings(declared["files"])
                and _strings(declared["globs"])
            )
        )
        and isinstance(entry["registration"], str)
        and _mapping(entry["app_wraps"])
        and _mapping(entry["component_counts"], int)
        and isinstance(entry["is_stateful"], bool)
        and (
            state is None
            or (
                isinstance(state, dict)
                and isinstance(state["initial_state"], dict)
                and _mapping(state["client_storage"], dict)
                and _mapping(state["schema"], list)
            )
        )
        and (
            added is None
            or (
                isinstance(added, dict)
                and _mapping(added["initial_state"], dict)
                and _mapping(added["client_storage"], dict)
                and _mapping(added["schema"], list)
                and _mapping(added["evaluated"], list)
                and all(
                    len(groups) == 3
                    and all(_pairs(group) for group in groups[:2])
                    and _named_items(groups[2])
                    for groups in added["schema"].values()
                )
                and all(_strings(names) for names in added["evaluated"].values())
            )
        )
        and _pairs(entry["dynamic_claims"])
        and _strings(entry["memo_keys"])
        and isinstance(entry["radix"], bool)
        and isinstance(entry["enabled_upload"], bool)
    )


def _memo(entry: object) -> TypeGuard[MemoRecord]:
    """Validate every definition group in a shared memo module.

    Args:
        entry: Memo record from the manifest.

    Returns:
        Whether the record has the expected memo fields.
    """
    return (
        isinstance(entry, dict)
        and _pairs(entry["import_defs"])
        and _pairs(entry["root_defs"])
        and isinstance(entry["route_defs"], dict)
        and all(_pairs(keys) and keys for keys in entry["route_defs"].values())
        and bool(entry["import_defs"] or entry["root_defs"] or entry["route_defs"])
        and _strings(entry["deps"])
    )


def validate(data: object, schema: int) -> bool:
    """Reject partial records before seeding process caches or publishing files.

    Args:
        data: The decoded JSON document.
        schema: The layout version this compiler can read.

    Returns:
        Whether the document can be used for an incremental attempt.
    """
    if not isinstance(data, dict) or data.get("schema") != schema:
        return False
    try:
        entry = data["entry"]
        states = data["module_states"]
        root = data["app_root"]
        return (
            isinstance(data["root"], str)
            and isinstance(data["packages"], str)
            and _mapping(data["settings"])
            and all(key.startswith(("env:", "config:")) for key in data["settings"])
            and isinstance(data["mode"], str)
            and isinstance(data["uses_upload"], bool)
            and _mapping(data["client_state"])
            and isinstance(entry, dict)
            and isinstance(entry["path"], str | None)
            and isinstance(entry["digest"], str | None)
            and _mapping(data["globals"])
            and all("\0" not in path for path in data["globals"].values())
            and _strings(data["globals_absent"])
            and _mapping(data["outputs"])
            and _mapping(data["plugin_sources"])
            and all("\0" not in name for name in data["plugin_sources"])
            and isinstance(states, dict)
            and _strings(states["names"])
            and _strings(states["files"])
            and _strings(states["dynamic"])
            and isinstance(root, dict)
            and _mapping(root["inputs"])
            and _observations(root["observed"])
            and _mapping(root["wraps"])
            and _strings(root["libraries"])
            and _strings(root["memo_keys"])
            and isinstance(data["pages"], dict)
            and all(_page(v) for v in data["pages"].values())
            and isinstance(data["memo_files"], dict)
            and all(
                _memo(v) and v["route_defs"].keys() <= data["pages"].keys()
                for v in data["memo_files"].values()
            )
            and _strings(data["install_libraries"])
            and isinstance(data["files"], dict)
            and all(
                value in (ABSENT_ENTRY, RACY_ENTRY)
                or (
                    isinstance(value, list)
                    and len(value) == 5
                    and isinstance(value[0], str)
                    and all(isinstance(n, int) for n in value[1:])
                )
                for value in data["files"].values()
            )
            and isinstance(data["import_names"], dict)
            and all(
                isinstance(value, list)
                and len(value) == 2
                and isinstance(value[0], list)
                and len(value[0]) == 4
                and all(isinstance(n, int) for n in value[0])
                and _strings(value[1])
                for value in data["import_names"].values()
            )
        )
    except KeyError:
        # One boundary for missing required fields at every depth.
        return False
