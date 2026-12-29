"""Integration test for the feedback plugin: record the tab, comment, and submit."""

from __future__ import annotations

import io
import json
import re
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from playwright.sync_api import Dialog, Locator, Page, Playwright, expect
from reflex_feedback import FeedbackMetadata

import reflex as rx
from reflex.testing import AppHarness, AppHarnessProd

# Chromium shares the current tab, the microphone and a fake camera without
# asking, so a recording starts unattended.
CAPTURE_ARGS = [
    "--auto-accept-this-tab-capture",
    "--use-fake-ui-for-media-stream",
    "--use-fake-device-for-media-stream",
]

# What the browser has kept of the recording: how many chunks of video and
# frames, and the text of each note.
SAVED = """() => new Promise((resolve) => {
    const request = indexedDB.open("reflex-feedback");
    request.onsuccess = () => {
        const stores = ["chunks", "frames", "recordings"];
        const transaction = request.result.transaction(stores);
        const [chunks, frames, recordings] = [
            transaction.objectStore("chunks").count(),
            transaction.objectStore("frames").count(),
            transaction.objectStore("recordings").getAll(),
        ];
        transaction.oncomplete = () => resolve({
            chunks: chunks.result,
            frames: frames.result,
            paused: recordings.result.some(({state}) => state.pausedAt != null),
            notes: recordings.result.flatMap(
                (recording) => recording.state.comments.map((c) => c.text),
            ),
        });
    };
})"""

# The sessionStorage key naming the recording a tab is making.
STORAGE_KEY = "reflex-feedback"


def _wait_for_saved(page: Page, *, chunks: int = 0, frames: int = 0):
    """Wait for the browser to have kept some of the recording.

    Args:
        page: The recording page.
        chunks: The chunks of video to wait for.
        frames: The comments' frames to wait for.
    """
    saved = {}
    for _ in range(100):
        saved = page.evaluate(SAVED)
        if saved["chunks"] >= chunks and saved["frames"] >= frames:
            return
        page.wait_for_timeout(100)
    pytest.fail(f"The browser kept {saved}, not {chunks} chunks and {frames} frames.")


def FeedbackApp():
    import dataclasses
    import json
    from collections.abc import Sequence
    from datetime import datetime

    import reflex_feedback
    from reflex_feedback.plugin import _Refused

    import reflex as rx
    from reflex.utils.exceptions import ImmutableStateError

    # What the handler received: the metadata's class and its fields as JSON
    # (times in ISO 8601), each file's name, bytes and type, the tab's client
    # token, the user's name, and whether the state was read-only.
    received: list[tuple] = []
    # The refusals the handler returns for the next submissions instead of
    # taking them, as reflex_feedback.reflex_build does.
    refusals: list[str] = []

    class UserState(rx.State):
        name: str = ""
        submissions: int = 0

        @rx.event
        def sign_in(self):
            self.name = "Ada"

        @rx.event(background=True)
        async def receive_feedback(
            self,
            metadata: reflex_feedback.FeedbackMetadata,
            artifacts: Sequence[reflex_feedback.FeedbackArtifact],
        ):
            if refusals:
                return _Refused(refusals.pop(0))  # pyright: ignore[reportArgumentType]
            try:
                self.submissions = -1
            except ImmutableStateError:
                read_only = True
            else:
                read_only = False
            received.append((
                type(metadata),
                json.loads(
                    json.dumps(dataclasses.asdict(metadata), default=datetime.isoformat)
                ),
                [(a.filename, a.file.read(), a.content_type) for a in artifacts],
                self.router.session.client_token,
                self.name,
                read_only,
            ))
            async with self:
                self.submissions += 1
            return None

    def index():
        return rx.el.main(
            rx.el.h1("Feedback test"),
            rx.link("Other page", href="/other"),
            rx.el.button("Sign in", on_click=UserState.sign_in),
            rx.el.p(UserState.name, id="name"),
            rx.el.p(UserState.submissions, id="submissions"),
            rx.el.p(UserState.router.session.client_token, id="client-token"),
            rx.el.div(
                "A card to comment on",
                id="card",
                style={"width": "300px", "height": "120px"},
            ),
            rx.el.button(
                "Custom pause", on_click=reflex_feedback.recorder.toggle_pause
            ),
        )

    def other():
        return rx.el.p("The other page", id="other")

    app = rx.App()
    app.add_page(index)
    app.add_page(other)

    # Set after rx.App(), which reloads the config from rxconfig.py.
    config = rx.config.get_config()
    config.plugins = [
        rx.plugins.RadixThemesPlugin(),
        reflex_feedback.FeedbackPlugin(on_feedback_received=UserState.receive_feedback),
    ]


