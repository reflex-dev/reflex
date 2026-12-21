"""Declared page inputs for the incremental compile cache."""

import json
from functools import partial

import pytest

import reflex as rx
from reflex.app import UnevaluatedPage
from reflex.compiler import dependencies as deps
from reflex.compiler import invalidation, page_cache


def test_declarations_track_environment(tmp_path, monkeypatch):
    """Include presence and value in the key while excluding values from disk."""
    monkeypatch.delenv("BLOG_LOCALE", raising=False)

    @rx._x.compile_dependencies(env=["BLOG_LOCALE"])
    def blog():
        return "hello"

    absent = deps.declared_inputs(blog, tmp_path)
    assert not deps.declarations_changed(blog, absent, tmp_path)
    monkeypatch.setenv("BLOG_LOCALE", "")
    assert deps.declarations_changed(blog, absent, tmp_path)
    empty = deps.declared_inputs(blog, tmp_path)
    monkeypatch.setenv("BLOG_LOCALE", "private-value")
    assert deps.declarations_changed(blog, empty, tmp_path)
    assert "private-value" not in json.dumps(deps.declared_inputs(blog, tmp_path))


def test_file_inputs_and_membership(tmp_path):
    """Invalidate on file creation, content edits, removals and new glob members."""

    @rx._x.compile_dependencies(files=["content/**/*.md"])
    @rx._x.compile_dependencies(files=["optional.txt"])
    def blog():
        return "hello"

    page = partial(blog)
    before = deps.declared_inputs(page, tmp_path)
    assert before is not None
    assert not deps.declarations_changed(blog, before, tmp_path)
    optional = tmp_path / "optional.txt"
    optional.write_text("")
    assert deps.declarations_changed(page, before, tmp_path)
    optional.unlink()
    assert not deps.declarations_changed(page, before, tmp_path)
    article = tmp_path / "content" / "year" / "post.md"
    article.parent.mkdir(parents=True)
    article.with_suffix(".csv").touch()
    assert not deps.declarations_changed(page, before, tmp_path)
    article.write_text("old")
    assert deps.declarations_changed(page, before, tmp_path)
    after = deps.declared_inputs(page, tmp_path)
    article.write_text("new")
    assert deps.declarations_changed(page, after, tmp_path)
    article.unlink()
    assert deps.declarations_changed(page, after, tmp_path)
    assert not deps.declarations_changed(page, before, tmp_path)


def test_watch_files(tmp_path):
    """A newly added file can trigger compilation even for an initially empty glob."""

    @rx._x.compile_dependencies(files=["posts/**/*.txt", "data.csv"])
    def page():
        return "hello"

    entry = {"declared": deps.declared_inputs(page, tmp_path)}
    paths, patterns, directories = deps.watch_inputs({
        "pages": {"blog": entry, "home": {}}
    })
    assert directories == {}
    assert paths == {tmp_path / "data.csv"}
    assert deps.glob_roots(patterns) == {tmp_path}
    article = tmp_path / "posts" / "hello.txt"
    article.parent.mkdir()
    article.touch()
    assert deps.matches_glob(article, patterns)
    assert not deps.matches_glob(tmp_path / "blah.md", patterns)
    assert deps.glob_files(patterns) == {article}


def test_volatile_and_undeclared(tmp_path):
    """Both explicitly volatile APIs opt out, undecorated pages incur no record."""

    def view():
        rx._x.mark_volatile()

    assert deps.declared_inputs(view, tmp_path) is None
    with page_cache.record_reads() as reads:
        view()
    assert page_cache.VOLATILE_DEP in reads
    assert rx._x.compile_dependencies(volatile=True)(view) is view
    assert deps.declarations_changed(
        view, deps.declared_inputs(view, tmp_path), tmp_path
    )


def test_reject_unintentional_string_iterables():
    """Fail early instead of registering one dependency per character."""
    with pytest.raises(TypeError):
        rx._x.compile_dependencies(files="*.md")


