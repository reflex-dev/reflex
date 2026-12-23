"""Coverage for posting integration requests and page feedback to Slack."""

import asyncio
from typing import cast

import pytest
import reflex as rx
from reflex.istate.data import ReflexURL, RouterData
from reflex_base.utils.format import format_event

from reflex_docs.templates.docpage import feedback_state
from reflex_docs.templates.docpage.feedback_state import (
    FeedbackState,
    PageFeedbackState,
    page_feedback,
)


def _mock_slack(monkeypatch, delivered: bool) -> list[tuple[str, str]]:
    """Replace the Slack post with a stub that reports a fixed outcome.

    Args:
        monkeypatch: The pytest monkeypatch fixture.
        delivered: Whether the stub reports the post as delivered.

    Returns:
        The posted ``(text, channel)`` pairs, in send order.
    """
    posts: list[tuple[str, str]] = []

    async def post_to_slack(text: str, channel: str) -> bool:
        posts.append((text, channel))
        return delivered

    monkeypatch.setattr(feedback_state, "post_to_slack", post_to_slack)
    monkeypatch.setattr(
        feedback_state, "SLACK_INTEGRATION_REQUEST_CHANNEL", "integration-requests"
    )
    monkeypatch.setattr(feedback_state, "SLACK_DOCS_FEEDBACK_CHANNEL", "docs-feedback")
    return posts


