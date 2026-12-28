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
        const button = card.querySelector('[data-prompt-copy]');
        // A delayed permission response must not overwrite a newer copy.
        const attempt = Symbol();
        status.attempt = attempt;
        clearTimeout(status.resetTimer);
        let tab;
        let copied = false;
        try {
            const write = navigator.clipboard.writeText(text.textContent);
            // Reserve a tab during the click, while popup permission is active.
            if (open) {
                tab = window.open('about:blank', '_blank');
                if (tab) tab.opener = null;
            }
            await write;
            if (status.attempt !== attempt) {
                tab?.close();
                return;
            }
            copied = true;
            if (tab) tab.location.replace(action.href);
            status.textContent = open && !tab ? 'Copied. Pop-up blocked.' : 'Copied';
        } catch {
            tab?.close();
            if (status.attempt !== attempt) return;
            tab = null;
            if (!copied) window.getSelection()?.selectAllChildren(text);
            status.textContent = copied ? 'Copied. Open Reflex manually.' : 'Copy manually';
        }
        if (open && !tab) {
            action.setAttribute('data-manual-open', '');
            action.querySelector('span').textContent = 'Open Reflex';
        }
        button.toggleAttribute('data-copied', copied);
        status.toggleAttribute('data-error', !copied || (open && !tab));
        status.resetTimer = setTimeout(() => {
            button.removeAttribute('data-copied');
            status.removeAttribute('data-error');
            status.textContent = '';
        }, 3000);
    }"""
)


def prompt(
    text: str, title: str = "Prompt", *, copy_only: bool = False
) -> rx.Component:
    """Show a prompt that readers can copy or take to a new tab in Reflex.

    Args:
        text: Plain text to display and copy, including intentional line breaks.
        title: The short label below the example.
        copy_only: Keep readers in their current thread, schedule, or test editor.

    Returns:
        A prompt card with browser-only clipboard actions.
    """
    return rx.el.figure(
        rx.el.div(
            text,
            custom_attrs={"data-prompt-text": ""},
        ),
        rx.el.figcaption(
            rx.el.span(title),
            rx.el.div(
                rx.el.button(
                    rx.icon("copy", size=14, aria_hidden=True),
                    rx.icon("check", size=14, aria_hidden=True),
                    rx.el.span("Copy"),
                    type="button",
                    aria_label="Copy prompt",
                    custom_attrs={"data-prompt-copy": ""},
                ),
                rx.el.span(
                    role="status",
                    custom_attrs={"data-prompt-status": ""},
                ),
                rx.fragment()
                if copy_only
                else rx.el.a(
                    rx.el.span("Copy & open Reflex"),
                    href=_THREADS_URL,
                    target="_blank",
                    rel="noopener noreferrer",
                    custom_attrs={"data-prompt-open": ""},
                ),
            ),
        ),
        custom_attrs={"data-docs-prompt": "", "onClick": _COPY_PROMPT},
    )
