"""Decorative product previews drawn in HTML so they follow the page theme."""

import reflex as rx

from reflex_docs.pages.docs_landing.views.parts import artwork, line_icon

CodePart = str | tuple[str, str | rx.Component]


def _swap(before: str, after: str) -> rx.Component:
    """Stack two values so a hovered card can slide from one to the other.

    Args:
        before: The value shown at rest.
        after: The value shown while the card is hovered.

    Returns:
        Both values in one place, as wide as the longer one.
    """
    return rx.el.span(rx.el.span(before), rx.el.span(after), class_name="dl-swap")


def _token(kind: str, content: str | rx.Component) -> rx.Component:
    """Render one highlighted piece of sample code.

    Args:
        kind: Token kind, which sets its color.
        content: The code.

    Returns:
        An inline element.
    """
    return rx.el.span(content, class_name=f"dl-code-{kind}")


def _code(*parts: CodePart, class_name: str = "") -> rx.Component:
    """Render sample code with highlighted tokens.

    Args:
        parts: Plain text, or a token kind paired with its text.
        class_name: Additional classes.

    Returns:
        A preformatted sample.
    """
    return rx.el.pre(
        *[part if isinstance(part, str) else _token(*part) for part in parts],
        class_name=f"dl-code {class_name}".strip(),
    )


def _bar(*children: rx.Component | str, class_name: str = "") -> rx.Component:
    """Render the title bar of a preview window.

    Args:
        children: Title bar content.
        class_name: Additional classes.

    Returns:
        A ruled row.
    """
    return rx.el.div(*children, class_name=f"dl-bar {class_name}".strip())


def dashboard_mock() -> rx.Component:
    """Draw a dashboard built from a question, and the prompt that schedules it.

    Returns:
        A decorative preview.
    """
    return rx.el.div(
        rx.el.div(
            _bar(
                rx.el.strong("Late deliveries"),
                rx.el.span("Every Monday", rx.el.i(), class_name="dl-schedule"),
            ),
            rx.el.div(
                *[
                    rx.el.div(rx.el.i(style={"height": f"{height}%"}), name)
                    for name, height in (
                        ("Alder", 86),
                        ("Birch", 34),
                        ("Cedar", 58),
                        ("Elm", 24),
                        ("Maple", 46),
                        ("Oak", 66),
                    )
                ],
                class_name="dl-chart",
            ),
            class_name="dl-board",
        ),
        rx.el.div(
            _swap("Which suppliers deliver late?", "Send this every Monday"),
            rx.el.span(line_icon("M12 19V5M6 11L12 5L18 11", 16), class_name="dl-send"),
            class_name="dl-ask",
        ),
        aria_hidden=True,
        data_markdown_ignore="",
        class_name="dl-dashboard",
    )


def counter_mock() -> rx.Component:
    """Draw the counter app's source beside the running app.

    Returns:
        A decorative preview.
    """
    index: tuple[CodePart, ...] = (
        ("keyword", "def"),
        " index():\n    ",
        ("keyword", "return"),
        " rx.button(\n        State.count,\n        on_click=State.increment)",
    )
    return rx.el.div(
        rx.el.div(
            _bar("counter.py"),
            _code(
                ("keyword", "import"),
                " reflex ",
                ("keyword", "as"),
                " rx\n\n",
                ("keyword", "class"),
                " State(rx.State):\n    count: int = ",
                ("number", "0"),
                "\n\n    ",
                ("type", "@rx.event"),
                "\n    ",
                ("keyword", "def"),
                " increment(self):\n        ",
                ("run", rx.fragment("self.count += ", _token("number", "1"))),
                "\n\n",
                *index,
                class_name="dl-roomy",
            ),
            _code(*index, class_name="dl-compact"),
            class_name="dl-counter-code",
        ),
        rx.el.div(
            _bar("localhost:3000"),
            rx.el.div(rx.el.span(_swap("3", "4")), class_name="dl-counter-body"),
            class_name="dl-counter-app",
        ),
        aria_hidden=True,
        data_markdown_ignore="",
        class_name="dl-counter",
    )


def examples_mock() -> rx.Component:
    """Draw a list of example apps.

    Returns:
        A decorative preview.
    """
    return rx.el.div(
        _bar(rx.el.strong("Examples"), "Written in Python"),
        rx.el.div(
            *[
                rx.el.div(
                    artwork(art, "dl-thumb"),
                    rx.el.div(rx.el.strong(name), rx.el.span(note)),
                    class_name="dl-example",
                )
                for art, name, note in (
                    ("charts", "Charts", "Track numbers that change"),
                    ("chat", "AI chat", "Get answers from a model"),
                    ("tools", "Internal tools", "Forms, tables and approvals"),
                )
            ],
            class_name="dl-example-list",
        ),
        aria_hidden=True,
        data_markdown_ignore="",
        class_name="dl-window dl-examples",
    )