def test_modified_during_compile(tmp_path):
    """A declared file edited during compilation cannot validate the old output."""

    @rx._x.compile_dependencies(files=["example.txt"])
    def blog():
        return "hello"

    path = tmp_path / "example.txt"
    with page_cache.record_app_import(tmp_path):
        path.write_text("changed")
    entry = deps.declared_inputs(blog, tmp_path)
    assert entry is not None
    assert entry["digest"] is None
    assert deps.declarations_changed(blog, entry, tmp_path)


def test_declared_inputs_override_unrelated_watcher_hints(tmp_path, monkeypatch):
    """Environment changes force a miss even when no watched path changed."""
    monkeypatch.setenv("BLOG_LOCALE", "en")

    @rx._x.compile_dependencies(env=["BLOG_LOCALE"])
    def blog():
        return rx.el.p("hello")

    page = UnevaluatedPage(component=blog, route="/blog")
    entry = {"deps": [], "declared": deps.declared_inputs(blog, tmp_path)}
    manifest = {"pages": {page.route: entry}, "root": str(tmp_path)}
    validator = page_cache.FileValidator({})
    assert invalidation.partition_pages([page], manifest, validator, set()) == []
    monkeypatch.setenv("BLOG_LOCALE", "es")
    assert invalidation.partition_pages([page], manifest, validator, set()) == [page]


def test_declared_symlink_watches_target_and_link(tmp_path):
    """A page can depend on a link's destination even for identical contents."""
    link = tmp_path / "current"
    target = tmp_path / "old"
    replacement = tmp_path / "new"
    target.touch()
    replacement.touch()
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")

    @rx._x.compile_dependencies(files=["current"])
    def page():
        return link.resolve().name

    before = deps.declared_inputs(page, tmp_path)
    assert before is not None
    assert set(before["files"]) == {str(link), str(target)}
    link.unlink()
    link.symlink_to(replacement)
    assert deps.declarations_changed(page, before, tmp_path)


@pytest.mark.parametrize(
    ("pattern", "matches", "misses"),
    [
        ("*.csv", ["a.csv", ".hidden.csv"], ["sub/a.csv", "a.txt"]),
        ("**/*.csv", ["a.csv", "sub/dir/a.csv"], ["a.txt", "sub/file.md"]),
        ("**/a/**/b?.[ch]", ["a/b1.h", "lib/a/nested/b2.c"], ["a/b11.h", "b1.h"]),
    ],
)
def test_glob_event_never_walks_the_tree(tmp_path, mocker, pattern, matches, misses):
    """Events are matched by path, including deleted files, without enumerating."""
    patterns = [str(tmp_path / pattern)]
    expand = mocker.spy(deps, "glob_files")
    assert all(deps.matches_glob(tmp_path / path, patterns) for path in matches)
    assert not any(deps.matches_glob(tmp_path / path, patterns) for path in misses)
    assert not deps.matches_glob(tmp_path.parent / "unrelated.csv", patterns)
    expand.assert_not_called()


@pytest.mark.parametrize("kind", ["exists", "lexists"])
@pytest.mark.parametrize("owner", ["page", "app"])
def test_presence_watch_tracks_only_followed_symlink_targets(tmp_path, kind, owner):
    """Creating a dangling link's target changes only a following check."""
    link = tmp_path / "current"
    target = tmp_path / "missing"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks unavailable")
    key = f"{kind}:{link}"
    observed = {key: page_cache.observation(key)}
    inputs = {"observed": observed}
    manifest = {"pages": {"index": inputs}} if owner == "page" else {"app_root": inputs}
    files, patterns, directories = deps.watch_inputs(manifest)
    assert files == ({link, target} if kind == "exists" else {link})
    assert (patterns, directories) == (set(), {})
    target.touch()
    assert deps.changed_membership(manifest, set(), {}) == (
        {link} if kind == "exists" else set()
    )
