"""Reader feedback: the integration request form and the page feedback row."""

from typing import Any, Literal

import reflex as rx
from reflex_site_shared.backend.slack import escape_slack_text, post_to_slack
from reflex_site_shared.constants import (
    SLACK_DOCS_FEEDBACK_CHANNEL,
    SLACK_INTEGRATION_REQUEST_CHANNEL,
)

_REASONS = (
    "Hard to follow",
    "Something is missing",
    "Broken example",
    "Out of date",
)
_MAX_COMMENT_LENGTH = 500

# The path the reader is on. The server has none, and "-" never equals a path.
_CURRENT_PATH = rx.Var(
    "(typeof window === 'undefined' ? '-' : window.location.pathname)", _var_type=str
)

FeedbackStep = Literal["ask", "form", "sending", "failed", "thanks", "sent"]


class FeedbackState(rx.State):
    """The state for the integration request form."""

    @rx.event(background=True)
    async def handle_integration_request(self, form_data: dict):
        """Post an integration request to the integration request Slack channel.

        Runs as a background task so the Slack request does not hold the state lock.

        Args:
            form_data: Submitted request fields.

        Returns:
            A toast telling the reader whether the request was sent.
        """
        request = form_data.get("request", "").strip()
        if not 10 <= len(request) <= 2000:
            return rx.toast.warning(
                "Please describe your integration request. Between 10 and 2000 characters.",
                close_button=True,
            )

        message = f"Integration Request: {escape_slack_text(request)}"
        if not await post_to_slack(message, SLACK_INTEGRATION_REQUEST_CHANNEL):
            return rx.toast.error(
                "An error occurred while submitting your request. If the issue "
                "persists, please file a GitHub issue or stop by our Discord.",
                close_button=True,
            )
        return rx.toast.success(
            "Thank you for your integration request!",
            close_button=True,
        )


class PageFeedbackState(rx.State):
    """Follow one reader's answer to "Was this page helpful?"."""

    # The path the current step belongs to; other pages still ask the question.
    page: str = ""
    step: FeedbackStep = "ask"
    # Backend-only, so a client cannot supply the text post_answer sends.
    # Each message has the number and page of the answer it belongs to.
    _pending: list[tuple[int, str, str]] = []
    _answer: int = 0

    @rx.event
    def answer(self, helpful: bool, page: str) -> rx.event.EventSpec | None:
        """Send a yes right away, or open the form after a no.

        A repeated click on a page whose answer is on its way is ignored.

        Args:
            helpful: Whether the reader found the page helpful.
            page: Path of the page the reader answered for.

        Returns:
            The background event that posts a yes, or None.
        """
        if self.page == page and self.step in {"sending", "sent", "thanks"}:
            return None
        self.page = page
        self._answer += 1
        if not helpful:
            self.step = "form"
            return None
        self.step = "thanks"
        self._pending.append((
            self._answer,
            page,
            f"Page: {escape_slack_text(self.router.url)}\nScore: \N{THUMBS UP SIGN}",
        ))
        return PageFeedbackState.post_answer()

    @rx.event
    def cancel(self) -> None:
        """Close the form and ask the question again."""
        if self.step != "sending":
            self.step = "ask"

    @rx.event
    def submit(self, form_data: dict[str, Any]) -> rx.event.EventSpec | None:
        """Validate the form, then post it.

        Args:
            form_data: The chosen reason and the comment, either of which may be missing.

        Returns:
            A validation warning, the background event that posts the feedback,
            or None while an earlier submission is still being posted.
        """
        if self.step == "sending":
            return None
        reason = (form_data.get("reason") or "").strip()
        comment = (form_data.get("comment") or "").strip()
        if (
            not (reason or comment)
            or (reason and reason not in _REASONS)
            or len(comment) > _MAX_COMMENT_LENGTH
        ):
            return rx.toast.warning(
                "Please pick a reason or write a comment of up to "
                f"{_MAX_COMMENT_LENGTH} characters.",
                close_button=True,
            )
        self.step = "sending"
        self._pending.append((
            self._answer,
            self.page,
            f"Page: {escape_slack_text(self.router.url)}\n"
            "Score: \N{THUMBS DOWN SIGN}\n"
            f"Reason: {escape_slack_text(reason) or 'none'}\n"
            f"Feedback: {escape_slack_text(comment) or 'none'}",
        ))
        return PageFeedbackState.post_answer()

    @rx.event(background=True)
    async def post_answer(self) -> rx.event.EventSpec | None:
        """Post the queued answer to the docs feedback Slack channel.

        Returns:
            A toast when the answer could not be sent, otherwise None. The
            reader may have left the page whose form shows the failure.
        """
        async with self:
            if not self._pending:
                return None
            answer, page, message = self._pending.pop(0)
        delivered = False
        try:
            delivered = await post_to_slack(message, SLACK_DOCS_FEEDBACK_CHANNEL)
        finally:
            async with self:
                # The reader may have answered again, such as on another page.
                if self._answer == answer:
                    if self.step == "sending":
                        self.step = "sent" if delivered else "failed"
                    elif self.step == "thanks" and not delivered:
                        self.step = "ask"
        if not delivered:
            return rx.toast.error(
                f"Your feedback on {page} wasn't sent. Check your connection "
                "and try again.",
                close_button=True,
            )
        return None