def _state() -> FeedbackState:
    """Create the integration request state.

    Returns:
        The state.
    """
    root = rx.State(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    return cast(FeedbackState, root.get_substate([FeedbackState.get_name()]))


@pytest.mark.parametrize(
    ("delivered", "toast_text"),
    [
        (True, "Thank you for your integration request!"),
        (False, "An error occurred while submitting your request"),
    ],
)
def test_integration_request_is_posted_to_slack(
    monkeypatch, delivered: bool, toast_text: str
) -> None:
    """Post the escaped request to its channel and report the outcome."""
    posts = _mock_slack(monkeypatch, delivered)

    toast = asyncio.run(
        FeedbackState.handle_integration_request.fn(
            _state(), {"request": "Please add <!here> Supabase"}
        )
    )

    assert posts == [
        (
            "Integration Request: Please add &lt;!here&gt; Supabase",
            "integration-requests",
        )
    ]
    assert toast_text in str(toast)


@pytest.mark.parametrize(
    "request_text",
    ["too short", " " * 10, "x" * 2001],
    ids=["too-short", "whitespace", "exceeds-length-limit"],
)
def test_integration_request_rejects_invalid_length(
    monkeypatch, request_text: str
) -> None:
    """Warn about requests outside the accepted length without sending them."""
    posts = _mock_slack(monkeypatch, delivered=True)

    toast = asyncio.run(
        FeedbackState.handle_integration_request.fn(_state(), {"request": request_text})
    )

    assert posts == []
    assert "Between 10 and 2000 characters" in str(toast)


def _assert_not_sent(toast: rx.event.EventSpec | None, page: str) -> None:
    """Check the toast for feedback that did not reach Slack.

    Args:
        toast: The event the handler returned.
        page: The page the reader answered for.
    """
    assert toast is not None
    assert format_event(toast) == format_event(
        rx.toast.error(
            f"Your feedback on {page} wasn't sent. Check your connection and try again.",
            close_button=True,
        )
    )


def _page_state() -> PageFeedbackState:
    """Create the page feedback state for a reader on one guide.

    Returns:
        The state.
    """
    root = rx.State(_reflex_internal_init=True)  # pyright: ignore[reportCallIssue]
    state = cast(PageFeedbackState, root.get_substate([PageFeedbackState.get_name()]))
    state.router = RouterData(url=ReflexURL("https://reflex.dev/docs/guide/"))
    return state


@pytest.mark.parametrize(("delivered", "step"), [(True, "thanks"), (False, "ask")])
def test_yes_is_sent_once(monkeypatch, delivered: bool, step: str) -> None:
    """Send a double-clicked yes once, and ask again if it could not be sent."""
    posts = _mock_slack(monkeypatch, delivered)
    state = _page_state()

    event = PageFeedbackState.answer.fn(state, True, "/docs/guide/")
    assert event is not None
    assert event.handler.fn is PageFeedbackState.post_answer.fn
    assert (state.page, state.step) == ("/docs/guide/", "thanks")
    assert PageFeedbackState.answer.fn(state, True, "/docs/guide/") is None
    assert len(state._pending) == 1

    toast = asyncio.run(PageFeedbackState.post_answer.fn(state))
    assert posts == [
        ("Page: https://reflex.dev/docs/guide/\nScore: 👍", "docs-feedback")
    ]
    assert state.step == step
    if delivered:
        assert toast is None
    else:
        _assert_not_sent(toast, "/docs/guide/")


@pytest.mark.parametrize(("delivered", "step"), [(True, "sent"), (False, "failed")])
def test_no_opens_a_form_that_reports_its_result(
    monkeypatch, delivered: bool, step: str
) -> None:
    """Post the escaped reason and comment, then show whether they were sent."""
    posts = _mock_slack(monkeypatch, delivered)
    state = _page_state()

    assert PageFeedbackState.answer.fn(state, False, "/docs/guide/") is None
    assert state.step == "form"
    event = PageFeedbackState.submit.fn(
        state, {"reason": "Out of date", "comment": " Old <!here> example "}
    )
    assert event is not None
    assert event.handler.fn is PageFeedbackState.post_answer.fn
    assert state.step == "sending"
    assert PageFeedbackState.submit.fn(state, {"reason": "Out of date"}) is None

    toast = asyncio.run(PageFeedbackState.post_answer.fn(state))
    if delivered:
        assert toast is None
    else:
        _assert_not_sent(toast, "/docs/guide/")
    assert posts == [
        (
            "Page: https://reflex.dev/docs/guide/\n"
            "Score: 👎\n"
            "Reason: Out of date\n"
            "Feedback: Old &lt;!here&gt; example",
            "docs-feedback",
        )
    ]
    assert state.step == step


def test_a_late_result_leaves_the_next_answer_alone(monkeypatch) -> None:
    """A failed post is reported by name and leaves the other page's step alone."""
    posts = []
    state = _page_state()

    async def answer_two_pages() -> None:
        released = asyncio.Event()

        async def post_to_slack(text: str, channel: str) -> bool:
            posts.append(text.partition("Score: ")[2].partition("\n")[0])
            await released.wait()
            return False

        monkeypatch.setattr(feedback_state, "post_to_slack", post_to_slack)
        PageFeedbackState.answer.fn(state, True, "/docs/guide/")
        first = asyncio.create_task(PageFeedbackState.post_answer.fn(state))
        await asyncio.sleep(0)
        PageFeedbackState.answer.fn(state, False, "/docs/other/")
        PageFeedbackState.submit.fn(state, {"reason": "Out of date"})
        released.set()
        _assert_not_sent(await first, "/docs/guide/")
        assert (state.page, state.step) == ("/docs/other/", "sending")
        await PageFeedbackState.post_answer.fn(state)

    asyncio.run(answer_two_pages())
    assert posts == ["👍", "👎"]
    assert state.step == "failed"


@pytest.mark.parametrize(
    "form_data",
    [
        {},
        {"comment": "  "},
        {"comment": "x" * 501},
        {"reason": "Not on the form", "comment": "Unclear."},
    ],
)
def test_page_feedback_needs_an_offered_reason_or_a_short_comment(
    form_data: dict,
) -> None:
    """Warn about an empty, oversized or altered form and keep it open."""
    state = _page_state()
    state.step = "form"

    toast = PageFeedbackState.submit.fn(state, form_data)

    assert "pick a reason or write a comment" in str(toast)
    assert state.step == "form"
    assert state._pending == []


def test_page_feedback_offers_named_native_controls() -> None:
    """Keep the reasons, comment, and answers usable without styling."""
    rendered = str(page_feedback(rx.el.a("Report an issue")))

    assert rendered.count('type:"radio"') == 4
    assert '"aria-label":"Tell us more (optional)"' in rendered
    assert '"aria-expanded"' in rendered
    assert 'role:"status"' in rendered
    assert 'role:"alert"' in rendered
    assert "Report an issue" in rendered
