"""A cookie with a chunk size holds a value too long for one browser cookie."""

from unittest.mock import AsyncMock, Mock

import pytest
from reflex_auth.app import App
from reflex_auth.consts import COOKIE_CHUNK_SIZE, COOKIE_ID_TOKEN
from reflex_auth.cookie import MAX_COOKIE_CHUNKS, HTTPCookie, sync_cookies
from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import Response

import reflex as rx
from reflex.state import BaseState

from .conftest import BrowserTab

NAME = "chunked"
SIZE = 10


class ChunkedCookieState(BaseState):
    """A state holding one chunked cookie and one plain one."""

    _chunked: str = HTTPCookie(name=NAME, max_age=600, chunk_size=SIZE)
    _plain: str = HTTPCookie(name="plain", max_age=600)


@pytest.fixture
def mock_app(monkeypatch):
    module = Mock()
    app = App()
    app._event_namespace = AsyncMock()
    module.app = app
    monkeypatch.setattr("reflex_auth.cookie.get_app", lambda: module)
    monkeypatch.setattr("reflex_auth.cookie.State", ChunkedCookieState)
    monkeypatch.setattr(HTTPCookie, "notify_sync", Mock())
    return app


@pytest.fixture
def token(browser_tab: BrowserTab) -> str:
    return browser_tab.token


async def _sync(app: App, tab: BrowserTab, cookies: dict[str, str]) -> Response:
    """Send the tab's cookie-sync request, with its session, carrying ``cookies``."""
    request = Mock(spec=Request)
    request.headers = Headers({"X-Reflex-Client-Token": tab.token})
    request.cookies = cookies
    with tab.request(app):
        return await sync_cookies(request)


def _written(response) -> dict[str, str]:
    """Each cookie the response sets, by name, as ``value; attributes``."""
    written = {}
    for header in response.headers.getlist("Set-Cookie"):
        name, _, rest = header.partition("=")
        written[name] = rest
    return written


def _value(attributes: str) -> str:
    return attributes.split(";", 1)[0].strip('"')


cookie: HTTPCookie = vars(ChunkedCookieState)["_chunked"]


def test_a_value_that_fits_is_one_cookie_as_before():
    assert cookie.split_value("short") == ["short"]
    assert cookie.read_from({NAME: "short"}) == "short"


def test_a_longer_value_splits_and_joins_back():
    value = "header.payload.signature-that-is-long"
    chunks = cookie.split_value(value)
    assert chunks[0].startswith(f"{len(chunks)}~")
    assert all(len(chunk) <= SIZE for chunk in chunks[1:])
    browser = {NAME: chunks[0]} | {
        f"{NAME}.{index}": chunk for index, chunk in enumerate(chunks) if index
    }
    assert cookie.read_from(browser) == value


@pytest.mark.parametrize("missing", [1, 2])
def test_a_missing_chunk_reads_as_no_cookie_rather_than_half_a_token(missing):
    value = "a" * (SIZE * 3)
    chunks = cookie.split_value(value)
    browser = {NAME: chunks[0]} | {
        f"{NAME}.{index}": chunk
        for index, chunk in enumerate(chunks)
        if index and index != missing
    }
    assert cookie.read_from(browser) is None


@pytest.mark.parametrize("count", ["0", "1", str(MAX_COOKIE_CHUNKS + 1), "1000000000"])
def test_a_chunk_count_out_of_bounds_reads_as_no_cookie_without_lookups(count):
    class _Counting(dict):
        lookups = 0

        def get(self, key, default=None):
            type(self).lookups += 1
            return super().get(key, default)

    browser = _Counting({NAME: f"{count}~x"})
    assert cookie.read_from(browser) is None
    # Only the cookie itself was read, never a chunk the count names.
    assert _Counting.lookups == 1


@pytest.mark.parametrize("count", ["\u00b2", "\u0969", "\u0663", "\uff13"])
def test_a_count_in_digits_other_than_ascii_reads_as_a_plain_value(count):
    # Superscript two, Devanagari and Arabic-Indic three, fullwidth three:
    # str.isdigit accepts each, and int() refuses the first.
    head = f"{count}~x"
    assert cookie.read_from({NAME: head, f"{NAME}.1": "y"}) == head


@pytest.mark.asyncio
async def test_a_superscript_count_from_the_browser_does_not_fail_the_sync(
    mock_app, token, browser_tab
):
    head = "\u00b2~x"

    response = await _sync(mock_app, browser_tab, {NAME: head})

    assert response.status_code == 200
    async with mock_app.state_manager.modify_state(
        rx.BaseStateToken(ident=token, cls=ChunkedCookieState)
    ) as state:
        assert state._chunked == head


