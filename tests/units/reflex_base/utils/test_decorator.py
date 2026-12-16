import os
import pickle
import uuid
from pathlib import Path

import pytest
from reflex_base.utils.decorator import cached_procedure


def test_cached_procedure(tmp_path: Path):
    call_count = 0

    temp_file = tmp_path / "no_args_cache"

    @cached_procedure(cache_file_path=lambda: temp_file, payload_fn=lambda: "constant")
    def _function_with_no_args():
        nonlocal call_count
        call_count += 1

    _function_with_no_args()
    assert call_count == 1
    _function_with_no_args()
    assert call_count == 1

    call_count = 0

    another_temp_file = tmp_path / "some_args_cache"

    @cached_procedure(
        cache_file_path=lambda: another_temp_file,
        payload_fn=lambda *args, **kwargs: f"{repr(args), repr(kwargs)}",
    )
    def _function_with_some_args(*args, **kwargs):
        nonlocal call_count
        call_count += 1

    _function_with_some_args(1, y=2)
    assert call_count == 1
    _function_with_some_args(1, y=2)
    assert call_count == 1
    _function_with_some_args(100, y=300)
    assert call_count == 2
    _function_with_some_args(100, y=300)
    assert call_count == 2

    call_count = 0

    @cached_procedure(
        cache_file_path=lambda: tmp_path / f"fresh_{uuid.uuid4().hex}",
        payload_fn=lambda: "constant",
    )
    def _function_with_no_args_fn():
        nonlocal call_count
        call_count += 1

    _function_with_no_args_fn()
    assert call_count == 1
    _function_with_no_args_fn()
    assert call_count == 2


@pytest.mark.parametrize(
    "invalid",
    [
        b"not a pickle",
        b"cno_such_module\nthing\n.",
        pickle.dumps({"payload": 1, "wrong": 2}),
    ],
    ids=["corrupt", "missing-global", "wrong-shape"],
)
def test_cached_procedure_repairs_invalid_entry(tmp_path: Path, invalid: bytes) -> None:
    """Recompute invalid entries once, then reuse the repaired cache."""
    cache_file = tmp_path / "procedure.cached"
    cache_file.write_bytes(invalid)
    call_count = 0

    @cached_procedure(cache_file_path=lambda: cache_file, payload_fn=lambda: "payload")
    def procedure() -> str:
        nonlocal call_count
        call_count += 1
        return "recomputed"

    assert procedure() == "recomputed"
    assert procedure() == "recomputed"
    assert call_count == 1
    assert pickle.loads(cache_file.read_bytes()) == ("payload", "recomputed")


def test_cached_procedure_propagates_cache_io_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inaccessible cache is not mistaken for an ordinary cache miss."""
    cache_file = tmp_path / "procedure.cached"
    cache_file.write_bytes(pickle.dumps(("payload", "cached")))
    call_count = 0
    original_open = Path.open
    error = PermissionError("cache access denied")

    def deny_cache_read(path: Path, *args, **kwargs):
        if path == cache_file:
            raise error
        return original_open(path, *args, **kwargs)

    @cached_procedure(cache_file_path=lambda: cache_file, payload_fn=lambda: "payload")
    def procedure() -> str:
        nonlocal call_count
        call_count += 1
        return "recomputed"

    monkeypatch.setattr(Path, "open", deny_cache_read)

    with pytest.raises(PermissionError) as exc_info:
        procedure()

    assert exc_info.value is error
    assert call_count == 0


def test_failed_cache_commit_keeps_previous_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A failed replacement leaves the last successful cache entry intact."""
    cache = tmp_path / "procedure.cached"
    original = pickle.dumps(("old", 1))
    cache.write_bytes(original)
    error = OSError("cache replacement failed")

    def fail_replace(source, target):
        assert target == cache
        assert pickle.loads(source.read_bytes()) == ("new", 2)
        raise error

    @cached_procedure(cache_file_path=lambda: cache, payload_fn=lambda: "new")
    def procedure():
        return 2

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(OSError) as exc:
        procedure()

    assert exc.value is error
    assert cache.read_bytes() == original
    assert list(tmp_path.iterdir()) == [cache]


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory permissions")
def test_cache_refresh_in_read_only_directory(tmp_path: Path):
    """An existing writable cache remains usable without directory write access."""
    cache = tmp_path / "procedure.cached"
    cache.write_bytes(pickle.dumps(("old", 1)))

    @cached_procedure(cache_file_path=lambda: cache, payload_fn=lambda: "new")
    def procedure():
        return 2

    tmp_path.chmod(0o555)
    try:
        if os.access(tmp_path, os.W_OK):
            pytest.skip("directory permissions are not enforced")
        assert procedure() == 2
        assert pickle.loads(cache.read_bytes()) == ("new", 2)
    finally:
        tmp_path.chmod(0o700)