@pytest.fixture(scope="module")
def feedback_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start the feedback app.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture.

    Yields:
        The running app harness.
    """
    with AppHarnessProd.create(
        root=tmp_path_factory.mktemp("feedback"), app_source=FeedbackApp
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


@pytest.fixture
def capture_page(playwright: Playwright) -> Generator[Page, None, None]:
    """A page in a Chromium that may record its own tab, on another site than the backend.

    The page is served from localhost and the backend from 127.0.0.1, so the
    browser sends the backend only its partitioned cookies.

    Args:
        playwright: The Playwright instance.

    Yields:
        The page.
    """
    browser = playwright.chromium.launch(args=CAPTURE_ARGS)
    context = browser.new_context(viewport={"width": 1200, "height": 800})
    yield context.new_page()
    browser.close()


def _session_cookies(page: Page) -> list[tuple[bool | None, str | None]]:
    """Get the session cookies the browser holds for the backend.

    Args:
        page: A page of the app.

    Returns:
        Whether each is hidden from scripts, and the site it is partitioned by.
    """
    return [
        (cookie.get("httpOnly"), cookie.get("partitionKey"))
        for cookie in page.context.cookies(rx.config.get_config().api_url)
        if cookie.get("name", "").startswith("__Host-reflex_session_")
    ]


def _open_app(feedback_app: AppHarness, page: Page) -> str:
    """Open the app's index page, on another site than the backend, once it has a session.

    Args:
        feedback_app: The running app.
        page: The page to open it in.

    Returns:
        The frontend's URL, as the page has it.
    """
    assert feedback_app.frontend_url is not None
    frontend_url = feedback_app.frontend_url.replace("127.0.0.1", "localhost")
    # The backend, running in this process, trusts the page's origin as it
    # would a deploy_url on another site.
    rx.config.get_config().deploy_url = frontend_url
    page.goto(frontend_url)
    expect(page.locator("#client-token")).not_to_have_text("")
    # The socket, which brings the token, may connect before the request that
    # sets the session's cookie is answered.
    for _ in range(100):
        if _session_cookies(page):
            return frontend_url
        page.wait_for_timeout(100)
    pytest.fail("The browser has no session cookie.")


def test_record_comment_and_submit(feedback_app: AppHarness, capture_page: Page):
    """A recording with a comment, across a navigation, reaches the event handler.

    The background handler runs in the sender's state, read-only, and updates
    their page by entering it.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    sent = len(received)
    frontend_url = _open_app(feedback_app, page)
    client_token = page.locator("#client-token")
    # The session is a partitioned cookie of the backend's site, which the
    # browser sends with the upload because it asks for credentials.
    assert _session_cookies(page) == [(True, "http://localhost")]

    launcher = page.get_by_role("button", name="Feedback")
    launcher.click()
    toolbar = page.get_by_role("toolbar", name="Feedback recording")
    expect(toolbar).to_be_visible()
    expect(launcher).to_be_hidden()

    page.get_by_role("button", name="Add comment").click()
    card = page.locator("#card").bounding_box()
    assert card is not None
    page.mouse.move(card["x"] + 10, card["y"] + 10)
    page.mouse.down()
    page.mouse.move(card["x"] + 110, card["y"] + 60, steps=5)
    page.mouse.up()
    page.get_by_role("textbox", name="Comment 1").fill("The card is too plain")
    # Leaving the note captures its frame.
    page.mouse.click(1100, 600)
    page.keyboard.press("Escape")

    # Signing in shows the name above the card, moving it down: the comment's
    # box follows it.
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#name")).to_have_text("Ada")
    page.wait_for_function(
        """top => {
            const card = document.getElementById("card").getBoundingClientRect();
            const box = document.querySelector(".rxfb-comment").getBoundingClientRect();
            return card.top > top && box.top - card.top === 10;
        }""",
        arg=card["y"],
    )
    moved = page.locator("#card").bounding_box()
    box = page.locator(".rxfb-comment").bounding_box()
    assert moved is not None
    assert box is not None
    assert (box["x"] - moved["x"], box["y"] - moved["y"]) == (10, 10)

    # A box over empty space is anchored to an element every page keeps.
    page.get_by_role("button", name="Add comment").click()
    page.mouse.move(900, 500)
    page.mouse.down()
    page.mouse.move(1000, 550, steps=5)
    page.mouse.up()
    # Leave selection mode and reopen the pin so the link can take focus.
    page.get_by_role("button", name="Add comment").click()
    page.get_by_role("button", name="Edit comment 2").click()
    page.get_by_role("textbox", name="Comment 2").fill("Empty space")

    # The recording carries on across client-side navigation, which leaving the
    # second note starts, while the comments stay on the page they were made on.
    page.get_by_role("link", name="Other page").click()
    expect(page.locator("#other")).to_be_visible()
    expect(toolbar).to_be_visible()
    expect(page.locator(".rxfb-comment").first).to_be_hidden()
    expect(page.locator(".rxfb-comment").nth(1)).to_be_hidden()

    # Reloading ends the tab's capture, so the browser asks first. The reloaded
    # page keeps the recording and its comments, and continuing it records a
    # second video.
    dialogs: list[str] = []

    def accept(dialog: Dialog):
        dialogs.append(dialog.type)
        dialog.accept()

    page.on("dialog", accept)
    # The browser keeps the video a second at a time, and a frame once it is
    # encoded: wait for the second that has the navigation, and both frames.
    _wait_for_saved(page, chunks=page.evaluate(SAVED)["chunks"] + 1, frames=2)
    page.reload()

    assert dialogs == ["beforeunload"]
    expect(toolbar.locator(".rxfb-status")).to_have_text(
        "Reloading the page paused the recording."
    )
    expect(toolbar.get_by_role("button")).to_have_text([
        "Continue recording",
        "Send",
        "Discard",
    ])
    expect(launcher).to_be_hidden()
    expect(page.locator(".rxfb-comment")).to_have_count(2)
    expect(
        page.get_by_role("textbox", name="Comment 2", include_hidden=True)
    ).to_have_value("Empty space")
    page.get_by_role("button", name="Continue recording").click()
    expect(page.get_by_role("button", name="Add comment")).to_be_visible()
    # A video is sent once it has recorded a chunk.
    _wait_for_saved(page, chunks=page.evaluate(SAVED)["chunks"] + 1)

    # A copy of the tab copies its sessionStorage, which names the recording:
    # the copy leaves the recording to the tab making it, and starts afresh.
    recording_id = page.evaluate(f"sessionStorage.getItem({STORAGE_KEY!r})")
    duplicate = page.context.new_page()
    duplicate.add_init_script(
        f"sessionStorage.setItem({STORAGE_KEY!r}, {json.dumps(recording_id)})"
    )
    duplicate.goto(page.url)
    expect(duplicate.get_by_role("button", name="Feedback")).to_be_visible(
        timeout=10_000
    )
    expect(duplicate.get_by_role("toolbar")).to_have_count(0)
    assert duplicate.evaluate(f"sessionStorage.getItem({STORAGE_KEY!r})") is None
    duplicate.close()

    page.get_by_role("button", name="Stop & send").click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    expect(launcher).to_be_visible(timeout=10_000)
    page.go_back()
    expect(page.locator("#submissions")).to_have_text("1")

    # The upload, and so the handler, finished before the browser said thanks.
    assert len(received) == sent + 1
    metadata_type, metadata, artifacts, token, name, read_only = received[-1]
    assert metadata_type is FeedbackMetadata
    assert (token, name, read_only) == (client_token.inner_text(), "Ada", True)
    assert [name for name, _, _ in artifacts] == [
        "video-1.webm",
        "video-2.webm",
        "comment-1.webp",
        "comment-2.webp",
    ]
    (
        (video_name, video, video_type),
        (resumed_name, resumed, resumed_type),
        (frame_name, frame, frame_type),
        (second_name, second_frame, second_type),
    ) = artifacts
    # WebM (EBML) videos, before and after the reload, and WebP images.
    assert [
        (video_name, video_type, video[:4]),
        (resumed_name, resumed_type, resumed[:4]),
    ] == [
        ("video-1.webm", "video/webm", b"\x1a\x45\xdf\xa3"),
        ("video-2.webm", "video/webm", b"\x1a\x45\xdf\xa3"),
    ]
    assert (frame_name, frame_type, frame[:4], frame[8:12]) == (
        "comment-1.webp",
        "image/webp",
        b"RIFF",
        b"WEBP",
    )
    assert (second_name, second_type, second_frame[:4], second_frame[8:12]) == (
        "comment-2.webp",
        "image/webp",
        b"RIFF",
        b"WEBP",
    )
    # Its frame shows the page the note was left on: the top edge of its box,
    # blue, where the next page is blank. The image is lossy, so the colour is
    # checked by its channels rather than exactly.
    image = Image.open(io.BytesIO(second_frame)).convert("RGB")
    row = image.crop((920, 500, 981, 501)).tobytes()
    edge = [tuple(row[x * 3 : x * 3 + 3]) for x in (0, 30, 60)]
    assert [blue - red > 60 for red, _, blue in edge] == [True, True, True], edge
    # Ids, times and sizes vary between runs: they are taken from what was
    # received, and checked for their form or against each other.
    assert re.fullmatch(r"[0-9a-f]{32}", metadata["id"])
    assert (
        datetime.fromisoformat(metadata["received_at"]).tzinfo
        == datetime.fromisoformat(metadata["started_at"]).tzinfo
        == UTC
    )
    base = frontend_url.rstrip("/")
    comment, second = metadata["comments"]
    frame_record, second_record = comment["frame"], second["frame"]
    navigated_ms = metadata["navigations"][1]["time_ms"]
    # The reloaded page's URL, as the server answers it, is noted when
    # recording continues.
    reloaded_ms = metadata["navigations"][2]["time_ms"]
    first_video, second_video = metadata["recordings"]
    # The second note is left by following the link, so it is painted on the
    # page as its box was drawn, at that time. The first video ends at the
    # reload, within a second (a chunk) of it, and the second starts after it.
    assert (
        0
        < comment["time_ms"]
        <= frame_record["time_ms"]
        < second["time_ms"]
        <= second_record["time_ms"]
        <= navigated_ms
        < first_video["duration_ms"]
        < second_video["time_ms"]
        <= reloaded_ms
    )
    assert (
        metadata["duration_ms"] == second_video["time_ms"] + second_video["duration_ms"]
    )
    assert metadata == {
        "id": metadata["id"],
        "received_at": metadata["received_at"],
        "started_at": metadata["started_at"],
        "duration_ms": metadata["duration_ms"],
        "page": {
            "url": f"{base}/",
            "title": "Feedbackapp | Index",
            "user_agent": page.evaluate("navigator.userAgent"),
            "viewport": {"width": 1200, "height": 800},
            "device_pixel_ratio": 1,
        },
        "recordings": [
            {
                "filename": "video-1.webm",
                "time_ms": 0,
                "duration_ms": first_video["duration_ms"],
                "mime_type": "video/webm;codecs=vp8,opus",
                "size": len(video),
                "microphone": True,
                "tab_audio": True,
            },
            {
                "filename": "video-2.webm",
                "time_ms": second_video["time_ms"],
                "duration_ms": second_video["duration_ms"],
                "mime_type": "video/webm;codecs=vp8,opus",
                "size": len(resumed),
                "microphone": True,
                "tab_audio": True,
            },
        ],
        "navigations": [
            {"time_ms": 0, "url": f"{base}/"},
            {"time_ms": navigated_ms, "url": f"{base}/other"},
            {"time_ms": reloaded_ms, "url": f"{base}/other/"},
        ],
        "comments": [
            {
                "id": 1,
                "time_ms": comment["time_ms"],
                "text": "The card is too plain",
                "url": f"{base}/",
                "rect": {
                    "x": round(card["x"]) + 10,
                    "y": round(card["y"]) + 10,
                    "width": 100,
                    "height": 50,
                },
                "viewport": {"width": 1200, "height": 800},
                "anchor": {"selector": "#card", "x": 10, "y": 10},
                "frame": {
                    "filename": "comment-1.webp",
                    "time_ms": frame_record["time_ms"],
                    "text": "The card is too plain",
                    "width": 1200,
                    "height": 800,
                    "mime_type": "image/webp",
                    "size": len(frame),
                },
            },
            {
                "id": 2,
                "time_ms": second["time_ms"],
                "text": "Empty space",
                "url": f"{base}/",
                "rect": {"x": 900, "y": 500, "width": 100, "height": 50},
                "viewport": {"width": 1200, "height": 800},
                "anchor": {"selector": "body > div", "x": 900, "y": 500},
                "frame": {
                    "filename": "comment-2.webp",
                    "time_ms": second_record["time_ms"],
                    "text": "Empty space",
                    "width": 1200,
                    "height": 800,
                    "mime_type": "image/webp",
                    "size": len(second_frame),
                },
            },
        ],
    }


