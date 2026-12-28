"""Actions for copying documentation pages and opening them in LLM tools."""

from __future__ import annotations

import json
from urllib.parse import quote

import reflex_components_internal as ui

import reflex as rx
from reflex.event import EventType

_ICON_PATHS = {
    "copy": "M9 9H20V20H9ZM15 9V4H4V15H9",
    "check": "M5 12.5L10 17.5L19.5 7",
    "alert": "M12 8V13M12 16.5V16.6M12 21A9 9 0 1 0 12 3A9 9 0 0 0 12 21Z",
    "chevron": "M6 9L12 15L18 9",
    "build": "M11 4L13 11L20 13L13 15L11 22L9 15L2 13L9 11ZM19 2V7M16.5 4.5H21.5",
    "file": "M6 3H14L19 8V21H6ZM14 3V8H19M9 13H16M9 17H14",
    "chatgpt": "M4 4H20V17H13L8 21V17H4ZM10 8L8 10.5L10 13M14 8L16 10.5L14 13",
    "claude": "M4 4H20V17H13L8 21V17H4ZM8.5 10.5H15.5",
    "external": "M7 17L17 7M8 7H17V16",
}


def _prefill_url(base_url: str, markdown_url: str, action: str) -> str:
    """Build a destination URL with a prompt about one Markdown page.

    Args:
        base_url: LLM or builder URL ending with its prompt query parameter.
        markdown_url: Absolute public URL for the current page's Markdown.
        action: Instruction appended after the page URL.

    Returns:
        URL with the encoded prompt appended.
    """
    prompt = f"Read from {markdown_url} {action}"
    return f"{base_url}{quote(prompt)}"


def _icon(name: str, size: int, class_name: str = "") -> rx.Component:
    """Draw one page-action icon in the current text color.

    Args:
        name: Key of the icon's path in ``_ICON_PATHS``.
        size: Width and height in pixels.
        class_name: Additional classes for the icon.

    Returns:
        A decorative line icon.
    """
    return rx.el.svg(
        rx.el.path(d=_ICON_PATHS[name]),
        width=size,
        height=size,
        view_box="0 0 24 24",
        fill="none",
        stroke="currentColor",
        stroke_width="1.6",
        stroke_linecap="round",
        stroke_linejoin="round",
        aria_hidden=True,
        class_name=ui.cn("shrink-0", class_name),
    )


def copy_state_icon(size: int) -> rx.Component:
    """Show the copy, check, or alert icon matching the copy result.

    The states follow the ``data-copy-state`` attribute that the copy script
    sets on the enclosing ``group/copy`` button.

    Args:
        size: Width and height in pixels.

    Returns:
        The three icons, of which one is visible at a time.
    """
    return rx.fragment(
        _icon("copy", size, "group-data-[copy-state]/copy:hidden"),
        _icon(
            "check",
            size,
            "docs-copy-check hidden text-success-11 group-data-[copy-state=copied]/copy:block",
        ),
        _icon(
            "alert",
            size,
            "docs-copy-alert hidden text-destructive-11 group-data-[copy-state=failed]/copy:block",
        ),
    )


def _copy_text(idle: str, copied: str, failed: str) -> rx.Component:
    """Show the text matching the copy result.

    Args:
        idle: Text before copying.
        copied: Text after a successful copy.
        failed: Text after a failed copy.

    Returns:
        The three texts, of which one is visible at a time.
    """
    return rx.fragment(
        rx.el.span(idle, class_name="group-data-[copy-state]/copy:hidden"),
        rx.el.span(
            copied, class_name="hidden group-data-[copy-state=copied]/copy:inline"
        ),
        rx.el.span(
            failed, class_name="hidden group-data-[copy-state=failed]/copy:inline"
        ),
    )