def _icon(path: str, class_name: str) -> rx.Component:
    """Draw one decorative feedback icon in the current text color.

    Args:
        path: SVG path data on a 24px grid.
        class_name: Class that colors or animates the icon.

    Returns:
        The icon.
    """
    return rx.el.svg(
        rx.el.path(d=path),
        view_box="0 0 24 24",
        fill="none",
        stroke="currentColor",
        stroke_linecap="round",
        stroke_linejoin="round",
        aria_hidden=True,
        class_name=class_name,
    )


def _thanks(message: str) -> rx.Component:
    """Confirm an answer in place of the question.

    Args:
        message: The confirmation text.

    Returns:
        A check mark and the message.
    """
    return rx.el.span(
        _icon("M5 12.5L10 17.5L19.5 7", "docs-feedback-check"),
        message,
        class_name="docs-feedback-thanks",
    )


def _question(step: rx.Var[str]) -> rx.Component:
    """Ask whether the page helped, with yes and no answers.

    Args:
        step: The feedback step of the current page.

    Returns:
        The question and its two buttons.
    """
    form_open = step != "ask"
    return rx.el.div(
        rx.el.span("Was this page helpful?", id="docs-feedback-question"),
        rx.el.div(
            rx.el.button(
                "Yes",
                type="button",
                on_click=PageFeedbackState.answer(True, _CURRENT_PATH),
            ),
            rx.el.button(
                "No",
                type="button",
                aria_expanded=form_open,
                on_click=PageFeedbackState.answer(False, _CURRENT_PATH),
            ),
            role="group",
            aria_labelledby="docs-feedback-question",
            class_name="docs-feedback-answers",
        ),
        class_name="docs-feedback-question",
    )


def _form(step: rx.Var[str]) -> rx.Component:
    """Ask what went wrong; a reason or a comment is enough to send it.

    Args:
        step: The feedback step of the current page.

    Returns:
        The reason choices, comment field, and form actions.
    """
    sending = step == "sending"
    failed = step == "failed"
    return rx.el.form(
        rx.el.fieldset(
            rx.el.legend("What went wrong?"),
            rx.el.div(
                *(
                    rx.el.label(
                        rx.el.input(type="radio", name="reason", value=reason),
                        reason,
                    )
                    for reason in _REASONS
                ),
                class_name="docs-feedback-reasons",
            ),
            rx.el.textarea(
                name="comment",
                aria_label="Tell us more (optional)",
                placeholder="Tell us more (optional)",
                max_length=_MAX_COMMENT_LENGTH,
            ),
        ),
        rx.cond(
            failed,
            rx.el.p(
                _icon(
                    "M12 8V13M12 16.5V16.6M12 21A9 9 0 1 0 12 3A9 9 0 0 0 12 21Z",
                    "docs-feedback-alert",
                ),
                "Your feedback wasn't sent. Check your connection and try again.",
                role="alert",
            ),
        ),
        rx.el.div(
            rx.el.button(
                rx.cond(
                    sending, _icon("M21 12A9 9 0 1 1 12 3", "docs-feedback-spinner")
                ),
                rx.match(
                    step,
                    ("sending", "Sending"),
                    ("failed", "Try again"),
                    "Send feedback",
                ),
                type="submit",
                aria_disabled=sending,
            ),
            rx.cond(
                ~sending,
                rx.el.button(
                    "Cancel", type="button", on_click=PageFeedbackState.cancel
                ),
            ),
            class_name="docs-feedback-actions",
        ),
        on_submit=PageFeedbackState.submit,
        custom_attrs={"data-sending": sending},
        class_name="docs-feedback-form",
    )


def page_feedback(*links: rx.Component) -> rx.Component:
    """Render the feedback row that closes an article.

    Yes is one click. No opens a short form below the row.

    Args:
        links: Page links shown at the end of the row, such as "Report an issue".

    Returns:
        The question or its confirmation, the form while it is open, and the links.
    """
    step = rx.cond(
        PageFeedbackState.page == _CURRENT_PATH, PageFeedbackState.step, "ask"
    )
    return rx.el.div(
        rx.el.div(
            rx.match(
                step,
                ("thanks", _thanks("Thanks for letting us know.")),
                ("sent", _thanks("Thanks, we got your feedback.")),
                _question(step),
            ),
            role="status",
        ),
        rx.cond(
            (step == "form") | (step == "sending") | (step == "failed"),
            _form(step),
        ),
        rx.el.div(*links, class_name="docs-feedback-links"),
        class_name="docs-feedback-row",
    )
