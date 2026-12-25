import reflex as rx
import reflex_components_internal as ui

from reflex_docs.templates.docpage.feedback_state import FeedbackState


def request_integration_dialog() -> rx.Component:
    """Let readers ask for a missing integration.

    Returns:
        A link-like button that opens the request form.
    """
    return ui.dialog(
        title="Request Integration",
        description="Let us know what integration you'd like to see added.",
        trigger=rx.el.button(
            "here",
            type="button",
            custom_attrs={"data-docs-export": "true"},
            class_name="cursor-pointer rounded-sm font-medium text-foreground underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        ),
        content=rx.el.form(
            ui.textarea(
                placeholder="Requested integration...",
                name="request",
                aria_label="Requested integration",
                auto_focus=True,
                required=True,
                max_length=2000,
                class_name="h-[6rem]",
            ),
            ui.button(
                "Submit",
                variant="primary",
                size="md",
            ),
            on_submit=[
                rx.run_script(
                    "document.dispatchEvent(new KeyboardEvent('keydown', {'key': 'Escape'}))"
                ),
                FeedbackState.handle_integration_request,
            ],
            class_name="flex flex-col gap-4 w-full",
            reset_on_submit=True,
        ),
    )