def _menu_item(
    icon: rx.Component,
    title: str | rx.Component,
    description: str | rx.Component,
    copy_action: EventType[()] | None = None,
    href: str | None = None,
) -> rx.Component:
    """Render one action-menu row.

    Args:
        icon: Icon displayed beside the action text.
        title: Visible action title.
        description: Supporting action description.
        copy_action: Click event of the copy row; link rows omit it.
        href: Optional external destination for link actions.

    Returns:
        A button or external link row.
    """
    row = rx.el.div(
        rx.el.span(
            icon,
            class_name="mt-0.5 inline-flex size-4 shrink-0 items-center justify-center text-muted-foreground",
        ),
        rx.el.div(
            rx.el.div(
                rx.el.span(
                    title, class_name="text-sm font-medium leading-5 text-foreground"
                ),
                _icon("external", 13, "text-subtle-foreground")
                if href
                else rx.fragment(),
                class_name="flex items-center justify-between gap-3",
            ),
            rx.el.span(
                description, class_name="text-xs leading-5 text-muted-foreground"
            ),
            class_name="flex min-w-0 flex-1 flex-col items-stretch",
        ),
        class_name="flex w-full items-start gap-2.5",
    )
    action_class = (
        "block w-full cursor-pointer rounded-md px-2.5 py-2 text-left no-underline "
        "transition-colors hover:bg-accent focus-visible:bg-accent "
        "focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
    )
    if href:
        return rx.el.a(
            row,
            href=href,
            target="_blank",
            rel="noopener noreferrer",
            class_name=action_class,
        )
    return rx.el.button(
        row,
        type="button",
        on_click=copy_action,
        custom_attrs={"data-copy-target": ""},
        class_name=ui.cn("group/copy", action_class),
    )


def _reflex_build_menu_item(markdown_url: str) -> rx.Component:
    """Render the Reflex Build action using the shared menu treatment.

    Args:
        markdown_url: Absolute public URL for the current page's Markdown.

    Returns:
        The external Reflex Build action row.
    """
    return _menu_item(
        icon=_icon("build", 17),
        title="Build this with AI",
        description="Open in Reflex Build",
        href=_prefill_url(
            "https://build.reflex.dev/?prompt=",
            markdown_url,
            "and help me build an app based on it.",
        ),
    )


def _copy_action(copy_url: str | None):
    """Build the browser event that copies the current page as Markdown.

    Args:
        copy_url: Explicit local Markdown URL, or ``None`` to derive it from
            the browser path using the official docs' ``/low`` convention.

    Returns:
        Reflex client-side script event.
    """
    copy_url_expression = (
        json.dumps(copy_url)
        if copy_url is not None
        else """cleanPath.endsWith('/low')
    ? cleanPath.replace(/\\/low$/, '-ll.md')
    : cleanPath + '.md'"""
    )
    return rx.run_script(
        f"""
((function() {{
  const cleanPath = window.location.pathname.replace(/\\/$/, '');
  const mdUrl = {copy_url_expression};
  const attempt = Symbol();
  window.__docsCopyAttempt = attempt;
  const show = (state, message) => {{
    // A newer copy has its own result.
    if (window.__docsCopyAttempt !== attempt) return;
    const targets = document.querySelectorAll('[data-copy-target]');
    const status = document.querySelector('[data-copy-status]');
    clearTimeout(window.__docsCopyTimer);
    targets.forEach((target) => {{ target.dataset.copyState = state; }});
    if (status) status.textContent = message;
    window.__docsCopyTimer = setTimeout(() => {{
      targets.forEach((target) => {{ delete target.dataset.copyState; }});
      if (status) status.textContent = '';
    }}, 2000);
  }};
  const succeed = () => show('copied', 'Page copied');
  const fail = (error) => {{
    console.error('Copy page failed:', error);
    show('failed', 'The page could not be copied. Try again.');
  }};
  if (navigator.clipboard && typeof ClipboardItem !== 'undefined' && navigator.clipboard.write) {{
    const blobPromise = fetch(mdUrl).then((response) => {{
      if (!response.ok) throw new Error(response.status);
      const contentType = response.headers.get('content-type') || '';
      if (!contentType.includes('markdown') && !contentType.includes('text/plain')) {{
        throw new Error('not-markdown');
      }}
      return response.text().then((text) => new Blob([text], {{ type: 'text/plain' }}));
    }});
    navigator.clipboard
      .write([new ClipboardItem({{ 'text/plain': blobPromise }})])
      .then(succeed, fail);
    return;
  }}
  fetch(mdUrl)
    .then((response) => {{
      if (!response.ok) return Promise.reject(response.status);
      const contentType = response.headers.get('content-type') || '';
      if (!contentType.includes('markdown') && !contentType.includes('text/plain')) {{
        return Promise.reject('not-markdown');
      }}
      return response.text();
    }})
    .then((text) => {{
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        return navigator.clipboard.writeText(text);
      }}
      const textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.style.position = 'fixed';
      textarea.style.opacity = '0';
      document.body.appendChild(textarea);
      textarea.select();
      let copied = false;
      try {{
        copied = document.execCommand('copy');
      }} finally {{
        document.body.removeChild(textarea);
      }}
      if (!copied) throw new Error('copy-rejected');
    }})
    .then(succeed, fail);
}})())
        """
    )


