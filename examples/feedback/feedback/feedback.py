"""Example app for the feedback plugin: a page to leave feedback on and a page to review it."""

import asyncio
from collections.abc import Mapping, Sequence

import reflex as rx

from . import store


class DemoState(rx.State):
    """Something on the page worth recording."""

    count: int = 0

    @rx.event
    def increment(self):
        """Count a click."""
        self.count += 1


class ReviewState(rx.State):
    """The stored submissions."""

    submissions: rx.Field[list[store.Submission]] = rx.field(default_factory=list)

    @rx.event
    def load(self):
        """Read the submissions from disk."""
        self.submissions = store.list_submissions()


async def receive_feedback(
    metadata: rx.plugins.feedback.FeedbackMetadata,
    artifacts: Sequence[rx.plugins.feedback.FeedbackArtifact],
    cookies: Mapping[str, str],
    *,
    state: rx.State,
) -> None:
    """Store a submission, and list it on the sender's review page.

    The plugin calls this, named in ``rxconfig.py``, with each submission.

    Args:
        metadata: The submission.
        artifacts: The video and the comments' frames.
        cookies: The upload request's cookies, unused: the example has no sign-in.
        state: The state of the tab that sent it, read-only until entered.
    """
    submission = await asyncio.to_thread(store.save, metadata, artifacts)
    review = await state.get_state(ReviewState)
    async with state:
        review.submissions = [submission, *review.submissions]


def navbar() -> rx.Component:
    """Links between the pages.

    Returns:
        The navbar.
    """
    return rx.hstack(
        rx.heading("Feedback example", size="5"),
        rx.spacer(),
        rx.link("Demo", href="/"),
        rx.link(
            "Submissions",
            rx.cond(
                ReviewState.submissions,
                rx.badge(ReviewState.submissions.length(), margin_left="0.5em"),
            ),
            href="/submissions",
        ),
        align="center",
        spacing="4",
        padding="1em 2em",
        border_bottom="1px solid var(--gray-a5)",
        position="sticky",
        top="0",
        background="var(--color-background)",
        z_index="10",
        width="100%",
    )


def layout(*children: rx.Component) -> rx.Component:
    """Wrap a page's content.

    Args:
        *children: The content.

    Returns:
        The page.
    """
    return rx.box(
        navbar(),
        rx.container(rx.vstack(*children, spacing="6", padding_y="2em")),
    )


def feature_card(index: int) -> rx.Component:
    """A placeholder card to comment on.

    Args:
        index: The card's number.

    Returns:
        The card.
    """
    return rx.card(
        rx.heading(f"Feature {index}", size="3"),
        rx.text(
            "Draw a box around anything that looks off and tell us about it. "
            "Boxes stay attached to the content as you scroll."
        ),
    )


def index() -> rx.Component:
    """The page to leave feedback on.

    Returns:
        The page.
    """
    return layout(
        rx.heading("Try it", size="7"),
        rx.text(
            'Press "Feedback" in the corner, choose this tab, and allow the '
            'microphone if you want to narrate. Use "Add comment" to draw a box '
            'over part of the page and describe it, then press "Stop" to submit. '
            "The recording keeps going as you move between pages."
        ),
        rx.button(f"Clicked {DemoState.count} times", on_click=DemoState.increment),
        rx.grid(
            *(feature_card(i) for i in range(1, 13)),
            columns="3",
            spacing="4",
            width="100%",
        ),
    )


def submission_card(submission: rx.vars.ObjectVar[store.Submission]) -> rx.Component:
    """A received submission with its video and comments.

    Args:
        submission: The submission.

    Returns:
        The card.
    """
    return rx.card(
        rx.vstack(
            rx.hstack(
                rx.text(submission.received_at, weight="bold"),
                rx.badge(submission.duration),
                rx.cond(
                    submission.microphone, rx.badge("narrated", color_scheme="green")
                ),
                rx.text(submission.page_url, color_scheme="gray", size="2"),
                align="center",
                wrap="wrap",
            ),
            rx.cond(
                submission.video_path,
                rx.video(
                    src=rx.get_upload_url(submission.video_path),
                    controls=True,
                    width="100%",
                    height="auto",
                ),
                rx.callout("The video has not been uploaded.", color_scheme="amber"),
            ),
            rx.foreach(
                submission.comments,
                lambda comment: rx.hstack(
                    rx.badge(comment.number, color_scheme="orange"),
                    rx.badge(
                        rx.cond(comment.frame_time, comment.frame_time, comment.time),
                        variant="outline",
                    ),
                    rx.vstack(
                        rx.text(comment.text),
                        rx.code(comment.selector, size="1"),
                        spacing="1",
                        flex="1",
                    ),
                    rx.cond(
                        comment.frame_path,
                        rx.link(
                            rx.image(
                                src=rx.get_upload_url(comment.frame_path),
                                alt="The page when the comment was written",
                                width="240px",
                                border="1px solid var(--gray-a6)",
                                border_radius="4px",
                            ),
                            href=rx.get_upload_url(comment.frame_path),
                            is_external=True,
                        ),
                    ),
                    align="start",
                    width="100%",
                ),
            ),
            width="100%",
        ),
        width="100%",
    )


def submissions() -> rx.Component:
    """The page to review feedback on.

    Returns:
        The page.
    """
    return layout(
        rx.heading("Submissions", size="7"),
        rx.cond(
            ReviewState.submissions,
            rx.foreach(ReviewState.submissions, submission_card),
            rx.text("No feedback yet."),
        ),
    )


app = rx.App()
app.add_page(index, title="Feedback example")
app.add_page(submissions, title="Feedback submissions", on_load=ReviewState.load)