# Shares the tab without its sound and blocks the microphone, as a user who
# turns off the tab's audio in the browser's prompt and refuses the microphone.
SILENT_CAPTURE = """
const devices = navigator.mediaDevices;
const getDisplayMedia = devices.getDisplayMedia.bind(devices);
devices.getDisplayMedia = (options) => getDisplayMedia({...options, audio: false});
devices.getUserMedia = () =>
    Promise.reject(new DOMException("Blocked", "NotAllowedError"));
"""


def test_feedback_pill(feedback_app: AppHarness, capture_page: Page):
    """Drawing across the toolbar keeps it in place and Escape restores the page.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    page.emulate_media(reduced_motion="reduce")
    _open_app(feedback_app, page)
    launcher = page.get_by_role("button", name="Feedback", exact=True)
    # The button can hold pointer capture before the toolbar takes over the drag.
    launcher.evaluate(
        """button => button.addEventListener("pointerdown", event => {
            button.setPointerCapture(event.pointerId);
        }, {once: true})"""
    )
    launcher.hover(position={"x": 20, "y": 20})
    page.mouse.down()
    page.mouse.move(670, 420, steps=4)
    page.mouse.up()
    position = launcher.bounding_box()
    assert position is not None
    assert (position["x"], position["y"]) == (650, 400)
    page.mouse.down()
    page.mouse.move(350, 240, steps=4)
    assert launcher.bounding_box() == {**position, "x": 330, "y": 220}
    page.keyboard.press("Escape")
    page.mouse.up()
    assert launcher.bounding_box() == position
    page.evaluate("localStorage.setItem('reflex-feedback:color', '#ff8d28')")
    page.reload()
    expect(launcher).to_be_visible()
    assert launcher.bounding_box() == position
    launcher.click()
    toolbar = page.get_by_role("toolbar", name="Feedback recording")
    draw = page.get_by_role("button", name="Add comment")
    buttons = toolbar.get_by_role("button")
    pause = buttons.first
    expect(pause).to_have_accessible_name("Pause recording")
    expect(pause).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    expect(pause).to_have_css("border-radius", "999px")
    expect(pause).to_have_css("width", "34px")
    expect(pause).to_have_css("height", "34px")
    expect(buttons.last).to_have_accessible_name("Stop & send")
    expect(buttons.last).to_have_css("background-color", "rgb(0, 136, 255)")
    pause.click()
    expect(draw).to_be_disabled()
    resume = toolbar.get_by_role("button", name="Resume recording")
    expect(resume).to_have_css("color", "rgb(255, 194, 105)")
    expect(resume).to_have_css("border-radius", "999px")
    resume.click()
    expect(page.get_by_role("button", name="Annotation color")).to_have_count(0)
    mic = toolbar.get_by_role("button", name="Mute microphone", exact=True)
    expect(mic).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    mic.locator(".rxfb-meter").click()
    unmute = toolbar.get_by_role("button", name="Unmute microphone", exact=True)
    expect(unmute.locator(".rxfb-meter")).to_have_count(0)
    page.mouse.move(0, 0)
    expect(unmute).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    expect(unmute).to_have_css("color", "rgb(237, 85, 93)")
    unmute.click()
    expect(mic.locator(".rxfb-meter")).to_be_visible()
    draw.click()
    page.mouse.move(0, 0)
    expect(draw).to_have_css("background-color", "rgba(0, 136, 255, 0.2)")
    expect(draw).to_have_css("color", "rgb(128, 196, 255)")
    expect(buttons.last).to_have_css("background-color", "rgb(0, 136, 255)")
    hint = page.locator(".tool-draw-hint")
    expect(hint).to_have_text("Drag to mark an areaEsc")
    expect(hint).to_be_visible()
    page.keyboard.press("Escape")
    expect(draw).to_have_attribute("aria-pressed", "false")
    draw.click()
    bounds = toolbar.bounding_box()
    assert bounds is not None
    page.mouse.move(120, 110)
    page.mouse.down()
    page.mouse.move(bounds["x"] + 50, bounds["y"] + 12, steps=5)
    page.mouse.up()
    note = page.get_by_role("textbox", name="Comment 1")
    expect(note).to_be_focused()
    expect(hint).to_be_hidden()
    note.fill("Move this")
    note.press("Enter")
    assert toolbar.bounding_box() == bounds
    pin = page.get_by_role("button", name="Edit comment 1")
    expect(pin).to_be_visible()
    expect(draw).to_have_attribute("aria-pressed", "true")
    expect(hint).to_have_count(0)
    page.mouse.move(0, 0)
    draw.hover()
    expect(page.get_by_role("tooltip")).to_have_text("Exit comment mode")

    draw.click()
    expect(page.locator(".rxfb-draw")).to_have_count(0)
    expect(pin).to_have_css("background-color", "rgb(0, 136, 255)")
    pin.click()
    expect(note).to_have_value("Move this")
    note.fill("   ")
    page.mouse.click(50, 400)
    pin.click()
    expect(note).to_have_value("Move this")
    note.fill("Revert this edit")
    editor = page.locator(".rxfb-comment[data-open]")
    editor.get_by_role("button", name="Cancel", exact=True).click()
    expect(note).to_have_value("Move this")
    expect(draw).to_have_attribute("aria-pressed", "false")

    draw.click()
    box = page.locator(".rxfb-comment")
    expect(page.locator(".rxfb-draw")).to_be_visible()
    expect(hint).to_have_count(0)
    before = box.bounding_box()
    assert before is not None
    pin.hover()
    page.mouse.down()
    page.mouse.move(840, 220, steps=4)
    page.mouse.up()
    after = box.bounding_box()
    assert after is not None
    assert after["x"] > before["x"]
    assert after["y"] < before["y"]
    expect(draw).to_have_attribute("aria-pressed", "true")
    pin.click()
    note.fill("Ignore this")
    note.press("Escape")
    expect(box.locator(".rxfb-editor")).to_have_css("opacity", "0")
    expect(box.locator(".rxfb-card")).to_have_css("width", "200px")
    expect(note).to_have_value("Move this")
    expect(draw).to_have_attribute("aria-pressed", "false")
    draw.click()
    expect(
        toolbar.get_by_role("button", name="Minimize recording toolbar")
    ).to_have_count(0)
    expect(toolbar.get_by_role("img", name="Recording", exact=True)).to_have_count(0)
    expect(draw).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Escape")
    expect(page.locator(".rxfb-draw")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(toolbar).to_be_hidden()
    launcher.click()
    expect(toolbar).to_be_visible()
    pin.click()
    expect(note).to_have_value("Move this")


def test_persistent_drawing(feedback_app: AppHarness, capture_page: Page):
    """Save, cancel and draw again without reactivating the tool.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback", exact=True).click()
    draw = page.get_by_role("button", name="Add comment")
    draw.click()
    editor = page.locator(".rxfb-comment[data-open]")
    comments = page.locator(".rxfb-comment")
    for number, action in enumerate(("Enter", "Cancel", "Save"), start=1):
        x = number * 250
        page.mouse.move(x, 100)
        page.mouse.down()
        page.mouse.move(x + 120, 180, steps=4)
        page.mouse.up()
        field = editor.get_by_role("textbox", name=f"Comment {number}")
        expect(field).to_be_focused()
        field.fill(f"Note {number}")
        if action == "Enter":
            field.press("Enter")
        else:
            editor.get_by_role("button", name=action, exact=True).click()
        expect(editor).to_have_count(0)
        expect(draw).to_have_attribute("aria-pressed", "true")
        expect(page.locator(".rxfb-draw > div")).to_have_count(0)
    expect(comments).to_have_count(2)
    expect(page.get_by_role("button", name="Edit comment 2")).to_have_count(0)
    page.mouse.click(100, 100)
    expect(comments).to_have_count(2)
    expect(page.locator(".rxfb-draw")).to_have_css("cursor", "crosshair")
    page.get_by_role("button", name="Edit comment 3").click()
    remove = page.get_by_role("button", name="Remove comment 3")
    remove.hover()
    page.mouse.down()
    expect(remove).to_have_css("transform", "matrix(0.92, 0, 0, 0.92, 0, 0)")
    page.mouse.up()
    expect(page.get_by_role("button", name="Edit comment 3")).to_have_count(0)
    expect(comments).to_have_count(1)
    expect(page.get_by_role("button", name="Edit comment 1")).to_be_visible()
    expect(draw).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Pause recording").click()
    expect(page.locator(".rxfb-draw")).to_have_count(0)
    page.get_by_role("button", name="Resume recording").click()
    expect(draw).to_have_attribute("aria-pressed", "false")


