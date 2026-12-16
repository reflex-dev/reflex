"""Copyable prompts for the static Platform guides."""

import reflex as rx

# A prompt in the builder URL can start a thread after sign-in. Keep it on the
# clipboard so the reader chooses a project, adds context, and sends it.
_THREADS_URL = "https://build.reflex.dev/builder"

# Handle clicks in the browser without a server connection. Read the current
# card's rendered text so example content never needs to be escaped into JS.
_COPY_PROMPT = rx.vars.FunctionStringVar.create(
    """async (event) => {
        const action = event.target.closest('[data-prompt-copy], [data-prompt-open]');
        if (!action) return;
        if (action.hasAttribute('data-manual-open')) return;
        event.preventDefault();
        const card = event.currentTarget;
        const text = card.querySelector('[data-prompt-text]');
        const status = card.querySelector('[data-prompt-status]');
        const open = action.hasAttribute('data-prompt-open');
        const label = card.querySelector('[data-copy-label]');
        clearTimeout(status.resetTimer);
        let tab;
        try {
            const write = navigator.clipboard.writeText(text.textContent);
            // Reserve the tab during the click, while popup permission is active.
            if (open) {
                tab = window.open('about:blank', '_blank');
                if (tab) tab.opener = null;
            }
            await write;
            status.textContent = open && !tab ? 'Copied. Pop-up blocked.' : 'Copied';
            if (tab) tab.location.replace(action.href);
        } catch {
            tab?.close();
            window.getSelection()?.selectAllChildren(text);
            status.textContent = 'Copy manually';
            if (open) {
                action.setAttribute('data-manual-open', '');
                action.querySelector('span').textContent = 'Open Reflex';
            }
        }
        label.textContent = status.textContent;
        status.resetTimer = setTimeout(() => {
            status.textContent = '';
            label.textContent = 'Copy';
        }, 2500);
    }"""
)

_ACTION = (
    "inline-flex h-8 cursor-pointer items-center justify-center gap-1.5 rounded-md "
    "px-2.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-offset-2 "
    "focus-visible:outline-ring"
)


def prompt(
    text: str, title: str = "Try this prompt", *, copy_only: bool = False
) -> rx.Component:
    """Show a prompt that readers can copy or take to a new tab in Reflex.

    Args:
        text: Plain text to display and copy, including intentional line breaks.
        title: The short label above the example.
        copy_only: Keep readers in their current thread, schedule, or test editor.

    Returns:
        A prompt card with browser-only clipboard actions.
    """
    return rx.el.figure(
        rx.el.figcaption(
            rx.el.span(
                rx.icon("message-square", size=15, aria_hidden=True),
                title,
                class_name="inline-flex items-center gap-2 text-sm font-medium",
            ),
            rx.el.div(
                rx.el.button(
                    rx.icon("copy", size=14, aria_hidden=True),
                    rx.el.span(
                        "Copy",
                        custom_attrs={"data-copy-label": ""},
                    ),
                    type="button",
                    aria_label="Copy prompt",
                    custom_attrs={"data-prompt-copy": ""},
                    class_name=_ACTION
                    + " min-w-20 text-muted-foreground hover:bg-muted hover:text-foreground",
                ),
                rx.el.span(
                    role="status",
                    class_name="sr-only",
                    custom_attrs={"data-prompt-status": ""},
                ),
                rx.fragment()
                if copy_only
                else rx.el.a(
                    rx.el.span("Copy & open Reflex"),
                    rx.icon("arrow-up-right", size=14, aria_hidden=True),
                    href=_THREADS_URL,
                    target="_blank",
                    rel="noopener noreferrer",
                    custom_attrs={"data-prompt-open": ""},
                    class_name=_ACTION
                    + " bg-foreground text-background no-underline hover:opacity-90",
                ),
                class_name="flex flex-wrap items-center gap-1",
            ),
            class_name="flex flex-wrap items-center justify-between gap-2",
        ),
        rx.el.div(
            text,
            custom_attrs={"data-prompt-text": ""},
            class_name="whitespace-pre-wrap text-[15px] leading-6 [overflow-wrap:anywhere]",
        ),
        custom_attrs={"data-docs-prompt": "", "onClick": _COPY_PROMPT},
        class_name="mb-5 flex min-w-0 flex-col gap-3 rounded-xl border border-border bg-card p-4 text-foreground",
    )