def docs_page_actions(
    markdown_url: str,
    llms_full_txt_url: str,
    *,
    llms_label: str = "llms-full.txt",
    copy_url: str | None = None,
) -> rx.Component:
    """Render copy and LLM actions for one documentation page.

    Args:
        markdown_url: Absolute public URL for the current page's Markdown.
        llms_full_txt_url: URL of the site's combined agent-readable docs.
        llms_label: Visible label for the linked agent-readable docs file.
        copy_url: Optional local Markdown URL fetched by the copy action. When
            omitted, the URL is derived from the current browser path.

    Returns:
        The official split copy button and actions popover.
    """
    copy_action = _copy_action(copy_url)
    return rx.el.div(
        rx.el.button(
            copy_state_icon(15),
            rx.el.span(
                _copy_text("Copy page", "Copied", "Try again"),
                class_name="docs-page-actions-label hidden",
            ),
            type="button",
            aria_label="Copy page as Markdown",
            on_click=copy_action,
            custom_attrs={"data-copy-target": ""},
            class_name=(
                "group/copy flex items-center justify-center px-2.5 h-8 "
                "border border-border border-r-0 rounded-l-md text-muted-foreground "
                "hover:text-foreground hover:bg-accent active:scale-[0.96] "
                "transition-[color,background-color,scale] cursor-pointer"
            ),
        ),
        rx.el.span(
            role="status", custom_attrs={"data-copy-status": ""}, class_name="sr-only"
        ),
        ui.popover.root(
            ui.popover.trigger(
                render_=rx.el.button(
                    _icon("chevron", 14),
                    type="button",
                    aria_label="Copy page options",
                    class_name=(
                        "flex items-center justify-center px-1.5 h-8 "
                        "border border-border rounded-r-md text-muted-foreground "
                        "hover:text-foreground hover:bg-accent active:scale-[0.96] "
                        "transition-[color,background-color,scale] cursor-pointer"
                    ),
                )
            ),
            ui.popover.portal(
                ui.popover.positioner(
                    ui.popover.popup(
                        rx.el.div(
                            _reflex_build_menu_item(markdown_url),
                            rx.el.div(class_name="mx-2.5 my-1 h-px bg-border-subtle"),
                            _menu_item(
                                icon=copy_state_icon(17),
                                title=_copy_text("Copy page", "Copied", "Try again"),
                                description=_copy_text(
                                    "Copy page as Markdown for LLMs",
                                    "Ready to paste into your assistant",
                                    "The page could not be copied",
                                ),
                                copy_action=copy_action,
                            ),
                            _menu_item(
                                icon=_icon("file", 17),
                                title=llms_label,
                                description="View all docs as Markdown for LLMs",
                                href=llms_full_txt_url,
                            ),
                            rx.el.div(class_name="mx-2.5 my-1 h-px bg-border-subtle"),
                            _menu_item(
                                icon=_icon("chatgpt", 17),
                                title="Open in ChatGPT",
                                description="Ask ChatGPT about this page",
                                href=_prefill_url(
                                    "https://chatgpt.com/?hints=search&q=",
                                    markdown_url,
                                    "so I can ask questions about its contents",
                                ),
                            ),
                            _menu_item(
                                icon=_icon("claude", 17),
                                title="Open in Claude",
                                description="Ask Claude about this page",
                                href=_prefill_url(
                                    "https://claude.ai/new?q=",
                                    markdown_url,
                                    "so I can ask questions about its contents",
                                ),
                            ),
                            class_name="flex w-full flex-col",
                        ),
                        class_name=(
                            "docs-page-actions-menu w-[304px] max-w-[calc(100vw-2rem)] "
                            "gap-0 rounded-lg border border-border bg-background p-1.5 "
                            "shadow-[0_8px_24px_rgb(0_0_0/0.08)]"
                        ),
                    ),
                    align="end",
                    align_offset=0,
                    side_offset=8,
                )
            ),
        ),
        class_name="docs-page-actions hidden lg:flex flex-row items-center shrink-0",
    )


__all__ = ["docs_page_actions"]