def project_mock() -> rx.Component:
    """Draw a new project, its terminal, and the running app.

    Returns:
        A decorative preview.
    """
    return rx.fragment(
        rx.el.div(
            _bar(
                "my_app",
                rx.el.span("/", class_name="dl-roomy"),
                rx.el.strong("my_app.py", class_name="dl-roomy"),
                rx.el.span("Running", class_name="dl-running"),
            ),
            rx.el.div(
                rx.el.div(
                    *[
                        rx.el.span(name)
                        for name in (
                            "assets",
                            "my_app",
                            "my_app.py",
                            "rxconfig.py",
                            "requirements.txt",
                        )
                    ],
                    class_name="dl-files",
                ),
                _code(
                    ("keyword", "import"),
                    " reflex ",
                    ("keyword", "as"),
                    " rx\n\n",
                    ("keyword", "def"),
                    " index():\n    ",
                    ("keyword", "return"),
                    " rx.vstack(\n        rx.heading(",
                    ("string", _swap('"Welcome to Reflex"', '"Hello from Python"')),
                    "),\n        rx.text(",
                    ("string", '"Edit my_app.py to start"'),
                    "),\n        rx.button(",
                    ("string", '"Read the docs"'),
                    "),\n    )\n\napp = rx.App()\napp.add_page(index)",
                ),
                class_name="dl-roomy dl-editor",
            ),
            rx.el.div(
                rx.el.span("Terminal"),
                _code(
                    ("comment", "$"),
                    "pip install reflex\n",
                    ("comment", "$"),
                    "reflex init\n",
                    ("comment", "$"),
                    "reflex run\n",
                    ("number", "App running at: http://localhost:3000"),
                ),
                class_name="dl-terminal",
            ),
            aria_hidden=True,
            data_markdown_ignore="",
            class_name="dl-window dl-project",
        ),
        rx.el.div(
            _bar(
                rx.el.span(rx.el.i(), rx.el.i(), rx.el.i(), class_name="dl-lights"),
                "localhost:3000",
            ),
            rx.el.div(
                rx.el.strong(_swap("Welcome to Reflex", "Hello from Python")),
                rx.el.span("Edit my_app.py to start"),
                rx.el.span("Read the docs", class_name="dl-pill dl-pill-primary"),
                class_name="dl-welcome-body",
            ),
            aria_hidden=True,
            data_markdown_ignore="",
            class_name="dl-welcome",
        ),
    )


def state_mock() -> rx.Component:
    """Draw an event that updates state and the page.

    Returns:
        A decorative preview.
    """

    def node(kind: str, name: tuple, note: tuple) -> rx.Component:
        """Draw one end of the update.

        Args:
            kind: Label above the name.
            name: Parts of the event or state value.
            note: Parts of the caption below the name.

        Returns:
            A labelled box.
        """
        return rx.el.div(
            rx.el.small(kind),
            rx.el.code(*name),
            rx.el.span(*note),
            class_name="dl-node",
        )

    return rx.el.div(
        rx.el.div(
            node("Event", ("increment",), ("Runs when you click",)),
            rx.el.div(
                rx.el.i(), rx.el.span("updates"), rx.el.i(), class_name="dl-updates"
            ),
            node("State", ("count = ", _swap("3", "4")), ("Was ", _swap("2", "3"))),
            class_name="dl-flow",
        ),
        rx.el.div(
            line_icon(
                "M20 11A8 8 0 0 0 6 6L3 9M3 4V9H8M4 13A8 8 0 0 0 18 18L21 15M21 20V15H16",
                14,
                "dl-roomy",
            ),
            rx.el.span(
                "The page ",
                rx.el.span("now ", class_name="dl-roomy"),
                "shows ",
                _swap("3", "4"),
            ),
            rx.el.span("Reset", class_name="dl-pill"),
            rx.el.span("Add one", class_name="dl-pill dl-pill-primary"),
            class_name="dl-state-footer",
        ),
        aria_hidden=True,
        data_markdown_ignore="",
        class_name="dl-window dl-state",
    )


def style_mock() -> rx.Component:
    """Draw a styled button beside the settings that produce it.

    Returns:
        A decorative preview.
    """
    return rx.el.div(
        rx.el.div(
            _bar(rx.el.strong("my_app.py")),
            _code(
                "rx.button(\n    ",
                ("string", '"Add one"'),
                ",\n    color_scheme=",
                ("string", _swap('"tomato"', '"indigo"')),
                ",\n    radius=",
                ("string", _swap('"full"', '"none"')),
                ",\n)",
            ),
        ),
        rx.el.div(
            _bar(rx.el.strong("Button style")),
            _bar(
                "Color",
                rx.el.span(*[rx.el.i() for _ in range(4)], class_name="dl-swatches"),
            ),
            _bar(
                "Radius",
                rx.el.span(
                    *[rx.el.span(rx.el.i()) for _ in range(3)], class_name="dl-radii"
                ),
            ),
            _bar(
                "Preview",
                rx.el.span("Add one", class_name="dl-pill dl-pill-tomato"),
                class_name="dl-style-preview",
            ),
        ),
        aria_hidden=True,
        data_markdown_ignore="",
        class_name="dl-window dl-style",
    )