def test_a_value_needing_more_chunks_than_a_reader_accepts_is_refused():
    with pytest.raises(ValueError) as raised:
        cookie.split_value("x" * (SIZE * MAX_COOKIE_CHUNKS + 1))
    assert str(raised.value) == (
        f"{NAME} needs {MAX_COOKIE_CHUNKS + 1} cookies, more than the "
        f"{MAX_COOKIE_CHUNKS} a reader accepts"
    )
    assert len(cookie.split_value("x" * (SIZE * MAX_COOKIE_CHUNKS))) == (
        MAX_COOKIE_CHUNKS
    )


def test_a_plain_cookie_is_never_read_as_chunks():
    plain: HTTPCookie = vars(ChunkedCookieState)["_plain"]
    assert plain.split_value("x" * 100) == ["x" * 100]
    assert plain.read_from({"plain": "3~abc", "plain.1": "def"}) == "3~abc"


def test_the_id_token_cookie_is_chunked_and_holds_an_ml_dsa_token():
    assert COOKIE_ID_TOKEN.chunk_size == COOKIE_CHUNK_SIZE
    # About the size of an ML-DSA-65 id token: a 4412-character signature.
    token = "h" * 60 + "." + "p" * 600 + "." + "s" * 4412
    chunks = COOKIE_ID_TOKEN.split_value(token)
    assert len(chunks) == 2
    # Each cookie's name and value stay under the 4096 bytes a browser keeps.
    assert all(len(chunk) + 64 < 4096 for chunk in chunks)
    # An RS256 token still fits in one cookie, unchanged.
    rs256 = "h" * 60 + "." + "p" * 600 + "." + "s" * 342
    assert COOKIE_ID_TOKEN.split_value(rs256) == [rs256]


@pytest.mark.asyncio
async def test_a_long_value_is_synced_to_the_browser_in_chunks(
    mock_app, token, browser_tab
):
    value = "v" * (SIZE * 2 + 3)
    async with mock_app.state_manager.modify_state(
        rx.BaseStateToken(ident=token, cls=ChunkedCookieState)
    ) as state:
        state._chunked = value

    written = _written(await _sync(mock_app, browser_tab, {}))

    assert sorted(written) == [NAME, f"{NAME}.1", f"{NAME}.2"]
    joined = {name: _value(attributes) for name, attributes in written.items()}
    assert cookie.read_from(joined) == value
    assert all("Max-Age=600" in attributes for attributes in written.values())


@pytest.mark.asyncio
async def test_a_shorter_value_expires_the_chunks_the_browser_still_holds(
    mock_app, token, browser_tab
):
    old = cookie.split_value("o" * (SIZE * 3))
    browser = {NAME: old[0], f"{NAME}.1": old[1], f"{NAME}.2": old[2]}
    async with mock_app.state_manager.modify_state(
        rx.BaseStateToken(ident=token, cls=ChunkedCookieState)
    ) as state:
        state._chunked = "fits"

    written = _written(await _sync(mock_app, browser_tab, browser))

    assert _value(written[NAME]) == "fits"
    for stale in (f"{NAME}.1", f"{NAME}.2"):
        assert "Max-Age=0" in written[stale]


@pytest.mark.asyncio
async def test_deleting_the_cookie_expires_every_chunk(mock_app, token, browser_tab):
    old = cookie.split_value("o" * (SIZE * 2))
    browser = {NAME: old[0], f"{NAME}.1": old[1]}
    async with mock_app.state_manager.modify_state(
        rx.BaseStateToken(ident=token, cls=ChunkedCookieState)
    ) as state:
        state._chunked = "seed"
        del state._chunked

    written = _written(await _sync(mock_app, browser_tab, browser))

    assert sorted(written) == [NAME, f"{NAME}.1"]
    assert all("Max-Age=0" in attributes for attributes in written.values())


@pytest.mark.asyncio
async def test_chunks_from_the_browser_are_joined_onto_the_state(
    mock_app, token, browser_tab
):
    value = "b" * (SIZE * 2 + 1)
    chunks = cookie.split_value(value)
    browser = {NAME: chunks[0]} | {
        f"{NAME}.{index}": chunk for index, chunk in enumerate(chunks) if index
    }

    response = await _sync(mock_app, browser_tab, browser)

    assert response.headers.get("Set-Cookie") is None
    async with mock_app.state_manager.modify_state(
        rx.BaseStateToken(ident=token, cls=ChunkedCookieState)
    ) as state:
        assert state._chunked == value