def test_pause_flushes_last_note(feedback_app: AppHarness, capture_page: Page):
    """Reload between periodic chunks and send the note with its video.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    _open_app(feedback_app, page)
    # Keep the first timeslice open until the user pauses, even on slow CI.
    page.evaluate("""() => {
        const start = MediaRecorder.prototype.start;
        MediaRecorder.prototype.start = function () { start.call(this); };
    }""")
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    page.mouse.move(100, 100)
    page.mouse.down()
    page.mouse.move(250, 180, steps=4)
    page.mouse.up()
    note = page.get_by_role("textbox", name="Comment 1")
    note.fill("Last note")
    note.press("Enter")
    _wait_for_saved(page, frames=1)
    pin = page.get_by_role("button", name="Edit comment 1")
    page.mouse.move(0, 0)
    card = page.locator(".rxfb-card")
    expect(card).to_have_css("opacity", "0")
    pin.hover()
    expect(card).to_have_css("opacity", "1")
    expect(card).to_have_css("width", "200px")
    card.evaluate("""card => {
        window.expansion = [];
        card.addEventListener("transitionrun", event => {
            if (event.target === card) window.expansion.push(event.propertyName);
        });
    }""")
    pin.click()
    expect(note).to_be_focused()
    expect(card).to_have_css("width", "264px")
    assert page.evaluate("window.expansion.sort()") == ["height", "width"]
    note.fill("Discard this edit")
    page.get_by_role("button", name="Cancel", exact=True).click()
    # Cancel releases the editor immediately, even while the card fades out.
    assert card.evaluate("el => getComputedStyle(el).pointerEvents") == "none"
    expect(card).to_have_css("opacity", "0")
    expect(pin).to_have_attribute("aria-expanded", "false")
    expect(note).to_have_value("Last note")
    page.get_by_role("button", name="Pause recording").click()
    _wait_for_saved(page, chunks=1)
    page.on("dialog", lambda dialog: dialog.accept())
    page.reload()
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    metadata = received[-1][1]
    (comment,) = metadata["comments"]
    assert comment["text"] == comment["frame"]["text"] == "Last note"
    assert comment["time_ms"] <= comment["frame"]["time_ms"] <= metadata["duration_ms"]


def test_reload_during_pause(feedback_app: AppHarness, capture_page: Page):
    """Continuing a paused recording excludes the pause from video and note times.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    _open_app(feedback_app, page)
    start = datetime.now(UTC).replace(microsecond=0)
    page.clock.set_fixed_time(start)
    page.get_by_role("button", name="Feedback", exact=True).click()
    pause = page.get_by_role("button", name="Pause recording")
    expect(pause).to_be_visible()
    page.get_by_role("button", name="Mute microphone", exact=True).click()
    unmute = page.get_by_role("button", name="Unmute microphone", exact=True)
    expect(unmute).to_be_visible()
    page.clock.set_fixed_time(start + timedelta(seconds=5))
    _wait_for_saved(page, chunks=1)
    pause.click()
    expect(page.get_by_role("button", name="Resume recording")).to_be_visible()
    assert page.evaluate(SAVED)["paused"] is True
    page.clock.set_fixed_time(start + timedelta(minutes=1))
    page.on("dialog", lambda dialog: dialog.accept())
    page.reload()
    resume = page.get_by_role("button", name="Continue recording")
    expect(resume).to_be_visible()
    page.clock.set_fixed_time(start + timedelta(minutes=2))
    resume.click()
    expect(pause).to_be_visible()
    expect(unmute).to_be_visible()
    unmute.click()
    expect(
        page.get_by_role("button", name="Mute microphone", exact=True)
    ).to_be_visible()
    page.clock.set_fixed_time(start + timedelta(minutes=2, seconds=2))
    page.get_by_role("button", name="Add comment").click()
    page.mouse.move(100, 100)
    page.mouse.down()
    page.mouse.move(250, 180, steps=4)
    page.mouse.up()
    note = page.get_by_role("textbox", name="Comment 1")
    note.fill("After the pause")
    note.press("Enter")
    _wait_for_saved(page, chunks=2, frames=1)
    pause.click()
    expect(note).not_to_be_editable()
    page.get_by_role("button", name="Stop & send").click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    metadata = received[-1][1]
    assert [
        (part["time_ms"], part["duration_ms"]) for part in metadata["recordings"]
    ] == [
        (0, 5000),
        (5000, 2000),
    ]
    (comment,) = metadata["comments"]
    assert comment["time_ms"] == comment["frame"]["time_ms"] == 7000
    assert comment["text"] == comment["frame"]["text"] == "After the pause"


def test_sharing_ends_during_discard(feedback_app: AppHarness, capture_page: Page):
    """Ending sharing during confirmation must leave the decision to the user.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    _open_app(feedback_app, page)
    page.evaluate("""() => {
        const devices = navigator.mediaDevices;
        const share = devices.getDisplayMedia.bind(devices);
        devices.getDisplayMedia = async options => {
            const stream = await share(options);
            window.sharedTrack = stream.getVideoTracks()[0];
            return stream;
        };
    }""")
    uploads = []
    page.on(
        "request",
        lambda r: (
            uploads.append(r.url) if r.url.endswith("/_reflex/feedback") else None
        ),
    )
    launcher = page.get_by_role("button", name="Feedback", exact=True)
    launcher.click()
    close = page.get_by_role("button", name="Discard recording", exact=True)
    expect(close).to_be_visible()
    _wait_for_saved(page, chunks=1)
    close.click()
    expect(page.get_by_role("alertdialog")).to_be_visible()
    page.evaluate("""() => {
        window.sharedTrack.stop();
        window.sharedTrack.dispatchEvent(new Event("ended"));
    }""")
    expect(page.get_by_role("button", name="Send", exact=True)).to_be_visible()
    page.get_by_role("button", name="Discard", exact=True).click()
    expect(launcher).to_be_visible()
    assert uploads == []


def test_reload_blank_edit(feedback_app: AppHarness, capture_page: Page):
    """Recover the saved note when a reload interrupts an invalid edit.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    page.mouse.move(100, 100)
    page.mouse.down()
    page.mouse.move(250, 180, steps=4)
    page.mouse.up()
    note = page.get_by_role("textbox", name="Comment 1")
    note.fill("Saved text")
    note.press("Enter")
    _wait_for_saved(page, chunks=1, frames=1)
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Edit comment 1").click()
    note.fill("   ")
    expect(page.get_by_role("button", name="Save", exact=True)).to_be_disabled()
    page.on("dialog", lambda dialog: dialog.accept())
    page.reload()
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    (comment,) = received[-1][1]["comments"]
    assert comment["text"] == comment["frame"]["text"] == "Saved text"


