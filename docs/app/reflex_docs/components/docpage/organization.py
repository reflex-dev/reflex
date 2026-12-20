"""Interactive project hierarchy for the organization guide."""

import reflex as rx

_ROW = "flex min-w-0 items-center gap-2 rounded-md px-2 py-2 text-sm leading-5 text-foreground"
_INTERACTIVE = " hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
_BRANCH = "relative ml-4 border-l border-border pl-3 sm:ml-5 sm:pl-5"
_ELBOW = "absolute top-[18px] -left-3 h-px w-3 bg-border sm:-left-5 sm:w-5"


def _kind(label: str) -> rx.Component:
    """Label the level or kind of resource in the example."""
    return rx.el.span(
        label,
        class_name="ml-auto shrink-0 pl-1 text-xs font-normal text-muted-foreground",
    )


def _resource(icon: str, title: str, label: str, route: str) -> rx.Component:
    """Link an example resource to the guide explaining how to use it."""
    return rx.el.a(
        rx.el.span(class_name=_ELBOW, aria_hidden=True),
        rx.icon(
            icon, size=16, class_name="shrink-0 text-muted-foreground", aria_hidden=True
        ),
        rx.el.span(title, class_name="min-w-0 break-words"),
        _kind(label),
        rx.icon(
            "arrow-up-right",
            size=14,
            class_name="shrink-0 text-muted-foreground",
            aria_hidden=True,
        ),
        href=route,
        class_name="relative no-underline " + _ROW + _INTERACTIVE,
    )


def _project(
    name: str, *resources: rx.Component, expanded: bool = False
) -> rx.Component:
    """Group resources under a project that opens with a pointer or keyboard."""
    return rx.el.details(
        rx.el.summary(
            rx.el.span(class_name=_ELBOW, aria_hidden=True),
            rx.icon(
                "chevron-right",
                size=16,
                class_name="shrink-0 group-open:rotate-90",
                aria_hidden=True,
            ),
            rx.icon("folder", size=17, class_name="shrink-0", aria_hidden=True),
            rx.el.span(name),
            _kind("Project"),
            class_name="relative list-none cursor-pointer font-medium [&::-webkit-details-marker]:hidden "
            + _ROW
            + _INTERACTIVE,
        ),
        rx.el.div(*resources, class_name=_BRANCH),
        open=expanded,
        class_name="group",
    )


def organization_example() -> rx.Component:
    """Show the projects and resources of one sample organization.

    Returns:
        A collapsible example hierarchy with links to related platform guides.
    """
    return rx.el.figure(
        rx.el.figcaption(
            rx.icon("building-2", size=18, aria_hidden=True),
            "Acme",
            _kind("Organization"),
            class_name=_ROW + " font-medium",
        ),
        rx.el.div(
            _project(
                "Supply Chain",
                _resource(
                    "file-spreadsheet",
                    "deliveries.csv",
                    "Data source",
                    "/platform/connect-data/",
                ),
                _resource(
                    "book-open",
                    "Delivery target",
                    "Knowledge",
                    "/ai/features/knowledge/",
                ),
                _resource(
                    "message-square",
                    "Which orders were late?",
                    "Thread",
                    "/platform/first-thread/",
                ),
                _resource(
                    "panels-top-left",
                    "Supplier dashboard",
                    "App",
                    "/ai/overview/tutorial/",
                ),
                _resource(
                    "calendar-clock",
                    "Weekly supplier review",
                    "Automation",
                    "/ai/features/workflows/",
                ),
                expanded=True,
            ),
            _project(
                "Customer Success",
                _resource(
                    "book-open",
                    "Renewal policy",
                    "Knowledge",
                    "/ai/features/knowledge/",
                ),
                _resource(
                    "message-square",
                    "Which accounts renew this month?",
                    "Thread",
                    "/ai/features/apps-and-threads/",
                ),
                _resource(
                    "panels-top-left", "Account health", "App", "/ai/overview/tutorial/"
                ),
            ),
            class_name=_BRANCH,
        ),
        aria_label="Example organization and its projects",
        class_name="m-0 mb-6 w-full rounded-xl border border-border bg-background p-2 sm:p-4",
    )
