"""Code block components for documentation pages."""

from reflex_components_code.shiki_code_block import code_block as shiki_code_block

import reflex as rx
import reflex_site_shared.styles.fonts as fonts
from reflex_site_shared import styles
from reflex_site_shared.components.docs_page_actions import copy_state_icon

EXPAND_THRESHOLD_LINES = 20
COLLAPSED_MAX_HEIGHT = "400px"
# Short names in Markdown, mapped to the names that the styles select.
_LANGUAGE_ALIASES = {"py": "python"}
DOCS_CODE_THEME = rx.color_mode_cond(
    light="github-light-high-contrast", dark="github-dark-high-contrast"
)

# Copy in the browser, so the result shows without a server connection. Shiki's
# "[!code ...]" comments style the sample and are not part of the code.
_COPY_CODE = rx.vars.FunctionStringVar.create(
    r"""(async (code, event) => {
        const button = event.currentTarget;
        const status = button.nextElementSibling;
        const attempt = button.attempt = Symbol();
        clearTimeout(button.resetTimer);
        let copied = true;
        try {
            await navigator.clipboard.writeText(code.replace(/(?:\/\/+|#+|--|\/\*|<!--) *\[!code.*?\](?: *(?:\*\/|-->))?/g, ''));
        } catch {
            copied = false;
        }
        // A delayed permission response must not overwrite a newer copy.
        if (button.attempt !== attempt) return;
        button.dataset.copyState = copied ? 'copied' : 'failed';
        status.textContent = copied ? 'Copied' : 'The code could not be copied. Try again.';
        button.resetTimer = setTimeout(() => {
            delete button.dataset.copyState;
            status.textContent = '';
        }, 2000);
    })"""
)


def code_copy_button(code: str | rx.Var[str]) -> rx.Component:
    """Render the copy button of a code sample, which reports its own result.

    The label is drawn by the ``docs-code-copy`` style, which follows the
    ``data-copy-state`` attribute set while a result is shown.

    Args:
        code: The code to copy.

    Returns:
        The button, followed by a status for assistive technology.
    """
    return rx.fragment(
        rx.el.button(
            copy_state_icon(14),
            type="button",
            aria_label="Copy code",
            custom_attrs={"onClick": _COPY_CODE.partial(code)},
            class_name="docs-code-copy group/copy absolute top-1 right-1 cursor-pointer",
        ),
        rx.el.span(role="status", class_name="sr-only"),
    )


@rx.memo
def _plain_code_block(code: rx.Var[str], language: rx.Var[str]) -> rx.Component:
    """Shared plain code block implementation.

    Returns:
        The component.
    """
    return rx.box(
        shiki_code_block(
            code,
            language=language,
            theme=DOCS_CODE_THEME,
            class_name="code-block",
            can_copy=True,
            copy_button=code_copy_button(code),
        ),
        class_name="relative mb-4",
        custom_attrs={"data-language": language},
    )


def code_block(code: str, language: str, *, fold: bool = True):
    """Code block. Shows an Expand/Collapse toggle when longer than the threshold.

    Args:
        code: The code to display.
        language: The syntax highlighting language.
        fold: Whether a long sample starts collapsed.

    Returns:
        The component.
    """
    if isinstance(language, str):
        language = _LANGUAGE_ALIASES.get(language, language)
    # During import-graph introspection ``code`` may be a Var, not a Python str.
    # Skip the line-count check in that case and render the plain block.
    if not fold or not isinstance(code, str):
        return _plain_code_block(code=code, language=language)
    if code.count("\n") + 1 > EXPAND_THRESHOLD_LINES:
        return rx.el.div(
            _plain_code_block(code=code, language=language),
            rx.el.details(
                rx.el.summary(
                    rx.el.span(
                        "Expand",
                        rx.icon(
                            "chevron-down",
                            size=14,
                            class_name="inline-block align-[-2px] ml-1",
                        ),
                        class_name="group-open/details:hidden",
                    ),
                    rx.el.span(
                        "Collapse",
                        rx.icon(
                            "chevron-up",
                            size=14,
                            class_name="inline-block align-[-2px] ml-1",
                        ),
                        class_name="hidden group-open/details:inline",
                    ),
                    class_name=(
                        "list-none cursor-pointer text-center text-sm font-medium "
                        "text-[var(--muted-foreground)] hover:text-[var(--foreground)] "
                        "pt-12 pb-3 rounded-b-xl "
                        "bg-gradient-to-t from-[var(--muted)] from-55% to-transparent "
                        "group-open/details:pt-3 group-open/details:bg-none "
                        "[&::-webkit-details-marker]:hidden [&::marker]:hidden"
                    ),
                ),
                class_name="group/details absolute bottom-0 left-0 right-0",
            ),
            class_name=(
                "docs-code-fold relative max-h-[400px] overflow-hidden mt-4 mb-4 rounded-xl "
                "border border-[var(--border-subtle)] bg-[var(--muted)] "
                "[&_.code-block]:!border-0 "
                "has-[details[open]]:max-h-none"
            ),
        )
    return _plain_code_block(code=code, language=language)


@rx.memo
def code_block_dark(code: rx.Var[str], language: rx.Var[str]) -> rx.Component:
    """Code block dark.

    Returns:
        The component.
    """
    return rx.box(
        shiki_code_block(
            code,
            language=language,
            theme=DOCS_CODE_THEME,
            class_name="code-block",
            can_copy=True,
            copy_button=code_copy_button(code),
        ),
        class_name="relative mb-4",
    )


def code_block_markdown(*children, **props):
    """Code block markdown.

    Returns:
        The component.
    """
    language = props.get("language", "plain")
    return code_block(code=children[0], language=language)


def code_block_markdown_dark(*children, **props):
    """Code block markdown dark.

    Returns:
        The component.
    """
    language = props.get("language", "plain")
    return code_block_dark(code=children[0], language=language)


def doccmdoutput(
    command: str,
    output: str,
) -> rx.Component:
    """Create a documentation code snippet.

    Args:
        command: The command to display.
        output: The output of the command.

    Returns:
        The styled command and its example output.
    """
    return rx.vstack(
        shiki_code_block(
            command,
            class_name="code-block",
            can_copy=True,
            copy_button=code_copy_button(command),
            border_radius=styles.DOC_BORDER_RADIUS,
            background="transparent",
            theme=DOCS_CODE_THEME,
            language="bash",
            code_tag_props={
                "style": {
                    "fontFamily": "inherit",
                }
            },
            style=fonts.code,
            font_family="var(--font-jetbrains)",
            width="100%",
        ),
        shiki_code_block(
            output,
            can_copy=False,
            border_radius="12px",
            background="transparent",
            theme=DOCS_CODE_THEME,
            language="log",
            code_tag_props={
                "style": {
                    "fontFamily": "inherit",
                }
            },
            style=fonts.code,
            font_family="var(--font-jetbrains)",
            width="100%",
        ),
        padding_y="1em",
    )