def test_discard_recording(feedback_app: AppHarness, capture_page: Page):
    """Closing asks before discarding and keeps the recording private.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    page.emulate_media(reduced_motion="reduce")
    _open_app(feedback_app, page)
    uploads = []
    page.on(
        "request",
        lambda r: (
            uploads.append(r.url) if r.url.endswith("/_reflex/feedback") else None
        ),
    )
    launcher = page.get_by_role("button", name="Feedback", exact=True)
    launcher.click()
    close = page.get_by_role("button", name="Discard recording", exact=True)
    confirm = page.get_by_role("alertdialog", name="Discard recording?")
    pause = page.get_by_role("button", name="Pause recording")
    resume = page.get_by_role("button", name="Resume recording")
    expect(pause).to_be_visible()
    page.get_by_role("button", name="Add comment").click()
    close.hover()
    expect(close).to_have_css("color", "rgb(255, 144, 151)")
    close.click()
    expect(confirm).to_be_visible()
    expect(confirm.get_by_role("button", name="Keep")).to_be_focused()
    page.get_by_role("button", name="Custom pause").click()
    expect(confirm).to_be_visible()
    expect(page.locator(".rxfb-tools")).to_have_attribute("data-paused", "true")
    expect(page.locator(".rxfb-draw")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(close).to_be_focused()
    expect(pause).to_be_visible()
    pause.click()
    # Keep replaces the wider confirmation with the toolbar under the mouse.
    page.emulate_media(reduced_motion="no-preference")
    tooltip = page.get_by_role("tooltip")
    close.hover()
    expect(tooltip).to_have_text("Discard recording")
    close.click()
    confirm.get_by_role("button", name="Keep").click()
    close.hover()
    expect(tooltip).to_have_text("Discard recording")
    panel = page.locator(".rxfb-tools")
    panel.evaluate("el => Promise.all(el.getAnimations().map(a => a.finished))")
    arrow_offset = close.evaluate("""button => {
        const rect = button.getBoundingClientRect();
        const tip = document.getElementById(button.getAttribute("aria-describedby"));
        const arrow = parseFloat(getComputedStyle(tip, "::after").left);
        const center = rect.left + rect.width / 2;
        return Math.round(tip.getBoundingClientRect().left + arrow - center);
    }""")
    assert arrow_offset == 0
    page.emulate_media(reduced_motion="reduce")
    expect(resume).to_be_visible()
    resume.click()
    _wait_for_saved(page, chunks=1)
    page.set_viewport_size({"width": 320, "height": 640})
    close.click()
    expect(confirm).to_be_in_viewport(ratio=1)
    confirm.get_by_role("button", name="Discard", exact=True).click()
    expect(launcher).to_be_visible()
    launcher.hover()
    expect(launcher).to_have_css("color", "rgb(248, 248, 250)")
    expect(confirm).to_be_hidden()
    assert page.evaluate(f"sessionStorage.getItem({STORAGE_KEY!r})") is None
    assert uploads == []
    launcher.click()
    expect(pause).to_be_visible()


def _record_and_send(page: Page, status: int | None = None):
    """Record the tab, then stop and send the recording.

    Args:
        page: The app's page.
        status: The status a proxy in front of the backend answers the upload
            with, without a body, or None to let it through.
    """
    page.get_by_role("button", name="Feedback", exact=True).click()
    expect(page.get_by_role("button", name="Pause recording")).to_be_visible()
    _wait_for_saved(page, chunks=1)
    if status is not None:
        page.route(
            "**/_reflex/feedback",
            lambda route: route.fulfill(status=status, body="Proxy"),
            times=1,
        )
    page.get_by_role("button", name="Stop & send").click()


def test_refused_upload_kept(feedback_app: AppHarness, capture_page: Page):
    """An upload the app refuses says why, and keeps the recording to send later.

    A failure, or a proxy's refusal, offers to retry. Once the app takes the
    recording, it is sent. One too large to send can only be kept or discarded.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    refusals = feedback_app.app_module.refusals
    sent = len(received)
    _open_app(feedback_app, page)
    recovery = page.locator(".rxfb-recovery")
    alert = recovery.get_by_role("alert")
    _record_and_send(page, 404)
    expect(alert).to_have_text("Upload failed. Your recording is saved here.")
    expect(recovery.get_by_role("button")).to_have_text([
        "Download",
        "Discard",
        "Retry",
    ])
    refusals.extend(["not_accepting", "sign_in_required"])
    # Each time: the button that sends it, then what the user is told.
    for button, message in [
        (
            "Retry",
            (
                "This app isn't accepting feedback right now. Your recording "
                "is saved here, so you can send it later."
            ),
        ),
        ("Send", "Sign in to send feedback. Your recording is saved here."),
    ]:
        recovery.get_by_role("button", name=button, exact=True).click()
        expect(alert).to_have_text(message)
        expect(recovery.get_by_role("button")).to_have_text([
            "Download",
            "Discard",
            "Send",
        ])
    assert (refusals, len(received)) == ([], sent)
    recovery.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    assert len(received) == sent + 1

    launcher = page.get_by_role("button", name="Feedback", exact=True)
    expect(launcher).to_be_visible(timeout=10_000)
    _record_and_send(page, 413)
    expect(alert).to_have_text(
        "This recording is too large to send. Download it to keep it."
    )
    expect(recovery.get_by_role("button")).to_have_text(["Download", "Discard"])
    recovery.get_by_role("button", name="Discard", exact=True).click()
    expect(launcher).to_be_visible()
    assert len(received) == sent + 1


def test_feedback_countdown(feedback_app: AppHarness, capture_page: Page):
    """Warn in the last 30 seconds, then confirm the automatic submission.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    page.emulate_media(reduced_motion="reduce")
    _open_app(feedback_app, page)
    start = datetime.now(UTC).replace(microsecond=0)
    page.clock.install(time=start)
    page.clock.pause_at(start + timedelta(seconds=2))
    launcher = page.get_by_role("button", name="Feedback", exact=True)
    launcher.click()
    expect(page.get_by_role("toolbar", name="Feedback recording")).to_be_visible()
    countdown = page.get_by_role("timer")
    expect(countdown).to_have_count(0)
    # The media encoder runs in real time even when the page clock jumps.
    _wait_for_saved(page, chunks=1)
    page.clock.fast_forward(569_000)
    expect(countdown).to_have_count(0)
    page.keyboard.press("Escape")
    expect(launcher).to_have_text("Feedback")
    page.clock.fast_forward(1_000)
    expect(launcher).to_have_text("0:30")
    notice = page.locator(".tool-notice")
    expect(notice).to_be_visible()
    expect(notice).to_have_text(
        "Recording ends soon. Feedback will be sent automatically."
    )
    launcher.click()
    expect(countdown).to_have_text("0:30")
    page.get_by_role("button", name="Pause recording").click()
    page.clock.fast_forward(15_000)
    expect(countdown).to_have_text("0:30")
    page.get_by_role("button", name="Resume recording").click()
    countdown.hover()
    page.clock.fast_forward(1_000)
    expect(page.get_by_role("tooltip")).to_have_text(
        "Recording ends soon. Feedback will be sent automatically."
    )
    page.clock.fast_forward(28_000)
    expect(countdown).to_have_text("0:01")
    page.clock.fast_forward(1_000)
    expect(page.get_by_text("Time's up. Feedback sent!", exact=True)).to_be_visible(
        timeout=20_000
    )
    expect(page.locator("#submissions")).to_have_text("1")


def test_feedback_compact_toolbar(feedback_app: AppHarness, capture_page: Page):
    """Keep the recording controls usable in a narrow window.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    page.set_viewport_size({"width": 320, "height": 640})
    page.emulate_media(reduced_motion="reduce")
    _open_app(feedback_app, page)
    launcher = page.get_by_role("button", name="Feedback", exact=True)
    launcher.click()
    expect(page.get_by_role("button", name="Add comment")).to_be_in_viewport(ratio=1)
    send = page.get_by_role("button", name="Stop & send")
    expect(page.get_by_role("button", name="Pause recording")).to_be_in_viewport(
        ratio=1
    )
    expect(send).to_be_in_viewport(ratio=1)
    bounds = send.bounding_box()
    assert bounds is not None
    assert bounds["width"] == bounds["height"]

    # Keep both the compact preview and the wider editor next to a right-edge pin.
    page.get_by_role("button", name="Add comment").click()
    page.mouse.move(160, 295)
    page.mouse.down()
    page.mouse.move(306, 380, steps=4)
    page.mouse.up()
    note = page.get_by_role("textbox", name="Comment 1")
    note.fill("Near the edge")
    page.mouse.move(10, 10)
    note.press("Enter")
    card = page.locator(".rxfb-card")
    expect(card).to_have_css("opacity", "0")
    pin = page.get_by_role("button", name="Edit comment 1")
    page.emulate_media(reduced_motion="no-preference")
    pin.hover()
    expect(card).to_have_css("opacity", "1")
    expect(card).to_have_css("width", "200px")
    preview = card.bounding_box()
    assert preview is not None
    assert (preview["x"], preview["width"]) == (108, 200)
    pin.click()
    expect(note).to_be_focused()
    expect(card).to_have_css("width", "264px")
    editor = card.bounding_box()
    assert editor is not None
    assert (editor["x"], editor["width"]) == (44, 264)


def test_feedback_unavailable(feedback_app: AppHarness, capture_page: Page):
    """A browser without tab capture explains why it cannot record.

    Args:
        feedback_app: The running app.
        capture_page: A page without tab sharing.
    """
    page = capture_page
    page.add_init_script("navigator.mediaDevices.getDisplayMedia = undefined")
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback", exact=True).click()
    expect(page.locator(".tool-unavailable")).to_have_text(
        "Tab sharing requires a supported desktop browser."
    )
    expect(page.get_by_role("button", name="Add comment")).to_have_count(0)


