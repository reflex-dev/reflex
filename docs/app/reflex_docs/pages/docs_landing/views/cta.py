"""Closing invitation of the documentation homepage."""

import reflex as rx

from reflex_docs.pages.docs import getting_started
from reflex_docs.pages.docs_landing.views.parts import artwork, line_icon

INSTALL_COMMAND = "pip install reflex"

_COPY_COMMAND = rx.vars.FunctionStringVar.create(
    """async (event) => {
        const button = event.currentTarget;
        const status = button.parentElement.querySelector('[role="status"]');
        const attempt = button.attempt = Symbol();
        clearTimeout(button.resetTimer);
        let copied = false;
        try {
            await navigator.clipboard.writeText(button.dataset.command);
            copied = true;
        } catch {}
        // A delayed permission response must not overwrite a newer copy.
        if (button.attempt !== attempt) return;
        button.dataset.copyState = copied ? 'copied' : 'failed';
        status.textContent = copied ? 'Copied' : 'Copy failed';
        button.resetTimer = setTimeout(() => {
            delete button.dataset.copyState;
            status.textContent = '';
        }, 2000);
    }"""
)


def install_command() -> rx.Component:
    """Render the install command as a button that copies it.

    Returns:
        A copy button that works without a server connection.
    """
    return rx.el.button(
        rx.el.span(INSTALL_COMMAND),
        line_icon("M9 9H20V20H9ZM15 9V4H4V15H9", 16, "dl-copy-icon"),
        line_icon("M5 12.5L10 17.5L19 7", 16, "dl-copied-icon"),
        line_icon(
            "M12 8V13M12 16.5V16.6M12 21A9 9 0 1 0 12 3A9 9 0 0 0 12 21Z",
            16,
            "dl-failed-icon",
        ),
        type="button",
        aria_label=f"Copy {INSTALL_COMMAND}",
        custom_attrs={
            "data-command": INSTALL_COMMAND,
            "data-docs-export": "true",
            "onClick": _COPY_COMMAND,
        },
        class_name="dl-action dl-action-primary dl-install",
    )


def docs_cta() -> rx.Component:
    """Render the install command and the way into the introduction.

    Returns:
        The closing section.
    """
    return rx.el.section(
        artwork("systems", "dl-cta-art dl-cta-systems"),
        artwork("reflex", "dl-cta-art dl-cta-reflex"),
        rx.el.h2("Build your first app", id="docs-cta-title"),
        rx.el.p(
            "Install Reflex, then follow the introduction to build a working counter app in Python.",
            class_name="dl-lead",
        ),
        rx.el.div(
            install_command(),
            rx.el.a(
                "Read the introduction",
                to=getting_started.introduction.path,
                class_name="dl-action dl-action-secondary",
            ),
            rx.el.span(role="status", class_name="sr-only"),
            class_name="dl-actions",
        ),
        aria_labelledby="docs-cta-title",
        class_name="docs-cta dl-section dl-divider",
    )