def test_record_without_sound(feedback_app: AppHarness, capture_page: Page):
    """A recording with neither the tab's sound nor the microphone has a video.

    Chromium records nothing while the recording's audio has no source, so the
    plugin feeds it silence.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    sent = len(received)
    page.add_init_script(SILENT_CAPTURE)
    frontend_url = _open_app(feedback_app, page)

    page.get_by_role("button", name="Feedback").click()
    expect(page.locator(".rxfb-mic")).to_have_text("Muted")
    _wait_for_saved(page, chunks=1)
    page.get_by_role("button", name="Stop & send").click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)

    assert len(received) == sent + 1
    metadata_type, metadata, artifacts, _, _, _ = received[-1]
    assert metadata_type is FeedbackMetadata
    [(video_name, video, video_type)] = artifacts
    assert (video_name, video_type, video[:4]) == (
        "video-1.webm",
        "video/webm",
        b"\x1a\x45\xdf\xa3",
    )
    [recording] = metadata["recordings"]
    base = frontend_url.rstrip("/")
    assert metadata == {
        "id": metadata["id"],
        "received_at": metadata["received_at"],
        "started_at": metadata["started_at"],
        "duration_ms": recording["duration_ms"],
        "page": {
            "url": f"{base}/",
            "title": "Feedbackapp | Index",
            "user_agent": page.evaluate("navigator.userAgent"),
            "viewport": {"width": 1200, "height": 800},
            "device_pixel_ratio": 1,
        },
        "recordings": [
            {
                "filename": "video-1.webm",
                "time_ms": 0,
                "duration_ms": recording["duration_ms"],
                "mime_type": "video/webm;codecs=vp8,opus",
                "size": len(video),
                "microphone": False,
                "tab_audio": False,
            }
        ],
        "navigations": [{"time_ms": 0, "url": f"{base}/"}],
        "comments": [],
    }


# Keeps each AudioContext and microphone stream the page makes, and fails the
# first MediaRecorder, as a browser that cannot record the stream would.
FAILING_FIRST_RECORDER = """
window.__contexts = [];
window.__mics = [];
const NativeAudioContext = window.AudioContext;
window.AudioContext = class extends NativeAudioContext {
    constructor(...args) {
        super(...args);
        window.__contexts.push(this);
    }
};
const devices = navigator.mediaDevices;
const getUserMedia = devices.getUserMedia.bind(devices);
devices.getUserMedia = async (constraints) => {
    const mic = await getUserMedia(constraints);
    window.__mics.push(mic);
    return mic;
};
let fail = true;
window.MediaRecorder = class extends window.MediaRecorder {
    constructor(...args) {
        if (fail) {
            fail = false;
            throw new DOMException("No recorder", "NotSupportedError");
        }
        super(...args);
    }
};
"""


def test_failed_start_and_ended_microphone(
    feedback_app: AppHarness, capture_page: Page
):
    """A recording that fails to start leaves no audio running, and a microphone that ends can be turned on again.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    page.add_init_script(FAILING_FIRST_RECORDER)
    _open_app(feedback_app, page)
    launcher = page.get_by_role("button", name="Feedback")

    launcher.click()
    expect(page.locator(".rxfb-status")).to_have_text(
        "Recording could not start: NotSupportedError: No recorder"
    )
    page.wait_for_function("window.__contexts.length === 1")
    page.wait_for_function("window.__contexts[0].state === 'closed'", timeout=5_000)

    page.get_by_role("button", name="Dismiss").click()
    launcher.click()
    mic = page.locator(".rxfb-mic")
    expect(mic).to_have_attribute("aria-label", "Mute microphone")
    assert page.evaluate("window.__contexts.map((context) => context.state)") == [
        "closed",
        "running",
    ]

    # The browser ends the track when the device goes away or access is
    # revoked; stopping it does not fire `ended`, so the test fires it.
    page.evaluate("""() => {
        const track = window.__mics[0].getAudioTracks()[0];
        track.stop();
        track.dispatchEvent(new Event("ended"));
    }""")
    expect(mic).to_have_attribute(
        "aria-label", "The microphone stopped. Click to turn it on again."
    )
    expect(mic).to_have_text("Muted")
    mic.click()
    expect(mic).to_have_attribute("aria-label", "Mute microphone")
    assert page.evaluate("window.__mics.length") == 2


# Keeps the recorder from handing over any video until it stops, so nothing but
# typing a note can keep its text.
NO_CHUNKS = """
const start = MediaRecorder.prototype.start;
MediaRecorder.prototype.start = function () { start.call(this); };
"""


def test_reload_keeps_note_being_written(feedback_app: AppHarness, capture_page: Page):
    """A note still being written when the page reloads keeps its text.

    When the recording stops on another page, its frame shows the page the note
    is about, with the note.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    received = feedback_app.app_module.received
    sent = len(received)
    page.add_init_script(NO_CHUNKS)
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback").click()
    page.get_by_role("button", name="Add comment").click()
    page.mouse.move(900, 500)
    page.mouse.down()
    page.mouse.move(1000, 550, steps=5)
    page.mouse.up()
    page.get_by_role("textbox", name="Comment 1").fill("Half a thou")
    page.wait_for_timeout(500)
    assert page.evaluate(SAVED) == {
        "chunks": 0,
        "frames": 1,
        "paused": False,
        "notes": ["Half a thou"],
    }

    page.on("dialog", lambda dialog: dialog.accept())
    page.reload()
    expect(page.get_by_role("textbox", name="Comment 1")).to_have_value("Half a thou")

    page.get_by_role("button", name="Continue recording").click()
    expect(page.get_by_role("button", name="Add comment")).to_be_visible()
    page.get_by_role("link", name="Other page").click()
    expect(page.locator("#other")).to_be_visible()
    page.get_by_role("button", name="Stop & send").click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    assert len(received) == sent + 1
    _, metadata, artifacts, _, _, _ = received[-1]
    assert [filename for filename, _, _ in artifacts] == [
        "video-1.webm",
        "comment-1.webp",
    ]
    (comment,) = metadata["comments"]
    assert comment["text"] == comment["frame"]["text"] == "Half a thou"
    assert _painted(artifacts[1][1], 900, 500) == PAINTED


# Each note the browser has kept, with the text of the frame kept for it.
KEPT_NOTES = """() => new Promise((resolve) => {
    const request = indexedDB.open("reflex-feedback");
    request.onsuccess = () => {
        const transaction = request.result.transaction(["frames", "recordings"]);
        const [recordings, frames, keys] = [
            transaction.objectStore("recordings").getAll(),
            transaction.objectStore("frames").getAll(),
            transaction.objectStore("frames").getAllKeys(),
        ];
        transaction.oncomplete = () => {
            const shown = new Map(
                keys.result.map(([, id], i) => [id, frames.result[i].record.text]),
            );
            resolve(recordings.result.flatMap(({state}) => state.comments.map(
                ({id, text}) => [text, shown.get(id) ?? null],
            )));
        };
    };
})"""

# Holds each encoding of a comment's frame until it is called, or the page
# reloads.
HOLD_ENCODING = """() => {
    const toBlob = HTMLCanvasElement.prototype.toBlob;
    window.held = [];
    HTMLCanvasElement.prototype.toBlob = function (...args) {
        window.held.push(() => toBlob.apply(this, args));
    };
}"""

# Leaves the browser no room for the comments' frames.
FULL_STORAGE = """() => {
    const put = IDBObjectStore.prototype.put;
    IDBObjectStore.prototype.put = function (...args) {
        if (this.name === "frames") this.transaction.abort();
        return put.apply(this, args);
    };
}"""

# Adds hideTab, after which the shared tab has no frame, as before its first one,
# until showTab is called.
HOLD_STREAM = """() => {
    const width = Object.getOwnPropertyDescriptor(
        HTMLVideoElement.prototype, "videoWidth",
    );
    const play = HTMLMediaElement.prototype.play;
    let preview;
    HTMLMediaElement.prototype.play = function () {
        preview = this;
        return play.call(this);
    };
    window.hideTab = () => {
        Object.defineProperty(HTMLVideoElement.prototype, "videoWidth", {
            configurable: true,
            get: () => 0,
        });
    };
    window.showTab = () => {
        Object.defineProperty(HTMLVideoElement.prototype, "videoWidth", width);
        preview.dispatchEvent(new Event("loadeddata"));
    };
}"""

# Turns the kept recording into one an earlier version kept, whose frames had no
# picture of the page: an edited note has the frame of its earlier text, and one
# whose frame a reload cut short has none.
AS_EARLIER_VERSION = """() => new Promise((resolve) => {
    const request = indexedDB.open("reflex-feedback");
    request.onsuccess = () => {
        const transaction = request.result.transaction("frames", "readwrite");
        const frames = transaction.objectStore("frames");
        frames.openCursor().onsuccess = ({target: {result: cursor}}) => {
            if (!cursor) return;
            const {blob, record} = cursor.value;
            if (record.text) cursor.update({blob, record});
            else cursor.delete();
            cursor.continue();
        };
        transaction.oncomplete = () => resolve();
    };
})"""

# What _painted finds in a frame that shows its comment's box and note.
PAINTED = {"box": True, "card": True, "text": True}


def _painted(frame: bytes, x: float, y: float) -> dict[str, bool]:
    """Look for a comment's box and note in a frame they were painted on.

    The image is lossy, so colours are checked by their channels rather than
    exactly.

    Args:
        frame: The image.
        x: The left of the comment's box, which is 100 by 50 pixels.
        y: The top of the box.

    Returns:
        Whether the image has the box's blue edge, the note's dark card below it
        and light text on the card.
    """
    image = Image.open(io.BytesIO(frame)).convert("RGB")
    left, top = round(x), round(y)
    red, _, blue = image.crop((left + 80, top, left + 81, top + 1)).tobytes()
    # Within the card's padding, then its first line of text.
    edge = image.crop((left + 4, top + 66, left + 260, top + 70)).convert("L")
    line = image.crop((left + 12, top + 74, left + 252, top + 96)).convert("L")
    return {
        "box": blue - red > 60,
        "card": max(edge.tobytes()) < 60,
        "text": max(line.tobytes()) > 200,
    }


def _draw_comment(page: Page, number: int, x: int, y: int) -> Locator:
    """Draw a comment's box, 100 by 50 pixels, while drawing is on.

    Args:
        page: The recording page.
        number: The comment's number.
        x: The left of the box.
        y: The top of the box.

    Returns:
        The comment's note, which has the focus.
    """
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 100, y + 50, steps=5)
    page.mouse.up()
    note = page.get_by_role("textbox", name=f"Comment {number}")
    expect(note).to_be_focused()
    return note


def _move_comment(page: Page, number: int, x: int, y: int) -> tuple[float, float]:
    """Move a comment's box by dragging its pin.

    Args:
        page: The recording page.
        number: The comment's number.
        x: Where to drop the pin.
        y: Where to drop the pin.

    Returns:
        The left and the top of the moved box.
    """
    box = page.locator(".rxfb-comment").nth(number - 1)
    before = box.bounding_box()
    page.get_by_role("button", name=f"Edit comment {number}").hover()
    page.mouse.down()
    page.mouse.move(x, y, steps=4)
    page.mouse.up()
    after = box.bounding_box()
    assert before is not None
    assert after is not None
    assert (after["x"], after["y"]) != (before["x"], before["y"])
    return after["x"], after["y"]


def _wait_for_notes(page: Page, expected: list[list[str | None]]):
    """Wait for the browser to have kept the comments' notes and frames.

    Args:
        page: The recording page.
        expected: Each comment's note, and the text of its frame.
    """
    kept = None
    for _ in range(100):
        kept = page.evaluate(KEPT_NOTES)
        if kept == expected:
            return
        page.wait_for_timeout(100)
    pytest.fail(f"The browser kept {kept}, not {expected}.")


def _send_after_reload(page: Page, received: list[tuple], action: str) -> tuple:
    """Reload the recording page, then send the recording.

    Args:
        page: The recording page.
        received: What the app's handler received.
        action: The button to press on the reloaded page: "Send", or "Continue
            recording" to stop and send it after that.

    Returns:
        The metadata's comments, and the images of their frames by filename.
    """
    sent = len(received)
    page.once("dialog", lambda dialog: dialog.accept())
    page.reload()
    page.get_by_role("button", name=action, exact=True).click()
    if action != "Send":
        page.get_by_role("button", name="Stop & send").click()
    expect(page.get_by_text("Thanks, feedback sent!")).to_be_visible(timeout=20_000)
    assert len(received) == sent + 1
    _, metadata, artifacts, _, _, _ = received[-1]
    return metadata["comments"], {
        name: image for name, image, _ in artifacts if name.startswith("comment-")
    }


@pytest.mark.parametrize("action", ["Send", "Continue recording"])
@pytest.mark.parametrize("leave", ["link", "reload"])
def test_reload_before_frames(
    feedback_app: AppHarness, capture_page: Page, leave: str, action: str
):
    """Every comment's frame shows its note, however soon the page reloads.

    The browser encodes no frame before the reload, after which one comment's
    note was edited, another's box was moved, and a third was just made.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
        leave: How the user leaves the last note: by following a link, or by
            reloading the page while writing it.
        action: What the user does on the reloaded page.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback", exact=True).click()
    draw = page.get_by_role("button", name="Add comment")
    draw.click()
    _draw_comment(page, 1, 100, 300).fill("First thought")
    page.keyboard.press("Enter")
    _draw_comment(page, 2, 500, 300).fill("Moved")
    page.keyboard.press("Enter")
    _wait_for_notes(page, [["First thought", "First thought"], ["Moved", "Moved"]])
    _wait_for_saved(page, chunks=1)

    page.evaluate(HOLD_ENCODING)
    page.get_by_role("button", name="Edit comment 1").click()
    page.get_by_role("textbox", name="Comment 1").fill("Second thought")
    page.keyboard.press("Enter")
    moved = _move_comment(page, 2, 700, 450)
    note = _draw_comment(page, 3, 900, 500)
    if leave == "link":
        # Leave selection mode and reopen the pin so the link can take focus.
        draw.click()
        page.get_by_role("button", name="Edit comment 3").click()
    note.fill("Last note")
    if leave == "link":
        page.get_by_role("link", name="Other page").click()
        expect(page.locator("#other")).to_be_visible()
    _wait_for_notes(
        page, [["Second thought", "First thought"], ["Moved", ""], ["Last note", ""]]
    )

    comments, images = _send_after_reload(
        page, feedback_app.app_module.received, action
    )
    assert [(c["text"], c["frame"] and c["frame"]["text"]) for c in comments] == [
        ("Second thought", "Second thought"),
        ("Moved", "Moved"),
        ("Last note", "Last note"),
    ]
    assert {
        "comment-1.webp": _painted(images["comment-1.webp"], 100, 300),
        "comment-2.webp": _painted(images["comment-2.webp"], *moved),
        "comment-3.webp": _painted(images["comment-3.webp"], 900, 500),
    } == dict.fromkeys(images, PAINTED)


@pytest.mark.parametrize("painted", [False, True])
def test_move_while_encoding_frame(
    feedback_app: AppHarness, capture_page: Page, painted: bool
):
    """A frame encoded after its comment's box was moved is not kept.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
        painted: Whether the note is painted on that frame, as when the shared
            tab has none that shows it.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    _open_app(feedback_app, page)
    page.evaluate(HOLD_ENCODING)
    page.evaluate(HOLD_STREAM)
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    _draw_comment(page, 1, 100, 300).fill("Moved soon")
    _wait_for_notes(page, [["Moved soon", ""]])
    if painted:
        page.evaluate("window.hideTab()")
    page.keyboard.press("Enter")
    page.wait_for_function("window.held.length === 1")
    page.evaluate("window.showTab()")
    moved = _move_comment(page, 1, 700, 450)
    page.evaluate("window.held.shift()()")
    # The frame taken after the move is encoded next.
    page.wait_for_function("window.held.length === 1")
    _wait_for_notes(page, [["Moved soon", ""]])
    _wait_for_saved(page, chunks=1)

    (comment,), images = _send_after_reload(
        page, feedback_app.app_module.received, "Send"
    )
    assert comment["text"] == comment["frame"]["text"] == "Moved soon"
    assert _painted(images["comment-1.webp"], *moved) == PAINTED


def test_reload_after_first_frame(feedback_app: AppHarness, capture_page: Page):
    """A comment made and moved before the shared tab's first frame gets one from it.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    _open_app(feedback_app, page)
    page.evaluate(HOLD_ENCODING)
    page.evaluate(HOLD_STREAM)
    page.evaluate("window.hideTab()")
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    _draw_comment(page, 1, 100, 300).fill("Early note")
    page.keyboard.press("Enter")
    moved = _move_comment(page, 1, 500, 450)
    _wait_for_notes(page, [["Early note", None]])
    page.evaluate("window.showTab()")
    _wait_for_notes(page, [["Early note", ""]])
    _wait_for_saved(page, chunks=1)

    (comment,), images = _send_after_reload(
        page, feedback_app.app_module.received, "Send"
    )
    assert comment["text"] == comment["frame"]["text"] == "Early note"
    assert _painted(images["comment-1.webp"], *moved) == PAINTED


def test_edit_earlier_version_before_first_frame(
    feedback_app: AppHarness, capture_page: Page
):
    """The first frame replaces an earlier version's frame of an edited note.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    _draw_comment(page, 1, 100, 300).fill("First thought")
    page.keyboard.press("Enter")
    _wait_for_notes(page, [["First thought", "First thought"]])
    _wait_for_saved(page, chunks=1)
    resume = page.get_by_role("button", name="Continue recording")
    page.once("dialog", lambda dialog: dialog.accept())
    page.reload()
    expect(resume).to_be_visible()
    # The paused recording writes nothing that would undo this.
    page.evaluate(AS_EARLIER_VERSION)
    page.reload()
    expect(resume).to_be_visible()

    page.evaluate(HOLD_ENCODING)
    page.evaluate(HOLD_STREAM)
    page.evaluate("window.hideTab()")
    resume.click()
    page.get_by_role("button", name="Edit comment 1").click()
    page.get_by_role("textbox", name="Comment 1").fill("Second thought")
    page.keyboard.press("Enter")
    _wait_for_notes(page, [["Second thought", "First thought"]])
    page.evaluate("window.showTab()")
    _wait_for_notes(page, [["Second thought", ""]])

    (comment,), images = _send_after_reload(
        page, feedback_app.app_module.received, "Send"
    )
    assert comment["text"] == comment["frame"]["text"] == "Second thought"
    assert _painted(images["comment-1.webp"], 100, 300) == PAINTED


def test_full_storage_keeps_notes(feedback_app: AppHarness, capture_page: Page):
    """A note is kept without its frame when the browser has no room for it.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    _open_app(feedback_app, page)
    page.evaluate(FULL_STORAGE)
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    _draw_comment(page, 1, 100, 300).fill("No room")
    _wait_for_notes(page, [["No room", None]])
    _wait_for_saved(page, chunks=1)

    (comment,), images = _send_after_reload(
        page, feedback_app.app_module.received, "Send"
    )
    assert (comment["text"], comment["frame"], images) == ("No room", None, {})


@pytest.mark.parametrize(
    ("action", "frames"),
    [
        # Without the page's picture, the frames are sent as they were kept...
        ("Send", ["First thought", None]),
        # ...or taken when the recording stops on the comments' page.
        ("Continue recording", ["Second thought", "Never captured"]),
    ],
)
def test_reload_with_earlier_version(
    feedback_app: AppHarness,
    capture_page: Page,
    action: str,
    frames: list[str | None],
):
    """A recording kept by an earlier version is still loaded and sent.

    Args:
        feedback_app: The running app.
        capture_page: A page that may record its tab.
        action: What the user does on the reloaded page.
        frames: The text of each comment's frame in what is sent.
    """
    page = capture_page
    assert feedback_app.app_module is not None
    _open_app(feedback_app, page)
    page.get_by_role("button", name="Feedback", exact=True).click()
    page.get_by_role("button", name="Add comment").click()
    _draw_comment(page, 1, 100, 300).fill("First thought")
    page.keyboard.press("Enter")
    _wait_for_notes(page, [["First thought", "First thought"]])
    _wait_for_saved(page, chunks=1)
    page.evaluate(HOLD_ENCODING)
    page.get_by_role("button", name="Edit comment 1").click()
    page.get_by_role("textbox", name="Comment 1").fill("Second thought")
    page.keyboard.press("Enter")
    _draw_comment(page, 2, 500, 300).fill("Never captured")
    page.keyboard.press("Enter")
    _wait_for_notes(page, [["Second thought", "First thought"], ["Never captured", ""]])
    page.once("dialog", lambda dialog: dialog.accept())
    page.reload()
    expect(page.get_by_role("button", name=action, exact=True)).to_be_visible()
    # The paused recording writes nothing that would undo this.
    page.evaluate(AS_EARLIER_VERSION)

    comments, images = _send_after_reload(
        page, feedback_app.app_module.received, action
    )
    assert [(c["text"], c["frame"] and c["frame"]["text"]) for c in comments] == [
        ("Second thought", frames[0]),
        ("Never captured", frames[1]),
    ]
    assert sorted(images) == [
        f"comment-{number}.webp"
        for number, frame in enumerate(frames, start=1)
        if frame is not None
    ]


def CustomFeedbackApp():
    from collections.abc import Sequence

    import reflex_feedback
    from reflex_feedback import recorder, ui

    import reflex as rx

    # What the handler received: the text of each comment.
    received: list[list[str]] = []

    class FeedbackState(rx.State):
        opened: int = 0

        @rx.event
        def count(self):
            self.opened += 1

        @rx.event(background=True)
        async def receive_feedback(
            self,
            metadata: reflex_feedback.FeedbackMetadata,
            artifacts: Sequence[reflex_feedback.FeedbackArtifact],
        ):
            received.append([comment.text for comment in metadata.comments])

    def note(comment):
        return recorder.comment_box(
            comment,
            ui.note_input(comment, aria_label=f"Note {comment.id}"),
            class_name="note-box",
        )

    def custom_ui():
        return rx.fragment(
            ui.comments(note),
            ui.drawing_surface(class_name="custom-draw"),
            ui.launcher(
                "Report a problem",
                background="rgb(1, 2, 3)",
                on_click=[recorder.start, FeedbackState.count],
            ),
            rx.cond(
                recorder.status == "recording",
                rx.hstack(
                    rx.text(recorder.comments.length(), id="count"),
                    rx.text(FeedbackState.opened, id="opened"),
                    rx.button("Mark", on_click=recorder.toggle_drawing, id="mark"),
                    rx.button("Pause or resume", on_click=recorder.toggle_pause),
                    rx.button("Cancel", on_click=recorder.discard),
                    rx.button("Submit", on_click=recorder.send),
                    position="fixed",
                    top="0",
                    right="0",
                ),
            ),
            rx.cond(recorder.status == "sent", rx.text("All done", id="done")),
        )

    def index():
        return rx.box(
            rx.text(FeedbackState.router.session.client_token, id="client-token"),
            rx.button("Record from the page", on_click=recorder.start, id="page-start"),
            rx.box(width="100%", height="500px"),
        )

    app = rx.App()
    app.add_page(index)

    # Set after rx.App(), which reloads the config from rxconfig.py.
    config = rx.config.get_config()
    config.plugins = [
        rx.plugins.RadixThemesPlugin(theme=rx.theme(accent_color="red")),
        reflex_feedback.FeedbackPlugin(
            on_feedback_received=FeedbackState.receive_feedback,
            microphone=False,
            ui=custom_ui,
        ),
    ]


@pytest.fixture(scope="module")
def custom_feedback_app(tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start the app with a feedback UI of its own.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture.

    Yields:
        The running app harness.
    """
    with AppHarnessProd.create(
        root=tmp_path_factory.mktemp("custom_feedback"), app_source=CustomFeedbackApp
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_custom_ui(custom_feedback_app: AppHarness, capture_page: Page):
    """An app's own UI replaces the default one, with the app's state and theme.

    Args:
        custom_feedback_app: The running app.
        capture_page: A page that may record its tab.
    """
    assert custom_feedback_app.app_module is not None
    received = custom_feedback_app.app_module.received
    page = capture_page
    _open_app(custom_feedback_app, page)

    launcher = page.get_by_role("button", name="Report a problem")
    expect(launcher).to_have_css("background-color", "rgb(1, 2, 3)")
    expect(launcher).to_have_css("position", "fixed")
    launcher.click()
    # The click both started the recording and reached the app's state.
    expect(page.locator("#opened")).to_have_text("1")
    expect(page.get_by_role("toolbar")).to_have_count(0)
    # The UI is in the app's theme, which gives the page's button its red.
    red = page.locator("#page-start").evaluate(
        "(button) => getComputedStyle(button).backgroundColor"
    )
    assert red == "rgb(229, 72, 77)"
    expect(page.locator("#mark")).to_have_css("background-color", red)

    def draw():
        page.get_by_role("button", name="Mark").click()
        page.mouse.move(300, 300)
        page.mouse.down()
        page.mouse.move(400, 350, steps=5)
        page.mouse.up()

    # Cancelling throws the recording away, and a button of the page starts another.
    draw()
    expect(page.locator("#count")).to_have_text("1")
    expect(page.locator(".custom-draw")).to_have_count(0)
    page.get_by_role("button", name="Cancel").click()
    expect(launcher).to_be_visible()
    expect(page.locator(".note-box")).to_have_count(0)
    page.locator("#page-start").click()
    expect(page.locator("#count")).to_have_text("0")

    draw()
    # The note takes the focus once its box is drawn.
    note = page.get_by_role("textbox", name="Note 1")
    expect(note).to_be_focused()
    page.keyboard.type("Too plain")
    pause = page.get_by_role("button", name="Pause or resume")
    pause.click()
    expect(note).not_to_be_editable()
    pause.click()
    expect(note).to_be_editable()
    assert page.locator(".note-box").bounding_box() == {
        "x": 300,
        "y": 300,
        "width": 100,
        "height": 50,
    }
    _wait_for_saved(page, chunks=1)
    page.get_by_role("button", name="Submit").click()
    expect(page.locator("#done")).to_have_text("All done", timeout=20_000)
    assert received == [["Too plain"]]
